"""Проверки установки, импорта, сборки и защиты рабочего дерева."""

import io
import json
import shutil
import stat
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from telelang import TeleCompiler, TeleLangError
from telelang.cli.main import main
from telelang.packages import CACHE, LOCK, MANIFEST, _unpack, manage
from telelang.runtime.devwatch import DevWatcher
from telelang.testing.mock_engine import MockRunner


def archive(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as bundle:
        for key, content in files.items():
            bundle.writestr(key if isinstance(key, zipfile.ZipInfo) else "pkg-sha/" + key, content)
    return data.getvalue()


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ref = "a" * 40
        self.files = {"main.tl": (Path(__file__).parents[1] / "examples/hello_package/main.tl").read_bytes(),
                      "setup.py": "raise Exception()", ".env": "NOT_COPIED=1"}
        self.bot = self.root / "bot.tl"
        self.bot.write_text('bot "Example"\nimport "pkg:org/demo"\ncommand "/hi" { greet("Alice") }')
        self.package = self.root / CACHE / "org/demo"
        network = patch("telelang.packages._download", side_effect=self.download)
        from telelang import packages
        self.real_download = packages._download
        self.http = network.start()
        self.addCleanup(network.stop)

    def download(self, url):
        if "api.github.com" in url:
            return json.dumps({"sha": self.ref}).encode()
        if "/org/lib/" in url:
            return archive({"main.tl": 'command "/lib" { send "Lib" }'})
        return archive(self.files)

    def install(self):
        manage(self.root, "install", "org/demo@v1.0")

    def test_cli_and_compiler(self):
        with patch("pathlib.Path.cwd", return_value=self.root):
            self.assertEqual(main(["install", "Org/Demo"]), 0)
            self.assertEqual(main(["check", str(self.root)]), 0)
            self.assertEqual(main(["update"]), 0)
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["list"]), 0)
            self.assertIn("org/demo@HEAD", output.getvalue())
            self.assertEqual(main(["uninstall", "org/demo"]), 0)
            self.assertFalse(self.package.exists())
            self.assertEqual(main(["install", "../demo"]), 1)
        with self.assertRaises(TeleLangError):
            TeleCompiler.compile_file(self.bot)

    def test_installs_sources_only(self):
        self.install()
        self.assertEqual([p.name for p in self.package.iterdir()], ["main.tl"])
        self.assertIn(self.package / "main.tl", DevWatcher(self.root).get_tracked_files())
        runner = MockRunner(self.bot)
        self.assertEqual(runner.handle_input("/hello"), ["Привет, Тестер!"])
        self.assertEqual(runner.handle_input("/hi"), ["Привет, Alice!"])

    def test_build_and_docker(self):
        self.install()
        out = self.root / "out"
        self.assertEqual(main(["build", str(self.root), "-o", str(out)]), 0)
        for path in out.rglob("*.py"):
            compile(path.read_text(), str(path), "exec")
        self.assertIn("async def greet", (out / "tele_packages.py").read_text())
        self.assertIn("from tele_packages import greet", (out / "main.py").read_text())
        self.assertEqual(main(["docker", str(self.bot)]), 0)
        self.assertIn('"bot.tl"', (self.root / "Dockerfile").read_text())
        self.assertNotIn(CACHE, (self.root / ".dockerignore").read_text())
        with zipfile.ZipFile(self.root / ".tele-runtime.zip") as runtime:
            self.assertIn("telelang/packages.py", runtime.namelist())

    def test_lock_offline_and_restore(self):
        self.install()
        self.http.reset_mock()
        manage(self.root, "install")
        self.http.assert_not_called()
        shutil.rmtree(self.root / CACHE)
        manage(self.root, "install")
        self.http.assert_called_once_with(f"https://codeload.github.com/org/demo/zip/{self.ref}")
        self.assertTrue((self.package / "main.tl").exists())

    def test_update_and_integrity(self):
        self.install()
        self.ref = "b" * 40
        self.files["main.tl"] = 'command "/new" { send "ok" }'
        manage(self.root, "update")
        self.assertIn(self.ref, (self.root / LOCK).read_text())
        shutil.rmtree(self.root / CACHE)
        self.files["main.tl"] = "tampered"
        with self.assertRaisesRegex(TeleLangError, "сумма"):
            manage(self.root, "install")

    def test_transitive_install_and_removal(self):
        self.files[MANIFEST] = '{"dependencies":{"org/lib":"v1"}}'
        self.files["main.tl"] = 'import "pkg:org/lib"\n' + self.files["main.tl"].decode()
        self.install()
        self.assertEqual(MockRunner(self.bot).handle_input("/lib"), ["Lib"])
        manage(self.root, "uninstall", "org/demo")
        self.assertFalse((self.root / CACHE / "org/lib").exists())

    def test_conflict_rolls_back(self):
        self.install()
        previous = (self.root / LOCK).read_bytes()
        self.ref = "b" * 40
        self.files[MANIFEST] = '{"dependencies":{"org/demo":"v2"}}'
        with self.assertRaisesRegex(TeleLangError, "Конфликт"):
            manage(self.root, "update")
        self.assertEqual(previous, (self.root / LOCK).read_bytes())
        self.assertFalse((self.package / MANIFEST).exists())

    def test_invalid_specs(self):
        for spec in ["../bad", "org/..", "org/pkg@", "org/pkg@../v1", "org/pkg@a b", "bad", "org/lib/x"]:
            with self.subTest(spec=spec), self.assertRaises(TeleLangError):
                manage(self.root, "install", spec)
        self.http.assert_not_called()

    def test_network_and_404(self):
        from telelang import packages
        with patch.object(packages, "urlopen") as fetch:
            for error in [URLError("offline"), HTTPError("url", 404, "missing", {}, None)]:
                fetch.side_effect = error
                with self.assertRaises(TeleLangError):
                    self.real_download("https://api.github.com/repos/org/lib/commits/HEAD")
        self.assertFalse((self.root / LOCK).exists())

    def test_unsafe_archives(self):
        link = zipfile.ZipInfo("pkg-sha/link.tl")
        link.external_attr = stat.S_IFLNK << 16
        for name in ["../../bot.tl", "/tmp/file", "C:/file", "..\\bot.tl", link]:
            with self.subTest(name=name), self.assertRaises(TeleLangError):
                _unpack(archive({name: "bad"}), self.root / "out")
        with self.assertRaises(TeleLangError):
            _unpack(b"broken", self.root / "out")
        self.assertTrue(self.bot.read_text().startswith('bot "Example"'))

    def test_protects_local_files(self):
        self.install()
        user_file = self.package / "notes"
        user_file.write_text("local")
        with self.assertRaises(TeleLangError):
            manage(self.root, "uninstall", "org/demo")
        self.assertEqual(user_file.read_text(), "local")

    def test_concurrent_manifest_edit_survives(self):
        def download(url):
            (self.root / MANIFEST).write_text("edited")
            return self.download(url)

        self.http.side_effect = download
        with self.assertRaisesRegex(TeleLangError, "изменён"):
            self.install()
        self.assertEqual((self.root / MANIFEST).read_text(), "edited")
        self.assertFalse(self.package.exists())

    def test_dev_detects_add_and_remove(self):
        watcher = DevWatcher(self.root)
        self.assertFalse(watcher.check_for_changes())
        self.install()
        self.assertTrue(watcher.check_for_changes())
        self.assertFalse(watcher.check_for_changes())
        manage(self.root, "uninstall", "org/demo")
        self.assertTrue(watcher.check_for_changes())

    def test_refuses_symlink(self):
        (self.root / MANIFEST).symlink_to(self.bot)
        with self.assertRaises(TeleLangError):
            self.install()

    def test_package_cannot_import_project(self):
        self.files["main.tl"] = 'import "../../../bot.tl"'
        self.install()
        with self.assertRaisesRegex(TeleLangError, "пределами пакета"):
            TeleCompiler.compile_file(self.bot)

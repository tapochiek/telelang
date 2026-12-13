"""Регрессии шаблона проекта, примеров и исполняемого кода сборки."""

import ast
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from telelang import TeleCompiler
from telelang.cli.main import main
from telelang.codegen.project_emitter import ProjectEmitter


ROOT = Path(__file__).parents[1]


class ReleaseTests(unittest.TestCase):
    def test_new_project(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "newbot"
            self.assertEqual(main(["init", str(root)]), 0)
            self.assertEqual(main(["check", str(root)]), 0)
            self.assertNotIn("token =", (root / "bot.tl").read_text())

    def test_examples(self):
        folder = ROOT / "examples"
        for path in [*sorted(folder.glob("*.tl")), folder / "modular_bot"]:
            with self.subTest(example=path.name):
                _, code = TeleCompiler.compile_file(path)
                compile(code, str(path), "exec")

    def test_readme_syntax(self):
        markdown = (ROOT / "README.md").read_text(encoding="utf-8")
        for match in re.finditer(r"```telelang\n(.+?)```", markdown, re.S):
            fragment = match[1]
            if 'import "' in fragment:
                # Импорты требуют проекта и проверяются в test_modules и test_packages.
                continue
            with self.subTest(line=markdown[:match.start()].count("\n") + 1):
                if not re.search(r'^(?:user)?bot "', fragment, re.M):
                    if re.match(r"(?:send|ask|buttons|react|user\.|log|let|stream|broadcast)", fragment):
                        fragment = 'command "/example" {\n' + fragment + '}'
                    fragment = 'bot "Example" {}\n' + fragment
                _, code = TeleCompiler.compile_source(fragment)
                compile(code, "README.md", "exec")

    def test_sqlite_text_defaults_and_private_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "bot.tl").write_text('bot "Example" database users { city: text }')
            (root / ".env").write_text("BOT_TOKEN=123456:local_only")
            out = ProjectEmitter(root, root / "build").emit_project()
            self.assertNotIn("local_only", (out / "main.py").read_text())
            self.assertIn("local_only", (out / ".env").read_text())
            for code in [TeleCompiler.compile_file(root)[1], (out / "core.py").read_text()]:
                sql = next(node.value for node in ast.walk(ast.parse(code))
                           if isinstance(node, ast.Constant) and isinstance(node.value, str)
                           and node.value.startswith("CREATE TABLE IF NOT EXISTS users"))
                with closing(sqlite3.connect(":memory:")) as db:
                    db.execute(sql)
                    db.execute("INSERT INTO users(user_id) VALUES(1)")
                    self.assertEqual(db.execute("SELECT city FROM users").fetchone(), ("",))

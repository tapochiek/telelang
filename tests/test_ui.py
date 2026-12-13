"""Сквозные проверки HTTP, ограничений доступа, SQLite и общего эмулятора."""

from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from telelang.cli.main import main
from telelang.errors import TeleLangError
from telelang.ui.database import browse
from telelang.ui.server import Project, Server, serve


class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "studio"
        self.root.mkdir()
        self.entry = self.root / "bot.tl"
        self.entry.write_bytes((Path(__file__).parents[1] / "examples/10_ui.tl").read_bytes())
        self.db = self.root / "database/bot.db"
        self.db.parent.mkdir()

    def populate(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('CREATE TABLE "special""table" (id INTEGER PRIMARY KEY, name TEXT, image BLOB)')
            db.executemany('INSERT INTO "special""table" VALUES (?, ?, ?)',
                           [(i, f"Guest_{i}", b"abc") for i in range(51)])
            db.commit()

    def start_server(self):
        self.server = Server(self.root, 0)
        self.addCleanup(self.server.server_close)
        worker = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)
        self.credentials = {"Authorization": "Bearer " + self.server.key, "Content-Type": "application/json"}

    def request(self, path, data=None, headers=None, method="POST"):
        with closing(HTTPConnection(self.server.host, timeout=3)) as client:
            client.request(method, path, body=json.dumps(data or {}), headers=headers if headers is not None else self.credentials)
            response = client.getresponse()
            return response.status, response.read()

    def test_cli(self):
        with patch("telelang.ui.server.serve") as run:
            self.assertEqual(main(["ui"]), 0)
            run.assert_called_once_with(".", 8765, True)
            self.assertEqual(main(["ui", str(self.entry), "--port", "0", "--no-browser"]), 0)
            run.assert_called_with(str(self.entry), 0, False)
        self.assertEqual(main(["ui", ".", "--port", "-1"]), 1)
        self.assertEqual(main(["ui", str(self.root / "missing.tl")]), 1)

    def test_browser_and_shutdown(self):
        with patch("webbrowser.open") as browser, patch.object(Server, "serve_forever", side_effect=KeyboardInterrupt):
            serve(self.entry, 0)
            self.assertRegex(browser.call_args.args[0], r"^http://127\.0\.0\.1:\d+/#[-\w]{40,}$")
        with Server(self.root, 0) as server:
            self.assertEqual(server.server_address[0], "127.0.0.1")
        self.assertEqual(server.socket.fileno(), -1)

    def test_assets_and_auth(self):
        self.start_server()
        for path in ("/", "/app.js", "/style.css"):
            status, data = self.request(path, method="GET")
            self.assertEqual(status, 200)
            self.assertNotIn(self.server.key.encode(), data)
        for path in ("/.env", "/../bot.tl", "/api/state", "/%2e%2e/"):
            self.assertEqual(self.request(path, method="GET")[0], 404)
        for headers in ({}, {"Authorization": "Bearer nope"}, {**self.credentials, "Origin": "https://third.example"},
                        {**self.credentials, "Host": "rebinding.example"}, {**self.credentials, "Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(self.request("/api/state", headers=headers)[0], 403)
        self.assertEqual(self.request("/api/files")[0], 404)
        self.assertEqual(self.request("/api/state", [1])[0], 400)
        self.assertEqual(self.request("/api/send", {"text": "A" * 40000})[0], 400)

    def test_chat_and_logs(self):
        self.start_server()
        status, data = self.request("/api/state")
        self.assertEqual(status, 200)
        self.assertIn("/start", json.loads(data)["commands"])
        status, data = self.request("/api/send", {"text": "/start"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["buttons"][0]["label"], "Мой профиль")
        status, data = self.request("/api/send", {"mode": "button", "index": 0})
        self.assertIn("Ваш ID: 99999999", json.loads(data)["messages"])
        self.assertEqual(self.request("/api/send", {"mode": "button", "index": -1})[0], 400)
        logs = json.loads(self.request("/api/state")[1])["logs"]
        self.assertIn("Начало диалога", str(logs))

    def test_moderation_and_webapps(self):
        project = Project(self.entry)
        for text, mode, expected in [("/mute", "message", "мут пользователя"), ("/pin", "reply", "исходное"),
                                     ("/clean", "message", "удалено"), ("Hi", "message", "Эхо: Hi"),
                                     ("order", "webapp", "Mini App: order")]:
            self.assertIn(expected, project.request("send", dict(mode=mode, text=text))["messages"][0])
        self.assertTrue(project.request("send", {"text": "/shop"})["buttons"][0]["webapp"])

    def test_compile_and_runtime_errors(self):
        self.entry.write_text('bot "Test"\ncommand "/a" { send }')
        project = Project(self.entry)
        self.assertIn("Строка", project.error)
        self.entry.write_text('bot "Test" command "/a" { send 10 / 0 }')
        self.assertFalse(project.request("state", {})["error"])
        self.assertIn("ZeroDivisionError", str(project.request("send", {"text": "/a"})))
        self.assertIn("Ошибка", str(project.logs))

    def test_invalid_token_diagnostic(self):
        self.entry.write_text('token = "hiddenToken"\nbot "Test"')
        project = Project(self.entry)
        self.assertTrue(project.error)
        self.assertNotIn("hiddenToken", str(project.request("state", {})))

    def test_redaction(self):
        (self.root / ".env").write_text("CUSTOM_VALUE=privateData")
        self.entry.write_text('token = "123:abc"\nbot "Test"\non message { send message.text }')
        with patch.dict(os.environ, API_SECRET="privateEnv"):
            project = Project(self.root)
        for value in ("123:abc", "privateData", "privateEnv", "123456789:aaaaaaaaaaaaaaaaaaaa"):
            self.assertNotIn(value, str(project.request("send", {"text": value})))
            self.assertNotIn(value, str(project.request("state", {})))

    def test_confined_imports(self):
        outside = self.root.parent / "outside.tl"
        outside.write_text('command "/external" { send "oops" }')
        (self.root / "linked.tl").symlink_to(outside)
        for path in ("../outside.tl", "linked.tl", str(outside), ".env"):
            self.entry.write_text(f'bot "Test"\nimport "{path}"')
            self.assertTrue(Project(self.entry).error)
        with self.assertRaises(TeleLangError):
            Project(self.root / "linked.tl")

    def test_read_only_and_pagination(self):
        self.assertEqual(browse(self.root, {}), {"tables": []})
        self.assertFalse(self.db.exists())
        self.populate()
        before = self.db.read_bytes()
        self.start_server()
        status, data = self.request("/api/database", {"page": 3})
        self.assertEqual(status, 200)
        result = json.loads(data)
        self.assertTrue(result["columns"][0]["pk"])
        self.assertEqual(result["rows"], [[50, "Guest_50", "[BLOB]"]])
        self.assertEqual(result["total"], 51)
        self.assertEqual(self.db.read_bytes(), before)

    def test_filters_and_injection(self):
        self.populate()
        self.assertEqual(browse(self.root, {"column": "name", "q": "GUEST_1"})["total"], 11)
        self.assertEqual(browse(self.root, {"q": "' OR 1=1 --"})["total"], 0)
        for bad in [{"page": 0}, {"page": True}, {"table": "sqlite_master"}, {"column": "name; DROP TABLE users"},
                    {"table": "x UNION SELECT 1"}, {"q": "x" * 257}]:
            with self.assertRaises(ValueError):
                browse(self.root, bad)

    def test_refuses_database_symlink(self):
        self.db.symlink_to(self.root.parent / "private.db")
        with self.assertRaises(ValueError):
            browse(self.root, {})

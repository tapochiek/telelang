"""Локальный HTTP-интерфейс эмулятора. Ни запуск бота, ни exec здесь не нужны."""

from __future__ import annotations

from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
import webbrowser

from dotenv import dotenv_values

from telelang.compiler import ProjectLoader
from telelang import core
from telelang.errors import TeleLangError
from telelang.parser.ast_nodes import BotDecl, CommandDecl, ConfigDecl, UserbotDecl
from telelang.testing.mock_engine import MockRunner
from telelang.ui.database import browse

ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
SECRET = re.compile(r"token|secret|password|passwd|key|hash|credential|auth|private", re.I)
TOKEN = re.compile(r"\d+:[A-Za-z0-9_-]{10,}")


class Project:
    def __init__(self, target: str | Path):
        path = Path(target)
        if path.is_symlink() or (path.is_file() and path.suffix != ".tl"):
            raise TeleLangError("Укажите каталог проекта или файл .tl без символьной ссылки.")
        self.entry, self.root, self.name = ProjectLoader.resolve_target(path, confined=True)
        self.lock = threading.Lock()
        self.logs = deque(maxlen=200)
        self.revision = 0
        self.output = []
        self.hidden = set()
        self.reload()

    def redact(self, value):
        if isinstance(value, str):
            value = TOKEN.sub("[скрыто]", value)
            for secret in self.hidden:
                value = value.replace(secret, "[скрыто]")
            return value
        if isinstance(value, (list, tuple)):
            return [self.redact(v) for v in value]
        if isinstance(value, dict):
            return {k: self.redact(v) for k, v in value.items()}
        return value

    def log(self, level, message):
        self.logs.append([time.strftime("%H:%M:%S"), level, self.redact(message[:2048])])

    def emit(self, text):
        if len(self.output) >= 150 or len(text) > 16384:
            raise ValueError
        self.log("Ошибка" if text.startswith("ERROR >") else "Бот", self.redact(text))
        if not text.startswith(("       ", "LOG >", "ERROR >")):
            self.output.append(text.removeprefix("Bot > "))

    def snapshot(self):
        return tuple((p, p.stat().st_mtime_ns if p.exists() else None) for p in self.tracked)

    def reload(self):
        self.revision += 1
        self.runner = None
        self.error = ""
        self.info = dict(project=self.name, entry=self.entry.name, commands=[], modules=[], bot="")
        self.tracked = {self.entry, self.root / ".env", self.root / "tele.lock"}
        try:
            if self.entry.is_symlink() or self.entry.resolve().parent != self.root:
                raise TeleLangError("Точка входа должна находиться внутри проекта.")
            self.hidden = {v for k, v in os.environ.items() if v and SECRET.search(k)}
            env = self.root / ".env"
            if not env.is_symlink() and env.is_file():
                self.hidden.update(v for k, v in dotenv_values(env, interpolate=False).items()
                                   if v and (len(v) >= 4 or SECRET.search(k)))
            runner = MockRunner(self.entry, confined=True, output=self.emit)
            self.tracked.update(runner.resolver.resolved_files)
            self.tracked.update(runner.resolver.imported_dirs)
            self.info["modules"] = [p.relative_to(self.root).as_posix() for p in runner.resolver.resolved_files]
            for decl in runner.program.declarations:
                if isinstance(decl, (BotDecl, UserbotDecl)):
                    self.info["bot"] = decl.name
                if isinstance(decl, CommandDecl):
                    self.info["commands"].append(decl.command)
                if isinstance(decl, ConfigDecl) and SECRET.search(decl.key) and decl.value:
                    self.hidden.add(str(decl.value))
                for key, value in getattr(decl, "config", {}).items():
                    if SECRET.search(key) and value:
                        self.hidden.add(str(value))
            self.runner = runner
            self.log("Сборка", f"Проверено файлов: {len(self.info['modules'])}")
        except TeleLangError as exc:
            where = f"Строка {exc.span.line}, столбец {exc.span.column}. " if exc.span else ""
            self.error = where + re.sub(r"""(['"]).*?\1""", "…", exc.message.splitlines()[0])
        except (OSError, ValueError, RuntimeError):
            self.error = "Не удалось прочитать проект. Проверьте файлы и импорты."
        if self.error:
            self.log("Ошибка", self.error)
        self.stamp = self.snapshot()

    def request(self, action, params):
        with self.lock:
            if action == "reload" or self.stamp != self.snapshot():
                self.reload()
            if action == "database":
                data = browse(self.root, params)
                for i, column in enumerate(data.get("columns", [])):
                    if SECRET.search(column["name"]):
                        for row in data["rows"]:
                            row[i] = "[скрыто]"
                return self.redact(data)
            if action in ("state", "reload"):
                return self.redact(dict(**self.info, error=self.error, revision=self.revision, logs=list(self.logs)))
            if action != "send" or self.runner is None:
                raise ValueError
            mode, text = params.get("mode", "message"), params.get("text", "")
            if not isinstance(text, str) or len(text) > 4096 or mode not in ("button", "message", "reply", "webapp"):
                raise ValueError
            if mode == "button":
                index = params.get("index")
                if type(index) is not int or not 0 <= index < len(self.runner.buttons):
                    raise ValueError
            elif not text.strip():
                raise ValueError
            self.output = []
            self.log("Ввод", mode + " " + text)
            try:
                if mode == "webapp":
                    self.runner.handle_webapp_data(text)
                elif mode == "button":
                    self.runner.press(index)
                else:
                    self.runner.handle_input(text, is_reply=mode == "reply")
            except Exception as exc:
                info = core._error(exc)
                message = f"Ошибка выполнения {info['file']}:{info['line']} {info['type']} — {info['message']}"
                if isinstance(exc, ZeroDivisionError):
                    message += " (ZeroDivisionError)"
                self.log("Ошибка", message)
                self.output.append(message)
                self.runner.buttons.clear()
            keys = [dict(label=b.label, webapp=b.is_webapp) for b, _, _ in self.runner.buttons]
            trace = self.runner.trace
            def preview(value, depth=0):
                if depth > 3:
                    return "…"
                if isinstance(value, dict):
                    return {core._redact(k):preview(v, depth+1) for k,v in list(value.items())[:15] if not SECRET.search(k)}
                if isinstance(value, list):
                    return [preview(v,depth+1) for v in value[:15]]
                if isinstance(value, str):
                    return core._redact(value[:256])
                return value if value is None or type(value) in (bool, int, float) else "…"
            def rows(items):
                return [dict(name=k,type=core._type(v),value=preview(v)) for k,v in list(items)[:50]
                        if not k.startswith("_") and not SECRET.search(k)]
            debug = dict(steps=trace["steps"], ms=trace["ms"], errors=trace["errors"],
                         variables=rows(trace["variables"].items()), returns=rows(trace["returns"]))
            return self.redact(dict(messages=self.output, buttons=keys, debug=debug))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Не записываем заголовки, параметры запросов и пользовательские данные.
        pass

    def reply(self, code, body=b"", mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return (self.headers.get_all("Host") == [self.server.host]
                and self.headers.get("Origin", self.server.origin) == self.server.origin
                and self.headers.get("Sec-Fetch-Site") not in ("cross-site", "same-site"))

    def do_GET(self):
        if not self.local():
            return self.reply(403)
        if self.path not in ASSETS:
            return self.reply(404)
        name, mime = ASSETS[self.path]
        self.reply(200, files("telelang.ui").joinpath(name).read_bytes(), mime)

    def do_POST(self):
        auth = self.headers.get("Authorization", "").encode()
        if not self.local() or not secrets.compare_digest(auth, ("Bearer " + self.server.key).encode()):
            return self.reply(403)
        if self.path not in ("/api/state", "/api/reload", "/api/database", "/api/send"):
            return self.reply(404)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < length <= 32768:
                raise ValueError
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError
            result = self.server.project.request(self.path[5:], data)
            response = json.dumps(result, allow_nan=False).encode()
        except (sqlite3.Error, ValueError, OSError, RecursionError, OverflowError):
            return self.reply(400, b'{"error":"Invalid request or unavailable project data"}')
        self.reply(200, response)


class Server(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, target, port):
        if not 0 <= port <= 65535:
            raise ValueError("Порт должен быть в диапазоне 0–65535.")
        self.project = Project(target)
        self.key = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(4)
        return connection, address


def serve(target, port=8765, open_browser=True):
    with Server(target, port) as server:
        url = server.origin + "/#" + server.key
        print(f"TeleLang UI · локальная ссылка для текущего сеанса (не делитесь ею)\n{url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("Панель остановлена.")

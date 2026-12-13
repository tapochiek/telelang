"""Одинаковые сценарии в эмуляторе и двух сгенерированных обработчиках."""

import ast
import asyncio
import __future__
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock

from telelang import TeleCompiler
from telelang.codegen.project_emitter import ProjectEmitter
from telelang.errors import TeleLangError
from telelang.testing.mock_engine import MockRunner


def handler(code, name="_handle_on_message_0", imports=None):
    tree = ast.parse(code)
    compile(tree, "generated", "exec")
    selected = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if (
                node.names[0].asname
                or isinstance(node, ast.Import)
                and node.names[0].name in ("asyncio", "logging")
            ):
                selected.append(node)
        elif isinstance(node, ast.ClassDef) or isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            if (
                node.name.startswith(("_Ctx", "_core", "_Core"))
                or isinstance(node, ast.FunctionDef)
                or not node.name.startswith("_")
                or node.name == name
            ):
                if node.name == name:
                    node.decorator_list.clear()
                selected.append(node)
        elif (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute)
            and node.value.func.attr == "update"
        ):
            selected.append(node)
        elif isinstance(node, ast.Assign) and getattr(
            node.targets[0], "id", ""
        ).startswith("_"):
            selected.append(node)
    scope = {"_get_user_db": AsyncMock(return_value=0)}
    scope.update(imports or {})
    exec(
        compile(
            ast.Module(body=selected, type_ignores=[]),
            "<test>",
            "exec",
            flags=__future__.annotations.compiler_flag,
        ),
        scope,
    )
    return scope[name] if name else scope


def run(code, text, name="_handle_on_message_0", imports=None):
    reply = AsyncMock()
    event = SimpleNamespace(
        text=text,
        raw_text=text,
        message_id=1,
        id=1,
        photo=None,
        chat=None,
        from_user=None,
        answer=reply,
        respond=reply,
        get_sender=AsyncMock(return_value=None),
    )
    asyncio.run(handler(code, name, imports)(event))
    return [call.args[0] for call in reply.await_args_list]


class CoreTests(unittest.TestCase):
    def compare(self, body, expected, functions="", text="тест"):
        source = ' "Core" ' + functions + " on message { " + body + " }"
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bot.tl"
            path.write_text("bot" + source)
            runner = MockRunner(path, output=lambda _: None)
            self.assertEqual(runner.handle_input(text), expected)
            out = ProjectEmitter(path, path.parent / "build").emit_project()
            for code in [
                (out / "core.py").read_text() + "\n" + (out / "main.py").read_text(),
                *(
                    TeleCompiler.compile_source(mode + source)[1]
                    for mode in ("bot", "userbot")
                ),
            ]:
                self.assertEqual(run(code, text), expected)

    def test_slices(self):
        self.compare(
            'let m = [[1,2],[3,4]] m[1][0] = -2 send "{m[-1][0]}" send m[0][:1] + [3]',
            ["-2", "[1, 3]"],
        )

    def test_list_methods(self):
        self.compare(
            """
        let a = []
        a.append(1) a.insert(0,2) a.append(2)
        let b = a.copy() a.clear() send a.length
        b.sort() b.reverse() send b.count(2) send b.index(1)
        b.remove(2) if b.contains(1) { send b.pop() } send b
        """,
            ["0", "2", "2", "1", "[2]"],
        )

    def test_list_function(self):
        self.compare(
            'let a = [true,"x"] change(a) send a[1]',
            ["ok"],
            'function change(a) { a[1] = "ok" }',
        )

    def test_unsafe_expression(self):
        for expr in (
            "message.__class__",
            'open("x")',
            '"{__import__(message.text)}"',
            "user.bot",
            "a.extend([])",
        ):
            with self.subTest(expr=expr), self.assertRaises(TeleLangError):
                TeleCompiler.compile_source('bot "A" on message { send ' + expr + " }")

    def test_list_errors(self):
        for expr, error in [
            ("[][0]", IndexError),
            ('[1]["0"]', TypeError),
            ("1.append(3)", TypeError),
        ]:
            with self.assertRaises(error):
                run(
                    TeleCompiler.compile_source(
                        'bot "A" on message { send ' + expr + " }"
                    )[1],
                    "",
                )

    def test_objects(self):
        self.compare(
            """
        let p = {stats:{level:2}, items:[{name:"a"}], "user-id":5}
        let k = "user-id" p[k] = 9 p.stats.level += 1
        p.items[0].name = "b" send "{p.stats.level}/{p.items[0].name}/{p[k]}"
        send p.items().length send p.get("missing",0)
        """,
            ["3/b/9", "3", "0"],
        )

    def test_dictionary_methods(self):
        self.compare(
            """
        let a = {keys:1} let b = a.copy() a.clear()
        b.update({x:2}) if b.has("x") { send b.keys }
        send b.keys()[1] send b.values()[0] b.remove("x") send b.length send a.length
        """,
            ["1", "x", "1", "1", "0"],
        )

    def test_dictionary_errors(self):
        for expr, error in [
            ("{}.missing", KeyError),
            ("{}[0]", TypeError),
            ("{}.update(1)", TypeError),
        ]:
            with self.assertRaises(error):
                run(
                    TeleCompiler.compile_source(
                        'bot "A" on message { send ' + expr + " }"
                    )[1],
                    "",
                )

    def test_for(self):
        self.compare(
            """
        let i = 8 let a = []
        for i in range(4,0,-2) { for j in range(1,3) { a.append(i+j) } }
        for k,v in {a:1,b:2}.items() { send "{k}{v}" }
        for c in "Я" { send c } send i send a
        """,
            ["a1", "b2", "Я", "8", "[5, 6, 3, 4]"],
        )

    def test_while(self):
        self.compare("let n = 0 while n < 3 { n += 1 } send n", ["3"])

    def test_loop_guard(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bot.tl"
            path.write_text('bot "A" on message { while true {} }')
            with self.assertRaises(InterruptedError):
                MockRunner(path, limit=20).handle_input("x")

            async def check():
                task = asyncio.create_task(
                    handler(TeleCompiler.compile_file(path)[1])(
                        SimpleNamespace(from_user=None, chat=None)
                    )
                )
                await asyncio.sleep(0)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

            asyncio.run(check())

    def test_range_errors(self):
        for expr, error in [
            ("range(1,2,0)", ValueError),
            ("range(true)", TypeError),
            ("42", TypeError),
        ]:
            with self.assertRaises(error):
                run(
                    TeleCompiler.compile_source(
                        'bot "A" on message { for i in ' + expr + " {} }"
                    )[1],
                    "",
                )

    def test_nearest_loop(self):
        self.compare(
            """
        for i in range(3) {
            if i == 1 { continue }
            let j = 0
            while true {
                j += 1
                if j == 1 { continue }
                if j == 3 { break }
                send "{i}:{j}"
            }
        }
        """,
            ["0:2", "2:2"],
        )

    def test_loop_boundary(self):
        for action in ("break", "continue"):
            with self.assertRaises(TeleLangError):
                TeleCompiler.compile_source(
                    'bot "X" on message { for i in [1] { f() } } function f() { if true { '
                    + action
                    + " } }"
                )

    def test_contextual_keywords(self):
        self.compare(
            "let break = 2 let continue = 4 break += continue send break", ["6"]
        )

    def test_recursion(self):
        self.compare(
            """
        send twice(fact(5)) send greet("я") send greet("я","пока")
        return
        send "нет"
        """,
            ["240", "привет я", "пока я"],
            """
        function fact(n) { if n <= 1 { return 1 } return n * fact(n-1) }
        function twice(n) { return n+n }
        function greet(who, word = "привет") { return "{word} {who}" }
        """,
        )

    def test_return_from_loop(self):
        self.compare(
            """
        let a = pick([3,4]) send a.first send a.values[1]
        if pick([]) == null { send "empty" }
        if empty() == null { send "ok" }
        """,
            ["3", "4", "empty", "ok"],
            """
        function pick(a) { for i in a { return {first:i,values:a} } return null }
        function empty() {}
        """,
        )

    def test_defaults_are_fresh(self):
        self.compare(
            "send add().length send add().length",
            ["1", "1"],
            "function add(a=[]) { a.append(1) return a }",
        )

    def test_invalid_calls(self):
        for args in ("", "1,2,3"):
            with self.assertRaises(TeleLangError):
                TeleCompiler.compile_source(
                    'bot "X" function f(x,y=1){} on message { f(' + args + ") }"
                )
        with self.assertRaisesRegex(RuntimeError, "глубина"):
            run(
                TeleCompiler.compile_source(
                    'bot "X" function f(){return f()} on message { f() }'
                )[1],
                "",
            )

    def test_import_return(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.tl"
            path.write_text(
                'bot "A" import "util.tl" as u on message { send u.calc() }'
            )
            (path.parent / "util.tl").write_text(
                "function inc(n) { return n+1 } function calc(n=2) { return inc(n) }"
            )
            self.assertEqual(MockRunner(path).handle_input("x"), ["3"])
            self.assertEqual(run(TeleCompiler.compile_file(path)[1], "x"), ["3"])
            out = ProjectEmitter(path, path.parent / "build").emit_project()
            base = (out / "core.py").read_text() + "\n"
            package = handler(base + (out / "tele_packages.py").read_text(), None)
            code = base + (out / "main.py").read_text()
            self.assertEqual(
                run(code, "x", imports={"u_calc": package["u_calc"]}), ["3"]
            )

    def test_short_circuit(self):
        self.compare(
            """
        let x = null
        if x != null and x.length { send "bad" }
        else if true or 1/0 { send "ok" }
        if false and nope() or not 1 in [2,3] { send 10%4+2*3 }
        """,
            ["ok", "8"],
            'function nope(){ send "bad" }',
        )

    def test_truth(self):
        self.compare(
            """
        for x in [0,"",[],{},null,false,1] { if x { send x } }
        if "x" not in {y:1} and ("abc" contains "b" or false) { send "yes" }
        """,
            ["1", "yes"],
        )

    def test_modulo_types(self):
        with self.assertRaises(TypeError):
            run(
                TeleCompiler.compile_source('bot "X" on message { send "x" % 2 }')[1],
                "",
            )

    def test_conversion(self):
        self.compare(
            """
        send number(" -12 ") send float("2") send int(-1.9)
        send string(bool("False")) send list("ёж")[1] send int("x",42)
        send number("Infinity",0) send string(null) send type(1) send type(true)
        """,
            ["-12", "2.0", "-1", "false", "ж", "42", "0", "null", "integer", "boolean"],
        )

    def test_predicates(self):
        self.compare(
            """
        if is_number("-2.5e2") and is_integer("+4") and not is_integer(false) and is_boolean(true) {
            if is_string("") and is_dict({}) and is_list([]) and is_null(null) { send "ok" }
        }
        """,
            ["ok"],
        )

    def test_invalid_numbers(self):
        for value in ('"NaN"', '"inf"', '""', "null", "true", '"1e999"'):
            with self.assertRaises(ValueError):
                run(
                    TeleCompiler.compile_source(
                        'bot "X" on message { send number(' + value + ") }"
                    )[1],
                    "",
                )

    def test_try(self):
        self.compare(
            """
        for i in [1,0] {
            try { send 1/i continue }
            catch error { send error.type break }
            finally { send "done" }
        }
        send f()
        """,
            ["1.0", "done", "DivisionByZeroError", "done", "cleanup", "42"],
            """
        function f() {
            try { throw "bad" } catch e { return 42 } finally { send "cleanup" }
        }""",
        )

    def test_nested_error(self):
        self.compare(
            """
        try {
            try { send [][2] } catch e { send e.type throw "нет" }
        } catch e { send "{e.type} {e.message}" }
        """,
            ["IndexError", "UserError нет"],
        )

    def test_trace(self):
        from telelang.ui.server import Project

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bot.tl"
            path.write_text(
                'bot "X" function f(){return 42} on message { let secret = "sensitive" let n = f()\n send 1/0 }'
            )
            result = Project(path).request("send", {"text": "x"})
            self.assertNotIn("sensitive", str(result))
            trace = result["debug"]
            self.assertEqual(trace["returns"][0]["value"], 42)
            self.assertEqual(trace["variables"][0]["type"], "integer")
            self.assertEqual(trace["errors"][0]["line"], 2)
            self.assertGreater(trace["steps"], 2)

    def test_json_roundtrip(self):
        self.compare(
            """
        let data = json.parse(message.text)
        send data.x[0] send json.stringify(data)
        if json.is_valid(json.stringify(data,true)) { send "ok" }
        """,
            ["Ж", '{"x":["Ж",null,true]}', "ok"],
            text='{"x":["Ж",null,true]}',
        )

    def test_json_limits(self):
        from telelang import core

        for s in ("", "NaN", "1e900", "{", "[" * 65 + "]" * 65, "a" * 1048577):
            self.assertFalse(core._json_valid(s))
        self.compare(
            """
        try { json.parse("bad") } catch e { send e.type }
        send json.parse("invalid",{n:0}).n
        let a=[] a.append(a)
        try { json.stringify(a) } catch e { send e.type }
        """,
            ["JsonError", "0", "JsonError"],
        )

    def test_webapp_json(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.tl"
            path.write_text(
                'bot "X" on webapp_data { send json.parse(webapp_data).action }'
            )
            self.assertEqual(
                MockRunner(path).handle_webapp_data('{"action":"buy"}'), ["buy"]
            )

    def test_math(self):
        self.compare(
            """
        send math.abs(-3) send math.floor(3.9) send math.ceil(3.1) send math.round(math.pi,2)
        send math.sum([1,2]) send math.average([2,3]) send math.min(1,2)
        send math.max([1,2]) send math.sqrt(9) send math.pow(2,4)
        """,
            ["3", "3", "4", "3.14", "3", "2.5", "1", "2", "3.0", "16.0"],
        )

    def test_string_chain(self):
        self.compare(
            """
        let s = message.text.trim().lower.replace("x","y")
        if s.starts_with("a") and s.ends_with("y") and s.contains("b") { send s.index("b") }
        send s.substring(1,3).repeat(2).capitalize()
        send s.split("b").join("/")
        """,
            ["1", "Byby", "a/y"],
            text=" AbX ",
        )

    def test_collections(self):
        self.compare(
            """
        let a = [2,1,2] send len(a) send a.unique().reversed().join(",")
        send a.sorted().first() send a.last() send a.first()
        random.shuffle(a) send a.sorted() send random.choice([8])
        send type(random.boolean()) send type(random.float(0,1))
        """,
            ["3", "1,2", "1", "2", "2", "[1, 2, 2]", "8", "boolean", "float"],
        )

    def test_dates(self):
        self.compare(
            """
        let t = time.parse("2026-01-01","%Y-%m-%d")
        send time.format(t,"%d.%m.%Y %H","Europe/Moscow")
        if time.year > 2000 and time.timestamp() > 0 { sleep(0) sleep_ms(1) send "ok" }
        """,
            ["01.01.2026 03", "ok"],
        )

    def test_encoding(self):
        self.compare(
            """
        send base64.decode(base64.encode(message.text))
        send url.decode(url.encode(message.text)) send uuid.generate().length
        """,
            ["Привет!", "Привет!", "36"],
            text="Привет!",
        )

    def test_validators(self):
        self.compare(
            """
        if validate.url("https://example.org") and validate.email("a@b.ru") { send "web" }
        if validate.phone("+123456789") and validate.username("@a_bc1") { send "user" }
        if not validate.url("javascript:abc") and not validate.phone("00000") { send "no" }
        """,
            ["web", "user", "no"],
        )

    def test_regex(self):
        self.compare(
            """
        if regex.match("ab","abc") and regex.search("c","abc") {
            send regex.findall("[0-9]+","a12b3").join("-")
            send regex.replace("a+","X","aab")
        }
        """,
            ["12-3", "Xb"],
        )
        from telelang import core

        with self.assertRaises(ValueError):
            core._regex_call("search", "a" * 513, "b")

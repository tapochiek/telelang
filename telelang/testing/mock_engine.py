"""Тестовый движок (Mock Engine / Dry-Run) для команды tele test."""

from __future__ import annotations
from telelang import core
import os
import operator
from threading import Event
import random
import time
from pathlib import Path
from telelang.compiler import TeleCompiler
from telelang.parser.ast_nodes import (
    HookDecl,
    CallApiExpr,
    TryStmt,
    ThrowStmt,
    ReturnStmt,
    NullLiteral,
    LoopControl,
    LoopStmt,
    DictLiteral,
    ListLiteral,
    AugAssignStmt,
    UnaryExpr,
    IndexExpr,
    MethodExpr,
    StoreStmt,
    BinaryExpr,
    CommandDecl,
    ExprStmt,
    FunctionDecl,
    LogStmt,
    IfStmt,
    FunctionCallExpr,
    Identifier,
    MemberAccessExpr,
    StringLiteral,
    VariableAssignStmt,
    OnMessageDecl,
    DeleteMessageStmt,
    BanUserStmt,
    MuteUserStmt,
    KickUserStmt,
    PinMessageStmt,
    SendStmt,
    ButtonsBlock,
    SendMediaStmt,
    SendPollStmt,
    SendChecklistStmt,
    SendRichStmt,
    ReactStmt,
)


class _Return(BaseException):
    pass


class _Flow(BaseException):
    """Служебный переход через вложенные блоки, неподвластный catch."""


def _event(method):
    def dispatch(self, *args, **kwargs):
        start = time.perf_counter()
        self.steps = self.depth = self.virtual_seconds = 0
        self.cancelled.clear()
        self.locals, self.returns, self.errors = {}, [], []
        self.trace = {}
        try:
            return method(self, *args, **kwargs)
        except Exception as exc:
            info = core._error(exc)
            self.errors.append(info)
            for decl in self.program.declarations:
                if (
                    isinstance(decl, HookDecl)
                    and decl.hook_type == "on_error"
                    and not isinstance(exc, InterruptedError)
                ):
                    self._invoke(
                        decl.body,
                        args[0] if args and isinstance(args[0], str) else "",
                        self.responses,
                        {"error": info},
                    )
                    return self.responses
            raise
        finally:
            self.trace = dict(
                steps=self.steps,
                ms=round((time.perf_counter() - start) * 1000, 3),
                errors=self.errors,
                returns=self.returns,
                variables=self.locals,
            )

    return dispatch


class MockRunner:
    """Локальный эмулятор Telegram-бота для интерактивного тестирования в терминале."""

    def __init__(
        self, file_path: str | Path, *, confined=False, output=print, limit=None
    ):
        self.file_path = Path(file_path).resolve()
        self.compiler = TeleCompiler()
        self.program, self.resolver, *_ = self.compiler.load_project(
            self.file_path, confined=confined
        )
        self.limit = (
            int(os.environ.get("TELE_TEST_LIMIT", "50000")) if limit is None else limit
        )
        self.cancelled = Event()
        self.steps = 0
        self.apis = {}
        self.output = output
        self.buttons = []
        self.user_name = "Тестер"
        self.user_id = 99999999
        self.user_username = "test_user"

    def run_interactive(self) -> None:
        bot_name = "TeleBot"
        for decl in self.program.declarations:
            if hasattr(decl, "name") and type(decl).__name__ in (
                "BotDecl",
                "UserbotDecl",
            ):
                bot_name = decl.name
                break

        print("=" * 60)
        print(f"  🤖 TeleLang DRY-RUN TEST: {bot_name}")
        print(
            f"  Пользователь: {self.user_name} (@{self.user_username}, id={self.user_id})"
        )
        print("  Введите текст команды (например /start) или сообщение.")
        print("  Для выхода введите 'exit'.")
        print("=" * 60)

        while True:
            try:
                user_input = input("\nVy > ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\n[Testing done]")
                break

            if not user_input:
                continue

            if user_input.lower() in ("exit", "quit", "q"):
                print("\n[Testing done]")
                break

            try:
                self._interactive_event(user_input)
            except Exception as exc:
                info = core._error(exc)
                self.output(
                    f"{info['file']}:{info['line']} {info['type']} — {info['message']}"
                )

    def _interactive_event(self, user_input):
        if user_input.startswith(":reply "):
            self.handle_input(user_input[len(":reply ") :], is_reply=True)
        elif user_input.startswith(":webapp "):
            self.handle_webapp_data(user_input[len(":webapp ") :])
        else:
            self.handle_input(user_input)

    def cancel(self):
        self.cancelled.set()

    def _tick(self):
        self.steps += 1
        if self.steps > self.limit or self.cancelled.is_set():
            raise InterruptedError("Превышен лимит инструкций или событие отменено")

    @_event
    def handle_webapp_data(self, data: str) -> list[str]:
        self.buttons.clear()
        self.responses = responses = []
        self.depth = 0
        self.is_reply = False
        for decl in self.program.declarations:
            if isinstance(decl, OnMessageDecl) and decl.webapp_data:
                self._invoke(decl.body, "", responses, {"webapp_data": data})
                break
        return responses

    @_event
    def handle_input(self, text: str, *, is_reply: bool = False) -> list[str]:
        self.buttons.clear()
        self.responses = responses = []
        self.depth = 0
        self.is_reply = False
        self.is_reply = is_reply
        matched = False

        if text.startswith("/"):
            cmd_name = text.split()[0]
            for decl in self.program.declarations:
                if isinstance(decl, CommandDecl) and decl.command == cmd_name:
                    matched = True
                    self._invoke(decl.body, text, responses, is_reply=is_reply)
                    break

        if not matched:
            for decl in self.program.declarations:
                if isinstance(decl, OnMessageDecl) and not decl.webapp_data:
                    matched = True
                    self._invoke(decl.body, text, responses, is_reply=is_reply)
                    break

        if not matched:
            self.output("Bot > (no handler)")

        return responses

    @_event
    def press(self, index: int) -> list[str]:
        if not 0 <= index < len(self.buttons):
            raise ValueError("Кнопка недоступна")
        button, text, variables = self.buttons[index]
        target = button.target
        self.responses = responses = []
        self.depth = 0
        self.is_reply = False
        if isinstance(target, FunctionCallExpr) and target.func_name in (
            "url",
            "webapp",
        ):
            self.output(
                f"{target.func_name}: {self._eval_value(target.args[0], text, variables)}"
            )
        elif isinstance(target, FunctionCallExpr):
            self.buttons.clear()
            self.call_function(target, text, variables, responses)
        return responses

    def _invoke(self, *args, **kwargs):
        try:
            self._execute_block(*args, **kwargs)
        except _Return as result:
            return result.args[0]

    def call_function(
        self, call, incoming_text, variables, responses, *, is_reply=False
    ):
        fn = next(
            d
            for d in self.program.declarations
            if isinstance(d, FunctionDecl) and d.name == call.func_name
        )
        args = [self._eval_value(arg, incoming_text, variables) for arg in call.args]
        if self.depth >= 64:
            raise RuntimeError("Превышена глубина вызовов")
        self.depth += 1
        try:
            frame = dict(zip(fn.params, args))
            for name in fn.params[len(args) :]:
                frame[name] = self._eval_value(fn.defaults[name], incoming_text, frame)
            result = self._invoke(
                fn.body, incoming_text, responses, frame, is_reply=is_reply
            )
            if len(self.returns) < 50:
                self.returns.append((fn.name, result))
            return result
        finally:
            self.depth -= 1

    def _execute_block(
        self,
        block,
        incoming_text: str,
        responses: list[str],
        variables=None,
        *,
        is_reply=False,
    ) -> None:
        if variables is None:
            variables = {}
        if not self.depth:
            self.locals = variables
        for stmt in block.statements:
            try:
                self._tick()
                if isinstance(stmt, ThrowStmt):
                    raise core._CoreUserError(
                        core._redact(
                            core._display(
                                self._eval_value(stmt.value, incoming_text, variables)
                            )
                        )
                    )
                if isinstance(stmt, TryStmt):

                    def execute(body):
                        self._execute_block(
                            body, incoming_text, responses, variables, is_reply=is_reply
                        )

                    try:
                        execute(stmt.body)
                    except InterruptedError:
                        raise
                    except Exception as exc:
                        previous = variables.get(stmt.name, core._missing)
                        variables[stmt.name] = core._error(exc)
                        if len(self.errors) < 50:
                            self.errors.append(variables[stmt.name])
                        try:
                            execute(stmt.handler)
                        finally:
                            if previous is core._missing:
                                variables.pop(stmt.name, None)
                            else:
                                variables[stmt.name] = previous
                    finally:
                        if stmt.cleanup:
                            execute(stmt.cleanup)
                    continue
                if isinstance(stmt, ReturnStmt):
                    raise _Return(
                        self._eval_value(stmt.value, incoming_text, variables)
                        if stmt.value
                        else None
                    )
                if isinstance(stmt, LoopControl):
                    raise _Flow(stmt.action)
                if isinstance(stmt, LoopStmt):

                    def evaluate():
                        return self._eval_value(
                            stmt.expression, incoming_text, variables
                        )

                    def body():
                        self._tick()
                        try:
                            self._execute_block(
                                stmt.body,
                                incoming_text,
                                responses,
                                variables,
                                is_reply=is_reply,
                            )
                        except _Flow as signal:
                            return signal.args[0] == "break"

                    if not stmt.names:
                        while evaluate():
                            if body():
                                break
                        continue
                    saved = {k: variables[k] for k in stmt.names if k in variables}
                    try:
                        for item in core._iterable(evaluate()):
                            if len(stmt.names) == 1:
                                variables[stmt.names[0]] = item
                            else:
                                variables[stmt.names[0]], variables[stmt.names[1]] = (
                                    item
                                )
                            if body():
                                break
                    finally:
                        for name in stmt.names:
                            variables.pop(name, None)
                        variables.update(saved)
                elif isinstance(stmt, LogStmt):
                    level = "ERROR" if stmt.is_error else "LOG"
                    self.output(
                        f"{level} > {self._eval_value(stmt.message, incoming_text, variables)}"
                    )
                elif isinstance(stmt, DeleteMessageStmt):
                    self.output("Bot > [удалено текущее сообщение]")
                elif isinstance(stmt, BanUserStmt):
                    self.output(f"Bot > [бан пользователя {self.user_id}]")
                elif isinstance(stmt, MuteUserStmt):
                    self.output(
                        f"Bot > [мут пользователя {self.user_id} на {stmt.minutes} мин.]"
                    )
                elif isinstance(stmt, KickUserStmt):
                    self.output(f"Bot > [кик пользователя {self.user_id}]")
                elif isinstance(stmt, PinMessageStmt):
                    if not stmt.reply:
                        self.output("Bot > [закреплено текущее сообщение]")
                    elif is_reply:
                        self.output("Bot > [закреплено исходное сообщение]")
                elif isinstance(stmt, SendStmt):
                    msg = str(self._eval_value(stmt.message, incoming_text, variables))
                    self.output(f"Bot > {msg}")
                    responses.append(msg)

                elif isinstance(stmt, StoreStmt):
                    ev = lambda x: self._eval_value(x, incoming_text, variables)
                    core._store(
                        ev(stmt.target.target),
                        stmt.target.member
                        if isinstance(stmt.target, MemberAccessExpr)
                        else ev(stmt.target.index),
                        stmt.op,
                        ev(stmt.value),
                    )
                elif isinstance(stmt, AugAssignStmt) and isinstance(
                    stmt.target, Identifier
                ):
                    name = stmt.target.name
                    variables[name] = core._binary(
                        stmt.op[0],
                        variables[name],
                        self._eval_value(stmt.value, incoming_text, variables),
                    )
                elif isinstance(stmt, ExprStmt):
                    self._eval_value(stmt.expr, incoming_text, variables)
                elif isinstance(stmt, VariableAssignStmt):
                    variables[stmt.name] = self._eval_value(
                        stmt.value, incoming_text, variables
                    )

                elif isinstance(stmt, IfStmt):
                    condition = self._eval_value(
                        stmt.condition, incoming_text, variables
                    )
                    branch = stmt.then_branch if condition else stmt.else_branch
                    if branch is not None:
                        self._execute_block(
                            branch,
                            incoming_text,
                            responses,
                            variables,
                            is_reply=is_reply,
                        )

                elif isinstance(stmt, ButtonsBlock):
                    self.output("       [ Клавиатура: ]")
                    for btn in stmt.buttons:
                        self.buttons.append((btn, incoming_text, variables.copy()))
                        emoji = f"{btn.icon_emoji} " if btn.icon_emoji else ""
                        suffix = (
                            f" (Mini App: {btn.target.args[0].value})"
                            if btn.is_webapp
                            else ""
                        )
                        self.output(f"       🔘 [{emoji}{btn.label}]{suffix}")

                elif isinstance(stmt, SendMediaStmt):
                    self.output(
                        f"🤖 Бот > 📁 [Медиа: {stmt.media_type}] {stmt.file_path}"
                    )

                elif isinstance(stmt, SendPollStmt):
                    q = getattr(stmt.question, "value", str(stmt.question))
                    self.output(f"🤖 Бот > 📊 [Опрос] {q}")

                elif isinstance(stmt, SendChecklistStmt):
                    t = getattr(stmt.title, "value", str(stmt.title))
                    self.output(f"🤖 Бот > 📋 [Чек-лист: {t}]")
                    for task in stmt.tasks:
                        self.output(f"         ⬜ {task}")

                elif isinstance(stmt, SendRichStmt):
                    self.output("🤖 Бот > 📄 [Rich Message]")
                    for blk in stmt.blocks:
                        self.output(
                            f"         • {blk.get('type')}: {blk.get('text', blk.get('rows', ''))}"
                        )

                elif isinstance(stmt, ReactStmt):
                    self.output("🤖 Бот > 👍 Поставил реакцию на сообщение")

            except Exception as exc:
                core._locate(
                    exc, Path(stmt.span.file_path or "<код>").name, stmt.span.line
                )
                raise

    def _eval_value(self, expr, incoming_text: str, variables: dict):
        def ev(x):
            return self._eval_value(x, incoming_text, variables)

        if isinstance(expr, FunctionCallExpr) and expr.func_name == "len":
            return len(ev(expr.args[0]))
        if isinstance(expr, FunctionCallExpr) and expr.func_name in (
            "sleep",
            "sleep_ms",
        ):
            self.virtual_seconds += core._delay(
                ev(expr.args[0]), 1 if expr.func_name == "sleep" else 1000
            )
            return None
        if isinstance(
            expr, FunctionCallExpr
        ) and expr.func_name in core._CONVERSIONS | core._PREDICATES | {"type"}:
            return core._convert(expr.func_name, *map(ev, expr.args))
        if isinstance(expr, FunctionCallExpr) and expr.func_name == "range":
            return core._range(*map(ev, expr.args))
        if isinstance(expr, CallApiExpr):
            params = {k: ev(v) for k, v in expr.params.items()}
            if expr.api_name not in self.apis:
                raise ConnectionError("API недоступен в эмуляторе")
            return self.apis[expr.api_name](params)
        if isinstance(expr, DictLiteral):
            return {k: ev(v) for k, v in expr.entries.items()}
        if isinstance(expr, ListLiteral):
            return list(map(ev, expr.items))
        if isinstance(expr, IndexExpr):
            key = ev(expr.index) if expr.index else None
            if expr.sliced:
                key = slice(key, ev(expr.end) if expr.end else None)
            return core._index(ev(expr.target), key)
        if isinstance(expr, MethodExpr):
            if isinstance(expr.target, Identifier) and expr.target.name in core._SPACES:
                return core._standard(expr.target.name, expr.name, *map(ev, expr.args))
            return core._method(ev(expr.target), expr.name, *map(ev, expr.args))
        if isinstance(expr, UnaryExpr):
            if expr.op == "not":
                return not ev(expr.value)
            return -ev(expr.value) if expr.op == "-" else +ev(expr.value)
        if isinstance(expr, BinaryExpr):
            left = self._eval_value(expr.left, incoming_text, variables)
            if expr.op == "or":
                return left or ev(expr.right)
            if expr.op == "and":
                return left and ev(expr.right)
            right = ev(expr.right)
            if expr.op == "in":
                return left in right
            if expr.op == "not in":
                return left not in right
            if expr.op in ("+", "*", "%"):
                return core._binary(expr.op, left, right)
            operations = {
                "+": operator.add,
                "-": operator.sub,
                "*": operator.mul,
                "/": operator.truediv,
                "==": operator.eq,
                "!=": operator.ne,
                "<": operator.lt,
                ">": operator.gt,
                "<=": operator.le,
                ">=": operator.ge,
                "contains": operator.contains,
            }
            return operations[expr.op](left, right)
        if isinstance(expr, Identifier):
            return variables[expr.name]
        if isinstance(expr, FunctionCallExpr) and expr.func_name == "random":
            low, high = (
                self._eval_value(arg, incoming_text, variables) for arg in expr.args
            )
            return random.randint(low, high)
        if isinstance(expr, FunctionCallExpr):
            return self.call_function(
                expr, incoming_text, variables, self.responses, is_reply=self.is_reply
            )
        if isinstance(expr, MemberAccessExpr):
            if isinstance(
                expr.target, Identifier
            ) and expr.member in core._CONSTANTS.get(expr.target.name, ()):
                return core._constant(expr.target.name, expr.member)
            if expr.is_time_now:
                return int(time.time())
            if expr.member in ("length", "lower", "upper"):
                value = self._eval_value(expr.target, incoming_text, variables)
                if expr.member == "length":
                    return len(value)
                return str.lower(value) if expr.member == "lower" else str.upper(value)
            if isinstance(expr.target, Identifier):
                field = (expr.target.name, expr.member)
                fields = {
                    ("message", "text"): incoming_text,
                    ("user", "id"): self.user_id,
                    ("user", "coins"): 0,
                    ("user", "language"): "ru",
                    ("user", "is_premium"): False,
                    ("message", "photo"): False,
                    ("message", "id"): 1,
                    ("message", "message_id"): 1,
                    ("chat", "id"): self.user_id,
                    ("chat", "type"): "private",
                    ("user", "username"): self.user_username,
                    ("user", "name"): self.user_name,
                }
                if field in fields:
                    return fields[field]
            return core._index(ev(expr.target), expr.member)
        if not isinstance(expr, StringLiteral):
            return getattr(expr, "value", str(expr))
        if not expr.parts:
            return expr.value
        return "".join(s if isinstance(s, str) else str(ev(s)) for s in expr.parts)

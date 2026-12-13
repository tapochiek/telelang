"""Общие правила генерации выражений и инструкций."""

from importlib.resources import files
from pathlib import Path
from telelang import core
from telelang.parser import ast_nodes as nodes

STD_IMPORTS = (
    "import builtins as _tl_builtin",
    "from random import randint as _tl_randint",
    "from time import time as _tl_clock",
    files("telelang").joinpath("core.py").read_text(encoding="utf-8"),
)


def local(name):
    return "_local_" + name


def binding(owner, name):
    return getattr(owner, "bindings", {}).get(name, local(name))


def mark_location(lines, offset, stmt, pad):
    if len(lines) == offset:
        return
    filename = Path(stmt.span.file_path or "<код>").name
    lines[offset:] = [
        pad + "try:",
        *("    " + line for line in lines[offset:]),
        pad + "except Exception as _failure:",
        f"{pad}    _locate(_failure, {filename!r}, {stmt.span.line})",
        pad + "    raise",
    ]


def emit_statement(stmt, owner, pad):
    emit = owner._emit_expression
    if isinstance(stmt, nodes.ThrowStmt):
        return [f"{pad}raise _CoreUserError(_redact(_display({emit(stmt.value)})))"]
    if isinstance(stmt, nodes.TryStmt):

        def block(body):
            return owner._emit_block(body, len(pad) + 4) or [pad + "    pass"]

        lines = [pad + "try:", *block(stmt.body), pad + "except Exception as _caught:"]
        previous = getattr(owner, "bindings", {})
        name = f"_caught_{len(pad)}"
        try:
            owner.bindings = {**previous, stmt.name: name}
            lines.extend([f"{pad}    {name} = _error(_caught)", *block(stmt.handler)])
        finally:
            owner.bindings = previous
        if stmt.cleanup:
            lines.extend([pad + "finally:", *block(stmt.cleanup)])
        return lines
    if isinstance(stmt, nodes.ReturnStmt):
        return [pad + ("return " + emit(stmt.value) if stmt.value else "return")]
    if isinstance(stmt, nodes.LoopControl):
        return [pad + stmt.action]
    if isinstance(stmt, nodes.LoopStmt):
        value = emit(stmt.expression)
        previous = getattr(owner, "bindings", {})
        try:
            if stmt.names:
                targets = [f"_loop_{len(pad)}_{i}" for i in range(len(stmt.names))]
                owner.bindings = {**previous, **dict(zip(stmt.names, targets))}
                header = f"for {', '.join(targets)} in _iterable({value})"
            else:
                header = f"while {value}"
            body = owner._emit_block(stmt.body, len(pad) + 4)
            return [f"{pad}{header}:", f"{pad}    await asyncio.sleep(0)", *body]
        finally:
            owner.bindings = previous
    if isinstance(stmt, nodes.StoreStmt):
        target = stmt.target
        key = (
            repr(target.member)
            if isinstance(target, nodes.MemberAccessExpr)
            else emit(target.index)
        )
        return [
            f"{pad}_store({emit(target.target)}, {key}, {stmt.op!r}, {emit(stmt.value)})"
        ]
    if isinstance(stmt, nodes.VariableAssignStmt):
        return [f"{pad}{binding(owner, stmt.name)} = {emit(stmt.value)}"]
    if isinstance(stmt, nodes.AugAssignStmt) and isinstance(
        stmt.target, nodes.Identifier
    ):
        name = binding(owner, stmt.target.name)
        return [f"{pad}{name} = _binary({stmt.op[0]!r}, {name}, {emit(stmt.value)})"]
    return None


def signature(fn):
    return [
        local(name) + ("=_missing" if name in fn.defaults else "") for name in fn.params
    ]


def defaults(fn, emit):
    for name, value in fn.defaults.items():
        yield f"    if {local(name)} is _missing:"
        yield f"        {local(name)} = {emit(value)}"


def emit_std(expr, owner):
    emit = owner._emit_expression
    if isinstance(expr, nodes.FunctionCallExpr) and expr.func_name == "len":
        return f"_tl_builtin.len({emit(expr.args[0])})"
    if isinstance(expr, nodes.FunctionCallExpr) and expr.func_name in (
        "sleep",
        "sleep_ms",
    ):
        scale = 1 if expr.func_name == "sleep" else 1000
        return f"(await asyncio.sleep(_delay({emit(expr.args[0])}, {scale})))"
    if isinstance(
        expr, nodes.FunctionCallExpr
    ) and expr.func_name in core._CONVERSIONS | core._PREDICATES | {"type"}:
        return f"_convert({expr.func_name!r}, " + ", ".join(map(emit, expr.args)) + ")"
    if isinstance(expr, nodes.FunctionCallExpr) and expr.func_name == "range":
        return "_range(" + ", ".join(map(emit, expr.args)) + ")"
    if isinstance(expr, nodes.FunctionCallExpr) and expr.func_name == "random":
        return f"_tl_randint({emit(expr.args[0])}, {emit(expr.args[1])})"
    if isinstance(expr, nodes.NullLiteral):
        return "None"
    if isinstance(expr, nodes.StringLiteral):
        if not expr.parts:
            return repr(expr.value)
        parts = [
            repr(s) if isinstance(s, str) else f"_tl_builtin.str({emit(s)})"
            for s in expr.parts
        ]
        return "(''.join([" + ", ".join(parts) + "]))"
    if isinstance(expr, (nodes.NumberLiteral, nodes.BooleanLiteral)):
        return repr(expr.value)
    if isinstance(expr, nodes.Identifier):
        if expr.name in ("user", "chat", "message", "webapp_data", "elapsed_ms"):
            return expr.name
        return binding(owner, expr.name)
    if isinstance(expr, nodes.DictLiteral):
        return (
            "{" + ", ".join(f"{k!r}: {emit(v)}" for k, v in expr.entries.items()) + "}"
        )
    if isinstance(expr, nodes.ListLiteral):
        return "[" + ", ".join(map(emit, expr.items)) + "]"
    if isinstance(expr, nodes.UnaryExpr):
        return f"({expr.op} {emit(expr.value)})"
    if isinstance(expr, nodes.IndexExpr):
        key = emit(expr.index) if expr.index else "None"
        if expr.sliced:
            end = emit(expr.end) if expr.end else "None"
            key = f"_tl_builtin.slice({key}, {end})"
        return f"_index({emit(expr.target)}, {key})"
    if isinstance(expr, nodes.MethodExpr):
        if (
            isinstance(expr.target, nodes.Identifier)
            and expr.target.name in core._SPACES
        ):
            args = [repr(expr.target.name), repr(expr.name), *map(emit, expr.args)]
            return "_standard(" + ", ".join(args) + ")"
        args = [emit(expr.target), repr(expr.name), *map(emit, expr.args)]
        return "_method(" + ", ".join(args) + ")"
    if isinstance(expr, nodes.MemberAccessExpr):
        if isinstance(
            expr.target, nodes.Identifier
        ) and expr.member in core._CONSTANTS.get(expr.target.name, ()):
            return f"_constant({expr.target.name!r}, {expr.member!r})"
        if expr.is_time_now:
            return "_tl_builtin.int(_tl_clock())"
        target = emit(expr.target)
        if expr.member == "length":
            return f"_tl_builtin.len({target})"
        if expr.member in ("lower", "upper"):
            return f"_tl_builtin.str.{expr.member}({target})"
        if target in ("user", "chat", "message"):
            return f"{target}.{expr.member}"
        return f"_index({target}, {expr.member!r})"
    if isinstance(expr, nodes.BinaryExpr):
        left, right = emit(expr.left), emit(expr.right)
        if expr.op == "%":
            return f"_binary('%', {left}, {right})"
        if expr.op == "contains":
            return f"({right} in {left})"
        if expr.op in ("+", "*") and not (
            isinstance(expr.left, nodes.NumberLiteral)
            and isinstance(expr.right, nodes.NumberLiteral)
        ):
            return f"_binary({expr.op!r}, {left}, {right})"
        return f"({left} {expr.op} {right})"
    return None


def emit_send_text(expr, emit):
    value = emit(expr)
    return (
        value if isinstance(expr, nodes.StringLiteral) else f"_tl_builtin.str({value})"
    )

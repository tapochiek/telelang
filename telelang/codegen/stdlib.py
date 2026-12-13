"""Общие правила генерации выражений и инструкций."""

from importlib.resources import files
from telelang.parser import ast_nodes as nodes

STD_IMPORTS = (
    "import builtins as _tl_builtin",
    "from random import randint as _tl_randint",
    "from time import time as _tl_clock",
    files("telelang").joinpath("core.py").read_text(encoding="utf-8"),
)


def local(name):
    return "_local_" + name


def emit_statement(stmt, emit, pad):
    if isinstance(stmt, nodes.StoreStmt):
        target = stmt.target
        key = repr(target.member) if isinstance(target, nodes.MemberAccessExpr) else emit(target.index)
        return [f"{pad}_store({emit(target.target)}, {key}, {stmt.op!r}, {emit(stmt.value)})"]
    if isinstance(stmt, nodes.VariableAssignStmt):
        return [f"{pad}{local(stmt.name)} = {emit(stmt.value)}"]
    if isinstance(stmt, nodes.AugAssignStmt) and isinstance(stmt.target, nodes.Identifier):
        name = local(stmt.target.name)
        return [f"{pad}{name} = _binary({stmt.op[0]!r}, {name}, {emit(stmt.value)})"]
    return None


def emit_std(expr, emit):
    if isinstance(expr, nodes.FunctionCallExpr) and expr.func_name == "random":
        return f"_tl_randint({emit(expr.args[0])}, {emit(expr.args[1])})"
    if isinstance(expr, nodes.StringLiteral):
        if not expr.parts:
            return repr(expr.value)
        parts = [repr(s) if isinstance(s, str) else f"_tl_builtin.str({emit(s)})" for s in expr.parts]
        return "(''.join([" + ", ".join(parts) + "]))"
    if isinstance(expr, (nodes.NumberLiteral, nodes.BooleanLiteral)):
        return repr(expr.value)
    if isinstance(expr, nodes.Identifier):
        if expr.name in ("user", "chat", "message", "webapp_data", "elapsed_ms"):
            return expr.name
        return local(expr.name)
    if isinstance(expr, nodes.DictLiteral):
        return "{" + ", ".join(f"{k!r}: {emit(v)}" for k, v in expr.entries.items()) + "}"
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
        args = [emit(expr.target), repr(expr.name), *map(emit, expr.args)]
        return "_method(" + ", ".join(args) + ")"
    if isinstance(expr, nodes.MemberAccessExpr):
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
        if expr.op == "contains":
            return f"({right} in {left})"
        if expr.op in ("+", "*") and not (isinstance(expr.left, nodes.NumberLiteral) and isinstance(expr.right, nodes.NumberLiteral)):
            return f"_binary({expr.op!r}, {left}, {right})"
        return f"({left} {expr.op} {right})"
    return None


def emit_send_text(expr, emit):
    value = emit(expr)
    return value if isinstance(expr, nodes.StringLiteral) else f"_tl_builtin.str({value})"

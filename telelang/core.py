"""Операции над значениями. Встраивается также в автономную сборку."""

import operator as _operator

_MAX_ITEMS = 100_000
_MAX_TEXT = 1_048_576
_LIST_METHODS = {
    "append": list.append, "insert": list.insert, "remove": list.remove,
    "pop": list.pop, "clear": list.clear, "reverse": list.reverse,
    "sort": list.sort, "copy": list.copy, "index": list.index,
    "count": list.count, "contains": _operator.contains,
}


_DICT_METHODS = {
    "keys": lambda d: list(d), "items": lambda d: [list(pair) for pair in d.items()],
    "values": lambda d: list(d.values()), "get": dict.get, "has": _operator.contains,
    "remove": dict.pop, "update": dict.update, "clear": dict.clear, "copy": dict.copy,
}


def _method(value, name, *args):
    if isinstance(value, dict) and name in _DICT_METHODS:
        if name == "update" and (len(args) != 1 or not isinstance(args[0], dict)):
            raise TypeError("update ожидает словарь")
        return _DICT_METHODS[name](value, *args)
    if isinstance(value, list) and name in _LIST_METHODS:
        if name in ("append", "insert") and len(value) >= _MAX_ITEMS:
            raise ValueError("Слишком длинный список")
        return _LIST_METHODS[name](value, *args)
    raise TypeError(f"Метод {name} недоступен для этого типа")


def _index(value, key):
    if isinstance(value, dict) and isinstance(key, str):
        if key not in value:
            raise KeyError("Ключ отсутствует")
        return value[key]
    if not isinstance(value, (list, str)) or type(key) not in (int, slice):
        raise TypeError("Нужна строка или список и целочисленный индекс")
    try:
        return value[key]
    except IndexError:
        raise IndexError("Индекс вне границ последовательности") from None


def _store(value, key, op, item):
    if isinstance(value, dict) and isinstance(key, str):
        if key not in value and len(value) >= _MAX_ITEMS:
            raise ValueError("Слишком много ключей")
        value[key] = item if op == "=" else _binary(op[0], _index(value, key), item)
        return
    if not isinstance(value, list) or type(key) is not int:
        raise TypeError("Нужен список и целочисленный индекс")
    old = _index(value, key)
    value[key] = item if op == "=" else _binary(op[0], old, item)


def _binary(op, a, b):
    if op == "*" and isinstance(b, (list, str)):
        a, b = b, a
    if isinstance(a, (list, str)):
        size = len(a)
        if op == "+" and isinstance(b, type(a)):
            size += len(b)
        elif op == "*" and type(b) is int:
            size *= b
        if size > (_MAX_TEXT if isinstance(a, str) else _MAX_ITEMS):
            raise ValueError("Слишком длинная последовательность")
    if op == "%":
        if type(a) not in (float, int) or type(b) not in (float, int):
            raise TypeError("Остаток определён для чисел")
        return a % b
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        if isinstance(a, int) and isinstance(b, int) and a.bit_length() + b.bit_length() > 14000:
            raise ValueError("Слишком большое число")
        return a * b
    raise TypeError("Неизвестная операция")


def _iterable(value):
    if not isinstance(value, (str, list, dict, range)):
        raise TypeError("Ожидается список, строка, словарь или range")
    return value


def _range(*args):
    if not 1 <= len(args) <= 3 or any(type(n) is not int for n in args):
        raise TypeError("range принимает от одного до трёх целых чисел")
    if len(args) == 3 and not args[2]:
        raise ValueError("Шаг range не может быть нулём")
    return range(*args)


from contextvars import ContextVar as _ContextVar

_depth = _ContextVar("depth", default=0)
_missing = object()


def _core_guard(fn):
    async def invoke(*args, **kwargs):
        depth = _depth.get()
        if depth >= 64:
            raise RuntimeError("Превышена глубина вызовов")
        token = _depth.set(depth + 1)
        try:
            return await fn(*args, **kwargs)
        finally:
            _depth.reset(token)
    return invoke

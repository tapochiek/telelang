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


def _method(value, name, *args):
    if isinstance(value, list) and name in _LIST_METHODS:
        if name in ("append", "insert") and len(value) >= _MAX_ITEMS:
            raise ValueError("Слишком длинный список")
        return _LIST_METHODS[name](value, *args)
    raise TypeError(f"Метод {name} недоступен для этого типа")


def _index(value, key):
    if not isinstance(value, (list, str)) or type(key) not in (int, slice):
        raise TypeError("Нужна строка или список и целочисленный индекс")
    try:
        return value[key]
    except IndexError:
        raise IndexError("Индекс вне границ последовательности") from None


def _store(value, key, op, item):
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
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        if isinstance(a, int) and isinstance(b, int) and a.bit_length() + b.bit_length() > 14000:
            raise ValueError("Слишком большое число")
        return a * b
    raise TypeError("Неизвестная операция")

"""Операции над значениями. Встраивается также в автономную сборку."""

import operator as _operator

_MAX_ITEMS = 100_000
_MAX_TEXT = 1_048_576
_LIST_METHODS = {
    "append": list.append,
    "insert": list.insert,
    "remove": list.remove,
    "pop": list.pop,
    "clear": list.clear,
    "reverse": list.reverse,
    "sort": list.sort,
    "copy": list.copy,
    "index": list.index,
    "count": list.count,
    "contains": _operator.contains,
}


_DICT_METHODS = {
    "keys": lambda d: list(d),
    "items": lambda d: [list(pair) for pair in d.items()],
    "values": lambda d: list(d.values()),
    "get": dict.get,
    "has": _operator.contains,
    "remove": dict.pop,
    "update": dict.update,
    "clear": dict.clear,
    "copy": dict.copy,
}


def _method(value, name, *args):
    if isinstance(value, str) and name in _STRING_METHODS:
        return _STRING_METHODS[name](value, *args)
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
        if (
            isinstance(a, int)
            and isinstance(b, int)
            and a.bit_length() + b.bit_length() > 14000
        ):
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


import math as _math
import re as _re

_TYPES = {
    type(None): "null",
    bool: "boolean",
    int: "integer",
    float: "float",
    str: "string",
    list: "list",
    dict: "dict",
    range: "range",
}
_CONVERSIONS = {"number", "float", "int", "bool", "string", "list"}
_PREDICATES = {
    "is_number",
    "is_integer",
    "is_boolean",
    "is_null",
    "is_string",
    "is_list",
    "is_dict",
}


def _type(value):
    return "dict" if isinstance(value, dict) else _TYPES.get(type(value), "context")


def _number(value):
    if type(value) is str:
        value = value.strip()
        if not _re.fullmatch(
            r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value
        ):
            raise ValueError("Ожидалось число")
        value = float(value) if any(c in value for c in ".eE") else int(value)
    if type(value) is int or type(value) is float and _math.isfinite(value):
        return value
    raise ValueError("Ожидалось конечное число")


def _display(value):
    if isinstance(value, (list, dict)):
        count = 0

        def check(item, depth):
            nonlocal count
            count += len(item) if isinstance(item, str) else 1
            if count > _MAX_TEXT or depth > 64:
                raise ValueError("Слишком большая или циклическая коллекция")
            if isinstance(item, (list, dict)):
                for child in item.values() if isinstance(item, dict) else item:
                    check(child, depth + 1)

        check(value, 0)
    return str(value)


def _convert(name, value, fallback=_missing):
    if name == "type":
        return _type(value)
    if name in _PREDICATES:
        if name in ("is_number", "is_integer"):
            try:
                n = _number(value)
                return name == "is_number" or type(n) is int
            except (ValueError, OverflowError):
                return False
        return _type(value) == name[3:]
    try:
        if name == "string":
            if value is None:
                return "null"
            if type(value) is bool:
                return "true" if value else "false"
            return _display(value)
        if name == "list":
            items = _iterable(value)
            if len(items) > _MAX_ITEMS:
                raise ValueError
            return list(items)
        if name == "bool":
            if isinstance(value, str):
                return {"true": True, "false": False, "0": False, "1": True, "": False}[
                    value.strip().lower()
                ]
            return bool(value)
        n = _number(value)
        if name == "int":
            return int(n)
        if name == "float":
            return _number(float(n))
        return n
    except (ValueError, TypeError, KeyError, OverflowError):
        if fallback is not _missing:
            return fallback
        raise ValueError(f"Невозможно преобразовать значение в {name}") from None


import os as _os
import sqlite3 as _sqlite


class _CoreUserError(Exception):
    pass


def _redact(text):
    text = _re.sub(
        r"(?i)(?:\d{5,}:[\w-]{10,}|(?:sk-|ghp_)[\w-]{8,}|(?:bearer|password|token|secret|api[_-]?key)\s*[:= ]\s*\S+)",
        "[скрыто]",
        text,
    )
    for key, value in _os.environ.items():
        if value and _re.search(
            "token|secret|password|key|credential|auth", key, _re.I
        ):
            text = text.replace(value, "[скрыто]")
    return text


def _locate(exc, file, line):
    if not hasattr(exc, "_tele_location"):
        exc._tele_location = (file, line)


def _error(exc):
    file, line = getattr(exc, "_tele_location", ("<код>", 0))
    kind, message = "RuntimeError", "Ошибка выполнения"
    if isinstance(exc, _CoreUserError):
        kind, message = "UserError", _redact(str(exc)[:1024])
    elif isinstance(exc, _CoreJsonError):
        kind, message = "JsonError", "Некорректный JSON или превышен лимит"
    elif isinstance(exc, ZeroDivisionError):
        kind, message = "DivisionByZeroError", "Деление на ноль"
    elif isinstance(exc, _sqlite.Error):
        kind, message = "DatabaseError", "Ошибка базы данных"
    elif isinstance(exc, InterruptedError):
        message = "Превышен лимит инструкций или событие отменено"
    elif isinstance(exc, OSError) or type(exc).__module__.startswith(
        ("aiohttp", "aiogram.exceptions", "telethon.errors")
    ):
        kind, message = "NetworkError", "Ошибка запроса"
    elif isinstance(exc, IndexError):
        kind, message = "IndexError", "Индекс вне границ последовательности"
    elif isinstance(exc, KeyError):
        kind, message = "KeyError", "Ключ отсутствует"
    elif isinstance(exc, TypeError):
        kind, message = "TypeError", "Недопустимый тип или число аргументов"
    elif isinstance(exc, (ValueError, OverflowError)):
        kind, message = "ValueError", "Недопустимое значение"
    return dict(type=kind, message=message, line=line, file=file)


import json as _json


class _CoreJsonError(ValueError):
    pass


def _json_size(text):
    if len(text) > _MAX_TEXT or len(text.encode("utf-8")) > _MAX_TEXT:
        raise ValueError


def _json_check(data, depth=0):
    if isinstance(data, (dict, list)):
        if depth >= 64 or len(data) > _MAX_ITEMS:
            raise ValueError
        if isinstance(data, dict):
            for key in data:
                _json_size(key)
        for child in data.values() if isinstance(data, dict) else data:
            _json_check(child, depth + 1)
    elif isinstance(data, str):
        _json_size(data)
    elif isinstance(data, float) and not _math.isfinite(data):
        raise ValueError


def _json_parse(text, default=_missing):
    try:
        if not isinstance(text, str):
            raise TypeError
        _json_size(text)
        data = _json.loads(text)
        _json_check(data)
        return data
    except (ValueError, TypeError, RecursionError, OverflowError):
        if default is not _missing:
            return default
        raise _CoreJsonError("Некорректный JSON или превышен лимит") from None


def _json_valid(text):
    try:
        _json_parse(text)
        return True
    except _CoreJsonError:
        return False


def _json_dump(value, pretty=False):
    try:
        if type(pretty) is not bool:
            raise TypeError
        encoder = _json.JSONEncoder(
            ensure_ascii=False,
            allow_nan=False,
            indent=2 if pretty else None,
            separators=None if pretty else (",", ":"),
        )
        size = 0
        chunks = []
        for chunk in encoder.iterencode(value):
            size += len(chunk.encode("utf-8"))
            if size > _MAX_TEXT:
                raise ValueError
            chunks.append(chunk)
        _json_check(value)
        return "".join(chunks)
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise _CoreJsonError("Невозможно сериализовать JSON") from None


_SPACES = {
    "json": {
        "parse": (1, 2, _json_parse),
        "stringify": (1, 2, _json_dump),
        "is_valid": (1, 1, _json_valid),
    }
}


def _standard(space, name, *args):
    return _SPACES[space][name][2](*args)


import base64 as _b64
import random as _random
import time as _time
import uuid as _uuid
from datetime import datetime as _DateTime
from urllib import parse as _url
from zoneinfo import ZoneInfo as _ZoneInfo


def _join(items, sep):
    if not isinstance(sep, str):
        raise TypeError
    size = 0
    result = []
    for item in items:
        text = _display(item)
        size += len(text) + (len(sep) if result else 0)
        if size > _MAX_TEXT:
            raise ValueError("Слишком длинная строка")
        result.append(text)
    return sep.join(result)


def _replace(text, old, new):
    if len(text) + text.count(old) * (len(new) - len(old)) > _MAX_TEXT:
        raise ValueError("Слишком длинная строка")
    return text.replace(old, new)


def _unique(items):
    seen = set()
    result = []
    for item in items:
        key = _json_dump(item) if isinstance(item, (list, dict)) else item
        key = (type(item), key)
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


_STRING_METHODS = {
    "trim": str.strip,
    "replace": _replace,
    "split": str.split,
    "starts_with": str.startswith,
    "ends_with": str.endswith,
    "contains": _operator.contains,
    "substring": lambda s, start, end=None: s[start:end],
    "repeat": lambda s, n: _binary("*", s, n),
    "capitalize": str.capitalize,
    "index": str.index,
}

_LIST_METHODS.update(
    {
        "join": _join,
        "first": lambda a: _index(a, 0),
        "last": lambda a: _index(a, -1),
        "unique": _unique,
        "reversed": lambda a: a[::-1],
        "sorted": sorted,
    }
)


def _datetime(stamp, zone="UTC"):
    return _DateTime.fromtimestamp(stamp, _ZoneInfo(zone))


def _parse_date(text, fmt, zone="UTC"):
    date = _DateTime.strptime(text, fmt)
    if date.tzinfo is None:
        date = date.replace(tzinfo=_ZoneInfo(zone))
    return int(date.timestamp())


def _format_date(stamp, fmt, zone="UTC"):
    if len(fmt) > 256 or _re.search(r"%[-_0^#]*[0-9]", fmt):
        raise ValueError("Недопустимый формат даты")
    return _datetime(stamp, zone).strftime(fmt)


def _constant(space, name):
    if space == "math":
        return _math.pi
    import time

    date = _datetime(time.time())
    return {
        "year": date.year,
        "month": date.month,
        "day": date.day,
        "hour": date.hour,
        "minute": date.minute,
        "second": date.second,
    }[name]


def _regex_call(name, pattern, *args):
    import regex

    text = args[-1]
    if len(pattern) > 512 or len(text) > 32768:
        raise ValueError("Слишком длинное регулярное выражение или текст")
    try:
        compiled = regex.compile(pattern)
        if name == "match":
            return bool(compiled.match(text, timeout=0.05))
        if name == "search":
            return bool(compiled.search(text, timeout=0.05))
        if name == "replace":
            replacement = args[0]
            if (len(text) + 1) * len(replacement) > _MAX_TEXT:
                raise ValueError("Слишком длинная замена")
            return compiled.sub(lambda m: replacement, text, timeout=0.05)
        result = []
        size = 0
        for match in compiled.finditer(text, timeout=0.05):
            value = match.group()
            size += len(value)
            if size > _MAX_TEXT:
                raise ValueError
            result.append(value)
        return result
    except (regex.error, TimeoutError, RecursionError, OverflowError):
        raise ValueError("Ошибка или превышение времени regex") from None


def _validate(rule, text):
    if not isinstance(text, str):
        return False
    if rule == "url":
        try:
            parts = _url.urlsplit(text)
            return (
                parts.scheme in ("http", "https")
                and bool(parts.hostname)
                and parts.username is None
                and (parts.port is None or parts.port > 0)
                and not _re.search(r"[\s\\\x00-\x1f]", text)
            )
        except ValueError:
            return False
    patterns = {
        "email": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,63}",
        "phone": r"\+[1-9][0-9]{7,14}",
        "username": r"@?[A-Za-z][A-Za-z0-9_]{4,31}",
    }
    return bool(_re.fullmatch(patterns[rule], text))


def _space_methods(names, operation, counts):
    from functools import partial

    return {
        name: (count, count, partial(operation, name))
        for name, count in zip(names, counts)
    }


def _random_list(items, fn):
    if not isinstance(items, list):
        raise TypeError
    return fn(items)


_CONSTANTS = {
    "math": {"pi"},
    "time": {"year", "month", "day", "hour", "minute", "second"},
}
_SPACES.update(
    {
        "math": {
            "abs": (1, 1, abs),
            "round": (1, 2, round),
            "floor": (1, 1, _math.floor),
            "ceil": (1, 1, _math.ceil),
            "sqrt": (1, 1, _math.sqrt),
            "pow": (2, 2, _math.pow),
            "min": (1, 256, min),
            "max": (1, 256, max),
            "sum": (1, 1, sum),
            "average": (1, 1, lambda a: sum(a) / len(a)),
        },
        "time": {
            "timestamp": (0, 0, lambda: int(_time.time())),
            "format": (2, 3, _format_date),
            "parse": (2, 3, _parse_date),
        },
        "random": {
            "choice": (1, 1, lambda a: _random_list(a, _random.choice)),
            "shuffle": (1, 1, lambda a: _random_list(a, _random.shuffle)),
            "float": (2, 2, _random.uniform),
            "boolean": (0, 0, lambda: bool(_random.getrandbits(1))),
        },
        "regex": _space_methods(
            ("match", "search", "replace", "findall"), _regex_call, (2, 2, 3, 2)
        ),
        "validate": _space_methods(
            ("email", "url", "phone", "username"), _validate, (1, 1, 1, 1)
        ),
        "uuid": {"generate": (0, 0, lambda: str(_uuid.uuid4()))},
        "base64": {
            "encode": (1, 1, lambda s: _b64.b64encode(s.encode()).decode("ascii")),
            "decode": (1, 1, lambda s: _b64.b64decode(s, validate=True).decode()),
        },
        "url": {
            "encode": (1, 1, lambda s: _url.quote(s, safe="")),
            "decode": (1, 1, lambda s: _url.unquote(s, errors="strict")),
        },
    }
)


def _delay(value, scale):
    if type(value) not in (float, int) or value < 0 or not _math.isfinite(value):
        raise ValueError("Некорректная задержка")
    return value / scale

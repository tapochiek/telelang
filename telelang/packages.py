"""Установка исходников TeleLang из публичных репозиториев GitHub."""

from __future__ import annotations

import os
import hashlib
import io
import json
import re
import shutil
import stat
import tempfile
import zipfile
import zlib
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from telelang.errors import TeleLangError

CACHE = ".telepackages"
MANIFEST = "tele.json"
LOCK = "tele.lock"
LIMIT = 16 * 1024 * 1024
REPO = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}")
REF = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}")
SHA = re.compile("[a-f0-9]{40}")


def _reserved(part):
    if hasattr(os.path, "isreserved"):
        return os.path.isreserved(part)
    return Path(part).is_reserved() if hasattr(Path, "is_reserved") else False


def _name(value: str) -> str:
    if not REPO.fullmatch(value) or value.endswith(".") or ".." in value:
        raise TeleLangError("Ожидается GitHub-пакет в формате owner/repository.")
    if any(_reserved(p) for p in value.split("/")):
        raise TeleLangError("Зарезервированное имя пакета.")
    return value.lower()


def _version(value: str) -> str:
    if not isinstance(value, str) or not REF.fullmatch(value) or ".." in value or value.endswith("."):
        raise TeleLangError("Некорректная версия пакета. Укажите тег, ветку или SHA.")
    return value


def _json(data: bytes, label: str) -> dict:
    def unique(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError
        return result

    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
        if isinstance(value, dict):
            return value
    except (ValueError, RecursionError):
        pass
    raise TeleLangError(f"Некорректный JSON в {label}.")


def _dependencies(data: bytes) -> dict[str, str]:
    doc = _json(data, MANIFEST)
    deps = doc.get("dependencies")
    if not isinstance(deps, dict):
        raise TeleLangError("В tele.json требуется объект dependencies.")
    result = {_name(name): _version(ref) for name, ref in deps.items()}
    if len(result) != len(deps):
        raise TeleLangError("Дублирующиеся имена зависимостей в tele.json.")
    return result


def _download(url: str) -> bytes:
    try:
        with urlopen(url, timeout=20) as response:
            data = response.read(LIMIT + 1)
    except HTTPError as exc:
        if exc.code in (404, 422):
            raise TeleLangError("Репозиторий или версия не найдены на GitHub.") from exc
        raise TeleLangError(f"Ошибка GitHub (HTTP {exc.code}).") from exc
    except (OSError, HTTPException) as exc:
        raise TeleLangError("Ошибка сети при загрузке с GitHub.") from exc
    if len(data) > LIMIT:
        raise TeleLangError("Слишком большой ответ GitHub.")
    return data


def _commit(name: str, ref: str) -> str:
    response = _download(f"https://api.github.com/repos/{name}/commits/{ref}")
    sha = _json(response, "GitHub").get("sha")
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise TeleLangError(f"GitHub не вернул SHA для {name}@{ref}.")
    return sha


def _unpack(data: bytes, dest: Path) -> None:
    """Не вызываем extractall и не переносим права, скрипты или ссылки из ZIP."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = archive.infolist()
            if len(files) > 4000 or sum(f.file_size for f in files) > 2 * LIMIT:
                raise TeleLangError("Превышены ограничения размера архива.")
            seen = set()
            prefix = None
            for item in files:
                path = item.orig_filename.removesuffix("/")
                parts = path.split("/")
                kind = stat.S_IFMT(item.external_attr >> 16)
                prefix = prefix or parts[0]
                if (parts[0] != prefix or len(parts) > 32 or len(path) > 512
                        or any(p in ("", ".", "..") or p.endswith((" ", ".")) or _reserved(p)
                               for p in parts)
                        or any(c in path for c in ("\\", ":", "\0"))
                        or kind not in (0, stat.S_IFREG, stat.S_IFDIR)
                        or item.flag_bits & 1 or path.casefold() in seen):
                    raise TeleLangError("Небезопасный путь, ссылка или дубликат в ZIP.")
                seen.add(path.casefold())
                if item.is_dir():
                    continue
                if len(parts) < 2:
                    raise TeleLangError("Ожидался архив GitHub с корневой папкой.")
                rel = Path(*parts[1:])
                if rel.suffix == ".tl" or rel == Path(MANIFEST):
                    target = dest / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as output:
                        content = archive.read(item)
                        content.decode("utf-8")
                        output.write(content)
    except (zipfile.BadZipFile, ValueError, RuntimeError, EOFError, zlib.error) as exc:
        raise TeleLangError("Повреждённый архив или неверная кодировка пакета.") from exc
    if not any(dest.rglob("*.tl")):
        raise TeleLangError("В пакете нет модулей .tl.")


def _digest(folder: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*"), key=lambda p: p.as_posix()):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise TeleLangError(f"Недопустимая ссылка или файл в {CACHE}.")
        if path.is_file():
            digest.update(path.relative_to(folder).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _read_lock(root: Path) -> dict:
    path = root / LOCK
    if path.is_symlink():
        raise TeleLangError("Недопустимая ссылка вместо tele.lock.")
    if not path.exists():
        return {}
    doc = _json(path.read_bytes(), LOCK)
    if doc.get("version") != 1 or not isinstance(doc.get("packages"), dict):
        raise TeleLangError("Неизвестный формат tele.lock.")
    for name, info in doc["packages"].items():
        if (_name(name) != name or not isinstance(info, dict)
                or not isinstance(info.get("sha"), str) or not SHA.fullmatch(info["sha"])
                or not isinstance(info.get("sha256"), str) or not re.fullmatch("[a-f0-9]{64}", info["sha256"])):
            raise TeleLangError("Повреждённый tele.lock.")
        _version(info.get("ref"))
    return doc["packages"]


def _installed(root: Path, lock: dict) -> dict:
    cache = root / CACHE
    found = {}
    if cache.exists():
        for owner in cache.iterdir():
            if owner.is_symlink() or not owner.is_dir() or not any(owner.iterdir()):
                raise TeleLangError(f"Посторонние файлы в {CACHE}.")
            for package in owner.iterdir():
                key = f"{owner.name}/{package.name}"
                if (package.is_symlink() or not package.is_dir() or key not in lock
                        or _digest(package) != lock[key]["sha256"]):
                    raise TeleLangError(f"Локальные изменения в {CACHE}/{key}. Сохраните их отдельно.")
                found[key] = lock[key]
    return found


def _stage(root: Path, stage: Path, deps: dict, lock: dict, installed: dict, update: bool) -> dict:
    result = {}
    pending = list(deps.items())
    total = 0
    while pending:
        name, ref = pending.pop()
        if name in result:
            if ref != result[name]["ref"]:
                raise TeleLangError(f"Конфликт версий {name}: {result[name]['ref']} и {ref}.")
            continue
        if len(result) >= 64:
            raise TeleLangError("Превышен лимит в 64 пакета.")
        previous = lock.get(name)
        pinned = previous and previous["ref"] == ref and not update
        sha = previous["sha"] if pinned else _commit(name, ref)
        dest = stage / CACHE / name
        if name in installed and installed[name]["sha"] == sha:
            shutil.copytree(root / CACHE / name, dest)
        else:
            _unpack(_download(f"https://codeload.github.com/{name}/zip/{sha}"), dest)
        total += sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
        if total > LIMIT * 4:
            raise TeleLangError("Суммарный размер пакетов превышает 64 МиБ.")
        digest = _digest(dest)
        if previous and sha == previous["sha"] and digest != previous["sha256"]:
            raise TeleLangError(f"Не совпадает контрольная сумма пакета {name}.")
        result[name] = dict(ref=ref, sha=sha, sha256=digest)
        manifest = dest / MANIFEST
        if manifest.is_file():
            pending.extend(_dependencies(manifest.read_bytes()).items())
    return result


def _publish(root: Path, stage: Path) -> None:
    backup = stage / "previous"
    backup.mkdir()
    changed = []
    try:
        for name in (CACHE, MANIFEST, LOCK):
            if (root / name).exists():
                (root / name).rename(backup / name)
            changed.append(name)
            (stage / name).rename(root / name)
    except OSError:
        for name in reversed(changed):
            if (root / name).exists():
                (root / name).rename(stage / name)
            if (backup / name).exists():
                (backup / name).rename(root / name)
        raise


def manage(root: Path, command: str, spec: str | None = None) -> None:
    for name in (CACHE, MANIFEST, LOCK):
        if (root / name).is_symlink():
            raise TeleLangError(f"Символьная ссылка вместо {name}.")
    original = {name: (root / name).read_bytes() if (root / name).exists() else None
                for name in (MANIFEST, LOCK)}
    lock = _read_lock(root)
    installed = _installed(root, lock)
    if command == "list":
        for name, item in sorted(installed.items()):
            print(f"{name}@{item['ref']}  {item['sha']}")
        if not installed:
            print("Нет установленных пакетов.")
        return

    manifest = root / MANIFEST
    if manifest.exists():
        raw = manifest.read_bytes()
        deps = _dependencies(raw)
        doc = _json(raw, MANIFEST)
    elif command == "install" and spec:
        deps, doc = {}, {}
    else:
        raise TeleLangError("Нет tele.json. Выполните tele install owner/repository.")
    if spec is not None:
        repo, sep, ref = spec.partition("@")
        name = _name(repo)
        if command == "uninstall":
            if sep or name not in deps:
                raise TeleLangError(f"{spec} не указан в прямых зависимостях.")
            del deps[name]
        else:
            deps[name] = _version(ref) if sep else "HEAD"

    with tempfile.TemporaryDirectory(dir=root, prefix=".tele-stage-") as tmp:
        stage = Path(tmp)
        (stage / CACHE).mkdir()
        result = _stage(root, stage, deps, lock, installed, command == "update")
        doc["dependencies"] = deps
        for name, data in [(MANIFEST, doc), (LOCK, dict(version=1, packages=result))]:
            (stage / name).write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
                                      encoding="utf-8")
        for name, contents in original.items():
            path = root / name
            if path.is_symlink() or (path.read_bytes() if path.exists() else None) != contents:
                raise TeleLangError(f"{name} изменён во время установки. Повторите команду.")
        if (root / CACHE).is_symlink() or _installed(root, lock) != installed:
            raise TeleLangError("Дерево зависимостей изменено во время установки.")
        _publish(root, stage)
    print(f"[OK] Установлено пакетов: {len(result)}.")


def package_path(root: Path, target: str) -> Path:
    """Разрешает pkg:owner/repo[/module.tl] только внутри установленного пакета."""
    parts = target.removeprefix("pkg:").split("/")
    name = _name("/".join(parts[:2]))
    base = root / CACHE / name
    tail = parts[2:] or ["main.tl"]
    if any(not p or p in (".", "..") or "\\" in p or ":" in p for p in tail):
        raise TeleLangError("Некорректный путь к модулю пакета.")
    if base.resolve() != base or not base.is_dir() or name not in _read_lock(root):
        raise TeleLangError(f"Пакет {name} не установлен. Выполните tele install {name}.")
    return base.joinpath(*tail)

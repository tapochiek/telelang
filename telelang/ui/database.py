"""Просмотр SQLite без выполнения произвольных запросов."""

from contextlib import closing
from pathlib import Path
import sqlite3
import time

PAGE = 25


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def browse(root: Path, params: dict) -> dict:
    path = root / "database" / "bot.db"
    if path.resolve() != path or any(Path(str(path) + ext).is_symlink() for ext in ("-wal", "-shm", "-journal")):
        raise ValueError
    if not path.is_file():
        return {"tables": []}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        deadline = time.monotonic() + 2
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        tables = [row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*' "
            "AND upper(sql) NOT LIKE 'CREATE VIRTUAL%' ORDER BY name"
        )]
        if not tables:
            return {"tables": []}
        table = params.get("table") or tables[0]
        page = params.get("page", 1)
        query = params.get("q", "")
        field = params.get("column", "")
        if (table not in tables or type(page) is not int or not 1 <= page <= 1000000
                or not isinstance(query, str) or len(query) > 256):
            raise ValueError
        columns = [{"name": name, "type": kind, "pk": bool(pk), "required": bool(required)}
                   for _, name, kind, required, _, pk in db.execute("SELECT * FROM pragma_table_info(?)", (table,))]
        names = [c["name"] for c in columns]
        if not names or len(names) > 256 or (field and field not in names):
            raise ValueError
        sql = " FROM " + _quote(table)
        args = []
        if query:
            search = [field] if field else names
            sql += " WHERE " + " OR ".join(f"instr(lower(CAST({_quote(c)} AS TEXT)), lower(?))" for c in search)
            args = [query] * len(search)
        total = db.execute("SELECT count(*)" + sql, args).fetchone()[0]
        projection = ", ".join(
            f"CASE typeof({_quote(c)}) WHEN 'blob' THEN '[BLOB]' WHEN 'text' THEN substr({_quote(c)},1,1024) "
            f"ELSE {_quote(c)} END" for c in names)
        rows = db.execute("SELECT " + projection + sql + " LIMIT ? OFFSET ?",
                          [*args, PAGE, PAGE * (page - 1)]).fetchall()
        return dict(tables=tables, table=table, columns=columns, rows=[list(row) for row in rows], total=total, page=page, size=PAGE)

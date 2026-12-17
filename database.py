"""Bounded read-only inspection for project databases and configured servers."""
from contextlib import closing
import os
import sqlite3
import time


def rows(cursor):
    def cell(value):
        if isinstance(value, bytes):
            return f"[{len(value)} bytes]"
        if isinstance(value, (int, float)) or value is None:
            return value
        return str(value)[:256]
    data = cursor.fetchmany(51)
    return {"columns": [d[0] for d in cursor.description][:32],
            "rows": [[cell(v) for v in row[:32]] for row in data[:50]],
            "more": len(data) > 50}


def inspect_sqlite(path, sql):
    if not path.is_file():
        raise ValueError("Database does not exist")
    with path.open("rb") as f:
        if f.read(16) != b"SQLite format 3\0":
            raise ValueError("Expected an SQLite database")
    sql = sql.strip() or "SELECT type,name,sql FROM sqlite_schema ORDER BY type,name"
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024 * 1024)
            db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 128)
            deadline = time.monotonic() + 3
            db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)

            def permit(op, arg, func, schema, origin):
                if op in (sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
                    return sqlite3.SQLITE_OK
                if op == sqlite3.SQLITE_FUNCTION and func.lower() in {
                    "count", "min", "max", "sum", "avg", "length", "lower", "upper", "like",
                    "date", "datetime", "coalesce", "substr", "round", "typeof", "quote"}:
                    return sqlite3.SQLITE_OK
                return sqlite3.SQLITE_DENY

            db.set_authorizer(permit)
            return rows(db.execute(sql))
    except sqlite3.Error as exc:
        raise ValueError(f"SQLite: {exc}") from None


def catalog(engine):
    # No user-supplied SQL on remote connections.
    sql = ("SELECT table_schema, table_name, column_name, data_type "
           "FROM information_schema.columns WHERE table_schema NOT IN "
           "('pg_catalog','information_schema','sys') ORDER BY 1,2,ordinal_position")
    if engine not in ("postgres", "sqlserver"):
        raise ValueError("Use postgres or sqlserver")
    dsn = os.getenv("ASSISTANT_" + engine.upper() + "_DSN")
    if not dsn:
        raise ValueError("No local DSN configured")
    try:
        if engine == "postgres":
            import psycopg
            conn = psycopg.connect(dsn, connect_timeout=6, options="-c statement_timeout=5000")
        else:
            import pyodbc
            conn = pyodbc.connect(dsn, timeout=6)
            conn.timeout = 5
        with closing(conn):
            cur = conn.cursor()
            cur.execute(sql)
            return rows(cur)
    except Exception as exc:
        raise ValueError(f"Catalog lookup failed ({type(exc).__name__}). Check driver and DSN.") from None

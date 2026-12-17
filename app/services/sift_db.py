"""Small database layer for SIFT.

Uses Postgres when DATABASE_URL is set, and SQLite otherwise (local dev and tests).
Tables are created on startup and on first use. Only accounts, hashed sessions,
hashed API keys, usage counters, feedback counts and contact form messages are
stored. Checked message text and links are never written to the database.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _sqlite_path() -> Path:
    configured = os.environ.get("SIFT_DB_PATH", "").strip()
    if configured:
        return Path(configured)
    return PROJECT_ROOT / "data" / "sift.sqlite3"


def database_url() -> str:
    raw = os.environ.get("DATABASE_URL", "").strip()
    if raw.startswith("postgres://"):
        raw = "postgresql://" + raw[len("postgres://") :]
    return raw


def is_postgres() -> bool:
    return database_url().startswith(("postgresql://", "postgresql+psycopg://"))


def backend_name() -> str:
    return "postgres" if is_postgres() else "sqlite"


class Result:
    def __init__(self, cursor: Any, postgres: bool) -> None:
        self._cursor = cursor
        self._postgres = postgres
        self.rowcount = cursor.rowcount if cursor.rowcount is not None else 0
        self.lastrowid = None if postgres else getattr(cursor, "lastrowid", None)

    def fetchone(self) -> dict[str, Any] | None:
        row = self._cursor.fetchone()
        if row is None:
            return None
        return dict(row) if not self._postgres else row

    def fetchall(self) -> list[dict[str, Any]]:
        rows = self._cursor.fetchall()
        if self._postgres:
            return list(rows)
        return [dict(row) for row in rows]


class Connection:
    def __init__(self, raw: Any, postgres: bool) -> None:
        self.raw = raw
        self.postgres = postgres

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> Result:
        if self.postgres:
            sql = sql.replace("?", "%s")
        cursor = self.raw.cursor()
        cursor.execute(sql, tuple(params))
        return Result(cursor, self.postgres)

    def insert(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> int:
        if self.postgres:
            result = self.execute(sql + " RETURNING id", params)
            row = result.fetchone()
            if not row:
                raise RuntimeError("Insert did not return an id.")
            return int(row["id"])
        result = self.execute(sql, params)
        return int(result.lastrowid)


@contextmanager
def connection() -> Iterator[Connection]:
    if is_postgres():
        import psycopg
        from psycopg.rows import dict_row

        raw = psycopg.connect(database_url(), row_factory=dict_row, connect_timeout=5)
        conn = Connection(raw, True)
        try:
            yield conn
            raw.commit()
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()
    else:
        path = _sqlite_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(path, timeout=10)
        raw.row_factory = sqlite3.Row
        conn = Connection(raw, False)
        try:
            yield conn
            raw.commit()
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()


def _pk(postgres: bool) -> str:
    return "SERIAL PRIMARY KEY" if postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"


def init_db() -> None:
    with connection() as conn:
        pg = conn.postgres
        pk = _pk(pg)
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS accounts (
                id {pk},
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                company_name TEXT NOT NULL,
                plan TEXT NOT NULL DEFAULT 'demo',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                account_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS api_keys (
                id {pk},
                key_hash TEXT NOT NULL UNIQUE,
                key_prefix TEXT NOT NULL,
                label TEXT NOT NULL,
                created_at TEXT NOT NULL,
                request_count INTEGER NOT NULL DEFAULT 0,
                last_used_at TEXT,
                account_id INTEGER,
                plan TEXT NOT NULL DEFAULT 'demo',
                revoked_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS key_usage (
                key_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                checks INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (key_id, day)
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS feedback (
                id {pk},
                helpful INTEGER NOT NULL,
                level TEXT NOT NULL DEFAULT '',
                mode TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS contact_messages (
                id {pk},
                name TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        # Additive migrations for older SQLite databases created before accounts existed.
        if pg:
            existing = {
                row["column_name"]
                for row in conn.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
                    ("api_keys",),
                ).fetchall()
            }
        else:
            existing = {row["name"] for row in conn.execute("PRAGMA table_info(api_keys)").fetchall()}
        migrations = [
            ("account_id", "INTEGER"),
            ("plan", "TEXT NOT NULL DEFAULT 'demo'"),
            ("revoked_at", "TEXT"),
        ]
        for column, decl in migrations:
            if column not in existing:
                conn.execute(f"ALTER TABLE api_keys ADD COLUMN {column} {decl}")

        conn.execute("CREATE INDEX IF NOT EXISTS idx_api_keys_account ON api_keys(account_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_key_usage_day ON key_usage(day)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_account ON sessions(account_id)")


def ping() -> bool:
    try:
        init_db()
        with connection() as conn:
            conn.execute("SELECT 1 AS ok").fetchone()
        return True
    except Exception:
        return False

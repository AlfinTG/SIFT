"""SQLite-backed API key store for SIFT's partner demo.

Only a SHA-256 hash of each key, its short prefix, an optional label, and usage
counters are stored. Submitted messages and analysis results are never stored.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
KEY_PREFIX = "sift_live_"
DEFAULT_KEY_RATE_LIMIT = 60


def db_path() -> Path:
    configured = os.environ.get("SIFT_DB_PATH", "").strip()
    if configured:
        return Path(configured)
    return PROJECT_ROOT / "data" / "sift.sqlite3"


def _connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with _connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS api_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_hash TEXT NOT NULL UNIQUE,
                key_prefix TEXT NOT NULL,
                label TEXT NOT NULL,
                created_at TEXT NOT NULL,
                request_count INTEGER NOT NULL DEFAULT 0,
                last_used_at TEXT
            )
            """
        )


def hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def issue_key(label: str = "demo") -> dict[str, Any]:
    init_db()
    cleaned = " ".join(label.split())[:60] or "demo"
    secret = KEY_PREFIX + secrets.token_urlsafe(24)
    prefix = secret[:16]
    created_at = datetime.now(timezone.utc).isoformat()
    with _connect() as connection:
        connection.execute(
            "INSERT INTO api_keys (key_hash, key_prefix, label, created_at) VALUES (?, ?, ?, ?)",
            (hash_key(secret), prefix, cleaned, created_at),
        )
    return {
        "api_key": secret,
        "key_prefix": prefix,
        "label": cleaned,
        "created_at": created_at,
        "limit_per_minute": DEFAULT_KEY_RATE_LIMIT,
    }


def verify_key(api_key: str) -> dict[str, Any] | None:
    candidate = (api_key or "").strip()
    if not candidate.startswith(KEY_PREFIX) or len(candidate) < 24:
        return None
    init_db()
    digest = hash_key(candidate)
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as connection:
        row = connection.execute(
            "SELECT id, key_prefix, label, created_at, request_count, last_used_at FROM api_keys WHERE key_hash = ?",
            (digest,),
        ).fetchone()
        if row is None:
            return None
        connection.execute(
            "UPDATE api_keys SET request_count = request_count + 1, last_used_at = ? WHERE id = ?",
            (now, row["id"]),
        )
    return {
        "key_prefix": row["key_prefix"],
        "label": row["label"],
        "created_at": row["created_at"],
        "request_count": row["request_count"] + 1,
        "last_used_at": now,
    }


def count_keys() -> int:
    init_db()
    with _connect() as connection:
        row = connection.execute("SELECT COUNT(*) AS total FROM api_keys").fetchone()
    return int(row["total"]) if row else 0

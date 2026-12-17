"""Database-backed API key store with plans, daily usage and rotation.

Only a SHA-256 hash of each key, its short prefix, label, plan, counters and
per-day usage are stored. Submitted messages and analysis results are never
stored here or anywhere else.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from app.services import sift_db as db
from app.services.plans import DEFAULT_DAILY_LIMIT, PLANS, plan_daily_limit, plan_label, plan_per_minute

KEY_PREFIX = "sift_live_"
DEFAULT_KEY_RATE_LIMIT = plan_per_minute("demo")


class KeyErrorForAccount(Exception):
    """Raised when an account asks for a key it does not own."""


def init_db() -> None:
    db.init_db()


def hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _seconds_to_utc_midnight() -> int:
    now = datetime.now(timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((tomorrow - now).total_seconds()))


def _generate_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(24)


def issue_key(label: str = "demo", account_id: int | None = None, plan: str = "demo") -> dict[str, Any]:
    init_db()
    cleaned = " ".join(label.split())[:60] or "demo"
    plan_code = plan if plan in PLANS else "demo"
    secret = _generate_key()
    prefix = secret[:16]
    created_at = datetime.now(timezone.utc).isoformat()
    with db.connection() as conn:
        key_id = conn.insert(
            "INSERT INTO api_keys (key_hash, key_prefix, label, created_at, account_id, plan) VALUES (?, ?, ?, ?, ?, ?)",
            (hash_key(secret), prefix, cleaned, created_at, account_id, plan_code),
        )
    return {
        "id": key_id,
        "api_key": secret,
        "key_prefix": prefix,
        "label": cleaned,
        "created_at": created_at,
        "plan": plan_code,
        "plan_label": plan_label(plan_code),
        "daily_limit_checks": plan_daily_limit(plan_code),
        "limit_per_minute": plan_per_minute(plan_code),
        "note": "Copy this key now. SIFT stores only a hash of it and cannot show it again.",
    }


def verify_key(api_key: str) -> dict[str, Any] | None:
    candidate = (api_key or "").strip()
    if not candidate.startswith(KEY_PREFIX) or len(candidate) < 24:
        return None
    init_db()
    digest = hash_key(candidate)
    now = datetime.now(timezone.utc).isoformat()
    with db.connection() as conn:
        row = conn.execute(
            "SELECT id, key_prefix, label, created_at, request_count, last_used_at, account_id, plan, revoked_at FROM api_keys WHERE key_hash = ?",
            (digest,),
        ).fetchone()
        if row is None:
            return None
        if row["revoked_at"]:
            return {
                "id": row["id"],
                "key_prefix": row["key_prefix"],
                "label": row["label"],
                "created_at": row["created_at"],
                "request_count": row["request_count"],
                "last_used_at": row["last_used_at"],
                "account_id": row["account_id"],
                "plan": row["plan"] or "demo",
                "revoked_at": row["revoked_at"],
                "revoked": True,
            }
        conn.execute(
            "UPDATE api_keys SET request_count = request_count + 1, last_used_at = ? WHERE id = ?",
            (now, row["id"]),
        )
    plan_code = row["plan"] or "demo"
    return {
        "id": row["id"],
        "key_prefix": row["key_prefix"],
        "label": row["label"],
        "created_at": row["created_at"],
        "request_count": row["request_count"] + 1,
        "last_used_at": now,
        "account_id": row["account_id"],
        "plan": plan_code,
        "revoked_at": None,
        "revoked": False,
    }


def reserve_daily_checks(key_info: dict[str, Any], count: int = 1) -> dict[str, Any]:
    """Check and reserve checks against the plan's daily limit.

    Accounts share one daily limit across all their keys. Standalone demo keys
    get their own daily limit. Per-key usage is always recorded per day so the
    account page and admin view can show real counts.
    """

    init_db()
    key_id = int(key_info["id"])
    account_id = key_info.get("account_id")
    plan_code = key_info.get("plan") or "demo"
    limit = plan_daily_limit(plan_code)
    day = _today()
    cost = max(1, int(count))
    with db.connection() as conn:
        if account_id is not None:
            row = conn.execute(
                "SELECT COALESCE(SUM(u.checks), 0) AS used FROM key_usage u JOIN api_keys k ON k.id = u.key_id WHERE k.account_id = ? AND u.day = ?",
                (account_id, day),
            ).fetchone()
        else:
            row = conn.execute("SELECT checks AS used FROM key_usage WHERE key_id = ? AND day = ?", (key_id, day)).fetchone()
        used = int(row["used"]) if row else 0
        if used + cost > limit:
            return {
                "allowed": False,
                "limit": limit,
                "used": used,
                "remaining": max(0, limit - used),
                "requested": cost,
                "day": day,
                "reset_seconds": _seconds_to_utc_midnight(),
                "plan": plan_code,
                "plan_label": plan_label(plan_code),
            }
        key_row = conn.execute("SELECT checks FROM key_usage WHERE key_id = ? AND day = ?", (key_id, day)).fetchone()
        if key_row:
            conn.execute("UPDATE key_usage SET checks = checks + ? WHERE key_id = ? AND day = ?", (cost, key_id, day))
        else:
            conn.execute("INSERT INTO key_usage (key_id, day, checks) VALUES (?, ?, ?)", (key_id, day, cost))
        new_used = used + cost
    return {
        "allowed": True,
        "limit": limit,
        "used": new_used,
        "remaining": max(0, limit - new_used),
        "requested": cost,
        "day": day,
        "reset_seconds": _seconds_to_utc_midnight(),
        "plan": plan_code,
        "plan_label": plan_label(plan_code),
    }


def get_key_today_checks(key_id: int, day: str | None = None) -> int:
    init_db()
    with db.connection() as conn:
        row = conn.execute("SELECT checks FROM key_usage WHERE key_id = ? AND day = ?", (key_id, day or _today())).fetchone()
    return int(row["checks"]) if row else 0


def list_keys_for_account(account_id: int) -> list[dict[str, Any]]:
    init_db()
    day = _today()
    with db.connection() as conn:
        rows = conn.execute(
            """
            SELECT k.id, k.key_prefix, k.label, k.plan, k.created_at, k.last_used_at,
                   k.request_count, k.revoked_at, COALESCE(u.checks, 0) AS today_checks
            FROM api_keys k
            LEFT JOIN key_usage u ON u.key_id = k.id AND u.day = ?
            WHERE k.account_id = ?
            ORDER BY (k.revoked_at IS NOT NULL), k.id DESC
            """,
            (day, account_id),
        ).fetchall()
    keys: list[dict[str, Any]] = []
    for row in rows:
        plan_code = row["plan"] or "demo"
        keys.append(
            {
                "id": row["id"],
                "key_prefix": row["key_prefix"],
                "label": row["label"],
                "plan": plan_code,
                "plan_label": plan_label(plan_code),
                "created_at": row["created_at"],
                "last_used_at": row["last_used_at"],
                "request_count": row["request_count"],
                "today_checks": int(row["today_checks"] or 0),
                "daily_limit": plan_daily_limit(plan_code),
                "revoked_at": row["revoked_at"],
            }
        )
    return keys


def rotate_key_for_account(account_id: int, key_id: int) -> dict[str, Any]:
    init_db()
    now = datetime.now(timezone.utc).isoformat()
    secret = _generate_key()
    prefix = secret[:16]
    with db.connection() as conn:
        row = conn.execute(
            "SELECT id, key_prefix, label, created_at, request_count, account_id, plan, revoked_at FROM api_keys WHERE id = ? AND account_id = ?",
            (key_id, account_id),
        ).fetchone()
        if row is None or row["revoked_at"]:
            raise KeyErrorForAccount("That key was not found or is already revoked.")
        plan_code = row["plan"] or "demo"
        conn.execute("UPDATE api_keys SET revoked_at = ? WHERE id = ?", (now, key_id))
        new_id = conn.insert(
            "INSERT INTO api_keys (key_hash, key_prefix, label, created_at, account_id, plan) VALUES (?, ?, ?, ?, ?, ?)",
            (hash_key(secret), prefix, row["label"], now, account_id, plan_code),
        )
    return {
        "id": new_id,
        "api_key": secret,
        "key_prefix": prefix,
        "label": row["label"],
        "created_at": now,
        "plan": plan_code,
        "plan_label": plan_label(plan_code),
        "daily_limit_checks": plan_daily_limit(plan_code),
        "limit_per_minute": plan_per_minute(plan_code),
        "rotated_from": key_id,
        "today_checks": 0,
        "request_count": 0,
        "last_used_at": None,
        "revoked_at": None,
        "note": "Copy this new key now. The old key stopped working. SIFT stores only a hash.",
    }


def revoke_key_for_account(account_id: int, key_id: int) -> dict[str, Any]:
    init_db()
    now = datetime.now(timezone.utc).isoformat()
    with db.connection() as conn:
        row = conn.execute(
            "SELECT id, key_prefix, label, revoked_at FROM api_keys WHERE id = ? AND account_id = ?",
            (key_id, account_id),
        ).fetchone()
        if row is None:
            raise KeyErrorForAccount("That key was not found.")
        if row["revoked_at"]:
            return {"ok": True, "id": row["id"], "key_prefix": row["key_prefix"], "already_revoked": True, "revoked_at": row["revoked_at"]}
        conn.execute("UPDATE api_keys SET revoked_at = ? WHERE id = ?", (now, key_id))
    return {"ok": True, "id": row["id"], "key_prefix": row["key_prefix"], "already_revoked": False, "revoked_at": now}


def update_account_keys_plan(account_id: int, plan: str) -> None:
    init_db()
    with db.connection() as conn:
        conn.execute("UPDATE api_keys SET plan = ? WHERE account_id = ? AND revoked_at IS NULL", (plan, account_id))


def count_keys(account_id: int | None = None) -> int:
    init_db()
    with db.connection() as conn:
        if account_id is None:
            row = conn.execute("SELECT COUNT(*) AS total FROM api_keys").fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) AS total FROM api_keys WHERE account_id = ?", (account_id,)).fetchone()
    return int(row["total"]) if row else 0


def account_usage_today(account_id: int, day: str | None = None) -> int:
    init_db()
    with db.connection() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(u.checks), 0) AS used FROM key_usage u JOIN api_keys k ON k.id = u.key_id WHERE k.account_id = ? AND u.day = ?",
            (account_id, day or _today()),
        ).fetchone()
    return int(row["used"]) if row else 0

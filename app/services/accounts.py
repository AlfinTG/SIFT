"""Accounts, password hashing, sessions and admin overview.

Passwords are hashed with scrypt and a per-account salt. Session tokens are
random values; only their SHA-256 hash is stored. API key operations live in
keystore.py. No checked message text is stored anywhere in these tables.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from app.services import keystore
from app.services import sift_db as db
from app.services.plans import DEFAULT_PLAN, PLANS, plan_daily_limit, plan_label

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SESSION_DAYS = 30
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


class AccountExistsError(Exception):
    pass


class InvalidPlanError(Exception):
    pass


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def valid_email(email: str) -> bool:
    cleaned = normalize_email(email)
    return 5 <= len(cleaned) <= 254 and bool(EMAIL_RE.match(cleaned))


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def serialize_account(row: dict[str, Any]) -> dict[str, Any]:
    plan_code = row["plan"] if row["plan"] in PLANS else DEFAULT_PLAN
    return {
        "id": row["id"],
        "email": row["email"],
        "company_name": row["company_name"],
        "plan": plan_code,
        "plan_label": plan_label(plan_code),
        "daily_limit": plan_daily_limit(plan_code),
        "created_at": row["created_at"],
    }


def create_account(email: str, password: str, company_name: str) -> dict[str, Any]:
    db.init_db()
    cleaned_email = normalize_email(email)
    cleaned_company = " ".join((company_name or "").split())[:120] or "My team"
    created_at = _now_iso()
    with db.connection() as conn:
        existing = conn.execute("SELECT id FROM accounts WHERE email = ?", (cleaned_email,)).fetchone()
        if existing:
            raise AccountExistsError("An account with this email already exists. Try signing in instead.")
        account_id = conn.insert(
            "INSERT INTO accounts (email, password_hash, company_name, plan, created_at) VALUES (?, ?, ?, ?, ?)",
            (cleaned_email, hash_password(password), cleaned_company, DEFAULT_PLAN, created_at),
        )
        row = conn.execute("SELECT id, email, company_name, plan, created_at FROM accounts WHERE id = ?", (account_id,)).fetchone()
    return serialize_account(row)


def authenticate(email: str, password: str) -> dict[str, Any] | None:
    db.init_db()
    cleaned_email = normalize_email(email)
    with db.connection() as conn:
        row = conn.execute(
            "SELECT id, email, company_name, plan, created_at, password_hash FROM accounts WHERE email = ?",
            (cleaned_email,),
        ).fetchone()
    if row is None or not verify_password(password, row["password_hash"]):
        return None
    return serialize_account(row)


def get_account(account_id: int) -> dict[str, Any] | None:
    db.init_db()
    with db.connection() as conn:
        row = conn.execute("SELECT id, email, company_name, plan, created_at FROM accounts WHERE id = ?", (account_id,)).fetchone()
    return serialize_account(row) if row else None


def create_session(account_id: int) -> str:
    db.init_db()
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=SESSION_DAYS)
    with db.connection() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now.isoformat(),))
        conn.execute(
            "INSERT INTO sessions (token_hash, account_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (hashlib.sha256(token.encode("utf-8")).hexdigest(), account_id, now.isoformat(), expires.isoformat()),
        )
    return token


def get_session_account(token: str) -> dict[str, Any] | None:
    if not token or len(token) < 20:
        return None
    db.init_db()
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with db.connection() as conn:
        row = conn.execute(
            """
            SELECT s.expires_at, a.id, a.email, a.company_name, a.plan, a.created_at
            FROM sessions s JOIN accounts a ON a.id = s.account_id
            WHERE s.token_hash = ?
            """,
            (digest,),
        ).fetchone()
        if row is None:
            return None
        try:
            expires = datetime.fromisoformat(row["expires_at"])
        except Exception:
            expires = None
        if expires is None or expires <= datetime.now(timezone.utc):
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (digest,))
            return None
    return serialize_account(row)


def delete_session(token: str) -> None:
    if not token:
        return
    db.init_db()
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with db.connection() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (digest,))


def update_plan(account_id: int, plan: str) -> dict[str, Any] | None:
    if plan not in PLANS:
        raise InvalidPlanError("Choose one of the listed plans: Free demo, Starter or Growth.")
    db.init_db()
    with db.connection() as conn:
        conn.execute("UPDATE accounts SET plan = ? WHERE id = ?", (plan, account_id))
    keystore.update_account_keys_plan(account_id, plan)
    return get_account(account_id)


def save_feedback(helpful: bool, level: str, mode: str) -> None:
    db.init_db()
    clean_level = "".join(ch for ch in (level or "") if ch.isalnum() or ch == "_")[:32]
    clean_mode = "".join(ch for ch in (mode or "") if ch.isalnum() or ch == "_")[:16]
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO feedback (helpful, level, mode, created_at) VALUES (?, ?, ?, ?)",
            (1 if helpful else 0, clean_level, clean_mode, _now_iso()),
        )


def save_contact_message(name: str, email: str, message: str) -> int:
    db.init_db()
    clean_name = " ".join((name or "").split())[:100]
    clean_email = normalize_email(email)[:254]
    clean_message = (message or "").strip()[:5000]
    with db.connection() as conn:
        return conn.insert(
            "INSERT INTO contact_messages (name, email, message, created_at) VALUES (?, ?, ?, ?)",
            (clean_name, clean_email, clean_message, _now_iso()),
        )


def admin_overview() -> dict[str, Any]:
    db.init_db()
    with db.connection() as conn:
        account_rows = conn.execute(
            """
            SELECT a.id, a.email, a.company_name, a.plan, a.created_at,
                   (SELECT COUNT(*) FROM api_keys k WHERE k.account_id = a.id) AS key_count,
                   (SELECT COUNT(*) FROM api_keys k WHERE k.account_id = a.id AND k.revoked_at IS NULL) AS active_key_count
            FROM accounts a
            ORDER BY a.id DESC
            """
        ).fetchall()
        total_keys = conn.execute("SELECT COUNT(*) AS total FROM api_keys").fetchone()
        active_keys = conn.execute("SELECT COUNT(*) AS total FROM api_keys WHERE revoked_at IS NULL").fetchone()
        daily_rows = conn.execute(
            "SELECT day, COALESCE(SUM(checks), 0) AS checks FROM key_usage GROUP BY day ORDER BY day DESC LIMIT 14"
        ).fetchall()
        feedback_rows = conn.execute("SELECT helpful, COUNT(*) AS total FROM feedback GROUP BY helpful").fetchall()
        contact_rows = conn.execute(
            "SELECT id, name, email, message, created_at FROM contact_messages ORDER BY id DESC LIMIT 20"
        ).fetchall()
    accounts = [
        {
            "id": row["id"],
            "email": row["email"],
            "company_name": row["company_name"],
            "plan": row["plan"],
            "plan_label": plan_label(row["plan"]),
            "daily_limit": plan_daily_limit(row["plan"]),
            "created_at": row["created_at"],
            "key_count": int(row["key_count"]),
            "active_key_count": int(row["active_key_count"]),
        }
        for row in account_rows
    ]
    feedback = {"up": 0, "down": 0}
    for row in feedback_rows:
        feedback["up" if row["helpful"] else "down"] = int(row["total"])
    return {
        "totals": {
            "accounts": len(accounts),
            "keys": int(total_keys["total"]) if total_keys else 0,
            "active_keys": int(active_keys["total"]) if active_keys else 0,
            "contact_messages": len(contact_rows),
        },
        "accounts": accounts,
        "daily_totals": [{"day": row["day"], "checks": int(row["checks"])} for row in daily_rows],
        "feedback": feedback,
        "contact_messages": contact_rows,
    }

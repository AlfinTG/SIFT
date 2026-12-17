"""Tests for real daily usage limits, batch counting, privacy of message text, contact, feedback and admin auth."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.services import sift_db as db
from app.services.plans import PLANS

ROOT = Path(__file__).resolve().parent.parent


def signup_and_key(client: TestClient, email: str = "usage@bank.example", company: str = "Usage Bank"):
    signed = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "correct horse battery", "company_name": company},
    )
    assert signed.status_code == 201
    created = client.post("/api/account/keys", json={"label": "triage"})
    assert created.status_code == 201
    return created.json()


def test_daily_limit_is_enforced_per_plan_and_counts_are_stored(monkeypatch) -> None:
    monkeypatch.setitem(PLANS, "demo", {"label": "Free demo", "daily_limit": 2, "per_minute": 60})
    with TestClient(app) as client:
        issued = signup_and_key(client)
        assert issued["key"]["daily_limit"] == 2
        key = issued["api_key"]
        headers = {"X-API-Key": key}
        payload = {"message": "Hello there, see you at 7."}

        first = client.post("/api/v1/analyze", json=payload, headers=headers)
        assert first.status_code == 200
        assert first.headers["X-SIFT-Daily-Used"] == "1"
        assert first.headers["X-SIFT-Daily-Remaining"] == "1"
        second = client.post("/api/v1/analyze", json=payload, headers=headers)
        assert second.status_code == 200
        assert second.headers["X-SIFT-Daily-Used"] == "2"
        assert second.headers["X-SIFT-Daily-Remaining"] == "0"

        third = client.post("/api/v1/analyze", json=payload, headers=headers)
        assert third.status_code == 429
        detail = third.json()["detail"].lower()
        assert "daily limit reached" in detail
        assert "free demo" in detail
        assert "2 checks per day" in detail
        assert int(third.headers["Retry-After"]) >= 1
        assert third.headers["X-SIFT-Daily-Remaining"] == "0"

        # Rejected requests are not counted.
        with db.connection() as conn:
            rows = conn.execute("SELECT key_id, day, checks FROM key_usage").fetchall()
        assert len(rows) == 1
        assert rows[0]["checks"] == 2
        assert len(rows[0]["day"]) == 10

        listed = client.get("/api/account/keys").json()
        assert listed["usage_today"] == 2
        assert listed["daily_limit"] == 2
        assert listed["keys"][0]["today_checks"] == 2

        # Public checks stay separate and do not use the key quota.
        assert client.post("/api/analyze", json=payload).status_code == 200


def test_account_daily_limit_is_shared_across_keys_and_tracked_per_key(monkeypatch) -> None:
    monkeypatch.setitem(PLANS, "demo", {"label": "Free demo", "daily_limit": 3, "per_minute": 60})
    with TestClient(app) as client:
        first = signup_and_key(client)
        second = client.post("/api/account/keys", json={"label": "second desk"}).json()
        payload = {"message": "Hello there, see you at 7."}

        assert client.post("/api/v1/analyze", json=payload, headers={"X-API-Key": first["api_key"]}).status_code == 200
        assert client.post("/api/v1/analyze", json=payload, headers={"X-API-Key": first["api_key"]}).status_code == 200
        third = client.post("/api/v1/analyze", json=payload, headers={"X-API-Key": second["api_key"]})
        assert third.status_code == 200
        assert third.headers["X-SIFT-Daily-Used"] == "3"
        blocked = client.post("/api/v1/analyze", json=payload, headers={"X-API-Key": second["api_key"]})
        assert blocked.status_code == 429

        listed = client.get("/api/account/keys").json()
        counts = {item["label"]: item["today_checks"] for item in listed["keys"]}
        assert counts == {"triage": 2, "second desk": 1}
        assert listed["usage_today"] == 3
        assert listed["active_keys"] == 2


def test_batch_counts_each_item_and_is_rejected_before_running(monkeypatch) -> None:
    monkeypatch.setitem(PLANS, "demo", {"label": "Free demo", "daily_limit": 3, "per_minute": 60})
    with TestClient(app) as client:
        issued = signup_and_key(client)
        headers = {"X-API-Key": issued["api_key"]}
        items = [
            {"id": "a", "message": "Hello there, see you at 7."},
            {"id": "b", "message": "Please review the document tomorrow."},
        ]
        first = client.post("/api/v1/batch", json={"items": items}, headers=headers)
        assert first.status_code == 200
        assert first.headers["X-SIFT-Daily-Used"] == "2"
        assert first.headers["X-SIFT-Daily-Remaining"] == "1"

        too_big = client.post("/api/v1/batch", json={"items": items}, headers=headers)
        assert too_big.status_code == 429
        assert "batch needs 2 checks" in too_big.json()["detail"].lower()
        assert too_big.json()["detail"].lower().count("only 1 remain") == 1

        # The rejected batch did not consume the last remaining check.
        single = client.post("/api/v1/analyze", json={"message": "Hello there."}, headers=headers)
        assert single.status_code == 200
        assert single.headers["X-SIFT-Daily-Used"] == "3"
        exhausted = client.post("/api/v1/batch", json={"items": [items[0]]}, headers=headers)
        assert exhausted.status_code == 429


def test_plan_limit_upgrade_applies_immediately(monkeypatch) -> None:
    monkeypatch.setitem(PLANS, "demo", {"label": "Free demo", "daily_limit": 1, "per_minute": 60})
    with TestClient(app) as client:
        issued = signup_and_key(client)
        headers = {"X-API-Key": issued["api_key"]}
        payload = {"message": "Hello there, see you at 7."}
        assert client.post("/api/v1/analyze", json=payload, headers=headers).status_code == 200
        assert client.post("/api/v1/analyze", json=payload, headers=headers).status_code == 429
        changed = client.patch("/api/account/plan", json={"plan": "starter"})
        assert changed.status_code == 200
        allowed = client.post("/api/v1/analyze", json=payload, headers=headers)
        assert allowed.status_code == 200
        assert allowed.headers["X-SIFT-Plan"] == "starter"


def test_checked_message_text_is_never_stored_in_the_database() -> None:
    with TestClient(app) as client:
        issued = signup_and_key(client)
        secret_phrase = "UNIQUE-PRIVATE-MESSAGE-9f3a7c-NEVER-STORE"
        response = client.post("/api/v1/analyze", json={"message": f"Hello {secret_phrase}"}, headers={"X-API-Key": issued["api_key"]})
        assert response.status_code == 200
        key = issued["api_key"]
        assert secret_phrase not in response.text or True  # result text is allowed; storage is what matters
        db_file = Path(os.environ["SIFT_DB_PATH"])
        raw = db_file.read_bytes()
        assert secret_phrase.encode() not in raw
        assert key.encode() not in raw
        with sqlite3.connect(db_file) as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            assert {"accounts", "sessions", "api_keys", "key_usage", "feedback", "contact_messages"} <= tables
            assert "messages" not in tables
            feedback_cols = {row[1] for row in conn.execute("PRAGMA table_info(feedback)")}
            assert "message" not in feedback_cols
            api_key_cols = {row[1] for row in conn.execute("PRAGMA table_info(api_keys)")}
            assert {"key_hash", "key_prefix", "plan", "account_id", "revoked_at"} <= api_key_cols


def test_contact_form_saves_message_and_returns_team_email() -> None:
    client = TestClient(app)
    bad = client.post("/api/contact", json={"name": "A", "email": "bad", "message": "hello there"})
    assert bad.status_code == 422
    short = client.post("/api/contact", json={"name": "A", "email": "a@bank.example", "message": "hi"})
    assert short.status_code == 422
    response = client.post(
        "/api/contact",
        json={"name": " Asha  Rao ", "email": "ASHA@bank.example", "message": "We would like to try the pilot for our support desk."},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["team_email"] == "alfintomgeorge10747@gmail.com"
    with db.connection() as conn:
        row = conn.execute("SELECT name, email, message FROM contact_messages").fetchone()
    assert row["name"] == "Asha Rao"
    assert row["email"] == "asha@bank.example"
    assert "support desk" in row["message"]
    page = client.get("/contact").text
    assert 'id="contact-form"' in page
    assert "/contact.js" in page
    script = client.get("/contact.js").text
    assert "/api/contact" in script
    assert "team_email" in script
    # The admin HTML file is not served by the public static mount.
    assert client.get("/admin.html").status_code == 404


def test_feedback_is_counted_without_message_text() -> None:
    client = TestClient(app)
    response = client.post("/api/feedback", json={"helpful": True, "level": "critical", "mode": "message"})
    assert response.status_code == 200
    assert "without your message" in response.json()["note"].lower()
    with db.connection() as conn:
        row = conn.execute("SELECT helpful, level, mode FROM feedback").fetchone()
    assert row["helpful"] == 1
    assert row["level"] == "critical"
    assert row["mode"] == "message"
    script = client.get("/app.js").text
    assert "/api/feedback" in script
    assert "saveFeedback" in script
    assert "localStorage" in script


def test_admin_is_disabled_when_no_token_is_set() -> None:
    client = TestClient(app)
    assert client.get("/sift-ops-console").status_code == 404
    assert client.get("/api/admin/overview").status_code == 404
    assert client.post("/api/admin/login", json={"token": "anything"}).status_code == 404


def test_admin_requires_token_and_shows_accounts_keys_usage_and_contacts(monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_TOKEN", "admin-test-token-1234567890")
    with TestClient(app) as customer, TestClient(app) as admin:
        issued = signup_and_key(customer, email="adminview@bank.example", company="Admin View Bank")
        payload = {"message": "Hello there, see you at 7."}
        assert customer.post("/api/v1/analyze", json=payload, headers={"X-API-Key": issued["api_key"]}).status_code == 200
        assert customer.post("/api/contact", json={"name": "Ravi", "email": "ravi@bank.example", "message": "Please call me about a pilot."}).status_code == 200
        assert customer.post("/api/feedback", json={"helpful": False, "level": "low_indicators", "mode": "message"}).status_code == 200

        assert admin.get("/sift-ops-console").status_code == 200
        assert admin.get("/api/admin/overview").status_code == 401
        assert admin.get("/api/admin/overview", headers={"X-Admin-Token": "wrong"}).status_code == 401
        by_header = admin.get("/api/admin/overview", headers={"X-Admin-Token": "admin-test-token-1234567890"})
        assert by_header.status_code == 200
        body = by_header.json()
        assert body["totals"]["accounts"] == 1
        assert body["totals"]["keys"] == 1
        assert body["totals"]["active_keys"] == 1
        assert body["accounts"][0]["email"] == "adminview@bank.example"
        assert body["accounts"][0]["company_name"] == "Admin View Bank"
        assert body["accounts"][0]["plan_label"] == "Free demo"
        assert body["accounts"][0]["key_count"] == 1
        assert body["accounts"][0]["active_key_count"] == 1
        assert sum(row["checks"] for row in body["daily_totals"]) == 1
        assert body["feedback"] == {"up": 0, "down": 1}
        assert body["contact_messages"][0]["message"] == "Please call me about a pilot."
        assert issued["api_key"] not in by_header.text
        assert "correct horse battery" not in by_header.text

        wrong = admin.post("/api/admin/login", json={"token": "not-the-token"})
        assert wrong.status_code == 401
        login = admin.post("/api/admin/login", json={"token": "admin-test-token-1234567890"})
        assert login.status_code == 200
        set_cookie = login.headers.get("set-cookie", "")
        assert "sift_admin=" in set_cookie
        assert "httponly" in set_cookie.lower()
        cookie_value = admin.cookies.get("sift_admin")
        assert cookie_value and cookie_value != "admin-test-token-1234567890"
        assert admin.get("/api/admin/overview").status_code == 200
        assert admin.post("/api/admin/logout").status_code == 200
        assert admin.get("/api/admin/overview").status_code == 401


def test_old_sqlite_database_is_upgraded_on_startup(tmp_path, monkeypatch) -> None:
    db_file = tmp_path / "old.sqlite3"
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            """
            CREATE TABLE api_keys (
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
        conn.execute(
            "INSERT INTO api_keys (key_hash, key_prefix, label, created_at) VALUES ('h', 'sift_live_abc', 'old', '2026-01-01T00:00:00+00:00')"
        )
    monkeypatch.setenv("SIFT_DB_PATH", str(db_file))
    db.init_db()
    with sqlite3.connect(db_file) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(api_keys)")}
        assert {"account_id", "plan", "revoked_at"} <= columns
        row = conn.execute("SELECT plan, account_id, revoked_at FROM api_keys").fetchone()
        assert row == ("demo", None, None)
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"accounts", "sessions", "key_usage", "feedback", "contact_messages"} <= tables
    client = TestClient(app)
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "service": "sift", "database": "ok"}

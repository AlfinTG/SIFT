"""Tests for accounts, sessions, password hashing and account API key management."""

from __future__ import annotations

import hashlib
import sqlite3

from fastapi.testclient import TestClient

from app.main import app
from app.services import sift_db as db


def signup(client: TestClient, email: str = "ops@bank.example", password: str = "correct horse battery", company: str = "Acme Bank"):
    return client.post(
        "/api/auth/signup",
        json={"email": email, "password": password, "company_name": company},
    )


def test_signup_sets_secure_cookie_stores_hash_and_login_logout_work(tmp_path) -> None:
    with TestClient(app) as client:
        response = signup(client, email="Ops@Bank.Example")
        assert response.status_code == 201
        body = response.json()
        assert body["email"] == "ops@bank.example"
        assert body["company_name"] == "Acme Bank"
        assert body["plan"] == "demo"
        assert body["plan_label"] == "Free demo"
        assert body["daily_limit"] == 100
        assert "password" not in body
        assert "password_hash" not in body

        set_cookie = response.headers.get("set-cookie", "")
        assert "sift_session=" in set_cookie
        assert "httponly" in set_cookie.lower()
        assert "samesite=lax" in set_cookie.lower()
        assert "path=/" in set_cookie.lower()

        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == "ops@bank.example"

        # Password is a salted scrypt hash; session token is stored hashed only.
        cookie_value = client.cookies.get("sift_session")
        assert cookie_value
        with db.connection() as conn:
            account_row = conn.execute("SELECT email, password_hash FROM accounts WHERE email = ?", ("ops@bank.example",)).fetchone()
            session_row = conn.execute("SELECT token_hash, account_id FROM sessions").fetchone()
        assert account_row is not None
        assert account_row["password_hash"].startswith("scrypt$")
        assert "correct horse battery" not in account_row["password_hash"]
        assert session_row is not None
        assert session_row["token_hash"] == hashlib.sha256(cookie_value.encode()).hexdigest()
        assert session_row["token_hash"] != cookie_value

        # Duplicate sign-up is refused with a friendly 409.
        other = TestClient(app)
        duplicate = signup(other)
        assert duplicate.status_code == 409
        assert "already exists" in duplicate.json()["detail"].lower()

        # Logout deletes the session on the server and clears the cookie.
        logout = client.post("/api/auth/logout")
        assert logout.status_code == 200
        assert logout.json()["ok"] is True
        assert client.get("/api/auth/me").status_code == 401
        with db.connection() as conn:
            assert conn.execute("SELECT COUNT(*) AS total FROM sessions").fetchone()["total"] == 0

        # Wrong password gives a generic error, not an email hint.
        wrong = client.post("/api/auth/login", json={"email": "ops@bank.example", "password": "wrong password"})
        assert wrong.status_code == 401
        assert wrong.json()["detail"] == "Email or password is incorrect."
        missing = client.post("/api/auth/login", json={"email": "nobody@bank.example", "password": "wrong password"})
        assert missing.status_code == 401
        assert missing.json()["detail"] == "Email or password is incorrect."

        good = client.post("/api/auth/login", json={"email": "OPS@bank.example", "password": "correct horse battery"})
        assert good.status_code == 200
        assert client.get("/api/auth/me").status_code == 200


def test_signup_validation_rejects_short_password_bad_email_and_blank_company() -> None:
    client = TestClient(app)
    short = signup(client, password="short", email="valid@bank.example", company="Bank")
    assert short.status_code == 422
    bad_email = signup(client, email="not-an-email", password="long enough password", company="Bank")
    assert bad_email.status_code == 422
    blank_company = signup(client, email="valid2@bank.example", password="long enough password", company="   ")
    assert blank_company.status_code == 422
    good_password = signup(client, email="valid3@bank.example", password="long enough password", company="  Small   Team ")
    assert good_password.status_code == 201
    assert good_password.json()["company_name"] == "Small Team"


def test_secure_cookie_when_https_forwarded(monkeypatch) -> None:
    monkeypatch.setenv("SIFT_COOKIE_SECURE", "auto")
    client = TestClient(app, base_url="https://testserver")
    response = signup(client, email="https@bank.example")
    assert response.status_code == 201
    set_cookie = response.headers.get("set-cookie", "").lower()
    assert "secure" in set_cookie
    assert "httponly" in set_cookie


def test_account_key_create_list_use_rotate_and_revoke() -> None:
    with TestClient(app) as client:
        assert signup(client).status_code == 201

        created = client.post("/api/account/keys", json={"label": "support desk"})
        assert created.status_code == 201
        issued = created.json()
        old_key = issued["api_key"]
        key_id = issued["key"]["id"]
        assert old_key.startswith("sift_live_")
        assert issued["key"]["label"] == "support desk"
        assert issued["key"]["plan"] == "demo"
        assert issued["key"]["daily_limit"] == 100
        assert "hash" in issued["note"].lower()

        listed = client.get("/api/account/keys")
        assert listed.status_code == 200
        data = listed.json()
        assert data["active_keys"] == 1
        assert data["usage_today"] == 0
        assert data["daily_limit"] == 100
        assert len(data["keys"]) == 1
        assert data["keys"][0]["today_checks"] == 0
        assert "api_key" not in data["keys"][0]

        payload = {"message": "Hello there, see you at 7."}
        used = client.post("/api/v1/analyze", json=payload, headers={"X-API-Key": old_key})
        assert used.status_code == 200
        assert used.headers["X-SIFT-Plan"] == "demo"
        assert used.headers["X-SIFT-Daily-Limit"] == "100"
        assert used.headers["X-SIFT-Daily-Used"] == "1"
        assert used.headers["X-SIFT-Daily-Remaining"] == "99"

        listed_after = client.get("/api/account/keys").json()
        assert listed_after["usage_today"] == 1
        assert listed_after["keys"][0]["today_checks"] == 1
        assert listed_after["keys"][0]["request_count"] == 1

        rotated = client.post(f"/api/account/keys/{key_id}/rotate")
        assert rotated.status_code == 200
        rotated_body = rotated.json()
        new_key = rotated_body["api_key"]
        new_key_id = rotated_body["key"]["id"]
        assert new_key != old_key
        assert rotated_body["rotated_from"] == key_id

        old_attempt = client.post("/api/v1/analyze", json=payload, headers={"X-API-Key": old_key})
        assert old_attempt.status_code == 401
        assert "revoked" in old_attempt.json()["detail"].lower()
        new_attempt = client.post("/api/v1/analyze", json=payload, headers={"X-API-Key": new_key})
        assert new_attempt.status_code == 200
        assert new_attempt.headers["X-SIFT-Daily-Used"] == "2"

        listed_rotated = client.get("/api/account/keys").json()
        assert listed_rotated["active_keys"] == 1
        revoked_rows = [key for key in listed_rotated["keys"] if key["revoked_at"]]
        assert len(revoked_rows) == 1 and revoked_rows[0]["id"] == key_id

        # Cannot rotate the old key again.
        again = client.post(f"/api/account/keys/{key_id}/rotate")
        assert again.status_code == 404

        revoked = client.post(f"/api/account/keys/{new_key_id}/revoke")
        assert revoked.status_code == 200
        assert revoked.json()["ok"] is True
        assert revoked.json()["already_revoked"] is False
        dead = client.post("/api/v1/analyze", json=payload, headers={"X-API-Key": new_key})
        assert dead.status_code == 401
        second_revoke = client.post(f"/api/account/keys/{new_key_id}/revoke")
        assert second_revoke.status_code == 200
        assert second_revoke.json()["already_revoked"] is True
        assert client.get("/api/account/keys").json()["active_keys"] == 0


def test_account_key_operations_are_scoped_to_the_owner() -> None:
    with TestClient(app) as owner, TestClient(app) as other:
        assert signup(owner, email="owner@bank.example").status_code == 201
        assert signup(other, email="other@bank.example", company="Other Bank").status_code == 201
        key_id = owner.post("/api/account/keys", json={"label": "mine"}).json()["key"]["id"]
        assert other.post(f"/api/account/keys/{key_id}/rotate").status_code == 404
        assert other.post(f"/api/account/keys/{key_id}/revoke").status_code == 404
        assert other.get("/api/account/keys").json()["active_keys"] == 0


def test_plan_label_update_changes_limit_and_active_keys() -> None:
    with TestClient(app) as client:
        assert signup(client).status_code == 201
        key = client.post("/api/account/keys", json={"label": "pilot"}).json()
        response = client.patch("/api/account/plan", json={"plan": "starter"})
        assert response.status_code == 200
        body = response.json()
        assert body["plan"] == "starter"
        assert body["plan_label"] == "Starter"
        assert body["daily_limit"] == 2000
        used = client.post("/api/v1/analyze", json={"message": "Hello there."}, headers={"X-API-Key": key["api_key"]})
        assert used.status_code == 200
        assert used.headers["X-SIFT-Plan"] == "starter"
        assert used.headers["X-SIFT-Daily-Limit"] == "2000"
        listed = client.get("/api/account/keys").json()
        assert listed["daily_limit"] == 2000
        assert listed["keys"][0]["plan"] == "starter"
        growth = client.patch("/api/account/plan", json={"plan": "growth"})
        assert growth.status_code == 200
        assert growth.json()["daily_limit"] == 20000
        invalid = client.patch("/api/account/plan", json={"plan": "enterprise"})
        assert invalid.status_code == 422


def test_account_endpoints_require_sign_in_and_account_page_is_served() -> None:
    client = TestClient(app)
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/account/keys").status_code == 401
    assert client.post("/api/account/keys", json={"label": "x"}).status_code == 401
    page = client.get("/account")
    assert page.status_code == 200
    assert "/account.js" in page.text
    assert "Free demo" in page.text and "Starter" in page.text and "Growth" in page.text
    assert "no payment" in page.text.lower()

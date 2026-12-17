"""Tests for the public launch pages and operational docs."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parent.parent


def test_launch_pages_are_served_with_honest_content() -> None:
    client = TestClient(app)
    pricing = client.get("/pricing")
    assert pricing.status_code == 200
    assert "text/html" in pricing.headers["content-type"]
    text = pricing.text
    assert "Free demo" in text and "Starter" in text and "Growth" in text
    assert "100 checks" in text and "2,000 checks" in text and "20,000 checks" in text
    assert "No payment" in text or "no payment" in text.lower()
    assert "Razorpay" in text and "Stripe" in text
    assert "checkout is not wired" in text.lower() or "not wired in yet" in text.lower()
    for phrase in ("lorem ipsum", "trusted by", "testimonial", "fake customers"):
        assert phrase not in text.lower()

    terms = client.get("/terms")
    assert terms.status_code == 200
    assert "Terms of Service" in terms.text
    assert "Alfin Tom George" in terms.text
    assert "not a bank" in terms.text.lower()
    assert "cybercrime.gov.in" in terms.text and "tel:1930" in terms.text

    security = client.get("/security")
    assert security.status_code == 200
    assert "scrypt" in security.text
    assert "Rotate" in security.text or "rotate" in security.text
    assert "is not certified" in security.text.lower()
    assert "docs/SECURITY.md" in security.text
    assert "alfintomgeorge10747@gmail.com" in security.text

    privacy = client.get("/privacy").text
    assert "does not store" in privacy
    assert "salted scrypt hash" in privacy.lower()
    assert "Postgres" in privacy
    assert "contact_messages" not in privacy or "Contact form messages" in privacy
    assert "99.28%" in privacy


def test_account_and_admin_scripts_are_safe_and_present() -> None:
    client = TestClient(app)
    account_script = client.get("/account.js")
    assert account_script.status_code == 200
    script = account_script.text
    assert "/api/auth/signup" in script
    assert "/api/auth/login" in script
    assert "/api/auth/logout" in script
    assert "/api/account/keys" in script
    assert "/rotate" in script and "/revoke" in script
    assert "/api/account/plan" in script
    assert ".innerHTML" not in script
    admin_script = client.get("/admin.js").text
    assert "/api/admin/login" in admin_script
    assert "/api/admin/overview" in admin_script
    assert ".innerHTML" not in admin_script
    contact_script = client.get("/contact.js").text
    assert "/api/contact" in contact_script
    assert ".innerHTML" not in contact_script
    assert client.get("/account.css").status_code == 200
    page = client.get("/account").text
    assert "/account.css" in page
    assert "Create account" in page
    assert "Rotate" not in page  # buttons are built by account.js with the key list


def test_ops_docs_and_render_config_exist_and_cover_required_steps() -> None:
    render = (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "DATABASE_URL" in render
    assert "fromDatabase" in render
    assert "sift-db" in render
    assert "ADMIN_TOKEN" in render
    assert "SIFT_COOKIE_SECURE" in render
    assert "healthCheckPath: /api/health" in render
    assert "uvicorn app.main:app --host 0.0.0.0 --port $PORT" in render

    deployment = (ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8")
    assert "Option A" in deployment and "Option B" in deployment
    assert "DATABASE_URL" in deployment
    assert "ADMIN_TOKEN" in deployment
    assert "SIFT_ADMIN_PATH" in deployment
    assert "First admin login" in deployment
    assert "Razorpay" in deployment and "Stripe" in deployment
    assert "psql" in deployment or "Render shell" in deployment

    checklist = (ROOT / "LAUNCH_CHECKLIST.md").read_text(encoding="utf-8")
    assert "Rotate a key" in checklist
    assert "ADMIN_TOKEN" in checklist
    assert "daily limit" in checklist.lower()

    security = (ROOT / "docs" / "SECURITY.md").read_text(encoding="utf-8")
    assert "key rotates" in security.lower() or "rotate" in security.lower()
    assert "incident response" in security.lower()
    assert "ADMIN_TOKEN" in security
    assert "scrypt" in security
    assert "contact_messages" in security

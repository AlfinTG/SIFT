"""Tests for the product API: keys, v1 single and batch checks, meta, rates, pages."""

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.keystore import hash_key
from app.services.ratelimit import RateLimiter


client = TestClient(app)
ROOT = Path(__file__).resolve().parent.parent


def create_key(label: str = "unit-test") -> dict[str, object]:
    response = client.post("/api/v1/keys", json={"label": label})
    assert response.status_code == 201
    return response.json()


def test_issue_key_returns_secret_once_and_stores_only_hash(tmp_path, monkeypatch) -> None:
    db_file = tmp_path / "keys.sqlite3"
    monkeypatch.setenv("SIFT_DB_PATH", str(db_file))
    issued = create_key("Support Desk Pilot")
    assert issued["api_key"].startswith("sift_live_")
    assert len(issued["api_key"]) > 32
    assert issued["label"] == "Support Desk Pilot"
    assert issued["plan"] == "demo"
    assert issued["key_prefix"] == issued["api_key"][:16]
    assert issued["limit_per_minute"] == 60
    assert "hash" in issued["note"].lower()

    with sqlite3.connect(db_file) as connection:
        row = connection.execute("SELECT key_hash, key_prefix, label, request_count FROM api_keys").fetchone()
    assert row[0] == hash_key(str(issued["api_key"]))
    assert row[0] != issued["api_key"]
    assert row[1] == issued["key_prefix"]
    assert row[3] == 0


def test_v1_analyze_requires_valid_key_and_works_with_header_or_bearer() -> None:
    payload = {"message": "Your refund is pending. Scan the QR code and enter your UPI PIN immediately."}
    missing = client.post("/api/v1/analyze", json=payload)
    assert missing.status_code == 401
    assert "API key required" in missing.json()["detail"]

    invalid = client.post("/api/v1/analyze", json=payload, headers={"X-API-Key": "sift_live_not-a-real-key-000000"})
    assert invalid.status_code == 401
    assert invalid.json()["detail"] == "Invalid API key."

    key = str(create_key()["api_key"])
    ok = client.post("/api/v1/analyze", json=payload, headers={"X-API-Key": key})
    assert ok.status_code == 200
    body = ok.json()
    assert body["assessment"]["level"] == "critical"
    assert body["model"]["available"] is True
    assert ok.headers["X-SIFT-API-Version"] == "v1"
    assert "X-RateLimit-Remaining" in ok.headers

    bearer = client.post("/api/v1/analyze", json=payload, headers={"Authorization": f"Bearer {key}"})
    assert bearer.status_code == 200
    assert bearer.json()["assessment"]["level"] == "critical"


def test_batch_endpoint_checks_multiple_items_and_keeps_ids() -> None:
    key = str(create_key()["api_key"])
    response = client.post(
        "/api/v1/batch",
        headers={"X-API-Key": key},
        json={
            "items": [
                {"id": "ticket-1", "message": "Congratulations, you are shortlisted for an internship. Pay ₹799 registration fee today."},
                {"id": "ticket-2", "message": "Security reminder: Never share your OTP, password, or UPI PIN with anyone."},
                {"id": "ticket-3", "url": "https://bit.ly/offer"},
            ]
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["api_version"] == "v1"
    assert body["count"] == 3
    results = {item["id"]: item for item in body["results"]}
    assert results["ticket-1"]["assessment"]["level"] == "high"
    assert results["ticket-2"]["assessment"]["level"] == "low_indicators"
    assert results["ticket-3"]["assessment"]["level"] == "moderate"
    assert any(signal["signal_id"] == "url_shortener" for signal in results["ticket-3"]["signals"])


def test_batch_endpoint_requires_key_and_validates_input() -> None:
    item = {"id": "a", "message": "Hello there, see you at 7."}
    no_key = client.post("/api/v1/batch", json={"items": [item]})
    assert no_key.status_code == 401

    key = str(create_key()["api_key"])
    headers = {"X-API-Key": key}
    assert client.post("/api/v1/batch", headers=headers, json={"items": []}).status_code == 422
    too_many = [{"id": f"i-{index}", "message": "Hello"} for index in range(26)]
    assert client.post("/api/v1/batch", headers=headers, json={"items": too_many}).status_code == 422
    duplicate = [{"id": "same", "message": "Hello"}, {"id": "same", "message": "Hi"}]
    assert client.post("/api/v1/batch", headers=headers, json={"items": duplicate}).status_code == 422
    blank = [{"id": "blank", "message": "   "}]
    assert client.post("/api/v1/batch", headers=headers, json={"items": blank}).status_code == 422


def test_key_rate_limit_returns_429_with_retry_after(monkeypatch) -> None:
    key = str(create_key()["api_key"])
    monkeypatch.setattr("app.main.key_limiter", RateLimiter(1, 60))
    headers = {"X-API-Key": key}
    payload = {"message": "A routine note about tomorrow's meeting."}
    first = client.post("/api/v1/analyze", json=payload, headers=headers)
    assert first.status_code == 200
    second = client.post("/api/v1/analyze", json=payload, headers=headers)
    assert second.status_code == 429
    assert int(second.headers["Retry-After"]) >= 1
    assert "rate limit" in second.json()["detail"].lower()


def test_public_analyze_rate_limit_and_headers(monkeypatch) -> None:
    normal = client.post("/api/analyze", json={"message": "Hello there."})
    assert normal.status_code == 200
    assert normal.headers["X-SIFT-API-Version"] == "v1"
    assert int(normal.headers["X-RateLimit-Limit"]) == 120

    monkeypatch.setattr("app.main.public_limiter", RateLimiter(1, 60))
    assert client.post("/api/analyze", json={"message": "Hello again."}).status_code == 200
    limited = client.post("/api/analyze", json={"message": "One more."})
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) >= 1


def test_meta_endpoint_reports_honest_evaluation_and_limits() -> None:
    response = client.get("/api/meta")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "sift"
    assert body["api_version"] == "v1"
    evaluation = body["model"]["evaluation"]
    assert evaluation["accuracy"] == 0.9928
    assert evaluation["scam_precision"] == 0.9862
    assert evaluation["scam_recall"] == 0.9597
    assert evaluation["test_rows"] == 1115
    assert "public SMS spam test set" in evaluation["note"]
    assert body["model"]["available"] is True
    assert body["limits"]["max_batch_items"] == 25
    assert body["rules"]["count"] == 6
    assert "not store" in body["privacy"].lower()


def test_confidence_fields_reflect_evidence_strength() -> None:
    critical = client.post(
        "/api/analyze",
        json={"message": "Your refund is pending. Scan the QR code and enter your UPI PIN immediately."},
    ).json()
    assert critical["assessment"]["confidence"] == "high"
    assert "not a probability" in critical["assessment"]["confidence_basis"].lower()

    clean = client.post("/api/analyze", json={"message": "Please review the offer at https://bit.ly/offer."}).json()
    assert clean["assessment"]["confidence"] == "medium"
    assert clean["assessment"]["level"] == "moderate"

    plain = client.post("/api/analyze", json={"message": "See you at 7 for dinner."}).json()
    assert plain["assessment"]["confidence"] == "low"
    assert "not proof of safety" in plain["assessment"]["confidence_basis"].lower()


@pytest.mark.parametrize(
    ("path", "needle"),
    [
        ("/how-it-works", "public SMS spam test set"),
        ("/for-banks", "/api/v1/batch"),
        ("/privacy", "does not store"),
        ("/faq", "99.28%"),
        ("/contact", "Alfin Tom George"),
    ],
)
def test_product_pages_are_served(path: str, needle: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert needle in response.text
    assert "SIFT" in response.text


def test_pages_have_no_placeholder_or_fake_claims() -> None:
    pages = ["index.html", "how-it-works.html", "for-banks.html", "privacy.html", "faq.html", "contact.html"]
    forbidden = ["lorem ipsum", "zero-transmission", "zero knowledge", "zero-knowledge", "trusted by", "testimonial", "TODO", "LIVE_DEMO_URL"]
    for name in pages:
        text = (ROOT / "frontend" / name).read_text(encoding="utf-8")
        assert "placeholder" not in text.lower() or name in {"index.html", "for-banks.html"}
        for phrase in forbidden:
            assert phrase.lower() not in text.lower(), f"{name} contains {phrase}"


def test_frontend_supports_local_history_feedback_ocr_and_reporting() -> None:
    page = client.get("/").text
    script = client.get("/app.js").text
    assert 'data-mode="message"' in page
    assert 'data-mode="link"' in page
    assert 'data-mode="screenshot"' in page
    assert 'id="history-list"' in page
    assert 'id="incident-status"' in page
    assert "cybercrime.gov.in" in page
    assert "tel:1930" in page
    assert "public SMS spam test set" in page
    assert "sift_history_v1" in script
    assert "localStorage" in script
    assert "Tesseract.recognize" in script
    assert "saveFeedback" in script
    assert ".innerHTML" not in script
    assert "no message storage" in page.lower() or "not stored" in page.lower()
    assert client.get("/common.js").status_code == 200
    banks = client.get("/for-banks").text
    assert "/teams.js" in banks
    teams = client.get("/teams.js").text
    assert "/api/v1/keys" in teams
    assert "/api/v1/batch" in teams


def test_meta_and_pages_use_committed_evaluation_numbers() -> None:
    report = json.loads((ROOT / "docs" / "model_evaluation.json").read_text(encoding="utf-8"))
    accuracy = report["test_metrics"]["accuracy"]
    accuracy_text = f"{accuracy * 100:.2f}%"
    for name in ["index.html", "how-it-works.html", "faq.html", "privacy.html"]:
        text = (ROOT / "frontend" / name).read_text(encoding="utf-8")
        assert accuracy_text in text

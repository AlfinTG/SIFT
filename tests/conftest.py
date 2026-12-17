"""Shared test isolation: fresh SQLite database and rate-limit buckets per test."""

import pytest

from app.main import (
    admin_limiter,
    auth_limiter,
    contact_limiter,
    feedback_limiter,
    issue_limiter,
    key_limiter,
    public_limiter,
)


@pytest.fixture(autouse=True)
def _isolate_sift_state(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SIFT_DB_PATH", str(tmp_path / "sift-test.sqlite3"))
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("SIFT_ADMIN_PATH", raising=False)
    monkeypatch.setenv("SIFT_COOKIE_SECURE", "0")
    for limiter in (
        public_limiter,
        key_limiter,
        issue_limiter,
        auth_limiter,
        contact_limiter,
        feedback_limiter,
        admin_limiter,
    ):
        limiter.reset()
    yield

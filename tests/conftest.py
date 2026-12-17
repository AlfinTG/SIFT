"""Shared test isolation: fresh SQLite key store and rate-limit buckets per test."""

import pytest

from app.main import issue_limiter, key_limiter, public_limiter


@pytest.fixture(autouse=True)
def _isolate_sift_state(tmp_path, monkeypatch):
    monkeypatch.setenv("SIFT_DB_PATH", str(tmp_path / "sift-test.sqlite3"))
    public_limiter.reset()
    key_limiter.reset()
    issue_limiter.reset()
    yield

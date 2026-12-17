from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_endpoint() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "sift"}


def test_frontend_shell_is_served() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "Sift the scam" in response.text
    assert "/app.js" in response.text
    assert 'id="results"' in response.text
    assert 'id="message-input"' in response.text

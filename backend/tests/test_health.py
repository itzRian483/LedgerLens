"""Tests for system endpoints."""

from fastapi.testclient import TestClient

from app.main import APP_VERSION, app


def test_health_check_returns_ok() -> None:
    """GET /health returns 200 with expected service status payload."""
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "ledgerlens-api",
        "version": APP_VERSION,
    }

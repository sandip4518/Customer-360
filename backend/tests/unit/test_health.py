"""Unit tests for liveness/readiness health endpoints (DB mocked for failure cases)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.session import get_db
from tests.conftest import make_failing_db_override


@pytest.mark.unit
def test_health_live_succeeds_without_database(client_unit: TestClient) -> None:
    resp = client_unit.get("/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "alive", "service": "Customer 360 Test"}
    assert "X-Request-ID" in resp.headers


@pytest.mark.unit
def test_health_ready_returns_503_and_hides_db_errors(app_unit: FastAPI) -> None:
    app_unit.dependency_overrides[get_db] = make_failing_db_override()
    try:
        client = TestClient(app_unit, raise_server_exceptions=False)
        resp = client.get("/health/ready")
        assert resp.status_code == 503
        body = resp.json()
        assert body["error"]["code"] == "DATABASE_UNAVAILABLE"
        assert body["error"]["message"] == "Database is currently unavailable."
        assert "secret" not in resp.text.lower()
        assert "password" not in resp.text.lower()
        assert "SELECT 1" not in resp.text
    finally:
        app_unit.dependency_overrides.clear()

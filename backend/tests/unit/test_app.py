"""Unit tests for FastAPI app initialization, middleware, error handling, and logging."""

from __future__ import annotations

import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.core.logging import JsonFormatter, SensitiveDataFilter, redact_string
from app.core.middleware import REQUEST_ID_HEADER, resolve_request_id
from app.main import create_app


@pytest.mark.unit
def test_openapi_available_in_development(client_unit: TestClient) -> None:
    resp = client_unit.get("/openapi.json")
    assert resp.status_code == 200
    body = resp.json()
    assert body["info"]["title"] == "Customer 360 Test"
    assert "/health/live" in body["paths"]
    assert "/health/ready" in body["paths"]


@pytest.mark.unit
def test_openapi_disabled_in_production() -> None:
    prod_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="production",
        DEBUG=False,
        DATABASE_URL="postgresql+psycopg://u:p@db:5432/prod",
        CORS_ALLOWED_ORIGINS=["https://app.example.com"],
    )
    app = create_app(settings=prod_settings)
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404


@pytest.mark.unit
def test_unknown_route_returns_standard_404_envelope(client_unit: TestClient) -> None:
    resp = client_unit.get("/api/v1/does-not-exist", headers={REQUEST_ID_HEADER: "req-abc-123"})
    assert resp.status_code == 404
    assert resp.headers[REQUEST_ID_HEADER] == "req-abc-123"
    data = resp.json()
    assert data["error"]["code"] == "NOT_FOUND"
    assert data["error"]["request_id"] == "req-abc-123"
    assert isinstance(data["error"]["details"], list)


@pytest.mark.unit
def test_unhandled_exception_does_not_leak_internal_details(app_unit: FastAPI) -> None:
    @app_unit.get("/__test_boom")
    def _boom() -> None:
        raise RuntimeError("sensitive internal stack secret=topsecret")

    client = TestClient(app_unit, raise_server_exceptions=False)
    resp = client.get("/__test_boom")
    assert resp.status_code == 500
    body = resp.json()
    assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "topsecret" not in resp.text
    assert "Traceback" not in resp.text


@pytest.mark.unit
def test_expected_app_errors_return_structured_envelope(app_unit: FastAPI) -> None:
    @app_unit.get("/__test_conflict")
    def _conflict() -> None:
        raise ConflictError("Duplicate item.")

    @app_unit.get("/__test_missing")
    def _missing() -> None:
        raise ResourceNotFoundError("Missing item.")

    client = TestClient(app_unit, raise_server_exceptions=False)
    r1 = client.get("/__test_conflict")
    assert r1.status_code == 409
    assert r1.json()["error"]["code"] == "CONFLICT"

    r2 = client.get("/__test_missing")
    assert r2.status_code == 404
    assert r2.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.unit
def test_validation_error_and_metadata_base_conventions(app_unit: FastAPI) -> None:
    from pydantic import BaseModel

    from app.db.base import NAMING_CONVENTION, Base

    class _Item(BaseModel):
        count: int

    @app_unit.post("/__test_validate")
    def _validate(item: _Item) -> dict[str, int]:
        return {"count": item.count}

    client = TestClient(app_unit, raise_server_exceptions=False)
    resp = client.post("/__test_validate", json={"count": "not-an-int"})
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert isinstance(body["error"]["details"], list)
    assert Base.metadata.naming_convention == NAMING_CONVENTION
    assert "fk" in NAMING_CONVENTION


@pytest.mark.unit
def test_request_id_sanitization() -> None:
    assert resolve_request_id("valid_req-1.2") == "valid_req-1.2"
    generated = resolve_request_id("invalid\nheader;DROP TABLE")
    assert generated != "invalid\nheader;DROP TABLE"
    assert len(generated) == 36


@pytest.mark.unit
def test_logging_redacts_dsn_credentials_and_tokens() -> None:
    raw = (
        "Failed connecting to postgresql+psycopg://admin:MySecretPw@localhost:5433/db "
        "Bearer abc.def.ghi"
    )
    scrubbed = redact_string(raw)
    assert "MySecretPw" not in scrubbed
    assert "abc.def.ghi" not in scrubbed
    assert "***:***@" in scrubbed
    assert "Bearer [REDACTED]" in scrubbed

    record = logging.LogRecord(
        name="test.logger",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Attempt with %s",
        args=("postgresql+psycopg://u:pw@host:5432/db",),
        exc_info=None,
    )
    record.password = "should_hide"
    SensitiveDataFilter().filter(record)
    formatted = JsonFormatter().format(record)
    parsed = json.loads(formatted)
    assert "pw@" not in formatted
    assert parsed["password"] == "[REDACTED]"


@pytest.mark.unit
def test_cors_allows_configured_origin_and_blocks_unknown(client_unit: TestClient) -> None:
    allowed = client_unit.options(
        "/health/live",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = client_unit.options(
        "/health/live",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None

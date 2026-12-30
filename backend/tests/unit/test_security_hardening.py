"""Unit tests for Phase 9 Stage 2 authentication & API security hardening."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.requests import Request

from app.core.config import DEFAULT_API_CSP, Settings
from app.core.middleware import DOCS_UI_CSP
from app.core.rate_limit import (
    InMemoryRateLimiter,
    make_bucket_key,
    resolve_client_ip,
)
from app.core.security import verify_dummy_password
from app.main import create_app

_STRONG_SECRET = "unit-stage2-jwt-secret-key-minimum-32-bytes-012345"
_DB_URL = "postgresql+psycopg://unit_user:unit_pass@localhost:5999/unit_unused"


def _make_request(peer_ip: str, headers: dict[str, str] | None = None) -> Request:
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (headers or {}).items()
    ]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": raw_headers,
        "client": (peer_ip, 54321),
    }
    return Request(scope)


# ---- SEC-001: Rate limiting unit tests ----


@pytest.mark.unit
def test_in_memory_rate_limiter_enforces_limit_expiry_and_isolation() -> None:
    limiter = InMemoryRateLimiter(secret_getter=lambda: _STRONG_SECRET)
    t0 = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)

    d1 = limiter.check(
        policy_name="login", identifier="10.0.0.1", limit=2, window_seconds=60, now=t0
    )
    d2 = limiter.check(
        policy_name="login",
        identifier="10.0.0.1",
        limit=2,
        window_seconds=60,
        now=t0 + timedelta(seconds=10),
    )
    d3 = limiter.check(
        policy_name="login",
        identifier="10.0.0.1",
        limit=2,
        window_seconds=60,
        now=t0 + timedelta(seconds=15),
    )
    assert d1.allowed is True and d1.count == 1
    assert d2.allowed is True and d2.count == 2
    assert d3.allowed is False and d3.count == 3
    assert 44 <= d3.retry_after_seconds <= 46

    # Separate policy & separate identifier remain unaffected.
    other_policy = limiter.check(
        policy_name="register", identifier="10.0.0.1", limit=2, window_seconds=60, now=t0
    )
    other_ip = limiter.check(
        policy_name="login", identifier="10.0.0.2", limit=2, window_seconds=60, now=t0
    )
    assert other_policy.allowed is True
    assert other_ip.allowed is True

    # After window expires, bucket resets cleanly.
    after = limiter.check(
        policy_name="login",
        identifier="10.0.0.1",
        limit=2,
        window_seconds=60,
        now=t0 + timedelta(seconds=61),
    )
    assert after.allowed is True and after.count == 1


@pytest.mark.unit
def test_in_memory_rate_limiter_thread_concurrency_cannot_bypass_limit() -> None:
    limiter = InMemoryRateLimiter(secret_getter=lambda: _STRONG_SECRET)
    t0 = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
    barrier = threading.Barrier(12)

    def _hit(_idx: int) -> bool:
        barrier.wait()
        return limiter.check(
            policy_name="login", identifier="203.0.113.9", limit=4, window_seconds=60, now=t0
        ).allowed

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(_hit, range(12)))
    assert sum(1 for r in results if r) == 4
    assert sum(1 for r in results if not r) == 8


@pytest.mark.unit
def test_bucket_key_contains_no_plaintext_ip_or_email() -> None:
    ip = "198.51.100.42"
    email = "sensitive.user@acme.example"
    key = make_bucket_key("auth_login_ip_email", f"{ip}:{email}", _STRONG_SECRET)
    assert len(key) == 64
    assert ip not in key
    assert email not in key
    # Different secret yields distinct digest.
    other = make_bucket_key("auth_login_ip_email", f"{ip}:{email}", "b" * 40)
    assert other != key


@pytest.mark.unit
def test_proxy_ip_resolution_prevents_xff_spoofing() -> None:
    untrusted_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        DATABASE_URL=_DB_URL,
        TRUST_PROXY_HEADERS=False,
    )
    req_spoof = _make_request("203.0.113.5", {"X-Forwarded-For": "1.2.3.4"})
    assert resolve_client_ip(req_spoof, untrusted_settings) == "203.0.113.5"

    trusted_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        DATABASE_URL=_DB_URL,
        TRUST_PROXY_HEADERS=True,
        TRUSTED_PROXY_CIDRS=["10.0.0.0/8", "127.0.0.1/32"],
    )
    # Direct untrusted peer cannot spoof X-Forwarded-For even when proxy trust is enabled.
    assert resolve_client_ip(req_spoof, trusted_settings) == "203.0.113.5"

    # Trusted proxy hop chain: attacker prepended 9.9.9.9, real client is 198.51.100.7.
    req_chain = _make_request(
        "10.0.0.1",
        {"X-Forwarded-For": "9.9.9.9, 198.51.100.7, 10.0.0.2"},
    )
    assert resolve_client_ip(req_chain, trusted_settings) == "198.51.100.7"

    # Malformed rightmost untrusted hop fails back to direct peer rather than trusting prefix.
    req_malformed = _make_request("10.0.0.1", {"X-Forwarded-For": "198.51.100.7, bad-ip"})
    assert resolve_client_ip(req_malformed, trusted_settings) == "10.0.0.1"


# ---- SEC-002: Security headers unit tests ----


@pytest.mark.unit
def test_security_headers_on_200_404_422_500_options_and_docs(
    app_unit: FastAPI,
    client_unit: TestClient,
) -> None:
    @app_unit.get("/__test_sec_500")
    def _boom() -> None:
        raise RuntimeError("boom")

    @app_unit.post("/__test_sec_422")
    def _val(payload: dict[str, int]) -> dict[str, int]:
        return payload

    for resp in (
        client_unit.get("/health/live"),
        client_unit.get("/api/v1/does-not-exist"),
        client_unit.post("/__test_sec_422", json={"x": "bad"}),
        client_unit.get("/__test_sec_500"),
        client_unit.options(
            "/api/v1/ingestion/upload",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,Idempotency-Key",
            },
        ),
    ):
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("x-frame-options") == "DENY"
        assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert resp.headers.get("content-security-policy") == DEFAULT_API_CSP
        # HSTS MUST NOT be emitted in local HTTP test/dev environments by default.
        assert resp.headers.get("strict-transport-security") is None

    docs_resp = client_unit.get("/docs")
    assert docs_resp.status_code == 200
    assert docs_resp.headers.get("content-security-policy") == DOCS_UI_CSP
    assert docs_resp.headers.get("x-frame-options") == "DENY"


@pytest.mark.unit
def test_hsts_enabled_in_staging_and_production_and_overridable() -> None:
    prod_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="production",
        DEBUG=False,
        DATABASE_URL=_DB_URL,
        JWT_SECRET_KEY=_STRONG_SECRET,
        CORS_ALLOWED_ORIGINS=["https://app.example.com"],
    )
    with TestClient(create_app(settings=prod_settings), raise_server_exceptions=False) as client:
        resp = client.get("/health/live")
        assert resp.status_code == 200
        assert (
            resp.headers.get("strict-transport-security") == "max-age=31536000; includeSubDomains"
        )
        assert resp.headers.get("content-security-policy") == DEFAULT_API_CSP
        assert client.get("/docs").status_code == 404

    staging_http_override = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="staging",
        DEBUG=False,
        DATABASE_URL=_DB_URL,
        JWT_SECRET_KEY=_STRONG_SECRET,
        CORS_ALLOWED_ORIGINS=["https://staging.example.com"],
        HSTS_ENABLED=False,
    )
    with TestClient(
        create_app(settings=staging_http_override), raise_server_exceptions=False
    ) as client:
        resp = client.get("/health/live")
        assert resp.headers.get("strict-transport-security") is None
        assert resp.headers.get("x-content-type-options") == "nosniff"


# ---- SEC-003: CORS unit tests ----


@pytest.mark.unit
def test_cors_allows_idempotency_key_and_exposes_retry_after(client_unit: TestClient) -> None:
    preflight = client_unit.options(
        "/api/v1/ingestion/upload",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization,Idempotency-Key",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"
    allowed = {
        h.strip().lower()
        for h in preflight.headers.get("access-control-allow-headers", "").split(",")
    }
    assert "authorization" in allowed
    assert "idempotency-key" in allowed

    actual = client_unit.get("/health/live", headers={"Origin": "http://localhost:5173"})
    exposed = {
        h.strip().lower()
        for h in actual.headers.get("access-control-expose-headers", "").split(",")
    }
    assert "x-request-id" in exposed
    assert "retry-after" in exposed

    evil = client_unit.options(
        "/api/v1/ingestion/upload",
        headers={
            "Origin": "https://attacker.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization,Idempotency-Key",
        },
    )
    assert evil.status_code == 400
    assert evil.headers.get("access-control-allow-origin") is None


# ---- SEC-013: Staging & environment validation tests ----


@pytest.mark.unit
def test_staging_defaults_and_unsafe_overrides_rejected() -> None:
    staging = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="staging",
        DEBUG=False,
        DATABASE_URL=_DB_URL,
        JWT_SECRET_KEY=_STRONG_SECRET,
        CORS_ALLOWED_ORIGINS=["https://staging.example.com"],
    )
    assert staging.openapi_enabled is False
    assert staging.effective_hsts_enabled is True
    assert staging.RATE_LIMIT_BACKEND == "postgres"
    assert staging.RATE_LIMIT_ENABLED is True

    staging_docs_opt_in = staging.model_copy(update={"OPENAPI_ENABLED": True})
    assert staging_docs_opt_in.openapi_enabled is True

    # Wildcard CORS rejected in staging (and with credentials in ANY env).
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            APP_ENV="staging",
            DATABASE_URL=_DB_URL,
            JWT_SECRET_KEY=_STRONG_SECRET,
            CORS_ALLOWED_ORIGINS=["*"],
        )
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            APP_ENV="development",
            DATABASE_URL=_DB_URL,
            CORS_ALLOWED_ORIGINS=["*"],
            CORS_ALLOW_CREDENTIALS=True,
        )
    # Empty origins, DEBUG=True, memory limiter, disabled limiter rejected in staging.
    for kwargs in (
        {"CORS_ALLOWED_ORIGINS": []},
        {"CORS_ALLOWED_ORIGINS": ["https://staging.example.com"], "DEBUG": True},
        {
            "CORS_ALLOWED_ORIGINS": ["https://staging.example.com"],
            "RATE_LIMIT_BACKEND": "memory",
        },
        {
            "CORS_ALLOWED_ORIGINS": ["https://staging.example.com"],
            "RATE_LIMIT_ENABLED": False,
        },
    ):
        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,  # type: ignore[call-arg]
                APP_ENV="staging",
                DATABASE_URL=_DB_URL,
                JWT_SECRET_KEY=_STRONG_SECRET,
                **kwargs,  # type: ignore[arg-type]
            )
    # Production refuses explicit OPENAPI_ENABLED=True.
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            APP_ENV="production",
            DATABASE_URL=_DB_URL,
            JWT_SECRET_KEY=_STRONG_SECRET,
            CORS_ALLOWED_ORIGINS=["https://app.example.com"],
            OPENAPI_ENABLED=True,
        )
    # Malformed CORS origins & missing trusted CIDRs rejected.
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            DATABASE_URL=_DB_URL,
            CORS_ALLOWED_ORIGINS=["https://app.example.com/path"],
        )
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            DATABASE_URL=_DB_URL,
            TRUST_PROXY_HEADERS=True,
            TRUSTED_PROXY_CIDRS=[],
        )
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            DATABASE_URL=_DB_URL,
            TRUST_PROXY_HEADERS=True,
            TRUSTED_PROXY_CIDRS=["not-a-cidr"],
        )


# ---- SEC-006: Dummy Argon2id verification unit test ----


@pytest.mark.unit
def test_login_calls_dummy_verify_when_user_missing(
    unit_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.exceptions import UnauthorizedError
    from app.schemas.auth import LoginRequest
    from app.services import auth as auth_service

    # Direct invocation never raises or leaks.
    assert verify_dummy_password("AnyPassword123") is None

    called = {"dummy": 0}

    def _spy(pw: str) -> None:
        called["dummy"] += 1
        assert pw == "WrongPass123"

    monkeypatch.setattr(auth_service, "verify_dummy_password", _spy)
    monkeypatch.setattr(auth_service, "record_audit_event", lambda *a, **kw: None)

    fake_session = MagicMock()
    fake_session.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: None)

    with pytest.raises(UnauthorizedError) as exc:
        auth_service.login_user(
            fake_session,
            LoginRequest(email="missing@example.com", password="WrongPass123"),
            unit_settings,
        )
    assert exc.value.code == "INVALID_CREDENTIALS"
    assert called["dummy"] == 1


@pytest.mark.unit
def test_database_url_normalizes_postgres_schemes_to_psycopg3() -> None:
    for raw, expected in (
        (
            "postgres://app:pw@db.internal:5432/c360?sslmode=require",
            "postgresql+psycopg://app:pw@db.internal:5432/c360?sslmode=require",
        ),
        (
            "postgresql://app:pw@db.internal/c360",
            "postgresql+psycopg://app:pw@db.internal/c360",
        ),
        (
            "postgresql+psycopg://app:pw@db.internal/c360",
            "postgresql+psycopg://app:pw@db.internal/c360",
        ),
    ):
        cfg = Settings(
            _env_file=None,  # type: ignore[call-arg]
            APP_ENV="development",
            DATABASE_URL=raw,
        )
        assert cfg.DATABASE_URL.get_secret_value() == expected

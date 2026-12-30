"""Integration tests for Phase 9 Stage 2 security hardening (PostgreSQL-backed)."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.rate_limit import PostgresRateLimiter, purge_expired_rate_limit_buckets
from app.main import create_app


def _register(
    client: TestClient,
    *,
    email: str,
    slug: str,
    password: str = "SecurePass123",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Sec Tester",
            "password": password,
            "organization_name": f"Org {slug}",
            "organization_slug": slug,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()  # type: ignore[no-any-return]


@pytest.mark.integration
def test_postgres_rate_limiter_atomic_concurrency_expiry_and_no_pii(
    integration_settings: Settings,
    db_engine: Engine,
    admin_engine: Engine,
) -> None:
    factory: sessionmaker[Session] = sessionmaker(bind=db_engine, expire_on_commit=False)
    limiter = PostgresRateLimiter(
        session_factory_getter=lambda: factory,
        secret_getter=lambda: integration_settings.jwt_secret_value,
    )
    now = datetime.now(tz=UTC)
    ip = "203.0.113.77"
    email = "victim@acme.example"
    ident = f"{ip}:{email}"
    barrier = threading.Barrier(10)

    def _hit(_idx: int) -> bool:
        barrier.wait()
        return limiter.check(
            policy_name="auth_login_ip_email",
            identifier=ident,
            limit=3,
            window_seconds=60,
            now=now,
        ).allowed

    try:
        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(_hit, range(10)))
        assert sum(1 for r in results if r) == 3
        assert sum(1 for r in results if not r) == 7

        # Verify zero plaintext IP/email persisted in rate_limit_buckets.
        with admin_engine.connect() as conn:
            rows = conn.execute(text("SELECT bucket_key, hit_count FROM rate_limit_buckets")).all()
            assert len(rows) == 1
            assert ip not in rows[0][0]
            assert email not in rows[0][0]
            assert rows[0][1] == 10

        # Window expiration resets atomically on the same row.
        after = limiter.check(
            policy_name="auth_login_ip_email",
            identifier=ident,
            limit=3,
            window_seconds=60,
            now=now + timedelta(seconds=61),
        )
        assert after.allowed is True and after.count == 1

        # Purge helper deletes only expired rows.
        with factory() as session, session.begin():
            deleted_none = purge_expired_rate_limit_buckets(
                session, now=now + timedelta(seconds=62)
            )
            assert deleted_none == 0
        with factory() as session, session.begin():
            deleted_one = purge_expired_rate_limit_buckets(
                session, now=now + timedelta(seconds=200)
            )
            assert deleted_one == 1
    finally:
        with admin_engine.begin() as conn:
            conn.execute(text("DELETE FROM rate_limit_buckets"))


@pytest.mark.integration
def test_login_rate_limit_returns_429_with_retry_after_and_security_headers(
    live_api_client: TestClient,
) -> None:
    _register(live_api_client, email="target@acme.com", slug="rl-login-org")

    statuses: list[int] = []
    retry_after: str | None = None
    last_resp = None
    for _ in range(6):
        resp = live_api_client.post(
            "/api/v1/auth/login",
            json={"email": "target@acme.com", "password": "WrongPassword1"},
        )
        statuses.append(resp.status_code)
        last_resp = resp
        if resp.status_code == 429:
            retry_after = resp.headers.get("retry-after")

    assert statuses == [401, 401, 401, 401, 401, 429]
    assert retry_after is not None and int(retry_after) >= 1
    assert last_resp is not None
    assert last_resp.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert last_resp.headers.get("x-content-type-options") == "nosniff"
    assert last_resp.headers.get("x-frame-options") == "DENY"
    assert "WrongPassword1" not in last_resp.text
    assert "target@acme.com" not in last_resp.text

    # Separate account from same IP still works under IP limit (20/min).
    other = live_api_client.post(
        "/api/v1/auth/login",
        json={"email": "other@acme.com", "password": "WrongPassword1"},
    )
    assert other.status_code == 401


@pytest.mark.integration
def test_register_refresh_upload_and_retry_rate_limits(
    integration_settings: Settings,
    admin_engine: Engine,
) -> None:
    tight = integration_settings.model_copy(
        update={
            "RATE_LIMIT_REGISTER_IP_MAX": 2,
            "RATE_LIMIT_REFRESH_IP_MAX": 2,
            "RATE_LIMIT_UPLOAD_MAX": 2,
        }
    )
    try:
        with TestClient(create_app(settings=tight), raise_server_exceptions=False) as client:
            r1 = _register(client, email="one@rl.com", slug="rl-one")
            _register(client, email="two@rl.com", slug="rl-two")
            r3 = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "three@rl.com",
                    "full_name": "Three",
                    "password": "SecurePass123",
                    "organization_name": "Org Three",
                    "organization_slug": "rl-three",
                },
            )
            assert r3.status_code == 429
            assert int(r3.headers["retry-after"]) >= 1

            # Refresh limit (2 allowed, 3rd returns 429).
            ref1 = client.post("/api/v1/auth/refresh", json={"refresh_token": r1["refresh_token"]})
            assert ref1.status_code == 200
            new_tok = ref1.json()["refresh_token"]
            ref2 = client.post("/api/v1/auth/refresh", json={"refresh_token": new_tok})
            assert ref2.status_code == 200
            ref3 = client.post(
                "/api/v1/auth/refresh", json={"refresh_token": ref2.json()["refresh_token"]}
            )
            assert ref3.status_code == 429
            assert int(ref3.headers["retry-after"]) >= 1

            # Create source system and verify upload + retry limits.
            headers = {"Authorization": f"Bearer {ref2.json()['access_token']}"}
            src = client.post(
                "/api/v1/source-systems",
                json={"name": "RL CRM", "system_key": "rl_crm", "system_type": "crm"},
                headers=headers,
            )
            assert src.status_code == 201, src.text
            src_id = src.json()["id"]

            csv_bytes = b"email,full_name\na@example.com,Alice\n"
            for idx in range(2):
                up = client.post(
                    "/api/v1/ingestion/upload",
                    data={"source_system_id": src_id, "dataset_type": "customers"},
                    files={"file": (f"c{idx}.csv", csv_bytes, "text/csv")},
                    headers=headers,
                )
                assert up.status_code == 201, up.text
            up3 = client.post(
                "/api/v1/ingestion/upload",
                data={"source_system_id": src_id, "dataset_type": "customers"},
                files={"file": ("c3.csv", csv_bytes, "text/csv")},
                headers=headers,
            )
            assert up3.status_code == 429
            assert int(up3.headers["retry-after"]) >= 1

            # Batch retry policy is enforced independently (2 allowed, 3rd returns 429).
            fake_batch = str(uuid.uuid4())
            s1 = client.post(f"/api/v1/ingestion/batches/{fake_batch}/retry", headers=headers)
            s2 = client.post(f"/api/v1/ingestion/batches/{fake_batch}/retry", headers=headers)
            s3 = client.post(f"/api/v1/ingestion/batches/{fake_batch}/retry", headers=headers)
            assert s1.status_code == 404
            assert s2.status_code == 404
            assert s3.status_code == 429
    finally:
        with admin_engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE audit_logs, ingestion_records, ingestion_batches, "
                    "source_systems, refresh_tokens, rate_limit_buckets, user_roles, "
                    "organization_memberships, users, organizations CASCADE"
                )
            )


@pytest.mark.integration
def test_registration_enumeration_generic_conflict_and_no_pii_in_logs(
    live_api_client: TestClient,
    admin_engine: Engine,
) -> None:
    _register(live_api_client, email="existing@enum.com", slug="existing-enum-org")

    auth_logger = logging.getLogger("app.security.auth")
    prev_level = auth_logger.level
    auth_logger.setLevel(logging.INFO)
    captured: list[logging.LogRecord] = []

    class _ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(record)

    handler = _ListHandler(level=logging.INFO)
    auth_logger.addHandler(handler)
    try:
        dup_email = live_api_client.post(
            "/api/v1/auth/register",
            json={
                "email": "existing@enum.com",
                "full_name": "Dup Email",
                "password": "SecurePass123",
                "organization_name": "Should Not Exist",
                "organization_slug": "should-not-exist",
            },
        )
        dup_slug = live_api_client.post(
            "/api/v1/auth/register",
            json={
                "email": "brandnew@enum.com",
                "full_name": "Dup Slug",
                "password": "SecurePass123",
                "organization_name": "Dup Slug Org",
                "organization_slug": "existing-enum-org",
            },
        )
    finally:
        auth_logger.removeHandler(handler)
        auth_logger.setLevel(prev_level)

    assert dup_email.status_code == 409
    assert dup_slug.status_code == 409
    # Identical public error code & message prevent distinguishing email vs slug collision.
    assert dup_email.json()["error"]["code"] == "REGISTRATION_UNAVAILABLE"
    assert dup_slug.json()["error"]["code"] == "REGISTRATION_UNAVAILABLE"
    assert dup_email.json()["error"]["message"] == dup_slug.json()["error"]["message"]
    assert "EMAIL_ALREADY_EXISTS" not in dup_email.text
    assert "ORGANIZATION_SLUG_EXISTS" not in dup_slug.text
    assert "existing@enum.com" not in dup_email.text

    # Internal logs preserve conflict reason without leaking email or password.
    assert all("existing@enum.com" not in r.getMessage() for r in captured)
    assert all("SecurePass123" not in r.getMessage() for r in captured)
    reasons = [getattr(r, "conflict_reason", None) for r in captured]
    assert "email_conflict" in reasons
    assert "organization_slug_conflict" in reasons

    with admin_engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT COUNT(*) FROM organizations WHERE slug = 'should-not-exist'")
            ).scalar_one()
            == 0
        )
        assert (
            conn.execute(
                text("SELECT COUNT(*) FROM users WHERE email = 'brandnew@enum.com'")
            ).scalar_one()
            == 0
        )


@pytest.mark.integration
def test_login_timing_gap_narrowed_and_identical_public_errors(
    integration_settings: Settings,
    admin_engine: Engine,
) -> None:
    # Raise per-IP/email limit strictly for this timing measurement instance.
    timing_settings = integration_settings.model_copy(
        update={"RATE_LIMIT_LOGIN_IP_MAX": 100, "RATE_LIMIT_LOGIN_ACCOUNT_MAX": 100}
    )
    try:
        with TestClient(
            create_app(settings=timing_settings), raise_server_exceptions=False
        ) as client:
            _register(client, email="real@timing.com", slug="timing-org")

            # Warm up once.
            client.post(
                "/api/v1/auth/login",
                json={"email": "real@timing.com", "password": "WrongPassword1"},
            )
            client.post(
                "/api/v1/auth/login",
                json={"email": "ghost@timing.com", "password": "WrongPassword1"},
            )

            existing_ms: list[float] = []
            missing_ms: list[float] = []
            for _ in range(4):
                t0 = time.perf_counter()
                r_ex = client.post(
                    "/api/v1/auth/login",
                    json={"email": "real@timing.com", "password": "WrongPassword1"},
                )
                existing_ms.append((time.perf_counter() - t0) * 1000)

                t1 = time.perf_counter()
                r_mi = client.post(
                    "/api/v1/auth/login",
                    json={"email": "ghost@timing.com", "password": "WrongPassword1"},
                )
                missing_ms.append((time.perf_counter() - t1) * 1000)

                assert r_ex.status_code == 401
                assert r_mi.status_code == 401
                assert r_ex.json()["error"]["code"] == r_mi.json()["error"]["code"]
                assert r_ex.json()["error"]["message"] == r_mi.json()["error"]["message"]

            avg_existing = sum(existing_ms) / len(existing_ms)
            avg_missing = sum(missing_ms) / len(missing_ms)
            # Both paths execute Argon2id (previously missing averaged ~18 ms vs ~185 ms).
            # Generous bound avoids flaky CI while catching accidental removal of dummy verify.
            assert avg_missing >= avg_existing * 0.4
    finally:
        with admin_engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE audit_logs, refresh_tokens, rate_limit_buckets, user_roles, "
                    "organization_memberships, users, organizations CASCADE"
                )
            )

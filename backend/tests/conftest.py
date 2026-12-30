"""Shared pytest fixtures for Phase 1 and Phase 2 unit and integration tests."""

from __future__ import annotations

import os
from collections.abc import Generator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import create_db_engine, get_db
from app.main import create_app

TEST_JWT_SECRET = "test-only-jwt-secret-key-minimum-32-bytes-0123456789"


@pytest.fixture
def unit_settings() -> Settings:
    """Isolated settings for unit tests — never touches development PostgreSQL."""
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_NAME="Customer 360 Test",
        APP_ENV="test",
        DEBUG=False,
        API_V1_PREFIX="/api/v1",
        LOG_LEVEL="WARNING",
        DATABASE_URL="postgresql+psycopg://unit_user:unit_pass@localhost:5999/unit_unused",
        CORS_ALLOWED_ORIGINS=["http://localhost:5173"],
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        EXPOSE_INVITATION_TOKEN_FOR_DEV=True,
        RATE_LIMIT_BACKEND="memory",
    )


@pytest.fixture
def app_unit(unit_settings: Settings) -> Generator[FastAPI, None, None]:
    """FastAPI app instance configured for unit tests with no live DB dependency."""
    get_settings.cache_clear()
    app = create_app(settings=unit_settings)
    with TestClient(app, raise_server_exceptions=False):
        yield app
    get_settings.cache_clear()


@pytest.fixture
def client_unit(app_unit: FastAPI) -> TestClient:
    """HTTPX-backed FastAPI TestClient wired to unit app."""
    return TestClient(app_unit, raise_server_exceptions=False)


def _resolve_env_url(key: str) -> str | None:
    raw = os.getenv(key)
    if raw and raw.strip():
        return raw.strip()
    return None


@pytest.fixture(scope="session")
def test_db_url() -> str:
    """Dedicated restricted runtime role URL on disposable test DB (RLS enforced)."""
    url = _resolve_env_url("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set; integration tests require disposable PostgreSQL.")
    return url


@pytest.fixture(scope="session")
def test_migration_db_url() -> str:
    """Admin/migration role URL on disposable test DB (for DDL verification & cleanup)."""
    url = _resolve_env_url("TEST_MIGRATION_DATABASE_URL")
    if not url:
        pytest.skip("TEST_MIGRATION_DATABASE_URL not set; migration tests require admin test URL.")
    return url


@pytest.fixture(scope="session")
def integration_settings(test_db_url: str) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_NAME="Customer 360 Integration Test",
        APP_ENV="test",
        DEBUG=False,
        API_V1_PREFIX="/api/v1",
        LOG_LEVEL="WARNING",
        DATABASE_URL=test_db_url,
        TEST_DATABASE_URL=test_db_url,
        CORS_ALLOWED_ORIGINS=["http://localhost:5173"],
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ISSUER="customer360-api",
        JWT_AUDIENCE="customer360-client",
        ACCESS_TOKEN_EXPIRE_MINUTES=15,
        REFRESH_TOKEN_EXPIRE_DAYS=7,
        INVITATION_EXPIRE_HOURS=72,
        EXPOSE_INVITATION_TOKEN_FOR_DEV=True,
    )


@pytest.fixture(scope="session")
def db_engine(integration_settings: Settings) -> Generator[Engine, None, None]:
    engine = create_db_engine(integration_settings)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        engine.dispose()
        pytest.skip(f"Disposable PostgreSQL test database unreachable: {type(exc).__name__}")
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def admin_engine(test_migration_db_url: str) -> Generator[Engine, None, None]:
    from sqlalchemy import create_engine

    engine = create_engine(test_migration_db_url, pool_pre_ping=True, future=True)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        engine.dispose()
        pytest.skip(f"Admin test PostgreSQL unreachable: {type(exc).__name__}")
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    """Provide a transactional database session that always rolls back after each test."""
    connection = db_engine.connect()
    transaction = connection.begin()
    session_factory: sessionmaker[Session] = sessionmaker(
        bind=connection,
        class_=Session,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()


@pytest.fixture
def client_integration(
    integration_settings: Settings,
    db_session: Session,
) -> Generator[TestClient, None, None]:
    """HTTPX-backed TestClient wired to a single rolled-back test session."""
    app = create_app(settings=integration_settings)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def live_api_client(
    integration_settings: Settings,
    admin_engine: Engine,
    db_engine: Engine,
) -> Generator[TestClient, None, None]:
    """HTTPX TestClient using real committed DB transactions, cleaned up after each test."""
    app = create_app(settings=integration_settings)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    # Clean mutable tables via admin engine while preserving seeded `roles` & `alembic_version`.
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE "
                "audit_logs, ml_monitoring_events, customer_segment_members, customer_segments, "
                "customer_predictions, ml_models, "
                "customer_feedback, followups, interactions, "
                "support_ticket_events, support_tickets, "
                "campaign_events, campaign_audience_members, campaigns, "
                "transactions, order_items, orders, "
                "customer_merge_history, identity_match_reviews, "
                "customer_identifiers, customers, "
                "ingestion_records, ingestion_batches, source_systems, "
                "organization_invitations, refresh_tokens, rate_limit_buckets, "
                "user_roles, organization_memberships, users, organizations "
                "CASCADE"
            )
        )


def make_failing_db_override() -> Any:
    """Return a FastAPI dependency yielding a session whose execute() raises OperationalError."""
    from sqlalchemy.exc import OperationalError

    class _FailingSession:
        def execute(self, *_args: Any, **_kwargs: Any) -> Any:
            raise OperationalError("SELECT 1", {}, Exception("simulated secret password=leak"))

    def _override() -> Generator[Any, None, None]:
        yield _FailingSession()

    return _override

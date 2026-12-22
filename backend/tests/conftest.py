"""Shared pytest fixtures for Phase 1 unit and integration tests."""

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


@pytest.fixture
def unit_settings() -> Settings:
    """Isolated settings for unit tests — never touches development PostgreSQL."""
    return Settings(
        APP_NAME="Customer 360 Test",
        APP_ENV="test",
        DEBUG=False,
        API_V1_PREFIX="/api/v1",
        LOG_LEVEL="WARNING",
        DATABASE_URL="postgresql+psycopg://unit_user:unit_pass@localhost:5999/unit_unused",
        CORS_ALLOWED_ORIGINS=["http://localhost:5173"],
    )


@pytest.fixture
def app_unit(unit_settings: Settings) -> Generator[FastAPI, None, None]:
    """FastAPI app instance configured for unit tests with no live DB dependency."""
    get_settings.cache_clear()
    app = create_app(settings=unit_settings)
    with TestClient(app, raise_server_exceptions=False) as client:  # noqa: F841
        yield app
    get_settings.cache_clear()


@pytest.fixture
def client_unit(app_unit: FastAPI) -> TestClient:
    """HTTPX-backed FastAPI TestClient wired to unit app."""
    return TestClient(app_unit, raise_server_exceptions=False)


def _resolve_test_db_url() -> str | None:
    """Return explicit TEST_DATABASE_URL (never implicitly fall back to dev DATABASE_URL)."""
    raw = os.getenv("TEST_DATABASE_URL")
    if raw and raw.strip():
        return raw.strip()
    return None


@pytest.fixture(scope="session")
def test_db_url() -> str:
    """Provide the dedicated disposable test database URL or skip integration tests clearly."""
    url = _resolve_test_db_url()
    if not url:
        pytest.skip("TEST_DATABASE_URL not set; integration tests require disposable PostgreSQL.")
    return url


@pytest.fixture(scope="session")
def integration_settings(test_db_url: str) -> Settings:
    return Settings(
        APP_NAME="Customer 360 Integration Test",
        APP_ENV="test",
        DEBUG=False,
        API_V1_PREFIX="/api/v1",
        LOG_LEVEL="WARNING",
        DATABASE_URL=test_db_url,
        TEST_DATABASE_URL=test_db_url,
        CORS_ALLOWED_ORIGINS=["http://localhost:5173"],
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
    """HTTPX-backed TestClient wired to the live disposable PostgreSQL test database."""
    app = create_app(settings=integration_settings)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def make_failing_db_override() -> Any:
    """Return a FastAPI dependency yielding a session whose execute() raises OperationalError."""
    from sqlalchemy.exc import OperationalError

    class _FailingSession:
        def execute(self, *_args: Any, **_kwargs: Any) -> Any:
            raise OperationalError("SELECT 1", {}, Exception("simulated secret password=leak"))

    def _override() -> Generator[Any, None, None]:
        yield _FailingSession()

    return _override

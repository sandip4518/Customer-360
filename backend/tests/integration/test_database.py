"""Integration tests against the real disposable PostgreSQL 17 test database."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import create_db_engine, create_session_factory


@pytest.mark.integration
def test_sqlalchemy_connects_and_runs_query(db_session: Session) -> None:
    result = db_session.execute(text("SELECT 1")).scalar_one()
    assert result == 1


@pytest.mark.integration
def test_health_ready_returns_200_with_live_postgres(client_integration: TestClient) -> None:
    resp = client_integration.get("/health/ready")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ready", "database": "connected"}
    assert "X-Request-ID" in resp.headers


@pytest.mark.integration
def test_health_ready_returns_503_when_postgres_unreachable() -> None:
    from app.main import create_app

    unreachable = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="test",
        DATABASE_URL="postgresql+psycopg://bad:bad@127.0.0.1:59999/nope",
        DB_CONNECT_TIMEOUT=1,
    )
    app = create_app(settings=unreachable)
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.get("/health/ready")
        assert resp.status_code == 503
        assert resp.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
        assert "bad" not in resp.text


@pytest.mark.integration
def test_failed_transaction_rolls_back_cleanly(db_engine: Engine) -> None:
    factory = create_session_factory(db_engine)
    session = factory()
    try:
        session.execute(
            text("CREATE TEMP TABLE phase1_tx_check (id INT PRIMARY KEY) ON COMMIT DROP")
        )
        session.execute(text("INSERT INTO phase1_tx_check (id) VALUES (1)"))
        with pytest.raises(IntegrityError):
            session.execute(text("INSERT INTO phase1_tx_check (id) VALUES (1)"))
        session.rollback()
        # Session remains usable after explicit rollback.
        assert session.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        session.close()


@pytest.mark.integration
def test_session_data_does_not_leak_across_tests_write(db_session: Session) -> None:
    # Uses TEMP table because restricted runtime role intentionally lacks CREATE on public.
    db_session.execute(text("CREATE TEMP TABLE phase1_isolation_probe (id INT PRIMARY KEY)"))
    db_session.execute(text("INSERT INTO phase1_isolation_probe (id) VALUES (42)"))
    count = db_session.execute(text("SELECT COUNT(*) FROM phase1_isolation_probe")).scalar_one()
    assert count == 1


@pytest.mark.integration
def test_session_data_does_not_leak_across_tests_verify_clean(db_session: Session) -> None:
    exists = db_session.execute(
        text("SELECT to_regclass('pg_temp.phase1_isolation_probe')")
    ).scalar_one()
    assert exists is None


@pytest.mark.integration
def test_engine_disposal_and_reconnect(integration_settings: Settings) -> None:
    engine = create_db_engine(integration_settings)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()

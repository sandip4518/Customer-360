"""Centralized SQLAlchemy 2.x engine and request-scoped session management."""

from __future__ import annotations

import logging
from collections.abc import Generator

from fastapi import Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings

logger = logging.getLogger(__name__)


def create_db_engine(settings: Settings, database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy 2.x Engine using psycopg 3."""
    url = database_url if database_url is not None else settings.DATABASE_URL.get_secret_value()
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        connect_args={"connect_timeout": settings.DB_CONNECT_TIMEOUT},
        future=True,
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Build a non-autocommit SQLAlchemy 2.x sessionmaker."""
    return sessionmaker(
        bind=engine,
        class_=Session,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def get_db(request: Request) -> Generator[Session, None, None]:
    """Provide an isolated, request-scoped database session with rollback on error."""
    factory: sessionmaker[Session] = request.app.state.session_factory
    session = factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database_health(session: Session) -> bool:
    """Run a lightweight connectivity check without exposing driver internals or DSNs."""
    try:
        session.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError as exc:
        logger.warning(
            "Database readiness check failed",
            extra={"error_type": type(exc).__name__},
        )
        return False

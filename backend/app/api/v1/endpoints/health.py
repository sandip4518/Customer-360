"""Liveness and readiness health check endpoints (root-level, outside /api/v1)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import DatabaseUnavailableError
from app.db.session import check_database_health, get_db

health_router = APIRouter(prefix="/health", tags=["Health"])


class LivenessResponse(BaseModel):
    """Stable response returned when the FastAPI process is alive."""

    status: str
    service: str


class ReadinessResponse(BaseModel):
    """Response returned when the application and PostgreSQL database are ready."""

    status: str
    database: str


@health_router.get("/live", response_model=LivenessResponse, summary="Liveness probe")
def health_live(
    settings: Annotated[Settings, Depends(get_settings)],
) -> LivenessResponse:
    """Confirm the application process is running without requiring a database connection."""
    return LivenessResponse(status="alive", service=settings.APP_NAME)


@health_router.get("/ready", response_model=ReadinessResponse, summary="Readiness probe")
def health_ready(
    db: Annotated[Session, Depends(get_db)],
) -> ReadinessResponse:
    """Confirm the application can reach PostgreSQL using a lightweight query."""
    if not check_database_health(db):
        raise DatabaseUnavailableError("Database is currently unavailable.")
    return ReadinessResponse(status="ready", database="connected")

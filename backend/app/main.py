"""FastAPI application factory and lifespan orchestration."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.v1.endpoints.health import health_router
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import create_db_engine, create_session_factory

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application instance.

    Run locally via:
        uvicorn app.main:create_app --factory --reload
    """
    resolved_settings = settings if settings is not None else get_settings()
    configure_logging(log_level=resolved_settings.LOG_LEVEL, app_env=resolved_settings.APP_ENV)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_db_engine(resolved_settings)
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        app.state.settings = resolved_settings
        logger.info(
            "Application starting up",
            extra={
                "app_env": resolved_settings.APP_ENV,
                "version": __version__,
                "database_target": resolved_settings.safe_database_target,
                "openapi_enabled": resolved_settings.openapi_enabled,
            },
        )
        try:
            yield
        finally:
            logger.info("Application shutting down")
            engine.dispose()

    docs_url = "/docs" if resolved_settings.openapi_enabled else None
    redoc_url = "/redoc" if resolved_settings.openapi_enabled else None
    openapi_url = "/openapi.json" if resolved_settings.openapi_enabled else None

    app = FastAPI(
        title=resolved_settings.APP_NAME,
        description="Unified Customer Intelligence Platform — Phase 1 Core Backend Foundation",
        version=__version__,
        debug=resolved_settings.DEBUG,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )

    # Ensure Depends(get_settings) resolves to the injected Settings instance (e.g. in tests).
    app.dependency_overrides[get_settings] = lambda: resolved_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    # Operational health probes are mounted at root (outside /api/v1).
    app.include_router(health_router)
    # Versioned API router reserved for Phase 2+ business endpoints.
    app.include_router(api_v1_router, prefix=resolved_settings.API_V1_PREFIX)

    return app

"""Tenant-isolated Stage 7 ML monitoring & prediction observability API endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.core.config import Settings
from app.db.session import get_db
from app.schemas.ml_monitoring import (
    ModelDriftResponse,
    ModelHealthResponse,
    ModelPerformanceResponse,
    MonitoringEventResponse,
    MonitoringEventStatusUpdateRequest,
    PaginatedMonitoredModelsResponse,
    PaginatedMonitoringEventsResponse,
    PredictionObservabilityResponse,
)
from app.services.authorization import TenantPrincipal
from app.services.ml_monitoring_service import (
    get_model_drift,
    get_model_health,
    get_model_performance,
    get_model_prediction_observability,
    get_monitoring_event,
    list_monitored_models,
    list_monitoring_events,
    update_monitoring_event_status,
)

ml_monitoring_router = APIRouter(prefix="/ml/monitoring", tags=["ML Monitoring"])


@ml_monitoring_router.get(
    "/models",
    response_model=PaginatedMonitoredModelsResponse,
    summary="List monitored ML models with health snapshots (requires ml:read)",
)
def get_monitored_models(
    request: Request,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    window_start: Annotated[datetime | None, Query()] = None,
    window_end: Annotated[datetime | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedMonitoredModelsResponse:
    settings: Settings = request.app.state.settings
    return PaginatedMonitoredModelsResponse(
        **list_monitored_models(
            db,
            principal=principal,
            settings=settings,
            window_start=window_start,
            window_end=window_end,
            page=page,
            page_size=page_size,
        )
    )


@ml_monitoring_router.get(
    "/models/{model_id}/health",
    response_model=ModelHealthResponse,
    summary="Retrieve model health snapshot without deserializing artifacts (requires ml:read)",
)
def get_model_health_endpoint(
    request: Request,
    model_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    window_start: Annotated[datetime | None, Query()] = None,
    window_end: Annotated[datetime | None, Query()] = None,
    verify_artifact: Annotated[bool, Query()] = False,
) -> ModelHealthResponse:
    settings: Settings = request.app.state.settings
    return get_model_health(
        db,
        principal=principal,
        settings=settings,
        model_id=model_id,
        window_start=window_start,
        window_end=window_end,
        verify_artifact=verify_artifact,
    )


@ml_monitoring_router.get(
    "/models/{model_id}/predictions",
    response_model=PredictionObservabilityResponse,
    summary="Retrieve prediction volume, latency percentiles, and output drift (requires ml:read)",
)
def get_model_predictions_observability(
    model_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    window_start: Annotated[datetime | None, Query()] = None,
    window_end: Annotated[datetime | None, Query()] = None,
    reference_start: Annotated[datetime | None, Query()] = None,
    reference_end: Annotated[datetime | None, Query()] = None,
    currency_code: Annotated[str | None, Query(max_length=10)] = None,
) -> PredictionObservabilityResponse:
    return get_model_prediction_observability(
        db,
        principal=principal,
        model_id=model_id,
        window_start=window_start,
        window_end=window_end,
        reference_start=reference_start,
        reference_end=reference_end,
        currency_code=currency_code,
    )


@ml_monitoring_router.get(
    "/models/{model_id}/drift",
    response_model=ModelDriftResponse,
    summary="Assess feature distribution drift against reference window (requires ml:read)",
)
def get_model_drift_endpoint(
    request: Request,
    model_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    window_start: Annotated[datetime | None, Query()] = None,
    window_end: Annotated[datetime | None, Query()] = None,
    reference_start: Annotated[datetime | None, Query()] = None,
    reference_end: Annotated[datetime | None, Query()] = None,
    currency_code: Annotated[str | None, Query(max_length=10)] = None,
) -> ModelDriftResponse:
    settings: Settings = request.app.state.settings
    return get_model_drift(
        db,
        principal=principal,
        settings=settings,
        model_id=model_id,
        window_start=window_start,
        window_end=window_end,
        reference_start=reference_start,
        reference_end=reference_end,
        currency_code=currency_code,
    )


@ml_monitoring_router.get(
    "/models/{model_id}/performance",
    response_model=ModelPerformanceResponse,
    summary="Evaluate predictions strictly on matured actual outcomes (requires ml:read)",
)
def get_model_performance_endpoint(
    request: Request,
    model_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    window_start: Annotated[datetime | None, Query()] = None,
    window_end: Annotated[datetime | None, Query()] = None,
    data_available_through: Annotated[datetime | None, Query()] = None,
    currency_code: Annotated[str | None, Query(max_length=10)] = None,
) -> ModelPerformanceResponse:
    settings: Settings = request.app.state.settings
    return get_model_performance(
        db,
        principal=principal,
        settings=settings,
        model_id=model_id,
        window_start=window_start,
        window_end=window_end,
        data_available_through=data_available_through,
        currency_code=currency_code,
    )


@ml_monitoring_router.get(
    "/events",
    response_model=PaginatedMonitoringEventsResponse,
    summary="List paginated tenant-scoped monitoring events (requires ml:read)",
)
def get_monitoring_events(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    model_id: Annotated[uuid.UUID | None, Query()] = None,
    event_type: Annotated[str | None, Query(max_length=48)] = None,
    severity: Annotated[str | None, Query(max_length=16)] = None,
    resolution_status: Annotated[str | None, Query(max_length=16)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedMonitoringEventsResponse:
    return PaginatedMonitoringEventsResponse(
        **list_monitoring_events(
            db,
            principal=principal,
            model_id=model_id,
            event_type=event_type,
            severity=severity,
            resolution_status=resolution_status,
            page=page,
            page_size=page_size,
        )
    )


@ml_monitoring_router.get(
    "/events/{event_id}",
    response_model=MonitoringEventResponse,
    summary="Retrieve a single monitoring event (requires ml:read)",
)
def get_monitoring_event_detail(
    event_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MonitoringEventResponse:
    return MonitoringEventResponse.model_validate(
        get_monitoring_event(db, principal=principal, event_id=event_id)
    )


@ml_monitoring_router.patch(
    "/events/{event_id}/status",
    response_model=MonitoringEventResponse,
    summary="Acknowledge or resolve a monitoring event (requires ml:manage)",
)
def patch_monitoring_event_status(
    event_id: uuid.UUID,
    payload: MonitoringEventStatusUpdateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> MonitoringEventResponse:
    return MonitoringEventResponse.model_validate(
        update_monitoring_event_status(
            db,
            principal=principal,
            event_id=event_id,
            target_status=payload.resolution_status,
        )
    )

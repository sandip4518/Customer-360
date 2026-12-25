"""Pydantic v2 request/response schemas for Phase 7 Stage 7 ML monitoring APIs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

EventStatusUpdateStr = Literal["acknowledged", "resolved"]


class MonitoringLatencySummary(BaseModel):
    avg_ms: float | None = None
    median_ms: float | None = None
    p95_ms: float | None = None
    p99_ms: float | None = None
    sample_count: int = 0


class MonitoringThresholdsResponse(BaseModel):
    version: str
    source: str
    min_drift_samples: int
    min_prediction_drift_samples: int
    min_performance_samples: int
    psi_warning: float
    psi_critical: float
    ks_warning: float
    ks_critical: float
    categorical_tvd_warning: float
    categorical_tvd_critical: float
    failure_rate_warning: float
    failure_rate_critical: float
    p95_latency_ms_warning: float
    p95_latency_ms_critical: float


class ModelHealthResponse(BaseModel):
    """Model health snapshot (never leaks artifact_key or filesystem paths)."""

    model_id: uuid.UUID
    organization_id: uuid.UUID
    model_type: str
    model_version: str
    lifecycle_status: str
    is_active: bool
    dataset_provenance: str
    health_status: str
    artifact_integrity_status: str
    window_start: datetime
    window_end: datetime
    request_count: int
    success_count: int
    failure_count: int
    prediction_count: int
    failure_rate: float | None = None
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    error_categories: dict[str, int] = Field(default_factory=dict)
    latency: MonitoringLatencySummary
    open_event_count: int = 0
    note: str | None = None


class PaginatedMonitoredModelsResponse(BaseModel):
    items: list[ModelHealthResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PredictionObservabilityResponse(BaseModel):
    """Tenant-scoped volume, latency, failure rate, and prediction distribution drift."""

    model_id: uuid.UUID
    model_type: str
    model_version: str
    window_start: datetime
    window_end: datetime
    currency_code: str | None = None
    request_count: int
    success_count: int
    failure_count: int
    success_rate: float | None = None
    failure_rate: float | None = None
    persisted_prediction_count: int
    horizon_breakdown: dict[str, int] = Field(default_factory=dict)
    latency: MonitoringLatencySummary
    distribution_drift_status: str
    distribution_drift: dict[str, Any] = Field(default_factory=dict)
    thresholds: MonitoringThresholdsResponse


class ModelDriftResponse(BaseModel):
    model_id: uuid.UUID
    model_type: str
    model_version: str
    overall_status: str
    window_start: datetime
    window_end: datetime
    reference_window_start: datetime | None = None
    reference_window_end: datetime | None = None
    currency_code: str | None = None
    baseline_source: str | None = None
    features: list[dict[str, Any]] = Field(default_factory=list)
    thresholds: MonitoringThresholdsResponse
    reason: str | None = None


class ModelPerformanceResponse(BaseModel):
    model_id: uuid.UUID
    model_type: str
    model_version: str
    status: str
    is_follow_up_complete: bool
    evaluation_window_start: datetime
    evaluation_window_end: datetime
    data_available_through: datetime
    currency_code: str | None = None
    sample_count: int
    excluded_count: int
    metrics: dict[str, Any] = Field(default_factory=dict)
    baseline_metrics: dict[str, Any] = Field(default_factory=dict)
    degradation_deltas: dict[str, float] = Field(default_factory=dict)
    thresholds: MonitoringThresholdsResponse
    reason: str | None = None


class MonitoringEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    model_id: uuid.UUID
    model_version: str
    event_type: str
    severity: str
    resolution_status: str
    window_start: datetime | None = None
    window_end: datetime | None = None
    measured_value: float | None = None
    threshold_value: float | None = None
    threshold_version: str
    summary_message: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    detected_at: datetime
    resolved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PaginatedMonitoringEventsResponse(BaseModel):
    items: list[MonitoringEventResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class MonitoringEventStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution_status: EventStatusUpdateStr

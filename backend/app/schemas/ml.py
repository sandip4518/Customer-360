"""Pydantic v2 request and response schemas for Phase 7 Stage 5 ML registry APIs."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ModelTypeStr = Literal[
    "kmeans_segmentation",
    "churn_classification",
    "purchase_propensity",
    "value_regression",
]
ModelStatusStr = Literal[
    "not_started",
    "insufficient_data",
    "training",
    "trained",
    "failed",
    "retired",
]
ProvenanceStr = Literal["production", "synthetic_test", "benchmark"]
SupervisedModelTypeStr = Literal[
    "churn_classification",
    "purchase_propensity",
    "value_regression",
]
PredictionTypeStr = Literal["churn_probability", "purchase_propensity", "predicted_clv"]

_ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_CANONICAL_KEY_RE = re.compile(
    r"^[a-zA-Z0-9][a-zA-Z0-9_-]*/[a-zA-Z0-9][a-zA-Z0-9_-]*/[a-zA-Z0-9][a-zA-Z0-9_-]*\.joblib$"
)


class ArtifactMetadataInput(BaseModel):
    """Trusted server-side artifact metadata attached during model registration."""

    model_config = ConfigDict(extra="forbid")

    artifact_key: str = Field(min_length=5, max_length=255)
    artifact_checksum_sha256: str = Field(min_length=64, max_length=64)
    artifact_size_bytes: int = Field(ge=0)
    serializer: Literal["joblib"] = "joblib"

    @field_validator("artifact_key")
    @classmethod
    def validate_key(cls, value: str) -> str:
        if ".." in value or not _CANONICAL_KEY_RE.match(value):
            raise ValueError(
                "artifact_key must match '<org_id>/<model_type>/<model_id>.joblib' "
                "without traversal."
            )
        return value

    @field_validator("artifact_checksum_sha256")
    @classmethod
    def validate_sha(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _SHA256_RE.match(cleaned):
            raise ValueError("artifact_checksum_sha256 must be a 64-char hex SHA-256 digest.")
        return cleaned


class MLModelRegisterRequest(BaseModel):
    """Register a new ML model version (always created with is_active=False)."""

    model_config = ConfigDict(extra="forbid")

    model_type: ModelTypeStr
    model_name: str = Field(min_length=2, max_length=120)
    version: str = Field(min_length=1, max_length=64)
    algorithm: str = Field(min_length=1, max_length=80)
    status: ModelStatusStr = "not_started"
    dataset_provenance: ProvenanceStr
    dataset_reference: str = Field(min_length=1, max_length=128)
    feature_schema_version: str = Field(min_length=1, max_length=32)
    feature_definitions_version: str = Field(min_length=1, max_length=32)
    label_definition_version: str | None = Field(default=None, max_length=32)
    training_config_version: str = Field(default="v1.0.0", min_length=1, max_length=32)
    random_seed: int = Field(default=42, ge=0)
    training_window_start: datetime | None = None
    training_window_end: datetime | None = None
    training_cutoff: datetime | None = None
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    hyperparameters: dict[str, Any] = Field(default_factory=dict)
    evaluation_metrics: dict[str, Any] = Field(default_factory=dict)
    error_metadata: dict[str, Any] = Field(default_factory=dict)
    training_sample_count: int | None = Field(default=None, ge=0)
    validation_sample_count: int | None = Field(default=None, ge=0)
    holdout_sample_count: int | None = Field(default=None, ge=0)
    trained_at: datetime | None = None
    artifact: ArtifactMetadataInput | None = None

    @field_validator("currency_code")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not _ISO_CURRENCY_RE.match(cleaned):
            raise ValueError("currency_code must be a 3-letter ISO 4217 code.")
        return cleaned


class MLModelStatusTransitionRequest(BaseModel):
    """Explicit lifecycle transition payload (never activates a model)."""

    model_config = ConfigDict(extra="forbid")

    target_status: ModelStatusStr
    evaluation_metrics: dict[str, Any] | None = None
    error_metadata: dict[str, Any] | None = None
    training_sample_count: int | None = Field(default=None, ge=0)
    validation_sample_count: int | None = Field(default=None, ge=0)
    holdout_sample_count: int | None = Field(default=None, ge=0)
    trained_at: datetime | None = None
    artifact: ArtifactMetadataInput | None = None


class MLModelResponse(BaseModel):
    """Public model registry DTO (never leaks server filesystem root paths)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    model_type: str
    model_name: str
    version: str
    algorithm: str
    status: str
    is_active: bool
    dataset_provenance: str
    dataset_reference: str
    feature_schema_version: str
    feature_definitions_version: str
    label_definition_version: str | None
    training_config_version: str
    random_seed: int
    training_window_start: datetime | None
    training_window_end: datetime | None
    training_cutoff: datetime | None
    currency_code: str | None
    hyperparameters_json: dict[str, Any]
    evaluation_metrics_json: dict[str, Any]
    error_metadata_json: dict[str, Any]
    training_sample_count: int | None
    validation_sample_count: int | None
    holdout_sample_count: int | None
    artifact_checksum_sha256: str | None
    artifact_size_bytes: int | None
    serializer: str | None
    has_artifact: bool
    created_by_user_id: uuid.UUID | None
    trained_at: datetime | None
    activated_at: datetime | None
    retired_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MLModelEvaluationResponse(BaseModel):
    model_id: uuid.UUID
    model_type: str
    version: str
    algorithm: str
    status: str
    dataset_provenance: str
    feature_schema_version: str
    label_definition_version: str | None
    training_sample_count: int | None
    validation_sample_count: int | None
    holdout_sample_count: int | None
    evaluation_metrics: dict[str, Any]
    trained_at: datetime | None


class PaginatedModelsResponse(BaseModel):
    items: list[MLModelResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PredictionCreateItem(BaseModel):
    """Single supervised prediction write record (append-only, optional idempotency key)."""

    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID
    model_id: uuid.UUID
    prediction_type: PredictionTypeStr
    prediction_value: Decimal
    prediction_probability: Decimal | None = Field(default=None, ge=0, le=1)
    prediction_horizon_days: int | None = Field(default=None, gt=0)
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    risk_band: str | None = Field(default=None, max_length=20)
    feature_schema_version: str = Field(min_length=1, max_length=32)
    label_definition_version: str | None = Field(default=None, max_length=32)
    idempotency_key: str | None = Field(default=None, max_length=128)
    prediction_metadata: dict[str, Any] = Field(default_factory=dict)
    predicted_at: datetime

    @field_validator("currency_code")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not _ISO_CURRENCY_RE.match(cleaned):
            raise ValueError("currency_code must be a 3-letter ISO 4217 code.")
        return cleaned


class PredictionBatchCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PredictionCreateItem] = Field(min_length=1, max_length=500)


class CustomerPredictionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    model_id: uuid.UUID
    model_type: str
    model_version: str
    prediction_type: str
    prediction_value: Decimal
    prediction_probability: Decimal | None
    prediction_horizon_days: int | None
    currency_code: str | None
    risk_band: str | None
    feature_schema_version: str
    label_definition_version: str | None
    idempotency_key: str | None
    prediction_metadata_json: dict[str, Any]
    predicted_at: datetime
    created_at: datetime


class PaginatedPredictionsResponse(BaseModel):
    items: list[CustomerPredictionResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class SegmentDefinitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_key: str = Field(min_length=1, max_length=64)
    display_name: str | None = Field(default=None, max_length=120)
    segment_profile: dict[str, Any] = Field(default_factory=dict)


class SegmentMemberInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_key: str = Field(min_length=1, max_length=64)
    customer_id: uuid.UUID
    assignment_metadata: dict[str, Any] = Field(default_factory=dict)


class SegmentSnapshotCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: uuid.UUID
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    segments: list[SegmentDefinitionInput] = Field(min_length=1, max_length=50)
    members: list[SegmentMemberInput] = Field(default_factory=list, max_length=2000)

    @field_validator("currency_code")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not _ISO_CURRENCY_RE.match(cleaned):
            raise ValueError("currency_code must be a 3-letter ISO 4217 code.")
        return cleaned


class CustomerSegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    model_id: uuid.UUID
    segment_key: str
    display_name: str | None
    segment_profile_json: dict[str, Any]
    currency_code: str | None
    created_at: datetime


class PaginatedSegmentsResponse(BaseModel):
    items: list[CustomerSegmentResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class CustomerSegmentMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    segment_id: uuid.UUID
    model_id: uuid.UUID
    customer_id: uuid.UUID
    assignment_metadata_json: dict[str, Any]
    assigned_at: datetime


class PaginatedSegmentMembersResponse(BaseModel):
    items: list[CustomerSegmentMemberResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ---- Phase 7 Stage 6: Prediction Pipeline & Inference API schemas ----


class _BaseInferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observation_cutoff: datetime | None = None
    horizon_days: int | None = Field(default=None, gt=0, le=730)
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    model_id: uuid.UUID | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("observation_cutoff")
    @classmethod
    def validate_cutoff_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observation_cutoff must be timezone-aware (UTC).")
        return value

    @field_validator("currency_code")
    @classmethod
    def validate_inf_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not _ISO_CURRENCY_RE.match(cleaned):
            raise ValueError("currency_code must be a 3-letter ISO 4217 code.")
        return cleaned


class SingleInferenceRequest(_BaseInferenceRequest):
    """Request payload for single-customer churn, propensity, or CLV inference."""

    customer_id: uuid.UUID


class BatchInferenceRequest(_BaseInferenceRequest):
    """Bounded batch inference request (server enforces ML_INFERENCE_MAX_BATCH_SIZE)."""

    model_type: SupervisedModelTypeStr
    customer_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class InferenceCustomerOutcomeResponse(BaseModel):
    """Explicit per-customer inference outcome (never silently drops ineligible IDs)."""

    customer_id: uuid.UUID
    status: str
    prediction: CustomerPredictionResponse | None = None
    replayed: bool = False
    reason: str | None = None


class InferenceRunResponse(BaseModel):
    """Structured inference execution summary (zero internal artifact paths exposed)."""

    status: str
    model_id: uuid.UUID
    model_type: str
    model_version: str
    feature_schema_version: str
    feature_definitions_version: str
    observation_cutoff: datetime
    horizon_days: int
    currency_code: str | None = None
    predicted_at: datetime
    cache_hit: bool
    requested_count: int
    persisted_count: int
    replayed_count: int
    ineligible_count: int
    outcomes: list[InferenceCustomerOutcomeResponse]

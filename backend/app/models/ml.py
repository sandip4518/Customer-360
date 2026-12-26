"""Phase 7 Stage 5 ML model registry, prediction history, and segmentation ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MLModel(Base):
    """Organization-scoped ML model registry record (zero binary artifacts stored in DB)."""

    __tablename__ = "ml_models"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_ml_models_id_org"),
        UniqueConstraint(
            "organization_id",
            "model_type",
            "version",
            name="uq_ml_models_org_type_ver",
        ),
        CheckConstraint(
            "model_type IN ('kmeans_segmentation', 'churn_classification', "
            "'purchase_propensity', 'value_regression')",
            name="ml_model_type",
        ),
        CheckConstraint(
            "status IN ('not_started', 'insufficient_data', 'training', "
            "'trained', 'failed', 'retired')",
            name="ml_model_status",
        ),
        CheckConstraint(
            "dataset_provenance IN ('production', 'synthetic_test', 'benchmark')",
            name="ml_model_provenance",
        ),
        CheckConstraint(
            "is_active = FALSE OR (status = 'trained' AND dataset_provenance = 'production' "
            "AND activated_at IS NOT NULL)",
            name="ml_model_active_valid",
        ),
        CheckConstraint(
            "status <> 'retired' OR is_active = FALSE",
            name="ml_model_retired_inactive",
        ),
        CheckConstraint(
            "currency_code IS NULL OR currency_code ~ '^[A-Z]{3}$'",
            name="ml_model_currency_iso",
        ),
        CheckConstraint(
            "model_type <> 'value_regression' OR currency_code IS NOT NULL",
            name="ml_model_clv_currency_req",
        ),
        CheckConstraint(
            "artifact_key IS NULL OR (artifact_checksum_sha256 IS NOT NULL "
            "AND artifact_size_bytes IS NOT NULL AND serializer IS NOT NULL)",
            name="ml_model_artifact_complete",
        ),
        CheckConstraint(
            "artifact_checksum_sha256 IS NULL OR artifact_checksum_sha256 ~ '^[a-f0-9]{64}$'",
            name="ml_model_artifact_sha256",
        ),
        CheckConstraint(
            "artifact_size_bytes IS NULL OR artifact_size_bytes >= 0",
            name="ml_model_artifact_size_nonneg",
        ),
        CheckConstraint(
            "random_seed >= 0",
            name="ml_model_seed_nonneg",
        ),
        CheckConstraint(
            "training_sample_count IS NULL OR training_sample_count >= 0",
            name="ml_model_train_cnt_nonneg",
        ),
        CheckConstraint(
            "validation_sample_count IS NULL OR validation_sample_count >= 0",
            name="ml_model_val_cnt_nonneg",
        ),
        CheckConstraint(
            "holdout_sample_count IS NULL OR holdout_sample_count >= 0",
            name="ml_model_hold_cnt_nonneg",
        ),
        Index(
            "uq_ml_models_active_org_type",
            "organization_id",
            "model_type",
            unique=True,
            postgresql_where=text("is_active = true"),
        ),
        Index(
            "idx_ml_models_org_type_created",
            "organization_id",
            "model_type",
            text("created_at DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_type: Mapped[str] = mapped_column(String(40), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="not_started",
        server_default=text("'not_started'"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    dataset_provenance: Mapped[str] = mapped_column(String(24), nullable=False)
    dataset_reference: Mapped[str] = mapped_column(String(128), nullable=False)
    feature_schema_version: Mapped[str] = mapped_column(String(32), nullable=False)
    feature_definitions_version: Mapped[str] = mapped_column(String(32), nullable=False)
    label_definition_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    training_config_version: Mapped[str] = mapped_column(
        String(32), nullable=False, default="v1.0.0", server_default=text("'v1.0.0'")
    )
    random_seed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=42, server_default=text("42")
    )
    training_window_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    training_window_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    training_cutoff: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    currency_code: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    hyperparameters_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    evaluation_metrics_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    error_metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    training_sample_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    validation_sample_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    holdout_sample_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    artifact_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    artifact_checksum_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    artifact_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    serializer: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    trained_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class CustomerPrediction(Base):
    """Append-only history of supervised customer predictions (no segments here)."""

    __tablename__ = "customer_predictions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_customer_predictions_customer_org",
        ),
        ForeignKeyConstraint(
            ["model_id", "organization_id"],
            ["ml_models.id", "ml_models.organization_id"],
            ondelete="RESTRICT",
            name="fk_customer_predictions_model_org",
        ),
        CheckConstraint(
            "model_type IN ('churn_classification', 'purchase_propensity', 'value_regression')",
            name="pred_model_type_supervised",
        ),
        CheckConstraint(
            "prediction_type IN ('churn_probability', 'purchase_propensity', 'predicted_clv')",
            name="pred_type_supervised",
        ),
        CheckConstraint(
            "prediction_probability IS NULL OR "
            "(prediction_probability >= 0.0 AND prediction_probability <= 1.0)",
            name="pred_prob_range",
        ),
        CheckConstraint(
            "prediction_horizon_days IS NULL OR prediction_horizon_days > 0",
            name="pred_horizon_pos",
        ),
        CheckConstraint(
            "currency_code IS NULL OR currency_code ~ '^[A-Z]{3}$'",
            name="pred_currency_iso",
        ),
        CheckConstraint(
            "prediction_type <> 'predicted_clv' OR currency_code IS NOT NULL",
            name="pred_clv_currency_req",
        ),
        Index(
            "uq_customer_predictions_org_idemp",
            "organization_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "idx_customer_predictions_org_customer_time",
            "organization_id",
            "customer_id",
            text("predicted_at DESC"),
        ),
        Index(
            "idx_customer_predictions_org_model_time",
            "organization_id",
            "model_id",
            text("predicted_at DESC"),
        ),
        Index(
            "idx_customer_predictions_org_type_time",
            "organization_id",
            "model_type",
            text("predicted_at DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    model_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    model_type: Mapped[str] = mapped_column(String(40), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    prediction_type: Mapped[str] = mapped_column(String(40), nullable=False)
    prediction_value: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    prediction_probability: Mapped[Decimal | None] = mapped_column(Numeric(6, 5), nullable=True)
    prediction_horizon_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency_code: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    risk_band: Mapped[str | None] = mapped_column(String(20), nullable=True)
    feature_schema_version: Mapped[str] = mapped_column(String(32), nullable=False)
    label_definition_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prediction_metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    predicted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CustomerSegment(Base):
    """Unified customer segment snapshot (`ml_kmeans`, `rfm`, `rule`, or `static`)."""

    __tablename__ = "customer_segments"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_customer_segments_id_org"),
        ForeignKeyConstraint(
            ["model_id", "organization_id"],
            ["ml_models.id", "ml_models.organization_id"],
            ondelete="RESTRICT",
            name="fk_customer_segments_model_org",
        ),
        CheckConstraint(
            "segment_type IN ('ml_kmeans', 'rfm', 'rule', 'static')",
            name="segment_type",
        ),
        CheckConstraint(
            "(segment_type = 'ml_kmeans' AND model_id IS NOT NULL) "
            "OR (segment_type <> 'ml_kmeans' AND model_id IS NULL)",
            name="model_ref_match",
        ),
        CheckConstraint(
            "lifecycle_status IN ('draft', 'active', 'archived')",
            name="lifecycle_status",
        ),
        CheckConstraint("snapshot_version >= 1", name="snapshot_ver_pos"),
        CheckConstraint("member_count >= 0", name="member_cnt_nonneg"),
        CheckConstraint("jsonb_typeof(definition_json) = 'object'", name="definition_obj"),
        CheckConstraint(
            "currency_code IS NULL OR currency_code ~ '^[A-Z]{3}$'",
            name="segment_currency_iso",
        ),
        CheckConstraint(
            "segment_type <> 'rfm' OR currency_code IS NOT NULL",
            name="rfm_currency_req",
        ),
        Index(
            "uq_customer_segments_org_model_key_ml",
            "organization_id",
            "model_id",
            "segment_key",
            unique=True,
            postgresql_where=text("model_id IS NOT NULL"),
        ),
        Index(
            "uq_customer_segments_org_key_current_nonml",
            "organization_id",
            "segment_key",
            unique=True,
            postgresql_where=text("model_id IS NULL AND is_current = true"),
        ),
        Index(
            "uq_customer_segments_org_key_ver_nonml",
            "organization_id",
            "segment_key",
            "snapshot_version",
            unique=True,
            postgresql_where=text("model_id IS NULL"),
        ),
        Index(
            "idx_customer_segments_org_model",
            "organization_id",
            "model_id",
        ),
        Index(
            "idx_customer_segments_org_type_current",
            "organization_id",
            "segment_type",
            "is_current",
        ),
        Index(
            "idx_customer_segments_org_key_ver",
            "organization_id",
            "segment_key",
            text("snapshot_version DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    segment_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="ml_kmeans", server_default=text("'ml_kmeans'")
    )
    segment_key: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    definition_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    segment_profile_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    currency_code: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    snapshot_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    lifecycle_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="active", server_default=text("'active'")
    )
    member_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    last_refreshed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class CustomerSegmentMember(Base):
    """Historical snapshot mapping a canonical customer to a versioned segment."""

    __tablename__ = "customer_segment_members"
    __table_args__ = (
        ForeignKeyConstraint(
            ["segment_id", "organization_id"],
            ["customer_segments.id", "customer_segments.organization_id"],
            ondelete="RESTRICT",
            name="fk_segment_members_segment_org",
        ),
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_segment_members_customer_org",
        ),
        ForeignKeyConstraint(
            ["model_id", "organization_id"],
            ["ml_models.id", "ml_models.organization_id"],
            ondelete="RESTRICT",
            name="fk_segment_members_model_org",
        ),
        CheckConstraint(
            "source_type IN ('ml_kmeans', 'rfm', 'rule', 'static')",
            name="source_type",
        ),
        CheckConstraint(
            "(source_type = 'ml_kmeans' AND model_id IS NOT NULL) "
            "OR (source_type <> 'ml_kmeans' AND model_id IS NULL)",
            name="model_match",
        ),
        CheckConstraint("snapshot_version >= 1", name="snapshot_ver_pos"),
        CheckConstraint(
            "(is_current = true AND removed_at IS NULL) OR (is_current = false)",
            name="removed_state",
        ),
        Index(
            "uq_segment_member_org_model_cust_ml",
            "organization_id",
            "model_id",
            "customer_id",
            unique=True,
            postgresql_where=text("model_id IS NOT NULL"),
        ),
        Index(
            "uq_segment_member_org_seg_cust_current_nonml",
            "organization_id",
            "segment_id",
            "customer_id",
            unique=True,
            postgresql_where=text("model_id IS NULL AND is_current = true"),
        ),
        Index(
            "idx_segment_members_org_segment",
            "organization_id",
            "segment_id",
        ),
        Index(
            "idx_segment_members_org_seg_current",
            "organization_id",
            "segment_id",
            "is_current",
        ),
        Index(
            "idx_segment_members_org_customer_time",
            "organization_id",
            "customer_id",
            text("assigned_at DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    segment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    model_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    snapshot_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="ml_kmeans", server_default=text("'ml_kmeans'")
    )
    added_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    assignment_metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MLMonitoringEvent(Base):
    """Tenant-isolated ML monitoring alert/event lifecycle record (zero customer PII)."""

    __tablename__ = "ml_monitoring_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["model_id", "organization_id"],
            ["ml_models.id", "ml_models.organization_id"],
            ondelete="RESTRICT",
            name="fk_ml_monitoring_events_model_org",
        ),
        CheckConstraint(
            "event_type IN ('ARTIFACT_INTEGRITY_FAILURE', 'HIGH_INFERENCE_FAILURE_RATE', "
            "'EXCESSIVE_INFERENCE_LATENCY', 'DATA_DRIFT', 'PREDICTION_DRIFT', "
            "'INSUFFICIENT_REFERENCE_POPULATION', 'PERFORMANCE_DEGRADATION')",
            name="ml_mon_event_type",
        ),
        CheckConstraint(
            "severity IN ('INFO', 'WARNING', 'CRITICAL')",
            name="ml_mon_event_severity",
        ),
        CheckConstraint(
            "resolution_status IN ('open', 'acknowledged', 'resolved')",
            name="ml_mon_event_resolution",
        ),
        CheckConstraint(
            "resolution_status <> 'resolved' OR resolved_at IS NOT NULL",
            name="ml_mon_event_resolved_ts",
        ),
        Index(
            "idx_ml_monitoring_events_org_detected",
            "organization_id",
            text("detected_at DESC"),
        ),
        Index(
            "idx_ml_monitoring_events_org_model_status",
            "organization_id",
            "model_id",
            "resolution_status",
        ),
        Index(
            "idx_ml_monitoring_events_org_type_sev",
            "organization_id",
            "event_type",
            "severity",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    resolution_status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="open",
        server_default=text("'open'"),
    )
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    measured_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_version: Mapped[str] = mapped_column(
        String(32), nullable=False, default="v1.0.0", server_default=text("'v1.0.0'")
    )
    summary_message: Mapped[str] = mapped_column(String(500), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

"""Phase 7 Stage 5 additive ML registry, predictions, segments, RLS, and RBAC sync.

Revision ID: 0006_phase7_ml_registry
Revises: 0005_phase6_analytics_indexes
Create Date: 2026-12-25
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.permissions import ROLE_PERMISSIONS, RoleName

revision: str = "0006_phase7_ml_registry"
down_revision: str | None = "0005_phase6_analytics_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORG_EXPR = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
_ML_TABLES = (
    "ml_models",
    "customer_predictions",
    "customer_segments",
    "customer_segment_members",
)


def _runtime_role_name() -> str:
    return os.getenv("APP_DB_USER", "customer360_app")


def upgrade() -> None:
    # 1. ml_models
    op.create_table(
        "ml_models",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("model_type", sa.String(40), nullable=False),
        sa.Column("model_name", sa.String(120), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("algorithm", sa.String(80), nullable=False),
        sa.Column(
            "status",
            sa.String(24),
            nullable=False,
            server_default=sa.text("'not_started'"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("dataset_provenance", sa.String(24), nullable=False),
        sa.Column("dataset_reference", sa.String(128), nullable=False),
        sa.Column("feature_schema_version", sa.String(32), nullable=False),
        sa.Column("feature_definitions_version", sa.String(32), nullable=False),
        sa.Column("label_definition_version", sa.String(32), nullable=True),
        sa.Column(
            "training_config_version",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'v1.0.0'"),
        ),
        sa.Column("random_seed", sa.Integer(), nullable=False, server_default=sa.text("42")),
        sa.Column("training_window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("training_window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("training_cutoff", sa.DateTime(timezone=True), nullable=True),
        sa.Column("currency_code", sa.CHAR(3), nullable=True),
        sa.Column(
            "hyperparameters_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "evaluation_metrics_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "error_metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("training_sample_count", sa.Integer(), nullable=True),
        sa.Column("validation_sample_count", sa.Integer(), nullable=True),
        sa.Column("holdout_sample_count", sa.Integer(), nullable=True),
        sa.Column("artifact_key", sa.String(255), nullable=True),
        sa.Column("artifact_checksum_sha256", sa.CHAR(64), nullable=True),
        sa.Column("artifact_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("serializer", sa.String(32), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("trained_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("id", "organization_id", name="uq_ml_models_id_org"),
        sa.UniqueConstraint(
            "organization_id",
            "model_type",
            "version",
            name="uq_ml_models_org_type_ver",
        ),
        sa.CheckConstraint(
            "model_type IN ('kmeans_segmentation', 'churn_classification', "
            "'purchase_propensity', 'value_regression')",
            name="ck_ml_models_ml_model_type",
        ),
        sa.CheckConstraint(
            "status IN ('not_started', 'insufficient_data', 'training', "
            "'trained', 'failed', 'retired')",
            name="ck_ml_models_ml_model_status",
        ),
        sa.CheckConstraint(
            "dataset_provenance IN ('production', 'synthetic_test', 'benchmark')",
            name="ck_ml_models_ml_model_provenance",
        ),
        sa.CheckConstraint(
            "is_active = FALSE OR (status = 'trained' AND dataset_provenance = 'production' "
            "AND activated_at IS NOT NULL)",
            name="ck_ml_models_ml_model_active_valid",
        ),
        sa.CheckConstraint(
            "status <> 'retired' OR is_active = FALSE",
            name="ck_ml_models_ml_model_retired_inactive",
        ),
        sa.CheckConstraint(
            "currency_code IS NULL OR currency_code ~ '^[A-Z]{3}$'",
            name="ck_ml_models_ml_model_currency_iso",
        ),
        sa.CheckConstraint(
            "model_type <> 'value_regression' OR currency_code IS NOT NULL",
            name="ck_ml_models_ml_model_clv_currency_req",
        ),
        sa.CheckConstraint(
            "artifact_key IS NULL OR (artifact_checksum_sha256 IS NOT NULL "
            "AND artifact_size_bytes IS NOT NULL AND serializer IS NOT NULL)",
            name="ck_ml_models_ml_model_artifact_complete",
        ),
        sa.CheckConstraint(
            "artifact_checksum_sha256 IS NULL OR artifact_checksum_sha256 ~ '^[a-f0-9]{64}$'",
            name="ck_ml_models_ml_model_artifact_sha256",
        ),
        sa.CheckConstraint(
            "artifact_size_bytes IS NULL OR artifact_size_bytes >= 0",
            name="ck_ml_models_ml_model_artifact_size_nonneg",
        ),
        sa.CheckConstraint("random_seed >= 0", name="ck_ml_models_ml_model_seed_nonneg"),
        sa.CheckConstraint(
            "training_sample_count IS NULL OR training_sample_count >= 0",
            name="ck_ml_models_ml_model_train_cnt_nonneg",
        ),
        sa.CheckConstraint(
            "validation_sample_count IS NULL OR validation_sample_count >= 0",
            name="ck_ml_models_ml_model_val_cnt_nonneg",
        ),
        sa.CheckConstraint(
            "holdout_sample_count IS NULL OR holdout_sample_count >= 0",
            name="ck_ml_models_ml_model_hold_cnt_nonneg",
        ),
    )
    op.create_index(
        "uq_ml_models_active_org_type",
        "ml_models",
        ["organization_id", "model_type"],
        unique=True,
        postgresql_where=sa.text("is_active = true"),
    )
    op.create_index(
        "idx_ml_models_org_type_created",
        "ml_models",
        ["organization_id", "model_type", sa.text("created_at DESC")],
    )

    # 2. customer_predictions (append-only)
    op.create_table(
        "customer_predictions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("model_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("model_type", sa.String(40), nullable=False),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("prediction_type", sa.String(40), nullable=False),
        sa.Column("prediction_value", sa.Numeric(14, 4), nullable=False),
        sa.Column("prediction_probability", sa.Numeric(6, 5), nullable=True),
        sa.Column("prediction_horizon_days", sa.Integer(), nullable=True),
        sa.Column("currency_code", sa.CHAR(3), nullable=True),
        sa.Column("risk_band", sa.String(20), nullable=True),
        sa.Column("feature_schema_version", sa.String(32), nullable=False),
        sa.Column("label_definition_version", sa.String(32), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column(
            "prediction_metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("predicted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_customer_predictions_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["model_id", "organization_id"],
            ["ml_models.id", "ml_models.organization_id"],
            ondelete="RESTRICT",
            name="fk_customer_predictions_model_org",
        ),
        sa.CheckConstraint(
            "model_type IN ('churn_classification', 'purchase_propensity', 'value_regression')",
            name="ck_customer_predictions_pred_model_type_supervised",
        ),
        sa.CheckConstraint(
            "prediction_type IN ('churn_probability', 'purchase_propensity', 'predicted_clv')",
            name="ck_customer_predictions_pred_type_supervised",
        ),
        sa.CheckConstraint(
            "prediction_probability IS NULL OR "
            "(prediction_probability >= 0.0 AND prediction_probability <= 1.0)",
            name="ck_customer_predictions_pred_prob_range",
        ),
        sa.CheckConstraint(
            "prediction_horizon_days IS NULL OR prediction_horizon_days > 0",
            name="ck_customer_predictions_pred_horizon_pos",
        ),
        sa.CheckConstraint(
            "currency_code IS NULL OR currency_code ~ '^[A-Z]{3}$'",
            name="ck_customer_predictions_pred_currency_iso",
        ),
        sa.CheckConstraint(
            "prediction_type <> 'predicted_clv' OR currency_code IS NOT NULL",
            name="ck_customer_predictions_pred_clv_currency_req",
        ),
    )
    op.create_index(
        "uq_customer_predictions_org_idemp",
        "customer_predictions",
        ["organization_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "idx_customer_predictions_org_customer_time",
        "customer_predictions",
        ["organization_id", "customer_id", sa.text("predicted_at DESC")],
    )
    op.create_index(
        "idx_customer_predictions_org_model_time",
        "customer_predictions",
        ["organization_id", "model_id", sa.text("predicted_at DESC")],
    )
    op.create_index(
        "idx_customer_predictions_org_type_time",
        "customer_predictions",
        ["organization_id", "model_type", sa.text("predicted_at DESC")],
    )

    # 3. customer_segments
    op.create_table(
        "customer_segments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("model_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("segment_key", sa.String(64), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=True),
        sa.Column(
            "segment_profile_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("currency_code", sa.CHAR(3), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("id", "organization_id", name="uq_customer_segments_id_org"),
        sa.UniqueConstraint(
            "organization_id",
            "model_id",
            "segment_key",
            name="uq_customer_segments_org_model_key",
        ),
        sa.ForeignKeyConstraint(
            ["model_id", "organization_id"],
            ["ml_models.id", "ml_models.organization_id"],
            ondelete="RESTRICT",
            name="fk_customer_segments_model_org",
        ),
        sa.CheckConstraint(
            "currency_code IS NULL OR currency_code ~ '^[A-Z]{3}$'",
            name="ck_customer_segments_segment_currency_iso",
        ),
    )
    op.create_index(
        "idx_customer_segments_org_model",
        "customer_segments",
        ["organization_id", "model_id"],
    )

    # 4. customer_segment_members
    op.create_table(
        "customer_segment_members",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("segment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("model_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "assignment_metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "organization_id",
            "model_id",
            "customer_id",
            name="uq_segment_member_org_model_customer",
        ),
        sa.ForeignKeyConstraint(
            ["segment_id", "organization_id"],
            ["customer_segments.id", "customer_segments.organization_id"],
            ondelete="RESTRICT",
            name="fk_segment_members_segment_org",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_segment_members_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["model_id", "organization_id"],
            ["ml_models.id", "ml_models.organization_id"],
            ondelete="RESTRICT",
            name="fk_segment_members_model_org",
        ),
    )
    op.create_index(
        "idx_segment_members_org_segment",
        "customer_segment_members",
        ["organization_id", "segment_id"],
    )
    op.create_index(
        "idx_segment_members_org_customer_time",
        "customer_segment_members",
        ["organization_id", "customer_id", sa.text("assigned_at DESC")],
    )

    # 5. Enable + FORCE RLS and strict tenant isolation policies on all 4 tables.
    for table in _ML_TABLES:
        op.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY {table}_tenant_isolation ON {table} "
                f"USING (organization_id = {_ORG_EXPR}) "
                f"WITH CHECK (organization_id = {_ORG_EXPR})"
            )
        )

    # 6. Least-privilege runtime role grants (customer_predictions is append-only!).
    role_name = _runtime_role_name()
    op.execute(
        sa.text(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role_name}') THEN
                    GRANT SELECT, INSERT, UPDATE ON
                        ml_models, customer_segments, customer_segment_members
                        TO {role_name};
                    GRANT SELECT, INSERT ON customer_predictions TO {role_name};
                END IF;
            END $$;
            """
        )
    )

    # 7. Sync seeded role permissions_json with Phase 7 Stage 5 ML permissions.
    conn = op.get_bind()
    for role in RoleName:
        perms = sorted(p.value for p in ROLE_PERMISSIONS[role])
        conn.execute(
            sa.text("UPDATE roles SET permissions_json = CAST(:perms AS jsonb) WHERE name = :name"),
            {"perms": json.dumps(perms), "name": role.value},
        )


def downgrade() -> None:
    # Remove ML permissions from seeded role permissions_json.
    ml_perms = {"ml:read", "ml:train", "ml:predict", "ml:manage"}
    conn = op.get_bind()
    for role in RoleName:
        perms = sorted(p.value for p in ROLE_PERMISSIONS[role] if p.value not in ml_perms)
        conn.execute(
            sa.text("UPDATE roles SET permissions_json = CAST(:perms AS jsonb) WHERE name = :name"),
            {"perms": json.dumps(perms), "name": role.value},
        )

    for table in reversed(_ML_TABLES):
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}"))
        op.drop_table(table)

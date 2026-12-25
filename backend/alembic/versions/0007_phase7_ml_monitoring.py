"""Phase 7 Stage 7 additive ML monitoring events table with forced RLS.

Revision ID: 0007_phase7_ml_monitoring
Revises: 0006_phase7_ml_registry
Create Date: 2026-12-25
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007_phase7_ml_monitoring"
down_revision = "0006_phase7_ml_registry"
branch_labels = None
depends_on = None

_APP_ROLE = "customer360_app"


def upgrade() -> None:
    op.create_table(
        "ml_monitoring_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("model_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column(
            "resolution_status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'open'"),
        ),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("measured_value", sa.Float(), nullable=True),
        sa.Column("threshold_value", sa.Float(), nullable=True),
        sa.Column(
            "threshold_version",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'v1.0.0'"),
        ),
        sa.Column("summary_message", sa.String(length=500), nullable=False),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["model_id", "organization_id"],
            ["ml_models.id", "ml_models.organization_id"],
            ondelete="RESTRICT",
            name="fk_ml_monitoring_events_model_org",
        ),
        sa.CheckConstraint(
            "event_type IN ('ARTIFACT_INTEGRITY_FAILURE', 'HIGH_INFERENCE_FAILURE_RATE', "
            "'EXCESSIVE_INFERENCE_LATENCY', 'DATA_DRIFT', 'PREDICTION_DRIFT', "
            "'INSUFFICIENT_REFERENCE_POPULATION', 'PERFORMANCE_DEGRADATION')",
            name="ml_mon_event_type",
        ),
        sa.CheckConstraint(
            "severity IN ('INFO', 'WARNING', 'CRITICAL')",
            name="ml_mon_event_severity",
        ),
        sa.CheckConstraint(
            "resolution_status IN ('open', 'acknowledged', 'resolved')",
            name="ml_mon_event_resolution",
        ),
        sa.CheckConstraint(
            "resolution_status <> 'resolved' OR resolved_at IS NOT NULL",
            name="ml_mon_event_resolved_ts",
        ),
    )
    op.create_index(
        "idx_ml_monitoring_events_org_detected",
        "ml_monitoring_events",
        ["organization_id", sa.text("detected_at DESC")],
    )
    op.create_index(
        "idx_ml_monitoring_events_org_model_status",
        "ml_monitoring_events",
        ["organization_id", "model_id", "resolution_status"],
    )
    op.create_index(
        "idx_ml_monitoring_events_org_type_sev",
        "ml_monitoring_events",
        ["organization_id", "event_type", "severity"],
    )

    op.execute("ALTER TABLE ml_monitoring_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ml_monitoring_events FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY ml_monitoring_events_tenant_isolation ON ml_monitoring_events
            FOR ALL
            USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
            WITH CHECK (
                organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
        """
    )

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{_APP_ROLE}') THEN
                REVOKE ALL PRIVILEGES ON TABLE ml_monitoring_events FROM {_APP_ROLE};
                GRANT SELECT, INSERT, UPDATE ON TABLE ml_monitoring_events TO {_APP_ROLE};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS ml_monitoring_events_tenant_isolation ON ml_monitoring_events"
    )
    op.drop_index("idx_ml_monitoring_events_org_type_sev", table_name="ml_monitoring_events")
    op.drop_index("idx_ml_monitoring_events_org_model_status", table_name="ml_monitoring_events")
    op.drop_index("idx_ml_monitoring_events_org_detected", table_name="ml_monitoring_events")
    op.drop_table("ml_monitoring_events")

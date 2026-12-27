"""Phase 8 Stage 3 additive CX tables: interactions, followups, customer_feedback.

Revision ID: 0009_phase8_interactions
Revises: 0008_phase8_segments_lifecycle
Create Date: 2026-12-27

Implements tenant-scoped interactions (workspace/internal_note visibility), follow-ups,
and structured feedback/NPS tables with composite tenant FKs, forced RLS, least-privilege
`customer360_app` grants (no DELETE), and 12 RBAC permissions synced into `roles`.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.permissions import ROLE_PERMISSIONS, RoleName

revision: str = "0009_phase8_interactions"
down_revision: str | None = "0008_phase8_segments_lifecycle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORG_EXPR = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
_CX_TABLES = ("interactions", "followups", "customer_feedback")
_STAGE3_PERMS = frozenset(
    {
        "interactions:read",
        "interactions:create",
        "interactions:update",
        "interactions:manage",
        "interactions:read_internal",
        "followups:read",
        "followups:create",
        "followups:update",
        "followups:manage",
        "feedback:read",
        "feedback:create",
        "feedback:manage",
    }
)


def _runtime_role_name() -> str:
    return os.getenv("APP_DB_USER", "customer360_app")


def upgrade() -> None:
    # 1. interactions
    op.create_table(
        "interactions",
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
        sa.Column("interaction_type", sa.String(32), nullable=False),
        sa.Column("channel", sa.String(32), nullable=True),
        sa.Column("subject", sa.String(255), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "visibility",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'workspace'"),
        ),
        sa.Column("direction", sa.String(16), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("source_system_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_record_id", sa.String(120), nullable=True),
        sa.Column(
            "provenance_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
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
        sa.UniqueConstraint("id", "organization_id", name="uq_interactions_id_org"),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_interactions_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_interactions_source_org",
        ),
        sa.CheckConstraint(
            "interaction_type IN ('call', 'email', 'meeting', 'website_activity', "
            "'app_activity', 'sales_interaction', 'support_interaction', 'note', 'feedback')",
            name="ck_interactions_interaction_type",
        ),
        sa.CheckConstraint(
            "visibility IN ('workspace', 'internal_note')",
            name="ck_interactions_visibility",
        ),
        sa.CheckConstraint(
            "direction IS NULL OR direction IN ('inbound', 'outbound', 'internal')",
            name="ck_interactions_direction",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(provenance_json) = 'object'",
            name="ck_interactions_provenance_obj",
        ),
    )
    op.create_index(
        "uq_interactions_source_ext",
        "interactions",
        ["organization_id", "source_system_id", "source_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND source_record_id IS NOT NULL"),
    )
    op.create_index(
        "idx_interactions_org_cust_time",
        "interactions",
        ["organization_id", "customer_id", sa.text("occurred_at DESC")],
    )
    op.create_index(
        "idx_interactions_org_type_time",
        "interactions",
        ["organization_id", "interaction_type", sa.text("occurred_at DESC")],
    )
    op.create_index(
        "idx_interactions_org_vis_time",
        "interactions",
        ["organization_id", "visibility", sa.text("occurred_at DESC")],
    )
    op.create_index(
        "idx_interactions_org_owner_time",
        "interactions",
        ["organization_id", "owner_user_id", sa.text("occurred_at DESC")],
    )

    # 2. followups
    op.create_table(
        "followups",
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
        sa.Column("interaction_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "assigned_to_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "priority",
            sa.String(16),
            nullable=False,
            server_default=sa.text("'medium'"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.UniqueConstraint("id", "organization_id", name="uq_followups_id_org"),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_followups_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["interaction_id", "organization_id"],
            ["interactions.id", "interactions.organization_id"],
            ondelete="RESTRICT",
            name="fk_followups_interaction_org",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'in_progress', 'completed', 'cancelled')",
            name="ck_followups_status",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_followups_priority",
        ),
        sa.CheckConstraint(
            "status <> 'completed' OR completed_at IS NOT NULL",
            name="ck_followups_completed_ts",
        ),
    )
    op.create_index(
        "idx_followups_org_status_due",
        "followups",
        ["organization_id", "status", "due_at"],
    )
    op.create_index(
        "idx_followups_org_cust_due",
        "followups",
        ["organization_id", "customer_id", "due_at"],
    )
    op.create_index(
        "idx_followups_org_assigned_status",
        "followups",
        ["organization_id", "assigned_to_user_id", "status"],
    )

    # 3. customer_feedback
    op.create_table(
        "customer_feedback",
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
        sa.Column("interaction_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("feedback_type", sa.String(24), nullable=False),
        sa.Column("rating_scale", sa.String(16), nullable=True),
        sa.Column("score", sa.Numeric(4, 2), nullable=True),
        sa.Column("nps_category", sa.String(16), nullable=True),
        sa.Column("feedback_text", sa.Text(), nullable=True),
        sa.Column(
            "feedback_source",
            sa.String(40),
            nullable=False,
            server_default=sa.text("'manual'"),
        ),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("source_system_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_record_id", sa.String(120), nullable=True),
        sa.Column(
            "provenance_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("id", "organization_id", name="uq_customer_feedback_id_org"),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_feedback_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["interaction_id", "organization_id"],
            ["interactions.id", "interactions.organization_id"],
            ondelete="RESTRICT",
            name="fk_feedback_interaction_org",
        ),
        sa.ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_feedback_source_org",
        ),
        sa.CheckConstraint(
            "feedback_type IN ('nps', 'csat', 'ces', 'survey', 'review', 'general')",
            name="ck_customer_feedback_feedback_type",
        ),
        sa.CheckConstraint(
            "rating_scale IS NULL OR rating_scale IN ('0-10', '1-5', '1-7', '1-10')",
            name="ck_customer_feedback_rating_scale",
        ),
        sa.CheckConstraint(
            "feedback_type <> 'nps' OR rating_scale = '0-10'",
            name="ck_customer_feedback_nps_scale_req",
        ),
        sa.CheckConstraint(
            "score IS NULL OR rating_scale IS NOT NULL",
            name="ck_customer_feedback_score_scale_req",
        ),
        sa.CheckConstraint(
            "rating_scale <> '0-10' OR score IS NULL OR (score >= 0 AND score <= 10)",
            name="ck_customer_feedback_score_0_10",
        ),
        sa.CheckConstraint(
            "rating_scale <> '1-5' OR score IS NULL OR (score >= 1 AND score <= 5)",
            name="ck_customer_feedback_score_1_5",
        ),
        sa.CheckConstraint(
            "rating_scale <> '1-7' OR score IS NULL OR (score >= 1 AND score <= 7)",
            name="ck_customer_feedback_score_1_7",
        ),
        sa.CheckConstraint(
            "rating_scale <> '1-10' OR score IS NULL OR (score >= 1 AND score <= 10)",
            name="ck_customer_feedback_score_1_10",
        ),
        sa.CheckConstraint(
            "nps_category IS NULL OR nps_category IN ('detractor', 'passive', 'promoter')",
            name="ck_customer_feedback_nps_category",
        ),
        sa.CheckConstraint(
            "nps_category IS NULL OR (feedback_type = 'nps' AND score IS NOT NULL)",
            name="ck_customer_feedback_nps_cat_req",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(provenance_json) = 'object'",
            name="ck_customer_feedback_provenance_obj",
        ),
    )
    op.create_index(
        "uq_feedback_source_ext",
        "customer_feedback",
        ["organization_id", "source_system_id", "source_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND source_record_id IS NOT NULL"),
    )
    op.create_index(
        "uq_feedback_interaction",
        "customer_feedback",
        ["organization_id", "interaction_id"],
        unique=True,
        postgresql_where=sa.text("interaction_id IS NOT NULL"),
    )
    op.create_index(
        "idx_feedback_org_cust_time",
        "customer_feedback",
        ["organization_id", "customer_id", sa.text("collected_at DESC")],
    )
    op.create_index(
        "idx_feedback_org_type_time",
        "customer_feedback",
        ["organization_id", "feedback_type", sa.text("collected_at DESC")],
    )

    # 4. Enable + FORCE RLS and least-privilege grants (NO DELETE).
    role_name = _runtime_role_name()
    for table in _CX_TABLES:
        op.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY {table}_tenant_isolation ON {table} "
                f"USING (organization_id = {_ORG_EXPR}) "
                f"WITH CHECK (organization_id = {_ORG_EXPR})"
            )
        )
    op.execute(
        sa.text(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role_name}') THEN
                    REVOKE ALL PRIVILEGES ON TABLE
                        interactions, followups, customer_feedback
                        FROM {role_name};
                    GRANT SELECT, INSERT, UPDATE ON TABLE
                        interactions, followups, customer_feedback
                        TO {role_name};
                END IF;
            END $$;
            """
        )
    )

    # 5. Sync seeded role permissions_json with Phase 8 Stage 3 CX permissions.
    conn = op.get_bind()
    for role in RoleName:
        perms = sorted(p.value for p in ROLE_PERMISSIONS[role])
        conn.execute(
            sa.text("UPDATE roles SET permissions_json = CAST(:perms AS jsonb) WHERE name = :name"),
            {"perms": json.dumps(perms), "name": role.value},
        )


def downgrade() -> None:
    conn = op.get_bind()
    for role in RoleName:
        perms = sorted(p.value for p in ROLE_PERMISSIONS[role] if p.value not in _STAGE3_PERMS)
        conn.execute(
            sa.text("UPDATE roles SET permissions_json = CAST(:perms AS jsonb) WHERE name = :name"),
            {"perms": json.dumps(perms), "name": role.value},
        )
    for table in reversed(_CX_TABLES):
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}"))
        op.drop_table(table)

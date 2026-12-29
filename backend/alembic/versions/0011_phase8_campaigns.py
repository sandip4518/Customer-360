"""Phase 8 Stage 5 additive campaign tables: campaigns, campaign_audience_members, campaign_events.

Revision ID: 0011_phase8_campaigns
Revises: 0010_phase8_support_tickets
Create Date: 2026-12-29

Creates tenant-scoped `campaigns`, versioned `campaign_audience_members`, and
append-only `campaign_events`, with composite tenant FKs, forced RLS, least-privilege
`customer360_app` grants (no DELETE on any table; SELECT/INSERT only on `campaign_events`),
and 8 RBAC permissions synced into `roles.permissions_json`.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.permissions import ROLE_PERMISSIONS, RoleName

revision: str = "0011_phase8_campaigns"
down_revision: str | None = "0010_phase8_support_tickets"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORG_EXPR = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
_STAGE5_PERMS = frozenset(
    {
        "campaigns:read",
        "campaigns:create",
        "campaigns:update",
        "campaigns:manage",
        "campaigns:activate",
        "campaigns:manage_audience",
        "campaigns:read_events",
        "campaigns:import",
    }
)


def _runtime_role_name() -> str:
    return os.getenv("APP_DB_USER", "customer360_app")


def upgrade() -> None:
    # 1. campaigns
    op.create_table(
        "campaigns",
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
        sa.Column("campaign_code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "campaign_type", sa.String(32), nullable=False, server_default=sa.text("'email'")
        ),
        sa.Column(
            "objective", sa.String(32), nullable=False, server_default=sa.text("'retention'")
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'draft'")),
        sa.Column(
            "owner_user_id",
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
        sa.Column("source_system_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_record_id", sa.String(120), nullable=True),
        sa.Column("target_segment_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("target_segment_snapshot_version", sa.Integer(), nullable=True),
        sa.Column(
            "audience_snapshot_version", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column(
            "audience_member_count", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column("audience_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("id", "organization_id", name="uq_campaigns_id_org"),
        sa.UniqueConstraint("organization_id", "campaign_code", name="uq_campaigns_org_code"),
        sa.ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_campaigns_source_org",
        ),
        sa.ForeignKeyConstraint(
            ["target_segment_id", "organization_id"],
            ["customer_segments.id", "customer_segments.organization_id"],
            ondelete="RESTRICT",
            name="fk_campaigns_segment_org",
        ),
        sa.CheckConstraint(
            "campaign_type IN ('email', 'sms', 'push', 'in_app', 'web', "
            "'direct_mail', 'multi_channel', 'other')",
            name="ck_campaigns_campaign_type",
        ),
        sa.CheckConstraint(
            "objective IN ('acquisition', 'activation', 'retention', 'win_back', "
            "'cross_sell', 'upsell', 'feedback', 'announcement', 'other')",
            name="ck_campaigns_objective",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'paused', 'completed', 'archived')",
            name="ck_campaigns_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_campaigns_version_pos"),
        sa.CheckConstraint("audience_snapshot_version >= 0", name="ck_campaigns_aud_ver_nonneg"),
        sa.CheckConstraint("audience_member_count >= 0", name="ck_campaigns_aud_cnt_nonneg"),
        sa.CheckConstraint(
            "end_at IS NULL OR start_at IS NULL OR end_at >= start_at",
            name="ck_campaigns_date_range_valid",
        ),
        sa.CheckConstraint(
            "target_segment_snapshot_version IS NULL OR target_segment_snapshot_version >= 1",
            name="ck_campaigns_seg_ver_pos",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata_json) = 'object'",
            name="ck_campaigns_meta_obj",
        ),
    )
    op.create_index(
        "uq_campaigns_source_ext",
        "campaigns",
        ["organization_id", "source_system_id", "source_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND source_record_id IS NOT NULL"),
    )
    op.create_index(
        "idx_campaigns_org_status_created",
        "campaigns",
        ["organization_id", "status", sa.text("created_at DESC")],
    )
    op.create_index(
        "idx_campaigns_org_type_status",
        "campaigns",
        ["organization_id", "campaign_type", "status"],
    )
    op.create_index(
        "idx_campaigns_org_owner",
        "campaigns",
        ["organization_id", "owner_user_id"],
    )

    # 2. campaign_audience_members
    op.create_table(
        "campaign_audience_members",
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
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_segment_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_segment_snapshot_version", sa.Integer(), nullable=True),
        sa.Column("audience_snapshot_version", sa.Integer(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("source_type", sa.String(24), nullable=False),
        sa.Column(
            "provenance_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "snapshotted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "organization_id",
            "campaign_id",
            "audience_snapshot_version",
            "customer_id",
            name="uq_camp_aud_org_camp_ver_cust",
        ),
        sa.ForeignKeyConstraint(
            ["campaign_id", "organization_id"],
            ["campaigns.id", "campaigns.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_aud_campaign_org",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_aud_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["source_segment_id", "organization_id"],
            ["customer_segments.id", "customer_segments.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_aud_segment_org",
        ),
        sa.CheckConstraint(
            "audience_snapshot_version >= 1", name="ck_campaign_audience_members_ver_pos"
        ),
        sa.CheckConstraint(
            "source_type IN ('segment_snapshot', 'static_list')",
            name="ck_campaign_audience_members_source_type",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(provenance_json) = 'object'",
            name="ck_campaign_audience_members_prov_obj",
        ),
    )
    op.create_index(
        "idx_camp_aud_org_camp_curr",
        "campaign_audience_members",
        ["organization_id", "campaign_id", "is_current"],
    )
    op.create_index(
        "idx_camp_aud_org_camp_ver",
        "campaign_audience_members",
        ["organization_id", "campaign_id", "audience_snapshot_version"],
    )
    op.create_index(
        "idx_camp_aud_org_cust",
        "campaign_audience_members",
        ["organization_id", "customer_id"],
    )

    # 3. campaign_events (append-only)
    op.create_table(
        "campaign_events",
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
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(24), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(24), nullable=False, server_default=sa.text("'manual_api'")),
        sa.Column("source_system_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("external_event_id", sa.String(120), nullable=True),
        sa.Column("ingestion_batch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["campaign_id", "organization_id"],
            ["campaigns.id", "campaigns.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_events_campaign_org",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_events_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_events_source_org",
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_batch_id", "organization_id"],
            ["ingestion_batches.id", "ingestion_batches.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_events_batch_org",
        ),
        sa.CheckConstraint(
            "event_type IN ('sent', 'delivered', 'opened', 'clicked', "
            "'bounced', 'unsubscribed', 'converted')",
            name="ck_campaign_events_event_type",
        ),
        sa.CheckConstraint(
            "source IN ('manual_api', 'ingestion_upload')",
            name="ck_campaign_events_source",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata_json) = 'object'",
            name="ck_campaign_events_meta_obj",
        ),
    )
    op.create_index(
        "uq_camp_events_source_ext",
        "campaign_events",
        ["organization_id", "source_system_id", "external_event_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND external_event_id IS NOT NULL"),
    )
    op.create_index(
        "uq_camp_events_org_camp_ext",
        "campaign_events",
        ["organization_id", "campaign_id", "external_event_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NULL AND external_event_id IS NOT NULL"),
    )
    op.create_index(
        "idx_camp_events_org_camp_type_time",
        "campaign_events",
        ["organization_id", "campaign_id", "event_type", sa.text("occurred_at DESC")],
    )
    op.create_index(
        "idx_camp_events_org_cust_time",
        "campaign_events",
        ["organization_id", "customer_id", sa.text("occurred_at DESC")],
    )

    # 4. Enable + FORCE RLS and least-privilege grants
    role_name = _runtime_role_name()
    for table in ("campaigns", "campaign_audience_members", "campaign_events"):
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
                        campaigns, campaign_audience_members, campaign_events
                        FROM {role_name};
                    GRANT SELECT, INSERT, UPDATE ON TABLE
                        campaigns, campaign_audience_members
                        TO {role_name};
                    GRANT SELECT, INSERT ON TABLE campaign_events TO {role_name};
                END IF;
            END $$;
            """
        )
    )

    # 5. Sync seeded role permissions_json with Phase 8 Stage 5 permissions.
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
        perms = sorted(p.value for p in ROLE_PERMISSIONS[role] if p.value not in _STAGE5_PERMS)
        conn.execute(
            sa.text("UPDATE roles SET permissions_json = CAST(:perms AS jsonb) WHERE name = :name"),
            {"perms": json.dumps(perms), "name": role.value},
        )
    for table in ("campaign_events", "campaign_audience_members", "campaigns"):
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}"))
        op.drop_table(table)

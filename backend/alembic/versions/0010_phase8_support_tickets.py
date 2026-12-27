"""Phase 8 Stage 4 additive support ticket tables & interaction link.

Revision ID: 0010_phase8_support_tickets
Revises: 0009_phase8_interactions
Create Date: 2026-12-27

Creates tenant-scoped `support_tickets` and append-only `support_ticket_events`,
extends `interactions` with nullable `support_ticket_id` composite FK, enables and
forces RLS, applies least-privilege `customer360_app` grants (no DELETE on either
table; SELECT/INSERT only on `support_ticket_events`), and syncs 8 RBAC permissions.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.permissions import ROLE_PERMISSIONS, RoleName

revision: str = "0010_phase8_support_tickets"
down_revision: str | None = "0009_phase8_interactions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORG_EXPR = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
_STAGE4_PERMS = frozenset(
    {
        "support_tickets:read",
        "support_tickets:create",
        "support_tickets:update",
        "support_tickets:assign",
        "support_tickets:resolve",
        "support_tickets:close",
        "support_tickets:read_events",
        "support_tickets:import",
    }
)


def _runtime_role_name() -> str:
    return os.getenv("APP_DB_USER", "customer360_app")


def upgrade() -> None:
    # 1. support_tickets
    op.create_table(
        "support_tickets",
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
        sa.Column("ticket_number", sa.String(40), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "category",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'general'"),
        ),
        sa.Column(
            "priority",
            sa.String(16),
            nullable=False,
            server_default=sa.text("'medium'"),
        ),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'open'"),
        ),
        sa.Column("channel", sa.String(32), nullable=True),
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
        sa.Column("source_system_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_record_id", sa.String(120), nullable=True),
        sa.Column(
            "provenance_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "opened_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_summary", sa.Text(), nullable=True),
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
        sa.UniqueConstraint("id", "organization_id", name="uq_support_tickets_id_org"),
        sa.UniqueConstraint("organization_id", "ticket_number", name="uq_support_tickets_org_num"),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_support_tickets_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_support_tickets_source_org",
        ),
        sa.CheckConstraint(
            "category IN ('general', 'billing', 'technical', 'account', "
            "'onboarding', 'product', 'order', 'feedback', 'other')",
            name="ck_support_tickets_category",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_support_tickets_priority",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'pending', 'resolved', 'closed')",
            name="ck_support_tickets_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_support_tickets_version_pos"),
        sa.CheckConstraint(
            "status <> 'resolved' OR resolved_at IS NOT NULL",
            name="ck_support_tickets_resolved_ts",
        ),
        sa.CheckConstraint(
            "status <> 'closed' OR closed_at IS NOT NULL",
            name="ck_support_tickets_closed_ts",
        ),
        sa.CheckConstraint(
            "resolved_at IS NULL OR resolved_at >= opened_at",
            name="ck_support_tickets_resolved_ge_open",
        ),
        sa.CheckConstraint(
            "closed_at IS NULL OR closed_at >= opened_at",
            name="ck_support_tickets_closed_ge_open",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(provenance_json) = 'object'",
            name="ck_support_tickets_provenance_obj",
        ),
    )
    op.create_index(
        "uq_support_tickets_source_ext",
        "support_tickets",
        ["organization_id", "source_system_id", "source_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND source_record_id IS NOT NULL"),
    )
    op.create_index(
        "idx_support_tickets_org_cust_opened",
        "support_tickets",
        ["organization_id", "customer_id", sa.text("opened_at DESC")],
    )
    op.create_index(
        "idx_support_tickets_org_status_prio_opened",
        "support_tickets",
        ["organization_id", "status", "priority", sa.text("opened_at DESC")],
    )
    op.create_index(
        "idx_support_tickets_org_assigned_status",
        "support_tickets",
        ["organization_id", "assigned_to_user_id", "status"],
    )
    op.create_index(
        "idx_support_tickets_org_cat_opened",
        "support_tickets",
        ["organization_id", "category", sa.text("opened_at DESC")],
    )

    # 2. support_ticket_events (append-only)
    op.create_table(
        "support_ticket_events",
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
        sa.Column("support_ticket_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("previous_value_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("new_value_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "metadata_json",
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
        sa.ForeignKeyConstraint(
            ["support_ticket_id", "organization_id"],
            ["support_tickets.id", "support_tickets.organization_id"],
            ondelete="RESTRICT",
            name="fk_ticket_events_ticket_org",
        ),
        sa.CheckConstraint(
            "event_type IN ('created', 'imported', 'status_changed', 'priority_changed', "
            "'category_changed', 'assigned', 'unassigned', 'updated', "
            "'resolved', 'reopened', 'closed')",
            name="ck_support_ticket_events_event_type",
        ),
        sa.CheckConstraint(
            "previous_value_json IS NULL OR jsonb_typeof(previous_value_json) = 'object'",
            name="ck_support_ticket_events_prev_obj",
        ),
        sa.CheckConstraint(
            "new_value_json IS NULL OR jsonb_typeof(new_value_json) = 'object'",
            name="ck_support_ticket_events_new_obj",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata_json) = 'object'",
            name="ck_support_ticket_events_meta_obj",
        ),
    )
    op.create_index(
        "idx_ticket_events_org_ticket_time",
        "support_ticket_events",
        ["organization_id", "support_ticket_id", sa.text("created_at DESC")],
    )

    # 3. Extend existing `interactions` table with nullable composite FK to `support_tickets`
    op.add_column(
        "interactions",
        sa.Column("support_ticket_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_interactions_ticket_org",
        "interactions",
        "support_tickets",
        ["support_ticket_id", "organization_id"],
        ["id", "organization_id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "idx_interactions_org_ticket_time",
        "interactions",
        ["organization_id", "support_ticket_id", sa.text("occurred_at DESC")],
        postgresql_where=sa.text("support_ticket_id IS NOT NULL"),
    )

    # 4. Enable + FORCE RLS and least-privilege grants
    role_name = _runtime_role_name()
    for table in ("support_tickets", "support_ticket_events"):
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
                        support_tickets, support_ticket_events
                        FROM {role_name};
                    GRANT SELECT, INSERT, UPDATE ON TABLE support_tickets TO {role_name};
                    GRANT SELECT, INSERT ON TABLE support_ticket_events TO {role_name};
                END IF;
            END $$;
            """
        )
    )

    # 5. Sync seeded role permissions_json with Phase 8 Stage 4 permissions.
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
        perms = sorted(p.value for p in ROLE_PERMISSIONS[role] if p.value not in _STAGE4_PERMS)
        conn.execute(
            sa.text("UPDATE roles SET permissions_json = CAST(:perms AS jsonb) WHERE name = :name"),
            {"perms": json.dumps(perms), "name": role.value},
        )

    op.drop_index("idx_interactions_org_ticket_time", table_name="interactions")
    op.drop_constraint("fk_interactions_ticket_org", "interactions", type_="foreignkey")
    op.drop_column("interactions", "support_ticket_id")

    for table in ("support_ticket_events", "support_tickets"):
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}"))
        op.drop_table(table)

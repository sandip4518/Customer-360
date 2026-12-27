"""Phase 8 Stage 2 additive evolution of customer_segments & customer_segment_members.

Revision ID: 0008_phase8_segments_lifecycle
Revises: 0007_phase7_ml_monitoring
Create Date: 2026-12-26

Supports all four segment types (`ml_kmeans`, `rfm`, `rule`, `static`), immutable snapshot
versioning, historical membership tracking, PostgreSQL NULL-safe partial unique indexes,
forced RLS retention, least-privilege runtime role grants, and RBAC permission sync.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.permissions import ROLE_PERMISSIONS, RoleName

revision: str = "0008_phase8_segments_lifecycle"
down_revision: str | None = "0007_phase7_ml_monitoring"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SEGMENT_PERMS = frozenset(
    {
        "segments:read",
        "segments:create",
        "segments:update",
        "segments:refresh",
        "segments:manage",
        "segments:members:read",
        "segments:members:manage",
    }
)


def _runtime_role_name() -> str:
    return os.getenv("APP_DB_USER", "customer360_app")


def upgrade() -> None:
    # 1. Evolve customer_segments (backward compatible: existing rows default to ml_kmeans / v1).
    op.alter_column(
        "customer_segments", "model_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True
    )

    op.add_column(
        "customer_segments",
        sa.Column(
            "segment_type",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'ml_kmeans'"),
        ),
    )
    op.add_column("customer_segments", sa.Column("description", sa.Text(), nullable=True))
    op.add_column(
        "customer_segments",
        sa.Column(
            "definition_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "customer_segments",
        sa.Column(
            "snapshot_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )
    op.add_column(
        "customer_segments",
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "customer_segments",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "customer_segments",
        sa.Column(
            "lifecycle_status",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
    )
    op.add_column(
        "customer_segments",
        sa.Column("member_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "customer_segments",
        sa.Column("last_refreshed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "customer_segments",
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "customer_segments",
        sa.Column(
            "updated_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "customer_segments",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # Replace non-NULL-safe unique constraint with partial unique indexes.
    op.drop_constraint("uq_customer_segments_org_model_key", "customer_segments", type_="unique")
    op.create_index(
        "uq_customer_segments_org_model_key_ml",
        "customer_segments",
        ["organization_id", "model_id", "segment_key"],
        unique=True,
        postgresql_where=sa.text("model_id IS NOT NULL"),
    )
    op.create_index(
        "uq_customer_segments_org_key_current_nonml",
        "customer_segments",
        ["organization_id", "segment_key"],
        unique=True,
        postgresql_where=sa.text("model_id IS NULL AND is_current = true"),
    )
    op.create_index(
        "uq_customer_segments_org_key_ver_nonml",
        "customer_segments",
        ["organization_id", "segment_key", "snapshot_version"],
        unique=True,
        postgresql_where=sa.text("model_id IS NULL"),
    )

    op.create_check_constraint(
        "ck_customer_segments_segment_type",
        "customer_segments",
        "segment_type IN ('ml_kmeans', 'rfm', 'rule', 'static')",
    )
    op.create_check_constraint(
        "ck_customer_segments_model_ref_match",
        "customer_segments",
        "(segment_type = 'ml_kmeans' AND model_id IS NOT NULL) "
        "OR (segment_type <> 'ml_kmeans' AND model_id IS NULL)",
    )
    op.create_check_constraint(
        "ck_customer_segments_lifecycle_status",
        "customer_segments",
        "lifecycle_status IN ('draft', 'active', 'archived')",
    )
    op.create_check_constraint(
        "ck_customer_segments_snapshot_ver_pos",
        "customer_segments",
        "snapshot_version >= 1",
    )
    op.create_check_constraint(
        "ck_customer_segments_member_cnt_nonneg",
        "customer_segments",
        "member_count >= 0",
    )
    op.create_check_constraint(
        "ck_customer_segments_definition_obj",
        "customer_segments",
        "jsonb_typeof(definition_json) = 'object'",
    )
    op.create_check_constraint(
        "ck_customer_segments_rfm_currency_req",
        "customer_segments",
        "segment_type <> 'rfm' OR currency_code IS NOT NULL",
    )

    op.create_index(
        "idx_customer_segments_org_type_current",
        "customer_segments",
        ["organization_id", "segment_type", "is_current"],
    )
    op.create_index(
        "idx_customer_segments_org_key_ver",
        "customer_segments",
        ["organization_id", "segment_key", sa.text("snapshot_version DESC")],
    )

    # 2. Evolve customer_segment_members for historical snapshots and NULL-safe uniqueness.
    op.alter_column(
        "customer_segment_members",
        "model_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )
    op.add_column(
        "customer_segment_members",
        sa.Column(
            "snapshot_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )
    op.add_column(
        "customer_segment_members",
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "customer_segment_members",
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "customer_segment_members",
        sa.Column(
            "source_type",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'ml_kmeans'"),
        ),
    )
    op.add_column(
        "customer_segment_members",
        sa.Column(
            "added_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    op.drop_constraint(
        "uq_segment_member_org_model_customer",
        "customer_segment_members",
        type_="unique",
    )
    op.create_index(
        "uq_segment_member_org_model_cust_ml",
        "customer_segment_members",
        ["organization_id", "model_id", "customer_id"],
        unique=True,
        postgresql_where=sa.text("model_id IS NOT NULL"),
    )
    op.create_index(
        "uq_segment_member_org_seg_cust_current_nonml",
        "customer_segment_members",
        ["organization_id", "segment_id", "customer_id"],
        unique=True,
        postgresql_where=sa.text("model_id IS NULL AND is_current = true"),
    )

    op.create_check_constraint(
        "ck_segment_members_source_type",
        "customer_segment_members",
        "source_type IN ('ml_kmeans', 'rfm', 'rule', 'static')",
    )
    op.create_check_constraint(
        "ck_segment_members_model_match",
        "customer_segment_members",
        "(source_type = 'ml_kmeans' AND model_id IS NOT NULL) "
        "OR (source_type <> 'ml_kmeans' AND model_id IS NULL)",
    )
    op.create_check_constraint(
        "ck_segment_members_snapshot_ver_pos",
        "customer_segment_members",
        "snapshot_version >= 1",
    )
    op.create_check_constraint(
        "ck_segment_members_removed_state",
        "customer_segment_members",
        "(is_current = true AND removed_at IS NULL) OR (is_current = false)",
    )
    op.create_index(
        "idx_segment_members_org_seg_current",
        "customer_segment_members",
        ["organization_id", "segment_id", "is_current"],
    )

    # 2b. Explicit idempotent backfill for pre-existing Phase 7 ML segments & memberships.
    op.execute(
        sa.text(
            """
            UPDATE customer_segments cs
            SET
                segment_type = 'ml_kmeans',
                member_count = (
                    SELECT COUNT(*)::INT
                    FROM customer_segment_members csm
                    WHERE csm.organization_id = cs.organization_id
                      AND csm.segment_id = cs.id
                )
            WHERE cs.model_id IS NOT NULL
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE customer_segment_members
            SET source_type = 'ml_kmeans'
            WHERE model_id IS NOT NULL
            """
        )
    )

    # 3. Re-assert forced RLS & least-privilege grants (no DELETE granted).
    role_name = _runtime_role_name()
    op.execute(
        sa.text(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role_name}') THEN
                    REVOKE ALL PRIVILEGES ON TABLE
                        customer_segments, customer_segment_members
                        FROM {role_name};
                    GRANT SELECT, INSERT, UPDATE ON TABLE
                        customer_segments, customer_segment_members
                        TO {role_name};
                END IF;
            END $$;
            """
        )
    )

    # 4. Sync seeded role permissions_json with Phase 8 Stage 2 segment permissions.
    conn = op.get_bind()
    for role in RoleName:
        perms = sorted(p.value for p in ROLE_PERMISSIONS[role])
        conn.execute(
            sa.text("UPDATE roles SET permissions_json = CAST(:perms AS jsonb) WHERE name = :name"),
            {"perms": json.dumps(perms), "name": role.value},
        )


def downgrade() -> None:
    conn = op.get_bind()

    # Refuse destructive downgrade if non-ML segment rows exist.
    nonml_segments = conn.execute(
        sa.text("SELECT COUNT(*) FROM customer_segments WHERE model_id IS NULL")
    ).scalar_one()
    nonml_members = conn.execute(
        sa.text("SELECT COUNT(*) FROM customer_segment_members WHERE model_id IS NULL")
    ).scalar_one()
    if nonml_segments > 0 or nonml_members > 0:
        raise RuntimeError(
            "Cannot downgrade 0008_phase8_segments_lifecycle while non-ML segment or member rows "
            f"exist (segments={nonml_segments}, members={nonml_members})."
        )

    # Revert role permissions_json.
    for role in RoleName:
        perms = sorted(p.value for p in ROLE_PERMISSIONS[role] if p.value not in _SEGMENT_PERMS)
        conn.execute(
            sa.text("UPDATE roles SET permissions_json = CAST(:perms AS jsonb) WHERE name = :name"),
            {"perms": json.dumps(perms), "name": role.value},
        )

    # Revert customer_segment_members.
    op.drop_index("idx_segment_members_org_seg_current", table_name="customer_segment_members")
    op.drop_constraint(
        "ck_segment_members_removed_state", "customer_segment_members", type_="check"
    )
    op.drop_constraint(
        "ck_segment_members_snapshot_ver_pos", "customer_segment_members", type_="check"
    )
    op.drop_constraint("ck_segment_members_model_match", "customer_segment_members", type_="check")
    op.drop_constraint("ck_segment_members_source_type", "customer_segment_members", type_="check")
    op.drop_index(
        "uq_segment_member_org_seg_cust_current_nonml", table_name="customer_segment_members"
    )
    op.drop_index("uq_segment_member_org_model_cust_ml", table_name="customer_segment_members")
    op.create_unique_constraint(
        "uq_segment_member_org_model_customer",
        "customer_segment_members",
        ["organization_id", "model_id", "customer_id"],
    )
    op.drop_column("customer_segment_members", "added_by_user_id")
    op.drop_column("customer_segment_members", "source_type")
    op.drop_column("customer_segment_members", "removed_at")
    op.drop_column("customer_segment_members", "is_current")
    op.drop_column("customer_segment_members", "snapshot_version")
    op.alter_column(
        "customer_segment_members",
        "model_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )

    # Revert customer_segments.
    op.drop_index("idx_customer_segments_org_key_ver", table_name="customer_segments")
    op.drop_index("idx_customer_segments_org_type_current", table_name="customer_segments")
    op.drop_constraint("ck_customer_segments_rfm_currency_req", "customer_segments", type_="check")
    op.drop_constraint("ck_customer_segments_definition_obj", "customer_segments", type_="check")
    op.drop_constraint("ck_customer_segments_member_cnt_nonneg", "customer_segments", type_="check")
    op.drop_constraint("ck_customer_segments_snapshot_ver_pos", "customer_segments", type_="check")
    op.drop_constraint("ck_customer_segments_lifecycle_status", "customer_segments", type_="check")
    op.drop_constraint("ck_customer_segments_model_ref_match", "customer_segments", type_="check")
    op.drop_constraint("ck_customer_segments_segment_type", "customer_segments", type_="check")
    op.drop_index("uq_customer_segments_org_key_ver_nonml", table_name="customer_segments")
    op.drop_index("uq_customer_segments_org_key_current_nonml", table_name="customer_segments")
    op.drop_index("uq_customer_segments_org_model_key_ml", table_name="customer_segments")
    op.create_unique_constraint(
        "uq_customer_segments_org_model_key",
        "customer_segments",
        ["organization_id", "model_id", "segment_key"],
    )
    op.drop_column("customer_segments", "updated_at")
    op.drop_column("customer_segments", "updated_by_user_id")
    op.drop_column("customer_segments", "created_by_user_id")
    op.drop_column("customer_segments", "last_refreshed_at")
    op.drop_column("customer_segments", "member_count")
    op.drop_column("customer_segments", "lifecycle_status")
    op.drop_column("customer_segments", "is_active")
    op.drop_column("customer_segments", "is_current")
    op.drop_column("customer_segments", "snapshot_version")
    op.drop_column("customer_segments", "definition_json")
    op.drop_column("customer_segments", "description")
    op.drop_column("customer_segments", "segment_type")
    op.alter_column(
        "customer_segments",
        "model_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )

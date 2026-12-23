"""Phase 3 additive ingestion enhancements (no new tables, fully reversible).

Revision ID: 0003_phase3_ingestion_enhancements
Revises: 0002_phase2_rls_and_security
Create Date: 2026-12-23
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.permissions import ROLE_PERMISSIONS, RoleName

revision: str = "0003_phase3_ingestion"
down_revision: str | None = "0002_phase2_rls_and_security"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. ingestion_batches additive columns & idempotency index.
    op.add_column("ingestion_batches", sa.Column("storage_key", sa.String(255), nullable=True))
    op.add_column("ingestion_batches", sa.Column("file_size_bytes", sa.BigInteger(), nullable=True))
    op.add_column("ingestion_batches", sa.Column("idempotency_key", sa.String(120), nullable=True))
    op.add_column("ingestion_batches", sa.Column("worksheet_name", sa.String(120), nullable=True))
    op.add_column(
        "ingestion_batches",
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_check_constraint(
        "ck_ingestion_batches_batch_size_nonneg",
        "ingestion_batches",
        "file_size_bytes IS NULL OR file_size_bytes >= 0",
    )
    op.create_check_constraint(
        "ck_ingestion_batches_batch_retry_nonneg",
        "ingestion_batches",
        "retry_count >= 0",
    )
    op.create_index(
        "uq_batches_org_idempotency_key",
        "ingestion_batches",
        ["organization_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    # Extend dataset_type and status CHECK constraints.
    op.drop_constraint(
        "ck_ingestion_batches_batch_dataset_type", "ingestion_batches", type_="check"
    )
    op.create_check_constraint(
        "ck_ingestion_batches_batch_dataset_type",
        "ingestion_batches",
        "dataset_type IN ('customers', 'orders', 'order_items', 'transactions', "
        "'support_tickets', 'interactions', 'campaign_events')",
    )
    op.drop_constraint("ck_ingestion_batches_batch_status", "ingestion_batches", type_="check")
    op.create_check_constraint(
        "ck_ingestion_batches_batch_status",
        "ingestion_batches",
        "status IN ('pending', 'validating', 'processing', 'completed', "
        "'completed_with_errors', 'failed', 'cancelled')",
    )

    # 2. ingestion_records normalized payload + structured multi-error JSON array.
    op.add_column(
        "ingestion_records",
        sa.Column("normalized_payload", postgresql.JSONB(), nullable=True),
    )
    op.add_column(
        "ingestion_records",
        sa.Column(
            "errors_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )

    # 3. Sync seeded role permissions_json with Phase 3 permissions.
    conn = op.get_bind()
    for role in RoleName:
        perms = sorted(p.value for p in ROLE_PERMISSIONS[role])
        conn.execute(
            sa.text("UPDATE roles SET permissions_json = CAST(:perms AS jsonb) WHERE name = :name"),
            {"perms": json.dumps(perms), "name": role.value},
        )


def downgrade() -> None:
    op.drop_column("ingestion_records", "errors_json")
    op.drop_column("ingestion_records", "normalized_payload")

    op.drop_constraint("ck_ingestion_batches_batch_status", "ingestion_batches", type_="check")
    op.create_check_constraint(
        "ck_ingestion_batches_batch_status",
        "ingestion_batches",
        "status IN ('pending', 'validating', 'processing', 'completed', "
        "'completed_with_errors', 'failed')",
    )
    op.drop_constraint(
        "ck_ingestion_batches_batch_dataset_type", "ingestion_batches", type_="check"
    )
    op.create_check_constraint(
        "ck_ingestion_batches_batch_dataset_type",
        "ingestion_batches",
        "dataset_type IN ('customers', 'orders', 'order_items', 'transactions', "
        "'support_tickets', 'interactions')",
    )
    op.drop_index("uq_batches_org_idempotency_key", table_name="ingestion_batches")
    op.drop_constraint(
        "ck_ingestion_batches_batch_retry_nonneg", "ingestion_batches", type_="check"
    )
    op.drop_constraint("ck_ingestion_batches_batch_size_nonneg", "ingestion_batches", type_="check")
    op.drop_column("ingestion_batches", "retry_count")
    op.drop_column("ingestion_batches", "worksheet_name")
    op.drop_column("ingestion_batches", "idempotency_key")
    op.drop_column("ingestion_batches", "file_size_bytes")
    op.drop_column("ingestion_batches", "storage_key")

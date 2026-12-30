"""Phase 9 Stage 2 additive rate_limit_buckets table for PostgreSQL-backed rate limiting.

Revision ID: 0012_phase9_rate_limits
Revises: 0011_phase8_campaigns
Create Date: 2026-12-29

Creates global pre-auth operational table `rate_limit_buckets` storing keyed HMAC-SHA256
bucket digests and fixed-window counters (zero plaintext IP addresses, emails, or PII).
Intentionally does NOT enable forced RLS because authentication rate limiting executes
before tenant context exists (same architectural pattern as `users` and `refresh_tokens`).
"""

from __future__ import annotations

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_phase9_rate_limits"
down_revision: str | None = "0011_phase8_campaigns"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _runtime_role_name() -> str:
    return os.getenv("APP_DB_USER", "customer360_app")


def upgrade() -> None:
    op.create_table(
        "rate_limit_buckets",
        sa.Column("bucket_key", sa.String(length=64), primary_key=True),
        sa.Column("policy_name", sa.String(length=64), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hit_count", sa.Integer(), nullable=False),
        sa.CheckConstraint("hit_count >= 1", name="hit_count_positive"),
        sa.CheckConstraint("expires_at > window_start", name="window_bounds_valid"),
    )
    op.create_index(
        "idx_rate_limit_buckets_expires_at",
        "rate_limit_buckets",
        ["expires_at"],
    )

    runtime_role = _runtime_role_name()
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{runtime_role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE
                ON TABLE rate_limit_buckets
                TO "{runtime_role}";
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_index("idx_rate_limit_buckets_expires_at", table_name="rate_limit_buckets")
    op.drop_table("rate_limit_buckets")

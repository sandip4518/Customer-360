"""Phase 9 Stage 4 least-privilege DB grant hardening (SEC-014).

Revision ID: 0013_phase9_db_privileges
Revises: 0012_phase9_rate_limits
Create Date: 2026-12-30

Revokes unnecessary DELETE privileges from the restricted runtime role (`customer360_app`)
on 13 Phase 2-4 tables where runtime application code never issues SQL DELETE.
Preserves DELETE strictly on tables verified to execute SQL DELETE in runtime services:
- `user_roles` (role reassignment & member removal)
- `organization_memberships` (member removal)
- `ingestion_records` (retry replacement of non-loaded/non-reviewed staging rows)
- `rate_limit_buckets` (expired bucket housekeeping)
"""

from __future__ import annotations

import os
from collections.abc import Sequence

from alembic import op

revision: str = "0013_phase9_db_privileges"
down_revision: str | None = "0012_phase9_rate_limits"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NO_DELETE_TABLES: tuple[str, ...] = (
    "customers",
    "customer_identifiers",
    "customer_merge_history",
    "identity_match_reviews",
    "ingestion_batches",
    "orders",
    "order_items",
    "transactions",
    "organizations",
    "organization_invitations",
    "refresh_tokens",
    "source_systems",
    "users",
)


def _runtime_role_name() -> str:
    return os.getenv("APP_DB_USER", "customer360_app")


def upgrade() -> None:
    runtime_role = _runtime_role_name()
    tables_sql = ", ".join(f'"{t}"' for t in _NO_DELETE_TABLES)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{runtime_role}') THEN
                REVOKE DELETE ON TABLE {tables_sql} FROM "{runtime_role}";
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    runtime_role = _runtime_role_name()
    tables_sql = ", ".join(f'"{t}"' for t in _NO_DELETE_TABLES)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{runtime_role}') THEN
                GRANT DELETE ON TABLE {tables_sql} TO "{runtime_role}";
            END IF;
        END $$;
        """
    )

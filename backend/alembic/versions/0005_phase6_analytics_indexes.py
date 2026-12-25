"""Phase 6 additive analytics indexes on transactions (fully reversible).

Revision ID: 0005_phase6_analytics_indexes
Revises: 0004_phase4_identity
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_phase6_analytics_indexes"
down_revision: str | None = "0004_phase4_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "idx_tx_org_occurred_at",
        "transactions",
        ["organization_id", "occurred_at"],
    )
    op.create_index(
        "idx_tx_org_order_id",
        "transactions",
        ["organization_id", "order_id"],
        postgresql_where=sa.text("order_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("idx_tx_org_order_id", table_name="transactions")
    op.drop_index("idx_tx_org_occurred_at", table_name="transactions")

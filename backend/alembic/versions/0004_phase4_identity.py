"""Phase 4 additive identity resolution enhancements (fully reversible).

Revision ID: 0004_phase4_identity
Revises: 0003_phase3_ingestion
Create Date: 2026-12-24
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.permissions import ROLE_PERMISSIONS, RoleName

revision: str = "0004_phase4_identity"
down_revision: str | None = "0003_phase3_ingestion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. customers lookup index for stable chronological search/listing.
    op.create_index(
        "idx_customers_org_created",
        "customers",
        ["organization_id", sa.text("created_at DESC")],
    )

    # 2. customer_identifiers provenance & verified lookup index.
    op.add_column(
        "customer_identifiers",
        sa.Column("verification_provenance", sa.String(60), nullable=True),
    )
    op.add_column(
        "customer_identifiers",
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "customer_identifiers",
        sa.Column(
            "ingestion_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ingestion_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "idx_cust_ident_verified_lookup",
        "customer_identifiers",
        ["organization_id", "identifier_type", "normalized_value"],
        postgresql_where=sa.text("is_verified = true"),
    )

    # 3. identity_match_reviews status reconciliation, priority, conflict details & idempotency.
    op.add_column(
        "identity_match_reviews",
        sa.Column(
            "candidate_customer_ids_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "identity_match_reviews",
        sa.Column("source_system_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "identity_match_reviews",
        sa.Column(
            "priority",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'medium'"),
        ),
    )
    op.add_column(
        "identity_match_reviews",
        sa.Column(
            "conflict_details_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.create_foreign_key(
        "fk_match_reviews_source_org",
        "identity_match_reviews",
        "source_systems",
        ["source_system_id", "organization_id"],
        ["id", "organization_id"],
        ondelete="RESTRICT",
    )

    op.drop_constraint(
        "ck_identity_match_reviews_match_review_status",
        "identity_match_reviews",
        type_="check",
    )
    op.execute(
        sa.text(
            "UPDATE identity_match_reviews SET status = CASE status "
            "WHEN 'approved_merge' THEN 'approved' "
            "WHEN 'rejected_distinct' THEN 'rejected' "
            "WHEN 'deferred' THEN 'needs_more_information' "
            "ELSE status END"
        )
    )
    op.alter_column(
        "identity_match_reviews",
        "status",
        existing_type=sa.String(20),
        type_=sa.String(30),
        existing_nullable=False,
    )
    op.create_check_constraint(
        "ck_identity_match_reviews_match_review_status",
        "identity_match_reviews",
        "status IN ('pending', 'approved', 'rejected', 'needs_more_information', 'cancelled')",
    )

    op.drop_constraint(
        "ck_identity_match_reviews_match_review_type",
        "identity_match_reviews",
        type_="check",
    )
    op.create_check_constraint(
        "ck_identity_match_reviews_match_review_type",
        "identity_match_reviews",
        "review_type IN ('name_similarity', 'conflict', 'shared_unverified_contact', "
        "'potential_duplicate', 'multi_candidate', 'identifier_conflict', "
        "'unverified_identifier_match', 'external_id_conflict')",
    )

    op.create_check_constraint(
        "ck_identity_match_reviews_match_review_priority",
        "identity_match_reviews",
        "priority IN ('low', 'medium', 'high', 'critical')",
    )
    op.create_index(
        "idx_match_reviews_org_priority_status",
        "identity_match_reviews",
        ["organization_id", "status", "priority", "created_at"],
    )
    op.create_index(
        "uq_match_reviews_pending_record",
        "identity_match_reviews",
        ["organization_id", "ingestion_record_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending' AND ingestion_record_id IS NOT NULL"),
    )

    # 4. customer_merge_history strategy, after-snapshot, reversal reason & lookup indexes.
    op.add_column(
        "customer_merge_history",
        sa.Column(
            "merge_strategy",
            sa.String(40),
            nullable=False,
            server_default=sa.text("'verified_priority'"),
        ),
    )
    op.add_column(
        "customer_merge_history",
        sa.Column(
            "after_snapshot_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "customer_merge_history",
        sa.Column("reversal_reason", sa.Text(), nullable=True),
    )
    op.create_index(
        "idx_merge_history_org_surviving",
        "customer_merge_history",
        ["organization_id", "surviving_customer_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "idx_merge_history_org_merged",
        "customer_merge_history",
        ["organization_id", "merged_customer_id", sa.text("created_at DESC")],
    )

    # 5. ingestion_batches review_required_rows counter.
    op.add_column(
        "ingestion_batches",
        sa.Column(
            "review_required_rows",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.create_check_constraint(
        "ck_ingestion_batches_batch_review_nonneg",
        "ingestion_batches",
        "review_required_rows >= 0",
    )

    # 6. Sync seeded role permissions_json with Phase 4 permissions.
    conn = op.get_bind()
    for role in RoleName:
        perms = sorted(p.value for p in ROLE_PERMISSIONS[role])
        conn.execute(
            sa.text("UPDATE roles SET permissions_json = CAST(:perms AS jsonb) WHERE name = :name"),
            {"perms": json.dumps(perms), "name": role.value},
        )


def downgrade() -> None:
    op.drop_constraint(
        "ck_ingestion_batches_batch_review_nonneg",
        "ingestion_batches",
        type_="check",
    )
    op.drop_column("ingestion_batches", "review_required_rows")

    op.drop_index("idx_merge_history_org_merged", table_name="customer_merge_history")
    op.drop_index("idx_merge_history_org_surviving", table_name="customer_merge_history")
    op.drop_column("customer_merge_history", "reversal_reason")
    op.drop_column("customer_merge_history", "after_snapshot_json")
    op.drop_column("customer_merge_history", "merge_strategy")

    op.drop_index("uq_match_reviews_pending_record", table_name="identity_match_reviews")
    op.drop_index("idx_match_reviews_org_priority_status", table_name="identity_match_reviews")
    op.drop_constraint(
        "ck_identity_match_reviews_match_review_priority",
        "identity_match_reviews",
        type_="check",
    )
    op.drop_constraint(
        "ck_identity_match_reviews_match_review_type",
        "identity_match_reviews",
        type_="check",
    )
    op.create_check_constraint(
        "ck_identity_match_reviews_match_review_type",
        "identity_match_reviews",
        "review_type IN ('name_similarity', 'conflict', 'shared_unverified_contact', "
        "'potential_duplicate')",
    )
    op.drop_constraint(
        "ck_identity_match_reviews_match_review_status",
        "identity_match_reviews",
        type_="check",
    )
    op.execute(
        sa.text(
            "UPDATE identity_match_reviews SET status = CASE status "
            "WHEN 'approved' THEN 'approved_merge' "
            "WHEN 'rejected' THEN 'rejected_distinct' "
            "WHEN 'needs_more_information' THEN 'deferred' "
            "WHEN 'cancelled' THEN 'deferred' "
            "ELSE status END"
        )
    )
    op.create_check_constraint(
        "ck_identity_match_reviews_match_review_status",
        "identity_match_reviews",
        "status IN ('pending', 'approved_merge', 'rejected_distinct', 'deferred')",
    )
    op.alter_column(
        "identity_match_reviews",
        "status",
        existing_type=sa.String(30),
        type_=sa.String(20),
        existing_nullable=False,
    )
    op.drop_constraint(
        "fk_match_reviews_source_org",
        "identity_match_reviews",
        type_="foreignkey",
    )
    op.drop_column("identity_match_reviews", "conflict_details_json")
    op.drop_column("identity_match_reviews", "priority")
    op.drop_column("identity_match_reviews", "source_system_id")
    op.drop_column("identity_match_reviews", "candidate_customer_ids_json")

    op.drop_index("idx_cust_ident_verified_lookup", table_name="customer_identifiers")
    op.drop_column("customer_identifiers", "ingestion_record_id")
    op.drop_column("customer_identifiers", "verified_at")
    op.drop_column("customer_identifiers", "verification_provenance")

    op.drop_index("idx_customers_org_created", table_name="customers")

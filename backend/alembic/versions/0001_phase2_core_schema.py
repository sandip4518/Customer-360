"""Create Phase 2 core schema (16 MVP Core + refresh_tokens + organization_invitations).

Revision ID: 0001_phase2_core_schema
Revises:
Create Date: 2026-12-22
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.permissions import ROLE_DESCRIPTIONS, ROLE_PERMISSIONS, SEEDED_ROLE_IDS, RoleName

revision: str = "0001_phase2_core_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. organizations
    op.create_table(
        "organizations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("default_currency", sa.CHAR(3), nullable=False, server_default=sa.text("'USD'")),
        sa.Column("timezone", sa.String(64), nullable=False, server_default=sa.text("'UTC'")),
        sa.Column(
            "churn_inactivity_days", sa.Integer(), nullable=False, server_default=sa.text("90")
        ),
        sa.Column("retention_days", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("slug", name="uq_organizations_slug"),
        sa.CheckConstraint(
            "default_currency ~ '^[A-Z]{3}$'", name="ck_organizations_org_currency_iso"
        ),
        sa.CheckConstraint("churn_inactivity_days > 0", name="ck_organizations_org_churn_days_pos"),
        sa.CheckConstraint(
            "retention_days IS NULL OR retention_days > 0",
            name="ck_organizations_org_retention_days_pos",
        ),
    )

    # 2. users
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(150), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )

    # 3. roles
    op.create_table(
        "roles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "permissions_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("name", name="uq_roles_name"),
    )

    # Seed the 5 approved Phase 2 organization-level roles with deterministic UUIDs.
    roles_table = sa.table(
        "roles",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("name", sa.String()),
        sa.column("description", sa.Text()),
        sa.column("permissions_json", postgresql.JSONB()),
    )
    op.bulk_insert(
        roles_table,
        [
            {
                "id": SEEDED_ROLE_IDS[role],
                "name": role.value,
                "description": ROLE_DESCRIPTIONS[role],
                "permissions_json": sorted(p.value for p in ROLE_PERMISSIONS[role]),
            }
            for role in RoleName
        ],
    )
    _ = json  # explicit reference avoided; bulk_insert handles JSONB natively

    # 4. organization_memberships
    op.create_table(
        "organization_memberships",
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
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'active'")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_org_membership"),
        sa.CheckConstraint(
            "status IN ('invited', 'active', 'suspended')",
            name="ck_organization_memberships_org_membership_status",
        ),
    )
    op.create_index("idx_org_memberships_user", "organization_memberships", ["user_id"])

    # 5. user_roles
    op.create_table(
        "user_roles",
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
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "role_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("roles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "assigned_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("organization_id", "user_id", "role_id", name="uq_user_roles"),
        sa.ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            ondelete="CASCADE",
            name="fk_user_roles_membership",
        ),
    )
    op.create_index("idx_user_roles_org_user", "user_roles", ["organization_id", "user_id"])

    # 6. refresh_tokens (Phase 2 auth lifecycle)
    op.create_table(
        "refresh_tokens",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "active_organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("token_hash", sa.CHAR(64), nullable=False),
        sa.Column("token_family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "replaced_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("refresh_tokens.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_hash"),
    )
    op.create_index(
        "idx_refresh_tokens_user_family", "refresh_tokens", ["user_id", "token_family_id"]
    )
    op.create_index("idx_refresh_tokens_expires", "refresh_tokens", ["expires_at"])

    # 7. organization_invitations (Phase 2 invitation lifecycle)
    op.create_table(
        "organization_invitations",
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
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column(
            "role_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("roles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.CHAR(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'pending'")),
        sa.Column(
            "invited_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "accepted_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("token_hash", name="uq_org_invitations_token_hash"),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'revoked', 'expired')",
            name="ck_organization_invitations_org_invitation_status",
        ),
    )
    op.create_index(
        "uq_org_invitations_active_email",
        "organization_invitations",
        ["organization_id", "email"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "idx_org_invitations_org_status", "organization_invitations", ["organization_id", "status"]
    )

    # 8. source_systems
    op.create_table(
        "source_systems",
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
        sa.Column("system_key", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("system_type", sa.String(40), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("organization_id", "system_key", name="uq_source_systems_org_key"),
        sa.UniqueConstraint("id", "organization_id", name="uq_source_systems_id_org"),
        sa.CheckConstraint(
            "system_type IN ('ecommerce', 'crm', 'pos', 'support', "
            "'spreadsheet', 'billing', 'other')",
            name="ck_source_systems_source_system_type",
        ),
    )

    # 9. ingestion_batches
    op.create_table(
        "ingestion_batches",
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
        sa.Column("source_system_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "uploaded_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("dataset_type", sa.String(40), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("file_checksum_sha256", sa.CHAR(64), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("total_rows", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("loaded_rows", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("duplicate_rows", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("failed_rows", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("skipped_rows", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "quality_summary_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("id", "organization_id", name="uq_ingestion_batches_id_org"),
        sa.ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_ingestion_batches_source_org",
        ),
        sa.CheckConstraint(
            "dataset_type IN ('customers', 'orders', 'order_items', 'transactions', "
            "'support_tickets', 'interactions')",
            name="ck_ingestion_batches_batch_dataset_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'validating', 'processing', 'completed', "
            "'completed_with_errors', 'failed')",
            name="ck_ingestion_batches_batch_status",
        ),
        sa.CheckConstraint("total_rows >= 0", name="ck_ingestion_batches_batch_total_nonneg"),
        sa.CheckConstraint("loaded_rows >= 0", name="ck_ingestion_batches_batch_loaded_nonneg"),
        sa.CheckConstraint("duplicate_rows >= 0", name="ck_ingestion_batches_batch_dup_nonneg"),
        sa.CheckConstraint("failed_rows >= 0", name="ck_ingestion_batches_batch_failed_nonneg"),
        sa.CheckConstraint("skipped_rows >= 0", name="ck_ingestion_batches_batch_skipped_nonneg"),
    )
    op.create_index(
        "idx_batches_org_status", "ingestion_batches", ["organization_id", "status", "created_at"]
    )
    op.create_index(
        "idx_batches_org_checksum",
        "ingestion_batches",
        ["organization_id", "source_system_id", "file_checksum_sha256"],
    )

    # 10. ingestion_records
    op.create_table(
        "ingestion_records",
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
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("record_hash", sa.CHAR(64), nullable=False),
        sa.Column("raw_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "validation_status", sa.String(20), nullable=False, server_default=sa.text("'pending'")
        ),
        sa.Column("error_code", sa.String(50), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("resolved_entity_type", sa.String(40), nullable=True),
        sa.Column("resolved_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("batch_id", "row_number", name="uq_ingestion_records_batch_row"),
        sa.ForeignKeyConstraint(
            ["batch_id", "organization_id"],
            ["ingestion_batches.id", "ingestion_batches.organization_id"],
            ondelete="RESTRICT",
            name="fk_ingestion_records_batch_org",
        ),
        sa.CheckConstraint(
            "validation_status IN ('pending', 'valid', 'loaded', 'duplicate', "
            "'failed', 'needs_review', 'skipped')",
            name="ck_ingestion_records_ingestion_record_status",
        ),
    )
    op.create_index(
        "idx_ingestion_records_batch_status", "ingestion_records", ["batch_id", "validation_status"]
    )
    op.create_index(
        "idx_ingestion_records_org_hash", "ingestion_records", ["organization_id", "record_hash"]
    )

    # 11. customers
    op.create_table(
        "customers",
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
        sa.Column("full_name", sa.String(200), nullable=True),
        sa.Column("first_name", sa.String(100), nullable=True),
        sa.Column("last_name", sa.String(100), nullable=True),
        sa.Column("primary_email", sa.String(255), nullable=True),
        sa.Column("primary_phone", sa.String(32), nullable=True),
        sa.Column("country_code", sa.CHAR(2), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column(
            "lifecycle_status", sa.String(20), nullable=False, server_default=sa.text("'active'")
        ),
        sa.Column("merged_into_customer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("id", "organization_id", name="uq_customers_id_org"),
        sa.ForeignKeyConstraint(
            ["merged_into_customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_customers_merged_into_org",
        ),
        sa.CheckConstraint(
            "lifecycle_status IN ('active', 'inactive', 'merged', 'anonymized', 'archived')",
            name="ck_customers_customer_lifecycle_status",
        ),
        sa.CheckConstraint(
            "merged_into_customer_id IS NULL OR merged_into_customer_id <> id",
            name="ck_customers_customer_no_self_merge",
        ),
        sa.CheckConstraint(
            "lifecycle_status <> 'merged' OR merged_into_customer_id IS NOT NULL",
            name="ck_customers_customer_merged_target_required",
        ),
    )
    op.create_index(
        "idx_customers_org_status", "customers", ["organization_id", "lifecycle_status"]
    )
    op.create_index("idx_customers_org_email", "customers", ["organization_id", "primary_email"])
    op.create_index("idx_customers_org_phone", "customers", ["organization_id", "primary_phone"])
    op.create_index(
        "idx_customers_org_name", "customers", ["organization_id", sa.text("lower(full_name)")]
    )

    # 12. customer_identifiers
    op.create_table(
        "customer_identifiers",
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
        sa.Column("source_system_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("identifier_type", sa.String(30), nullable=False),
        sa.Column("raw_value", sa.String(255), nullable=False),
        sa.Column("normalized_value", sa.String(255), nullable=False),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "match_method", sa.String(40), nullable=False, server_default=sa.text("'manual_entry'")
        ),
        sa.Column(
            "match_confidence", sa.Numeric(5, 4), nullable=False, server_default=sa.text("1.0000")
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_customer_identifiers_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_customer_identifiers_source_org",
        ),
        sa.CheckConstraint(
            "identifier_type IN ('external_id', 'email', 'phone')",
            name="ck_customer_identifiers_cust_ident_type",
        ),
        sa.CheckConstraint(
            "match_method IN ('exact_external_id', 'normalized_email', 'normalized_phone', "
            "'manual_review', 'manual_entry', 'initial_create')",
            name="ck_customer_identifiers_cust_ident_match_method",
        ),
        sa.CheckConstraint(
            "match_confidence >= 0.0000 AND match_confidence <= 1.0000",
            name="ck_customer_identifiers_cust_ident_confidence",
        ),
    )
    op.create_index(
        "uq_cust_ident_external_id",
        "customer_identifiers",
        ["organization_id", "source_system_id", "identifier_type", "normalized_value"],
        unique=True,
        postgresql_where=sa.text("identifier_type = 'external_id'"),
    )
    op.create_index(
        "idx_cust_ident_lookup",
        "customer_identifiers",
        ["organization_id", "identifier_type", "normalized_value"],
    )
    op.create_index("idx_cust_ident_customer", "customer_identifiers", ["customer_id"])

    # 13. identity_match_reviews
    op.create_table(
        "identity_match_reviews",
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
        sa.Column("primary_customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_customer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "ingestion_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ingestion_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("review_type", sa.String(30), nullable=False),
        sa.Column(
            "confidence_score", sa.Numeric(5, 4), nullable=False, server_default=sa.text("0.0000")
        ),
        sa.Column(
            "match_reasons_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'pending'")),
        sa.Column(
            "reviewed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["primary_customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_match_reviews_primary_org",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_match_reviews_candidate_org",
        ),
        sa.CheckConstraint(
            "review_type IN ('name_similarity', 'conflict', 'shared_unverified_contact', "
            "'potential_duplicate')",
            name="ck_identity_match_reviews_match_review_type",
        ),
        sa.CheckConstraint(
            "confidence_score >= 0.0000 AND confidence_score <= 1.0000",
            name="ck_identity_match_reviews_match_review_confidence",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved_merge', 'rejected_distinct', 'deferred')",
            name="ck_identity_match_reviews_match_review_status",
        ),
    )
    op.create_index(
        "idx_match_reviews_org_status",
        "identity_match_reviews",
        ["organization_id", "status", "created_at"],
    )

    # 14. customer_merge_history
    op.create_table(
        "customer_merge_history",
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
        sa.Column("surviving_customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("merged_customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity_match_reviews.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("match_method", sa.String(40), nullable=False),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("snapshot_before_json", postgresql.JSONB(), nullable=False),
        sa.Column("is_reversed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "reversed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["surviving_customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_merge_history_surviving_org",
        ),
        sa.ForeignKeyConstraint(
            ["merged_customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_merge_history_merged_org",
        ),
        sa.CheckConstraint(
            "surviving_customer_id <> merged_customer_id",
            name="ck_customer_merge_history_merge_history_distinct_customers",
        ),
    )

    # 15. orders
    op.create_table(
        "orders",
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
        sa.Column("source_system_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("external_order_id", sa.String(120), nullable=False),
        sa.Column("order_status", sa.String(30), nullable=False),
        sa.Column("currency_code", sa.CHAR(3), nullable=False),
        sa.Column(
            "subtotal_amount", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")
        ),
        sa.Column(
            "discount_amount", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")
        ),
        sa.Column("tax_amount", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column(
            "total_amount", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")
        ),
        sa.Column("ordered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint(
            "organization_id", "source_system_id", "external_order_id", name="uq_orders_source_ext"
        ),
        sa.UniqueConstraint("id", "organization_id", name="uq_orders_id_org"),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_orders_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_orders_source_org",
        ),
        sa.CheckConstraint(
            "order_status IN ('pending', 'paid', 'fulfilled', 'cancelled', "
            "'refunded', 'partially_refunded')",
            name="ck_orders_order_status",
        ),
        sa.CheckConstraint("currency_code ~ '^[A-Z]{3}$'", name="ck_orders_order_currency_iso"),
        sa.CheckConstraint("subtotal_amount >= 0", name="ck_orders_order_subtotal_nonneg"),
        sa.CheckConstraint("discount_amount >= 0", name="ck_orders_order_discount_nonneg"),
        sa.CheckConstraint("tax_amount >= 0", name="ck_orders_order_tax_nonneg"),
        sa.CheckConstraint("total_amount >= 0", name="ck_orders_order_total_nonneg"),
    )
    op.create_index(
        "idx_orders_org_customer_date", "orders", ["organization_id", "customer_id", "ordered_at"]
    )
    op.create_index("idx_orders_org_date", "orders", ["organization_id", "ordered_at"])

    # 16. order_items
    op.create_table(
        "order_items",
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
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sku", sa.String(100), nullable=True),
        sa.Column("product_name", sa.String(255), nullable=False),
        sa.Column("category", sa.String(100), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("currency_code", sa.CHAR(3), nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "organization_id"],
            ["orders.id", "orders.organization_id"],
            ondelete="RESTRICT",
            name="fk_order_items_order_org",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_order_items_order_item_qty_pos"),
        sa.CheckConstraint(
            "currency_code ~ '^[A-Z]{3}$'", name="ck_order_items_order_item_currency_iso"
        ),
        sa.CheckConstraint("unit_price >= 0", name="ck_order_items_order_item_unit_price_nonneg"),
        sa.CheckConstraint("line_total >= 0", name="ck_order_items_order_item_line_total_nonneg"),
    )
    op.create_index("idx_order_items_order", "order_items", ["order_id"])

    # 17. transactions
    op.create_table(
        "transactions",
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
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_system_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("external_transaction_id", sa.String(120), nullable=False),
        sa.Column("transaction_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("currency_code", sa.CHAR(3), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_transaction_id",
            name="uq_tx_source_ext",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_transactions_customer_org",
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "organization_id"],
            ["orders.id", "orders.organization_id"],
            ondelete="RESTRICT",
            name="fk_transactions_order_org",
        ),
        sa.ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_transactions_source_org",
        ),
        sa.CheckConstraint(
            "transaction_type IN ('payment', 'refund', 'chargeback', 'adjustment')",
            name="ck_transactions_tx_type",
        ),
        sa.CheckConstraint(
            "status IN ('succeeded', 'pending', 'failed')", name="ck_transactions_tx_status"
        ),
        sa.CheckConstraint("currency_code ~ '^[A-Z]{3}$'", name="ck_transactions_tx_currency_iso"),
        sa.CheckConstraint("amount >= 0", name="ck_transactions_tx_amount_nonneg"),
    )
    op.create_index(
        "idx_tx_org_customer_date",
        "transactions",
        ["organization_id", "customer_id", "occurred_at"],
    )

    # 18. audit_logs
    op.create_table(
        "audit_logs",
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
            nullable=True,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("resource_type", sa.String(60), nullable=False),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("idx_audit_logs_org_time", "audit_logs", ["organization_id", "created_at"])
    op.create_index("idx_audit_logs_resource", "audit_logs", ["resource_type", "resource_id"])


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("transactions")
    op.drop_table("order_items")
    op.drop_table("orders")
    op.drop_table("customer_merge_history")
    op.drop_table("identity_match_reviews")
    op.drop_table("customer_identifiers")
    op.drop_table("customers")
    op.drop_table("ingestion_records")
    op.drop_table("ingestion_batches")
    op.drop_table("source_systems")
    op.drop_table("organization_invitations")
    op.drop_table("refresh_tokens")
    op.drop_table("user_roles")
    op.drop_table("organization_memberships")
    op.drop_table("roles")
    op.drop_table("users")
    op.drop_table("organizations")

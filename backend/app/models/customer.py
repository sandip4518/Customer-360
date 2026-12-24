"""Unified customer, identifier provenance, review queue, and merge history ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Customer(Base):
    """Unified internal customer profile (schema foundation; no CRUD in Phase 2)."""

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_customers_id_org"),
        ForeignKeyConstraint(
            ["merged_into_customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_customers_merged_into_org",
        ),
        CheckConstraint(
            "lifecycle_status IN ('active', 'inactive', 'merged', 'anonymized', 'archived')",
            name="customer_lifecycle_status",
        ),
        CheckConstraint(
            "merged_into_customer_id IS NULL OR merged_into_customer_id <> id",
            name="customer_no_self_merge",
        ),
        CheckConstraint(
            "lifecycle_status <> 'merged' OR merged_into_customer_id IS NOT NULL",
            name="customer_merged_target_required",
        ),
        Index("idx_customers_org_status", "organization_id", "lifecycle_status"),
        Index("idx_customers_org_email", "organization_id", "primary_email"),
        Index("idx_customers_org_phone", "organization_id", "primary_phone"),
        Index("idx_customers_org_name", "organization_id", text("lower(full_name)")),
        Index("idx_customers_org_created", "organization_id", text("created_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    full_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    first_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    primary_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    primary_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    country_code: Mapped[str | None] = mapped_column(CHAR(2), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lifecycle_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", server_default=text("'active'")
    )
    merged_into_customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_activity_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class CustomerIdentifier(Base):
    """Maps external source IDs, emails, and phones to unified customer UUIDs with provenance."""

    __tablename__ = "customer_identifiers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_customer_identifiers_customer_org",
        ),
        ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_customer_identifiers_source_org",
        ),
        CheckConstraint(
            "identifier_type IN ('external_id', 'email', 'phone')",
            name="cust_ident_type",
        ),
        CheckConstraint(
            "match_method IN ('exact_external_id', 'normalized_email', 'normalized_phone', "
            "'manual_review', 'manual_entry', 'initial_create')",
            name="cust_ident_match_method",
        ),
        CheckConstraint(
            "match_confidence >= 0.0000 AND match_confidence <= 1.0000",
            name="cust_ident_confidence",
        ),
        Index(
            "uq_cust_ident_external_id",
            "organization_id",
            "source_system_id",
            "identifier_type",
            "normalized_value",
            unique=True,
            postgresql_where=text("identifier_type = 'external_id'"),
        ),
        Index("idx_cust_ident_lookup", "organization_id", "identifier_type", "normalized_value"),
        Index(
            "idx_cust_ident_verified_lookup",
            "organization_id",
            "identifier_type",
            "normalized_value",
            postgresql_where=text("is_verified = true"),
        ),
        Index("idx_cust_ident_customer", "customer_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source_system_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    identifier_type: Mapped[str] = mapped_column(String(30), nullable=False)
    raw_value: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_value: Mapped[str] = mapped_column(String(255), nullable=False)
    is_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    verification_provenance: Mapped[str | None] = mapped_column(String(60), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ingestion_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ingestion_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    match_method: Mapped[str] = mapped_column(
        String(40), nullable=False, default="manual_entry", server_default=text("'manual_entry'")
    )
    match_confidence: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=Decimal("1.0000"), server_default=text("1.0000")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class IdentityMatchReview(Base):
    """Manual review queue for uncertain or conflicting identity matches."""

    __tablename__ = "identity_match_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["primary_customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_match_reviews_primary_org",
        ),
        ForeignKeyConstraint(
            ["candidate_customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_match_reviews_candidate_org",
        ),
        ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_match_reviews_source_org",
        ),
        CheckConstraint(
            "review_type IN ('name_similarity', 'conflict', 'shared_unverified_contact', "
            "'potential_duplicate', 'multi_candidate', 'identifier_conflict', "
            "'unverified_identifier_match', 'external_id_conflict')",
            name="match_review_type",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')",
            name="match_review_priority",
        ),
        CheckConstraint(
            "confidence_score >= 0.0000 AND confidence_score <= 1.0000",
            name="match_review_confidence",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'needs_more_information', 'cancelled')",
            name="match_review_status",
        ),
        Index("idx_match_reviews_org_status", "organization_id", "status", "created_at"),
        Index(
            "idx_match_reviews_org_priority_status",
            "organization_id",
            "status",
            "priority",
            "created_at",
        ),
        Index(
            "uq_match_reviews_pending_record",
            "organization_id",
            "ingestion_record_id",
            unique=True,
            postgresql_where=text("status = 'pending' AND ingestion_record_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    primary_customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    candidate_customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    candidate_customer_ids_json: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    source_system_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    ingestion_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ingestion_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    review_type: Mapped[str] = mapped_column(String(30), nullable=False)
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default=text("'medium'")
    )
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=Decimal("0.0000"), server_default=text("0.0000")
    )
    match_reasons_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    conflict_details_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending", server_default=text("'pending'")
    )
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class CustomerMergeHistory(Base):
    """Append-oriented reversible audit record of customer merges and unmerges."""

    __tablename__ = "customer_merge_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["surviving_customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_merge_history_surviving_org",
        ),
        ForeignKeyConstraint(
            ["merged_customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_merge_history_merged_org",
        ),
        CheckConstraint(
            "surviving_customer_id <> merged_customer_id",
            name="merge_history_distinct_customers",
        ),
        Index(
            "idx_merge_history_org_surviving",
            "organization_id",
            "surviving_customer_id",
            text("created_at DESC"),
        ),
        Index(
            "idx_merge_history_org_merged",
            "organization_id",
            "merged_customer_id",
            text("created_at DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    surviving_customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    merged_customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    review_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("identity_match_reviews.id", ondelete="SET NULL"),
        nullable=True,
    )
    match_method: Mapped[str] = mapped_column(String(40), nullable=False)
    merge_strategy: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="verified_priority",
        server_default=text("'verified_priority'"),
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot_before_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    after_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    is_reversed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    reversed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

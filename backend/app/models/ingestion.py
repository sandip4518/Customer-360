"""Source systems and data-ingestion staging ORM models (schema foundation for Phase 3)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SourceSystem(Base):
    """Registered external data source per organization for lineage tracking."""

    __tablename__ = "source_systems"
    __table_args__ = (
        UniqueConstraint("organization_id", "system_key", name="uq_source_systems_org_key"),
        UniqueConstraint("id", "organization_id", name="uq_source_systems_id_org"),
        CheckConstraint(
            "system_type IN ('ecommerce', 'crm', 'pos', 'support', "
            "'spreadsheet', 'billing', 'other')",
            name="source_system_type",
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
    system_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    system_type: Mapped[str] = mapped_column(String(40), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class IngestionBatch(Base):
    """Tracks each file upload / ETL run, checksum, status, and data-quality summary."""

    __tablename__ = "ingestion_batches"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_ingestion_batches_id_org"),
        ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_ingestion_batches_source_org",
        ),
        CheckConstraint(
            "dataset_type IN ('customers', 'orders', 'order_items', 'transactions', "
            "'support_tickets', 'interactions', 'campaign_events')",
            name="batch_dataset_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'validating', 'processing', 'completed', "
            "'completed_with_errors', 'failed', 'cancelled')",
            name="batch_status",
        ),
        CheckConstraint("total_rows >= 0", name="batch_total_nonneg"),
        CheckConstraint("loaded_rows >= 0", name="batch_loaded_nonneg"),
        CheckConstraint("duplicate_rows >= 0", name="batch_dup_nonneg"),
        CheckConstraint("failed_rows >= 0", name="batch_failed_nonneg"),
        CheckConstraint("skipped_rows >= 0", name="batch_skipped_nonneg"),
        CheckConstraint("review_required_rows >= 0", name="batch_review_nonneg"),
        CheckConstraint(
            "file_size_bytes IS NULL OR file_size_bytes >= 0", name="batch_size_nonneg"
        ),
        CheckConstraint("retry_count >= 0", name="batch_retry_nonneg"),
        Index("idx_batches_org_status", "organization_id", "status", "created_at"),
        Index(
            "idx_batches_org_checksum",
            "organization_id",
            "source_system_id",
            "file_checksum_sha256",
        ),
        Index(
            "uq_batches_org_idempotency_key",
            "organization_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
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
    source_system_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    dataset_type: Mapped[str] = mapped_column(String(40), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    file_checksum_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    worksheet_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    retry_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending", server_default=text("'pending'")
    )
    total_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    loaded_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    duplicate_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    failed_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    skipped_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    review_required_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    quality_summary_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class IngestionRecord(Base):
    """Staging table preserving raw source row payloads and validation outcomes."""

    __tablename__ = "ingestion_records"
    __table_args__ = (
        UniqueConstraint("batch_id", "row_number", name="uq_ingestion_records_batch_row"),
        ForeignKeyConstraint(
            ["batch_id", "organization_id"],
            ["ingestion_batches.id", "ingestion_batches.organization_id"],
            ondelete="RESTRICT",
            name="fk_ingestion_records_batch_org",
        ),
        CheckConstraint(
            "validation_status IN ('pending', 'valid', 'loaded', 'duplicate', "
            "'failed', 'needs_review', 'skipped')",
            name="ingestion_record_status",
        ),
        Index("idx_ingestion_records_batch_status", "batch_id", "validation_status"),
        Index("idx_ingestion_records_org_hash", "organization_id", "record_hash"),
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
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    record_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    normalized_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    errors_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    validation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default=text("'pending'")
    )
    error_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_entity_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    resolved_entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

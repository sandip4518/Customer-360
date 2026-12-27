"""Phase 8 Stage 4 ORM models: support_tickets and append-only support_ticket_events."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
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


class SupportTicket(Base):
    """Tenant-scoped operational support ticket linked to a canonical customer."""

    __tablename__ = "support_tickets"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_support_tickets_id_org"),
        UniqueConstraint("organization_id", "ticket_number", name="uq_support_tickets_org_num"),
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_support_tickets_customer_org",
        ),
        ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_support_tickets_source_org",
        ),
        CheckConstraint(
            "category IN ('general', 'billing', 'technical', 'account', "
            "'onboarding', 'product', 'order', 'feedback', 'other')",
            name="category",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="priority",
        ),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'pending', 'resolved', 'closed')",
            name="status",
        ),
        CheckConstraint("version >= 1", name="version_pos"),
        CheckConstraint("status <> 'resolved' OR resolved_at IS NOT NULL", name="resolved_ts"),
        CheckConstraint("status <> 'closed' OR closed_at IS NOT NULL", name="closed_ts"),
        CheckConstraint("resolved_at IS NULL OR resolved_at >= opened_at", name="resolved_ge_open"),
        CheckConstraint("closed_at IS NULL OR closed_at >= opened_at", name="closed_ge_open"),
        CheckConstraint("jsonb_typeof(provenance_json) = 'object'", name="provenance_obj"),
        Index(
            "uq_support_tickets_source_ext",
            "organization_id",
            "source_system_id",
            "source_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND source_record_id IS NOT NULL"),
        ),
        Index(
            "idx_support_tickets_org_cust_opened",
            "organization_id",
            "customer_id",
            text("opened_at DESC"),
        ),
        Index(
            "idx_support_tickets_org_status_prio_opened",
            "organization_id",
            "status",
            "priority",
            text("opened_at DESC"),
        ),
        Index(
            "idx_support_tickets_org_assigned_status",
            "organization_id",
            "assigned_to_user_id",
            "status",
        ),
        Index(
            "idx_support_tickets_org_cat_opened",
            "organization_id",
            "category",
            text("opened_at DESC"),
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
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    ticket_number: Mapped[str] = mapped_column(String(40), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(
        String(32), nullable=False, default="general", server_default=text("'general'")
    )
    priority: Mapped[str] = mapped_column(
        String(16), nullable=False, default="medium", server_default=text("'medium'")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open", server_default=text("'open'")
    )
    channel: Mapped[str | None] = mapped_column(String(32), nullable=True)
    assigned_to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_system_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    source_record_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    provenance_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class SupportTicketEvent(Base):
    """Append-only lifecycle event log for support tickets (SELECT, INSERT only for runtime)."""

    __tablename__ = "support_ticket_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["support_ticket_id", "organization_id"],
            ["support_tickets.id", "support_tickets.organization_id"],
            ondelete="RESTRICT",
            name="fk_ticket_events_ticket_org",
        ),
        CheckConstraint(
            "event_type IN ('created', 'imported', 'status_changed', 'priority_changed', "
            "'category_changed', 'assigned', 'unassigned', 'updated', "
            "'resolved', 'reopened', 'closed')",
            name="event_type",
        ),
        CheckConstraint(
            "previous_value_json IS NULL OR jsonb_typeof(previous_value_json) = 'object'",
            name="prev_obj",
        ),
        CheckConstraint(
            "new_value_json IS NULL OR jsonb_typeof(new_value_json) = 'object'",
            name="new_obj",
        ),
        CheckConstraint("jsonb_typeof(metadata_json) = 'object'", name="meta_obj"),
        Index(
            "idx_ticket_events_org_ticket_time",
            "organization_id",
            "support_ticket_id",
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
    support_ticket_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_value_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    new_value_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

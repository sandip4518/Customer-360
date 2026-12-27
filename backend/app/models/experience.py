"""Phase 8 Stage 3 ORM models: interactions, followups, and customer_feedback."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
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


class Interaction(Base):
    """Tenant-scoped customer interaction, workspace note, internal note, or feedback anchor."""

    __tablename__ = "interactions"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_interactions_id_org"),
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_interactions_customer_org",
        ),
        ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_interactions_source_org",
        ),
        ForeignKeyConstraint(
            ["support_ticket_id", "organization_id"],
            ["support_tickets.id", "support_tickets.organization_id"],
            ondelete="RESTRICT",
            name="fk_interactions_ticket_org",
        ),
        CheckConstraint(
            "interaction_type IN ('call', 'email', 'meeting', 'website_activity', "
            "'app_activity', 'sales_interaction', 'support_interaction', 'note', 'feedback')",
            name="interaction_type",
        ),
        CheckConstraint(
            "visibility IN ('workspace', 'internal_note')",
            name="visibility",
        ),
        CheckConstraint(
            "direction IS NULL OR direction IN ('inbound', 'outbound', 'internal')",
            name="direction",
        ),
        CheckConstraint("jsonb_typeof(provenance_json) = 'object'", name="provenance_obj"),
        Index(
            "uq_interactions_source_ext",
            "organization_id",
            "source_system_id",
            "source_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND source_record_id IS NOT NULL"),
        ),
        Index(
            "idx_interactions_org_cust_time",
            "organization_id",
            "customer_id",
            text("occurred_at DESC"),
        ),
        Index(
            "idx_interactions_org_type_time",
            "organization_id",
            "interaction_type",
            text("occurred_at DESC"),
        ),
        Index(
            "idx_interactions_org_vis_time",
            "organization_id",
            "visibility",
            text("occurred_at DESC"),
        ),
        Index(
            "idx_interactions_org_owner_time",
            "organization_id",
            "owner_user_id",
            text("occurred_at DESC"),
        ),
        Index(
            "idx_interactions_org_ticket_time",
            "organization_id",
            "support_ticket_id",
            text("occurred_at DESC"),
            postgresql_where=text("support_ticket_id IS NOT NULL"),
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
    interaction_type: Mapped[str] = mapped_column(String(32), nullable=False)
    channel: Mapped[str | None] = mapped_column(String(32), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    visibility: Mapped[str] = mapped_column(
        String(20), nullable=False, default="workspace", server_default=text("'workspace'")
    )
    direction: Mapped[str | None] = mapped_column(String(16), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_system_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    source_record_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    support_ticket_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    provenance_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Followup(Base):
    """Normalized tenant-scoped follow-up task linked to a canonical customer."""

    __tablename__ = "followups"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_followups_id_org"),
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_followups_customer_org",
        ),
        ForeignKeyConstraint(
            ["interaction_id", "organization_id"],
            ["interactions.id", "interactions.organization_id"],
            ondelete="RESTRICT",
            name="fk_followups_interaction_org",
        ),
        CheckConstraint(
            "status IN ('pending', 'in_progress', 'completed', 'cancelled')",
            name="status",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="priority",
        ),
        CheckConstraint(
            "status <> 'completed' OR completed_at IS NOT NULL",
            name="completed_ts",
        ),
        Index("idx_followups_org_status_due", "organization_id", "status", "due_at"),
        Index("idx_followups_org_cust_due", "organization_id", "customer_id", "due_at"),
        Index(
            "idx_followups_org_assigned_status",
            "organization_id",
            "assigned_to_user_id",
            "status",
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
    interaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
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
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default=text("'pending'")
    )
    priority: Mapped[str] = mapped_column(
        String(16), nullable=False, default="medium", server_default=text("'medium'")
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class CustomerFeedback(Base):
    """Structured tenant-scoped customer feedback and NPS records (zero fake sentiment)."""

    __tablename__ = "customer_feedback"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_customer_feedback_id_org"),
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_feedback_customer_org",
        ),
        ForeignKeyConstraint(
            ["interaction_id", "organization_id"],
            ["interactions.id", "interactions.organization_id"],
            ondelete="RESTRICT",
            name="fk_feedback_interaction_org",
        ),
        ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_feedback_source_org",
        ),
        CheckConstraint(
            "feedback_type IN ('nps', 'csat', 'ces', 'survey', 'review', 'general')",
            name="feedback_type",
        ),
        CheckConstraint(
            "rating_scale IS NULL OR rating_scale IN ('0-10', '1-5', '1-7', '1-10')",
            name="rating_scale",
        ),
        CheckConstraint("feedback_type <> 'nps' OR rating_scale = '0-10'", name="nps_scale_req"),
        CheckConstraint("score IS NULL OR rating_scale IS NOT NULL", name="score_scale_req"),
        CheckConstraint(
            "rating_scale <> '0-10' OR score IS NULL OR (score >= 0 AND score <= 10)",
            name="score_0_10",
        ),
        CheckConstraint(
            "rating_scale <> '1-5' OR score IS NULL OR (score >= 1 AND score <= 5)",
            name="score_1_5",
        ),
        CheckConstraint(
            "rating_scale <> '1-7' OR score IS NULL OR (score >= 1 AND score <= 7)",
            name="score_1_7",
        ),
        CheckConstraint(
            "rating_scale <> '1-10' OR score IS NULL OR (score >= 1 AND score <= 10)",
            name="score_1_10",
        ),
        CheckConstraint(
            "nps_category IS NULL OR nps_category IN ('detractor', 'passive', 'promoter')",
            name="nps_category",
        ),
        CheckConstraint(
            "nps_category IS NULL OR (feedback_type = 'nps' AND score IS NOT NULL)",
            name="nps_cat_req",
        ),
        CheckConstraint("jsonb_typeof(provenance_json) = 'object'", name="provenance_obj"),
        Index(
            "uq_feedback_source_ext",
            "organization_id",
            "source_system_id",
            "source_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND source_record_id IS NOT NULL"),
        ),
        Index(
            "uq_feedback_interaction",
            "organization_id",
            "interaction_id",
            unique=True,
            postgresql_where=text("interaction_id IS NOT NULL"),
        ),
        Index(
            "idx_feedback_org_cust_time",
            "organization_id",
            "customer_id",
            text("collected_at DESC"),
        ),
        Index(
            "idx_feedback_org_type_time",
            "organization_id",
            "feedback_type",
            text("collected_at DESC"),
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
    interaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    feedback_type: Mapped[str] = mapped_column(String(24), nullable=False)
    rating_scale: Mapped[str | None] = mapped_column(String(16), nullable=True)
    score: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    nps_category: Mapped[str | None] = mapped_column(String(16), nullable=True)
    feedback_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    feedback_source: Mapped[str] = mapped_column(
        String(40), nullable=False, default="manual", server_default=text("'manual'")
    )
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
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
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

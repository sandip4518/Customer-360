"""Phase 8 Stage 5 ORM models: campaigns, campaign_audience_members, and campaign_events."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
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


class Campaign(Base):
    """Tenant-scoped operational campaign (measurement & audience snapshot; no outbound send)."""

    __tablename__ = "campaigns"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_campaigns_id_org"),
        UniqueConstraint("organization_id", "campaign_code", name="uq_campaigns_org_code"),
        ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_campaigns_source_org",
        ),
        ForeignKeyConstraint(
            ["target_segment_id", "organization_id"],
            ["customer_segments.id", "customer_segments.organization_id"],
            ondelete="RESTRICT",
            name="fk_campaigns_segment_org",
        ),
        CheckConstraint(
            "campaign_type IN ('email', 'sms', 'push', 'in_app', 'web', "
            "'direct_mail', 'multi_channel', 'other')",
            name="campaign_type",
        ),
        CheckConstraint(
            "objective IN ('acquisition', 'activation', 'retention', 'win_back', "
            "'cross_sell', 'upsell', 'feedback', 'announcement', 'other')",
            name="objective",
        ),
        CheckConstraint(
            "status IN ('draft', 'active', 'paused', 'completed', 'archived')",
            name="status",
        ),
        CheckConstraint("version >= 1", name="version_pos"),
        CheckConstraint("audience_snapshot_version >= 0", name="aud_ver_nonneg"),
        CheckConstraint("audience_member_count >= 0", name="aud_cnt_nonneg"),
        CheckConstraint(
            "end_at IS NULL OR start_at IS NULL OR end_at >= start_at",
            name="date_range_valid",
        ),
        CheckConstraint(
            "target_segment_snapshot_version IS NULL OR target_segment_snapshot_version >= 1",
            name="seg_ver_pos",
        ),
        CheckConstraint("jsonb_typeof(metadata_json) = 'object'", name="meta_obj"),
        Index(
            "uq_campaigns_source_ext",
            "organization_id",
            "source_system_id",
            "source_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND source_record_id IS NOT NULL"),
        ),
        Index(
            "idx_campaigns_org_status_created", "organization_id", "status", text("created_at DESC")
        ),
        Index("idx_campaigns_org_type_status", "organization_id", "campaign_type", "status"),
        Index("idx_campaigns_org_owner", "organization_id", "owner_user_id"),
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
    campaign_code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    campaign_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="email", server_default=text("'email'")
    )
    objective: Mapped[str] = mapped_column(
        String(32), nullable=False, default="retention", server_default=text("'retention'")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default=text("'draft'")
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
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
    target_segment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    target_segment_snapshot_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    audience_snapshot_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    audience_member_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    audience_published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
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


class CampaignAudienceMember(Base):
    """Frozen historical campaign audience snapshot (never silently changes with live segments)."""

    __tablename__ = "campaign_audience_members"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "campaign_id",
            "audience_snapshot_version",
            "customer_id",
            name="uq_camp_aud_org_camp_ver_cust",
        ),
        ForeignKeyConstraint(
            ["campaign_id", "organization_id"],
            ["campaigns.id", "campaigns.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_aud_campaign_org",
        ),
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_aud_customer_org",
        ),
        ForeignKeyConstraint(
            ["source_segment_id", "organization_id"],
            ["customer_segments.id", "customer_segments.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_aud_segment_org",
        ),
        CheckConstraint("audience_snapshot_version >= 1", name="ver_pos"),
        CheckConstraint(
            "source_type IN ('segment_snapshot', 'static_list')",
            name="source_type",
        ),
        CheckConstraint("jsonb_typeof(provenance_json) = 'object'", name="prov_obj"),
        Index(
            "idx_camp_aud_org_camp_curr",
            "organization_id",
            "campaign_id",
            "is_current",
        ),
        Index(
            "idx_camp_aud_org_camp_ver",
            "organization_id",
            "campaign_id",
            "audience_snapshot_version",
        ),
        Index("idx_camp_aud_org_cust", "organization_id", "customer_id"),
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
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source_segment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    source_segment_snapshot_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    audience_snapshot_version: Mapped[int] = mapped_column(Integer, nullable=False)
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    provenance_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    snapshotted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CampaignEvent(Base):
    """Append-only customer campaign engagement event log (SELECT, INSERT only for runtime)."""

    __tablename__ = "campaign_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["campaign_id", "organization_id"],
            ["campaigns.id", "campaigns.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_events_campaign_org",
        ),
        ForeignKeyConstraint(
            ["customer_id", "organization_id"],
            ["customers.id", "customers.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_events_customer_org",
        ),
        ForeignKeyConstraint(
            ["source_system_id", "organization_id"],
            ["source_systems.id", "source_systems.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_events_source_org",
        ),
        ForeignKeyConstraint(
            ["ingestion_batch_id", "organization_id"],
            ["ingestion_batches.id", "ingestion_batches.organization_id"],
            ondelete="RESTRICT",
            name="fk_camp_events_batch_org",
        ),
        CheckConstraint(
            "event_type IN ('sent', 'delivered', 'opened', 'clicked', "
            "'bounced', 'unsubscribed', 'converted')",
            name="event_type",
        ),
        CheckConstraint(
            "source IN ('manual_api', 'ingestion_upload')",
            name="source",
        ),
        CheckConstraint("jsonb_typeof(metadata_json) = 'object'", name="meta_obj"),
        Index(
            "uq_camp_events_source_ext",
            "organization_id",
            "source_system_id",
            "external_event_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND external_event_id IS NOT NULL"),
        ),
        Index(
            "uq_camp_events_org_camp_ext",
            "organization_id",
            "campaign_id",
            "external_event_id",
            unique=True,
            postgresql_where=text("source_system_id IS NULL AND external_event_id IS NOT NULL"),
        ),
        Index(
            "idx_camp_events_org_camp_type_time",
            "organization_id",
            "campaign_id",
            "event_type",
            text("occurred_at DESC"),
        ),
        Index(
            "idx_camp_events_org_cust_time",
            "organization_id",
            "customer_id",
            text("occurred_at DESC"),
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
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    event_type: Mapped[str] = mapped_column(String(24), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(
        String(24), nullable=False, default="manual_api", server_default=text("'manual_api'")
    )
    source_system_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    external_event_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ingestion_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

"""Strict Pydantic v2 DTOs for Phase 8 Stage 5 campaigns, audience snapshots, and events."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.experience import ensure_utc

CampaignTypeStr = Literal[
    "email",
    "sms",
    "push",
    "in_app",
    "web",
    "direct_mail",
    "multi_channel",
    "other",
]
CampaignObjectiveStr = Literal[
    "acquisition",
    "activation",
    "retention",
    "win_back",
    "cross_sell",
    "upsell",
    "feedback",
    "announcement",
    "other",
]
CampaignStatusStr = Literal["draft", "active", "paused", "completed", "archived"]
AudienceSourceTypeStr = Literal["segment_snapshot", "static_list"]
CampaignEventTypeStr = Literal[
    "sent",
    "delivered",
    "opened",
    "clicked",
    "bounced",
    "unsubscribed",
    "converted",
]


class CampaignCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    campaign_type: CampaignTypeStr = "email"
    objective: CampaignObjectiveStr = "retention"
    owner_user_id: uuid.UUID | None = None
    source_system_id: uuid.UUID | None = None
    source_record_id: str | None = Field(default=None, max_length=120)
    target_segment_id: uuid.UUID | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("name must be at least 3 characters.")
        return cleaned

    @field_validator("source_record_id")
    @classmethod
    def clean_source_record_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("start_at", "end_at")
    @classmethod
    def check_utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None

    @model_validator(mode="after")
    def validate_cross_fields(self) -> CampaignCreateRequest:
        if self.start_at is not None and self.end_at is not None and self.end_at < self.start_at:
            raise ValueError("end_at must be greater than or equal to start_at.")
        has_src = self.source_system_id is not None
        has_rec = self.source_record_id is not None
        if has_src != has_rec:
            raise ValueError(
                "source_system_id and source_record_id must both be provided or both omitted."
            )
        return self


class CampaignUpdateRequest(BaseModel):
    """Metadata-only updates — status, campaign_code, and organization_id are immutable here."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=3, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    campaign_type: CampaignTypeStr | None = None
    objective: CampaignObjectiveStr | None = None
    owner_user_id: uuid.UUID | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    metadata_json: dict[str, Any] | None = None
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("name")
    @classmethod
    def clean_opt_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("name must be at least 3 characters.")
        return cleaned

    @field_validator("start_at", "end_at")
    @classmethod
    def check_opt_utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class CampaignLifecycleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)


class CampaignAudienceSnapshotRequest(BaseModel):
    """Freeze a versioned campaign audience from a specific segment snapshot or static IDs."""

    model_config = ConfigDict(extra="forbid")

    source_type: AudienceSourceTypeStr
    source_segment_id: uuid.UUID | None = None
    customer_ids: list[uuid.UUID] | None = Field(default=None, max_length=1000)
    expected_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_source_payload(self) -> CampaignAudienceSnapshotRequest:
        if self.source_type == "segment_snapshot":
            if self.source_segment_id is None:
                raise ValueError(
                    "source_segment_id is required when source_type='segment_snapshot'."
                )
            if self.customer_ids is not None:
                raise ValueError(
                    "customer_ids cannot be provided when source_type='segment_snapshot'."
                )
        else:
            if not self.customer_ids:
                raise ValueError(
                    "customer_ids must be a non-empty list when source_type='static_list'."
                )
            if self.source_segment_id is not None:
                raise ValueError(
                    "source_segment_id cannot be provided when source_type='static_list'."
                )
        return self


class CampaignEventCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID | None = None
    event_type: CampaignEventTypeStr
    occurred_at: datetime
    source_system_id: uuid.UUID | None = None
    external_event_id: str | None = Field(default=None, max_length=120)
    metadata_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("occurred_at")
    @classmethod
    def check_occurred_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @field_validator("external_event_id")
    @classmethod
    def clean_ext_event_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class CampaignResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    campaign_code: str
    name: str
    description: str | None
    campaign_type: str
    objective: str
    status: str
    owner_user_id: uuid.UUID | None
    created_by_user_id: uuid.UUID | None
    source_system_id: uuid.UUID | None
    source_record_id: str | None
    target_segment_id: uuid.UUID | None
    target_segment_snapshot_version: int | None
    audience_snapshot_version: int
    audience_member_count: int
    audience_published_at: datetime | None
    start_at: datetime | None
    end_at: datetime | None
    activated_at: datetime | None
    paused_at: datetime | None
    completed_at: datetime | None
    archived_at: datetime | None
    version: int
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class PaginatedCampaignsResponse(BaseModel):
    items: list[CampaignResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class CampaignAudienceMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    campaign_id: uuid.UUID
    customer_id: uuid.UUID
    source_segment_id: uuid.UUID | None
    source_segment_snapshot_version: int | None
    audience_snapshot_version: int
    is_current: bool
    source_type: str
    provenance_json: dict[str, Any]
    created_by_user_id: uuid.UUID | None
    snapshotted_at: datetime


class PaginatedCampaignAudienceResponse(BaseModel):
    items: list[CampaignAudienceMemberResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class CampaignAudienceSnapshotResponse(BaseModel):
    campaign: CampaignResponse
    snapshot_version: int
    member_count: int
    deduplicated_count: int
    excluded_unresolved_count: int
    excluded_archived_count: int
    source_type: str
    source_segment_id: uuid.UUID | None
    source_segment_snapshot_version: int | None


class CampaignEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    campaign_id: uuid.UUID
    customer_id: uuid.UUID | None
    event_type: str
    occurred_at: datetime
    source: str
    source_system_id: uuid.UUID | None
    external_event_id: str | None
    ingestion_batch_id: uuid.UUID | None
    metadata_json: dict[str, Any]
    created_by_user_id: uuid.UUID | None
    created_at: datetime


class PaginatedCampaignEventsResponse(BaseModel):
    items: list[CampaignEventResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class CampaignEventTypeSummary(BaseModel):
    event_type: str
    event_count: int
    unique_customer_count: int


class CampaignSummaryResponse(BaseModel):
    campaign_id: uuid.UUID
    campaign_code: str
    status: str
    availability: Literal["available", "insufficient_data"]
    audience_snapshot_version: int
    audience_member_count: int
    total_events: int
    distinct_customers: int
    unresolved_customer_events: int
    breakdown: list[CampaignEventTypeSummary]
    disclaimer: str

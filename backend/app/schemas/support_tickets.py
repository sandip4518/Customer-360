"""Strict Pydantic v2 DTOs for Phase 8 Stage 4 support tickets and append-only events."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.experience import ensure_utc

TicketCategoryStr = Literal[
    "general",
    "billing",
    "technical",
    "account",
    "onboarding",
    "product",
    "order",
    "feedback",
    "other",
]
TicketPriorityStr = Literal["low", "medium", "high", "urgent"]
TicketStatusStr = Literal["open", "in_progress", "pending", "resolved", "closed"]
OperationalStatusStr = Literal["open", "in_progress", "pending"]


class SupportTicketCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID
    subject: str = Field(min_length=3, max_length=255)
    description: str | None = Field(default=None, max_length=10000)
    category: TicketCategoryStr = "general"
    priority: TicketPriorityStr = "medium"
    channel: str | None = Field(default=None, max_length=32)
    assigned_to_user_id: uuid.UUID | None = None
    opened_at: datetime | None = None

    @field_validator("subject")
    @classmethod
    def clean_subject(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("subject must be at least 3 characters.")
        return cleaned

    @field_validator("channel")
    @classmethod
    def clean_channel(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        return cleaned or None

    @field_validator("opened_at")
    @classmethod
    def check_opened_utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class SupportTicketUpdateRequest(BaseModel):
    """Metadata-only updates — status and assignment use dedicated lifecycle endpoints."""

    model_config = ConfigDict(extra="forbid")

    subject: str | None = Field(default=None, min_length=3, max_length=255)
    description: str | None = Field(default=None, max_length=10000)
    category: TicketCategoryStr | None = None
    priority: TicketPriorityStr | None = None
    channel: str | None = Field(default=None, max_length=32)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("subject")
    @classmethod
    def clean_opt_subject(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("subject must be at least 3 characters.")
        return cleaned

    @field_validator("channel")
    @classmethod
    def clean_opt_channel(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        return cleaned or None


class SupportTicketAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assigned_to_user_id: uuid.UUID | None = None
    expected_version: int | None = Field(default=None, ge=1)


class SupportTicketStatusRequest(BaseModel):
    """Operational transitions among open / in_progress / pending only."""

    model_config = ConfigDict(extra="forbid")

    status: OperationalStatusStr
    reason: str | None = Field(default=None, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)


class SupportTicketResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution_summary: str = Field(min_length=3, max_length=5000)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("resolution_summary")
    @classmethod
    def clean_summary(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("resolution_summary must be at least 3 characters.")
        return cleaned


class SupportTicketReopenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("reason must be at least 3 characters.")
        return cleaned


class SupportTicketCloseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)


class SupportTicketResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    ticket_number: str
    subject: str
    description: str | None
    category: str
    priority: str
    status: str
    channel: str | None
    assigned_to_user_id: uuid.UUID | None
    created_by_user_id: uuid.UUID | None
    source_system_id: uuid.UUID | None
    source_record_id: str | None
    provenance_json: dict[str, Any]
    version: int
    opened_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None
    resolution_summary: str | None
    created_at: datetime
    updated_at: datetime


class PaginatedSupportTicketsResponse(BaseModel):
    items: list[SupportTicketResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class SupportTicketEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    support_ticket_id: uuid.UUID
    actor_user_id: uuid.UUID | None
    event_type: str
    previous_value_json: dict[str, Any] | None
    new_value_json: dict[str, Any] | None
    metadata_json: dict[str, Any]
    created_at: datetime


class PaginatedSupportTicketEventsResponse(BaseModel):
    items: list[SupportTicketEventResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

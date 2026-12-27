"""Strict Pydantic v2 schemas for Phase 8 Stage 3 interactions, follow-ups, and feedback/NPS."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

InteractionTypeStr = Literal[
    "call",
    "email",
    "meeting",
    "website_activity",
    "app_activity",
    "sales_interaction",
    "support_interaction",
    "note",
    "feedback",
]
VisibilityStr = Literal["workspace", "internal_note"]
DirectionStr = Literal["inbound", "outbound", "internal"]
FollowupStatusStr = Literal["pending", "in_progress", "completed", "cancelled"]
FollowupPriorityStr = Literal["low", "medium", "high", "urgent"]
FeedbackTypeStr = Literal["nps", "csat", "ces", "survey", "review", "general"]
RatingScaleStr = Literal["0-10", "1-5", "1-7", "1-10"]
NpsCategoryStr = Literal["detractor", "passive", "promoter"]

SCALE_BOUNDS: dict[str, tuple[Decimal, Decimal]] = {
    "0-10": (Decimal("0"), Decimal("10")),
    "1-5": (Decimal("1"), Decimal("5")),
    "1-7": (Decimal("1"), Decimal("7")),
    "1-10": (Decimal("1"), Decimal("10")),
}


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware (UTC).")
    return dt.astimezone(UTC)


def classify_nps_score(score: Decimal) -> NpsCategoryStr:
    """Classify integer/exact NPS score 0..10: 0-6 detractor, 7-8 passive, 9-10 promoter."""
    if score < Decimal("0") or score > Decimal("10"):
        raise ValueError("NPS score must be between 0 and 10.")
    if score != score.to_integral_value():
        raise ValueError("NPS score must be a whole number from 0 to 10.")
    int_score = int(score)
    if int_score <= 6:
        return "detractor"
    if int_score <= 8:
        return "passive"
    return "promoter"


# ---- Interactions ----


class InteractionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID
    interaction_type: InteractionTypeStr
    channel: str | None = Field(default=None, max_length=32)
    subject: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=10000)
    visibility: VisibilityStr = "workspace"
    direction: DirectionStr | None = None
    occurred_at: datetime
    owner_user_id: uuid.UUID | None = None
    support_ticket_id: uuid.UUID | None = None
    provenance_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("occurred_at")
    @classmethod
    def check_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @field_validator("channel", "subject")
    @classmethod
    def strip_opt(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class InteractionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: str | None = Field(default=None, max_length=32)
    subject: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=10000)
    visibility: VisibilityStr | None = None
    direction: DirectionStr | None = None
    occurred_at: datetime | None = None
    owner_user_id: uuid.UUID | None = None
    support_ticket_id: uuid.UUID | None = None

    @field_validator("occurred_at")
    @classmethod
    def check_utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class InteractionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    interaction_type: str
    channel: str | None
    subject: str | None
    description: str | None
    visibility: str
    direction: str | None
    occurred_at: datetime
    created_by_user_id: uuid.UUID | None
    owner_user_id: uuid.UUID | None
    source_system_id: uuid.UUID | None
    source_record_id: str | None
    support_ticket_id: uuid.UUID | None = None
    provenance_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class PaginatedInteractionsResponse(BaseModel):
    items: list[InteractionResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ---- Follow-ups ----


class FollowupCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID
    interaction_id: uuid.UUID | None = None
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    due_at: datetime
    assigned_to_user_id: uuid.UUID | None = None
    priority: FollowupPriorityStr = "medium"

    @field_validator("due_at")
    @classmethod
    def check_due_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("title must be at least 2 characters.")
        return cleaned


class FollowupUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    due_at: datetime | None = None
    assigned_to_user_id: uuid.UUID | None = None
    status: FollowupStatusStr | None = None
    priority: FollowupPriorityStr | None = None

    @field_validator("due_at")
    @classmethod
    def check_due_utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class FollowupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    interaction_id: uuid.UUID | None
    title: str
    description: str | None
    due_at: datetime
    assigned_to_user_id: uuid.UUID | None
    created_by_user_id: uuid.UUID | None
    status: str
    priority: str
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PaginatedFollowupsResponse(BaseModel):
    items: list[FollowupResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ---- Feedback & NPS ----


class FeedbackCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID
    interaction_id: uuid.UUID | None = None
    feedback_type: FeedbackTypeStr
    rating_scale: RatingScaleStr | None = None
    score: Decimal | None = None
    feedback_text: str | None = Field(default=None, max_length=10000)
    feedback_source: str = Field(default="manual", min_length=1, max_length=40)
    collected_at: datetime
    provenance_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("collected_at")
    @classmethod
    def check_collected_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @field_validator("feedback_source")
    @classmethod
    def clean_source(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("feedback_source cannot be blank.")
        return cleaned

    @model_validator(mode="after")
    def validate_score_and_scale(self) -> FeedbackCreateRequest:
        if self.score is not None and not self.score.is_finite():
            raise ValueError("score must be a finite numeric value.")
        if self.feedback_type == "nps":
            if self.rating_scale is None:
                self.rating_scale = "0-10"
            elif self.rating_scale != "0-10":
                raise ValueError("NPS feedback requires rating_scale='0-10'.")
            if self.score is not None:
                classify_nps_score(self.score)
            return self
        if self.score is not None:
            if self.rating_scale is None:
                raise ValueError("rating_scale is required when score is provided.")
            lo, hi = SCALE_BOUNDS[self.rating_scale]
            if self.score < lo or self.score > hi:
                raise ValueError(
                    f"score ({self.score}) is out of range for rating_scale '{self.rating_scale}'."
                )
        return self


class FeedbackResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    interaction_id: uuid.UUID | None
    feedback_type: str
    rating_scale: str | None
    score: Decimal | None
    nps_category: str | None
    feedback_text: str | None
    feedback_source: str
    collected_at: datetime
    created_by_user_id: uuid.UUID | None
    source_system_id: uuid.UUID | None
    source_record_id: str | None
    support_ticket_id: uuid.UUID | None = None
    provenance_json: dict[str, Any]
    created_at: datetime


class PaginatedFeedbackResponse(BaseModel):
    items: list[FeedbackResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class NpsSummaryResponse(BaseModel):
    total_nps_records: int
    scored_nps_count: int
    missing_score_count: int
    promoter_count: int
    passive_count: int
    detractor_count: int
    promoter_pct: Decimal | None
    passive_pct: Decimal | None
    detractor_pct: Decimal | None
    nps_score: Decimal | None
    availability: Literal["available", "insufficient_data"]
    date_from: datetime | None
    date_to: datetime | None
    feedback_source: str | None
    definition: str = "NPS = % Promoters (9-10) - % Detractors (0-6) over scored NPS records."

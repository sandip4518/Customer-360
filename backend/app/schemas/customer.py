"""Pydantic v2 request/response DTOs for unified customers, reviews, and merge/reversal APIs."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MergeStrategy = Literal["verified_priority", "prefer_surviving", "manual_selection"]


class CustomerCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, max_length=200)
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    primary_email: str | None = Field(default=None, max_length=255)
    email_verified: bool = False
    primary_phone: str | None = Field(default=None, max_length=32)
    phone_verified: bool = False
    country_code: str | None = Field(default=None, max_length=2)
    city: str | None = Field(default=None, max_length=100)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class CustomerUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, max_length=200)
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    primary_email: str | None = Field(default=None, max_length=255)
    primary_phone: str | None = Field(default=None, max_length=32)
    country_code: str | None = Field(default=None, max_length=2)
    city: str | None = Field(default=None, max_length=100)
    lifecycle_status: Literal["active", "inactive", "archived"] | None = None
    metadata_json: dict[str, Any] | None = None


class CustomerSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    full_name: str | None
    first_name: str | None
    last_name: str | None
    primary_email: str | None
    primary_phone: str | None
    country_code: str | None
    city: str | None
    lifecycle_status: str
    merged_into_customer_id: uuid.UUID | None
    first_seen_at: datetime
    last_activity_at: datetime | None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class CustomerIdentifierResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    source_system_id: uuid.UUID | None
    ingestion_record_id: uuid.UUID | None
    identifier_type: str
    raw_value: str
    normalized_value: str
    is_verified: bool
    verification_provenance: str | None
    verified_at: datetime | None
    match_method: str
    match_confidence: Decimal
    created_at: datetime
    updated_at: datetime


class CustomerSourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    system_key: str
    name: str
    system_type: str
    is_active: bool


class ProfileOrderSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_system_id: uuid.UUID
    external_order_id: str
    order_status: str
    currency_code: str
    total_amount: Decimal
    ordered_at: datetime


class ProfileTransactionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_system_id: uuid.UUID
    order_id: uuid.UUID | None
    external_transaction_id: str
    transaction_type: str
    status: str
    currency_code: str
    amount: Decimal
    occurred_at: datetime


class ProfileIngestionRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    batch_id: uuid.UUID
    row_number: int
    validation_status: str
    created_at: datetime


class CustomerMergeHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    surviving_customer_id: uuid.UUID
    merged_customer_id: uuid.UUID
    review_id: uuid.UUID | None
    match_method: str
    merge_strategy: str
    actor_user_id: uuid.UUID | None
    reason: str
    snapshot_before_json: dict[str, Any]
    after_snapshot_json: dict[str, Any]
    is_reversed: bool
    reversed_by_user_id: uuid.UUID | None
    reversed_at: datetime | None
    reversal_reason: str | None
    created_at: datetime


class IdentityReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    primary_customer_id: uuid.UUID
    candidate_customer_id: uuid.UUID | None
    candidate_customer_ids_json: list[str]
    source_system_id: uuid.UUID | None
    ingestion_record_id: uuid.UUID | None
    review_type: str
    priority: str
    confidence_score: Decimal
    match_reasons_json: dict[str, Any]
    conflict_details_json: dict[str, Any]
    status: str
    reviewed_by_user_id: uuid.UUID | None
    decision_reason: str | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class IdentityReviewDetailResponse(BaseModel):
    review: IdentityReviewResponse
    candidates: list[dict[str, Any]]


class ReviewApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_reason: str = Field(min_length=3, max_length=1000)
    surviving_customer_id: uuid.UUID | None = None
    merge_strategy: MergeStrategy = "verified_priority"

    @field_validator("decision_reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("decision_reason must be at least 3 characters.")
        return cleaned


class ReviewRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_reason: str = Field(min_length=3, max_length=1000)
    create_new_customer: bool = True

    @field_validator("decision_reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("decision_reason must be at least 3 characters.")
        return cleaned


class ReviewRequestInfoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_reason: str = Field(min_length=3, max_length=1000)

    @field_validator("decision_reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("decision_reason must be at least 3 characters.")
        return cleaned


class ReviewActionResponse(BaseModel):
    review: IdentityReviewResponse
    linked_customer_id: uuid.UUID | None = None
    created_customer_id: uuid.UUID | None = None
    merge_history_id: uuid.UUID | None = None


class CustomerMergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    merged_customer_id: uuid.UUID
    reason: str = Field(min_length=3, max_length=1000)
    merge_strategy: MergeStrategy = "verified_priority"
    field_overrides: dict[str, str | None] | None = None

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("reason must be at least 3 characters.")
        return cleaned


class MergeReverseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("reason must be at least 3 characters.")
        return cleaned


class CustomerOrdersSection(BaseModel):
    total_count: int
    recent: list[ProfileOrderSummary]


class CustomerTransactionsSection(BaseModel):
    total_count: int
    recent: list[ProfileTransactionSummary]


class CustomerDataQualitySummary(BaseModel):
    total_identifiers: int
    verified_identifiers: int
    unverified_identifiers: int
    pending_review_count: int
    unresolved_merge_conflicts: int
    source_count: int


class UnifiedCustomerProfileResponse(BaseModel):
    """Profile strictly grounded in existing DB tables (zero fabricated CX/ML sections)."""

    customer: CustomerSummaryResponse
    identifiers: list[CustomerIdentifierResponse]
    sources: list[CustomerSourceResponse]
    orders: CustomerOrdersSection
    transactions: CustomerTransactionsSection
    ingestion_provenance: list[ProfileIngestionRef]
    identity_reviews: list[IdentityReviewResponse]
    merge_history: list[CustomerMergeHistoryResponse]
    data_quality: CustomerDataQualitySummary


class CustomerHistoryEvent(BaseModel):
    event_type: str
    event_id: str
    occurred_at: datetime
    summary: str
    metadata: dict[str, Any]


class PaginatedCustomersResponse(BaseModel):
    items: list[CustomerSummaryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaginatedIdentifiersResponse(BaseModel):
    items: list[CustomerIdentifierResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaginatedHistoryResponse(BaseModel):
    items: list[CustomerHistoryEvent]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaginatedReviewsResponse(BaseModel):
    items: list[IdentityReviewResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class CustomerAnonymizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("reason must be at least 3 characters.")
        return cleaned


class CustomerAnonymizeResponse(BaseModel):
    customer_id: uuid.UUID
    status: str
    anonymization_token: str
    anonymized_at: datetime
    identifiers_anonymized: int
    preserved_counts: dict[str, int]
    manual_review_counts: dict[str, int]
    notices: list[str]


class CustomerExportResponse(BaseModel):
    export_schema_version: str
    exported_at: datetime
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    customer: dict[str, Any]
    identifiers: list[dict[str, Any]]
    orders: list[dict[str, Any]]
    order_items: list[dict[str, Any]]
    transactions: list[dict[str, Any]]
    interactions: list[dict[str, Any]]
    followups: list[dict[str, Any]]
    customer_feedback: list[dict[str, Any]]
    support_tickets: list[dict[str, Any]]
    support_ticket_events: list[dict[str, Any]]
    segment_memberships: list[dict[str, Any]]
    campaign_audience_memberships: list[dict[str, Any]]
    campaign_events: list[dict[str, Any]]
    predictions: list[dict[str, Any]]
    identity_reviews: list[dict[str, Any]]
    merge_history: list[dict[str, Any]]
    ingestion_records: list[dict[str, Any]]
    record_counts: dict[str, int]
    disclosures: list[str]

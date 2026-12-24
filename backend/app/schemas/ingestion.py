"""Pydantic v2 schemas for source systems, ingestion uploads, batches, validation, and errors."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SourceSystemType = Literal["ecommerce", "crm", "pos", "support", "spreadsheet", "billing", "other"]
DatasetType = Literal[
    "customers",
    "orders",
    "order_items",
    "transactions",
    "support_tickets",
    "interactions",
    "campaign_events",
]

_SYSTEM_KEY_RE = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")


class SourceSystemCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    system_key: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=120)
    system_type: SourceSystemType

    @field_validator("system_key")
    @classmethod
    def validate_key(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _SYSTEM_KEY_RE.match(cleaned):
            raise ValueError(
                "system_key must use lowercase letters, digits, and single underscores."
            )
        return cleaned

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank.")
        return cleaned


class SourceSystemUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=120)
    system_type: SourceSystemType | None = None
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def strip_opt_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank.")
        return cleaned


class SourceSystemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    system_key: str
    name: str
    system_type: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class IngestionBatchResponse(BaseModel):
    """Public batch DTO — intentionally excludes internal `storage_key`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    source_system_id: uuid.UUID
    uploaded_by_user_id: uuid.UUID | None
    dataset_type: str
    original_filename: str
    file_size_bytes: int | None
    file_checksum_sha256: str
    idempotency_key: str | None
    worksheet_name: str | None
    status: str
    retry_count: int
    total_rows: int
    loaded_rows: int
    duplicate_rows: int
    failed_rows: int
    skipped_rows: int
    review_required_rows: int = 0
    error_summary: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_duplicate_upload: bool = False


class ValidationSummaryResponse(BaseModel):
    batch_id: uuid.UUID
    status: str
    dataset_type: str
    quality_summary: dict[str, Any]


class IngestionErrorResponse(BaseModel):
    id: uuid.UUID
    row_number: int
    validation_status: str
    error_code: str | None
    error_message: str | None
    errors: list[dict[str, Any]]
    source_record_id: str | None = None


class IngestionRecordResponse(BaseModel):
    id: uuid.UUID
    batch_id: uuid.UUID
    row_number: int
    record_hash: str
    validation_status: str
    error_code: str | None
    error_message: str | None
    errors: list[dict[str, Any]]
    normalized_payload: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class PaginatedBatchesResponse(BaseModel):
    items: list[IngestionBatchResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaginatedErrorsResponse(BaseModel):
    items: list[IngestionErrorResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaginatedRecordsResponse(BaseModel):
    items: list[IngestionRecordResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

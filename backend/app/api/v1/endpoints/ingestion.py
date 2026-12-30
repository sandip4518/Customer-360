"""Organization-scoped data ingestion API endpoints (`/api/v1/ingestion`)."""

from __future__ import annotations

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ValidationAppError
from app.core.rate_limit import enforce_rate_limit
from app.db.session import get_db
from app.schemas.ingestion import (
    IngestionBatchResponse,
    PaginatedBatchesResponse,
    PaginatedErrorsResponse,
    PaginatedRecordsResponse,
    ValidationSummaryResponse,
)
from app.services.authorization import TenantPrincipal
from app.services.ingestion.ingestion_service import (
    build_storage,
    cancel_batch,
    get_batch,
    get_validation_summary,
    list_batch_errors,
    list_batch_records,
    list_batches,
    retry_batch,
    upload_and_ingest_file,
)

ingestion_router = APIRouter(prefix="/ingestion", tags=["Data Ingestion"])


@ingestion_router.post(
    "/upload",
    response_model=IngestionBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a CSV or XLSX file and execute synchronous chunked ETL",
)
async def post_upload(
    request: Request,
    file: Annotated[UploadFile, File()],
    source_system_id: Annotated[uuid.UUID, Form()],
    dataset_type: Annotated[str, Form()],
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    worksheet_name: Annotated[str | None, Form()] = None,
    column_mapping_json: Annotated[str | None, Form()] = None,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> IngestionBatchResponse:
    enforce_rate_limit(
        request,
        settings=settings,
        policy_name="ingestion_upload",
        identifier=f"{principal.organization_id}:{principal.user_id}",
        limit=settings.RATE_LIMIT_UPLOAD_MAX,
        window_seconds=settings.RATE_LIMIT_UPLOAD_WINDOW_SECONDS,
    )
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    # Bounded read prevents unbounded memory buffering on oversized uploads.
    raw_bytes = await file.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise AppError(
            code="FILE_TOO_LARGE",
            message=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
            status_code=413,
        )

    column_mapping: dict[str, str] | None = None
    if column_mapping_json and column_mapping_json.strip():
        try:
            parsed = json.loads(column_mapping_json)
            if not isinstance(parsed, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()
            ):
                raise ValueError("must be an object mapping strings to strings")
            column_mapping = parsed
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValidationAppError(
                message="column_mapping_json must be a JSON object of string-to-string mappings."
            ) from exc

    storage = build_storage(settings)
    return upload_and_ingest_file(
        db,
        principal=principal,
        source_system_id=source_system_id,
        dataset_type=dataset_type.strip().lower(),
        original_filename=file.filename,
        content_type=file.content_type,
        file_bytes=raw_bytes,
        settings=settings,
        storage=storage,
        worksheet_name=worksheet_name,
        idempotency_key=idempotency_key,
        column_mapping=column_mapping,
    )


@ingestion_router.get(
    "/batches",
    response_model=PaginatedBatchesResponse,
    summary="List ingestion batches for the active organization",
)
def get_batches(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    batch_status: Annotated[str | None, Query(alias="status")] = None,
    source_system_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedBatchesResponse:
    return list_batches(
        db,
        principal=principal,
        status_filter=batch_status,
        source_system_id=source_system_id,
        page=page,
        page_size=page_size,
    )


@ingestion_router.get(
    "/batches/{batch_id}",
    response_model=IngestionBatchResponse,
    summary="Get ingestion batch details",
)
def get_batch_by_id(
    batch_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> IngestionBatchResponse:
    return IngestionBatchResponse.model_validate(
        get_batch(db, principal=principal, batch_id=batch_id)
    )


@ingestion_router.post(
    "/batches/{batch_id}/retry",
    response_model=IngestionBatchResponse,
    summary="Safely retry a failed or partially-failed batch",
)
def post_retry_batch(
    request: Request,
    batch_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> IngestionBatchResponse:
    enforce_rate_limit(
        request,
        settings=settings,
        policy_name="ingestion_retry",
        identifier=f"{principal.organization_id}:{principal.user_id}",
        limit=settings.RATE_LIMIT_UPLOAD_MAX,
        window_seconds=settings.RATE_LIMIT_UPLOAD_WINDOW_SECONDS,
    )
    storage = build_storage(settings)
    return retry_batch(
        db, principal=principal, batch_id=batch_id, settings=settings, storage=storage
    )


@ingestion_router.post(
    "/batches/{batch_id}/cancel",
    response_model=IngestionBatchResponse,
    summary="Cancel a non-terminal ingestion batch",
)
def post_cancel_batch(
    batch_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> IngestionBatchResponse:
    return cancel_batch(db, principal=principal, batch_id=batch_id)


@ingestion_router.get(
    "/batches/{batch_id}/validation-summary",
    response_model=ValidationSummaryResponse,
    summary="Get data-quality & validation summary for an ingestion batch",
)
def get_batch_validation_summary(
    batch_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> ValidationSummaryResponse:
    return get_validation_summary(db, principal=principal, batch_id=batch_id)


@ingestion_router.get(
    "/batches/{batch_id}/errors",
    response_model=PaginatedErrorsResponse,
    summary="List validation errors and duplicates for an ingestion batch",
)
def get_batch_errors(
    batch_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> PaginatedErrorsResponse:
    return list_batch_errors(
        db, principal=principal, batch_id=batch_id, page=page, page_size=page_size
    )


@ingestion_router.get(
    "/batches/{batch_id}/records",
    response_model=PaginatedRecordsResponse,
    summary="List processed staging records for an ingestion batch",
)
def get_batch_records(
    batch_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    validation_status: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> PaginatedRecordsResponse:
    return list_batch_records(
        db,
        principal=principal,
        batch_id=batch_id,
        validation_status=validation_status,
        page=page,
        page_size=page_size,
    )

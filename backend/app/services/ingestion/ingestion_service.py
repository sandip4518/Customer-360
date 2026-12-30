"""Ingestion orchestration service: secure upload, chunked ETL, idempotency, retry & cancel."""

from __future__ import annotations

import logging
import math
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from c360_data_engine.ingestion.file_inspector import (
    FileFormat,
    FileInspectionError,
    inspect_file,
)
from c360_data_engine.ingestion.file_parser import (
    FileParseError,
    extract_headers,
    iter_file_chunks,
)
from c360_data_engine.quality.summary import QualitySummaryBuilder
from c360_data_engine.transformation.transformation import (
    compute_record_hash,
    transform_record,
)
from c360_data_engine.validation.schema_registry import get_dataset_schema
from c360_data_engine.validation.validation_engine import (
    validate_and_normalize_row,
    validate_headers,
)
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    ConflictError,
    ResourceNotFoundError,
    ValidationAppError,
)
from app.core.permissions import Permission
from app.db.tenant import set_security_context
from app.models.ingestion import IngestionBatch, IngestionRecord, SourceSystem
from app.schemas.ingestion import (
    IngestionBatchResponse,
    IngestionErrorResponse,
    IngestionRecordResponse,
    PaginatedBatchesResponse,
    PaginatedErrorsResponse,
    PaginatedRecordsResponse,
    ValidationSummaryResponse,
)
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.identity_resolution.match_evaluator import ResolutionOutcome
from app.services.identity_resolution.normalizers import IncomingCustomerData
from app.services.identity_resolution.resolution_service import resolve_customer_record
from app.services.ingestion.campaign_event_loader import load_campaign_event_records
from app.services.ingestion.idempotency import (
    compute_file_checksum_sha256,
    fetch_existing_loaded_hashes,
    find_existing_batch_by_checksum,
    find_existing_batch_by_idempotency_key,
)
from app.services.ingestion.ingestion_status import BatchStatus, assert_valid_transition
from app.services.ingestion.interaction_loader import load_interaction_records
from app.services.ingestion.storage import FileStorage, LocalPrivateStorage, StorageError
from app.services.ingestion.support_ticket_loader import load_support_ticket_records

logger = logging.getLogger(__name__)


def build_storage(settings: Settings) -> LocalPrivateStorage:
    """Resolve private local upload directory relative to backend root if not absolute."""
    raw = Path(settings.INGESTION_STORAGE_DIR)
    if not raw.is_absolute():
        backend_root = Path(__file__).resolve().parents[3]
        raw = backend_root / raw
    return LocalPrivateStorage(raw)


def _batch_to_response(
    batch: IngestionBatch, *, is_duplicate_upload: bool = False
) -> IngestionBatchResponse:
    dto = IngestionBatchResponse.model_validate(batch)
    dto.is_duplicate_upload = is_duplicate_upload
    return dto


def _require_active_source(
    session: Session, *, org_id: uuid.UUID, source_system_id: uuid.UUID
) -> SourceSystem:
    src = session.execute(
        select(SourceSystem).where(
            SourceSystem.id == source_system_id,
            SourceSystem.organization_id == org_id,
        )
    ).scalar_one_or_none()
    if src is None:
        raise ResourceNotFoundError("Source system not found.")
    if not src.is_active:
        raise ConflictError(
            message="Inactive source systems cannot accept new ingestion batches.",
            code="SOURCE_SYSTEM_INACTIVE",
        )
    return src


def _execute_etl_pipeline(
    session: Session,
    *,
    principal: TenantPrincipal,
    batch_id: uuid.UUID,
    file_path: Path,
    file_format: FileFormat,
    encoding: str | None,
    worksheet_name: str | None,
    dataset_type: str,
    source_system_id: uuid.UUID,
    settings: Settings,
    column_mapping: dict[str, str] | None = None,
    is_retry: bool = False,
) -> IngestionBatch:
    """Run Extract → Validate → Normalize → Transform → Load (chunked) → Reconcile."""
    org_id = principal.organization_id
    schema = get_dataset_schema(dataset_type)
    summary = QualitySummaryBuilder()
    t_start = time.perf_counter()

    # Transition to VALIDATING under row lock.
    set_security_context(session, user_id=principal.user_id, org_id=org_id)
    batch = session.execute(
        select(IngestionBatch).where(IngestionBatch.id == batch_id).with_for_update()
    ).scalar_one()
    assert_valid_transition(batch.status, BatchStatus.VALIDATING)
    batch.status = BatchStatus.VALIDATING
    batch.started_at = datetime.now(tz=UTC)
    if is_retry:
        batch.retry_count += 1
        batch.error_summary = None
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="ingestion.validation_started",
        resource_type="ingestion_batch",
        resource_id=batch.id,
        metadata={"dataset_type": dataset_type, "is_retry": is_retry},
    )
    session.commit()

    # Header extraction & validation (file-level).
    t_val_start = time.perf_counter()
    try:
        raw_headers = extract_headers(
            file_path,
            file_format=file_format,
            encoding=encoding,
            worksheet_name=worksheet_name,
        )
        header_res = validate_headers(raw_headers, schema, column_mapping=column_mapping)
    except FileParseError as exc:
        summary.file_errors.append({"code": exc.code, "field": None, "message": exc.message})
        summary.validation_duration_ms = (time.perf_counter() - t_val_start) * 1000
        return _finalize_failed_batch(
            session,
            principal=principal,
            batch_id=batch_id,
            summary=summary,
            error_summary=exc.message,
        )

    summary.unexpected_columns = header_res.unexpected_columns
    summary.validation_duration_ms = (time.perf_counter() - t_val_start) * 1000

    if not header_res.is_valid:
        summary.file_errors = [e.to_dict() for e in header_res.errors]
        return _finalize_failed_batch(
            session,
            principal=principal,
            batch_id=batch_id,
            summary=summary,
            error_summary="; ".join(e.message for e in header_res.errors),
        )

    # Transition to PROCESSING.
    set_security_context(session, user_id=principal.user_id, org_id=org_id)
    batch = session.execute(
        select(IngestionBatch).where(IngestionBatch.id == batch_id).with_for_update()
    ).scalar_one()
    assert_valid_transition(batch.status, BatchStatus.PROCESSING)
    batch.status = BatchStatus.PROCESSING
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="ingestion.processing_started",
        resource_type="ingestion_batch",
        resource_id=batch.id,
        metadata={"unexpected_columns": list(header_res.unexpected_columns)},
    )
    session.commit()

    # Load already-persisted row numbers on retry so loaded/reviewed rows are never re-inserted.
    seen_hashes: set[str] = set()
    already_loaded_rows: set[int] = set()
    id_res_stats: dict[str, int] = {
        "new_customers_created": 0,
        "matched_existing_customers": 0,
        "review_required": 0,
        "rejected_invalid": 0,
    }
    interaction_load_stats: dict[str, int] = {
        "interactions_loaded": 0,
        "feedback_linked": 0,
        "duplicates_skipped": 0,
        "failed_rows": 0,
    }
    ticket_load_stats: dict[str, int] = {
        "tickets_loaded": 0,
        "duplicates_skipped": 0,
        "failed_rows": 0,
    }
    campaign_load_stats: dict[str, int] = {
        "events_loaded": 0,
        "duplicates_skipped": 0,
        "conflicts_failed": 0,
        "failed_rows": 0,
    }
    if is_retry:
        set_security_context(session, user_id=principal.user_id, org_id=org_id)
        existing_rows = session.execute(
            select(
                IngestionRecord.row_number,
                IngestionRecord.record_hash,
                IngestionRecord.validation_status,
            ).where(IngestionRecord.batch_id == batch_id)
        ).all()
        for rn, rh, st in existing_rows:
            if st in ("loaded", "needs_review"):
                already_loaded_rows.add(rn)
                seen_hashes.add(rh)
                summary.processed_rows += 1
                summary.valid_rows += 1
                summary.total_rows += 1
            elif st == "duplicate":
                seen_hashes.add(rh)

    # Chunked streaming ETL with bounded per-chunk transactions.
    try:
        chunks = iter_file_chunks(
            file_path,
            file_format=file_format,
            headers=raw_headers,
            chunk_size=settings.INGESTION_CHUNK_SIZE,
            max_rows=settings.MAX_UPLOAD_ROWS,
            encoding=encoding,
            worksheet_name=worksheet_name,
        )
        for chunk in chunks:
            pending_records: list[IngestionRecord] = []
            candidate_valid: list[tuple[int, dict[str, Any], str, dict[str, Any]]] = []
            candidate_hashes: set[str] = set()

            t_cv = time.perf_counter()
            for raw_row in chunk:
                if raw_row.row_number in already_loaded_rows:
                    continue
                summary.total_rows += 1
                row_res = validate_and_normalize_row(
                    row_number=raw_row.row_number,
                    raw_values=raw_row.values,
                    mapped_headers=header_res.mapped_headers,
                    schema=schema,
                )
                if row_res.status == "failed":
                    summary.invalid_rows += 1
                    summary.record_row_errors(row_res.errors)
                    raw_hash = compute_record_hash(schema.dataset_type, None, raw_row.values)
                    err_dicts = [e.to_dict() for e in row_res.errors]
                    first_err = row_res.errors[0]
                    pending_records.append(
                        IngestionRecord(
                            organization_id=org_id,
                            batch_id=batch_id,
                            row_number=raw_row.row_number,
                            record_hash=raw_hash,
                            raw_payload=raw_row.values,
                            normalized_payload=None,
                            validation_status="failed",
                            error_code=first_err.code,
                            error_message="; ".join(e.message for e in row_res.errors),
                            errors_json=err_dicts,
                        )
                    )
                else:
                    rec_hash, normalized_doc = transform_record(
                        normalized_values=row_res.normalized_values,
                        schema=schema,
                        source_row_number=raw_row.row_number,
                    )
                    candidate_valid.append(
                        (raw_row.row_number, raw_row.values, rec_hash, normalized_doc)
                    )
                    candidate_hashes.add(rec_hash)
            summary.validation_duration_ms += (time.perf_counter() - t_cv) * 1000

            # Commit chunk inside its own RLS-bound transaction.
            set_security_context(session, user_id=principal.user_id, org_id=org_id)
            try:
                prior_loaded = (
                    set()
                    if dataset_type == "campaign_events"
                    else fetch_existing_loaded_hashes(
                        session,
                        organization_id=org_id,
                        source_system_id=source_system_id,
                        dataset_type=dataset_type,
                        candidate_hashes=candidate_hashes,
                        exclude_batch_id=batch_id,
                    )
                )
                for row_num, raw_vals, rec_hash, norm_doc in candidate_valid:
                    if dataset_type != "campaign_events" and rec_hash in seen_hashes:
                        summary.duplicate_rows += 1
                        pending_records.append(
                            IngestionRecord(
                                organization_id=org_id,
                                batch_id=batch_id,
                                row_number=row_num,
                                record_hash=rec_hash,
                                raw_payload=raw_vals,
                                normalized_payload=norm_doc,
                                validation_status="duplicate",
                                error_code="DUPLICATE_IN_FILE",
                                error_message="Duplicate source record within the same file.",
                                errors_json=[
                                    {
                                        "code": "DUPLICATE_IN_FILE",
                                        "field": schema.source_id_field,
                                        "message": "Duplicate source record within the same file.",
                                    }
                                ],
                            )
                        )
                    elif rec_hash in prior_loaded:
                        seen_hashes.add(rec_hash)
                        summary.duplicate_rows += 1
                        pending_records.append(
                            IngestionRecord(
                                organization_id=org_id,
                                batch_id=batch_id,
                                row_number=row_num,
                                record_hash=rec_hash,
                                raw_payload=raw_vals,
                                normalized_payload=norm_doc,
                                validation_status="duplicate",
                                error_code="DUPLICATE_PREVIOUS_BATCH",
                                error_message=(
                                    "Source record already loaded in a prior batch for this source."
                                ),
                                errors_json=[
                                    {
                                        "code": "DUPLICATE_PREVIOUS_BATCH",
                                        "field": schema.source_id_field,
                                        "message": (
                                            "Source record already loaded in a prior batch."
                                        ),
                                    }
                                ],
                            )
                        )
                    else:
                        seen_hashes.add(rec_hash)
                        summary.valid_rows += 1
                        summary.processed_rows += 1
                        pending_records.append(
                            IngestionRecord(
                                organization_id=org_id,
                                batch_id=batch_id,
                                row_number=row_num,
                                record_hash=rec_hash,
                                raw_payload=raw_vals,
                                normalized_payload=norm_doc,
                                validation_status="loaded",
                                errors_json=[],
                            )
                        )

                if pending_records:
                    if is_retry:
                        # On retry, replace only non-loaded/non-reviewed records for matching rows.
                        retry_rows = [r.row_number for r in pending_records]
                        existing_non_loaded = (
                            session.execute(
                                select(IngestionRecord).where(
                                    IngestionRecord.batch_id == batch_id,
                                    IngestionRecord.row_number.in_(retry_rows),
                                    IngestionRecord.validation_status.notin_(
                                        ("loaded", "needs_review")
                                    ),
                                )
                            )
                            .scalars()
                            .all()
                        )
                        for old in existing_non_loaded:
                            session.delete(old)
                        session.flush()
                    session.add_all(pending_records)
                    # Phase 4: deterministic identity resolution for valid `customers` rows only.
                    if dataset_type == "customers":
                        session.flush()
                        for rec in pending_records:
                            if rec.validation_status != "loaded" or not isinstance(
                                rec.normalized_payload, dict
                            ):
                                continue
                            attrs = rec.normalized_payload.get("attributes")
                            if not isinstance(attrs, dict):
                                continue
                            # CRITICAL: CSV/XLSX imports are NEVER marked verified automatically.
                            incoming = IncomingCustomerData(
                                external_id=attrs.get("external_id"),
                                source_system_id=str(source_system_id),
                                full_name=attrs.get("full_name"),
                                first_name=attrs.get("first_name"),
                                last_name=attrs.get("last_name"),
                                email=attrs.get("email"),
                                email_verified=False,
                                phone=attrs.get("phone"),
                                phone_verified=False,
                                country_code=attrs.get("country_code"),
                                city=attrs.get("city"),
                                first_seen_at=attrs.get("created_at"),
                            )
                            res = resolve_customer_record(
                                session,
                                organization_id=org_id,
                                data=incoming,
                                source_system_id=source_system_id,
                                ingestion_record_id=rec.id,
                                check_existing_review=is_retry,
                            )
                            outcome = res.decision.outcome
                            if outcome == ResolutionOutcome.NEW_CUSTOMER_CREATED:
                                rec.resolved_entity_type = "customer"
                                rec.resolved_entity_id = res.customer_id
                                id_res_stats["new_customers_created"] += 1
                            elif outcome == ResolutionOutcome.MATCHED_EXISTING_CUSTOMER:
                                rec.resolved_entity_type = "customer"
                                rec.resolved_entity_id = res.customer_id
                                id_res_stats["matched_existing_customers"] += 1
                            elif outcome == ResolutionOutcome.REVIEW_REQUIRED:
                                rec.validation_status = "needs_review"
                                rec.resolved_entity_type = "identity_match_review"
                                rec.resolved_entity_id = res.review_id
                                rec.error_code = res.decision.review_type
                                rec.error_message = str(
                                    res.decision.reasons.get(
                                        "summary", "Manual identity review required."
                                    )
                                )
                                id_res_stats["review_required"] += 1
                            else:
                                rec.validation_status = "failed"
                                rec.error_code = res.error_code
                                rec.error_message = res.error_message
                                id_res_stats["rejected_invalid"] += 1
                    elif dataset_type == "interactions":
                        int_stats = load_interaction_records(
                            session,
                            organization_id=org_id,
                            source_system_id=source_system_id,
                            batch_id=batch_id,
                            actor_user_id=principal.user_id,
                            pending_records=pending_records,
                        )
                        for k, v in int_stats.items():
                            interaction_load_stats[k] += v
                    elif dataset_type == "support_tickets":
                        tkt_stats = load_support_ticket_records(
                            session,
                            organization_id=org_id,
                            source_system_id=source_system_id,
                            batch_id=batch_id,
                            actor_user_id=principal.user_id,
                            pending_records=pending_records,
                        )
                        for k, v in tkt_stats.items():
                            ticket_load_stats[k] += v
                    elif dataset_type == "campaign_events":
                        cmp_stats = load_campaign_event_records(
                            session,
                            organization_id=org_id,
                            source_system_id=source_system_id,
                            batch_id=batch_id,
                            actor_user_id=principal.user_id,
                            pending_records=pending_records,
                        )
                        for k, v in cmp_stats.items():
                            campaign_load_stats[k] += v
                session.commit()
            except SQLAlchemyError as exc:
                session.rollback()
                summary.persistence_errors += 1
                logger.warning(
                    "Ingestion chunk persistence failed",
                    extra={"batch_id": str(batch_id), "error_type": type(exc).__name__},
                )
                return _finalize_failed_batch(
                    session,
                    principal=principal,
                    batch_id=batch_id,
                    summary=summary,
                    error_summary="Database error occurred while persisting a chunk.",
                )
    except FileParseError as exc:
        summary.file_errors.append({"code": exc.code, "field": None, "message": exc.message})
        return _finalize_failed_batch(
            session,
            principal=principal,
            batch_id=batch_id,
            summary=summary,
            error_summary=exc.message,
        )

    # Reconcile final batch counters & status from database state.
    summary.processing_duration_ms = (time.perf_counter() - t_start) * 1000
    set_security_context(session, user_id=principal.user_id, org_id=org_id)
    batch = session.execute(
        select(IngestionBatch).where(IngestionBatch.id == batch_id).with_for_update()
    ).scalar_one()

    status_counts: dict[str, int] = {
        str(status_val): int(cnt)
        for status_val, cnt in session.execute(
            select(IngestionRecord.validation_status, func.count(IngestionRecord.id))
            .where(IngestionRecord.batch_id == batch_id)
            .group_by(IngestionRecord.validation_status)
        ).all()
    }
    loaded_cnt = status_counts.get("loaded", 0)
    review_cnt = status_counts.get("needs_review", 0)
    dup_cnt = status_counts.get("duplicate", 0)
    failed_cnt = status_counts.get("failed", 0)
    skipped_cnt = status_counts.get("skipped", 0)
    total_cnt = loaded_cnt + review_cnt + dup_cnt + failed_cnt + skipped_cnt

    if total_cnt == 0:
        summary.file_errors.append(
            {"code": "EMPTY_DATASET", "field": None, "message": "File contained zero data rows."}
        )
        return _finalize_failed_batch(
            session,
            principal=principal,
            batch_id=batch_id,
            summary=summary,
            error_summary="File contained zero data rows.",
        )

    final_status = BatchStatus.COMPLETED_WITH_ERRORS if failed_cnt > 0 else BatchStatus.COMPLETED
    assert_valid_transition(batch.status, final_status)
    batch.status = final_status.value
    batch.total_rows = total_cnt
    batch.loaded_rows = loaded_cnt
    batch.review_required_rows = review_cnt
    batch.duplicate_rows = dup_cnt
    batch.failed_rows = failed_cnt
    batch.skipped_rows = skipped_cnt
    batch.completed_at = datetime.now(tz=UTC)
    summary.total_rows = total_cnt
    summary.processed_rows = loaded_cnt
    summary.duplicate_rows = dup_cnt
    summary.invalid_rows = failed_cnt
    summary.skipped_rows = skipped_cnt
    quality_payload = summary.to_dict()
    if dataset_type == "customers":
        quality_payload["identity_resolution"] = id_res_stats
    elif dataset_type == "interactions":
        quality_payload["interaction_ingestion"] = interaction_load_stats
    elif dataset_type == "support_tickets":
        quality_payload["support_ticket_ingestion"] = ticket_load_stats
    elif dataset_type == "campaign_events":
        quality_payload["campaign_event_ingestion"] = campaign_load_stats
    batch.quality_summary_json = quality_payload
    batch.error_summary = f"{failed_cnt} row(s) failed validation." if failed_cnt > 0 else None

    event_action = (
        "ingestion.completed_with_errors"
        if final_status == BatchStatus.COMPLETED_WITH_ERRORS
        else "ingestion.completed"
    )
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action=event_action,
        resource_type="ingestion_batch",
        resource_id=batch.id,
        metadata={
            "total_rows": total_cnt,
            "loaded_rows": loaded_cnt,
            "duplicate_rows": dup_cnt,
            "failed_rows": failed_cnt,
        },
    )
    session.flush()
    session.refresh(batch)
    session.commit()
    return batch


def _finalize_failed_batch(
    session: Session,
    *,
    principal: TenantPrincipal,
    batch_id: uuid.UUID,
    summary: QualitySummaryBuilder,
    error_summary: str,
) -> IngestionBatch:
    set_security_context(session, user_id=principal.user_id, org_id=principal.organization_id)
    batch = session.execute(
        select(IngestionBatch).where(IngestionBatch.id == batch_id).with_for_update()
    ).scalar_one()
    batch.status = BatchStatus.FAILED.value
    batch.error_summary = error_summary
    batch.completed_at = datetime.now(tz=UTC)

    status_counts: dict[str, int] = {
        str(status_val): int(cnt)
        for status_val, cnt in session.execute(
            select(IngestionRecord.validation_status, func.count(IngestionRecord.id))
            .where(IngestionRecord.batch_id == batch_id)
            .group_by(IngestionRecord.validation_status)
        ).all()
    }
    batch.loaded_rows = status_counts.get("loaded", 0)
    batch.review_required_rows = status_counts.get("needs_review", 0)
    batch.duplicate_rows = status_counts.get("duplicate", 0)
    batch.failed_rows = status_counts.get("failed", 0)
    batch.skipped_rows = status_counts.get("skipped", 0)
    batch.total_rows = (
        batch.loaded_rows
        + batch.review_required_rows
        + batch.duplicate_rows
        + batch.failed_rows
        + batch.skipped_rows
    )
    batch.quality_summary_json = summary.to_dict()

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="ingestion.failed",
        resource_type="ingestion_batch",
        resource_id=batch.id,
        metadata={"error_code": summary.file_errors[0]["code"] if summary.file_errors else "ERROR"},
    )
    session.flush()
    session.refresh(batch)
    session.commit()
    return batch


def upload_and_ingest_file(
    session: Session,
    *,
    principal: TenantPrincipal,
    source_system_id: uuid.UUID,
    dataset_type: str,
    original_filename: str | None,
    content_type: str | None,
    file_bytes: bytes,
    settings: Settings,
    storage: FileStorage,
    worksheet_name: str | None = None,
    idempotency_key: str | None = None,
    column_mapping: dict[str, str] | None = None,
) -> IngestionBatchResponse:
    """Validate upload, persist privately, enforce idempotency, and execute chunked ETL."""
    require_permission(principal, Permission.INGESTION_UPLOAD)
    org_id = principal.organization_id
    _require_active_source(session, org_id=org_id, source_system_id=source_system_id)

    try:
        get_dataset_schema(dataset_type)
    except ValueError as exc:
        raise ValidationAppError(message=str(exc)) from exc
    if dataset_type.strip().lower() == "support_tickets":
        require_permission(principal, Permission.SUPPORT_TICKETS_IMPORT)
    elif dataset_type.strip().lower() == "campaign_events":
        require_permission(principal, Permission.CAMPAIGNS_IMPORT)

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(file_bytes) == 0:
        raise ValidationAppError(message="Uploaded file is empty.")
    if len(file_bytes) > max_bytes:
        raise AppError(
            code="FILE_TOO_LARGE",
            message=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
            status_code=413,
        )

    checksum = compute_file_checksum_sha256(file_bytes)
    clean_idem_key = idempotency_key.strip()[:120] if idempotency_key else None

    # Idempotency check 1: explicit Idempotency-Key.
    if clean_idem_key:
        existing_key_batch = find_existing_batch_by_idempotency_key(
            session, organization_id=org_id, idempotency_key=clean_idem_key
        )
        if existing_key_batch is not None:
            record_audit_event(
                session,
                organization_id=org_id,
                actor_user_id=principal.user_id,
                action="ingestion.duplicate_upload_returned",
                resource_type="ingestion_batch",
                resource_id=existing_key_batch.id,
                metadata={"reason": "idempotency_key"},
            )
            session.commit()
            return _batch_to_response(existing_key_batch, is_duplicate_upload=True)

    # Idempotency check 2: identical checksum + source + dataset type.
    existing_checksum_batch = find_existing_batch_by_checksum(
        session,
        organization_id=org_id,
        source_system_id=source_system_id,
        dataset_type=dataset_type,
        file_checksum_sha256=checksum,
    )
    if existing_checksum_batch is not None:
        record_audit_event(
            session,
            organization_id=org_id,
            actor_user_id=principal.user_id,
            action="ingestion.duplicate_upload_returned",
            resource_type="ingestion_batch",
            resource_id=existing_checksum_batch.id,
            metadata={"reason": "file_checksum"},
        )
        session.commit()
        return _batch_to_response(existing_checksum_batch, is_duplicate_upload=True)

    # Save privately using opaque UUID key (never trusts original filename as path).
    ext = Path(original_filename or "").suffix.lower().lstrip(".")
    if ext not in {"csv", "xlsx"}:
        raise AppError(
            code="UNSUPPORTED_FILE_TYPE",
            message=f"Unsupported file extension '.{ext}' (only .csv and .xlsx are allowed).",
            status_code=415,
        )
    try:
        storage_key = storage.save_stream(organization_id=org_id, extension=ext, data=file_bytes)
    except StorageError as exc:
        raise AppError(code="STORAGE_ERROR", message=str(exc), status_code=500) from exc

    stored_path = storage.resolve_path(storage_key)
    try:
        inspection = inspect_file(
            stored_path,
            original_filename=original_filename,
            content_type=content_type,
            max_file_size_bytes=max_bytes,
            requested_worksheet=worksheet_name,
            max_xlsx_uncompressed_bytes=settings.XLSX_MAX_UNCOMPRESSED_MB * 1024 * 1024,
            max_xlsx_compression_ratio=settings.XLSX_MAX_COMPRESSION_RATIO,
            max_xlsx_entries=settings.XLSX_MAX_ENTRIES,
        )
    except FileInspectionError as exc:
        # Clean up rejected temp/stored file immediately.
        storage.delete(storage_key)
        record_audit_event(
            session,
            organization_id=org_id,
            actor_user_id=principal.user_id,
            action="ingestion.upload_rejected",
            resource_type="source_system",
            resource_id=source_system_id,
            metadata={"reason": exc.code},
        )
        session.commit()
        raise AppError(code=exc.code, message=exc.message, status_code=exc.status_code) from exc

    # Create PENDING batch record.
    batch = IngestionBatch(
        organization_id=org_id,
        source_system_id=source_system_id,
        uploaded_by_user_id=principal.user_id,
        dataset_type=dataset_type,
        original_filename=inspection.sanitized_filename,
        storage_key=storage_key,
        file_size_bytes=inspection.file_size_bytes,
        file_checksum_sha256=checksum,
        idempotency_key=clean_idem_key,
        worksheet_name=inspection.selected_worksheet,
        status=BatchStatus.PENDING.value,
    )
    try:
        session.add(batch)
        session.flush()
        record_audit_event(
            session,
            organization_id=org_id,
            actor_user_id=principal.user_id,
            action="ingestion.batch_created",
            resource_type="ingestion_batch",
            resource_id=batch.id,
            metadata={
                "source_system_id": str(source_system_id),
                "dataset_type": dataset_type,
                "file_format": inspection.file_format,
                "file_size_bytes": inspection.file_size_bytes,
            },
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        storage.delete(storage_key)
        if clean_idem_key:
            existing = find_existing_batch_by_idempotency_key(
                session, organization_id=org_id, idempotency_key=clean_idem_key
            )
            if existing is not None:
                return _batch_to_response(existing, is_duplicate_upload=True)
        raise ConflictError(
            message="Duplicate ingestion batch submission conflicted.",
            code="DUPLICATE_BATCH",
        ) from exc

    completed_batch = _execute_etl_pipeline(
        session,
        principal=principal,
        batch_id=batch.id,
        file_path=stored_path,
        file_format=inspection.file_format,
        encoding=inspection.encoding,
        worksheet_name=inspection.selected_worksheet,
        dataset_type=dataset_type,
        source_system_id=source_system_id,
        settings=settings,
        column_mapping=column_mapping,
        is_retry=False,
    )
    return _batch_to_response(completed_batch, is_duplicate_upload=False)


def retry_batch(
    session: Session,
    *,
    principal: TenantPrincipal,
    batch_id: uuid.UUID,
    settings: Settings,
    storage: FileStorage,
) -> IngestionBatchResponse:
    """Safely retry a failed or partially-failed batch without duplicating loaded rows."""
    require_permission(principal, Permission.INGESTION_RETRY)
    batch = session.execute(
        select(IngestionBatch)
        .where(
            IngestionBatch.id == batch_id,
            IngestionBatch.organization_id == principal.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if batch is None:
        raise ResourceNotFoundError("Ingestion batch not found.")
    if batch.dataset_type == "support_tickets":
        require_permission(principal, Permission.SUPPORT_TICKETS_IMPORT)
    elif batch.dataset_type == "campaign_events":
        require_permission(principal, Permission.CAMPAIGNS_IMPORT)

    assert_valid_transition(batch.status, BatchStatus.VALIDATING)
    _require_active_source(
        session, org_id=principal.organization_id, source_system_id=batch.source_system_id
    )
    if not batch.storage_key:
        raise ConflictError(
            message="Original uploaded file is no longer available for retry.",
            code="FILE_UNAVAILABLE",
        )
    stored_path = storage.resolve_path(batch.storage_key)
    if not stored_path.is_file():
        raise ConflictError(
            message="Original uploaded file is missing from private storage.",
            code="FILE_UNAVAILABLE",
        )

    ext = stored_path.suffix.lower().lstrip(".")
    inspection = inspect_file(
        stored_path,
        original_filename=batch.original_filename,
        content_type=None,
        max_file_size_bytes=settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024,
        requested_worksheet=batch.worksheet_name,
        max_xlsx_uncompressed_bytes=settings.XLSX_MAX_UNCOMPRESSED_MB * 1024 * 1024,
        max_xlsx_compression_ratio=settings.XLSX_MAX_COMPRESSION_RATIO,
        max_xlsx_entries=settings.XLSX_MAX_ENTRIES,
    )
    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="ingestion.retry_initiated",
        resource_type="ingestion_batch",
        resource_id=batch.id,
    )
    session.commit()

    updated = _execute_etl_pipeline(
        session,
        principal=principal,
        batch_id=batch.id,
        file_path=stored_path,
        file_format=inspection.file_format,
        encoding=inspection.encoding,
        worksheet_name=inspection.selected_worksheet,
        dataset_type=batch.dataset_type,
        source_system_id=batch.source_system_id,
        settings=settings,
        is_retry=True,
    )
    _ = ext
    return _batch_to_response(updated, is_duplicate_upload=False)


def cancel_batch(
    session: Session,
    *,
    principal: TenantPrincipal,
    batch_id: uuid.UUID,
) -> IngestionBatchResponse:
    """Cancel a non-terminal batch (pending, validating, or processing) safely."""
    require_permission(principal, Permission.INGESTION_CANCEL)
    batch = session.execute(
        select(IngestionBatch)
        .where(
            IngestionBatch.id == batch_id,
            IngestionBatch.organization_id == principal.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if batch is None:
        raise ResourceNotFoundError("Ingestion batch not found.")

    assert_valid_transition(batch.status, BatchStatus.CANCELLED)
    batch.status = BatchStatus.CANCELLED.value
    batch.completed_at = datetime.now(tz=UTC)
    batch.error_summary = "Cancelled by authorized user."
    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="ingestion.cancelled",
        resource_type="ingestion_batch",
        resource_id=batch.id,
    )
    session.flush()
    session.refresh(batch)
    session.commit()
    return _batch_to_response(batch)


def list_batches(
    session: Session,
    *,
    principal: TenantPrincipal,
    status_filter: str | None = None,
    source_system_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
) -> PaginatedBatchesResponse:
    require_permission(principal, Permission.INGESTION_READ)
    stmt = select(IngestionBatch).where(IngestionBatch.organization_id == principal.organization_id)
    count_stmt = select(func.count(IngestionBatch.id)).where(
        IngestionBatch.organization_id == principal.organization_id
    )
    if status_filter:
        stmt = stmt.where(IngestionBatch.status == status_filter.strip().lower())
        count_stmt = count_stmt.where(IngestionBatch.status == status_filter.strip().lower())
    if source_system_id is not None:
        stmt = stmt.where(IngestionBatch.source_system_id == source_system_id)
        count_stmt = count_stmt.where(IngestionBatch.source_system_id == source_system_id)

    total = int(session.execute(count_stmt).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(IngestionBatch.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return PaginatedBatchesResponse(
        items=[_batch_to_response(b) for b in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 0,
    )


def get_batch(
    session: Session,
    *,
    principal: TenantPrincipal,
    batch_id: uuid.UUID,
) -> IngestionBatch:
    require_permission(principal, Permission.INGESTION_READ)
    batch = session.execute(
        select(IngestionBatch).where(
            IngestionBatch.id == batch_id,
            IngestionBatch.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if batch is None:
        raise ResourceNotFoundError("Ingestion batch not found.")
    return batch


def get_validation_summary(
    session: Session,
    *,
    principal: TenantPrincipal,
    batch_id: uuid.UUID,
) -> ValidationSummaryResponse:
    require_permission(principal, Permission.INGESTION_READ)
    batch = get_batch(session, principal=principal, batch_id=batch_id)
    return ValidationSummaryResponse(
        batch_id=batch.id,
        status=batch.status,
        dataset_type=batch.dataset_type,
        quality_summary=batch.quality_summary_json,
    )


def list_batch_errors(
    session: Session,
    *,
    principal: TenantPrincipal,
    batch_id: uuid.UUID,
    page: int = 1,
    page_size: int = 50,
) -> PaginatedErrorsResponse:
    require_permission(principal, Permission.INGESTION_ERRORS_READ)
    get_batch(session, principal=principal, batch_id=batch_id)
    base_filter = (
        IngestionRecord.batch_id == batch_id,
        IngestionRecord.organization_id == principal.organization_id,
        IngestionRecord.validation_status.in_(("failed", "duplicate")),
    )
    total = int(
        session.execute(select(func.count(IngestionRecord.id)).where(*base_filter)).scalar_one()
    )
    rows = (
        session.execute(
            select(IngestionRecord)
            .where(*base_filter)
            .order_by(IngestionRecord.row_number.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    items = [
        IngestionErrorResponse(
            id=r.id,
            row_number=r.row_number,
            validation_status=r.validation_status,
            error_code=r.error_code,
            error_message=r.error_message,
            errors=r.errors_json or [],
            source_record_id=(
                (r.normalized_payload or {}).get("source_record_id")
                if isinstance(r.normalized_payload, dict)
                else None
            ),
        )
        for r in rows
    ]
    return PaginatedErrorsResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 0,
    )


def list_batch_records(
    session: Session,
    *,
    principal: TenantPrincipal,
    batch_id: uuid.UUID,
    validation_status: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> PaginatedRecordsResponse:
    require_permission(principal, Permission.INGESTION_READ)
    get_batch(session, principal=principal, batch_id=batch_id)
    clauses = [
        IngestionRecord.batch_id == batch_id,
        IngestionRecord.organization_id == principal.organization_id,
    ]
    if validation_status:
        clauses.append(IngestionRecord.validation_status == validation_status.strip().lower())
    total = int(
        session.execute(select(func.count(IngestionRecord.id)).where(*clauses)).scalar_one()
    )
    rows = (
        session.execute(
            select(IngestionRecord)
            .where(*clauses)
            .order_by(IngestionRecord.row_number.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return PaginatedRecordsResponse(
        items=[
            IngestionRecordResponse(
                id=r.id,
                batch_id=r.batch_id,
                row_number=r.row_number,
                record_hash=r.record_hash,
                validation_status=r.validation_status,
                error_code=r.error_code,
                error_message=r.error_message,
                errors=r.errors_json or [],
                normalized_payload=r.normalized_payload,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
            for r in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 0,
    )

"""Batch-level checksum/idempotency-key and source-record duplicate detection helpers."""

from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ingestion import IngestionBatch, IngestionRecord


def compute_file_checksum_sha256(data: bytes) -> str:
    """Return hex SHA-256 digest of uploaded file bytes."""
    return hashlib.sha256(data).hexdigest()


def find_existing_batch_by_idempotency_key(
    session: Session,
    *,
    organization_id: uuid.UUID,
    idempotency_key: str,
) -> IngestionBatch | None:
    return session.execute(
        select(IngestionBatch).where(
            IngestionBatch.organization_id == organization_id,
            IngestionBatch.idempotency_key == idempotency_key,
        )
    ).scalar_one_or_none()


def find_existing_batch_by_checksum(
    session: Session,
    *,
    organization_id: uuid.UUID,
    source_system_id: uuid.UUID,
    dataset_type: str,
    file_checksum_sha256: str,
) -> IngestionBatch | None:
    """Detect identical file already uploaded to the same org + source + dataset type."""
    return session.execute(
        select(IngestionBatch)
        .where(
            IngestionBatch.organization_id == organization_id,
            IngestionBatch.source_system_id == source_system_id,
            IngestionBatch.dataset_type == dataset_type,
            IngestionBatch.file_checksum_sha256 == file_checksum_sha256,
            IngestionBatch.status.in_(("completed", "completed_with_errors", "processing")),
        )
        .order_by(IngestionBatch.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def fetch_existing_loaded_hashes(
    session: Session,
    *,
    organization_id: uuid.UUID,
    source_system_id: uuid.UUID,
    dataset_type: str,
    candidate_hashes: set[str],
    exclude_batch_id: uuid.UUID,
) -> set[str]:
    """Return hashes already persisted as 'loaded' in earlier batches (same org+source+dataset)."""
    if not candidate_hashes:
        return set()
    rows = (
        session.execute(
            select(IngestionRecord.record_hash)
            .join(IngestionBatch, IngestionBatch.id == IngestionRecord.batch_id)
            .where(
                IngestionRecord.organization_id == organization_id,
                IngestionBatch.source_system_id == source_system_id,
                IngestionBatch.dataset_type == dataset_type,
                IngestionRecord.batch_id != exclude_batch_id,
                IngestionRecord.validation_status == "loaded",
                IngestionRecord.record_hash.in_(candidate_hashes),
            )
        )
        .scalars()
        .all()
    )
    return set(rows)

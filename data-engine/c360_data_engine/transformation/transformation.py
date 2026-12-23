"""Standardized payload transformation and deterministic record hashing (no identity merge)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from c360_data_engine.validation.schema_registry import DatasetSchema


def compute_record_hash(
    dataset_type: str,
    source_id: str | None,
    payload: dict[str, Any],
) -> str:
    """Compute a stable SHA-256 hash for duplicate detection within/across batches.

    Uses dataset_type + source record ID when present; falls back to full canonical payload
    hash for invalid rows lacking a valid source ID.
    """
    if source_id:
        basis = json.dumps(
            {"dataset_type": dataset_type, "source_id": source_id},
            sort_keys=True,
            separators=(",", ":"),
        )
    else:
        basis = json.dumps(
            {"dataset_type": dataset_type, "payload": payload},
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def transform_record(
    *,
    normalized_values: dict[str, Any],
    schema: DatasetSchema,
    source_row_number: int,
) -> tuple[str, dict[str, Any]]:
    """Build standardized staging payload and source-record hash without merging customers."""
    source_id_val = normalized_values.get(schema.source_id_field)
    source_id = str(source_id_val) if source_id_val is not None else None
    record_hash = compute_record_hash(schema.dataset_type, source_id, normalized_values)
    payload: dict[str, Any] = {
        "dataset_type": schema.dataset_type,
        "source_record_id": source_id,
        "source_row_number": source_row_number,
        "attributes": dict(normalized_values),
    }
    return record_hash, payload

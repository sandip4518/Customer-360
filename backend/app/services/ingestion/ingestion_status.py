"""Strict state-machine transition rules for ingestion batches."""

from __future__ import annotations

from enum import StrEnum

from app.core.exceptions import ConflictError


class BatchStatus(StrEnum):
    PENDING = "pending"
    VALIDATING = "validating"
    PROCESSING = "processing"
    COMPLETED = "completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    FAILED = "failed"
    CANCELLED = "cancelled"


ALLOWED_TRANSITIONS: dict[BatchStatus, frozenset[BatchStatus]] = {
    BatchStatus.PENDING: frozenset(
        {BatchStatus.VALIDATING, BatchStatus.CANCELLED, BatchStatus.FAILED}
    ),
    BatchStatus.VALIDATING: frozenset(
        {BatchStatus.PROCESSING, BatchStatus.FAILED, BatchStatus.CANCELLED}
    ),
    BatchStatus.PROCESSING: frozenset(
        {
            BatchStatus.COMPLETED,
            BatchStatus.COMPLETED_WITH_ERRORS,
            BatchStatus.FAILED,
            BatchStatus.CANCELLED,
        }
    ),
    BatchStatus.COMPLETED: frozenset(),
    BatchStatus.COMPLETED_WITH_ERRORS: frozenset({BatchStatus.VALIDATING}),  # safe retry
    BatchStatus.FAILED: frozenset({BatchStatus.VALIDATING}),  # safe retry
    BatchStatus.CANCELLED: frozenset(),
}

TERMINAL_OR_RETRYABLE = frozenset(
    {
        BatchStatus.COMPLETED,
        BatchStatus.COMPLETED_WITH_ERRORS,
        BatchStatus.FAILED,
        BatchStatus.CANCELLED,
    }
)


def assert_valid_transition(current: str, target: BatchStatus) -> None:
    """Raise ConflictError if moving from `current` to `target` violates the state machine."""
    try:
        current_enum = BatchStatus(current)
    except ValueError as exc:
        raise ConflictError(
            message=f"Unknown batch status '{current}'.",
            code="INVALID_BATCH_STATE",
        ) from exc
    if target not in ALLOWED_TRANSITIONS[current_enum]:
        raise ConflictError(
            message=f"Cannot transition ingestion batch from '{current}' to '{target.value}'.",
            code="INVALID_STATE_TRANSITION",
        )

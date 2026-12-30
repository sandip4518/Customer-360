"""Append-only audit logging service with automatic secret/PII metadata redaction."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.core.logging import redact_string, request_id_ctx
from app.models.audit import AuditLog

_FORBIDDEN_META_KEYS = (
    "password",
    "passwd",
    "secret",
    "token",
    "authorization",
    "cookie",
    "api_key",
    "hash",
    "dsn",
)
_MAX_AUDIT_DEPTH = 12


def _sanitize_audit_value(key: str, value: Any, _depth: int = 0) -> Any:
    if key and any(part in key.lower() for part in _FORBIDDEN_META_KEYS):
        return "[REDACTED]"
    if _depth >= _MAX_AUDIT_DEPTH:
        return "[TRUNCATED_DEPTH]"
    if isinstance(value, str):
        return redact_string(value)
    if isinstance(value, dict):
        return {str(k): _sanitize_audit_value(str(k), v, _depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_audit_value("", item, _depth + 1) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_audit_value("", item, _depth + 1) for item in value]
    if isinstance(value, (set, frozenset)):
        return [_sanitize_audit_value("", item, _depth + 1) for item in value]
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def sanitize_audit_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Recursively strip sensitive keys and scrub credential patterns from audit metadata."""
    if not metadata:
        return {}
    return {str(k): _sanitize_audit_value(str(k), v, 0) for k, v in metadata.items()}


def record_audit_event(
    session: Session,
    *,
    organization_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: uuid.UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> uuid.UUID:
    """Insert an immutable audit event within the caller's current transaction.

    Uses explicit Core INSERT (no RETURNING clause) so global pre-org events
    (`organization_id IS NULL`) can be written safely while remaining unreadable
    under the strict tenant-scoped `audit_logs_select` RLS policy.
    """
    audit_id = uuid.uuid4()
    session.execute(
        insert(AuditLog).values(
            id=audit_id,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            request_id=request_id_ctx.get(),
            metadata_json=sanitize_audit_metadata(metadata),
            created_at=datetime.now(tz=UTC),
        )
    )
    return audit_id

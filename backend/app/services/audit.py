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
    "hash",
    "dsn",
)


def sanitize_audit_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Strip sensitive keys and scrub credential patterns from audit metadata."""
    if not metadata:
        return {}
    cleaned: dict[str, Any] = {}
    for key, value in metadata.items():
        lowered = key.lower()
        if any(part in lowered for part in _FORBIDDEN_META_KEYS):
            cleaned[key] = "[REDACTED]"
        elif isinstance(value, str):
            cleaned[key] = redact_string(value)
        elif isinstance(value, dict):
            cleaned[key] = sanitize_audit_metadata(value)
        elif isinstance(value, uuid.UUID):
            cleaned[key] = str(value)
        else:
            cleaned[key] = value
    return cleaned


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

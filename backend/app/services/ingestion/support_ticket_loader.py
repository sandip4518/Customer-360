"""Tenant-scoped DB loader for `dataset_type='support_tickets'` inside Phase 3 ingestion.

Enforces:
- Strict source-scoped customer lookup via `customer_identifiers` + `CANONICAL_CUSTOMER_CTE`.
- Explicit status/priority mapping from `data-engine` contracts (`waiting` -> `pending`,
  `normal` -> `medium`); rejects unsupported values cleanly.
- Idempotency on `(organization_id, source_system_id, source_record_id)`.
- Sequential org-scoped `ticket_number` via advisory xact lock (`next_ticket_number`).
- Append-only `imported` event with ingestion provenance so imported tickets are clearly
  distinguishable from user-created tickets.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.analytics.queries.foundation import CANONICAL_CUSTOMER_CTE
from app.models.customer import CustomerIdentifier
from app.models.ingestion import IngestionRecord
from app.models.support_tickets import SupportTicket, SupportTicketEvent
from app.services.support_ticket_service import next_ticket_number

_STATUS_MAP: dict[str, str] = {
    "open": "open",
    "in_progress": "in_progress",
    "waiting": "pending",
    "pending": "pending",
    "resolved": "resolved",
    "closed": "closed",
}

_PRIORITY_MAP: dict[str, str] = {
    "low": "low",
    "normal": "medium",
    "medium": "medium",
    "high": "high",
    "urgent": "urgent",
}


def _parse_utc_dt(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.replace(tzinfo=UTC) if raw.tzinfo is None else raw.astimezone(UTC)
    if isinstance(raw, str):
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return None


def _lookup_canonical_customer_by_external_id(
    session: Session,
    *,
    organization_id: uuid.UUID,
    source_system_id: uuid.UUID,
    external_customer_id: str,
) -> tuple[uuid.UUID | None, str | None]:
    ident = session.execute(
        select(CustomerIdentifier.customer_id).where(
            CustomerIdentifier.organization_id == organization_id,
            CustomerIdentifier.source_system_id == source_system_id,
            CustomerIdentifier.identifier_type == "external_id",
            CustomerIdentifier.normalized_value == external_customer_id.strip(),
        )
    ).scalar_one_or_none()
    if ident is None:
        return None, "CUSTOMER_NOT_FOUND"

    row = (
        session.execute(
            text(
                f"""
                WITH {CANONICAL_CUSTOMER_CTE}
                SELECT canonical_customer_id, is_unresolved_merge, canonical_lifecycle_status
                FROM canonical_map
                WHERE source_customer_id = :cid
                """
            ),
            {"org_id": organization_id, "cid": ident},
        )
        .mappings()
        .first()
    )
    if row is None or row["is_unresolved_merge"]:
        return None, "CUSTOMER_UNRESOLVED_MERGE"
    if str(row["canonical_lifecycle_status"]) == "archived":
        return None, "CUSTOMER_ARCHIVED"
    canon = row["canonical_customer_id"]
    return (canon if isinstance(canon, uuid.UUID) else uuid.UUID(str(canon))), None


def load_support_ticket_records(
    session: Session,
    *,
    organization_id: uuid.UUID,
    source_system_id: uuid.UUID,
    batch_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    pending_records: list[IngestionRecord],
) -> dict[str, int]:
    """Persist validated `support_tickets` staging records inside the caller's chunk tx."""
    stats = {
        "tickets_loaded": 0,
        "duplicates_skipped": 0,
        "failed_rows": 0,
    }
    session.flush()

    for rec in pending_records:
        if rec.validation_status != "loaded" or not isinstance(rec.normalized_payload, dict):
            continue
        attrs = rec.normalized_payload.get("attributes")
        if not isinstance(attrs, dict):
            continue

        ext_ticket_id = str(attrs.get("external_ticket_id") or "").strip()
        ext_cust_id = str(attrs.get("external_customer_id") or "").strip()
        subject = str(attrs.get("subject") or "").strip()[:255]
        raw_status = str(attrs.get("status") or "").strip().lower()
        raw_priority = str(attrs.get("priority") or "medium").strip().lower()
        opened_at = _parse_utc_dt(attrs.get("opened_at"))
        resolved_at = _parse_utc_dt(attrs.get("resolved_at"))

        if not ext_ticket_id or not ext_cust_id or len(subject) < 3 or opened_at is None:
            rec.validation_status = "failed"
            rec.error_code = "INVALID_TICKET_ROW"
            rec.error_message = (
                "Missing external_ticket_id, external_customer_id, valid subject, or opened_at."
            )
            stats["failed_rows"] += 1
            continue

        canonical_status = _STATUS_MAP.get(raw_status)
        if canonical_status is None:
            rec.validation_status = "failed"
            rec.error_code = "INVALID_TICKET_STATUS"
            rec.error_message = f"Unsupported ticket status '{raw_status}'."
            stats["failed_rows"] += 1
            continue

        canonical_priority = _PRIORITY_MAP.get(raw_priority)
        if canonical_priority is None:
            rec.validation_status = "failed"
            rec.error_code = "INVALID_TICKET_PRIORITY"
            rec.error_message = f"Unsupported ticket priority '{raw_priority}'."
            stats["failed_rows"] += 1
            continue

        if attrs.get("resolved_at") is not None and resolved_at is None:
            rec.validation_status = "failed"
            rec.error_code = "INVALID_RESOLVED_AT"
            rec.error_message = "Malformed resolved_at timestamp."
            stats["failed_rows"] += 1
            continue

        if resolved_at is not None and resolved_at < opened_at:
            rec.validation_status = "failed"
            rec.error_code = "RESOLVED_BEFORE_OPENED"
            rec.error_message = "resolved_at cannot precede opened_at."
            stats["failed_rows"] += 1
            continue

        if canonical_status == "resolved" and resolved_at is None:
            rec.validation_status = "failed"
            rec.error_code = "MISSING_RESOLVED_AT"
            rec.error_message = "Imported tickets with status 'resolved' require resolved_at."
            stats["failed_rows"] += 1
            continue

        # Idempotent check on (organization_id, source_system_id, source_record_id).
        existing = session.execute(
            select(SupportTicket.id).where(
                SupportTicket.organization_id == organization_id,
                SupportTicket.source_system_id == source_system_id,
                SupportTicket.source_record_id == ext_ticket_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            rec.validation_status = "duplicate"
            rec.resolved_entity_type = "support_ticket"
            rec.resolved_entity_id = existing
            rec.error_code = "DUPLICATE_EXTERNAL_TICKET"
            rec.error_message = "External support ticket already loaded for this source system."
            stats["duplicates_skipped"] += 1
            continue

        canonical_cid, lookup_err = _lookup_canonical_customer_by_external_id(
            session,
            organization_id=organization_id,
            source_system_id=source_system_id,
            external_customer_id=ext_cust_id,
        )
        if canonical_cid is None:
            rec.validation_status = "failed"
            rec.error_code = lookup_err
            rec.error_message = "Referenced external_customer_id not resolved in this source."
            stats["failed_rows"] += 1
            continue

        closed_at: datetime | None = None
        closed_at_source: str | None = None
        if canonical_status == "closed":
            if resolved_at is not None:
                closed_at = resolved_at
                closed_at_source = "resolved_at"
            else:
                closed_at = opened_at
                closed_at_source = "opened_at_fallback"

        channel = str(attrs.get("channel")).strip().lower()[:32] if attrs.get("channel") else None
        ticket_number = next_ticket_number(session, organization_id=organization_id)
        provenance: dict[str, Any] = {
            "source": "ingestion_upload",
            "batch_id": str(batch_id),
            "ingestion_record_id": str(rec.id),
            "external_ticket_id": ext_ticket_id,
            "raw_status": raw_status,
            "raw_priority": raw_priority,
        }
        if closed_at_source is not None:
            provenance["closed_at_source"] = closed_at_source

        ticket = SupportTicket(
            organization_id=organization_id,
            customer_id=canonical_cid,
            ticket_number=ticket_number,
            subject=subject,
            description=None,
            category="general",
            priority=canonical_priority,
            status=canonical_status,
            channel=channel,
            assigned_to_user_id=None,
            created_by_user_id=actor_user_id,
            source_system_id=source_system_id,
            source_record_id=ext_ticket_id,
            provenance_json=provenance,
            version=1,
            opened_at=opened_at,
            resolved_at=resolved_at,
            closed_at=closed_at,
        )
        session.add(ticket)
        session.flush()

        session.add(
            SupportTicketEvent(
                organization_id=organization_id,
                support_ticket_id=ticket.id,
                actor_user_id=actor_user_id,
                event_type="imported",
                new_value_json={
                    "status": canonical_status,
                    "priority": canonical_priority,
                    "category": "general",
                },
                metadata_json={
                    "source": "ingestion_upload",
                    "batch_id": str(batch_id),
                    "ingestion_record_id": str(rec.id),
                    "ticket_number": ticket_number,
                    "external_ticket_id": ext_ticket_id,
                },
            )
        )
        rec.resolved_entity_type = "support_ticket"
        rec.resolved_entity_id = ticket.id
        stats["tickets_loaded"] += 1

    session.flush()
    return stats

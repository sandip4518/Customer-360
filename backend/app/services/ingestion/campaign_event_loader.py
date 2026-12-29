"""Tenant-scoped DB loader for `dataset_type='campaign_events'` inside Phase 3 ingestion.

Enforces:
- Campaign lookup strictly inside `organization_id` by `campaign_code` OR
  `(source_system_id, source_record_id)`.
- Strict source-scoped customer lookup via `customer_identifiers` + `CANONICAL_CUSTOMER_CTE`.
- Explicit duplicate vs conflict detection on `(organization_id, source_system_id,
  external_event_id)`: identical payload skips as `duplicate` (`DUPLICATE_EXTERNAL_EVENT`),
  differing payload fails the row as `EVENT_ID_CONFLICT` (never silently overwrites).
- Append-only `campaign_events` rows with `source='ingestion_upload'` and `ingestion_batch_id`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.analytics.queries.foundation import CANONICAL_CUSTOMER_CTE
from app.models.campaigns import Campaign, CampaignEvent
from app.models.customer import CustomerIdentifier
from app.models.ingestion import IngestionRecord

_ALLOWED_EVENT_TYPES: frozenset[str] = frozenset(
    {"sent", "delivered", "opened", "clicked", "bounced", "unsubscribed", "converted"}
)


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


def _lookup_campaign_by_external_id(
    session: Session,
    *,
    organization_id: uuid.UUID,
    source_system_id: uuid.UUID,
    external_campaign_id: str,
) -> tuple[Campaign | None, str | None]:
    campaign = session.execute(
        select(Campaign).where(
            Campaign.organization_id == organization_id,
            or_(
                Campaign.campaign_code == external_campaign_id,
                (Campaign.source_system_id == source_system_id)
                & (Campaign.source_record_id == external_campaign_id),
            ),
        )
    ).scalar_one_or_none()
    if campaign is None:
        return None, "CAMPAIGN_NOT_FOUND"
    if campaign.status == "archived":
        return None, "CAMPAIGN_ARCHIVED"
    return campaign, None


def _lookup_canonical_customer(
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


def load_campaign_event_records(
    session: Session,
    *,
    organization_id: uuid.UUID,
    source_system_id: uuid.UUID,
    batch_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    pending_records: list[IngestionRecord],
) -> dict[str, int]:
    """Persist validated `campaign_events` staging records inside the caller's chunk tx."""
    stats = {
        "events_loaded": 0,
        "duplicates_skipped": 0,
        "conflicts_failed": 0,
        "failed_rows": 0,
    }
    session.flush()

    for rec in pending_records:
        if rec.validation_status != "loaded" or not isinstance(rec.normalized_payload, dict):
            continue
        attrs = rec.normalized_payload.get("attributes")
        if not isinstance(attrs, dict):
            continue

        ext_event_id = str(attrs.get("external_event_id") or "").strip()
        ext_camp_id = str(attrs.get("external_campaign_id") or "").strip()
        ext_cust_id = str(attrs.get("external_customer_id") or "").strip()
        event_type = str(attrs.get("event_type") or "").strip().lower()
        occurred_at = _parse_utc_dt(attrs.get("occurred_at"))

        if not ext_event_id or not ext_camp_id or not ext_cust_id or occurred_at is None:
            rec.validation_status = "failed"
            rec.error_code = "INVALID_CAMPAIGN_EVENT_ROW"
            rec.error_message = (
                "Missing external_event_id, external_campaign_id, "
                "external_customer_id, or valid occurred_at."
            )
            stats["failed_rows"] += 1
            continue

        if event_type not in _ALLOWED_EVENT_TYPES:
            rec.validation_status = "failed"
            rec.error_code = "INVALID_EVENT_TYPE"
            rec.error_message = f"Unsupported campaign event_type '{event_type}'."
            stats["failed_rows"] += 1
            continue

        campaign, camp_err = _lookup_campaign_by_external_id(
            session,
            organization_id=organization_id,
            source_system_id=source_system_id,
            external_campaign_id=ext_camp_id,
        )
        if campaign is None:
            rec.validation_status = "failed"
            rec.error_code = camp_err
            rec.error_message = (
                "Referenced campaign is archived."
                if camp_err == "CAMPAIGN_ARCHIVED"
                else "Referenced external_campaign_id not found in this organization/source."
            )
            stats["failed_rows"] += 1
            continue

        canonical_cid, cust_err = _lookup_canonical_customer(
            session,
            organization_id=organization_id,
            source_system_id=source_system_id,
            external_customer_id=ext_cust_id,
        )
        if canonical_cid is None:
            rec.validation_status = "failed"
            rec.error_code = cust_err
            rec.error_message = "Referenced external_customer_id not resolved in this source."
            stats["failed_rows"] += 1
            continue

        existing = session.execute(
            select(CampaignEvent).where(
                CampaignEvent.organization_id == organization_id,
                CampaignEvent.source_system_id == source_system_id,
                CampaignEvent.external_event_id == ext_event_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            same_payload = (
                existing.campaign_id == campaign.id
                and existing.customer_id == canonical_cid
                and existing.event_type == event_type
                and existing.occurred_at == occurred_at
            )
            if same_payload:
                rec.validation_status = "duplicate"
                rec.resolved_entity_type = "campaign_event"
                rec.resolved_entity_id = existing.id
                rec.error_code = "DUPLICATE_EXTERNAL_EVENT"
                rec.error_message = (
                    "External campaign event already loaded with identical attributes."
                )
                stats["duplicates_skipped"] += 1
            else:
                rec.validation_status = "failed"
                rec.error_code = "EVENT_ID_CONFLICT"
                rec.error_message = (
                    "external_event_id already exists in this source with differing attributes."
                )
                stats["conflicts_failed"] += 1
                stats["failed_rows"] += 1
            continue

        event = CampaignEvent(
            organization_id=organization_id,
            campaign_id=campaign.id,
            customer_id=canonical_cid,
            event_type=event_type,
            occurred_at=occurred_at,
            source="ingestion_upload",
            source_system_id=source_system_id,
            external_event_id=ext_event_id,
            ingestion_batch_id=batch_id,
            metadata_json={
                "external_campaign_id": ext_camp_id,
                "ingestion_record_id": str(rec.id),
                "batch_id": str(batch_id),
            },
            created_by_user_id=actor_user_id,
        )
        session.add(event)
        session.flush()
        rec.resolved_entity_type = "campaign_event"
        rec.resolved_entity_id = event.id
        stats["events_loaded"] += 1

    session.flush()
    return stats

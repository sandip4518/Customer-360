"""Tenant-scoped DB loader for `dataset_type='interactions'` inside existing ingestion pipeline.

Enforces:
- Customer lookup strictly via tenant-scoped `customer_identifiers` + `CANONICAL_CUSTOMER_CTE`.
- Explicit allowlisted `interaction_type` mapping (rejects free-form types cleanly).
- Forced `visibility='workspace'` (files can never inject `internal_note` or set `organization_id`).
- Idempotency via `(organization_id, source_system_id, source_record_id)`.
- Atomic linked `customer_feedback` row creation when feedback/NPS/rating columns are present.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.analytics.queries.foundation import CANONICAL_CUSTOMER_CTE
from app.models.customer import CustomerIdentifier
from app.models.experience import CustomerFeedback, Interaction
from app.models.ingestion import IngestionRecord
from app.schemas.experience import SCALE_BOUNDS, classify_nps_score

_INTERACTION_TYPE_MAP: dict[str, tuple[str, str | None]] = {
    "call": ("call", None),
    "email": ("email", None),
    "meeting": ("meeting", None),
    "website_activity": ("website_activity", None),
    "web_event": ("website_activity", None),
    "app_activity": ("app_activity", None),
    "app_event": ("app_activity", None),
    "sales_interaction": ("sales_interaction", None),
    "support_interaction": ("support_interaction", None),
    "note": ("note", None),
    "feedback": ("feedback", "general"),
    "nps": ("feedback", "nps"),
    "csat": ("feedback", "csat"),
    "ces": ("feedback", "ces"),
    "survey": ("feedback", "survey"),
    "review": ("feedback", "review"),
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
        # Also allow fallback match on exact external_id across same org only if unlinked source?
        # No — strict source-system scoping matches Phase 4 deterministic priority 1!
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


def load_interaction_records(
    session: Session,
    *,
    organization_id: uuid.UUID,
    source_system_id: uuid.UUID,
    batch_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    pending_records: list[IngestionRecord],
) -> dict[str, int]:
    """Persist validated `interactions` staging records inside the caller's chunk transaction."""
    stats = {
        "interactions_loaded": 0,
        "feedback_linked": 0,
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

        ext_id = str(attrs.get("external_interaction_id") or "").strip()
        ext_cust_id = str(attrs.get("external_customer_id") or "").strip()
        raw_type = str(attrs.get("interaction_type") or "").strip().lower()
        occurred_at = _parse_utc_dt(attrs.get("occurred_at"))

        if not ext_id or not ext_cust_id or occurred_at is None:
            rec.validation_status = "failed"
            rec.error_code = "INVALID_INTERACTION_ROW"
            rec.error_message = "Missing external_interaction_id, external_customer_id, or date."
            stats["failed_rows"] += 1
            continue

        mapped = _INTERACTION_TYPE_MAP.get(raw_type)
        if mapped is None:
            rec.validation_status = "failed"
            rec.error_code = "INVALID_INTERACTION_TYPE"
            rec.error_message = f"Unsupported interaction_type '{raw_type}'."
            stats["failed_rows"] += 1
            continue
        canonical_type, feedback_type = mapped

        # Idempotent check: skip if external interaction already exists for (org, source, ext_id).
        existing = session.execute(
            select(Interaction.id).where(
                Interaction.organization_id == organization_id,
                Interaction.source_system_id == source_system_id,
                Interaction.source_record_id == ext_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            rec.validation_status = "duplicate"
            rec.resolved_entity_type = "interaction"
            rec.resolved_entity_id = existing
            rec.error_code = "DUPLICATE_EXTERNAL_INTERACTION"
            rec.error_message = "External interaction already loaded for this source system."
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

        # Validate rating/feedback compatibility BEFORE persisting interaction.
        raw_rating = attrs.get("rating_value")
        raw_scale = str(attrs.get("rating_scale")).strip() if attrs.get("rating_scale") else None
        score_dec: Decimal | None = None
        nps_cat: str | None = None
        has_feedback = feedback_type is not None or raw_rating is not None or raw_scale is not None

        if has_feedback:
            if feedback_type is None:
                feedback_type = "general"
            if feedback_type == "nps":
                if raw_scale is None:
                    raw_scale = "0-10"
                elif raw_scale != "0-10":
                    rec.validation_status = "failed"
                    rec.error_code = "INVALID_RATING_SCALE"
                    rec.error_message = "NPS feedback requires rating_scale='0-10'."
                    stats["failed_rows"] += 1
                    continue
            if raw_rating is not None:
                try:
                    score_dec = Decimal(str(raw_rating))
                except (InvalidOperation, ValueError):
                    rec.validation_status = "failed"
                    rec.error_code = "INVALID_RATING_VALUE"
                    rec.error_message = "rating_value must be a finite numeric value."
                    stats["failed_rows"] += 1
                    continue
                if not score_dec.is_finite() or raw_scale not in SCALE_BOUNDS:
                    rec.validation_status = "failed"
                    rec.error_code = "INVALID_RATING_SCALE"
                    rec.error_message = "rating_value requires a valid rating_scale."
                    stats["failed_rows"] += 1
                    continue
                lo, hi = SCALE_BOUNDS[raw_scale]
                if score_dec < lo or score_dec > hi:
                    rec.validation_status = "failed"
                    rec.error_code = "RATING_OUT_OF_RANGE"
                    rec.error_message = f"rating_value {score_dec} out of range for {raw_scale}."
                    stats["failed_rows"] += 1
                    continue
                if feedback_type == "nps":
                    try:
                        nps_cat = classify_nps_score(score_dec)
                    except ValueError as exc:
                        rec.validation_status = "failed"
                        rec.error_code = "INVALID_NPS_SCORE"
                        rec.error_message = str(exc)
                        stats["failed_rows"] += 1
                        continue

        channel = str(attrs.get("channel")).strip().lower()[:32] if attrs.get("channel") else None
        content_text = (
            str(attrs.get("content_text")) if attrs.get("content_text") is not None else None
        )

        # Files are strictly forced to visibility='workspace' (never internal_note).
        interaction = Interaction(
            organization_id=organization_id,
            customer_id=canonical_cid,
            interaction_type=canonical_type,
            channel=channel,
            subject=None,
            description=content_text,
            visibility="workspace",
            direction=None,
            occurred_at=occurred_at,
            created_by_user_id=actor_user_id,
            owner_user_id=actor_user_id,
            source_system_id=source_system_id,
            source_record_id=ext_id,
            provenance_json={
                "source": "ingestion_upload",
                "batch_id": str(batch_id),
                "ingestion_record_id": str(rec.id),
                "raw_interaction_type": raw_type,
            },
        )
        session.add(interaction)
        session.flush()

        if has_feedback and feedback_type is not None:
            fb = CustomerFeedback(
                organization_id=organization_id,
                customer_id=canonical_cid,
                interaction_id=interaction.id,
                feedback_type=feedback_type,
                rating_scale=raw_scale,
                score=score_dec,
                nps_category=nps_cat,
                feedback_text=content_text,
                feedback_source=channel or "ingestion",
                collected_at=occurred_at,
                created_by_user_id=actor_user_id,
                source_system_id=source_system_id,
                source_record_id=ext_id,
                provenance_json={
                    "source": "ingestion_upload",
                    "batch_id": str(batch_id),
                    "ingestion_record_id": str(rec.id),
                },
            )
            session.add(fb)
            stats["feedback_linked"] += 1

        rec.resolved_entity_type = "interaction"
        rec.resolved_entity_id = interaction.id
        stats["interactions_loaded"] += 1

    session.flush()
    return stats

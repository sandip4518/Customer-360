"""Tenant-scoped structured customer feedback and NPS aggregation service."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ResourceNotFoundError, ValidationAppError
from app.core.permissions import Permission
from app.models.experience import CustomerFeedback, Interaction
from app.schemas.experience import (
    FeedbackCreateRequest,
    NpsSummaryResponse,
    classify_nps_score,
)
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.interaction_service import resolve_canonical_customer_or_raise

_TWO_DP = Decimal("0.01")


def create_feedback(
    session: Session,
    *,
    principal: TenantPrincipal,
    payload: FeedbackCreateRequest,
) -> CustomerFeedback:
    require_permission(principal, Permission.FEEDBACK_CREATE)
    org_id = principal.organization_id
    can_internal = principal.has_permission(Permission.INTERACTIONS_READ_INTERNAL)

    canonical_cid = resolve_canonical_customer_or_raise(
        session, organization_id=org_id, customer_id=payload.customer_id
    )
    if payload.interaction_id is not None:
        filters = [
            Interaction.id == payload.interaction_id,
            Interaction.organization_id == org_id,
        ]
        if not can_internal:
            filters.append(Interaction.visibility == "workspace")
        linked = session.execute(select(Interaction).where(*filters)).scalar_one_or_none()
        if linked is None:
            raise ResourceNotFoundError(message="Referenced interaction not found.")

    nps_cat = (
        classify_nps_score(payload.score)
        if payload.feedback_type == "nps" and payload.score is not None
        else None
    )
    item = CustomerFeedback(
        organization_id=org_id,
        customer_id=canonical_cid,
        interaction_id=payload.interaction_id,
        feedback_type=payload.feedback_type,
        rating_scale=payload.rating_scale,
        score=payload.score,
        nps_category=nps_cat,
        feedback_text=payload.feedback_text,
        feedback_source=payload.feedback_source,
        collected_at=payload.collected_at,
        created_by_user_id=principal.user_id,
        provenance_json={"source": "manual_api", **payload.provenance_json},
    )
    session.add(item)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            message="Feedback is already attached to this interaction.",
            code="FEEDBACK_DUPLICATE",
        ) from exc

    # Zero free-text feedback_text in audit_logs.
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="feedback.created",
        resource_type="customer_feedback",
        resource_id=item.id,
        metadata={
            "customer_id": str(canonical_cid),
            "feedback_type": item.feedback_type,
            "nps_category": item.nps_category,
            "feedback_source": item.feedback_source,
        },
    )
    session.flush()
    session.refresh(item)
    session.commit()
    return item


def get_feedback_detail(
    session: Session,
    *,
    principal: TenantPrincipal,
    feedback_id: uuid.UUID,
) -> CustomerFeedback:
    require_permission(principal, Permission.FEEDBACK_READ)
    row = session.execute(
        select(CustomerFeedback).where(
            CustomerFeedback.id == feedback_id,
            CustomerFeedback.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError(message="Feedback record not found.")
    return row


def list_feedback(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID | None = None,
    feedback_type: str | None = None,
    feedback_source: str | None = None,
    nps_category: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.FEEDBACK_READ)
    org_id = principal.organization_id
    if date_from and date_to and date_from > date_to:
        raise ValidationAppError(message="date_from must be less than or equal to date_to.")

    filters = [CustomerFeedback.organization_id == org_id]
    if customer_id is not None:
        canonical_cid = resolve_canonical_customer_or_raise(
            session, organization_id=org_id, customer_id=customer_id
        )
        filters.append(CustomerFeedback.customer_id == canonical_cid)
    if feedback_type:
        filters.append(CustomerFeedback.feedback_type == feedback_type.strip().lower())
    if feedback_source:
        filters.append(CustomerFeedback.feedback_source == feedback_source.strip().lower())
    if nps_category:
        filters.append(CustomerFeedback.nps_category == nps_category.strip().lower())
    if date_from is not None:
        dt_from = date_from.replace(tzinfo=UTC) if date_from.tzinfo is None else date_from
        filters.append(CustomerFeedback.collected_at >= dt_from)
    if date_to is not None:
        dt_to = date_to.replace(tzinfo=UTC) if date_to.tzinfo is None else date_to
        filters.append(CustomerFeedback.collected_at <= dt_to)

    total = int(
        session.execute(
            select(func.count()).select_from(CustomerFeedback).where(*filters)
        ).scalar_one()
    )
    rows = (
        session.execute(
            select(CustomerFeedback)
            .where(*filters)
            .order_by(CustomerFeedback.collected_at.desc(), CustomerFeedback.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return {
        "items": list(rows),
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


def compute_nps_summary(
    session: Session,
    *,
    principal: TenantPrincipal,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    feedback_source: str | None = None,
) -> NpsSummaryResponse:
    """Compute exact currency-independent aggregate NPS = % Promoters - % Detractors."""
    require_permission(principal, Permission.FEEDBACK_READ)
    if date_from and date_to and date_from > date_to:
        raise ValidationAppError(message="date_from must be less than or equal to date_to.")

    dt_from = (
        (date_from.replace(tzinfo=UTC) if date_from.tzinfo is None else date_from.astimezone(UTC))
        if date_from is not None
        else None
    )
    dt_to = (
        (date_to.replace(tzinfo=UTC) if date_to.tzinfo is None else date_to.astimezone(UTC))
        if date_to is not None
        else None
    )
    src = feedback_source.strip().lower() if feedback_source and feedback_source.strip() else None

    filters = [
        CustomerFeedback.organization_id == principal.organization_id,
        CustomerFeedback.feedback_type == "nps",
    ]
    if dt_from is not None:
        filters.append(CustomerFeedback.collected_at >= dt_from)
    if dt_to is not None:
        filters.append(CustomerFeedback.collected_at <= dt_to)
    if src is not None:
        filters.append(CustomerFeedback.feedback_source == src)

    counts = (
        session.execute(
            select(
                func.count(CustomerFeedback.id).label("total"),
                func.count(CustomerFeedback.score).label("scored"),
                func.count().filter(CustomerFeedback.nps_category == "promoter").label("promoters"),
                func.count().filter(CustomerFeedback.nps_category == "passive").label("passives"),
                func.count()
                .filter(CustomerFeedback.nps_category == "detractor")
                .label("detractors"),
            ).where(*filters)
        )
        .mappings()
        .one()
    )

    total = int(counts["total"])
    scored = int(counts["scored"])
    promoters = int(counts["promoters"])
    passives = int(counts["passives"])
    detractors = int(counts["detractors"])

    if scored == 0:
        return NpsSummaryResponse(
            total_nps_records=total,
            scored_nps_count=0,
            missing_score_count=total,
            promoter_count=0,
            passive_count=0,
            detractor_count=0,
            promoter_pct=None,
            passive_pct=None,
            detractor_pct=None,
            nps_score=None,
            availability="insufficient_data",
            date_from=dt_from,
            date_to=dt_to,
            feedback_source=src,
        )

    denom = Decimal(scored)
    p_pct = ((Decimal(promoters) / denom) * Decimal("100")).quantize(_TWO_DP, ROUND_HALF_UP)
    pa_pct = ((Decimal(passives) / denom) * Decimal("100")).quantize(_TWO_DP, ROUND_HALF_UP)
    d_pct = ((Decimal(detractors) / denom) * Decimal("100")).quantize(_TWO_DP, ROUND_HALF_UP)
    nps = (p_pct - d_pct).quantize(_TWO_DP, ROUND_HALF_UP)

    return NpsSummaryResponse(
        total_nps_records=total,
        scored_nps_count=scored,
        missing_score_count=total - scored,
        promoter_count=promoters,
        passive_count=passives,
        detractor_count=detractors,
        promoter_pct=p_pct,
        passive_pct=pa_pct,
        detractor_pct=d_pct,
        nps_score=nps,
        availability="available",
        date_from=dt_from,
        date_to=dt_to,
        feedback_source=src,
    )

"""Manual identity review queue workflow (list, inspect candidates, approve, reject, info)."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ForbiddenError, ResourceNotFoundError
from app.core.permissions import Permission
from app.models.customer import Customer, CustomerIdentifier, IdentityMatchReview
from app.models.ingestion import IngestionRecord
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.identity_resolution.merge_service import merge_customers_in_tx
from app.services.identity_resolution.resolution_service import (
    attach_incoming_snapshot_to_customer,
    create_distinct_customer_from_snapshot,
)

ALLOWED_REVIEW_STATUSES = frozenset(
    {"pending", "approved", "rejected", "needs_more_information", "cancelled"}
)

_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"approved", "rejected", "needs_more_information", "cancelled"}),
    "needs_more_information": frozenset({"approved", "rejected", "cancelled"}),
    "approved": frozenset(),
    "rejected": frozenset(),
    "cancelled": frozenset(),
}


def _assert_transition(current: str, target: str) -> None:
    allowed = _ALLOWED_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise ConflictError(
            message=f"Review status transition '{current}' -> '{target}' is not permitted.",
            code="INVALID_REVIEW_TRANSITION",
        )


def _load_candidate_summary(
    session: Session,
    *,
    organization_id: uuid.UUID,
    customer_id: uuid.UUID,
) -> dict[str, Any] | None:
    customer = session.execute(
        select(Customer).where(
            Customer.id == customer_id,
            Customer.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if customer is None:
        return None
    idents = (
        session.execute(
            select(CustomerIdentifier)
            .where(
                CustomerIdentifier.organization_id == organization_id,
                CustomerIdentifier.customer_id == customer.id,
            )
            .order_by(CustomerIdentifier.identifier_type.asc(), CustomerIdentifier.created_at.asc())
        )
        .scalars()
        .all()
    )
    return {
        "id": str(customer.id),
        "full_name": customer.full_name,
        "primary_email": customer.primary_email,
        "primary_phone": customer.primary_phone,
        "country_code": customer.country_code,
        "city": customer.city,
        "lifecycle_status": customer.lifecycle_status,
        "merged_into_customer_id": str(customer.merged_into_customer_id)
        if customer.merged_into_customer_id
        else None,
        "identifiers": [
            {
                "id": str(i.id),
                "identifier_type": i.identifier_type,
                "raw_value": i.raw_value,
                "normalized_value": i.normalized_value,
                "is_verified": i.is_verified,
                "verification_provenance": i.verification_provenance,
                "source_system_id": str(i.source_system_id) if i.source_system_id else None,
            }
            for i in idents
        ],
    }


def list_reviews(
    session: Session,
    *,
    principal: TenantPrincipal,
    status_filter: str | None = None,
    priority_filter: str | None = None,
    review_type_filter: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.IDENTITY_REVIEWS_READ)
    org_id = principal.organization_id
    clauses = [IdentityMatchReview.organization_id == org_id]
    if status_filter:
        clauses.append(IdentityMatchReview.status == status_filter.strip().lower())
    if priority_filter:
        clauses.append(IdentityMatchReview.priority == priority_filter.strip().lower())
    if review_type_filter:
        clauses.append(IdentityMatchReview.review_type == review_type_filter.strip().lower())

    total = int(
        session.execute(select(func.count(IdentityMatchReview.id)).where(*clauses)).scalar_one()
    )
    rows = (
        session.execute(
            select(IdentityMatchReview)
            .where(*clauses)
            .order_by(IdentityMatchReview.created_at.desc(), IdentityMatchReview.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


def get_review_detail(
    session: Session,
    *,
    principal: TenantPrincipal,
    review_id: uuid.UUID,
) -> dict[str, Any]:
    require_permission(principal, Permission.IDENTITY_REVIEWS_READ)
    org_id = principal.organization_id
    review = session.execute(
        select(IdentityMatchReview).where(
            IdentityMatchReview.id == review_id,
            IdentityMatchReview.organization_id == org_id,
        )
    ).scalar_one_or_none()
    if review is None:
        raise ResourceNotFoundError("Identity review case not found.")

    candidate_ids: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    for raw in [
        review.primary_customer_id,
        review.candidate_customer_id,
        *[uuid.UUID(c) for c in (review.candidate_customer_ids_json or [])],
    ]:
        if raw is not None and raw not in seen:
            seen.add(raw)
            candidate_ids.append(raw)

    candidates = [
        summary
        for cid in candidate_ids
        if (summary := _load_candidate_summary(session, organization_id=org_id, customer_id=cid))
        is not None
    ]
    return {"review": review, "candidates": candidates}


def approve_review(
    session: Session,
    *,
    principal: TenantPrincipal,
    review_id: uuid.UUID,
    decision_reason: str,
    surviving_customer_id: uuid.UUID | None = None,
    merge_strategy: str = "verified_priority",
) -> dict[str, Any]:
    require_permission(principal, Permission.IDENTITY_REVIEWS_APPROVE)
    org_id = principal.organization_id
    review = session.execute(
        select(IdentityMatchReview)
        .where(
            IdentityMatchReview.id == review_id,
            IdentityMatchReview.organization_id == org_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if review is None:
        raise ResourceNotFoundError("Identity review case not found.")
    _assert_transition(review.status, "approved")

    merge_history_id: uuid.UUID | None = None
    linked_customer_id: uuid.UUID | None = None

    if review.candidate_customer_id is not None:
        # Two existing customers: requires explicit CUSTOMERS_MERGE permission too.
        require_permission(principal, Permission.CUSTOMERS_MERGE)
        target_surviving = surviving_customer_id or review.primary_customer_id
        if target_surviving == review.primary_customer_id:
            target_merged = review.candidate_customer_id
        elif target_surviving == review.candidate_customer_id:
            target_merged = review.primary_customer_id
        else:
            raise ConflictError(
                message="surviving_customer_id must be one of the review's candidate customers.",
                code="INVALID_SURVIVING_CUSTOMER",
            )
        merge_hist = merge_customers_in_tx(
            session,
            organization_id=org_id,
            actor_user_id=principal.user_id,
            surviving_customer_id=target_surviving,
            merged_customer_id=target_merged,
            reason=decision_reason,
            merge_strategy=merge_strategy,
            match_method="manual_review",
            review_id=review.id,
        )
        merge_history_id = merge_hist.id
        linked_customer_id = target_surviving
    else:
        # Unmaterialized incoming ingestion record linked to primary_customer_id.
        target_customer_id = surviving_customer_id or review.primary_customer_id
        if target_customer_id != review.primary_customer_id:
            raise ConflictError(
                message="surviving_customer_id must match the review's primary customer.",
                code="INVALID_SURVIVING_CUSTOMER",
            )
        incoming = (review.conflict_details_json or {}).get("incoming_snapshot", {})
        if isinstance(incoming, dict) and incoming:
            attach_incoming_snapshot_to_customer(
                session,
                organization_id=org_id,
                customer_id=target_customer_id,
                source_system_id=review.source_system_id,
                ingestion_record_id=review.ingestion_record_id,
                incoming_snapshot=incoming,
                match_method="manual_review",
            )
        if review.ingestion_record_id is not None:
            ing_rec = session.execute(
                select(IngestionRecord).where(
                    IngestionRecord.id == review.ingestion_record_id,
                    IngestionRecord.organization_id == org_id,
                )
            ).scalar_one_or_none()
            if ing_rec is not None:
                ing_rec.validation_status = "loaded"
                ing_rec.resolved_entity_type = "customer"
                ing_rec.resolved_entity_id = target_customer_id
        linked_customer_id = target_customer_id

    review.status = "approved"
    review.reviewed_by_user_id = principal.user_id
    review.decision_reason = decision_reason.strip()
    review.reviewed_at = datetime.now(tz=UTC)

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="identity_review.approved",
        resource_type="identity_match_review",
        resource_id=review.id,
        metadata={
            "review_type": review.review_type,
            "linked_customer_id": str(linked_customer_id) if linked_customer_id else None,
            "merge_history_id": str(merge_history_id) if merge_history_id else None,
        },
    )
    session.flush()
    session.refresh(review)
    session.commit()
    return {
        "review": review,
        "linked_customer_id": linked_customer_id,
        "merge_history_id": merge_history_id,
    }


def reject_review(
    session: Session,
    *,
    principal: TenantPrincipal,
    review_id: uuid.UUID,
    decision_reason: str,
    create_new_customer: bool = True,
) -> dict[str, Any]:
    require_permission(principal, Permission.IDENTITY_REVIEWS_REJECT)
    org_id = principal.organization_id
    review = session.execute(
        select(IdentityMatchReview)
        .where(
            IdentityMatchReview.id == review_id,
            IdentityMatchReview.organization_id == org_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if review is None:
        raise ResourceNotFoundError("Identity review case not found.")
    _assert_transition(review.status, "rejected")

    created_customer_id: uuid.UUID | None = None
    # When rejecting a match for an unmaterialized incoming staging record, create distinct row.
    if (
        create_new_customer
        and review.candidate_customer_id is None
        and review.ingestion_record_id is not None
    ):
        incoming = (review.conflict_details_json or {}).get("incoming_snapshot", {})
        if isinstance(incoming, dict) and incoming:
            new_cust = create_distinct_customer_from_snapshot(
                session,
                organization_id=org_id,
                source_system_id=review.source_system_id,
                ingestion_record_id=review.ingestion_record_id,
                incoming_snapshot=incoming,
            )
            created_customer_id = new_cust.id
            ing_rec = session.execute(
                select(IngestionRecord).where(
                    IngestionRecord.id == review.ingestion_record_id,
                    IngestionRecord.organization_id == org_id,
                )
            ).scalar_one_or_none()
            if ing_rec is not None:
                ing_rec.validation_status = "loaded"
                ing_rec.resolved_entity_type = "customer"
                ing_rec.resolved_entity_id = new_cust.id

    review.status = "rejected"
    review.reviewed_by_user_id = principal.user_id
    review.decision_reason = decision_reason.strip()
    review.reviewed_at = datetime.now(tz=UTC)

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="identity_review.rejected",
        resource_type="identity_match_review",
        resource_id=review.id,
        metadata={
            "review_type": review.review_type,
            "created_customer_id": str(created_customer_id) if created_customer_id else None,
        },
    )
    session.flush()
    session.refresh(review)
    session.commit()
    return {
        "review": review,
        "created_customer_id": created_customer_id,
    }


def request_more_information(
    session: Session,
    *,
    principal: TenantPrincipal,
    review_id: uuid.UUID,
    decision_reason: str,
) -> IdentityMatchReview:
    if not (
        principal.has_permission(Permission.IDENTITY_REVIEWS_APPROVE)
        or principal.has_permission(Permission.IDENTITY_REVIEWS_REJECT)
    ):
        raise ForbiddenError(
            message="Reviewer permission required to request additional information.",
            code="INSUFFICIENT_PERMISSION",
        )
    org_id = principal.organization_id
    review = session.execute(
        select(IdentityMatchReview)
        .where(
            IdentityMatchReview.id == review_id,
            IdentityMatchReview.organization_id == org_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if review is None:
        raise ResourceNotFoundError("Identity review case not found.")
    _assert_transition(review.status, "needs_more_information")

    review.status = "needs_more_information"
    review.reviewed_by_user_id = principal.user_id
    review.decision_reason = decision_reason.strip()
    review.reviewed_at = datetime.now(tz=UTC)

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="identity_review.needs_more_information",
        resource_type="identity_match_review",
        resource_id=review.id,
        metadata={"review_type": review.review_type},
    )
    session.flush()
    session.refresh(review)
    session.commit()
    return review

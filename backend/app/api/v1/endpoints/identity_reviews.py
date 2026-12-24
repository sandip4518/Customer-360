"""Manual identity review queue API endpoints (`/api/v1/identity-reviews`)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.db.session import get_db
from app.schemas.customer import (
    IdentityReviewDetailResponse,
    IdentityReviewResponse,
    PaginatedReviewsResponse,
    ReviewActionResponse,
    ReviewApproveRequest,
    ReviewRejectRequest,
    ReviewRequestInfoRequest,
)
from app.services.authorization import TenantPrincipal
from app.services.identity_resolution.review_service import (
    approve_review,
    get_review_detail,
    list_reviews,
    reject_review,
    request_more_information,
)

identity_reviews_router = APIRouter(prefix="/identity-reviews", tags=["Identity Reviews"])


@identity_reviews_router.get(
    "",
    response_model=PaginatedReviewsResponse,
    summary="List manual identity review cases for the active organization",
)
def get_identity_reviews(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    review_status: Annotated[str | None, Query(alias="status")] = None,
    priority: Annotated[str | None, Query()] = None,
    review_type: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedReviewsResponse:
    result = list_reviews(
        db,
        principal=principal,
        status_filter=review_status,
        priority_filter=priority,
        review_type_filter=review_type,
        page=page,
        page_size=page_size,
    )
    return PaginatedReviewsResponse(**result)


@identity_reviews_router.get(
    "/{review_id}",
    response_model=IdentityReviewDetailResponse,
    summary="Inspect an identity review case with candidate customer identifier comparison",
)
def get_identity_review(
    review_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> IdentityReviewDetailResponse:
    detail = get_review_detail(db, principal=principal, review_id=review_id)
    return IdentityReviewDetailResponse(**detail)


@identity_reviews_router.post(
    "/{review_id}/approve",
    response_model=ReviewActionResponse,
    summary="Approve a proposed match (merges existing candidates or links incoming record)",
)
def post_approve_review(
    review_id: uuid.UUID,
    payload: ReviewApproveRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> ReviewActionResponse:
    outcome = approve_review(
        db,
        principal=principal,
        review_id=review_id,
        decision_reason=payload.decision_reason,
        surviving_customer_id=payload.surviving_customer_id,
        merge_strategy=payload.merge_strategy,
    )
    return ReviewActionResponse(
        review=IdentityReviewResponse.model_validate(outcome["review"]),
        linked_customer_id=outcome["linked_customer_id"],
        merge_history_id=outcome["merge_history_id"],
    )


@identity_reviews_router.post(
    "/{review_id}/reject",
    response_model=ReviewActionResponse,
    summary="Reject a proposed match (optionally creating a distinct customer for staging record)",
)
def post_reject_review(
    review_id: uuid.UUID,
    payload: ReviewRejectRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> ReviewActionResponse:
    outcome = reject_review(
        db,
        principal=principal,
        review_id=review_id,
        decision_reason=payload.decision_reason,
        create_new_customer=payload.create_new_customer,
    )
    return ReviewActionResponse(
        review=IdentityReviewResponse.model_validate(outcome["review"]),
        created_customer_id=outcome["created_customer_id"],
    )


@identity_reviews_router.post(
    "/{review_id}/request-information",
    response_model=IdentityReviewResponse,
    summary="Flag an identity review case as needing additional verification information",
)
def post_request_info(
    review_id: uuid.UUID,
    payload: ReviewRequestInfoRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> IdentityReviewResponse:
    review = request_more_information(
        db,
        principal=principal,
        review_id=review_id,
        decision_reason=payload.decision_reason,
    )
    return IdentityReviewResponse.model_validate(review)

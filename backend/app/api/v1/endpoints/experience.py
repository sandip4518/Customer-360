"""Tenant-isolated Phase 8 Stage 3 REST endpoints: interactions, follow-ups & feedback/NPS."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.db.session import get_db
from app.schemas.experience import (
    FeedbackCreateRequest,
    FeedbackResponse,
    FollowupCreateRequest,
    FollowupResponse,
    FollowupUpdateRequest,
    InteractionCreateRequest,
    InteractionResponse,
    InteractionUpdateRequest,
    NpsSummaryResponse,
    PaginatedFeedbackResponse,
    PaginatedFollowupsResponse,
    PaginatedInteractionsResponse,
)
from app.services.authorization import TenantPrincipal
from app.services.feedback_service import (
    compute_nps_summary,
    create_feedback,
    get_feedback_detail,
    list_feedback,
)
from app.services.followup_service import (
    create_followup,
    get_followup_detail,
    list_followups,
    update_followup,
)
from app.services.interaction_service import (
    create_interaction,
    get_interaction_detail,
    list_interactions,
    update_interaction,
)

interactions_router = APIRouter(prefix="/interactions", tags=["Interactions"])
customer_interactions_router = APIRouter(prefix="/customers", tags=["Interactions"])
followups_router = APIRouter(prefix="/followups", tags=["Follow-ups"])
feedback_router = APIRouter(prefix="/feedback", tags=["Feedback"])


# ---- Interactions ----


@interactions_router.post(
    "",
    response_model=InteractionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a customer interaction or note (internal_note requires explicit permission)",
)
def post_interaction(
    payload: InteractionCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> InteractionResponse:
    return InteractionResponse.model_validate(
        create_interaction(db, principal=principal, payload=payload)
    )


@interactions_router.get(
    "",
    response_model=PaginatedInteractionsResponse,
    summary="List authorized customer interactions with visibility pushed down to SQL",
)
def get_interactions(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    customer_id: Annotated[uuid.UUID | None, Query()] = None,
    interaction_type: Annotated[str | None, Query()] = None,
    channel: Annotated[str | None, Query(max_length=32)] = None,
    visibility: Annotated[str | None, Query()] = None,
    owner_user_id: Annotated[uuid.UUID | None, Query()] = None,
    support_ticket_id: Annotated[uuid.UUID | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedInteractionsResponse:
    return PaginatedInteractionsResponse(
        **list_interactions(
            db,
            principal=principal,
            customer_id=customer_id,
            interaction_type=interaction_type,
            channel=channel,
            visibility=visibility,
            owner_user_id=owner_user_id,
            support_ticket_id=support_ticket_id,
            date_from=date_from,
            date_to=date_to,
            q=q,
            page=page,
            page_size=page_size,
        )
    )


@interactions_router.get(
    "/{interaction_id}",
    response_model=InteractionResponse,
    summary="Retrieve an authorized interaction (returns 404 for unauthorized internal notes)",
)
def get_interaction(
    interaction_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> InteractionResponse:
    return InteractionResponse.model_validate(
        get_interaction_detail(db, principal=principal, interaction_id=interaction_id)
    )


@interactions_router.patch(
    "/{interaction_id}",
    response_model=InteractionResponse,
    summary="Update an authorized interaction or note",
)
def patch_interaction(
    interaction_id: uuid.UUID,
    payload: InteractionUpdateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> InteractionResponse:
    return InteractionResponse.model_validate(
        update_interaction(db, principal=principal, interaction_id=interaction_id, payload=payload)
    )


@customer_interactions_router.get(
    "/{customer_id}/interactions",
    response_model=PaginatedInteractionsResponse,
    summary="List authorized interactions for a canonical customer",
)
def get_customer_interactions(
    customer_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    interaction_type: Annotated[str | None, Query()] = None,
    channel: Annotated[str | None, Query(max_length=32)] = None,
    visibility: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedInteractionsResponse:
    return PaginatedInteractionsResponse(
        **list_interactions(
            db,
            principal=principal,
            customer_id=customer_id,
            interaction_type=interaction_type,
            channel=channel,
            visibility=visibility,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
        )
    )


# ---- Follow-ups ----


@followups_router.post(
    "",
    response_model=FollowupResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a customer follow-up task",
)
def post_followup(
    payload: FollowupCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> FollowupResponse:
    return create_followup(db, principal=principal, payload=payload)


@followups_router.get(
    "",
    response_model=PaginatedFollowupsResponse,
    summary="List follow-up tasks (supports overdue/upcoming due_state filters)",
)
def get_followups(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    customer_id: Annotated[uuid.UUID | None, Query()] = None,
    assigned_to_user_id: Annotated[uuid.UUID | None, Query()] = None,
    followup_status: Annotated[str | None, Query(alias="status")] = None,
    priority: Annotated[str | None, Query()] = None,
    due_state: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedFollowupsResponse:
    return PaginatedFollowupsResponse(
        **list_followups(
            db,
            principal=principal,
            customer_id=customer_id,
            assigned_to_user_id=assigned_to_user_id,
            status=followup_status,
            priority=priority,
            due_state=due_state,
            page=page,
            page_size=page_size,
        )
    )


@followups_router.get(
    "/{followup_id}",
    response_model=FollowupResponse,
    summary="Retrieve a follow-up task (masks internal-note links for unauthorized callers)",
)
def get_followup(
    followup_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> FollowupResponse:
    return get_followup_detail(db, principal=principal, followup_id=followup_id)


@followups_router.patch(
    "/{followup_id}",
    response_model=FollowupResponse,
    summary="Update, assign, complete, or cancel a follow-up task",
)
def patch_followup(
    followup_id: uuid.UUID,
    payload: FollowupUpdateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> FollowupResponse:
    return update_followup(db, principal=principal, followup_id=followup_id, payload=payload)


# ---- Feedback & NPS ----


@feedback_router.post(
    "",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record structured customer feedback or NPS response",
)
def post_feedback(
    payload: FeedbackCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> FeedbackResponse:
    return FeedbackResponse.model_validate(
        create_feedback(db, principal=principal, payload=payload)
    )


@feedback_router.get(
    "",
    response_model=PaginatedFeedbackResponse,
    summary="List tenant-scoped customer feedback records",
)
def get_feedback_list(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    customer_id: Annotated[uuid.UUID | None, Query()] = None,
    feedback_type: Annotated[str | None, Query()] = None,
    feedback_source: Annotated[str | None, Query(max_length=40)] = None,
    nps_category: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedFeedbackResponse:
    return PaginatedFeedbackResponse(
        **list_feedback(
            db,
            principal=principal,
            customer_id=customer_id,
            feedback_type=feedback_type,
            feedback_source=feedback_source,
            nps_category=nps_category,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
        )
    )


# NOTE: Must be registered BEFORE /{feedback_id} so "nps" is not parsed as UUID.
@feedback_router.get(
    "/nps",
    response_model=NpsSummaryResponse,
    summary="Compute currency-independent aggregate NPS (% Promoters - % Detractors)",
)
def get_nps_summary(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    feedback_source: Annotated[str | None, Query(max_length=40)] = None,
) -> NpsSummaryResponse:
    return compute_nps_summary(
        db,
        principal=principal,
        date_from=date_from,
        date_to=date_to,
        feedback_source=feedback_source,
    )


@feedback_router.get(
    "/{feedback_id}",
    response_model=FeedbackResponse,
    summary="Retrieve a single customer feedback record",
)
def get_feedback(
    feedback_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> FeedbackResponse:
    return FeedbackResponse.model_validate(
        get_feedback_detail(db, principal=principal, feedback_id=feedback_id)
    )

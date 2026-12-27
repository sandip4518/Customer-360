"""Tenant-isolated Phase 8 Stage 4 REST endpoints for Support Ticket Management."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.db.session import get_db
from app.schemas.support_tickets import (
    PaginatedSupportTicketEventsResponse,
    PaginatedSupportTicketsResponse,
    SupportTicketAssignRequest,
    SupportTicketCloseRequest,
    SupportTicketCreateRequest,
    SupportTicketReopenRequest,
    SupportTicketResolveRequest,
    SupportTicketResponse,
    SupportTicketStatusRequest,
    SupportTicketUpdateRequest,
)
from app.services.authorization import TenantPrincipal
from app.services.support_ticket_service import (
    assign_ticket,
    close_ticket,
    create_ticket,
    get_ticket_detail,
    list_ticket_events,
    list_tickets,
    reopen_ticket,
    resolve_ticket,
    transition_ticket_status,
    update_ticket,
)

support_tickets_router = APIRouter(prefix="/support-tickets", tags=["Support Tickets"])
customer_support_tickets_router = APIRouter(prefix="/customers", tags=["Support Tickets"])


@support_tickets_router.post(
    "",
    response_model=SupportTicketResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a customer support ticket with sequential org-scoped ticket number",
)
def post_support_ticket(
    payload: SupportTicketCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SupportTicketResponse:
    return SupportTicketResponse.model_validate(
        create_ticket(db, principal=principal, payload=payload)
    )


@support_tickets_router.get(
    "",
    response_model=PaginatedSupportTicketsResponse,
    summary="List tenant-scoped support tickets with bounded pagination and filters",
)
def get_support_tickets(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    customer_id: Annotated[uuid.UUID | None, Query()] = None,
    ticket_status: Annotated[str | None, Query(alias="status")] = None,
    priority: Annotated[str | None, Query()] = None,
    category: Annotated[str | None, Query()] = None,
    assigned_to_user_id: Annotated[uuid.UUID | None, Query()] = None,
    unassigned_only: Annotated[bool, Query()] = False,
    created_from: Annotated[datetime | None, Query()] = None,
    created_to: Annotated[datetime | None, Query()] = None,
    updated_from: Annotated[datetime | None, Query()] = None,
    updated_to: Annotated[datetime | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedSupportTicketsResponse:
    return PaginatedSupportTicketsResponse(
        **list_tickets(
            db,
            principal=principal,
            customer_id=customer_id,
            status=ticket_status,
            priority=priority,
            category=category,
            assigned_to_user_id=assigned_to_user_id,
            unassigned_only=unassigned_only,
            created_from=created_from,
            created_to=created_to,
            updated_from=updated_from,
            updated_to=updated_to,
            q=q,
            page=page,
            page_size=page_size,
        )
    )


@support_tickets_router.get(
    "/{ticket_id}",
    response_model=SupportTicketResponse,
    summary="Retrieve a single tenant-scoped support ticket",
)
def get_support_ticket(
    ticket_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SupportTicketResponse:
    return SupportTicketResponse.model_validate(
        get_ticket_detail(db, principal=principal, ticket_id=ticket_id)
    )


@support_tickets_router.patch(
    "/{ticket_id}",
    response_model=SupportTicketResponse,
    summary="Update ticket metadata (subject, description, category, priority, channel)",
)
def patch_support_ticket(
    ticket_id: uuid.UUID,
    payload: SupportTicketUpdateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SupportTicketResponse:
    return SupportTicketResponse.model_validate(
        update_ticket(db, principal=principal, ticket_id=ticket_id, payload=payload)
    )


@support_tickets_router.post(
    "/{ticket_id}/assign",
    response_model=SupportTicketResponse,
    summary="Assign or unassign a support ticket to an active organization member",
)
def post_assign_support_ticket(
    ticket_id: uuid.UUID,
    payload: SupportTicketAssignRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SupportTicketResponse:
    return SupportTicketResponse.model_validate(
        assign_ticket(db, principal=principal, ticket_id=ticket_id, payload=payload)
    )


@support_tickets_router.post(
    "/{ticket_id}/status",
    response_model=SupportTicketResponse,
    summary="Transition operational status among open, in_progress, and pending",
)
def post_status_support_ticket(
    ticket_id: uuid.UUID,
    payload: SupportTicketStatusRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SupportTicketResponse:
    return SupportTicketResponse.model_validate(
        transition_ticket_status(db, principal=principal, ticket_id=ticket_id, payload=payload)
    )


@support_tickets_router.post(
    "/{ticket_id}/resolve",
    response_model=SupportTicketResponse,
    summary="Resolve a support ticket with required resolution summary",
)
def post_resolve_support_ticket(
    ticket_id: uuid.UUID,
    payload: SupportTicketResolveRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SupportTicketResponse:
    return SupportTicketResponse.model_validate(
        resolve_ticket(db, principal=principal, ticket_id=ticket_id, payload=payload)
    )


@support_tickets_router.post(
    "/{ticket_id}/reopen",
    response_model=SupportTicketResponse,
    summary="Reopen a resolved support ticket while preserving historical events",
)
def post_reopen_support_ticket(
    ticket_id: uuid.UUID,
    payload: SupportTicketReopenRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SupportTicketResponse:
    return SupportTicketResponse.model_validate(
        reopen_ticket(db, principal=principal, ticket_id=ticket_id, payload=payload)
    )


@support_tickets_router.post(
    "/{ticket_id}/close",
    response_model=SupportTicketResponse,
    summary="Close a resolved support ticket (terminal lifecycle state)",
)
def post_close_support_ticket(
    ticket_id: uuid.UUID,
    payload: SupportTicketCloseRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SupportTicketResponse:
    return SupportTicketResponse.model_validate(
        close_ticket(db, principal=principal, ticket_id=ticket_id, payload=payload)
    )


@support_tickets_router.get(
    "/{ticket_id}/events",
    response_model=PaginatedSupportTicketEventsResponse,
    summary="List append-only lifecycle events for a support ticket",
)
def get_support_ticket_events(
    ticket_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedSupportTicketEventsResponse:
    return PaginatedSupportTicketEventsResponse(
        **list_ticket_events(
            db, principal=principal, ticket_id=ticket_id, page=page, page_size=page_size
        )
    )


@customer_support_tickets_router.get(
    "/{customer_id}/support-tickets",
    response_model=PaginatedSupportTicketsResponse,
    summary="List support tickets associated with a canonical customer",
)
def get_customer_support_tickets(
    customer_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    ticket_status: Annotated[str | None, Query(alias="status")] = None,
    priority: Annotated[str | None, Query()] = None,
    category: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedSupportTicketsResponse:
    return PaginatedSupportTicketsResponse(
        **list_tickets(
            db,
            principal=principal,
            customer_id=customer_id,
            status=ticket_status,
            priority=priority,
            category=category,
            page=page,
            page_size=page_size,
        )
    )

"""Tenant-scoped Support Ticket service with controlled lifecycle & append-only events.

Enforces:
- Atomic per-organization sequential `ticket_number` via PostgreSQL advisory xact lock.
- Row-level locking (`SELECT ... FOR UPDATE`) + optional `expected_version` optimistic check.
- Controlled status transitions (generic PATCH never mutates status or assignee).
- Active org-member verification on assignment; canonical customer verification.
- Atomic append-only `support_ticket_events` + PII-minimized `audit_logs`.
- Zero update/delete methods on `support_ticket_events`.
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.core.exceptions import (
    ConflictError,
    ResourceNotFoundError,
    ValidationAppError,
)
from app.core.permissions import Permission
from app.models.support_tickets import SupportTicket, SupportTicketEvent
from app.schemas.support_tickets import (
    SupportTicketAssignRequest,
    SupportTicketCloseRequest,
    SupportTicketCreateRequest,
    SupportTicketReopenRequest,
    SupportTicketResolveRequest,
    SupportTicketStatusRequest,
    SupportTicketUpdateRequest,
)
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.interaction_service import (
    resolve_canonical_customer_or_raise,
    validate_active_org_member,
)

# Operational status transitions permitted via POST /status (no direct resolve/close/reopen).
OPERATIONAL_TRANSITIONS: dict[str, frozenset[str]] = {
    "open": frozenset({"in_progress", "pending"}),
    "in_progress": frozenset({"open", "pending"}),
    "pending": frozenset({"open", "in_progress"}),
    "resolved": frozenset(),
    "closed": frozenset(),
}

RESOLVABLE_FROM: frozenset[str] = frozenset({"open", "in_progress", "pending"})
REOPENABLE_FROM: frozenset[str] = frozenset({"resolved"})
CLOSABLE_FROM: frozenset[str] = frozenset({"resolved"})


def next_ticket_number(session: Session, *, organization_id: uuid.UUID) -> str:
    """Allocate the next sequential org-scoped ticket number inside the caller's transaction."""
    lock_key = f"c360_ticket_num:{organization_id}"
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": lock_key})
    max_num = session.execute(
        text(
            """
            SELECT COALESCE(
                MAX(
                    CASE
                        WHEN ticket_number ~ '^SUP-[0-9]+$'
                        THEN SUBSTRING(ticket_number FROM 5)::BIGINT
                        ELSE 0
                    END
                ),
                0
            )
            FROM support_tickets
            WHERE organization_id = :oid
            """
        ),
        {"oid": organization_id},
    ).scalar_one()
    return f"SUP-{int(max_num) + 1:06d}"


def _append_event(
    session: Session,
    *,
    organization_id: uuid.UUID,
    ticket_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    event_type: str,
    previous_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> SupportTicketEvent:
    ev = SupportTicketEvent(
        organization_id=organization_id,
        support_ticket_id=ticket_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        previous_value_json=previous_value,
        new_value_json=new_value,
        metadata_json=metadata or {},
    )
    session.add(ev)
    return ev


def _get_ticket_or_404(
    session: Session,
    *,
    organization_id: uuid.UUID,
    ticket_id: uuid.UUID,
    for_update: bool = False,
) -> SupportTicket:
    stmt = select(SupportTicket).where(
        SupportTicket.id == ticket_id,
        SupportTicket.organization_id == organization_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    row = session.execute(stmt).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError(message="Support ticket not found.")
    return row


def _check_expected_version(ticket: SupportTicket, expected_version: int | None) -> None:
    if expected_version is not None and ticket.version != expected_version:
        raise ConflictError(
            message=(
                f"Support ticket was modified concurrently (expected version {expected_version}, "
                f"current version {ticket.version})."
            ),
            code="VERSION_CONFLICT",
        )


def _assert_not_closed(ticket: SupportTicket) -> None:
    if ticket.status == "closed":
        raise ConflictError(
            message="Closed support tickets cannot be modified.",
            code="TICKET_CLOSED",
        )


def create_ticket(
    session: Session,
    *,
    principal: TenantPrincipal,
    payload: SupportTicketCreateRequest,
) -> SupportTicket:
    require_permission(principal, Permission.SUPPORT_TICKETS_CREATE)
    org_id = principal.organization_id

    if payload.assigned_to_user_id is not None:
        require_permission(principal, Permission.SUPPORT_TICKETS_ASSIGN)
        validate_active_org_member(
            session, organization_id=org_id, user_id=payload.assigned_to_user_id
        )

    canonical_cid = resolve_canonical_customer_or_raise(
        session, organization_id=org_id, customer_id=payload.customer_id
    )
    opened_at = payload.opened_at or datetime.now(tz=UTC)
    ticket_number = next_ticket_number(session, organization_id=org_id)

    ticket = SupportTicket(
        organization_id=org_id,
        customer_id=canonical_cid,
        ticket_number=ticket_number,
        subject=payload.subject,
        description=payload.description,
        category=payload.category,
        priority=payload.priority,
        status="open",
        channel=payload.channel,
        assigned_to_user_id=payload.assigned_to_user_id,
        created_by_user_id=principal.user_id,
        provenance_json={"source": "manual_api"},
        version=1,
        opened_at=opened_at,
    )
    session.add(ticket)
    session.flush()

    _append_event(
        session,
        organization_id=org_id,
        ticket_id=ticket.id,
        actor_user_id=principal.user_id,
        event_type="created",
        new_value={
            "status": ticket.status,
            "priority": ticket.priority,
            "category": ticket.category,
            "assigned_to_user_id": (
                str(ticket.assigned_to_user_id) if ticket.assigned_to_user_id else None
            ),
        },
        metadata={"ticket_number": ticket.ticket_number, "source": "manual_api"},
    )
    if ticket.assigned_to_user_id is not None:
        _append_event(
            session,
            organization_id=org_id,
            ticket_id=ticket.id,
            actor_user_id=principal.user_id,
            event_type="assigned",
            previous_value={"assigned_to_user_id": None},
            new_value={"assigned_to_user_id": str(ticket.assigned_to_user_id)},
        )

    # PII-minimized audit log (omits subject/description text).
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="support_ticket.created",
        resource_type="support_ticket",
        resource_id=ticket.id,
        metadata={
            "ticket_number": ticket.ticket_number,
            "customer_id": str(canonical_cid),
            "category": ticket.category,
            "priority": ticket.priority,
            "status": ticket.status,
        },
    )
    session.flush()
    session.refresh(ticket)
    session.commit()
    return ticket


def get_ticket_detail(
    session: Session,
    *,
    principal: TenantPrincipal,
    ticket_id: uuid.UUID,
) -> SupportTicket:
    require_permission(principal, Permission.SUPPORT_TICKETS_READ)
    return _get_ticket_or_404(
        session, organization_id=principal.organization_id, ticket_id=ticket_id
    )


def list_tickets(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID | None = None,
    status: str | None = None,
    priority: str | None = None,
    category: str | None = None,
    assigned_to_user_id: uuid.UUID | None = None,
    unassigned_only: bool = False,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    updated_from: datetime | None = None,
    updated_to: datetime | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.SUPPORT_TICKETS_READ)
    if created_from and created_to and created_from > created_to:
        raise ValidationAppError(message="created_from must be less than or equal to created_to.")
    if updated_from and updated_to and updated_from > updated_to:
        raise ValidationAppError(message="updated_from must be less than or equal to updated_to.")

    filters = [SupportTicket.organization_id == principal.organization_id]
    if customer_id is not None:
        canonical_cid = resolve_canonical_customer_or_raise(
            session, organization_id=principal.organization_id, customer_id=customer_id
        )
        filters.append(SupportTicket.customer_id == canonical_cid)
    if status:
        clean_status = status.strip().lower()
        if clean_status not in {"open", "in_progress", "pending", "resolved", "closed"}:
            raise ValidationAppError(message="Invalid status filter.")
        filters.append(SupportTicket.status == clean_status)
    if priority:
        clean_prio = priority.strip().lower()
        if clean_prio not in {"low", "medium", "high", "urgent"}:
            raise ValidationAppError(message="Invalid priority filter.")
        filters.append(SupportTicket.priority == clean_prio)
    if category:
        clean_cat = category.strip().lower()
        filters.append(SupportTicket.category == clean_cat)
    if unassigned_only:
        filters.append(SupportTicket.assigned_to_user_id.is_(None))
    elif assigned_to_user_id is not None:
        filters.append(SupportTicket.assigned_to_user_id == assigned_to_user_id)
    if created_from is not None:
        filters.append(
            SupportTicket.created_at
            >= (created_from.replace(tzinfo=UTC) if created_from.tzinfo is None else created_from)
        )
    if created_to is not None:
        filters.append(
            SupportTicket.created_at
            <= (created_to.replace(tzinfo=UTC) if created_to.tzinfo is None else created_to)
        )
    if updated_from is not None:
        filters.append(
            SupportTicket.updated_at
            >= (updated_from.replace(tzinfo=UTC) if updated_from.tzinfo is None else updated_from)
        )
    if updated_to is not None:
        filters.append(
            SupportTicket.updated_at
            <= (updated_to.replace(tzinfo=UTC) if updated_to.tzinfo is None else updated_to)
        )
    if q and q.strip():
        pat = f"%{q.strip()}%"
        filters.append(
            or_(SupportTicket.ticket_number.ilike(pat), SupportTicket.subject.ilike(pat))
        )

    total = int(
        session.execute(
            select(func.count()).select_from(SupportTicket).where(*filters)
        ).scalar_one()
    )
    rows = (
        session.execute(
            select(SupportTicket)
            .where(*filters)
            .order_by(SupportTicket.opened_at.desc(), SupportTicket.id.asc())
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


def update_ticket(
    session: Session,
    *,
    principal: TenantPrincipal,
    ticket_id: uuid.UUID,
    payload: SupportTicketUpdateRequest,
) -> SupportTicket:
    require_permission(principal, Permission.SUPPORT_TICKETS_UPDATE)
    ticket = _get_ticket_or_404(
        session, organization_id=principal.organization_id, ticket_id=ticket_id, for_update=True
    )
    _assert_not_closed(ticket)
    _check_expected_version(ticket, payload.expected_version)

    changed_fields: list[str] = []
    if (
        "subject" in payload.model_fields_set
        and payload.subject is not None
        and payload.subject != ticket.subject
    ):
        ticket.subject = payload.subject
        changed_fields.append("subject")
    if "description" in payload.model_fields_set and payload.description != ticket.description:
        ticket.description = payload.description
        changed_fields.append("description")
    if "channel" in payload.model_fields_set and payload.channel != ticket.channel:
        ticket.channel = payload.channel
        changed_fields.append("channel")

    if (
        "priority" in payload.model_fields_set
        and payload.priority is not None
        and payload.priority != ticket.priority
    ):
        old_prio = ticket.priority
        ticket.priority = payload.priority
        changed_fields.append("priority")
        _append_event(
            session,
            organization_id=ticket.organization_id,
            ticket_id=ticket.id,
            actor_user_id=principal.user_id,
            event_type="priority_changed",
            previous_value={"priority": old_prio},
            new_value={"priority": ticket.priority},
        )
    if (
        "category" in payload.model_fields_set
        and payload.category is not None
        and payload.category != ticket.category
    ):
        old_cat = ticket.category
        ticket.category = payload.category
        changed_fields.append("category")
        _append_event(
            session,
            organization_id=ticket.organization_id,
            ticket_id=ticket.id,
            actor_user_id=principal.user_id,
            event_type="category_changed",
            previous_value={"category": old_cat},
            new_value={"category": ticket.category},
        )

    if changed_fields:
        other_changed = [f for f in changed_fields if f not in {"priority", "category"}]
        if other_changed:
            _append_event(
                session,
                organization_id=ticket.organization_id,
                ticket_id=ticket.id,
                actor_user_id=principal.user_id,
                event_type="updated",
                metadata={"changed_fields": other_changed},
            )
        ticket.version += 1
        record_audit_event(
            session,
            organization_id=ticket.organization_id,
            actor_user_id=principal.user_id,
            action="support_ticket.updated",
            resource_type="support_ticket",
            resource_id=ticket.id,
            metadata={
                "ticket_number": ticket.ticket_number,
                "changed_fields": changed_fields,
                "version": ticket.version,
            },
        )
        session.flush()
        session.refresh(ticket)
        session.commit()
    return ticket


def assign_ticket(
    session: Session,
    *,
    principal: TenantPrincipal,
    ticket_id: uuid.UUID,
    payload: SupportTicketAssignRequest,
) -> SupportTicket:
    require_permission(principal, Permission.SUPPORT_TICKETS_ASSIGN)
    ticket = _get_ticket_or_404(
        session, organization_id=principal.organization_id, ticket_id=ticket_id, for_update=True
    )
    _assert_not_closed(ticket)
    _check_expected_version(ticket, payload.expected_version)

    if payload.assigned_to_user_id is not None:
        validate_active_org_member(
            session,
            organization_id=ticket.organization_id,
            user_id=payload.assigned_to_user_id,
        )

    old_uid = ticket.assigned_to_user_id
    new_uid = payload.assigned_to_user_id
    if old_uid == new_uid:
        return ticket

    ticket.assigned_to_user_id = new_uid
    ticket.version += 1
    ev_type = "unassigned" if new_uid is None else "assigned"
    _append_event(
        session,
        organization_id=ticket.organization_id,
        ticket_id=ticket.id,
        actor_user_id=principal.user_id,
        event_type=ev_type,
        previous_value={"assigned_to_user_id": str(old_uid) if old_uid else None},
        new_value={"assigned_to_user_id": str(new_uid) if new_uid else None},
    )
    record_audit_event(
        session,
        organization_id=ticket.organization_id,
        actor_user_id=principal.user_id,
        action=f"support_ticket.{ev_type}",
        resource_type="support_ticket",
        resource_id=ticket.id,
        metadata={
            "ticket_number": ticket.ticket_number,
            "assigned_to_user_id": str(new_uid) if new_uid else None,
            "version": ticket.version,
        },
    )
    session.flush()
    session.refresh(ticket)
    session.commit()
    return ticket


def transition_ticket_status(
    session: Session,
    *,
    principal: TenantPrincipal,
    ticket_id: uuid.UUID,
    payload: SupportTicketStatusRequest,
) -> SupportTicket:
    require_permission(principal, Permission.SUPPORT_TICKETS_UPDATE)
    ticket = _get_ticket_or_404(
        session, organization_id=principal.organization_id, ticket_id=ticket_id, for_update=True
    )
    _check_expected_version(ticket, payload.expected_version)

    allowed = OPERATIONAL_TRANSITIONS.get(ticket.status, frozenset())
    if payload.status not in allowed:
        raise ConflictError(
            message=(
                f"Invalid status transition from '{ticket.status}' to '{payload.status}'. "
                "Use dedicated resolve/reopen/close endpoints where required."
            ),
            code="INVALID_STATUS_TRANSITION",
        )

    old_status = ticket.status
    ticket.status = payload.status
    ticket.version += 1
    _append_event(
        session,
        organization_id=ticket.organization_id,
        ticket_id=ticket.id,
        actor_user_id=principal.user_id,
        event_type="status_changed",
        previous_value={"status": old_status},
        new_value={"status": ticket.status},
        metadata={"has_reason": bool(payload.reason and payload.reason.strip())},
    )
    record_audit_event(
        session,
        organization_id=ticket.organization_id,
        actor_user_id=principal.user_id,
        action="support_ticket.status_changed",
        resource_type="support_ticket",
        resource_id=ticket.id,
        metadata={
            "ticket_number": ticket.ticket_number,
            "from_status": old_status,
            "to_status": ticket.status,
            "version": ticket.version,
        },
    )
    session.flush()
    session.refresh(ticket)
    session.commit()
    return ticket


def resolve_ticket(
    session: Session,
    *,
    principal: TenantPrincipal,
    ticket_id: uuid.UUID,
    payload: SupportTicketResolveRequest,
) -> SupportTicket:
    require_permission(principal, Permission.SUPPORT_TICKETS_RESOLVE)
    ticket = _get_ticket_or_404(
        session, organization_id=principal.organization_id, ticket_id=ticket_id, for_update=True
    )
    _check_expected_version(ticket, payload.expected_version)

    if ticket.status not in RESOLVABLE_FROM:
        raise ConflictError(
            message=f"Ticket in status '{ticket.status}' cannot be resolved.",
            code="INVALID_STATUS_TRANSITION",
        )

    now = datetime.now(tz=UTC)
    resolved_ts = max(now, ticket.opened_at)
    old_status = ticket.status
    ticket.status = "resolved"
    ticket.resolved_at = resolved_ts
    ticket.resolution_summary = payload.resolution_summary
    ticket.version += 1

    _append_event(
        session,
        organization_id=ticket.organization_id,
        ticket_id=ticket.id,
        actor_user_id=principal.user_id,
        event_type="resolved",
        previous_value={"status": old_status},
        new_value={"status": "resolved", "resolved_at": resolved_ts.isoformat()},
        metadata={"resolution_recorded": True},
    )
    record_audit_event(
        session,
        organization_id=ticket.organization_id,
        actor_user_id=principal.user_id,
        action="support_ticket.resolved",
        resource_type="support_ticket",
        resource_id=ticket.id,
        metadata={
            "ticket_number": ticket.ticket_number,
            "from_status": old_status,
            "version": ticket.version,
        },
    )
    session.flush()
    session.refresh(ticket)
    session.commit()
    return ticket


def reopen_ticket(
    session: Session,
    *,
    principal: TenantPrincipal,
    ticket_id: uuid.UUID,
    payload: SupportTicketReopenRequest,
) -> SupportTicket:
    require_permission(principal, Permission.SUPPORT_TICKETS_RESOLVE)
    ticket = _get_ticket_or_404(
        session, organization_id=principal.organization_id, ticket_id=ticket_id, for_update=True
    )
    _check_expected_version(ticket, payload.expected_version)

    if ticket.status not in REOPENABLE_FROM:
        raise ConflictError(
            message=f"Ticket in status '{ticket.status}' cannot be reopened.",
            code="INVALID_STATUS_TRANSITION",
        )

    prev_resolved_at = ticket.resolved_at.isoformat() if ticket.resolved_at else None
    ticket.status = "open"
    ticket.resolved_at = None
    ticket.resolution_summary = None
    ticket.version += 1

    _append_event(
        session,
        organization_id=ticket.organization_id,
        ticket_id=ticket.id,
        actor_user_id=principal.user_id,
        event_type="reopened",
        previous_value={"status": "resolved", "resolved_at": prev_resolved_at},
        new_value={"status": "open", "resolved_at": None},
        metadata={"has_reason": True},
    )
    record_audit_event(
        session,
        organization_id=ticket.organization_id,
        actor_user_id=principal.user_id,
        action="support_ticket.reopened",
        resource_type="support_ticket",
        resource_id=ticket.id,
        metadata={
            "ticket_number": ticket.ticket_number,
            "version": ticket.version,
        },
    )
    session.flush()
    session.refresh(ticket)
    session.commit()
    return ticket


def close_ticket(
    session: Session,
    *,
    principal: TenantPrincipal,
    ticket_id: uuid.UUID,
    payload: SupportTicketCloseRequest,
) -> SupportTicket:
    require_permission(principal, Permission.SUPPORT_TICKETS_CLOSE)
    ticket = _get_ticket_or_404(
        session, organization_id=principal.organization_id, ticket_id=ticket_id, for_update=True
    )
    _check_expected_version(ticket, payload.expected_version)

    if ticket.status not in CLOSABLE_FROM:
        raise ConflictError(
            message=(
                f"Ticket in status '{ticket.status}' cannot be closed; resolve the ticket first."
            ),
            code="INVALID_STATUS_TRANSITION",
        )

    now = datetime.now(tz=UTC)
    closed_ts = max(now, ticket.opened_at)
    ticket.status = "closed"
    ticket.closed_at = closed_ts
    ticket.version += 1

    _append_event(
        session,
        organization_id=ticket.organization_id,
        ticket_id=ticket.id,
        actor_user_id=principal.user_id,
        event_type="closed",
        previous_value={"status": "resolved"},
        new_value={"status": "closed", "closed_at": closed_ts.isoformat()},
        metadata={"has_reason": bool(payload.reason and payload.reason.strip())},
    )
    record_audit_event(
        session,
        organization_id=ticket.organization_id,
        actor_user_id=principal.user_id,
        action="support_ticket.closed",
        resource_type="support_ticket",
        resource_id=ticket.id,
        metadata={
            "ticket_number": ticket.ticket_number,
            "version": ticket.version,
        },
    )
    session.flush()
    session.refresh(ticket)
    session.commit()
    return ticket


def list_ticket_events(
    session: Session,
    *,
    principal: TenantPrincipal,
    ticket_id: uuid.UUID,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.SUPPORT_TICKETS_READ)
    require_permission(principal, Permission.SUPPORT_TICKETS_READ_EVENTS)
    # Ensures ticket exists in active organization (404 cross-tenant).
    _get_ticket_or_404(session, organization_id=principal.organization_id, ticket_id=ticket_id)

    filters = [
        SupportTicketEvent.organization_id == principal.organization_id,
        SupportTicketEvent.support_ticket_id == ticket_id,
    ]
    total = int(
        session.execute(
            select(func.count()).select_from(SupportTicketEvent).where(*filters)
        ).scalar_one()
    )
    rows = (
        session.execute(
            select(SupportTicketEvent)
            .where(*filters)
            .order_by(SupportTicketEvent.created_at.desc(), SupportTicketEvent.id.asc())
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

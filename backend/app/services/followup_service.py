"""Tenant-scoped follow-up lifecycle service with active-member & internal-note guards."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ResourceNotFoundError, ValidationAppError
from app.core.permissions import Permission
from app.models.experience import Followup, Interaction
from app.schemas.experience import FollowupCreateRequest, FollowupResponse, FollowupUpdateRequest
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.interaction_service import (
    resolve_canonical_customer_or_raise,
    validate_active_org_member,
)

_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"pending", "in_progress", "completed", "cancelled"}),
    "in_progress": frozenset({"pending", "in_progress", "completed", "cancelled"}),
    "completed": frozenset({"completed"}),
    "cancelled": frozenset({"cancelled", "pending"}),
}


def _to_safe_response(
    row: Followup,
    *,
    internal_interaction_ids: set[uuid.UUID],
    can_internal: bool,
) -> FollowupResponse:
    dto = FollowupResponse.model_validate(row)
    # Never leak the existence of an internal-note interaction ID via follow-up associations.
    if (
        not can_internal
        and dto.interaction_id is not None
        and dto.interaction_id in internal_interaction_ids
    ):
        dto.interaction_id = None
    return dto


def _internal_ids_for(
    session: Session, *, org_id: uuid.UUID, candidate_ids: set[uuid.UUID]
) -> set[uuid.UUID]:
    if not candidate_ids:
        return set()
    rows = (
        session.execute(
            select(Interaction.id).where(
                Interaction.organization_id == org_id,
                Interaction.id.in_(candidate_ids),
                Interaction.visibility == "internal_note",
            )
        )
        .scalars()
        .all()
    )
    return set(rows)


def create_followup(
    session: Session,
    *,
    principal: TenantPrincipal,
    payload: FollowupCreateRequest,
) -> FollowupResponse:
    require_permission(principal, Permission.FOLLOWUPS_CREATE)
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

    if payload.assigned_to_user_id is not None:
        validate_active_org_member(
            session, organization_id=org_id, user_id=payload.assigned_to_user_id
        )

    item = Followup(
        organization_id=org_id,
        customer_id=canonical_cid,
        interaction_id=payload.interaction_id,
        title=payload.title,
        description=payload.description,
        due_at=payload.due_at,
        assigned_to_user_id=payload.assigned_to_user_id,
        created_by_user_id=principal.user_id,
        status="pending",
        priority=payload.priority,
    )
    session.add(item)
    session.flush()
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="followup.created",
        resource_type="followup",
        resource_id=item.id,
        metadata={
            "customer_id": str(canonical_cid),
            "priority": item.priority,
            "status": item.status,
        },
    )
    session.flush()
    session.refresh(item)
    session.commit()
    return FollowupResponse.model_validate(item)


def get_followup_detail(
    session: Session,
    *,
    principal: TenantPrincipal,
    followup_id: uuid.UUID,
) -> FollowupResponse:
    require_permission(principal, Permission.FOLLOWUPS_READ)
    row = session.execute(
        select(Followup).where(
            Followup.id == followup_id,
            Followup.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError(message="Follow-up not found.")
    can_internal = principal.has_permission(Permission.INTERACTIONS_READ_INTERNAL)
    hidden = (
        _internal_ids_for(
            session,
            org_id=principal.organization_id,
            candidate_ids={row.interaction_id} if row.interaction_id else set(),
        )
        if not can_internal
        else set()
    )
    return _to_safe_response(row, internal_interaction_ids=hidden, can_internal=can_internal)


def list_followups(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID | None = None,
    assigned_to_user_id: uuid.UUID | None = None,
    status: str | None = None,
    priority: str | None = None,
    due_state: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.FOLLOWUPS_READ)
    org_id = principal.organization_id
    now = datetime.now(UTC)

    filters = [Followup.organization_id == org_id]
    if customer_id is not None:
        canonical_cid = resolve_canonical_customer_or_raise(
            session, organization_id=org_id, customer_id=customer_id
        )
        filters.append(Followup.customer_id == canonical_cid)
    if assigned_to_user_id is not None:
        filters.append(Followup.assigned_to_user_id == assigned_to_user_id)
    if status:
        filters.append(Followup.status == status.strip().lower())
    if priority:
        filters.append(Followup.priority == priority.strip().lower())
    if due_state == "overdue":
        filters.append(Followup.status.in_(("pending", "in_progress")))
        filters.append(Followup.due_at < now)
    elif due_state == "upcoming":
        filters.append(Followup.status.in_(("pending", "in_progress")))
        filters.append(Followup.due_at >= now)
    elif due_state is not None:
        raise ValidationAppError(message="due_state must be 'overdue' or 'upcoming'.")

    total = int(
        session.execute(select(func.count()).select_from(Followup).where(*filters)).scalar_one()
    )
    rows = (
        session.execute(
            select(Followup)
            .where(*filters)
            .order_by(Followup.due_at.asc(), Followup.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    can_internal = principal.has_permission(Permission.INTERACTIONS_READ_INTERNAL)
    cand_ids = {r.interaction_id for r in rows if r.interaction_id is not None}
    hidden = (
        _internal_ids_for(session, org_id=org_id, candidate_ids=cand_ids)
        if not can_internal
        else set()
    )
    return {
        "items": [
            _to_safe_response(r, internal_interaction_ids=hidden, can_internal=can_internal)
            for r in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


def update_followup(
    session: Session,
    *,
    principal: TenantPrincipal,
    followup_id: uuid.UUID,
    payload: FollowupUpdateRequest,
) -> FollowupResponse:
    require_permission(principal, Permission.FOLLOWUPS_UPDATE)
    org_id = principal.organization_id
    row = session.execute(
        select(Followup).where(
            Followup.id == followup_id,
            Followup.organization_id == org_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError(message="Follow-up not found.")

    changed_fields: list[str] = []
    if payload.title is not None:
        row.title = payload.title.strip()
        changed_fields.append("title")
    if payload.description is not None:
        row.description = payload.description
        changed_fields.append("description")
    if payload.due_at is not None:
        row.due_at = payload.due_at
        changed_fields.append("due_at")
    if payload.priority is not None:
        row.priority = payload.priority
        changed_fields.append("priority")
    if payload.assigned_to_user_id is not None:
        validate_active_org_member(
            session, organization_id=org_id, user_id=payload.assigned_to_user_id
        )
        row.assigned_to_user_id = payload.assigned_to_user_id
        changed_fields.append("assigned_to_user_id")
    if payload.status is not None:
        allowed = _ALLOWED_TRANSITIONS.get(row.status, frozenset())
        if payload.status not in allowed:
            raise ConflictError(
                message=f"Invalid follow-up transition from '{row.status}' to '{payload.status}'.",
                code="INVALID_FOLLOWUP_TRANSITION",
            )
        row.status = payload.status
        if payload.status == "completed":
            row.completed_at = datetime.now(UTC)
        elif payload.status == "pending":
            row.completed_at = None
        changed_fields.append("status")

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="followup.updated",
        resource_type="followup",
        resource_id=row.id,
        metadata={"status": row.status, "changed_fields": changed_fields},
    )
    session.flush()
    session.refresh(row)
    session.commit()
    can_internal = principal.has_permission(Permission.INTERACTIONS_READ_INTERNAL)
    hidden = (
        _internal_ids_for(
            session,
            org_id=org_id,
            candidate_ids={row.interaction_id} if row.interaction_id else set(),
        )
        if not can_internal
        else set()
    )
    return _to_safe_response(row, internal_interaction_ids=hidden, can_internal=can_internal)

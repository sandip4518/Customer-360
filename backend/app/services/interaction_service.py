"""Tenant-scoped interaction service with strict server-side internal-note visibility."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.analytics.queries.foundation import CANONICAL_CUSTOMER_CTE
from app.core.exceptions import (
    ForbiddenError,
    ResourceNotFoundError,
    ValidationAppError,
)
from app.core.permissions import Permission
from app.models.experience import Interaction
from app.models.identity import OrganizationMembership
from app.models.support_tickets import SupportTicket
from app.schemas.experience import InteractionCreateRequest, InteractionUpdateRequest
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission


def resolve_canonical_customer_or_raise(
    session: Session,
    *,
    organization_id: uuid.UUID,
    customer_id: uuid.UUID,
) -> uuid.UUID:
    """Resolve customer UUID via Phase 6 `CANONICAL_CUSTOMER_CTE` within org scope."""
    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE}
        SELECT canonical_customer_id, is_unresolved_merge, canonical_lifecycle_status
        FROM canonical_map
        WHERE source_customer_id = :cid
        """
    )
    row = session.execute(sql, {"org_id": organization_id, "cid": customer_id}).mappings().first()
    if row is None:
        raise ResourceNotFoundError(message="Customer not found in organization.")
    if row["is_unresolved_merge"]:
        raise ValidationAppError(
            message="Customer has an unresolved merge chain and cannot accept new records."
        )
    if str(row["canonical_lifecycle_status"]) == "archived":
        raise ValidationAppError(message="Archived customers cannot accept new CX records.")
    canon = row["canonical_customer_id"]
    return canon if isinstance(canon, uuid.UUID) else uuid.UUID(str(canon))


def validate_active_org_member(
    session: Session,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    """Verify assigned/owner user holds an active membership in this organization."""
    membership = session.execute(
        select(OrganizationMembership.id).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == "active",
        )
    ).scalar_one_or_none()
    if membership is None:
        raise ValidationAppError(
            message="Referenced user is not an active member of this organization."
        )


def _can_read_internal(principal: TenantPrincipal) -> bool:
    return principal.has_permission(Permission.INTERACTIONS_READ_INTERNAL)


def _get_authorized_interaction_or_404(
    session: Session,
    *,
    principal: TenantPrincipal,
    interaction_id: uuid.UUID,
) -> Interaction:
    """Fetch tenant-scoped interaction, returning safe 404 for unauthorized internal notes."""
    filters = [
        Interaction.id == interaction_id,
        Interaction.organization_id == principal.organization_id,
    ]
    if not _can_read_internal(principal):
        filters.append(Interaction.visibility == "workspace")
    row = session.execute(select(Interaction).where(*filters)).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError(message="Interaction not found.")
    return row


def _validate_ticket_for_customer(
    session: Session,
    *,
    organization_id: uuid.UUID,
    support_ticket_id: uuid.UUID,
    canonical_customer_id: uuid.UUID,
) -> None:
    """Confirm ticket exists in org and belongs to the same canonical customer."""
    row = session.execute(
        select(SupportTicket.customer_id).where(
            SupportTicket.id == support_ticket_id,
            SupportTicket.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError(message="Support ticket not found in organization.")
    ticket_canon = resolve_canonical_customer_or_raise(
        session, organization_id=organization_id, customer_id=row
    )
    if ticket_canon != canonical_customer_id:
        raise ValidationAppError(message="Linked support ticket belongs to a different customer.")


def create_interaction(
    session: Session,
    *,
    principal: TenantPrincipal,
    payload: InteractionCreateRequest,
) -> Interaction:
    require_permission(principal, Permission.INTERACTIONS_CREATE)
    if payload.visibility == "internal_note" and not _can_read_internal(principal):
        raise ForbiddenError(
            message="Missing 'interactions:read_internal' permission to create internal notes."
        )

    org_id = principal.organization_id
    canonical_cid = resolve_canonical_customer_or_raise(
        session, organization_id=org_id, customer_id=payload.customer_id
    )
    if payload.owner_user_id is not None:
        validate_active_org_member(session, organization_id=org_id, user_id=payload.owner_user_id)
    if payload.support_ticket_id is not None:
        _validate_ticket_for_customer(
            session,
            organization_id=org_id,
            support_ticket_id=payload.support_ticket_id,
            canonical_customer_id=canonical_cid,
        )

    item = Interaction(
        organization_id=org_id,
        customer_id=canonical_cid,
        interaction_type=payload.interaction_type,
        channel=payload.channel,
        subject=payload.subject,
        description=payload.description,
        visibility=payload.visibility,
        direction=payload.direction,
        occurred_at=payload.occurred_at,
        created_by_user_id=principal.user_id,
        owner_user_id=payload.owner_user_id or principal.user_id,
        support_ticket_id=payload.support_ticket_id,
        provenance_json={"source": "manual_api", **payload.provenance_json},
    )
    session.add(item)
    session.flush()
    # Audit log intentionally omits subject/description (zero free-text PII leakage).
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="interaction.created",
        resource_type="interaction",
        resource_id=item.id,
        metadata={
            "customer_id": str(canonical_cid),
            "interaction_type": item.interaction_type,
            "visibility": item.visibility,
        },
    )
    session.flush()
    session.refresh(item)
    session.commit()
    return item


def get_interaction_detail(
    session: Session,
    *,
    principal: TenantPrincipal,
    interaction_id: uuid.UUID,
) -> Interaction:
    require_permission(principal, Permission.INTERACTIONS_READ)
    return _get_authorized_interaction_or_404(
        session, principal=principal, interaction_id=interaction_id
    )


def list_interactions(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID | None = None,
    interaction_type: str | None = None,
    channel: str | None = None,
    visibility: str | None = None,
    owner_user_id: uuid.UUID | None = None,
    support_ticket_id: uuid.UUID | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    """List tenant-scoped interactions enforcing visibility BEFORE count, search & pagination."""
    require_permission(principal, Permission.INTERACTIONS_READ)
    can_internal = _can_read_internal(principal)

    if date_from and date_to and date_from > date_to:
        raise ValidationAppError(message="date_from must be less than or equal to date_to.")

    filters = [Interaction.organization_id == principal.organization_id]
    # Hard SQL-level push-down: unauthorized callers NEVER count, search, or see internal notes.
    if not can_internal:
        filters.append(Interaction.visibility == "workspace")
        if visibility == "internal_note":
            return {
                "items": [],
                "total": 0,
                "page": page,
                "page_size": page_size,
                "total_pages": 0,
            }
    elif visibility:
        if visibility not in {"workspace", "internal_note"}:
            raise ValidationAppError(message="Invalid visibility filter.")
        filters.append(Interaction.visibility == visibility)

    if customer_id is not None:
        canonical_cid = resolve_canonical_customer_or_raise(
            session, organization_id=principal.organization_id, customer_id=customer_id
        )
        filters.append(Interaction.customer_id == canonical_cid)
    if interaction_type:
        filters.append(Interaction.interaction_type == interaction_type.strip().lower())
    if channel:
        filters.append(Interaction.channel == channel.strip().lower())
    if owner_user_id is not None:
        filters.append(Interaction.owner_user_id == owner_user_id)
    if support_ticket_id is not None:
        filters.append(Interaction.support_ticket_id == support_ticket_id)
    if date_from is not None:
        dt_from = date_from.replace(tzinfo=UTC) if date_from.tzinfo is None else date_from
        filters.append(Interaction.occurred_at >= dt_from)
    if date_to is not None:
        dt_to = date_to.replace(tzinfo=UTC) if date_to.tzinfo is None else date_to
        filters.append(Interaction.occurred_at <= dt_to)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(Interaction.subject.ilike(pattern), Interaction.description.ilike(pattern))
        )

    total = int(
        session.execute(select(func.count()).select_from(Interaction).where(*filters)).scalar_one()
    )
    rows = (
        session.execute(
            select(Interaction)
            .where(*filters)
            .order_by(Interaction.occurred_at.desc(), Interaction.id.asc())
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


def update_interaction(
    session: Session,
    *,
    principal: TenantPrincipal,
    interaction_id: uuid.UUID,
    payload: InteractionUpdateRequest,
) -> Interaction:
    require_permission(principal, Permission.INTERACTIONS_UPDATE)
    item = _get_authorized_interaction_or_404(
        session, principal=principal, interaction_id=interaction_id
    )
    can_manage = principal.has_permission(Permission.INTERACTIONS_MANAGE)
    if (
        not can_manage
        and item.created_by_user_id != principal.user_id
        and item.owner_user_id != principal.user_id
    ):
        raise ForbiddenError(message="Only interaction owner, creator, or manager may edit it.")

    changed_fields: list[str] = []
    if payload.visibility is not None:
        if payload.visibility == "internal_note" and not _can_read_internal(principal):
            raise ForbiddenError(
                message="Missing 'interactions:read_internal' permission to mark internal."
            )
        item.visibility = payload.visibility
        changed_fields.append("visibility")
    if payload.channel is not None:
        item.channel = payload.channel.strip() or None
        changed_fields.append("channel")
    if payload.subject is not None:
        item.subject = payload.subject.strip() or None
        changed_fields.append("subject")
    if payload.description is not None:
        item.description = payload.description
        changed_fields.append("description")
    if payload.direction is not None:
        item.direction = payload.direction
        changed_fields.append("direction")
    if payload.occurred_at is not None:
        item.occurred_at = payload.occurred_at
        changed_fields.append("occurred_at")
    if payload.owner_user_id is not None:
        validate_active_org_member(
            session, organization_id=principal.organization_id, user_id=payload.owner_user_id
        )
        item.owner_user_id = payload.owner_user_id
        changed_fields.append("owner_user_id")
    if "support_ticket_id" in payload.model_fields_set:
        if payload.support_ticket_id is not None:
            _validate_ticket_for_customer(
                session,
                organization_id=principal.organization_id,
                support_ticket_id=payload.support_ticket_id,
                canonical_customer_id=item.customer_id,
            )
        item.support_ticket_id = payload.support_ticket_id
        changed_fields.append("support_ticket_id")

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="interaction.updated",
        resource_type="interaction",
        resource_id=item.id,
        metadata={
            "visibility": item.visibility,
            "changed_fields": changed_fields,
        },
    )
    session.flush()
    session.refresh(item)
    session.commit()
    return item

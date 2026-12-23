"""Organization-scoped source-system management service (prefers safe deactivation)."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.core.permissions import Permission
from app.models.ingestion import SourceSystem
from app.schemas.ingestion import SourceSystemCreateRequest, SourceSystemUpdateRequest
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission


def create_source_system(
    session: Session,
    principal: TenantPrincipal,
    payload: SourceSystemCreateRequest,
) -> SourceSystem:
    require_permission(principal, Permission.SOURCE_SYSTEMS_CREATE)
    src = SourceSystem(
        organization_id=principal.organization_id,
        system_key=payload.system_key,
        name=payload.name,
        system_type=payload.system_type,
        is_active=True,
    )
    try:
        session.add(src)
        session.flush()
        record_audit_event(
            session,
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            action="source_system.created",
            resource_type="source_system",
            resource_id=src.id,
            metadata={"system_key": src.system_key, "system_type": src.system_type},
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            message="A source system with this key already exists in your organization.",
            code="SOURCE_SYSTEM_KEY_EXISTS",
        ) from exc
    return src


def list_source_systems(
    session: Session,
    principal: TenantPrincipal,
    *,
    is_active: bool | None = None,
) -> list[SourceSystem]:
    require_permission(principal, Permission.SOURCE_SYSTEMS_READ)
    stmt = select(SourceSystem).where(SourceSystem.organization_id == principal.organization_id)
    if is_active is not None:
        stmt = stmt.where(SourceSystem.is_active.is_(is_active))
    rows = session.execute(stmt.order_by(SourceSystem.created_at.desc())).scalars().all()
    return list(rows)


def get_source_system(
    session: Session,
    principal: TenantPrincipal,
    source_system_id: uuid.UUID,
) -> SourceSystem:
    require_permission(principal, Permission.SOURCE_SYSTEMS_READ)
    src = session.execute(
        select(SourceSystem).where(
            SourceSystem.id == source_system_id,
            SourceSystem.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if src is None:
        raise ResourceNotFoundError("Source system not found.")
    return src


def update_source_system(
    session: Session,
    principal: TenantPrincipal,
    source_system_id: uuid.UUID,
    payload: SourceSystemUpdateRequest,
) -> SourceSystem:
    require_permission(principal, Permission.SOURCE_SYSTEMS_UPDATE)
    src = session.execute(
        select(SourceSystem).where(
            SourceSystem.id == source_system_id,
            SourceSystem.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if src is None:
        raise ResourceNotFoundError("Source system not found.")
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if value is not None:
            setattr(src, field, value.strip() if isinstance(value, str) else value)
    session.flush()
    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="source_system.updated",
        resource_type="source_system",
        resource_id=src.id,
        metadata={"updated_fields": sorted(changes.keys())},
    )
    session.refresh(src)
    session.commit()
    return src


def deactivate_source_system(
    session: Session,
    principal: TenantPrincipal,
    source_system_id: uuid.UUID,
) -> SourceSystem:
    """Safely deactivate a source system without destroying historical ingestion lineage."""
    require_permission(principal, Permission.SOURCE_SYSTEMS_DEACTIVATE)
    src = session.execute(
        select(SourceSystem).where(
            SourceSystem.id == source_system_id,
            SourceSystem.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if src is None:
        raise ResourceNotFoundError("Source system not found.")
    if not src.is_active:
        return src
    src.is_active = False
    session.flush()
    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="source_system.deactivated",
        resource_type="source_system",
        resource_id=src.id,
        metadata={"system_key": src.system_key},
    )
    session.refresh(src)
    session.commit()
    return src

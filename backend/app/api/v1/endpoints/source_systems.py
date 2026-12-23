"""Organization-scoped source-system API endpoints (`/api/v1/source-systems`)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.db.session import get_db
from app.schemas.ingestion import (
    SourceSystemCreateRequest,
    SourceSystemResponse,
    SourceSystemUpdateRequest,
)
from app.services.authorization import TenantPrincipal
from app.services.ingestion.source_system_service import (
    create_source_system,
    deactivate_source_system,
    get_source_system,
    list_source_systems,
    update_source_system,
)

source_systems_router = APIRouter(prefix="/source-systems", tags=["Source Systems"])


@source_systems_router.post(
    "",
    response_model=SourceSystemResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new external source system for the active organization",
)
def post_source_system(
    payload: SourceSystemCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SourceSystemResponse:
    return SourceSystemResponse.model_validate(create_source_system(db, principal, payload))


@source_systems_router.get(
    "",
    response_model=list[SourceSystemResponse],
    summary="List source systems owned by the active organization",
)
def get_source_systems(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    is_active: Annotated[bool | None, Query()] = None,
) -> list[SourceSystemResponse]:
    rows = list_source_systems(db, principal, is_active=is_active)
    return [SourceSystemResponse.model_validate(r) for r in rows]


@source_systems_router.get(
    "/{source_system_id}",
    response_model=SourceSystemResponse,
    summary="Get source system details",
)
def get_source_system_by_id(
    source_system_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SourceSystemResponse:
    return SourceSystemResponse.model_validate(get_source_system(db, principal, source_system_id))


@source_systems_router.patch(
    "/{source_system_id}",
    response_model=SourceSystemResponse,
    summary="Update source system metadata or status",
)
def patch_source_system(
    source_system_id: uuid.UUID,
    payload: SourceSystemUpdateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SourceSystemResponse:
    return SourceSystemResponse.model_validate(
        update_source_system(db, principal, source_system_id, payload)
    )


@source_systems_router.delete(
    "/{source_system_id}",
    response_model=SourceSystemResponse,
    summary="Deactivate a source system (preserves historical ingestion lineage)",
)
def delete_deactivate_source_system(
    source_system_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SourceSystemResponse:
    return SourceSystemResponse.model_validate(
        deactivate_source_system(db, principal, source_system_id)
    )

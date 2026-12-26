"""Tenant-isolated Phase 8 Stage 2 customer segmentation lifecycle & management endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.segments import (
    PaginatedUnifiedSegmentMembersResponse,
    PaginatedUnifiedSegmentsResponse,
    SegmentCreateRequest,
    SegmentRefreshRequest,
    SegmentRefreshResponse,
    SegmentSnapshotSummaryResponse,
    SegmentStatisticsResponse,
    SegmentUpdateRequest,
    StaticMembersAddRequest,
    StaticMembersMutationResponse,
    UnifiedSegmentResponse,
)
from app.services.authorization import TenantPrincipal
from app.services.segment_service import (
    add_static_members,
    create_segment,
    get_segment_detail,
    get_segment_statistics,
    list_segment_snapshots,
    list_unified_segment_members,
    list_unified_segments,
    refresh_segment,
    remove_static_member,
    update_segment,
)

segments_router = APIRouter(prefix="/segments", tags=["Segments"])


@segments_router.post(
    "",
    response_model=UnifiedSegmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a customer segment (ml_kmeans, rfm, rule, or static)",
)
def post_segment(
    payload: SegmentCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> UnifiedSegmentResponse:
    seg = create_segment(db, principal=principal, payload=payload)
    return UnifiedSegmentResponse.model_validate(seg)


@segments_router.get(
    "",
    response_model=PaginatedUnifiedSegmentsResponse,
    summary="List unified customer segments for the active organization",
)
def get_segments(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    segment_type: Annotated[str | None, Query()] = None,
    lifecycle_status: Annotated[str | None, Query()] = None,
    currency_code: Annotated[str | None, Query(max_length=3)] = None,
    include_historical: Annotated[bool, Query()] = False,
    q: Annotated[str | None, Query(max_length=120)] = None,
    sort_by: Annotated[str, Query()] = "created_at",
    sort_order: Annotated[str, Query()] = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedUnifiedSegmentsResponse:
    return PaginatedUnifiedSegmentsResponse(
        **list_unified_segments(
            db,
            principal=principal,
            segment_type=segment_type,
            lifecycle_status=lifecycle_status,
            currency_code=currency_code,
            include_historical=include_historical,
            q=q,
            sort_by=sort_by,
            sort_order=sort_order,
            page=page,
            page_size=page_size,
        )
    )


@segments_router.get(
    "/{segment_id}",
    response_model=UnifiedSegmentResponse,
    summary="Retrieve detail for a single tenant-scoped segment snapshot",
)
def get_segment(
    segment_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> UnifiedSegmentResponse:
    return UnifiedSegmentResponse.model_validate(
        get_segment_detail(db, principal=principal, segment_id=segment_id)
    )


@segments_router.patch(
    "/{segment_id}",
    response_model=UnifiedSegmentResponse,
    summary="Update segment metadata, definition, or lifecycle status",
)
def patch_segment(
    segment_id: uuid.UUID,
    payload: SegmentUpdateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> UnifiedSegmentResponse:
    return UnifiedSegmentResponse.model_validate(
        update_segment(db, principal=principal, segment_id=segment_id, payload=payload)
    )


@segments_router.post(
    "/{segment_id}/refresh",
    response_model=SegmentRefreshResponse,
    summary="Atomically compute and publish a new immutable segment snapshot version",
)
def post_refresh_segment(
    segment_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    payload: SegmentRefreshRequest | None = None,
) -> SegmentRefreshResponse:
    return refresh_segment(
        db,
        principal=principal,
        segment_id=segment_id,
        payload=payload or SegmentRefreshRequest(),
        settings=settings,
    )


@segments_router.get(
    "/{segment_id}/members",
    response_model=PaginatedUnifiedSegmentMembersResponse,
    summary="List paginated current or historical members of a segment snapshot",
)
def get_segment_members(
    segment_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    include_historical: Annotated[bool, Query()] = False,
    q: Annotated[str | None, Query(max_length=120)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedUnifiedSegmentMembersResponse:
    return PaginatedUnifiedSegmentMembersResponse(
        **list_unified_segment_members(
            db,
            principal=principal,
            segment_id=segment_id,
            include_historical=include_historical,
            q=q,
            page=page,
            page_size=page_size,
        )
    )


@segments_router.get(
    "/{segment_id}/snapshots",
    response_model=list[SegmentSnapshotSummaryResponse],
    summary="Retrieve immutable snapshot version history for a segment",
)
def get_segment_snapshots(
    segment_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> list[SegmentSnapshotSummaryResponse]:
    rows = list_segment_snapshots(db, principal=principal, segment_id=segment_id)
    return [SegmentSnapshotSummaryResponse.model_validate(r) for r in rows]


@segments_router.get(
    "/{segment_id}/statistics",
    response_model=SegmentStatisticsResponse,
    summary="Compute currency-separated customer and commerce statistics for a segment",
)
def get_segment_stats(
    segment_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> SegmentStatisticsResponse:
    return get_segment_statistics(db, principal=principal, segment_id=segment_id)


@segments_router.post(
    "/{segment_id}/members",
    response_model=StaticMembersMutationResponse,
    status_code=status.HTTP_200_OK,
    summary="Add canonical customers to a static segment (preserving history)",
)
def post_static_members(
    segment_id: uuid.UUID,
    payload: StaticMembersAddRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> StaticMembersMutationResponse:
    return add_static_members(db, principal=principal, segment_id=segment_id, payload=payload)


@segments_router.delete(
    "/{segment_id}/members/{customer_id}",
    response_model=StaticMembersMutationResponse,
    status_code=status.HTTP_200_OK,
    summary="Soft-remove a customer from a static segment (preserves history, no SQL DELETE)",
)
def delete_static_member(
    segment_id: uuid.UUID,
    customer_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    reason: Annotated[str | None, Query(max_length=255)] = None,
) -> StaticMembersMutationResponse:
    return remove_static_member(
        db,
        principal=principal,
        segment_id=segment_id,
        customer_id=customer_id,
        reason=reason,
    )

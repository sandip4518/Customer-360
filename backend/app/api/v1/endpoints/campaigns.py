"""Tenant-isolated Phase 8 Stage 5 REST endpoints for Campaign Management."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.db.session import get_db
from app.schemas.campaigns import (
    CampaignAudienceSnapshotRequest,
    CampaignAudienceSnapshotResponse,
    CampaignCreateRequest,
    CampaignEventCreateRequest,
    CampaignEventResponse,
    CampaignLifecycleRequest,
    CampaignResponse,
    CampaignSummaryResponse,
    CampaignUpdateRequest,
    PaginatedCampaignAudienceResponse,
    PaginatedCampaignEventsResponse,
    PaginatedCampaignsResponse,
)
from app.services.authorization import TenantPrincipal
from app.services.campaign_service import (
    activate_campaign,
    archive_campaign,
    complete_campaign,
    compute_campaign_summary,
    create_campaign,
    get_campaign_detail,
    list_audience,
    list_campaign_events,
    list_campaigns,
    list_customer_campaign_events,
    pause_campaign,
    publish_audience_snapshot,
    record_campaign_event,
    resume_campaign,
    update_campaign,
)

campaigns_router = APIRouter(prefix="/campaigns", tags=["Campaigns"])
customer_campaigns_router = APIRouter(prefix="/customers", tags=["Campaigns"])


@campaigns_router.post(
    "",
    response_model=CampaignResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a draft campaign with sequential org-scoped campaign code",
)
def post_campaign(
    payload: CampaignCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignResponse:
    return CampaignResponse.model_validate(
        create_campaign(db, principal=principal, payload=payload)
    )


@campaigns_router.get(
    "",
    response_model=PaginatedCampaignsResponse,
    summary="List tenant-scoped campaigns with bounded pagination and filters",
)
def get_campaigns(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    campaign_status: Annotated[str | None, Query(alias="status")] = None,
    campaign_type: Annotated[str | None, Query()] = None,
    objective: Annotated[str | None, Query()] = None,
    owner_user_id: Annotated[uuid.UUID | None, Query()] = None,
    target_segment_id: Annotated[uuid.UUID | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedCampaignsResponse:
    return PaginatedCampaignsResponse(
        **list_campaigns(
            db,
            principal=principal,
            status=campaign_status,
            campaign_type=campaign_type,
            objective=objective,
            owner_user_id=owner_user_id,
            target_segment_id=target_segment_id,
            q=q,
            page=page,
            page_size=page_size,
        )
    )


@campaigns_router.get(
    "/{campaign_id}",
    response_model=CampaignResponse,
    summary="Retrieve a single tenant-scoped campaign",
)
def get_campaign(
    campaign_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignResponse:
    return CampaignResponse.model_validate(
        get_campaign_detail(db, principal=principal, campaign_id=campaign_id)
    )


@campaigns_router.patch(
    "/{campaign_id}",
    response_model=CampaignResponse,
    summary="Update campaign metadata (status, code, and org are immutable via PATCH)",
)
def patch_campaign(
    campaign_id: uuid.UUID,
    payload: CampaignUpdateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignResponse:
    return CampaignResponse.model_validate(
        update_campaign(db, principal=principal, campaign_id=campaign_id, payload=payload)
    )


@campaigns_router.post(
    "/{campaign_id}/activate",
    response_model=CampaignResponse,
    summary="Activate a draft campaign (operational state only — no outbound send)",
)
def post_activate_campaign(
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignResponse:
    return CampaignResponse.model_validate(
        activate_campaign(db, principal=principal, campaign_id=campaign_id, payload=payload)
    )


@campaigns_router.post(
    "/{campaign_id}/pause",
    response_model=CampaignResponse,
    summary="Pause an active campaign",
)
def post_pause_campaign(
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignResponse:
    return CampaignResponse.model_validate(
        pause_campaign(db, principal=principal, campaign_id=campaign_id, payload=payload)
    )


@campaigns_router.post(
    "/{campaign_id}/resume",
    response_model=CampaignResponse,
    summary="Resume a paused campaign",
)
def post_resume_campaign(
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignResponse:
    return CampaignResponse.model_validate(
        resume_campaign(db, principal=principal, campaign_id=campaign_id, payload=payload)
    )


@campaigns_router.post(
    "/{campaign_id}/complete",
    response_model=CampaignResponse,
    summary="Complete an active or paused campaign",
)
def post_complete_campaign(
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignResponse:
    return CampaignResponse.model_validate(
        complete_campaign(db, principal=principal, campaign_id=campaign_id, payload=payload)
    )


@campaigns_router.post(
    "/{campaign_id}/archive",
    response_model=CampaignResponse,
    summary="Archive a draft or completed campaign (terminal lifecycle state)",
)
def post_archive_campaign(
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignResponse:
    return CampaignResponse.model_validate(
        archive_campaign(db, principal=principal, campaign_id=campaign_id, payload=payload)
    )


@campaigns_router.get(
    "/{campaign_id}/audience",
    response_model=PaginatedCampaignAudienceResponse,
    summary="List frozen campaign audience members (current or historical snapshot_version)",
)
def get_campaign_audience(
    campaign_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    snapshot_version: Annotated[int | None, Query(ge=1)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedCampaignAudienceResponse:
    return PaginatedCampaignAudienceResponse(
        **list_audience(
            db,
            principal=principal,
            campaign_id=campaign_id,
            snapshot_version=snapshot_version,
            page=page,
            page_size=page_size,
        )
    )


@campaigns_router.post(
    "/{campaign_id}/audience/snapshot",
    response_model=CampaignAudienceSnapshotResponse,
    summary="Freeze a new immutable audience snapshot from a segment snapshot or static list",
)
def post_campaign_audience_snapshot(
    campaign_id: uuid.UUID,
    payload: CampaignAudienceSnapshotRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignAudienceSnapshotResponse:
    return publish_audience_snapshot(
        db, principal=principal, campaign_id=campaign_id, payload=payload
    )


@campaigns_router.get(
    "/{campaign_id}/events",
    response_model=PaginatedCampaignEventsResponse,
    summary="List append-only engagement events recorded for a campaign",
)
def get_campaign_events(
    campaign_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    event_type: Annotated[str | None, Query()] = None,
    customer_id: Annotated[uuid.UUID | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedCampaignEventsResponse:
    return PaginatedCampaignEventsResponse(
        **list_campaign_events(
            db,
            principal=principal,
            campaign_id=campaign_id,
            event_type=event_type,
            customer_id=customer_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
        )
    )


@campaigns_router.post(
    "/{campaign_id}/events",
    response_model=CampaignEventResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a manual append-only campaign engagement event",
)
def post_campaign_event(
    campaign_id: uuid.UUID,
    payload: CampaignEventCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignEventResponse:
    return CampaignEventResponse.model_validate(
        record_campaign_event(db, principal=principal, campaign_id=campaign_id, payload=payload)
    )


@campaigns_router.get(
    "/{campaign_id}/summary",
    response_model=CampaignSummaryResponse,
    summary="Return canonical-deduplicated campaign engagement counts (no ROI/attribution)",
)
def get_campaign_summary(
    campaign_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CampaignSummaryResponse:
    return compute_campaign_summary(db, principal=principal, campaign_id=campaign_id)


@customer_campaigns_router.get(
    "/{customer_id}/campaign-events",
    response_model=PaginatedCampaignEventsResponse,
    summary="List campaign engagement events associated with a canonical customer",
)
def get_customer_campaign_events(
    customer_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    event_type: Annotated[str | None, Query()] = None,
    campaign_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedCampaignEventsResponse:
    return PaginatedCampaignEventsResponse(
        **list_customer_campaign_events(
            db,
            principal=principal,
            customer_id=customer_id,
            event_type=event_type,
            campaign_id=campaign_id,
            page=page,
            page_size=page_size,
        )
    )

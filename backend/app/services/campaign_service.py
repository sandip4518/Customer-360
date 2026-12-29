"""Tenant-scoped Campaign Management, Audience Snapshot, and Event Tracking service.

Enforces:
- Atomic per-organization sequential `campaign_code` via PostgreSQL advisory xact lock.
- Row-level locking (`SELECT ... FOR UPDATE`) + optional `expected_version` optimistic check.
- Controlled lifecycle transitions (no scheduler; start_at/end_at are metadata only):
  draft -> active (/activate), draft -> archived (/archive),
  active -> paused (/pause), active -> completed (/complete),
  paused -> active (/resume), paused -> completed (/complete),
  completed -> archived (/archive). `archived` is terminal; `completed` blocks edits & snapshots.
- Versioned `campaign_audience_members` snapshots frozen from the exact `customer_segments`
  snapshot ID or a static customer list (never silently shifting when live segments refresh).
- Append-only `campaign_events` with explicit duplicate vs conflict handling and zero
  update/delete operations.
- Transparent engagement summaries (`event_count` + `unique_customer_count` only — no fake
  delivery claims, attribution windows, or ROI estimates).
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.analytics.queries.foundation import CANONICAL_CUSTOMER_CTE
from app.core.exceptions import (
    ConflictError,
    ResourceNotFoundError,
    ValidationAppError,
)
from app.core.permissions import Permission
from app.models.campaigns import Campaign, CampaignAudienceMember, CampaignEvent
from app.models.ingestion import SourceSystem
from app.models.ml import CustomerSegment, CustomerSegmentMember
from app.schemas.campaigns import (
    CampaignAudienceSnapshotRequest,
    CampaignAudienceSnapshotResponse,
    CampaignCreateRequest,
    CampaignEventCreateRequest,
    CampaignEventTypeSummary,
    CampaignLifecycleRequest,
    CampaignResponse,
    CampaignSummaryResponse,
    CampaignUpdateRequest,
)
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.interaction_service import (
    resolve_canonical_customer_or_raise,
    validate_active_org_member,
)

CAMPAIGN_EVENT_TYPES: tuple[str, ...] = (
    "sent",
    "delivered",
    "opened",
    "clicked",
    "bounced",
    "unsubscribed",
    "converted",
)

_ALLOWED_STATUSES = frozenset({"draft", "active", "paused", "completed", "archived"})
_ALLOWED_TYPES = frozenset(
    {"email", "sms", "push", "in_app", "web", "direct_mail", "multi_channel", "other"}
)
_ALLOWED_OBJECTIVES = frozenset(
    {
        "acquisition",
        "activation",
        "retention",
        "win_back",
        "cross_sell",
        "upsell",
        "feedback",
        "announcement",
        "other",
    }
)

_SUMMARY_DISCLAIMER = (
    "Counts reflect recorded campaign_events only (canonical customer deduplicated). "
    "Customer 360 does not send outbound messages and does not infer delivery guarantees, "
    "revenue attribution, attribution windows, or ROI."
)


def next_campaign_code(session: Session, *, organization_id: uuid.UUID) -> str:
    """Allocate the next sequential org-scoped campaign code inside the caller's tx."""
    lock_key = f"c360_campaign_code:{organization_id}"
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": lock_key})
    max_num = session.execute(
        text(
            """
            SELECT COALESCE(
                MAX(
                    CASE
                        WHEN campaign_code ~ '^CMP-[0-9]+$'
                        THEN SUBSTRING(campaign_code FROM 5)::BIGINT
                        ELSE 0
                    END
                ),
                0
            )
            FROM campaigns
            WHERE organization_id = :oid
            """
        ),
        {"oid": organization_id},
    ).scalar_one()
    return f"CMP-{int(max_num) + 1:06d}"


def _get_campaign_or_404(
    session: Session,
    *,
    organization_id: uuid.UUID,
    campaign_id: uuid.UUID,
    for_update: bool = False,
) -> Campaign:
    stmt = select(Campaign).where(
        Campaign.id == campaign_id,
        Campaign.organization_id == organization_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    row = session.execute(stmt).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError(message="Campaign not found.")
    return row


def _check_expected_version(campaign: Campaign, expected_version: int | None) -> None:
    if expected_version is not None and campaign.version != expected_version:
        raise ConflictError(
            message=(
                f"Campaign was modified concurrently (expected version {expected_version}, "
                f"current version {campaign.version})."
            ),
            code="VERSION_CONFLICT",
        )


def _assert_mutable_campaign(campaign: Campaign) -> None:
    if campaign.status == "archived":
        raise ConflictError(
            message="Archived campaigns are terminal and cannot be modified.",
            code="CAMPAIGN_ARCHIVED",
        )
    if campaign.status == "completed":
        raise ConflictError(
            message="Completed campaigns cannot be modified or have their audience changed.",
            code="CAMPAIGN_COMPLETED",
        )


def _validate_source_system(
    session: Session, *, organization_id: uuid.UUID, source_system_id: uuid.UUID
) -> None:
    exists = session.execute(
        select(SourceSystem.id).where(
            SourceSystem.id == source_system_id,
            SourceSystem.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if exists is None:
        raise ResourceNotFoundError(message="Source system not found in organization.")


def _get_segment_or_404(
    session: Session, *, organization_id: uuid.UUID, segment_id: uuid.UUID
) -> CustomerSegment:
    seg = session.execute(
        select(CustomerSegment).where(
            CustomerSegment.id == segment_id,
            CustomerSegment.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if seg is None:
        raise ResourceNotFoundError(message="Customer segment not found in organization.")
    return seg


def create_campaign(
    session: Session,
    *,
    principal: TenantPrincipal,
    payload: CampaignCreateRequest,
) -> Campaign:
    require_permission(principal, Permission.CAMPAIGNS_CREATE)
    org_id = principal.organization_id

    if payload.owner_user_id is not None:
        validate_active_org_member(session, organization_id=org_id, user_id=payload.owner_user_id)
    if payload.source_system_id is not None:
        _validate_source_system(
            session, organization_id=org_id, source_system_id=payload.source_system_id
        )

    target_seg_ver: int | None = None
    if payload.target_segment_id is not None:
        seg = _get_segment_or_404(
            session, organization_id=org_id, segment_id=payload.target_segment_id
        )
        if seg.lifecycle_status == "archived":
            raise ConflictError(
                message="Archived segments cannot be assigned to new campaigns.",
                code="SEGMENT_ARCHIVED",
            )
        target_seg_ver = seg.snapshot_version

    campaign_code = next_campaign_code(session, organization_id=org_id)
    campaign = Campaign(
        organization_id=org_id,
        campaign_code=campaign_code,
        name=payload.name,
        description=payload.description,
        campaign_type=payload.campaign_type,
        objective=payload.objective,
        status="draft",
        owner_user_id=payload.owner_user_id,
        created_by_user_id=principal.user_id,
        source_system_id=payload.source_system_id,
        source_record_id=payload.source_record_id,
        target_segment_id=payload.target_segment_id,
        target_segment_snapshot_version=target_seg_ver,
        start_at=payload.start_at,
        end_at=payload.end_at,
        metadata_json=dict(payload.metadata_json),
        version=1,
    )
    try:
        session.add(campaign)
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            message="Campaign with this source_system_id and source_record_id already exists.",
            code="DUPLICATE_CAMPAIGN_SOURCE",
        ) from exc

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="campaign.created",
        resource_type="campaign",
        resource_id=campaign.id,
        metadata={
            "campaign_code": campaign.campaign_code,
            "campaign_type": campaign.campaign_type,
            "objective": campaign.objective,
            "status": campaign.status,
            "has_target_segment": campaign.target_segment_id is not None,
        },
    )
    session.flush()
    session.refresh(campaign)
    session.commit()
    return campaign


def get_campaign_detail(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
) -> Campaign:
    require_permission(principal, Permission.CAMPAIGNS_READ)
    return _get_campaign_or_404(
        session, organization_id=principal.organization_id, campaign_id=campaign_id
    )


def list_campaigns(
    session: Session,
    *,
    principal: TenantPrincipal,
    status: str | None = None,
    campaign_type: str | None = None,
    objective: str | None = None,
    owner_user_id: uuid.UUID | None = None,
    target_segment_id: uuid.UUID | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.CAMPAIGNS_READ)
    filters = [Campaign.organization_id == principal.organization_id]

    if status:
        clean = status.strip().lower()
        if clean not in _ALLOWED_STATUSES:
            raise ValidationAppError(message="Invalid status filter.")
        filters.append(Campaign.status == clean)
    if campaign_type:
        clean_type = campaign_type.strip().lower()
        if clean_type not in _ALLOWED_TYPES:
            raise ValidationAppError(message="Invalid campaign_type filter.")
        filters.append(Campaign.campaign_type == clean_type)
    if objective:
        clean_obj = objective.strip().lower()
        if clean_obj not in _ALLOWED_OBJECTIVES:
            raise ValidationAppError(message="Invalid objective filter.")
        filters.append(Campaign.objective == clean_obj)
    if owner_user_id is not None:
        filters.append(Campaign.owner_user_id == owner_user_id)
    if target_segment_id is not None:
        filters.append(Campaign.target_segment_id == target_segment_id)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        filters.append(or_(Campaign.campaign_code.ilike(pat), Campaign.name.ilike(pat)))

    total = int(
        session.execute(select(func.count()).select_from(Campaign).where(*filters)).scalar_one()
    )
    rows = (
        session.execute(
            select(Campaign)
            .where(*filters)
            .order_by(Campaign.created_at.desc(), Campaign.id.asc())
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


def update_campaign(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    payload: CampaignUpdateRequest,
) -> Campaign:
    require_permission(principal, Permission.CAMPAIGNS_UPDATE)
    campaign = _get_campaign_or_404(
        session, organization_id=principal.organization_id, campaign_id=campaign_id, for_update=True
    )
    _assert_mutable_campaign(campaign)
    _check_expected_version(campaign, payload.expected_version)

    new_start = payload.start_at if "start_at" in payload.model_fields_set else campaign.start_at
    new_end = payload.end_at if "end_at" in payload.model_fields_set else campaign.end_at
    if new_start is not None and new_end is not None and new_end < new_start:
        raise ValidationAppError(message="end_at must be greater than or equal to start_at.")

    if "owner_user_id" in payload.model_fields_set and payload.owner_user_id is not None:
        validate_active_org_member(
            session, organization_id=campaign.organization_id, user_id=payload.owner_user_id
        )

    changed: list[str] = []
    if (
        "name" in payload.model_fields_set
        and payload.name is not None
        and payload.name != campaign.name
    ):
        campaign.name = payload.name
        changed.append("name")
    if "description" in payload.model_fields_set and payload.description != campaign.description:
        campaign.description = payload.description
        changed.append("description")
    if (
        "campaign_type" in payload.model_fields_set
        and payload.campaign_type is not None
        and payload.campaign_type != campaign.campaign_type
    ):
        campaign.campaign_type = payload.campaign_type
        changed.append("campaign_type")
    if (
        "objective" in payload.model_fields_set
        and payload.objective is not None
        and payload.objective != campaign.objective
    ):
        campaign.objective = payload.objective
        changed.append("objective")
    if (
        "owner_user_id" in payload.model_fields_set
        and payload.owner_user_id != campaign.owner_user_id
    ):
        campaign.owner_user_id = payload.owner_user_id
        changed.append("owner_user_id")
    if "start_at" in payload.model_fields_set and payload.start_at != campaign.start_at:
        campaign.start_at = payload.start_at
        changed.append("start_at")
    if "end_at" in payload.model_fields_set and payload.end_at != campaign.end_at:
        campaign.end_at = payload.end_at
        changed.append("end_at")
    if (
        "metadata_json" in payload.model_fields_set
        and payload.metadata_json is not None
        and payload.metadata_json != campaign.metadata_json
    ):
        campaign.metadata_json = dict(payload.metadata_json)
        changed.append("metadata_json")

    if changed:
        campaign.version += 1
        record_audit_event(
            session,
            organization_id=campaign.organization_id,
            actor_user_id=principal.user_id,
            action="campaign.updated",
            resource_type="campaign",
            resource_id=campaign.id,
            metadata={
                "campaign_code": campaign.campaign_code,
                "changed_fields": changed,
                "version": campaign.version,
            },
        )
        session.flush()
        session.refresh(campaign)
        session.commit()
    return campaign


def _transition_campaign(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
    permission: Permission,
    allowed_from: frozenset[str],
    target_status: str,
    action_name: str,
) -> Campaign:
    require_permission(principal, permission)
    campaign = _get_campaign_or_404(
        session, organization_id=principal.organization_id, campaign_id=campaign_id, for_update=True
    )
    _check_expected_version(campaign, payload.expected_version)

    if campaign.status == "archived":
        raise ConflictError(
            message="Archived campaigns are terminal and cannot transition.",
            code="CAMPAIGN_ARCHIVED",
        )
    if campaign.status not in allowed_from:
        raise ConflictError(
            message=(
                f"Campaign in status '{campaign.status}' cannot transition to '{target_status}'."
            ),
            code="INVALID_STATUS_TRANSITION",
        )

    now = datetime.now(tz=UTC)
    old_status = campaign.status
    campaign.status = target_status
    campaign.version += 1
    if action_name in {"activated", "resumed"}:
        campaign.activated_at = campaign.activated_at or now
        campaign.paused_at = None
    elif action_name == "paused":
        campaign.paused_at = now
    elif action_name == "completed":
        campaign.completed_at = now
    elif action_name == "archived":
        campaign.archived_at = now

    record_audit_event(
        session,
        organization_id=campaign.organization_id,
        actor_user_id=principal.user_id,
        action=f"campaign.{action_name}",
        resource_type="campaign",
        resource_id=campaign.id,
        metadata={
            "campaign_code": campaign.campaign_code,
            "from_status": old_status,
            "to_status": target_status,
            "has_reason": bool(payload.reason and payload.reason.strip()),
            "version": campaign.version,
        },
    )
    session.flush()
    session.refresh(campaign)
    session.commit()
    return campaign


def activate_campaign(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
) -> Campaign:
    return _transition_campaign(
        session,
        principal=principal,
        campaign_id=campaign_id,
        payload=payload,
        permission=Permission.CAMPAIGNS_ACTIVATE,
        allowed_from=frozenset({"draft"}),
        target_status="active",
        action_name="activated",
    )


def pause_campaign(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
) -> Campaign:
    return _transition_campaign(
        session,
        principal=principal,
        campaign_id=campaign_id,
        payload=payload,
        permission=Permission.CAMPAIGNS_ACTIVATE,
        allowed_from=frozenset({"active"}),
        target_status="paused",
        action_name="paused",
    )


def resume_campaign(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
) -> Campaign:
    return _transition_campaign(
        session,
        principal=principal,
        campaign_id=campaign_id,
        payload=payload,
        permission=Permission.CAMPAIGNS_ACTIVATE,
        allowed_from=frozenset({"paused"}),
        target_status="active",
        action_name="resumed",
    )


def complete_campaign(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
) -> Campaign:
    return _transition_campaign(
        session,
        principal=principal,
        campaign_id=campaign_id,
        payload=payload,
        permission=Permission.CAMPAIGNS_MANAGE,
        allowed_from=frozenset({"active", "paused"}),
        target_status="completed",
        action_name="completed",
    )


def archive_campaign(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    payload: CampaignLifecycleRequest,
) -> Campaign:
    return _transition_campaign(
        session,
        principal=principal,
        campaign_id=campaign_id,
        payload=payload,
        permission=Permission.CAMPAIGNS_MANAGE,
        allowed_from=frozenset({"draft", "completed"}),
        target_status="archived",
        action_name="archived",
    )


def publish_audience_snapshot(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    payload: CampaignAudienceSnapshotRequest,
) -> CampaignAudienceSnapshotResponse:
    """Freeze a versioned canonical customer audience snapshot for a campaign.

    Reads the exact `source_segment_id` snapshot rows (never silently switches to a
    later refreshed snapshot of the same segment_key), resolves canonical customer IDs
    through `CANONICAL_CUSTOMER_CTE`, excludes unresolved merged stubs and archived
    customers, deduplicates, retires previous campaign snapshot rows (`is_current=false`),
    and persists the new immutable snapshot version atomically.
    """
    require_permission(principal, Permission.CAMPAIGNS_MANAGE_AUDIENCE)
    org_id = principal.organization_id
    campaign = _get_campaign_or_404(
        session, organization_id=org_id, campaign_id=campaign_id, for_update=True
    )
    _assert_mutable_campaign(campaign)
    _check_expected_version(campaign, payload.expected_version)

    source_seg: CustomerSegment | None = None
    source_seg_ver: int | None = None
    candidate_ids: list[uuid.UUID]

    if payload.source_type == "segment_snapshot":
        assert payload.source_segment_id is not None
        source_seg = _get_segment_or_404(
            session, organization_id=org_id, segment_id=payload.source_segment_id
        )
        if source_seg.lifecycle_status == "archived":
            raise ConflictError(
                message="Archived segments cannot be snapshotted into a campaign audience.",
                code="SEGMENT_ARCHIVED",
            )
        source_seg_ver = source_seg.snapshot_version
        member_stmt = select(CustomerSegmentMember.customer_id).where(
            CustomerSegmentMember.organization_id == org_id,
            CustomerSegmentMember.segment_id == source_seg.id,
            CustomerSegmentMember.snapshot_version == source_seg.snapshot_version,
        )
        if source_seg.is_current:
            member_stmt = member_stmt.where(CustomerSegmentMember.is_current.is_(True))
        candidate_ids = list(session.execute(member_stmt).scalars().all())
    else:
        assert payload.customer_ids is not None
        candidate_ids = list(payload.customer_ids)

    canonical_ids: list[uuid.UUID] = []
    seen_canonical: set[uuid.UUID] = set()
    deduplicated_count = 0
    excluded_unresolved = 0
    excluded_archived = 0

    if candidate_ids:
        rows = (
            session.execute(
                text(
                    f"""
                    WITH {CANONICAL_CUSTOMER_CTE}
                    SELECT source_customer_id, canonical_customer_id,
                           is_unresolved_merge, canonical_lifecycle_status
                    FROM canonical_map
                    WHERE source_customer_id = ANY(:req_ids)
                    """
                ),
                {"org_id": org_id, "req_ids": candidate_ids},
            )
            .mappings()
            .all()
        )
        resolved_map = {
            (
                r["source_customer_id"]
                if isinstance(r["source_customer_id"], uuid.UUID)
                else uuid.UUID(str(r["source_customer_id"]))
            ): r
            for r in rows
        }
        missing = [cid for cid in candidate_ids if cid not in resolved_map]
        if missing:
            raise ResourceNotFoundError(
                message=f"{len(missing)} referenced customer(s) not found in organization."
            )

        for raw_cid in candidate_ids:
            info = resolved_map[raw_cid]
            if info["is_unresolved_merge"]:
                excluded_unresolved += 1
                continue
            if str(info["canonical_lifecycle_status"]) == "archived":
                excluded_archived += 1
                continue
            canon_raw = info["canonical_customer_id"]
            canon_cid = canon_raw if isinstance(canon_raw, uuid.UUID) else uuid.UUID(str(canon_raw))
            if canon_cid in seen_canonical:
                deduplicated_count += 1
                continue
            seen_canonical.add(canon_cid)
            canonical_ids.append(canon_cid)

    now = datetime.now(tz=UTC)
    new_ver = campaign.audience_snapshot_version + 1

    # Retire prior current snapshot rows (never DELETE historical audience membership).
    session.execute(
        update(CampaignAudienceMember)
        .where(
            CampaignAudienceMember.organization_id == org_id,
            CampaignAudienceMember.campaign_id == campaign.id,
            CampaignAudienceMember.is_current.is_(True),
        )
        .values(is_current=False)
    )

    provenance_base: dict[str, Any] = {"source_type": payload.source_type}
    if source_seg is not None:
        provenance_base.update(
            {
                "segment_key": source_seg.segment_key,
                "segment_type": source_seg.segment_type,
                "source_segment_id": str(source_seg.id),
                "source_segment_snapshot_version": source_seg_ver,
            }
        )

    for cid in canonical_ids:
        session.add(
            CampaignAudienceMember(
                organization_id=org_id,
                campaign_id=campaign.id,
                customer_id=cid,
                source_segment_id=source_seg.id if source_seg else None,
                source_segment_snapshot_version=source_seg_ver,
                audience_snapshot_version=new_ver,
                is_current=True,
                source_type=payload.source_type,
                provenance_json=dict(provenance_base),
                created_by_user_id=principal.user_id,
                snapshotted_at=now,
            )
        )

    if source_seg is not None:
        campaign.target_segment_id = source_seg.id
        campaign.target_segment_snapshot_version = source_seg_ver
    campaign.audience_snapshot_version = new_ver
    campaign.audience_member_count = len(canonical_ids)
    campaign.audience_published_at = now
    campaign.version += 1

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="campaign.audience_snapshotted",
        resource_type="campaign",
        resource_id=campaign.id,
        metadata={
            "campaign_code": campaign.campaign_code,
            "source_type": payload.source_type,
            "source_segment_id": str(source_seg.id) if source_seg else None,
            "source_segment_snapshot_version": source_seg_ver,
            "audience_snapshot_version": new_ver,
            "member_count": len(canonical_ids),
            "deduplicated_count": deduplicated_count,
            "excluded_unresolved_count": excluded_unresolved,
            "excluded_archived_count": excluded_archived,
            "version": campaign.version,
        },
    )
    session.flush()
    session.refresh(campaign)
    session.commit()
    return CampaignAudienceSnapshotResponse(
        campaign=CampaignResponse.model_validate(campaign),
        snapshot_version=new_ver,
        member_count=len(canonical_ids),
        deduplicated_count=deduplicated_count,
        excluded_unresolved_count=excluded_unresolved,
        excluded_archived_count=excluded_archived,
        source_type=payload.source_type,
        source_segment_id=source_seg.id if source_seg else None,
        source_segment_snapshot_version=source_seg_ver,
    )


def list_audience(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    snapshot_version: int | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.CAMPAIGNS_READ)
    org_id = principal.organization_id
    _get_campaign_or_404(session, organization_id=org_id, campaign_id=campaign_id)

    filters = [
        CampaignAudienceMember.organization_id == org_id,
        CampaignAudienceMember.campaign_id == campaign_id,
    ]
    if snapshot_version is not None:
        filters.append(CampaignAudienceMember.audience_snapshot_version == snapshot_version)
    else:
        filters.append(CampaignAudienceMember.is_current.is_(True))

    total = int(
        session.execute(
            select(func.count()).select_from(CampaignAudienceMember).where(*filters)
        ).scalar_one()
    )
    rows = (
        session.execute(
            select(CampaignAudienceMember)
            .where(*filters)
            .order_by(
                CampaignAudienceMember.audience_snapshot_version.desc(),
                CampaignAudienceMember.snapshotted_at.desc(),
                CampaignAudienceMember.customer_id.asc(),
            )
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


def _find_conflicting_external_event(
    session: Session,
    *,
    organization_id: uuid.UUID,
    campaign_id: uuid.UUID,
    source_system_id: uuid.UUID | None,
    external_event_id: str,
) -> CampaignEvent | None:
    if source_system_id is not None:
        return session.execute(
            select(CampaignEvent).where(
                CampaignEvent.organization_id == organization_id,
                CampaignEvent.source_system_id == source_system_id,
                CampaignEvent.external_event_id == external_event_id,
            )
        ).scalar_one_or_none()
    return session.execute(
        select(CampaignEvent).where(
            CampaignEvent.organization_id == organization_id,
            CampaignEvent.campaign_id == campaign_id,
            CampaignEvent.source_system_id.is_(None),
            CampaignEvent.external_event_id == external_event_id,
        )
    ).scalar_one_or_none()


def record_campaign_event(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    payload: CampaignEventCreateRequest,
) -> CampaignEvent:
    """Append a manual campaign engagement event with explicit dedup/conflict semantics."""
    require_permission(principal, Permission.CAMPAIGNS_CREATE)
    org_id = principal.organization_id
    campaign = _get_campaign_or_404(session, organization_id=org_id, campaign_id=campaign_id)
    if campaign.status == "archived":
        raise ConflictError(
            message="Archived campaigns cannot accept new engagement events.",
            code="CAMPAIGN_ARCHIVED",
        )

    if payload.source_system_id is not None:
        _validate_source_system(
            session, organization_id=org_id, source_system_id=payload.source_system_id
        )

    canonical_cid: uuid.UUID | None = None
    if payload.customer_id is not None:
        canonical_cid = resolve_canonical_customer_or_raise(
            session, organization_id=org_id, customer_id=payload.customer_id
        )

    # Check external_event_id duplicate vs payload conflict.
    if payload.external_event_id is not None:
        existing = _find_conflicting_external_event(
            session,
            organization_id=org_id,
            campaign_id=campaign.id,
            source_system_id=payload.source_system_id,
            external_event_id=payload.external_event_id,
        )
        if existing is not None:
            same_payload = (
                existing.campaign_id == campaign.id
                and existing.customer_id == canonical_cid
                and existing.event_type == payload.event_type
                and existing.occurred_at == payload.occurred_at
            )
            if same_payload:
                raise ConflictError(
                    message="Duplicate external_event_id with identical event payload.",
                    code="DUPLICATE_EXTERNAL_EVENT",
                )
            raise ConflictError(
                message="external_event_id already exists with different event attributes.",
                code="EVENT_ID_CONFLICT",
            )
    else:
        # Manual events without external_event_id still guard exact duplicate tuples.
        dup_stmt = select(CampaignEvent.id).where(
            CampaignEvent.organization_id == org_id,
            CampaignEvent.campaign_id == campaign.id,
            CampaignEvent.event_type == payload.event_type,
            CampaignEvent.occurred_at == payload.occurred_at,
        )
        if canonical_cid is None:
            dup_stmt = dup_stmt.where(CampaignEvent.customer_id.is_(None))
        else:
            dup_stmt = dup_stmt.where(CampaignEvent.customer_id == canonical_cid)
        if session.execute(dup_stmt.limit(1)).scalar_one_or_none() is not None:
            raise ConflictError(
                message="An identical campaign event is already recorded.",
                code="DUPLICATE_CAMPAIGN_EVENT",
            )

    event = CampaignEvent(
        organization_id=org_id,
        campaign_id=campaign.id,
        customer_id=canonical_cid,
        event_type=payload.event_type,
        occurred_at=payload.occurred_at,
        source="manual_api",
        source_system_id=payload.source_system_id,
        external_event_id=payload.external_event_id,
        ingestion_batch_id=None,
        metadata_json=dict(payload.metadata_json),
        created_by_user_id=principal.user_id,
    )
    try:
        session.add(event)
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            message="Campaign event conflicts with an existing external_event_id.",
            code="EVENT_ID_CONFLICT",
        ) from exc

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="campaign_event.recorded",
        resource_type="campaign_event",
        resource_id=event.id,
        metadata={
            "campaign_id": str(campaign.id),
            "campaign_code": campaign.campaign_code,
            "event_type": event.event_type,
            "has_customer": canonical_cid is not None,
            "source": "manual_api",
        },
    )
    session.flush()
    session.refresh(event)
    session.commit()
    return event


def list_campaign_events(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
    event_type: str | None = None,
    customer_id: uuid.UUID | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.CAMPAIGNS_READ)
    require_permission(principal, Permission.CAMPAIGNS_READ_EVENTS)
    org_id = principal.organization_id
    _get_campaign_or_404(session, organization_id=org_id, campaign_id=campaign_id)

    if date_from and date_to and date_from > date_to:
        raise ValidationAppError(message="date_from must be less than or equal to date_to.")

    filters = [
        CampaignEvent.organization_id == org_id,
        CampaignEvent.campaign_id == campaign_id,
    ]
    if event_type:
        clean = event_type.strip().lower()
        if clean not in CAMPAIGN_EVENT_TYPES:
            raise ValidationAppError(message="Invalid event_type filter.")
        filters.append(CampaignEvent.event_type == clean)
    if customer_id is not None:
        canonical_cid = resolve_canonical_customer_or_raise(
            session, organization_id=org_id, customer_id=customer_id
        )
        filters.append(CampaignEvent.customer_id == canonical_cid)
    if date_from is not None:
        dt_from = date_from.replace(tzinfo=UTC) if date_from.tzinfo is None else date_from
        filters.append(CampaignEvent.occurred_at >= dt_from)
    if date_to is not None:
        dt_to = date_to.replace(tzinfo=UTC) if date_to.tzinfo is None else date_to
        filters.append(CampaignEvent.occurred_at <= dt_to)

    total = int(
        session.execute(
            select(func.count()).select_from(CampaignEvent).where(*filters)
        ).scalar_one()
    )
    rows = (
        session.execute(
            select(CampaignEvent)
            .where(*filters)
            .order_by(CampaignEvent.occurred_at.desc(), CampaignEvent.id.asc())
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


def list_customer_campaign_events(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID,
    event_type: str | None = None,
    campaign_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.CUSTOMERS_READ)
    require_permission(principal, Permission.CAMPAIGNS_READ)
    require_permission(principal, Permission.CAMPAIGNS_READ_EVENTS)
    org_id = principal.organization_id

    target = (
        session.execute(
            text(
                f"""
                WITH {CANONICAL_CUSTOMER_CTE}
                SELECT canonical_customer_id, is_unresolved_merge
                FROM canonical_map
                WHERE source_customer_id = :cid
                """
            ),
            {"org_id": org_id, "cid": customer_id},
        )
        .mappings()
        .first()
    )
    if target is None:
        raise ResourceNotFoundError(message="Customer not found in organization.")
    if target["is_unresolved_merge"]:
        return {
            "items": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 0,
        }
    canon_id = target["canonical_customer_id"]
    resolved_ids = list(
        session.execute(
            text(
                f"""
                WITH {CANONICAL_CUSTOMER_CTE}
                SELECT source_customer_id
                FROM canonical_map
                WHERE canonical_customer_id = :canon_id
                  AND NOT is_unresolved_merge
                """
            ),
            {"org_id": org_id, "canon_id": canon_id},
        ).scalars()
    )

    filters = [
        CampaignEvent.organization_id == org_id,
        CampaignEvent.customer_id.in_(resolved_ids),
    ]
    if campaign_id is not None:
        filters.append(CampaignEvent.campaign_id == campaign_id)
    if event_type:
        clean = event_type.strip().lower()
        if clean not in CAMPAIGN_EVENT_TYPES:
            raise ValidationAppError(message="Invalid event_type filter.")
        filters.append(CampaignEvent.event_type == clean)

    total = int(
        session.execute(
            select(func.count()).select_from(CampaignEvent).where(*filters)
        ).scalar_one()
    )
    rows = (
        session.execute(
            select(CampaignEvent)
            .where(*filters)
            .order_by(CampaignEvent.occurred_at.desc(), CampaignEvent.id.asc())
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


def compute_campaign_summary(
    session: Session,
    *,
    principal: TenantPrincipal,
    campaign_id: uuid.UUID,
) -> CampaignSummaryResponse:
    """Return canonical-deduplicated campaign engagement counts (no ROI or attribution)."""
    require_permission(principal, Permission.CAMPAIGNS_READ)
    require_permission(principal, Permission.CAMPAIGNS_READ_EVENTS)
    org_id = principal.organization_id
    campaign = _get_campaign_or_404(session, organization_id=org_id, campaign_id=campaign_id)

    agg_row = (
        session.execute(
            text(
                f"""
                WITH {CANONICAL_CUSTOMER_CTE},
                resolved_events AS (
                    SELECT
                        e.event_type,
                        CASE
                            WHEN e.customer_id IS NULL THEN NULL
                            WHEN cm.is_unresolved_merge THEN NULL
                            ELSE COALESCE(cm.canonical_customer_id, e.customer_id)
                        END AS canon_cid
                    FROM campaign_events e
                    LEFT JOIN canonical_map cm
                      ON cm.source_customer_id = e.customer_id
                    WHERE e.organization_id = :org_id
                      AND e.campaign_id = :campaign_id
                )
                SELECT
                    COUNT(*)::INT AS total_events,
                    COUNT(DISTINCT canon_cid)::INT AS distinct_customers,
                    COUNT(*) FILTER (WHERE canon_cid IS NULL)::INT AS unresolved_customer_events
                FROM resolved_events
                """
            ),
            {"org_id": org_id, "campaign_id": campaign.id},
        )
        .mappings()
        .one()
    )

    type_rows = (
        session.execute(
            text(
                f"""
                WITH {CANONICAL_CUSTOMER_CTE},
                resolved_events AS (
                    SELECT
                        e.event_type,
                        CASE
                            WHEN e.customer_id IS NULL THEN NULL
                            WHEN cm.is_unresolved_merge THEN NULL
                            ELSE COALESCE(cm.canonical_customer_id, e.customer_id)
                        END AS canon_cid
                    FROM campaign_events e
                    LEFT JOIN canonical_map cm
                      ON cm.source_customer_id = e.customer_id
                    WHERE e.organization_id = :org_id
                      AND e.campaign_id = :campaign_id
                )
                SELECT
                    event_type,
                    COUNT(*)::INT AS event_count,
                    COUNT(DISTINCT canon_cid)::INT AS unique_customer_count
                FROM resolved_events
                GROUP BY event_type
                """
            ),
            {"org_id": org_id, "campaign_id": campaign.id},
        )
        .mappings()
        .all()
    )
    by_type = {
        str(r["event_type"]): (int(r["event_count"]), int(r["unique_customer_count"]))
        for r in type_rows
    }
    breakdown = [
        CampaignEventTypeSummary(
            event_type=etype,
            event_count=by_type.get(etype, (0, 0))[0],
            unique_customer_count=by_type.get(etype, (0, 0))[1],
        )
        for etype in CAMPAIGN_EVENT_TYPES
    ]
    total_events = int(agg_row["total_events"])
    return CampaignSummaryResponse(
        campaign_id=campaign.id,
        campaign_code=campaign.campaign_code,
        status=campaign.status,
        availability="available" if total_events > 0 else "insufficient_data",
        audience_snapshot_version=campaign.audience_snapshot_version,
        audience_member_count=campaign.audience_member_count,
        total_events=total_events,
        distinct_customers=int(agg_row["distinct_customers"]),
        unresolved_customer_events=int(agg_row["unresolved_customer_events"]),
        breakdown=breakdown,
        disclaimer=_SUMMARY_DISCLAIMER,
    )

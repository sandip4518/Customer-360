"""Unified Phase 8 Stage 2 customer segmentation lifecycle & snapshot service.

Supports four segment types on the evolved `customer_segments` and `customer_segment_members`
tables with forced RLS, composite tenant FKs, immutable snapshot versioning, and audit logging:
- `ml_kmeans` (reuses Phase 7 registry, model loader, Stage 3 dataset builder & Stage 4 predict)
- `rfm` (reuses Phase 6 `_compute_scored_rfm` with explicit configurable criteria)
- `rule` (reuses `segment_rule_engine` safe parameterized AST compiler)
- `static` (curated canonical customer lists preserving membership history)
"""

from __future__ import annotations

import hashlib
import math
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from customer360_ml.contracts.status import DataReadinessStatus, DatasetProvenance
from customer360_ml.features.customer_features import (
    CustomerRecord,
    OrderRecord,
    TransactionRecord,
)
from customer360_ml.features.dataset_builder import build_segmentation_dataset
from customer360_ml.features.temporal_features import TemporalWindow
from customer360_ml.prediction import InferenceStatus
from customer360_ml.segmentation.kmeans import predict_kmeans_segments
from sqlalchemy import asc, desc, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.analytics.queries.foundation import (
    CANONICAL_CUSTOMER_CTE,
    ELIGIBLE_ORDERS_CTE,
    PREAGG_ORDER_REFUNDS_CTE,
)
from app.analytics.services.analytics_service import _compute_scored_rfm
from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    ConflictError,
    ResourceNotFoundError,
    ValidationAppError,
)
from app.core.permissions import Permission
from app.models.commerce import Order, Transaction
from app.models.customer import Customer
from app.models.ml import CustomerSegment, CustomerSegmentMember, MLModel
from app.schemas.segments import (
    RfmSegmentDefinition,
    RuleSegmentDefinition,
    SegmentCreateRequest,
    SegmentCurrencyStatistics,
    SegmentRefreshRequest,
    SegmentRefreshResponse,
    SegmentStatisticsResponse,
    SegmentUpdateRequest,
    StaticMembersAddRequest,
    StaticMembersMutationResponse,
    UnifiedSegmentResponse,
)
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.ml_model_loader import (
    LoadedProductionModel,
    ModelLoadFailure,
    resolve_and_load_production_model,
)
from app.services.segment_rule_engine import evaluate_rule_segment

# Internal service-layer type alias (never exposed on HTTP routes or schemas).
_ModelResolverFn = Callable[..., LoadedProductionModel | ModelLoadFailure]

_SORT_COLUMN_MAP = {
    "segment_key": CustomerSegment.segment_key,
    "display_name": CustomerSegment.display_name,
    "segment_type": CustomerSegment.segment_type,
    "member_count": CustomerSegment.member_count,
    "snapshot_version": CustomerSegment.snapshot_version,
    "last_refreshed_at": CustomerSegment.last_refreshed_at,
    "created_at": CustomerSegment.created_at,
    "updated_at": CustomerSegment.updated_at,
}


def _segment_advisory_lock_key(organization_id: uuid.UUID, segment_key: str) -> int:
    digest = hashlib.sha256(f"seg_refresh:{organization_id}:{segment_key}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _ml_artifacts_root(settings: Settings) -> Path:
    raw = Path(settings.ML_ARTIFACTS_DIR)
    if not raw.is_absolute():
        backend_root = Path(__file__).resolve().parents[2]
        raw = backend_root / raw
    return raw


def _get_segment_or_404(
    session: Session,
    *,
    organization_id: uuid.UUID,
    segment_id: uuid.UUID,
) -> CustomerSegment:
    seg = session.execute(
        select(CustomerSegment).where(
            CustomerSegment.id == segment_id,
            CustomerSegment.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if seg is None:
        raise ResourceNotFoundError(message="Customer segment not found.")
    return seg


def _resolve_canonical_customer_ids(
    session: Session,
    *,
    organization_id: uuid.UUID,
    requested_ids: list[uuid.UUID],
) -> tuple[list[uuid.UUID], int]:
    """Resolve org-scoped IDs via Phase 6 `CANONICAL_CUSTOMER_CTE` (zero duplicated identity logic).

    Raises ResourceNotFoundError if any requested ID does not exist in this organization.
    Raises ValidationAppError if a merged stub cannot resolve cleanly (cycle/depth/missing target).
    Returns deduplicated canonical UUIDs and the count resolved from merged stubs.
    """
    unique_req = list(dict.fromkeys(requested_ids))
    if not unique_req:
        return [], 0

    sql = text(
        f"""
        WITH {CANONICAL_CUSTOMER_CTE}
        SELECT
            source_customer_id,
            canonical_customer_id,
            canonical_lifecycle_status,
            is_unresolved_merge
        FROM canonical_map
        WHERE source_customer_id = ANY(:req_ids)
        """
    )
    rows = session.execute(sql, {"org_id": organization_id, "req_ids": unique_req}).mappings().all()
    found_map = {r["source_customer_id"]: r for r in rows}

    missing = [str(cid) for cid in unique_req if cid not in found_map]
    if missing:
        raise ResourceNotFoundError(
            message="One or more referenced customers were not found in this organization."
        )

    canonical_out: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    resolved_from_merged = 0
    for cid in unique_req:
        row = found_map[cid]
        if row["is_unresolved_merge"]:
            raise ValidationAppError(
                message="Customer has an unresolved merge chain and cannot be added to a segment."
            )
        canon_status = str(row["canonical_lifecycle_status"])
        if canon_status == "archived":
            raise ValidationAppError(
                message="Archived customers cannot be added to active segment memberships."
            )
        canon_id: uuid.UUID = row["canonical_customer_id"]
        if canon_id != cid:
            resolved_from_merged += 1
        if canon_id not in seen:
            seen.add(canon_id)
            canonical_out.append(canon_id)
    return canonical_out, resolved_from_merged


def _raise_model_failure(failure: ModelLoadFailure) -> None:
    if failure.status == InferenceStatus.MODEL_UNAVAILABLE:
        raise AppError(
            code="MODEL_UNAVAILABLE",
            message=failure.message,
            status_code=503,
            details=[{"reason": failure.message}],
        )
    if failure.status == InferenceStatus.FEATURE_SCHEMA_MISMATCH:
        raise AppError(
            code="FEATURE_SCHEMA_MISMATCH",
            message=failure.message,
            status_code=409,
            details=[{"reason": failure.message}],
        )
    if failure.status == InferenceStatus.INVALID_CURRENCY:
        raise AppError(
            code="INVALID_CURRENCY",
            message=failure.message,
            status_code=422,
            details=[{"reason": failure.message}],
        )
    raise AppError(
        code="ARTIFACT_INTEGRITY_FAILURE",
        message=failure.message,
        status_code=500,
        details=[{"reason": failure.message}],
    )


def _evaluate_ml_kmeans_members(
    session: Session,
    *,
    organization_id: uuid.UUID,
    model_id: uuid.UUID | None,
    cluster_id: int,
    currency_code: str | None,
    observation_cutoff: datetime,
    settings: Settings,
    _model_resolver: _ModelResolverFn | None = None,
) -> tuple[
    MLModel | None, list[uuid.UUID], dict[uuid.UUID, dict[str, Any]], dict[str, Any], str | None
]:
    """Load eligible production K-Means model and assign canonical customers <= cutoff."""
    resolver = _model_resolver or resolve_and_load_production_model
    loaded = resolver(
        session,
        organization_id=organization_id,
        model_type="kmeans_segmentation",
        storage_root=_ml_artifacts_root(settings),
        cache_max_items=settings.ML_MODEL_CACHE_MAX_ITEMS,
        currency_code=currency_code,
        requested_model_id=model_id,
    )
    if isinstance(loaded, ModelLoadFailure):
        _raise_model_failure(loaded)
        raise AssertionError("unreachable")

    model = loaded.model
    effective_currency = currency_code or model.currency_code
    if not effective_currency:
        row = session.execute(
            text("SELECT default_currency FROM organizations WHERE id = :org_id"),
            {"org_id": organization_id},
        ).scalar_one_or_none()
        effective_currency = str(row).strip().upper() if row else "USD"

    lookback_days = int(model.hyperparameters_json.get("lookback_days", 365))
    window = TemporalWindow.for_observation(cutoff=observation_cutoff, lookback_days=lookback_days)

    db_customers = (
        session.execute(
            select(Customer).where(
                Customer.organization_id == organization_id,
                Customer.first_seen_at <= observation_cutoff,
            )
        )
        .scalars()
        .all()
    )
    db_orders = (
        session.execute(
            select(Order).where(
                Order.organization_id == organization_id,
                Order.ordered_at <= observation_cutoff,
            )
        )
        .scalars()
        .all()
    )
    db_tx = (
        session.execute(
            select(Transaction).where(
                Transaction.organization_id == organization_id,
                Transaction.occurred_at <= observation_cutoff,
            )
        )
        .scalars()
        .all()
    )

    customers = [
        CustomerRecord(
            customer_id=str(c.id),
            organization_id=str(c.organization_id),
            lifecycle_status=c.lifecycle_status,
            first_seen_at=c.first_seen_at,
            merged_into_customer_id=(
                str(c.merged_into_customer_id) if c.merged_into_customer_id else None
            ),
        )
        for c in db_customers
    ]
    orders = [
        OrderRecord(
            order_id=str(o.id),
            organization_id=str(o.organization_id),
            customer_id=str(o.customer_id),
            source_system_id=str(o.source_system_id),
            external_order_id=o.external_order_id,
            order_status=o.order_status,
            currency_code=o.currency_code,
            total_amount=o.total_amount,
            ordered_at=o.ordered_at,
        )
        for o in db_orders
    ]
    txs = [
        TransactionRecord(
            transaction_id=str(t.id),
            organization_id=str(t.organization_id),
            customer_id=str(t.customer_id),
            source_system_id=str(t.source_system_id),
            external_transaction_id=t.external_transaction_id,
            transaction_type=t.transaction_type,
            status=t.status,
            currency_code=t.currency_code,
            amount=t.amount,
            occurred_at=t.occurred_at,
            order_id=str(t.order_id) if t.order_id else None,
        )
        for t in db_tx
    ]

    built = build_segmentation_dataset(
        dataset_id=f"seg_refresh_{model.id}_{observation_cutoff.date().isoformat()}",
        organization_id=str(organization_id),
        currency_code=effective_currency,
        window=window,
        customers=customers,
        orders=orders,
        transactions=txs,
        provenance=DatasetProvenance.PRODUCTION,
        min_customers=1,
    )
    if (
        built.validation.readiness_status != DataReadinessStatus.READY
        or not built.dataset.customer_ids
    ):
        return (
            model,
            [],
            {},
            {"model_version": model.version, "cluster_id": cluster_id},
            "Insufficient eligible purchasing customers to compute ML segment memberships.",
        )

    batch = predict_kmeans_segments(
        loaded.pipeline,
        built.dataset,
        model_id=str(model.id),
        model_version=model.version,
    )
    matched: list[uuid.UUID] = []
    meta_map: dict[uuid.UUID, dict[str, Any]] = {}
    for rec in batch.predictions:
        if int(rec.prediction_value) == cluster_id:
            cid = uuid.UUID(rec.customer_id)
            matched.append(cid)
            meta_map[cid] = {
                "model_version": model.version,
                "cluster_label": f"cluster_{cluster_id}",
                "observation_cutoff": observation_cutoff.isoformat(),
            }
    profile = {
        "model_version": model.version,
        "cluster_id": cluster_id,
        "cluster_label": f"cluster_{cluster_id}",
        "scored_population": len(batch.predictions),
        "currency_code": effective_currency,
        "observation_cutoff": observation_cutoff.isoformat(),
    }
    return model, matched, meta_map, profile, None


def _evaluate_rfm_members(
    session: Session,
    *,
    organization_id: uuid.UUID,
    definition: RfmSegmentDefinition,
    as_of: datetime,
) -> tuple[list[uuid.UUID], dict[uuid.UUID, dict[str, Any]], dict[str, Any]]:
    """Reuse Phase 6 `_compute_scored_rfm` strictly with explicit business range criteria."""
    window_start = (
        as_of - timedelta(days=definition.lookback_days)
        if definition.lookback_days is not None
        else None
    )
    target_currency, scored_rows, methods, effective_as_of, _ = _compute_scored_rfm(
        session,
        organization_id=organization_id,
        start_at=window_start,
        end_at=as_of,
        currency=definition.currency_code,
    )
    matched: list[uuid.UUID] = []
    meta_map: dict[uuid.UUID, dict[str, Any]] = {}
    for row in scored_rows:
        if definition.recency_min is not None and row.recency_days < definition.recency_min:
            continue
        if definition.recency_max is not None and row.recency_days > definition.recency_max:
            continue
        if definition.frequency_min is not None and row.frequency < definition.frequency_min:
            continue
        if definition.frequency_max is not None and row.frequency > definition.frequency_max:
            continue
        if definition.monetary_min is not None and row.monetary < definition.monetary_min:
            continue
        if definition.monetary_max is not None and row.monetary > definition.monetary_max:
            continue
        if definition.r_score_min is not None and row.r_score < definition.r_score_min:
            continue
        if definition.r_score_max is not None and row.r_score > definition.r_score_max:
            continue
        if definition.f_score_min is not None and row.f_score < definition.f_score_min:
            continue
        if definition.f_score_max is not None and row.f_score > definition.f_score_max:
            continue
        if definition.m_score_min is not None and row.m_score < definition.m_score_min:
            continue
        if definition.m_score_max is not None and row.m_score > definition.m_score_max:
            continue
        matched.append(row.customer_id)
        meta_map[row.customer_id] = {
            "currency_code": target_currency,
            "recency_days": row.recency_days,
            "frequency": row.frequency,
            "monetary": str(row.monetary),
            "r_score": row.r_score,
            "f_score": row.f_score,
            "m_score": row.m_score,
            "rfm_code": row.rfm_code,
        }
    profile = {
        "currency_code": target_currency,
        "scoring_methods": methods,
        "scored_population": len(scored_rows),
        "observation_cutoff": effective_as_of.isoformat(),
    }
    return matched, meta_map, profile


def _validate_ml_model_for_segment_create(
    session: Session,
    *,
    organization_id: uuid.UUID,
    model_id: uuid.UUID,
) -> MLModel:
    model = session.execute(
        select(MLModel).where(
            MLModel.id == model_id,
            MLModel.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if model is None:
        raise ResourceNotFoundError(message="Referenced segmentation ML model not found.")
    if model.model_type != "kmeans_segmentation":
        raise ValidationAppError(
            message="ml_kmeans segments require a model with type 'kmeans_segmentation'."
        )
    if model.status != "trained":
        raise ConflictError(
            message=f"Model '{model.version}' is not trained (status='{model.status}').",
            code="MODEL_NOT_TRAINED",
        )
    if model.dataset_provenance != "production":
        raise ConflictError(
            message=(
                f"Models with provenance '{model.dataset_provenance}' may never back "
                "production customer segments."
            ),
            code="SYNTHETIC_MODEL_ACTIVATION_FORBIDDEN",
        )
    return model


def create_segment(
    session: Session,
    *,
    principal: TenantPrincipal,
    payload: SegmentCreateRequest,
) -> CustomerSegment:
    """Create a new segment definition (`ml_kmeans`, `rfm`, `rule`, or `static`)."""
    require_permission(principal, Permission.SEGMENTS_CREATE)
    org_id = principal.organization_id

    model: MLModel | None = None
    if payload.segment_type == "ml_kmeans":
        assert payload.model_id is not None
        model = _validate_ml_model_for_segment_create(
            session, organization_id=org_id, model_id=payload.model_id
        )

    canonical_initial: list[uuid.UUID] = []
    if payload.segment_type == "static" and payload.initial_customer_ids:
        require_permission(principal, Permission.SEGMENTS_MEMBERS_MANAGE)
        canonical_initial, _ = _resolve_canonical_customer_ids(
            session,
            organization_id=org_id,
            requested_ids=payload.initial_customer_ids,
        )

    now = datetime.now(UTC)
    seg = CustomerSegment(
        organization_id=org_id,
        model_id=model.id if model is not None else None,
        segment_type=payload.segment_type,
        segment_key=payload.segment_key,
        display_name=payload.display_name.strip() if payload.display_name else None,
        description=payload.description.strip() if payload.description else None,
        definition_json=payload.definition,
        segment_profile_json=(
            {"model_version": model.version, "cluster_id": payload.cluster_id}
            if model is not None
            else {}
        ),
        currency_code=payload.currency_code or (model.currency_code if model is not None else None),
        snapshot_version=1,
        is_current=True,
        is_active=payload.lifecycle_status == "active",
        lifecycle_status=payload.lifecycle_status,
        member_count=len(canonical_initial),
        last_refreshed_at=now if payload.segment_type == "static" and canonical_initial else None,
        created_by_user_id=principal.user_id,
        updated_by_user_id=principal.user_id,
    )
    session.add(seg)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            message=f"A current segment with key '{payload.segment_key}' already exists.",
            code="SEGMENT_DUPLICATE",
        ) from exc

    if canonical_initial:
        for cid in canonical_initial:
            session.add(
                CustomerSegmentMember(
                    organization_id=org_id,
                    segment_id=seg.id,
                    model_id=None,
                    customer_id=cid,
                    snapshot_version=1,
                    is_current=True,
                    source_type="static",
                    added_by_user_id=principal.user_id,
                    assignment_metadata_json={"source": "initial_create"},
                    assigned_at=now,
                )
            )
        session.flush()

    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="segment.created",
        resource_type="customer_segment",
        resource_id=seg.id,
        metadata={
            "segment_key": seg.segment_key,
            "segment_type": seg.segment_type,
            "snapshot_version": seg.snapshot_version,
            "initial_member_count": len(canonical_initial),
        },
    )
    session.flush()
    session.refresh(seg)
    session.commit()
    return seg


def list_unified_segments(
    session: Session,
    *,
    principal: TenantPrincipal,
    segment_type: str | None = None,
    lifecycle_status: str | None = None,
    currency_code: str | None = None,
    include_historical: bool = False,
    q: str | None = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.SEGMENTS_READ)
    sort_col = _SORT_COLUMN_MAP.get(sort_by)
    if sort_col is None:
        allowed = ", ".join(sorted(_SORT_COLUMN_MAP))
        raise ValidationAppError(message=f"Invalid sort_by '{sort_by}'. Allowed: {allowed}.")
    order_dir = sort_order.strip().lower()
    if order_dir not in {"asc", "desc"}:
        raise ValidationAppError(message="sort_order must be 'asc' or 'desc'.")

    filters = [CustomerSegment.organization_id == principal.organization_id]
    if not include_historical:
        filters.append(CustomerSegment.is_current.is_(True))
    if segment_type:
        filters.append(CustomerSegment.segment_type == segment_type.strip().lower())
    if lifecycle_status:
        filters.append(CustomerSegment.lifecycle_status == lifecycle_status.strip().lower())
    if currency_code:
        filters.append(CustomerSegment.currency_code == currency_code.strip().upper())
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                CustomerSegment.segment_key.ilike(pattern),
                CustomerSegment.display_name.ilike(pattern),
                CustomerSegment.description.ilike(pattern),
            )
        )

    total = int(
        session.execute(
            select(func.count()).select_from(CustomerSegment).where(*filters)
        ).scalar_one()
    )
    order_expr = asc(sort_col) if order_dir == "asc" else desc(sort_col)
    rows = (
        session.execute(
            select(CustomerSegment)
            .where(*filters)
            .order_by(order_expr, CustomerSegment.segment_key.asc())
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


def get_segment_detail(
    session: Session,
    *,
    principal: TenantPrincipal,
    segment_id: uuid.UUID,
) -> CustomerSegment:
    require_permission(principal, Permission.SEGMENTS_READ)
    return _get_segment_or_404(
        session, organization_id=principal.organization_id, segment_id=segment_id
    )


def update_segment(
    session: Session,
    *,
    principal: TenantPrincipal,
    segment_id: uuid.UUID,
    payload: SegmentUpdateRequest,
) -> CustomerSegment:
    """Update segment metadata, business definition, or lifecycle status."""
    require_permission(principal, Permission.SEGMENTS_UPDATE)
    seg = _get_segment_or_404(
        session, organization_id=principal.organization_id, segment_id=segment_id
    )

    if payload.lifecycle_status == "archived" or seg.lifecycle_status == "archived":
        require_permission(principal, Permission.SEGMENTS_MANAGE)
    if seg.segment_type == "ml_kmeans" and payload.definition is not None:
        raise ValidationAppError(
            message="ML K-Means segment definitions are immutable; create or refresh via ML model."
        )
    if not seg.is_current and payload.definition is not None:
        raise ConflictError(
            message="Historical snapshots are immutable; update the current snapshot instead.",
            code="SEGMENT_SNAPSHOT_IMMUTABLE",
        )

    changed_fields: list[str] = []
    if payload.display_name is not None:
        seg.display_name = payload.display_name.strip() or None
        changed_fields.append("display_name")
    if payload.description is not None:
        seg.description = payload.description.strip() or None
        changed_fields.append("description")
    if payload.definition is not None:
        if seg.segment_type == "rfm":
            parsed_rfm = RfmSegmentDefinition.model_validate(
                {
                    **payload.definition,
                    "currency_code": (
                        payload.currency_code
                        or payload.definition.get("currency_code")
                        or seg.currency_code
                    ),
                }
            )
            seg.definition_json = parsed_rfm.model_dump(mode="json")
            seg.currency_code = parsed_rfm.currency_code
        elif seg.segment_type == "rule":
            parsed_rule = RuleSegmentDefinition.model_validate(payload.definition)
            seg.definition_json = parsed_rule.model_dump(mode="json")
            if parsed_rule.currency_code:
                seg.currency_code = parsed_rule.currency_code
        else:
            if set(payload.definition.keys()) - {"version", "notes"}:
                raise ValidationAppError(
                    message="static segment definition accepts only optional version/notes."
                )
            seg.definition_json = {"version": "1.0", **payload.definition}
        changed_fields.append("definition_json")
    elif payload.currency_code is not None and seg.segment_type != "ml_kmeans":
        if seg.segment_type == "rule":
            RuleSegmentDefinition.model_validate(
                {**seg.definition_json, "currency_code": payload.currency_code}
            )
        seg.currency_code = payload.currency_code
        changed_fields.append("currency_code")

    if payload.lifecycle_status is not None:
        seg.lifecycle_status = payload.lifecycle_status
        seg.is_active = payload.lifecycle_status == "active"
        changed_fields.append("lifecycle_status")
    elif payload.is_active is not None:
        seg.is_active = payload.is_active
        changed_fields.append("is_active")

    seg.updated_by_user_id = principal.user_id
    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="segment.updated",
        resource_type="customer_segment",
        resource_id=seg.id,
        metadata={
            "segment_key": seg.segment_key,
            "changed_fields": changed_fields,
        },
    )
    session.flush()
    session.refresh(seg)
    session.commit()
    return seg


def refresh_segment(
    session: Session,
    *,
    principal: TenantPrincipal,
    segment_id: uuid.UUID,
    payload: SegmentRefreshRequest,
    settings: Settings,
    _model_resolver: _ModelResolverFn | None = None,
) -> SegmentRefreshResponse:
    """Atomically compute and publish a new immutable snapshot version.

    Guarantees that if evaluation or validation fails, the previous current snapshot and all of
    its current memberships remain intact. Distinguishes snapshot retirement (`is_current=false`,
    `removed_at=NULL` for retained members) from actual membership removal (`removed_at=now` only
    for customers absent from the newly published snapshot).

    Note: `_model_resolver` is strictly an internal testability seam and is never exposed by
    any FastAPI route; production API execution always uses `resolve_and_load_production_model`.
    """
    require_permission(principal, Permission.SEGMENTS_REFRESH)
    org_id = principal.organization_id
    base = _get_segment_or_404(session, organization_id=org_id, segment_id=segment_id)

    if base.lifecycle_status == "archived":
        raise ConflictError(
            message="Archived segments cannot be refreshed.",
            code="SEGMENT_ARCHIVED",
        )

    # Serialize concurrent refreshes per (organization_id, segment_key).
    lock_key = _segment_advisory_lock_key(org_id, base.segment_key)
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})

    # Fetch the latest current row under lock.
    current_seg = (
        session.execute(
            select(CustomerSegment)
            .where(
                CustomerSegment.organization_id == org_id,
                CustomerSegment.segment_key == base.segment_key,
                CustomerSegment.segment_type == base.segment_type,
                CustomerSegment.is_current.is_(True),
            )
            .order_by(CustomerSegment.snapshot_version.desc(), CustomerSegment.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        .scalars()
        .first()
    )
    if current_seg is None:
        current_seg = base

    as_of = payload.observation_cutoff or datetime.now(UTC)
    as_of = as_of.replace(tzinfo=UTC) if as_of.tzinfo is None else as_of.astimezone(UTC)

    matched_ids: list[uuid.UUID]
    member_meta: dict[uuid.UUID, dict[str, Any]] = {}
    new_profile: dict[str, Any] = {}
    new_model_id: uuid.UUID | None = None
    insufficient_msg: str | None = None

    if current_seg.segment_type == "ml_kmeans":
        cluster_id = int(current_seg.definition_json.get("cluster_id", 0))
        loaded_model, matched_ids, member_meta, new_profile, insufficient_msg = (
            _evaluate_ml_kmeans_members(
                session,
                organization_id=org_id,
                model_id=payload.model_id,
                cluster_id=cluster_id,
                currency_code=current_seg.currency_code,
                observation_cutoff=as_of,
                settings=settings,
                _model_resolver=_model_resolver,
            )
        )
        if insufficient_msg is not None or loaded_model is None:
            session.rollback()
            return SegmentRefreshResponse(
                segment=UnifiedSegmentResponse.model_validate(current_seg),
                previous_segment_id=current_seg.id,
                previous_member_count=current_seg.member_count,
                added_count=0,
                removed_count=0,
                retained_count=current_seg.member_count,
                status="insufficient_data",
                message=insufficient_msg or "Insufficient data for ML segment refresh.",
            )
        existing_ml_snap = session.execute(
            select(CustomerSegment.id).where(
                CustomerSegment.organization_id == org_id,
                CustomerSegment.model_id == loaded_model.id,
                CustomerSegment.segment_key == current_seg.segment_key,
            )
        ).scalar_one_or_none()
        if existing_ml_snap is not None:
            raise ConflictError(
                message=(
                    f"Segment '{current_seg.segment_key}' already has an immutable snapshot "
                    f"for model version '{loaded_model.version}'."
                ),
                code="SEGMENT_SNAPSHOT_EXISTS",
            )
        new_model_id = loaded_model.id
    elif current_seg.segment_type == "rfm":
        rfm_def = RfmSegmentDefinition.model_validate(current_seg.definition_json)
        matched_ids, member_meta, new_profile = _evaluate_rfm_members(
            session, organization_id=org_id, definition=rfm_def, as_of=as_of
        )
    elif current_seg.segment_type == "rule":
        rule_def = RuleSegmentDefinition.model_validate(current_seg.definition_json)
        window_start = (
            as_of - timedelta(days=rule_def.lookback_days)
            if rule_def.lookback_days is not None
            else None
        )
        matched_ids = evaluate_rule_segment(
            session,
            organization_id=org_id,
            definition=rule_def,
            as_of=as_of,
            window_start=window_start,
        )
        new_profile = {
            "rule_version": rule_def.version,
            "observation_cutoff": as_of.isoformat(),
            "currency_code": rule_def.currency_code,
        }
    else:
        # Static refresh snapshots all currently active canonical members.
        prior_static_ids = list(
            session.execute(
                select(CustomerSegmentMember.customer_id).where(
                    CustomerSegmentMember.organization_id == org_id,
                    CustomerSegmentMember.segment_id == current_seg.id,
                    CustomerSegmentMember.is_current.is_(True),
                )
            )
            .scalars()
            .all()
        )
        if prior_static_ids:
            # Resolve merged stubs & drop archived customers automatically.
            sql = text(
                f"""
                WITH {CANONICAL_CUSTOMER_CTE}
                SELECT DISTINCT canonical_customer_id
                FROM canonical_map
                WHERE source_customer_id = ANY(:req_ids)
                  AND NOT is_unresolved_merge
                  AND canonical_lifecycle_status <> 'archived'
                ORDER BY canonical_customer_id
                """
            )
            matched_ids = [
                r
                for r in session.execute(
                    sql, {"org_id": org_id, "req_ids": prior_static_ids}
                ).scalars()
            ]
        else:
            matched_ids = []
        new_profile = {"snapshot_mode": "static_canonical_carry_forward"}

    # Deduplicate and compute diff against previous current snapshot.
    dedup_new = list(dict.fromkeys(matched_ids))
    new_set = set(dedup_new)
    prev_member_ids = set(
        session.execute(
            select(CustomerSegmentMember.customer_id).where(
                CustomerSegmentMember.organization_id == org_id,
                CustomerSegmentMember.segment_id == current_seg.id,
                CustomerSegmentMember.is_current.is_(True),
            )
        )
        .scalars()
        .all()
    )
    departed_ids = prev_member_ids - new_set
    retained_ids = prev_member_ids & new_set
    added_count = len(new_set - prev_member_ids)
    removed_count = len(departed_ids)
    retained_count = len(retained_ids)

    max_ver = int(
        session.execute(
            select(func.coalesce(func.max(CustomerSegment.snapshot_version), 0)).where(
                CustomerSegment.organization_id == org_id,
                CustomerSegment.segment_key == current_seg.segment_key,
                CustomerSegment.segment_type == current_seg.segment_type,
            )
        ).scalar_one()
    )
    new_ver = max_ver + 1
    now = datetime.now(UTC)

    try:
        # Create new snapshot row as non-current first so partial unique index stays satisfied.
        new_seg = CustomerSegment(
            organization_id=org_id,
            model_id=new_model_id,
            segment_type=current_seg.segment_type,
            segment_key=current_seg.segment_key,
            display_name=current_seg.display_name,
            description=current_seg.description,
            definition_json=current_seg.definition_json,
            segment_profile_json=new_profile,
            currency_code=current_seg.currency_code,
            snapshot_version=new_ver,
            is_current=False,
            is_active=current_seg.is_active,
            lifecycle_status=current_seg.lifecycle_status,
            member_count=len(dedup_new),
            last_refreshed_at=now,
            created_by_user_id=principal.user_id,
            updated_by_user_id=principal.user_id,
        )
        session.add(new_seg)
        session.flush()

        for cid in dedup_new:
            session.add(
                CustomerSegmentMember(
                    organization_id=org_id,
                    segment_id=new_seg.id,
                    model_id=new_model_id,
                    customer_id=cid,
                    snapshot_version=new_ver,
                    is_current=False,
                    removed_at=None,
                    source_type=current_seg.segment_type,
                    added_by_user_id=principal.user_id,
                    assignment_metadata_json=member_meta.get(cid, {}),
                    assigned_at=now,
                )
            )
        session.flush()

        # Distinguish snapshot retirement from actual customer membership removal:
        # - Retained customers become non-current on the retired snapshot with removed_at = NULL.
        # - Departed customers become non-current on the retired snapshot with removed_at = now.
        if retained_ids:
            session.execute(
                update(CustomerSegmentMember)
                .where(
                    CustomerSegmentMember.organization_id == org_id,
                    CustomerSegmentMember.segment_id == current_seg.id,
                    CustomerSegmentMember.is_current.is_(True),
                    CustomerSegmentMember.customer_id.in_(retained_ids),
                )
                .values(is_current=False)
            )
        if departed_ids:
            session.execute(
                update(CustomerSegmentMember)
                .where(
                    CustomerSegmentMember.organization_id == org_id,
                    CustomerSegmentMember.segment_id == current_seg.id,
                    CustomerSegmentMember.is_current.is_(True),
                    CustomerSegmentMember.customer_id.in_(departed_ids),
                )
                .values(is_current=False, removed_at=now)
            )
        session.execute(
            update(CustomerSegment)
            .where(
                CustomerSegment.organization_id == org_id,
                CustomerSegment.id == current_seg.id,
            )
            .values(is_current=False, updated_at=now, updated_by_user_id=principal.user_id)
        )
        session.flush()

        session.execute(
            update(CustomerSegmentMember)
            .where(
                CustomerSegmentMember.organization_id == org_id,
                CustomerSegmentMember.segment_id == new_seg.id,
            )
            .values(is_current=True)
        )
        new_seg.is_current = True
        record_audit_event(
            session,
            organization_id=org_id,
            actor_user_id=principal.user_id,
            action="segment.refreshed",
            resource_type="customer_segment",
            resource_id=new_seg.id,
            metadata={
                "segment_key": new_seg.segment_key,
                "segment_type": new_seg.segment_type,
                "previous_segment_id": str(current_seg.id),
                "snapshot_version": new_ver,
                "member_count": len(dedup_new),
                "added_count": added_count,
                "removed_count": removed_count,
                "retained_count": retained_count,
            },
        )
        session.flush()
        session.refresh(new_seg)
        session.commit()
    except Exception:
        session.rollback()
        raise

    return SegmentRefreshResponse(
        segment=UnifiedSegmentResponse.model_validate(new_seg),
        previous_segment_id=current_seg.id,
        previous_member_count=len(prev_member_ids),
        added_count=added_count,
        removed_count=removed_count,
        retained_count=retained_count,
        status="refreshed",
    )


def add_static_members(
    session: Session,
    *,
    principal: TenantPrincipal,
    segment_id: uuid.UUID,
    payload: StaticMembersAddRequest,
) -> StaticMembersMutationResponse:
    """Add canonical customer UUIDs to a current static segment, preserving history."""
    require_permission(principal, Permission.SEGMENTS_MEMBERS_MANAGE)
    org_id = principal.organization_id
    seg = _get_segment_or_404(session, organization_id=org_id, segment_id=segment_id)
    if seg.segment_type != "static":
        raise ConflictError(
            message="Manual member additions are permitted only for 'static' segments.",
            code="SEGMENT_NOT_STATIC",
        )
    if not seg.is_current or seg.lifecycle_status == "archived":
        raise ConflictError(
            message="Cannot modify members of an archived or historical segment snapshot.",
            code="SEGMENT_SNAPSHOT_IMMUTABLE",
        )

    canonical_ids, resolved_from_merged = _resolve_canonical_customer_ids(
        session, organization_id=org_id, requested_ids=payload.customer_ids
    )
    existing = set(
        session.execute(
            select(CustomerSegmentMember.customer_id).where(
                CustomerSegmentMember.organization_id == org_id,
                CustomerSegmentMember.segment_id == seg.id,
                CustomerSegmentMember.is_current.is_(True),
                CustomerSegmentMember.customer_id.in_(canonical_ids),
            )
        )
        .scalars()
        .all()
    )

    now = datetime.now(UTC)
    added_count = 0
    for cid in canonical_ids:
        if cid in existing:
            continue
        session.add(
            CustomerSegmentMember(
                organization_id=org_id,
                segment_id=seg.id,
                model_id=None,
                customer_id=cid,
                snapshot_version=seg.snapshot_version,
                is_current=True,
                removed_at=None,
                source_type="static",
                added_by_user_id=principal.user_id,
                assignment_metadata_json=(
                    {"reason": payload.reason.strip()} if payload.reason else {}
                ),
                assigned_at=now,
            )
        )
        added_count += 1

    session.flush()
    new_count = int(
        session.execute(
            select(func.count())
            .select_from(CustomerSegmentMember)
            .where(
                CustomerSegmentMember.organization_id == org_id,
                CustomerSegmentMember.segment_id == seg.id,
                CustomerSegmentMember.is_current.is_(True),
            )
        ).scalar_one()
    )
    seg.member_count = new_count
    seg.updated_by_user_id = principal.user_id
    seg.updated_at = now
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="segment.members_added",
        resource_type="customer_segment",
        resource_id=seg.id,
        metadata={
            "segment_key": seg.segment_key,
            "added_count": added_count,
            "skipped_duplicates": len(existing),
            "resolved_from_merged": resolved_from_merged,
        },
    )
    session.flush()
    session.commit()
    return StaticMembersMutationResponse(
        segment_id=seg.id,
        added_count=added_count,
        skipped_duplicates=len(existing),
        resolved_from_merged=resolved_from_merged,
        member_count=new_count,
    )


def remove_static_member(
    session: Session,
    *,
    principal: TenantPrincipal,
    segment_id: uuid.UUID,
    customer_id: uuid.UUID,
    reason: str | None = None,
) -> StaticMembersMutationResponse:
    """Soft-remove a customer from a static segment (`is_current=false, removed_at=now`)."""
    require_permission(principal, Permission.SEGMENTS_MEMBERS_MANAGE)
    org_id = principal.organization_id
    seg = _get_segment_or_404(session, organization_id=org_id, segment_id=segment_id)
    if seg.segment_type != "static":
        raise ConflictError(
            message="Manual member removal is permitted only for 'static' segments.",
            code="SEGMENT_NOT_STATIC",
        )
    if not seg.is_current or seg.lifecycle_status == "archived":
        raise ConflictError(
            message="Cannot modify members of an archived or historical segment snapshot.",
            code="SEGMENT_SNAPSHOT_IMMUTABLE",
        )

    membership = session.execute(
        select(CustomerSegmentMember).where(
            CustomerSegmentMember.organization_id == org_id,
            CustomerSegmentMember.segment_id == seg.id,
            CustomerSegmentMember.customer_id == customer_id,
            CustomerSegmentMember.is_current.is_(True),
        )
    ).scalar_one_or_none()
    if membership is None:
        raise ResourceNotFoundError(message="Active member not found in this static segment.")

    now = datetime.now(UTC)
    membership.is_current = False
    membership.removed_at = now
    if reason:
        membership.assignment_metadata_json = {
            **membership.assignment_metadata_json,
            "removed_reason": reason.strip(),
        }
    session.flush()

    new_count = int(
        session.execute(
            select(func.count())
            .select_from(CustomerSegmentMember)
            .where(
                CustomerSegmentMember.organization_id == org_id,
                CustomerSegmentMember.segment_id == seg.id,
                CustomerSegmentMember.is_current.is_(True),
            )
        ).scalar_one()
    )
    seg.member_count = new_count
    seg.updated_by_user_id = principal.user_id
    seg.updated_at = now
    record_audit_event(
        session,
        organization_id=org_id,
        actor_user_id=principal.user_id,
        action="segment.member_removed",
        resource_type="customer_segment",
        resource_id=seg.id,
        metadata={"segment_key": seg.segment_key, "customer_id": str(customer_id)},
    )
    session.flush()
    session.commit()
    return StaticMembersMutationResponse(
        segment_id=seg.id,
        added_count=0,
        skipped_duplicates=0,
        resolved_from_merged=0,
        member_count=new_count,
    )


def list_unified_segment_members(
    session: Session,
    *,
    principal: TenantPrincipal,
    segment_id: uuid.UUID,
    include_historical: bool = False,
    q: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    """List tenant-scoped memberships with minimal customer display fields (no bulk PII)."""
    require_permission(principal, Permission.SEGMENTS_MEMBERS_READ)
    org_id = principal.organization_id
    _get_segment_or_404(session, organization_id=org_id, segment_id=segment_id)

    filters = [
        CustomerSegmentMember.organization_id == org_id,
        CustomerSegmentMember.segment_id == segment_id,
    ]
    if not include_historical:
        filters.append(CustomerSegmentMember.is_current.is_(True))
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        filters.append(Customer.full_name.ilike(pattern))

    base_join = (
        select(
            CustomerSegmentMember,
            Customer.full_name.label("customer_name"),
            Customer.lifecycle_status.label("customer_lifecycle_status"),
        )
        .join(
            Customer,
            (Customer.id == CustomerSegmentMember.customer_id)
            & (Customer.organization_id == CustomerSegmentMember.organization_id),
        )
        .where(*filters)
    )
    total = int(
        session.execute(
            select(func.count())
            .select_from(CustomerSegmentMember)
            .join(
                Customer,
                (Customer.id == CustomerSegmentMember.customer_id)
                & (Customer.organization_id == CustomerSegmentMember.organization_id),
            )
            .where(*filters)
        ).scalar_one()
    )
    rows = session.execute(
        base_join.order_by(
            CustomerSegmentMember.is_current.desc(),
            CustomerSegmentMember.assigned_at.desc(),
            CustomerSegmentMember.id.asc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [
        {
            "id": m.id,
            "organization_id": m.organization_id,
            "segment_id": m.segment_id,
            "model_id": m.model_id,
            "customer_id": m.customer_id,
            "customer_name": cname,
            "customer_lifecycle_status": cstatus,
            "snapshot_version": m.snapshot_version,
            "is_current": m.is_current,
            "removed_at": m.removed_at,
            "source_type": m.source_type,
            "added_by_user_id": m.added_by_user_id,
            "assignment_metadata_json": m.assignment_metadata_json,
            "assigned_at": m.assigned_at,
        }
        for m, cname, cstatus in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


def list_segment_snapshots(
    session: Session,
    *,
    principal: TenantPrincipal,
    segment_id: uuid.UUID,
) -> list[CustomerSegment]:
    """Return immutable snapshot history for a segment's logical (org, type, key) lineage."""
    require_permission(principal, Permission.SEGMENTS_READ)
    org_id = principal.organization_id
    base = _get_segment_or_404(session, organization_id=org_id, segment_id=segment_id)
    rows = (
        session.execute(
            select(CustomerSegment)
            .where(
                CustomerSegment.organization_id == org_id,
                CustomerSegment.segment_key == base.segment_key,
                CustomerSegment.segment_type == base.segment_type,
            )
            .order_by(CustomerSegment.snapshot_version.desc(), CustomerSegment.created_at.desc())
        )
        .scalars()
        .all()
    )
    return list(rows)


def get_segment_statistics(
    session: Session,
    *,
    principal: TenantPrincipal,
    segment_id: uuid.UUID,
) -> SegmentStatisticsResponse:
    """Compute currency-separated segment KPIs reusing Phase 6 canonical SQL CTEs."""
    require_permission(principal, Permission.SEGMENTS_READ)
    org_id = principal.organization_id
    seg = _get_segment_or_404(session, organization_id=org_id, segment_id=segment_id)

    counts_sql = text(
        """
        SELECT
            COUNT(*) FILTER (WHERE m.is_current = true)::INT AS current_cnt,
            COUNT(*) FILTER (WHERE m.is_current = false)::INT AS hist_cnt,
            COUNT(*) FILTER (
                WHERE m.is_current = true AND c.lifecycle_status = 'active'
            )::INT AS active_cnt,
            COUNT(*) FILTER (
                WHERE m.is_current = true AND c.lifecycle_status = 'inactive'
            )::INT AS inactive_cnt,
            COUNT(*) FILTER (
                WHERE m.is_current = true AND c.lifecycle_status = 'anonymized'
            )::INT AS anon_cnt,
            COUNT(*) FILTER (
                WHERE m.is_current = true AND c.lifecycle_status = 'merged'
            )::INT AS merged_cnt
        FROM customer_segment_members m
        JOIN customers c
          ON c.id = m.customer_id
         AND c.organization_id = m.organization_id
        WHERE m.organization_id = :org_id
          AND m.segment_id = :seg_id
        """
    )
    cnt = session.execute(counts_sql, {"org_id": org_id, "seg_id": seg.id}).mappings().one()
    current_cnt = int(cnt["current_cnt"])

    currency_stats: list[SegmentCurrencyStatistics] = []
    if current_cnt > 0:
        fin_sql = text(
            f"""
            WITH {CANONICAL_CUSTOMER_CTE},
            {PREAGG_ORDER_REFUNDS_CTE},
            {ELIGIBLE_ORDERS_CTE},
            seg_members AS (
                SELECT DISTINCT m.customer_id
                FROM customer_segment_members m
                JOIN customers c
                  ON c.id = m.customer_id
                 AND c.organization_id = m.organization_id
                WHERE m.organization_id = :org_id
                  AND m.segment_id = :seg_id
                  AND m.is_current = true
                  AND c.lifecycle_status <> 'merged'
            )
            SELECT
                eo.currency_code,
                COUNT(DISTINCT eo.canonical_customer_id)::INT AS purchasing_customers,
                COUNT(eo.order_id)::INT AS eligible_order_count,
                SUM(eo.net_order_value)::NUMERIC(14,2) AS net_revenue,
                (SUM(eo.net_order_value) / NULLIF(COUNT(eo.order_id), 0))::NUMERIC(14,2) AS aov,
                (SUM(eo.net_order_value) / NULLIF(:denom, 0))::NUMERIC(14,2) AS avg_historical_clv
            FROM eligible_orders eo
            JOIN seg_members sm ON sm.customer_id = eo.canonical_customer_id
            GROUP BY eo.currency_code
            ORDER BY eo.currency_code
            """
        )
        non_merged_denom = max(0, current_cnt - int(cnt["merged_cnt"]))
        rows = (
            session.execute(
                fin_sql,
                {"org_id": org_id, "seg_id": seg.id, "denom": non_merged_denom},
            )
            .mappings()
            .all()
        )
        for r in rows:
            currency_stats.append(
                SegmentCurrencyStatistics(
                    currency_code=str(r["currency_code"]).strip().upper(),
                    purchasing_customers=int(r["purchasing_customers"]),
                    eligible_order_count=int(r["eligible_order_count"]),
                    net_revenue=Decimal(str(r["net_revenue"])).quantize(Decimal("0.01")),
                    aov=(
                        Decimal(str(r["aov"])).quantize(Decimal("0.01"))
                        if r["aov"] is not None
                        else None
                    ),
                    avg_historical_clv=Decimal(str(r["avg_historical_clv"] or "0.00")).quantize(
                        Decimal("0.01")
                    ),
                )
            )

    return SegmentStatisticsResponse(
        segment_id=seg.id,
        segment_key=seg.segment_key,
        segment_type=seg.segment_type,
        snapshot_version=seg.snapshot_version,
        is_current=seg.is_current,
        current_member_count=current_cnt,
        historical_member_count=int(cnt["hist_cnt"]),
        active_member_count=int(cnt["active_cnt"]),
        inactive_member_count=int(cnt["inactive_cnt"]),
        anonymized_member_count=int(cnt["anon_cnt"]),
        merged_excluded_count=int(cnt["merged_cnt"]),
        currency_stats=currency_stats,
        availability="available" if current_cnt > 0 else "insufficient_data",
    )

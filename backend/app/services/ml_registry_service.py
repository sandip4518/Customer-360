"""Centralized ML model registry, lifecycle, prediction, and segment persistence services."""

from __future__ import annotations

import hashlib
import math
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    ConflictError,
    ResourceNotFoundError,
    ValidationAppError,
)
from app.core.permissions import Permission
from app.models.customer import Customer
from app.models.ml import (
    CustomerPrediction,
    CustomerSegment,
    CustomerSegmentMember,
    MLModel,
)
from app.schemas.ml import (
    MLModelRegisterRequest,
    MLModelResponse,
    MLModelStatusTransitionRequest,
    PredictionBatchCreateRequest,
    SegmentSnapshotCreateRequest,
)
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission

# Exact mirror of ml/customer360_ml/contracts/status.py ALLOWED_MODEL_TRANSITIONS.
# Tested for 1:1 parity in backend integration tests.
ALLOWED_MODEL_TRANSITIONS: dict[str, frozenset[str]] = {
    "not_started": frozenset({"insufficient_data", "training", "retired"}),
    "insufficient_data": frozenset({"insufficient_data", "training", "retired"}),
    "training": frozenset({"trained", "failed", "insufficient_data"}),
    "trained": frozenset({"retired"}),
    "failed": frozenset({"training", "retired"}),
    "retired": frozenset(),
}

_PREDICTION_TYPE_BY_MODEL: dict[str, str] = {
    "churn_classification": "churn_probability",
    "purchase_propensity": "purchase_propensity",
    "value_regression": "predicted_clv",
}


def to_model_response(row: MLModel) -> MLModelResponse:
    """Serialize MLModel safely without exposing internal filesystem root paths."""
    return MLModelResponse(
        id=row.id,
        organization_id=row.organization_id,
        model_type=row.model_type,
        model_name=row.model_name,
        version=row.version,
        algorithm=row.algorithm,
        status=row.status,
        is_active=row.is_active,
        dataset_provenance=row.dataset_provenance,
        dataset_reference=row.dataset_reference,
        feature_schema_version=row.feature_schema_version,
        feature_definitions_version=row.feature_definitions_version,
        label_definition_version=row.label_definition_version,
        training_config_version=row.training_config_version,
        random_seed=row.random_seed,
        training_window_start=row.training_window_start,
        training_window_end=row.training_window_end,
        training_cutoff=row.training_cutoff,
        currency_code=row.currency_code,
        hyperparameters_json=row.hyperparameters_json,
        evaluation_metrics_json=row.evaluation_metrics_json,
        error_metadata_json=row.error_metadata_json,
        training_sample_count=row.training_sample_count,
        validation_sample_count=row.validation_sample_count,
        holdout_sample_count=row.holdout_sample_count,
        artifact_checksum_sha256=row.artifact_checksum_sha256,
        artifact_size_bytes=row.artifact_size_bytes,
        serializer=row.serializer,
        has_artifact=row.artifact_key is not None,
        created_by_user_id=row.created_by_user_id,
        trained_at=row.trained_at,
        activated_at=row.activated_at,
        retired_at=row.retired_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _advisory_lock_key(organization_id: uuid.UUID, model_type: str) -> int:
    digest = hashlib.sha256(f"{organization_id}:{model_type}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _validate_artifact_org_prefix(organization_id: uuid.UUID, artifact_key: str) -> None:
    if not artifact_key.startswith(f"{organization_id}/"):
        raise ValidationAppError(
            message="artifact_key must be scoped under the authenticated organization ID."
        )


def register_model(
    session: Session,
    *,
    principal: TenantPrincipal,
    payload: MLModelRegisterRequest,
) -> MLModel:
    """Register a new ML model version (`is_active` always starts False)."""
    require_permission(principal, Permission.ML_TRAIN)

    if payload.model_type == "value_regression" and not payload.currency_code:
        raise ValidationAppError(
            message="value_regression models require an ISO 4217 currency_code."
        )
    if payload.artifact is not None:
        _validate_artifact_org_prefix(principal.organization_id, payload.artifact.artifact_key)

    model = MLModel(
        organization_id=principal.organization_id,
        model_type=payload.model_type,
        model_name=payload.model_name.strip(),
        version=payload.version.strip(),
        algorithm=payload.algorithm.strip(),
        status=payload.status,
        is_active=False,
        dataset_provenance=payload.dataset_provenance,
        dataset_reference=payload.dataset_reference.strip(),
        feature_schema_version=payload.feature_schema_version.strip(),
        feature_definitions_version=payload.feature_definitions_version.strip(),
        label_definition_version=(
            payload.label_definition_version.strip() if payload.label_definition_version else None
        ),
        training_config_version=payload.training_config_version.strip(),
        random_seed=payload.random_seed,
        training_window_start=payload.training_window_start,
        training_window_end=payload.training_window_end,
        training_cutoff=payload.training_cutoff,
        currency_code=payload.currency_code,
        hyperparameters_json=payload.hyperparameters,
        evaluation_metrics_json=payload.evaluation_metrics,
        error_metadata_json=payload.error_metadata,
        training_sample_count=payload.training_sample_count,
        validation_sample_count=payload.validation_sample_count,
        holdout_sample_count=payload.holdout_sample_count,
        artifact_key=payload.artifact.artifact_key if payload.artifact else None,
        artifact_checksum_sha256=(
            payload.artifact.artifact_checksum_sha256 if payload.artifact else None
        ),
        artifact_size_bytes=payload.artifact.artifact_size_bytes if payload.artifact else None,
        serializer=payload.artifact.serializer if payload.artifact else None,
        created_by_user_id=principal.user_id,
        trained_at=payload.trained_at,
    )
    session.add(model)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            message="Model version already exists for this organization and model type.",
            code="MODEL_VERSION_EXISTS",
        ) from exc

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="ml_model.registered",
        resource_type="ml_model",
        resource_id=model.id,
        metadata={
            "model_type": model.model_type,
            "version": model.version,
            "status": model.status,
            "provenance": model.dataset_provenance,
            "feature_schema_version": model.feature_schema_version,
        },
    )
    session.flush()
    session.refresh(model)
    session.commit()
    return model


def list_models(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_type: str | None = None,
    status: str | None = None,
    is_active: bool | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.ML_READ)
    stmt = select(MLModel).where(MLModel.organization_id == principal.organization_id)
    count_stmt = (
        select(func.count())
        .select_from(MLModel)
        .where(MLModel.organization_id == principal.organization_id)
    )
    if model_type:
        stmt = stmt.where(MLModel.model_type == model_type)
        count_stmt = count_stmt.where(MLModel.model_type == model_type)
    if status:
        stmt = stmt.where(MLModel.status == status)
        count_stmt = count_stmt.where(MLModel.status == status)
    if is_active is not None:
        stmt = stmt.where(MLModel.is_active == is_active)
        count_stmt = count_stmt.where(MLModel.is_active == is_active)

    total = int(session.execute(count_stmt).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(MLModel.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        .scalars()
        .all()
    )
    return {
        "items": [to_model_response(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, math.ceil(total / page_size)) if total > 0 else 1,
    }


def get_model(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_id: uuid.UUID,
) -> MLModel:
    require_permission(principal, Permission.ML_READ)
    row = session.execute(
        select(MLModel).where(
            MLModel.id == model_id,
            MLModel.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError(message="ML model not found.")
    return row


def list_model_versions(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_id: uuid.UUID,
) -> list[MLModel]:
    base = get_model(session, principal=principal, model_id=model_id)
    return list(
        session.execute(
            select(MLModel)
            .where(
                MLModel.organization_id == principal.organization_id,
                MLModel.model_type == base.model_type,
            )
            .order_by(MLModel.created_at.desc())
        )
        .scalars()
        .all()
    )


def get_active_model(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_type: str,
) -> MLModel | None:
    require_permission(principal, Permission.ML_READ)
    return session.execute(
        select(MLModel).where(
            MLModel.organization_id == principal.organization_id,
            MLModel.model_type == model_type,
            MLModel.is_active.is_(True),
        )
    ).scalar_one_or_none()


def transition_model_status(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_id: uuid.UUID,
    payload: MLModelStatusTransitionRequest,
) -> MLModel:
    """Validate and apply an allowed lifecycle transition (never activates)."""
    if payload.target_status == "retired":
        require_permission(principal, Permission.ML_MANAGE)
    else:
        require_permission(principal, Permission.ML_TRAIN)

    model = session.execute(
        select(MLModel)
        .where(
            MLModel.id == model_id,
            MLModel.organization_id == principal.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if model is None:
        raise ResourceNotFoundError(message="ML model not found.")

    allowed = ALLOWED_MODEL_TRANSITIONS.get(model.status, frozenset())
    if payload.target_status not in allowed:
        raise ConflictError(
            message=(
                f"Invalid model lifecycle transition: {model.status} -> {payload.target_status}."
            ),
            code="INVALID_MODEL_TRANSITION",
        )

    prev_status = model.status
    model.status = payload.target_status
    if payload.evaluation_metrics is not None:
        model.evaluation_metrics_json = payload.evaluation_metrics
    if payload.error_metadata is not None:
        model.error_metadata_json = payload.error_metadata
    if payload.training_sample_count is not None:
        model.training_sample_count = payload.training_sample_count
    if payload.validation_sample_count is not None:
        model.validation_sample_count = payload.validation_sample_count
    if payload.holdout_sample_count is not None:
        model.holdout_sample_count = payload.holdout_sample_count
    if payload.trained_at is not None:
        model.trained_at = payload.trained_at
    elif payload.target_status == "trained" and model.trained_at is None:
        model.trained_at = datetime.now(UTC)

    if payload.artifact is not None:
        _validate_artifact_org_prefix(principal.organization_id, payload.artifact.artifact_key)
        model.artifact_key = payload.artifact.artifact_key
        model.artifact_checksum_sha256 = payload.artifact.artifact_checksum_sha256
        model.artifact_size_bytes = payload.artifact.artifact_size_bytes
        model.serializer = payload.artifact.serializer

    if payload.target_status == "retired":
        model.is_active = False
        model.retired_at = datetime.now(UTC)

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="ml_model.retired"
        if payload.target_status == "retired"
        else "ml_model.transitioned",
        resource_type="ml_model",
        resource_id=model.id,
        metadata={
            "model_type": model.model_type,
            "version": model.version,
            "from_status": prev_status,
            "to_status": payload.target_status,
        },
    )
    session.flush()
    session.refresh(model)
    session.commit()
    if payload.target_status != "trained":
        from app.services.ml_model_loader import invalidate_model_cache

        invalidate_model_cache(organization_id=principal.organization_id, model_id=model.id)
    return model


def activate_model(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_id: uuid.UUID,
) -> MLModel:
    """Atomically promote a trained PRODUCTION model and deactivate any prior active version."""
    require_permission(principal, Permission.ML_MANAGE)

    target = session.execute(
        select(MLModel).where(
            MLModel.id == model_id,
            MLModel.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if target is None:
        raise ResourceNotFoundError(message="ML model not found.")

    # Serialize concurrent activations per (organization_id, model_type) inside this transaction.
    lock_id = _advisory_lock_key(principal.organization_id, target.model_type)
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_id})

    # Re-fetch locked rows after acquiring advisory lock.
    target = session.execute(
        select(MLModel)
        .where(
            MLModel.id == model_id,
            MLModel.organization_id == principal.organization_id,
        )
        .with_for_update()
    ).scalar_one()

    if target.status != "trained":
        raise ConflictError(
            message=f"Only 'trained' models may be activated; current status is '{target.status}'.",
            code="MODEL_NOT_TRAINED",
        )
    if target.dataset_provenance != "production":
        raise ConflictError(
            message=(
                f"Models with provenance '{target.dataset_provenance}' may never be "
                "activated for production."
            ),
            code="SYNTHETIC_MODEL_ACTIVATION_FORBIDDEN",
        )

    now = datetime.now(UTC)
    previous_active = (
        session.execute(
            select(MLModel)
            .where(
                MLModel.organization_id == principal.organization_id,
                MLModel.model_type == target.model_type,
                MLModel.is_active.is_(True),
                MLModel.id != target.id,
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for prev in previous_active:
        prev.is_active = False
        record_audit_event(
            session,
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            action="ml_model.deactivated",
            resource_type="ml_model",
            resource_id=prev.id,
            metadata={
                "model_type": prev.model_type,
                "version": prev.version,
                "replaced_by_model_id": str(target.id),
            },
        )
    # Flush deactivation first so PostgreSQL partial unique index stays satisfied atomically.
    session.flush()

    target.is_active = True
    target.activated_at = now
    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="ml_model.activated",
        resource_type="ml_model",
        resource_id=target.id,
        metadata={
            "model_type": target.model_type,
            "version": target.version,
            "provenance": target.dataset_provenance,
        },
    )
    session.flush()
    session.refresh(target)
    session.commit()
    from app.services.ml_model_loader import invalidate_model_cache

    for prev in previous_active:
        invalidate_model_cache(organization_id=principal.organization_id, model_id=prev.id)
    invalidate_model_cache(organization_id=principal.organization_id, model_id=target.id)
    return target


def retire_model(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_id: uuid.UUID,
) -> MLModel:
    return transition_model_status(
        session,
        principal=principal,
        model_id=model_id,
        payload=MLModelStatusTransitionRequest(target_status="retired"),
    )


def verify_registry_artifact_integrity(
    storage_root: Path,
    *,
    organization_id: uuid.UUID,
    model: MLModel,
) -> bool:
    """Verify private server-managed artifact file exists under root and matches SHA-256."""
    if (
        not model.artifact_key
        or not model.artifact_checksum_sha256
        or model.artifact_size_bytes is None
    ):
        raise ValidationAppError(message="Model has no complete artifact metadata.")
    if not model.artifact_key.startswith(f"{organization_id}/"):
        raise ValidationAppError(message="Artifact key does not belong to this organization.")
    root = storage_root.resolve()
    org_root = (root / str(organization_id)).resolve()
    if not org_root.is_relative_to(root):
        raise ValidationAppError(message="Organization artifact directory is invalid.")
    raw_target = root / model.artifact_key
    # Check symlink status BEFORE resolve() so intra-root symlinks cannot cross tenant dirs.
    if raw_target.is_symlink() or raw_target.parent.is_symlink():
        raise ValidationAppError(message="Artifact file missing or unsafe.")
    target = raw_target.resolve()
    if not target.is_relative_to(org_root) or not target.is_file():
        raise ValidationAppError(message="Artifact file missing or unsafe.")
    digest = hashlib.sha256()
    with target.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    if digest.hexdigest() != model.artifact_checksum_sha256:
        raise ValidationAppError(message="Artifact SHA-256 checksum mismatch.")
    if target.stat().st_size != model.artifact_size_bytes:
        raise ValidationAppError(message="Artifact byte size mismatch.")
    return True


def persist_predictions(
    session: Session,
    *,
    principal: TenantPrincipal,
    payload: PredictionBatchCreateRequest,
) -> list[CustomerPrediction]:
    """Persist append-only supervised predictions with tenant, model, and idempotency checks."""
    require_permission(principal, Permission.ML_PREDICT)
    created: list[CustomerPrediction] = []

    for item in payload.items:
        model = session.execute(
            select(MLModel).where(
                MLModel.id == item.model_id,
                MLModel.organization_id == principal.organization_id,
            )
        ).scalar_one_or_none()
        if model is None:
            raise ResourceNotFoundError(message="Referenced ML model not found in organization.")

        expected_pred_type = _PREDICTION_TYPE_BY_MODEL.get(model.model_type)
        if expected_pred_type is None or item.prediction_type != expected_pred_type:
            raise ValidationAppError(
                message=(
                    f"prediction_type '{item.prediction_type}' is invalid for "
                    f"model_type '{model.model_type}'."
                )
            )
        if item.prediction_type == "predicted_clv" and not item.currency_code:
            raise ValidationAppError(message="predicted_clv requires ISO 4217 currency_code.")
        if (
            item.prediction_type == "predicted_clv"
            and model.currency_code
            and item.currency_code != model.currency_code
        ):
            raise ValidationAppError(
                message="Prediction currency_code must match CLV model currency_code."
            )

        customer = session.execute(
            select(Customer.id).where(
                Customer.id == item.customer_id,
                Customer.organization_id == principal.organization_id,
            )
        ).scalar_one_or_none()
        if customer is None:
            raise ResourceNotFoundError(message="Referenced customer not found in organization.")

        # Idempotent replay check
        if item.idempotency_key:
            existing = session.execute(
                select(CustomerPrediction).where(
                    CustomerPrediction.organization_id == principal.organization_id,
                    CustomerPrediction.idempotency_key == item.idempotency_key,
                )
            ).scalar_one_or_none()
            if existing is not None:
                created.append(existing)
                continue

        pred = CustomerPrediction(
            organization_id=principal.organization_id,
            customer_id=item.customer_id,
            model_id=model.id,
            model_type=model.model_type,
            model_version=model.version,
            prediction_type=item.prediction_type,
            prediction_value=item.prediction_value,
            prediction_probability=item.prediction_probability,
            prediction_horizon_days=item.prediction_horizon_days,
            currency_code=item.currency_code,
            risk_band=item.risk_band,
            feature_schema_version=item.feature_schema_version,
            label_definition_version=item.label_definition_version,
            idempotency_key=item.idempotency_key,
            prediction_metadata_json=item.prediction_metadata,
            predicted_at=item.predicted_at,
        )
        session.add(pred)
        session.flush()
        created.append(pred)

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="ml_predictions.persisted",
        resource_type="customer_prediction",
        metadata={"count": len(created)},
    )
    session.flush()
    for p in created:
        session.refresh(p)
    session.commit()
    return created


def list_predictions(
    session: Session,
    *,
    principal: TenantPrincipal,
    customer_id: uuid.UUID | None = None,
    model_id: uuid.UUID | None = None,
    model_type: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.ML_READ)
    stmt = select(CustomerPrediction).where(
        CustomerPrediction.organization_id == principal.organization_id
    )
    count_stmt = (
        select(func.count())
        .select_from(CustomerPrediction)
        .where(CustomerPrediction.organization_id == principal.organization_id)
    )
    if customer_id:
        stmt = stmt.where(CustomerPrediction.customer_id == customer_id)
        count_stmt = count_stmt.where(CustomerPrediction.customer_id == customer_id)
    if model_id:
        stmt = stmt.where(CustomerPrediction.model_id == model_id)
        count_stmt = count_stmt.where(CustomerPrediction.model_id == model_id)
    if model_type:
        stmt = stmt.where(CustomerPrediction.model_type == model_type)
        count_stmt = count_stmt.where(CustomerPrediction.model_type == model_type)

    total = int(session.execute(count_stmt).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(CustomerPrediction.predicted_at.desc())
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
        "total_pages": max(1, math.ceil(total / page_size)) if total > 0 else 1,
    }


def create_segment_snapshot(
    session: Session,
    *,
    principal: TenantPrincipal,
    payload: SegmentSnapshotCreateRequest,
) -> tuple[list[CustomerSegment], int]:
    """Atomically persist neutral segment definitions and memberships for one model snapshot."""
    require_permission(principal, Permission.ML_PREDICT)
    model = session.execute(
        select(MLModel).where(
            MLModel.id == payload.model_id,
            MLModel.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if model is None:
        raise ResourceNotFoundError(message="Referenced segmentation model not found.")
    if model.model_type != "kmeans_segmentation":
        raise ValidationAppError(message="Segment snapshots require a 'kmeans_segmentation' model.")

    seg_by_key: dict[str, CustomerSegment] = {}
    for seg_in in payload.segments:
        seg = CustomerSegment(
            organization_id=principal.organization_id,
            model_id=model.id,
            segment_key=seg_in.segment_key.strip(),
            display_name=seg_in.display_name.strip() if seg_in.display_name else None,
            segment_profile_json=seg_in.segment_profile,
            currency_code=payload.currency_code or model.currency_code,
        )
        session.add(seg)
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise ConflictError(
                message=f"Duplicate segment_key '{seg_in.segment_key}' for this model snapshot.",
                code="SEGMENT_DUPLICATE",
            ) from exc
        seg_by_key[seg.segment_key] = seg

    now = datetime.now(UTC)
    member_count = 0
    for mem_in in payload.members:
        target_seg = seg_by_key.get(mem_in.segment_key.strip())
        if target_seg is None:
            session.rollback()
            raise ValidationAppError(
                message=f"Unknown segment_key '{mem_in.segment_key}' in snapshot."
            )
        cust_exists = session.execute(
            select(Customer.id).where(
                Customer.id == mem_in.customer_id,
                Customer.organization_id == principal.organization_id,
            )
        ).scalar_one_or_none()
        if cust_exists is None:
            session.rollback()
            raise ResourceNotFoundError(message="Referenced customer not found in organization.")

        session.add(
            CustomerSegmentMember(
                organization_id=principal.organization_id,
                segment_id=target_seg.id,
                model_id=model.id,
                customer_id=mem_in.customer_id,
                assignment_metadata_json=mem_in.assignment_metadata,
                assigned_at=now,
            )
        )
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise ConflictError(
                message="Duplicate customer assignment within the same segmentation snapshot.",
                code="SEGMENT_MEMBER_DUPLICATE",
            ) from exc
        member_count += 1

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="ml_segments.created",
        resource_type="ml_model",
        resource_id=model.id,
        metadata={"segment_count": len(seg_by_key), "member_count": member_count},
    )
    if member_count > 0:
        record_audit_event(
            session,
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            action="ml_segment_members.assigned",
            resource_type="ml_model",
            resource_id=model.id,
            metadata={"member_count": member_count},
        )
    session.flush()
    for seg in seg_by_key.values():
        session.refresh(seg)
    session.commit()
    return list(seg_by_key.values()), member_count


def list_segments(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.ML_READ)
    stmt = select(CustomerSegment).where(
        CustomerSegment.organization_id == principal.organization_id,
        CustomerSegment.model_id.is_not(None),
    )
    count_stmt = (
        select(func.count())
        .select_from(CustomerSegment)
        .where(
            CustomerSegment.organization_id == principal.organization_id,
            CustomerSegment.model_id.is_not(None),
        )
    )
    if model_id:
        stmt = stmt.where(CustomerSegment.model_id == model_id)
        count_stmt = count_stmt.where(CustomerSegment.model_id == model_id)
    total = int(session.execute(count_stmt).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(CustomerSegment.created_at.desc(), CustomerSegment.segment_key.asc())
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
        "total_pages": max(1, math.ceil(total / page_size)) if total > 0 else 1,
    }


def list_segment_members(
    session: Session,
    *,
    principal: TenantPrincipal,
    segment_id: uuid.UUID,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.ML_READ)
    seg = session.execute(
        select(CustomerSegment.id).where(
            CustomerSegment.id == segment_id,
            CustomerSegment.organization_id == principal.organization_id,
            CustomerSegment.model_id.is_not(None),
        )
    ).scalar_one_or_none()
    if seg is None:
        raise ResourceNotFoundError(message="Customer segment not found.")

    total = int(
        session.execute(
            select(func.count())
            .select_from(CustomerSegmentMember)
            .where(
                CustomerSegmentMember.organization_id == principal.organization_id,
                CustomerSegmentMember.segment_id == segment_id,
            )
        ).scalar_one()
    )
    rows = (
        session.execute(
            select(CustomerSegmentMember)
            .where(
                CustomerSegmentMember.organization_id == principal.organization_id,
                CustomerSegmentMember.segment_id == segment_id,
            )
            .order_by(CustomerSegmentMember.assigned_at.desc())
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
        "total_pages": max(1, math.ceil(total / page_size)) if total > 0 else 1,
    }

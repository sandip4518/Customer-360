"""Tenant-isolated Stage 6 ML inference orchestration, persistence, and idempotency."""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from customer360_ml.contracts.status import ModelType
from customer360_ml.prediction import (
    CustomerPredictionOutcome,
    InferenceStatus,
    prediction_type_for_model,
    run_model_inference,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, ResourceNotFoundError, ValidationAppError
from app.core.permissions import Permission
from app.models.identity import Organization
from app.models.ml import CustomerPrediction, MLModel
from app.schemas.ml import (
    CustomerPredictionResponse,
    InferenceCustomerOutcomeResponse,
    InferenceRunResponse,
)
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.ml_feature_adapter import load_and_prepare_inference_features
from app.services.ml_model_loader import ModelLoadFailure, resolve_and_load_production_model

logger = logging.getLogger(__name__)

_DEFAULT_HORIZON_BY_TYPE: dict[str, int] = {
    "churn_classification": 90,
    "purchase_propensity": 30,
    "value_regression": 180,
}


def _raise_for_model_failure(failure: ModelLoadFailure, *, model_type: str) -> None:
    details = [
        {
            "status": failure.status.value,
            "model_type": model_type,
            "reason": failure.message,
        }
    ]
    if failure.status == InferenceStatus.MODEL_UNAVAILABLE:
        raise AppError(
            code="MODEL_UNAVAILABLE",
            message=failure.message,
            status_code=503,
            details=details,
        )
    if failure.status == InferenceStatus.FEATURE_SCHEMA_MISMATCH:
        raise AppError(
            code="FEATURE_SCHEMA_MISMATCH",
            message=failure.message,
            status_code=409,
            details=details,
        )
    if failure.status == InferenceStatus.INVALID_CURRENCY:
        raise AppError(
            code="INVALID_CURRENCY",
            message=failure.message,
            status_code=422,
            details=details,
        )
    raise AppError(
        code="ARTIFACT_INTEGRITY_FAILURE",
        message=failure.message,
        status_code=500,
        details=details,
    )


def _derive_item_idempotency_key(base_key: str, customer_id: uuid.UUID, *, is_batch: bool) -> str:
    if not is_batch:
        return base_key
    candidate = f"{base_key}:{customer_id}"
    if len(candidate) <= 128:
        return candidate
    digest = hashlib.sha256(candidate.encode("utf-8")).hexdigest()[:32]
    return f"{base_key[:95]}:{digest}"


def _build_request_fingerprint(
    *,
    model_type: str,
    customer_id: uuid.UUID,
    observation_cutoff: datetime,
    horizon_days: int,
    currency_code: str,
    requested_model_id: uuid.UUID | None,
) -> str:
    payload = {
        "model_type": model_type,
        "customer_id": str(customer_id),
        "observation_cutoff": observation_cutoff.astimezone(UTC).isoformat(),
        "horizon_days": horizon_days,
        "currency_code": currency_code,
        "requested_model_id": str(requested_model_id) if requested_model_id else None,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _resolve_currency(
    session: Session,
    *,
    organization_id: uuid.UUID,
    model: MLModel,
    model_type: str,
    requested_currency: str | None,
) -> str:
    if model_type == "value_regression":
        if not model.currency_code:
            raise AppError(
                code="INVALID_CURRENCY",
                message="Active CLV model is missing an ISO 4217 currency_code.",
                status_code=422,
                details=[{"status": InferenceStatus.INVALID_CURRENCY.value}],
            )
        if requested_currency is not None and requested_currency != model.currency_code:
            raise AppError(
                code="INVALID_CURRENCY",
                message=(
                    f"Requested currency '{requested_currency}' does not match active CLV "
                    f"model currency '{model.currency_code}'."
                ),
                status_code=422,
                details=[{"status": InferenceStatus.INVALID_CURRENCY.value}],
            )
        return model.currency_code

    if (
        requested_currency is not None
        and model.currency_code is not None
        and (requested_currency != model.currency_code)
    ):
        raise AppError(
            code="INVALID_CURRENCY",
            message=(
                f"Requested currency '{requested_currency}' does not match model currency "
                f"'{model.currency_code}'."
            ),
            status_code=422,
            details=[{"status": InferenceStatus.INVALID_CURRENCY.value}],
        )
    if requested_currency is not None:
        return requested_currency
    if model.currency_code is not None:
        return model.currency_code
    org_currency = session.execute(
        select(Organization.default_currency).where(Organization.id == organization_id)
    ).scalar_one_or_none()
    return org_currency or "USD"


def _persist_outcome_idempotent(
    session: Session,
    *,
    organization_id: uuid.UUID,
    model: MLModel,
    outcome: CustomerPredictionOutcome,
    observation_cutoff: datetime,
    horizon_days: int,
    currency_code: str,
    idempotency_key: str | None,
    fingerprint: str,
    is_batch: bool,
) -> tuple[CustomerPrediction, bool]:
    """Insert append-only prediction or replay matching idempotent row (savepoint-safe)."""
    assert outcome.prediction is not None
    rec = outcome.prediction

    if idempotency_key is not None:
        existing = session.execute(
            select(CustomerPrediction).where(
                CustomerPrediction.organization_id == organization_id,
                CustomerPrediction.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            stored_fp = existing.prediction_metadata_json.get("request_fingerprint")
            if stored_fp is not None and stored_fp != fingerprint:
                raise ConflictError(
                    message=(
                        "idempotency_key was already used for a materially different inference "
                        "request."
                    ),
                    code="IDEMPOTENCY_KEY_CONFLICT",
                )
            return existing, True

    pred_type = prediction_type_for_model(ModelType(model.model_type)).value
    metadata: dict[str, Any] = {
        "observation_cutoff": observation_cutoff.astimezone(UTC).isoformat(),
        "request_fingerprint": fingerprint,
        "inference_mode": "batch" if is_batch else "single",
        "eligibility_status": InferenceStatus.OK.value,
        "dataset_provenance": model.dataset_provenance,
    }
    if rec.explanation:
        metadata["explanation"] = rec.explanation

    pred_row = CustomerPrediction(
        organization_id=organization_id,
        customer_id=uuid.UUID(rec.customer_id),
        model_id=model.id,
        model_type=model.model_type,
        model_version=model.version,
        prediction_type=pred_type,
        prediction_value=Decimal(str(round(rec.prediction_value, 4))),
        prediction_probability=(
            Decimal(str(round(rec.probability, 5))) if rec.probability is not None else None
        ),
        prediction_horizon_days=horizon_days,
        currency_code=currency_code if pred_type == "predicted_clv" else None,
        risk_band=rec.risk_band,
        feature_schema_version=rec.feature_schema_version,
        label_definition_version=model.label_definition_version,
        idempotency_key=idempotency_key,
        prediction_metadata_json=metadata,
        predicted_at=rec.predicted_at,
    )

    try:
        with session.begin_nested():
            session.add(pred_row)
            session.flush()
    except IntegrityError as exc:
        if idempotency_key is None:
            raise ConflictError(
                message="Prediction insert violated database integrity constraints.",
                code="PREDICTION_INTEGRITY_ERROR",
            ) from exc
        # Concurrent duplicate request raced to commit the same org-scoped idempotency key.
        existing = session.execute(
            select(CustomerPrediction).where(
                CustomerPrediction.organization_id == organization_id,
                CustomerPrediction.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is None:
            raise ConflictError(
                message="Concurrent prediction conflict could not be resolved.",
                code="PREDICTION_CONFLICT",
            ) from exc
        stored_fp = existing.prediction_metadata_json.get("request_fingerprint")
        if stored_fp is not None and stored_fp != fingerprint:
            raise ConflictError(
                message=(
                    "idempotency_key was already used for a materially different inference request."
                ),
                code="IDEMPOTENCY_KEY_CONFLICT",
            ) from exc
        return existing, True

    session.refresh(pred_row)
    return pred_row, False


def get_prediction_by_id(
    session: Session,
    *,
    principal: TenantPrincipal,
    prediction_id: uuid.UUID,
) -> CustomerPrediction:
    """Retrieve one tenant-scoped prediction record (`ml:read`)."""
    require_permission(principal, Permission.ML_READ)
    row = session.execute(
        select(CustomerPrediction).where(
            CustomerPrediction.id == prediction_id,
            CustomerPrediction.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError(message="Prediction not found.")
    return row


def execute_inference(
    session: Session,
    *,
    principal: TenantPrincipal,
    settings: Settings,
    model_type: str,
    customer_ids: list[uuid.UUID],
    observation_cutoff: datetime | None,
    horizon_days: int | None,
    currency_code: str | None,
    requested_model_id: uuid.UUID | None,
    idempotency_key: str | None,
    is_batch: bool,
) -> InferenceRunResponse:
    """Execute tenant-isolated inference, persist eligible rows atomically, and audit."""
    require_permission(principal, Permission.ML_PREDICT)

    if model_type not in _DEFAULT_HORIZON_BY_TYPE:
        raise ValidationAppError(message=f"Unsupported inference model_type '{model_type}'.")

    dedup_cids = list(dict.fromkeys(customer_ids))
    if not dedup_cids:
        raise ValidationAppError(message="At least one customer_id is required.")
    if len(dedup_cids) > settings.ML_INFERENCE_MAX_BATCH_SIZE:
        raise ValidationAppError(
            message=(
                f"Batch size ({len(dedup_cids)}) exceeds maximum allowed limit "
                f"({settings.ML_INFERENCE_MAX_BATCH_SIZE})."
            )
        )

    cutoff = (
        observation_cutoff.astimezone(UTC) if observation_cutoff is not None else datetime.now(UTC)
    )
    resolved_horizon = horizon_days or _DEFAULT_HORIZON_BY_TYPE[model_type]

    logger.info(
        "ML inference request received",
        extra={
            "model_type": model_type,
            "customer_count": len(dedup_cids),
            "is_batch": is_batch,
        },
    )

    loaded = resolve_and_load_production_model(
        session,
        organization_id=principal.organization_id,
        model_type=model_type,
        storage_root=Path(settings.ML_ARTIFACTS_DIR),
        cache_max_items=settings.ML_MODEL_CACHE_MAX_ITEMS,
        currency_code=currency_code,
        requested_model_id=requested_model_id,
        expected_horizon_days=horizon_days,
    )
    if isinstance(loaded, ModelLoadFailure):
        record_audit_event(
            session,
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            action="ml_inference.unavailable",
            resource_type="ml_model",
            resource_id=loaded.model_id,
            metadata={
                "model_type": model_type,
                "status": loaded.status.value,
                "is_batch": is_batch,
                "customer_count": len(dedup_cids),
            },
        )
        session.commit()
        _raise_for_model_failure(loaded, model_type=model_type)

    assert not isinstance(loaded, ModelLoadFailure)
    model = loaded.model
    resolved_currency = _resolve_currency(
        session,
        organization_id=principal.organization_id,
        model=model,
        model_type=model_type,
        requested_currency=currency_code,
    )

    prep = load_and_prepare_inference_features(
        session,
        organization_id=principal.organization_id,
        dataset_id=f"inf-{model.id}-{uuid.uuid4().hex[:12]}",
        model_type=model_type,
        currency_code=resolved_currency,
        observation_cutoff=cutoff,
        lookback_days=settings.ML_OBSERVATION_WINDOW_DAYS,
        requested_customer_ids=dedup_cids,
    )
    logger.info(
        "ML inference features prepared",
        extra={
            "model_type": model_type,
            "model_id": str(model.id),
            "eligible_count": len(prep.built.dataset.customer_ids),
            "ineligible_count": len(prep.ineligible_reasons),
        },
    )

    try:
        batch_result = run_model_inference(
            loaded.pipeline,
            prep,
            model_type=ModelType(model_type),
            model_id=str(model.id),
            model_version=model.version,
            horizon_days=resolved_horizon,
            expected_currency_code=resolved_currency if model_type == "value_regression" else None,
            expected_schema_version=model.feature_schema_version,
            expected_definitions_version=model.feature_definitions_version,
        )
    except ValueError as exc:
        msg = str(exc)
        code = "FEATURE_SCHEMA_MISMATCH" if "FEATURE_SCHEMA_MISMATCH" in msg else "INFERENCE_ERROR"
        status_code = 409 if code == "FEATURE_SCHEMA_MISMATCH" else 422
        logger.error(
            "ML inference execution failed",
            extra={"model_type": model_type, "model_id": str(model.id), "error_code": code},
        )
        raise AppError(
            code=code,
            message=msg,
            status_code=status_code,
            details=[{"status": code, "model_type": model_type}],
        ) from exc

    # Persist eligible predictions atomically (zero partial batch writes on conflict/error).
    outcomes_out: list[InferenceCustomerOutcomeResponse] = []
    persisted_count = 0
    replayed_count = 0
    ineligible_count = 0

    for outcome in batch_result.outcomes:
        cid_uuid = uuid.UUID(outcome.customer_id)
        if outcome.status != InferenceStatus.OK or outcome.prediction is None:
            ineligible_count += 1
            outcomes_out.append(
                InferenceCustomerOutcomeResponse(
                    customer_id=cid_uuid,
                    status=outcome.status.value,
                    prediction=None,
                    replayed=False,
                    reason=outcome.reason,
                )
            )
            continue

        item_key = (
            _derive_item_idempotency_key(idempotency_key, cid_uuid, is_batch=is_batch)
            if idempotency_key is not None
            else None
        )
        fp = _build_request_fingerprint(
            model_type=model_type,
            customer_id=cid_uuid,
            observation_cutoff=cutoff,
            horizon_days=resolved_horizon,
            currency_code=resolved_currency,
            requested_model_id=requested_model_id,
        )
        row, replayed = _persist_outcome_idempotent(
            session,
            organization_id=principal.organization_id,
            model=model,
            outcome=outcome,
            observation_cutoff=cutoff,
            horizon_days=resolved_horizon,
            currency_code=resolved_currency,
            idempotency_key=item_key,
            fingerprint=fp,
            is_batch=is_batch,
        )
        if replayed:
            replayed_count += 1
        else:
            persisted_count += 1
        outcomes_out.append(
            InferenceCustomerOutcomeResponse(
                customer_id=cid_uuid,
                status=InferenceStatus.OK.value,
                prediction=CustomerPredictionResponse.model_validate(row),
                replayed=replayed,
                reason=None,
            )
        )

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="ml_inference.batch_executed" if is_batch else "ml_inference.executed",
        resource_type="ml_model",
        resource_id=model.id,
        metadata={
            "model_type": model_type,
            "model_version": model.version,
            "requested_count": len(dedup_cids),
            "persisted_count": persisted_count,
            "replayed_count": replayed_count,
            "ineligible_count": ineligible_count,
            "cache_hit": loaded.cache_hit,
        },
    )
    session.commit()

    overall_status = (
        InferenceStatus.OK.value
        if (persisted_count + replayed_count) > 0
        else outcomes_out[0].status
    )
    logger.info(
        "ML inference completed",
        extra={
            "model_type": model_type,
            "model_id": str(model.id),
            "status_code": overall_status,
            "persisted_count": persisted_count,
            "replayed_count": replayed_count,
            "ineligible_count": ineligible_count,
            "cache_hit": loaded.cache_hit,
        },
    )
    return InferenceRunResponse(
        status=overall_status,
        model_id=model.id,
        model_type=model.model_type,
        model_version=model.version,
        feature_schema_version=model.feature_schema_version,
        feature_definitions_version=model.feature_definitions_version,
        observation_cutoff=cutoff,
        horizon_days=resolved_horizon,
        currency_code=resolved_currency if model_type == "value_regression" else None,
        predicted_at=batch_result.predicted_at,
        cache_hit=loaded.cache_hit,
        requested_count=len(dedup_cids),
        persisted_count=persisted_count,
        replayed_count=replayed_count,
        ineligible_count=ineligible_count,
        outcomes=outcomes_out,
    )

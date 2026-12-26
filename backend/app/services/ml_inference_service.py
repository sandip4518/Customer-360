"""Tenant-isolated Stage 6 ML inference orchestration, persistence, and batch idempotency."""

from __future__ import annotations

import hashlib
import json
import logging
import time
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
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, ResourceNotFoundError, ValidationAppError
from app.core.permissions import Permission
from app.models.audit import AuditLog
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

_IDEMPOTENT_AUDIT_ACTIONS = ("ml_inference.batch_executed", "ml_inference.executed")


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


def _idempotency_advisory_lock_key(organization_id: uuid.UUID, raw_key: str) -> int:
    """Derive a signed 64-bit PostgreSQL transaction-scoped advisory lock key per org+key."""
    digest = hashlib.sha256(f"ml_idemp:{organization_id}:{raw_key}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _hash_idempotency_key(organization_id: uuid.UUID, raw_key: str) -> str:
    """Hash client idempotency key within org scope (avoids storing arbitrary raw strings)."""
    return hashlib.sha256(f"{organization_id}:{raw_key}".encode()).hexdigest()


def _derive_item_idempotency_key(base_key: str, customer_id: uuid.UUID, *, is_batch: bool) -> str:
    if not is_batch:
        return base_key
    candidate = f"{base_key}:{customer_id}"
    if len(candidate) <= 128:
        return candidate
    digest = hashlib.sha256(candidate.encode("utf-8")).hexdigest()[:32]
    return f"{base_key[:95]}:{digest}"


def _build_canonical_fingerprint(
    *,
    organization_id: uuid.UUID,
    is_batch: bool,
    model_type: str,
    customer_ids: list[uuid.UUID],
    observation_cutoff: datetime,
    horizon_days: int,
    currency_code: str | None,
    requested_model_id: uuid.UUID | None,
) -> str:
    """Compute canonical SHA-256 fingerprint covering every material request attribute.

    Customer ID ordering semantics: deduplicated sorted set (`[A, B]` == `[B, A]`).
    """
    payload = {
        "organization_id": str(organization_id),
        "mode": "batch" if is_batch else "single",
        "model_type": model_type,
        "customer_ids": sorted(str(cid) for cid in set(customer_ids)),
        "observation_cutoff": observation_cutoff.astimezone(UTC).isoformat(),
        "horizon_days": horizon_days,
        "currency_code": currency_code,
        "requested_model_id": str(requested_model_id) if requested_model_id else None,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _lookup_existing_idempotent_run(
    session: Session,
    *,
    organization_id: uuid.UUID,
    key_hash: str,
) -> AuditLog | None:
    return session.execute(
        select(AuditLog)
        .where(
            AuditLog.organization_id == organization_id,
            AuditLog.action.in_(_IDEMPOTENT_AUDIT_ACTIONS),
            AuditLog.metadata_json["idempotency_digest"].astext == key_hash,
        )
        .order_by(AuditLog.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def _replay_from_audit_record(
    session: Session,
    *,
    organization_id: uuid.UUID,
    record: AuditLog,
    expected_fingerprint: str,
) -> InferenceRunResponse:
    meta = record.metadata_json
    stored_fp = meta.get("request_fingerprint")
    if stored_fp != expected_fingerprint:
        raise ConflictError(
            message=(
                "idempotency_key was already used for a materially different inference request."
            ),
            code="IDEMPOTENCY_KEY_CONFLICT",
        )

    summaries: list[dict[str, Any]] = meta.get("outcomes_summary", [])
    pred_ids = [
        uuid.UUID(item["prediction_id"])
        for item in summaries
        if item.get("prediction_id") is not None
    ]
    preds_by_id: dict[uuid.UUID, CustomerPrediction] = {}
    if pred_ids:
        rows = (
            session.execute(
                select(CustomerPrediction).where(
                    CustomerPrediction.organization_id == organization_id,
                    CustomerPrediction.id.in_(pred_ids),
                )
            )
            .scalars()
            .all()
        )
        preds_by_id = {r.id: r for r in rows}

    outcomes_out: list[InferenceCustomerOutcomeResponse] = []
    replayed_count = 0
    ineligible_count = 0
    for item in summaries:
        cid = uuid.UUID(item["customer_id"])
        pid_str = item.get("prediction_id")
        if pid_str is not None:
            pred_row = preds_by_id.get(uuid.UUID(pid_str))
            if pred_row is None:
                raise ConflictError(
                    message="Stored idempotent prediction record is missing.",
                    code="IDEMPOTENCY_REPLAY_ERROR",
                )
            replayed_count += 1
            outcomes_out.append(
                InferenceCustomerOutcomeResponse(
                    customer_id=cid,
                    status=item["status"],
                    prediction=CustomerPredictionResponse.model_validate(pred_row),
                    replayed=True,
                    reason=None,
                )
            )
        else:
            ineligible_count += 1
            outcomes_out.append(
                InferenceCustomerOutcomeResponse(
                    customer_id=cid,
                    status=item["status"],
                    prediction=None,
                    replayed=False,
                    reason=item.get("reason"),
                )
            )

    logger.info(
        "ML inference idempotent replay served",
        extra={
            "model_type": meta.get("model_type"),
            "model_id": str(record.resource_id) if record.resource_id else None,
            "replayed_count": replayed_count,
            "ineligible_count": ineligible_count,
        },
    )
    return InferenceRunResponse(
        status=str(meta["overall_status"]),
        model_id=uuid.UUID(str(record.resource_id)),
        model_type=str(meta["model_type"]),
        model_version=str(meta["model_version"]),
        feature_schema_version=str(meta["feature_schema_version"]),
        feature_definitions_version=str(meta["feature_definitions_version"]),
        observation_cutoff=datetime.fromisoformat(str(meta["observation_cutoff"])),
        horizon_days=int(meta["horizon_days"]),
        currency_code=meta.get("response_currency_code"),
        predicted_at=datetime.fromisoformat(str(meta["predicted_at"])),
        cache_hit=False,
        requested_count=int(meta["requested_count"]),
        persisted_count=0,
        replayed_count=replayed_count,
        ineligible_count=ineligible_count,
        outcomes=outcomes_out,
    )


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


def _insert_prediction_row(
    session: Session,
    *,
    organization_id: uuid.UUID,
    model: MLModel,
    outcome: CustomerPredictionOutcome,
    observation_cutoff: datetime,
    horizon_days: int,
    currency_code: str,
    item_idempotency_key: str | None,
    key_hash: str | None,
    request_fingerprint: str,
    is_batch: bool,
) -> CustomerPrediction:
    """Insert one append-only prediction row (no silent partial batch replays)."""
    assert outcome.prediction is not None
    rec = outcome.prediction

    pred_type = prediction_type_for_model(ModelType(model.model_type)).value
    metadata: dict[str, Any] = {
        "observation_cutoff": observation_cutoff.astimezone(UTC).isoformat(),
        "request_fingerprint": request_fingerprint,
        "inference_mode": "batch" if is_batch else "single",
        "eligibility_status": InferenceStatus.OK.value,
        "dataset_provenance": model.dataset_provenance,
    }
    if key_hash is not None:
        metadata["idempotency_digest"] = key_hash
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
        idempotency_key=item_idempotency_key,
        prediction_metadata_json=metadata,
        predicted_at=rec.predicted_at,
    )

    try:
        with session.begin_nested():
            session.add(pred_row)
            session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError(
            message="idempotency_key conflicts with an existing prediction record.",
            code="IDEMPOTENCY_KEY_CONFLICT",
        ) from exc

    session.refresh(pred_row)
    return pred_row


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
    """Execute tenant-isolated inference with atomic request/batch-level idempotency."""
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
    started_at = time.perf_counter()

    # Serialize concurrent submissions sharing (organization_id, idempotency_key)
    # and check the canonical request-level idempotency record BEFORE model/feature work.
    key_hash: str | None = None
    request_fingerprint: str | None = None
    if idempotency_key is not None:
        lock_id = _idempotency_advisory_lock_key(principal.organization_id, idempotency_key)
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_id})
        key_hash = _hash_idempotency_key(principal.organization_id, idempotency_key)
        request_fingerprint = _build_canonical_fingerprint(
            organization_id=principal.organization_id,
            is_batch=is_batch,
            model_type=model_type,
            customer_ids=dedup_cids,
            observation_cutoff=cutoff,
            horizon_days=resolved_horizon,
            currency_code=currency_code,
            requested_model_id=requested_model_id,
        )
        existing_audit = _lookup_existing_idempotent_run(
            session,
            organization_id=principal.organization_id,
            key_hash=key_hash,
        )
        if existing_audit is not None:
            return _replay_from_audit_record(
                session,
                organization_id=principal.organization_id,
                record=existing_audit,
                expected_fingerprint=request_fingerprint,
            )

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
                "latency_ms": round((time.perf_counter() - started_at) * 1000.0, 2),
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

    if request_fingerprint is None:
        request_fingerprint = _build_canonical_fingerprint(
            organization_id=principal.organization_id,
            is_batch=is_batch,
            model_type=model_type,
            customer_ids=dedup_cids,
            observation_cutoff=cutoff,
            horizon_days=resolved_horizon,
            currency_code=currency_code,
            requested_model_id=requested_model_id,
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
        record_audit_event(
            session,
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            action="ml_inference.failed",
            resource_type="ml_model",
            resource_id=model.id,
            metadata={
                "model_type": model_type,
                "status": code,
                "is_batch": is_batch,
                "customer_count": len(dedup_cids),
                "latency_ms": round((time.perf_counter() - started_at) * 1000.0, 2),
            },
        )
        session.commit()
        raise AppError(
            code=code,
            message=msg,
            status_code=status_code,
            details=[{"status": code, "model_type": model_type}],
        ) from exc

    # Atomically persist all eligible predictions + canonical batch audit record in 1 transaction.
    outcomes_out: list[InferenceCustomerOutcomeResponse] = []
    outcomes_summary: list[dict[str, Any]] = []
    persisted_count = 0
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
            outcomes_summary.append(
                {
                    "customer_id": str(cid_uuid),
                    "status": outcome.status.value,
                    "prediction_id": None,
                    "reason": outcome.reason,
                }
            )
            continue

        item_key = (
            _derive_item_idempotency_key(idempotency_key, cid_uuid, is_batch=is_batch)
            if idempotency_key is not None
            else None
        )
        row = _insert_prediction_row(
            session,
            organization_id=principal.organization_id,
            model=model,
            outcome=outcome,
            observation_cutoff=cutoff,
            horizon_days=resolved_horizon,
            currency_code=resolved_currency,
            item_idempotency_key=item_key,
            key_hash=key_hash,
            request_fingerprint=request_fingerprint,
            is_batch=is_batch,
        )
        persisted_count += 1
        outcomes_out.append(
            InferenceCustomerOutcomeResponse(
                customer_id=cid_uuid,
                status=InferenceStatus.OK.value,
                prediction=CustomerPredictionResponse.model_validate(row),
                replayed=False,
                reason=None,
            )
        )
        outcomes_summary.append(
            {
                "customer_id": str(cid_uuid),
                "status": InferenceStatus.OK.value,
                "prediction_id": str(row.id),
                "reason": None,
            }
        )

    overall_status = InferenceStatus.OK.value if persisted_count > 0 else outcomes_out[0].status
    response_currency = resolved_currency if model_type == "value_regression" else None

    audit_meta: dict[str, Any] = {
        "model_type": model_type,
        "model_version": model.version,
        "overall_status": overall_status,
        "feature_schema_version": model.feature_schema_version,
        "feature_definitions_version": model.feature_definitions_version,
        "observation_cutoff": cutoff.isoformat(),
        "horizon_days": resolved_horizon,
        "response_currency_code": response_currency,
        "predicted_at": batch_result.predicted_at.isoformat(),
        "requested_count": len(dedup_cids),
        "persisted_count": persisted_count,
        "replayed_count": 0,
        "ineligible_count": ineligible_count,
        "cache_hit": loaded.cache_hit,
        "latency_ms": round((time.perf_counter() - started_at) * 1000.0, 2),
    }
    if key_hash is not None:
        audit_meta["idempotency_digest"] = key_hash
        audit_meta["request_fingerprint"] = request_fingerprint
        audit_meta["outcomes_summary"] = outcomes_summary

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action="ml_inference.batch_executed" if is_batch else "ml_inference.executed",
        resource_type="ml_model",
        resource_id=model.id,
        metadata=audit_meta,
    )
    session.commit()

    logger.info(
        "ML inference completed",
        extra={
            "model_type": model_type,
            "model_id": str(model.id),
            "status_code": overall_status,
            "persisted_count": persisted_count,
            "replayed_count": 0,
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
        currency_code=response_currency,
        predicted_at=batch_result.predicted_at,
        cache_hit=loaded.cache_hit,
        requested_count=len(dedup_cids),
        persisted_count=persisted_count,
        replayed_count=0,
        ineligible_count=ineligible_count,
        outcomes=outcomes_out,
    )

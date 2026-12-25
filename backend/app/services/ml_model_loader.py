"""Registry-backed secure ML model loader with bounded LRU cache and strict eligibility checks."""

from __future__ import annotations

import logging
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from customer360_ml.contracts.models import ArtifactReference
from customer360_ml.features.feature_definitions import (
    FEATURE_DEFINITIONS_VERSION,
    FEATURE_SCHEMA_VERSION,
)
from customer360_ml.prediction import InferenceStatus, load_verified_pipeline
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ValidationAppError
from app.models.ml import MLModel
from app.services.ml_registry_service import verify_registry_artifact_integrity

logger = logging.getLogger(__name__)

_CACHE_LOCK = threading.Lock()
_PIPELINE_CACHE: OrderedDict[tuple[str, str, str, str], Any] = OrderedDict()


@dataclass(frozen=True, slots=True)
class LoadedProductionModel:
    """Verified, eligible active production model paired with its loaded sklearn Pipeline."""

    model: MLModel
    pipeline: Any
    cache_hit: bool


@dataclass(frozen=True, slots=True)
class ModelLoadFailure:
    """Structured non-raising outcome when inference cannot safely load a model."""

    status: InferenceStatus
    message: str
    model_id: uuid.UUID | None = None
    model_version: str | None = None


def invalidate_model_cache(
    *,
    organization_id: uuid.UUID | None = None,
    model_id: uuid.UUID | None = None,
) -> int:
    """Explicitly evict cached model pipelines (by org, model_id, or all)."""
    org_str = str(organization_id) if organization_id is not None else None
    mid_str = str(model_id) if model_id is not None else None
    removed = 0
    with _CACHE_LOCK:
        keys = [
            k
            for k in _PIPELINE_CACHE
            if (org_str is None or k[0] == org_str) and (mid_str is None or k[1] == mid_str)
        ]
        for k in keys:
            _PIPELINE_CACHE.pop(k, None)
            removed += 1
    return removed


def clear_model_cache() -> int:
    """Clear the entire in-process inference pipeline cache."""
    return invalidate_model_cache()


def model_cache_size() -> int:
    """Return current number of cached pipelines (for diagnostics and tests)."""
    with _CACHE_LOCK:
        return len(_PIPELINE_CACHE)


def _get_cached_pipeline(key: tuple[str, str, str, str], max_items: int) -> Any | None:
    if max_items <= 0:
        return None
    with _CACHE_LOCK:
        obj = _PIPELINE_CACHE.get(key)
        if obj is not None:
            _PIPELINE_CACHE.move_to_end(key)
        return obj


def _put_cached_pipeline(key: tuple[str, str, str, str], pipeline: Any, max_items: int) -> None:
    if max_items <= 0:
        return
    with _CACHE_LOCK:
        _PIPELINE_CACHE[key] = pipeline
        _PIPELINE_CACHE.move_to_end(key)
        while len(_PIPELINE_CACHE) > max_items:
            _PIPELINE_CACHE.popitem(last=False)


def check_model_eligibility(
    model: MLModel,
    *,
    organization_id: uuid.UUID,
    expected_model_type: str,
    currency_code: str | None = None,
    expected_horizon_days: int | None = None,
) -> ModelLoadFailure | None:
    """Verify all 10 Stage 6 production model eligibility invariants before any artifact load."""
    if model.organization_id != organization_id:
        return ModelLoadFailure(
            status=InferenceStatus.MODEL_UNAVAILABLE,
            message="No eligible active production model found for this organization.",
        )
    if model.model_type != expected_model_type:
        return ModelLoadFailure(
            status=InferenceStatus.MODEL_UNAVAILABLE,
            message=(
                f"Model type mismatch: expected '{expected_model_type}', got '{model.model_type}'."
            ),
            model_id=model.id,
            model_version=model.version,
        )
    if model.status != "trained":
        return ModelLoadFailure(
            status=InferenceStatus.MODEL_UNAVAILABLE,
            message=(
                f"Model '{model.version}' is not eligible for inference (status='{model.status}')."
            ),
            model_id=model.id,
            model_version=model.version,
        )
    if not model.is_active:
        return ModelLoadFailure(
            status=InferenceStatus.MODEL_UNAVAILABLE,
            message=f"Model '{model.version}' is inactive and cannot serve production inference.",
            model_id=model.id,
            model_version=model.version,
        )
    if model.dataset_provenance != "production":
        return ModelLoadFailure(
            status=InferenceStatus.MODEL_UNAVAILABLE,
            message=(
                f"Model provenance '{model.dataset_provenance}' is forbidden for "
                "production inference."
            ),
            model_id=model.id,
            model_version=model.version,
        )
    if (
        not model.artifact_key
        or not model.artifact_checksum_sha256
        or model.artifact_size_bytes is None
        or model.serializer != "joblib"
    ):
        return ModelLoadFailure(
            status=InferenceStatus.ARTIFACT_INTEGRITY_FAILURE,
            message="Model artifact metadata is incomplete or uses an unsupported serializer.",
            model_id=model.id,
            model_version=model.version,
        )
    if model.feature_schema_version != FEATURE_SCHEMA_VERSION:
        return ModelLoadFailure(
            status=InferenceStatus.FEATURE_SCHEMA_MISMATCH,
            message=(
                f"Model feature_schema_version '{model.feature_schema_version}' is incompatible "
                f"with runtime schema '{FEATURE_SCHEMA_VERSION}'."
            ),
            model_id=model.id,
            model_version=model.version,
        )
    if model.feature_definitions_version != FEATURE_DEFINITIONS_VERSION:
        return ModelLoadFailure(
            status=InferenceStatus.FEATURE_SCHEMA_MISMATCH,
            message=(
                f"Model feature_definitions_version '{model.feature_definitions_version}' is "
                f"incompatible with runtime definitions '{FEATURE_DEFINITIONS_VERSION}'."
            ),
            model_id=model.id,
            model_version=model.version,
        )
    if expected_model_type == "value_regression":
        if not currency_code or not model.currency_code:
            return ModelLoadFailure(
                status=InferenceStatus.INVALID_CURRENCY,
                message="CLV inference requires an ISO 4217 currency_code on model and request.",
                model_id=model.id,
                model_version=model.version,
            )
        if model.currency_code != currency_code:
            return ModelLoadFailure(
                status=InferenceStatus.INVALID_CURRENCY,
                message=(
                    f"Requested currency '{currency_code}' does not match active CLV model "
                    f"currency '{model.currency_code}'."
                ),
                model_id=model.id,
                model_version=model.version,
            )
    if expected_horizon_days is not None:
        registered_horizon = model.hyperparameters_json.get("horizon_days")
        if registered_horizon is not None and int(registered_horizon) != expected_horizon_days:
            return ModelLoadFailure(
                status=InferenceStatus.MODEL_UNAVAILABLE,
                message=(
                    f"Requested horizon_days ({expected_horizon_days}) does not match "
                    f"model horizon_days ({registered_horizon})."
                ),
                model_id=model.id,
                model_version=model.version,
            )
    return None


def resolve_and_load_production_model(
    session: Session,
    *,
    organization_id: uuid.UUID,
    model_type: str,
    storage_root: Path,
    cache_max_items: int,
    currency_code: str | None = None,
    requested_model_id: uuid.UUID | None = None,
    expected_horizon_days: int | None = None,
) -> LoadedProductionModel | ModelLoadFailure:
    """Resolve the active production model (never falls back to synthetic/inactive) and load it."""
    if requested_model_id is not None:
        model = session.execute(
            select(MLModel).where(
                MLModel.id == requested_model_id,
                MLModel.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if model is None:
            logger.info(
                "ML model eligibility rejected: requested model not found",
                extra={"model_type": model_type, "reason": "not_found"},
            )
            return ModelLoadFailure(
                status=InferenceStatus.MODEL_UNAVAILABLE,
                message="Requested ML model was not found in this organization.",
            )
    else:
        model = session.execute(
            select(MLModel).where(
                MLModel.organization_id == organization_id,
                MLModel.model_type == model_type,
                MLModel.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if model is None:
            logger.info(
                "ML model eligibility rejected: no active production model",
                extra={"model_type": model_type, "reason": "no_active_model"},
            )
            return ModelLoadFailure(
                status=InferenceStatus.MODEL_UNAVAILABLE,
                message=(
                    f"No active production '{model_type}' model is registered for this "
                    "organization."
                ),
            )

    failure = check_model_eligibility(
        model,
        organization_id=organization_id,
        expected_model_type=model_type,
        currency_code=currency_code,
        expected_horizon_days=expected_horizon_days,
    )
    if failure is not None:
        invalidate_model_cache(organization_id=organization_id, model_id=model.id)
        logger.warning(
            "ML model eligibility rejected",
            extra={
                "model_type": model_type,
                "model_id": str(model.id),
                "status_code": failure.status.value,
            },
        )
        return failure

    assert model.artifact_key is not None
    assert model.artifact_checksum_sha256 is not None
    assert model.artifact_size_bytes is not None
    assert model.serializer is not None

    cache_key = (
        str(organization_id),
        str(model.id),
        model.version,
        model.artifact_checksum_sha256,
    )
    cached = _get_cached_pipeline(cache_key, cache_max_items)
    if cached is not None:
        return LoadedProductionModel(model=model, pipeline=cached, cache_hit=True)

    # Full artifact verification happens strictly BEFORE deserialization.
    try:
        verify_registry_artifact_integrity(
            storage_root,
            organization_id=organization_id,
            model=model,
        )
        ref = ArtifactReference(
            storage_key=model.artifact_key,
            checksum_sha256=model.artifact_checksum_sha256,
            size_bytes=model.artifact_size_bytes,
            serializer=model.serializer,
            created_at=model.trained_at or datetime.now(UTC),
        )
        pipeline = load_verified_pipeline(
            storage_root,
            organization_id=str(organization_id),
            ref=ref,
        )
    except (ValidationAppError, FileNotFoundError, ValueError) as exc:
        logger.error(
            "ML artifact verification failed",
            extra={
                "model_type": model_type,
                "model_id": str(model.id),
                "error_type": type(exc).__name__,
            },
        )
        return ModelLoadFailure(
            status=InferenceStatus.ARTIFACT_INTEGRITY_FAILURE,
            message="Model artifact verification failed; refusing to deserialize.",
            model_id=model.id,
            model_version=model.version,
        )

    _put_cached_pipeline(cache_key, pipeline, cache_max_items)
    logger.info(
        "ML artifact verified and loaded",
        extra={
            "model_type": model_type,
            "model_id": str(model.id),
            "version": model.version,
            "cache_hit": False,
        },
    )
    return LoadedProductionModel(model=model, pipeline=pipeline, cache_hit=False)

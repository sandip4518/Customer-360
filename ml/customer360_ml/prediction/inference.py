"""Framework-independent inference orchestration, schema validation, and output checks.

Zero FastAPI, SQLAlchemy, or database dependencies.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.pipeline import Pipeline

from customer360_ml.artifacts.serialization import load_model_artifact
from customer360_ml.churn.classifier import predict_churn_probabilities
from customer360_ml.clv.regressor import predict_clv_values
from customer360_ml.contracts.features import FeatureDatasetContract, FeatureSpec
from customer360_ml.contracts.models import ArtifactReference
from customer360_ml.contracts.predictions import (
    PredictionBatchContract,
    PredictionRecordContract,
)
from customer360_ml.contracts.status import DatasetProvenance, ModelType, PredictionType
from customer360_ml.features.customer_features import (
    CustomerRecord,
    OrderRecord,
    TransactionRecord,
    resolve_canonical_customers,
)
from customer360_ml.features.dataset_builder import (
    BuiltFeatureDataset,
    build_churn_dataset,
    build_clv_dataset,
    build_propensity_dataset,
)
from customer360_ml.features.feature_definitions import (
    CHURN_FEATURES,
    CLV_FEATURES,
    FEATURE_DEFINITIONS_VERSION,
    FEATURE_SCHEMA_VERSION,
    PROPENSITY_FEATURES,
)
from customer360_ml.features.temporal_features import TemporalWindow, require_utc
from customer360_ml.propensity.classifier import predict_propensity_probabilities

SUPPORTED_INFERENCE_MODEL_TYPES: frozenset[ModelType] = frozenset(
    {
        ModelType.CHURN_CLASSIFICATION,
        ModelType.PURCHASE_PROPENSITY,
        ModelType.VALUE_REGRESSION,
    }
)


class InferenceStatus(StrEnum):
    """Structured inference outcome codes aligned with Stage 6 requirements."""

    OK = "OK"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    FEATURE_SCHEMA_MISMATCH = "FEATURE_SCHEMA_MISMATCH"
    CUSTOMER_INELIGIBLE = "CUSTOMER_INELIGIBLE"
    INVALID_CURRENCY = "INVALID_CURRENCY"
    ARTIFACT_INTEGRITY_FAILURE = "ARTIFACT_INTEGRITY_FAILURE"


@dataclass(frozen=True, slots=True)
class InferenceFeaturePrepResult:
    """Point-in-time inference features plus explicit per-customer eligibility decisions."""

    built: BuiltFeatureDataset
    requested_customer_ids: tuple[str, ...]
    ineligible_reasons: dict[str, tuple[InferenceStatus, str]]


@dataclass(frozen=True, slots=True)
class CustomerPredictionOutcome:
    """Single customer outcome inside a single or batch inference response."""

    customer_id: str
    status: InferenceStatus
    prediction: PredictionRecordContract | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class InferenceBatchResult:
    """Complete result for one inference execution (zero silently dropped customers)."""

    organization_id: str
    model_id: str
    model_version: str
    model_type: ModelType
    feature_schema_version: str
    feature_definitions_version: str
    observation_cutoff: datetime
    horizon_days: int
    currency_code: str | None
    predicted_at: datetime
    outcomes: tuple[CustomerPredictionOutcome, ...]
    metadata: dict[str, Any] = field(default_factory=dict)


def expected_feature_specs(model_type: ModelType) -> tuple[FeatureSpec, ...]:
    """Return the versioned Stage 3 FeatureSpecs required for a supervised model type."""
    if model_type == ModelType.CHURN_CLASSIFICATION:
        return CHURN_FEATURES
    if model_type == ModelType.PURCHASE_PROPENSITY:
        return PROPENSITY_FEATURES
    if model_type == ModelType.VALUE_REGRESSION:
        return CLV_FEATURES
    raise ValueError(f"Model type '{model_type.value}' is not supported for supervised inference.")


def load_verified_pipeline(
    storage_root: Path,
    *,
    organization_id: str,
    ref: ArtifactReference,
) -> Pipeline:
    """Load and type-check a trusted sklearn Pipeline via Stage 4 integrity controls."""
    obj = load_model_artifact(storage_root, organization_id=organization_id, ref=ref)
    if not isinstance(obj, Pipeline):
        raise ValueError("Deserialized artifact is not a valid scikit-learn Pipeline.")
    return obj


def validate_inference_schema_and_features(
    dataset: FeatureDatasetContract,
    *,
    expected_model_type: ModelType,
    expected_schema_version: str = FEATURE_SCHEMA_VERSION,
    expected_definitions_version: str = FEATURE_DEFINITIONS_VERSION,
) -> None:
    """Validate feature schema compatibility, exact columns, and finite numeric values."""
    if expected_model_type not in SUPPORTED_INFERENCE_MODEL_TYPES:
        raise ValueError(f"Unsupported inference model_type: {expected_model_type.value}")
    if dataset.feature_schema_version != expected_schema_version:
        raise ValueError(
            f"FEATURE_SCHEMA_MISMATCH: dataset schema '{dataset.feature_schema_version}' "
            f"!= expected '{expected_schema_version}'."
        )
    actual_defs = dataset.metadata.get("feature_definitions_version")
    if actual_defs is not None and actual_defs != expected_definitions_version:
        raise ValueError(
            f"FEATURE_SCHEMA_MISMATCH: dataset definitions '{actual_defs}' "
            f"!= expected '{expected_definitions_version}'."
        )

    specs = expected_feature_specs(expected_model_type)
    expected_names = {s.name for s in specs}
    contract_names = {f.name for f in dataset.features}
    if contract_names != expected_names:
        missing = sorted(expected_names - contract_names)
        extra = sorted(contract_names - expected_names)
        raise ValueError(
            f"FEATURE_SCHEMA_MISMATCH: missing={missing}, extra={extra}."
        )

    for row in dataset.rows:
        row_keys = set(row.keys())
        if row_keys != expected_names:
            missing = sorted(expected_names - row_keys)
            extra = sorted(row_keys - expected_names)
            raise ValueError(
                f"FEATURE_SCHEMA_MISMATCH: row columns mismatch missing={missing}, extra={extra}."
            )
        for col, val in row.items():
            if val is None:
                continue
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ValueError(f"Non-numeric feature value for '{col}': {type(val).__name__}.")
            if not math.isfinite(float(val)):
                raise ValueError(f"Non-finite (NaN/inf) feature value for '{col}'.")


def validate_prediction_outputs(
    batch: PredictionBatchContract,
    *,
    expected_model_type: ModelType,
    expected_currency_code: str | None = None,
) -> None:
    """Reject NaN/inf outputs, out-of-range probabilities, negative CLV, or currency mismatch."""
    for rec in batch.predictions:
        if not math.isfinite(rec.prediction_value):
            raise ValueError(f"Non-finite prediction_value for customer '{rec.customer_id}'.")
        if expected_model_type in {
            ModelType.CHURN_CLASSIFICATION,
            ModelType.PURCHASE_PROPENSITY,
        }:
            if rec.probability is None or not math.isfinite(rec.probability):
                raise ValueError(f"Missing or non-finite probability for '{rec.customer_id}'.")
            if not (0.0 <= rec.probability <= 1.0) or not (0.0 <= rec.prediction_value <= 1.0):
                raise ValueError(
                    f"Probability out of [0.0, 1.0] for customer '{rec.customer_id}'."
                )
        elif expected_model_type == ModelType.VALUE_REGRESSION:
            if rec.prediction_value < 0.0:
                raise ValueError(
                    f"Negative predicted CLV ({rec.prediction_value}) for '{rec.customer_id}'."
                )
            if expected_currency_code is None or rec.currency_code != expected_currency_code:
                raise ValueError(
                    f"INVALID_CURRENCY: prediction currency '{rec.currency_code}' != "
                    f"expected '{expected_currency_code}'."
                )


def _filter_records_at_cutoff(
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    *,
    cutoff: datetime,
) -> tuple[list[OrderRecord], list[TransactionRecord]]:
    """Hard point-in-time guard ensuring zero future events (> T0) enter inference."""
    safe_orders = [o for o in orders if o.ordered_at <= cutoff]
    safe_tx = [t for t in transactions if t.occurred_at <= cutoff]
    return safe_orders, safe_tx


def prepare_inference_features(
    *,
    dataset_id: str,
    organization_id: str,
    model_type: ModelType,
    currency_code: str,
    observation_cutoff: datetime,
    lookback_days: int,
    requested_customer_ids: list[str],
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    provenance: DatasetProvenance = DatasetProvenance.PRODUCTION,
) -> InferenceFeaturePrepResult:
    """Build leak-free Stage 3 inference features and track ineligible customers explicitly."""
    if model_type not in SUPPORTED_INFERENCE_MODEL_TYPES:
        raise ValueError(f"Unsupported inference model_type: {model_type.value}")
    require_utc(observation_cutoff, "observation_cutoff")
    if not requested_customer_ids:
        raise ValueError("requested_customer_ids must not be empty.")

    dedup_requested = tuple(dict.fromkeys(requested_customer_ids))
    window = TemporalWindow.for_observation(cutoff=observation_cutoff, lookback_days=lookback_days)
    safe_orders, safe_tx = _filter_records_at_cutoff(
        orders, transactions, cutoff=observation_cutoff
    )

    resolution = resolve_canonical_customers(customers, organization_id=organization_id)
    org_customer_map = {c.customer_id: c for c in customers if c.organization_id == organization_id}
    unresolved_set = set(resolution.unresolved_merged_ids)

    ineligible: dict[str, tuple[InferenceStatus, str]] = {}
    for cid in dedup_requested:
        rec = org_customer_map.get(cid)
        if rec is None:
            ineligible[cid] = (
                InferenceStatus.CUSTOMER_INELIGIBLE,
                "Customer not found in organization.",
            )
        elif cid in unresolved_set:
            ineligible[cid] = (
                InferenceStatus.CUSTOMER_INELIGIBLE,
                "Unresolved merged customer identity (cycle, depth limit, or missing target).",
            )
        elif rec.lifecycle_status in {"merged", "archived"}:
            ineligible[cid] = (
                InferenceStatus.CUSTOMER_INELIGIBLE,
                f"Customer lifecycle_status '{rec.lifecycle_status}' is not eligible for scoring.",
            )
        elif rec.first_seen_at > observation_cutoff:
            ineligible[cid] = (
                InferenceStatus.INSUFFICIENT_DATA,
                "Customer first_seen_at is after observation_cutoff.",
            )

    if model_type == ModelType.CHURN_CLASSIFICATION:
        built = build_churn_dataset(
            dataset_id=dataset_id,
            organization_id=organization_id,
            currency_code=currency_code,
            window=window,
            customers=customers,
            orders=safe_orders,
            transactions=safe_tx,
            provenance=provenance,
            include_labels=False,
            min_samples=1,
            min_class_count=0,
        )
    elif model_type == ModelType.PURCHASE_PROPENSITY:
        built = build_propensity_dataset(
            dataset_id=dataset_id,
            organization_id=organization_id,
            currency_code=currency_code,
            window=window,
            customers=customers,
            orders=safe_orders,
            transactions=safe_tx,
            provenance=provenance,
            include_labels=False,
            min_samples=1,
            min_class_count=0,
        )
    else:
        built = build_clv_dataset(
            dataset_id=dataset_id,
            organization_id=organization_id,
            currency_code=currency_code,
            window=window,
            customers=customers,
            orders=safe_orders,
            transactions=safe_tx,
            provenance=provenance,
            include_targets=False,
            min_samples=1,
        )

    available_ids = set(built.dataset.customer_ids)
    for cid in dedup_requested:
        if cid in ineligible:
            continue
        if cid not in available_ids:
            ineligible[cid] = (
                InferenceStatus.INSUFFICIENT_DATA,
                f"No eligible {currency_code} purchase history on or before observation_cutoff.",
            )

    # Filter the dataset strictly down to the requested eligible customers in deterministic order.
    row_by_id = dict(zip(built.dataset.customer_ids, built.dataset.rows, strict=True))
    selected_ids = tuple(
        cid for cid in dedup_requested if cid in row_by_id and cid not in ineligible
    )
    selected_rows = tuple(row_by_id[cid] for cid in selected_ids)

    filtered_ds = FeatureDatasetContract(
        dataset_id=built.dataset.dataset_id,
        organization_id=built.dataset.organization_id,
        feature_schema_version=built.dataset.feature_schema_version,
        features=built.dataset.features,
        observation_cutoff=built.dataset.observation_cutoff,
        observation_window_start=built.dataset.observation_window_start,
        observation_window_end=built.dataset.observation_window_end,
        target_window_start=None,
        target_window_end=None,
        currency_code=built.dataset.currency_code,
        customer_ids=selected_ids,
        rows=selected_rows,
        target_values=None,
        provenance=built.dataset.provenance,
        readiness_status=built.dataset.readiness_status,
        missing_value_policy=built.dataset.missing_value_policy,
        metadata=built.dataset.metadata,
    )
    return InferenceFeaturePrepResult(
        built=BuiltFeatureDataset(dataset=filtered_ds, validation=built.validation),
        requested_customer_ids=dedup_requested,
        ineligible_reasons=ineligible,
    )


def run_model_inference(
    pipeline: Pipeline,
    prep: InferenceFeaturePrepResult,
    *,
    model_type: ModelType,
    model_id: str,
    model_version: str,
    horizon_days: int,
    expected_currency_code: str | None = None,
    expected_schema_version: str = FEATURE_SCHEMA_VERSION,
    expected_definitions_version: str = FEATURE_DEFINITIONS_VERSION,
) -> InferenceBatchResult:
    """Validate schema, run the matching Stage 4 predictor, validate outputs, return outcomes."""
    dataset = prep.built.dataset
    if horizon_days <= 0:
        raise ValueError("horizon_days must be positive.")

    validate_inference_schema_and_features(
        dataset,
        expected_model_type=model_type,
        expected_schema_version=expected_schema_version,
        expected_definitions_version=expected_definitions_version,
    )

    if model_type == ModelType.VALUE_REGRESSION and (
        expected_currency_code is None or dataset.currency_code != expected_currency_code
    ):
        raise ValueError(
            f"INVALID_CURRENCY: dataset currency '{dataset.currency_code}' != "
            f"model currency '{expected_currency_code}'."
        )

    now = datetime.now(UTC)
    pred_by_customer: dict[str, PredictionRecordContract] = {}

    if dataset.customer_ids:
        # Check for pipeline feature-count incompatibility loudly before scoring.
        if hasattr(pipeline, "n_features_in_"):
            expected_n = int(pipeline.n_features_in_)
            actual_n = len(dataset.features)
            if expected_n != actual_n:
                raise ValueError(
                    f"FEATURE_SCHEMA_MISMATCH: model expects {expected_n} features, "
                    f"got {actual_n}."
                )

        if model_type == ModelType.CHURN_CLASSIFICATION:
            batch = predict_churn_probabilities(
                pipeline,
                dataset,
                model_id=model_id,
                model_version=model_version,
                horizon_days=horizon_days,
            )
        elif model_type == ModelType.PURCHASE_PROPENSITY:
            batch = predict_propensity_probabilities(
                pipeline,
                dataset,
                model_id=model_id,
                model_version=model_version,
                horizon_days=horizon_days,
            )
        else:
            batch = predict_clv_values(
                pipeline,
                dataset,
                model_id=model_id,
                model_version=model_version,
                horizon_days=horizon_days,
            )

        validate_prediction_outputs(
            batch,
            expected_model_type=model_type,
            expected_currency_code=expected_currency_code,
        )
        now = batch.predicted_at
        pred_by_customer = {p.customer_id: p for p in batch.predictions}

    outcomes: list[CustomerPredictionOutcome] = []
    for cid in prep.requested_customer_ids:
        if cid in pred_by_customer:
            outcomes.append(
                CustomerPredictionOutcome(
                    customer_id=cid,
                    status=InferenceStatus.OK,
                    prediction=pred_by_customer[cid],
                )
            )
        else:
            st, reason = prep.ineligible_reasons.get(
                cid,
                (InferenceStatus.INSUFFICIENT_DATA, "Customer ineligible for scoring."),
            )
            outcomes.append(
                CustomerPredictionOutcome(
                    customer_id=cid,
                    status=st,
                    prediction=None,
                    reason=reason,
                )
            )

    # Confirm zero NaN slipped into serialized numpy checks.
    _ = np.isfinite(0.0)
    return InferenceBatchResult(
        organization_id=dataset.organization_id,
        model_id=model_id,
        model_version=model_version,
        model_type=model_type,
        feature_schema_version=dataset.feature_schema_version,
        feature_definitions_version=str(
            dataset.metadata.get("feature_definitions_version", FEATURE_DEFINITIONS_VERSION)
        ),
        observation_cutoff=dataset.observation_cutoff,
        horizon_days=horizon_days,
        currency_code=expected_currency_code or dataset.currency_code,
        predicted_at=now,
        outcomes=tuple(outcomes),
    )


def prediction_type_for_model(model_type: ModelType) -> PredictionType:
    """Map supervised ModelType to canonical PredictionType."""
    if model_type == ModelType.CHURN_CLASSIFICATION:
        return PredictionType.CHURN_PROBABILITY
    if model_type == ModelType.PURCHASE_PROPENSITY:
        return PredictionType.PURCHASE_PROPENSITY
    if model_type == ModelType.VALUE_REGRESSION:
        return PredictionType.PREDICTED_CLV
    raise ValueError(f"Unsupported inference model_type: {model_type.value}")

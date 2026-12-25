"""Typed enums and strict lifecycle transition rules for Customer 360 ML."""

from __future__ import annotations

from enum import StrEnum


class ModelType(StrEnum):
    """Four distinct ML problem types supported by Customer 360 Phase 7."""

    KMEANS_SEGMENTATION = "kmeans_segmentation"
    CHURN_CLASSIFICATION = "churn_classification"
    PURCHASE_PROPENSITY = "purchase_propensity"
    VALUE_REGRESSION = "value_regression"


class PredictionType(StrEnum):
    """Output prediction types mapped 1:1 to ModelType."""

    SEGMENT_ASSIGNMENT = "segment_assignment"
    CHURN_PROBABILITY = "churn_probability"
    PURCHASE_PROPENSITY = "purchase_propensity"
    PREDICTED_CLV = "predicted_clv"


class ModelStatus(StrEnum):
    """Approved model lifecycle states (kept strictly separate from `is_active`)."""

    NOT_STARTED = "not_started"
    INSUFFICIENT_DATA = "insufficient_data"
    TRAINING = "training"
    TRAINED = "trained"
    FAILED = "failed"
    RETIRED = "retired"


class DataReadinessStatus(StrEnum):
    """Readiness classification for a dataset or ML problem."""

    READY = "ready"
    INSUFFICIENT_DATA = "insufficient_data"
    BLOCKED = "blocked"


class DatasetProvenance(StrEnum):
    """Explicit origin label preventing synthetic/test models from production activation."""

    PRODUCTION = "production"
    SYNTHETIC_TEST = "synthetic_test"
    BENCHMARK = "benchmark"


class LifecycleTransitionError(ValueError):
    """Raised when an invalid model lifecycle transition or activation is attempted."""


# Strict allowed state transitions. `insufficient_data` is a valid readiness outcome,
# NOT a training failure, and may be re-evaluated into `training` once enough data arrives.
ALLOWED_MODEL_TRANSITIONS: dict[ModelStatus, frozenset[ModelStatus]] = {
    ModelStatus.NOT_STARTED: frozenset(
        {ModelStatus.INSUFFICIENT_DATA, ModelStatus.TRAINING, ModelStatus.RETIRED}
    ),
    ModelStatus.INSUFFICIENT_DATA: frozenset(
        {ModelStatus.INSUFFICIENT_DATA, ModelStatus.TRAINING, ModelStatus.RETIRED}
    ),
    ModelStatus.TRAINING: frozenset(
        {ModelStatus.TRAINED, ModelStatus.FAILED, ModelStatus.INSUFFICIENT_DATA}
    ),
    ModelStatus.TRAINED: frozenset({ModelStatus.RETIRED}),
    ModelStatus.FAILED: frozenset({ModelStatus.TRAINING, ModelStatus.RETIRED}),
    ModelStatus.RETIRED: frozenset(),
}


def validate_model_transition(current: ModelStatus, target: ModelStatus) -> None:
    """Validate a lifecycle transition and raise LifecycleTransitionError if forbidden."""
    if target not in ALLOWED_MODEL_TRANSITIONS[current]:
        raise LifecycleTransitionError(
            f"Invalid model lifecycle transition: {current.value} -> {target.value}"
        )


def validate_activation_eligibility(
    *,
    status: ModelStatus,
    provenance: DatasetProvenance,
) -> None:
    """Enforce that only trained, non-synthetic production models may be activated."""
    if status != ModelStatus.TRAINED:
        raise LifecycleTransitionError(
            f"Only models in status 'trained' may become active; got '{status.value}'."
        )
    if provenance != DatasetProvenance.PRODUCTION:
        raise LifecycleTransitionError(
            f"Models trained on '{provenance.value}' datasets may never be activated "
            "for production."
        )

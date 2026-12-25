"""Typed model-specific evaluation contracts (no invented metric values)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from customer360_ml.contracts.status import DatasetProvenance, ModelType


@dataclass(frozen=True, slots=True)
class SegmentationMetrics:
    """Unsupervised evaluation metrics for K-Means customer segmentation."""

    cluster_count: int
    inertia: float
    cluster_sizes: dict[int, int]
    silhouette_score: float | None = None
    davies_bouldin_index: float | None = None
    calinski_harabasz_score: float | None = None


@dataclass(frozen=True, slots=True)
class ClassificationMetrics:
    """Holdout evaluation metrics for binary classifiers (churn & propensity)."""

    sample_count: int
    positive_count: int
    negative_count: int
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    roc_auc: float | None = None
    pr_auc: float | None = None
    brier_score: float | None = None
    confusion_matrix: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RegressionMetrics:
    """Holdout evaluation metrics for continuous CLV value regression."""

    sample_count: int
    currency_code: str
    mae: float | None = None
    rmse: float | None = None
    r2: float | None = None
    mean_residual: float | None = None
    median_absolute_error: float | None = None


ModelMetrics = SegmentationMetrics | ClassificationMetrics | RegressionMetrics


@dataclass(frozen=True, slots=True)
class EvaluationResultContract:
    """Structured, reproducible evaluation report tied to a model version."""

    model_type: ModelType
    model_version: str
    feature_schema_version: str
    dataset_id: str
    dataset_provenance: DatasetProvenance
    evaluated_at: datetime
    metrics: ModelMetrics
    split_strategy: str
    notes: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.evaluated_at.tzinfo is None:
            raise ValueError("evaluated_at must be timezone-aware (UTC).")
        if self.model_type == ModelType.KMEANS_SEGMENTATION and not isinstance(
            self.metrics, SegmentationMetrics
        ):
            raise ValueError("kmeans_segmentation requires SegmentationMetrics.")
        if self.model_type in {
            ModelType.CHURN_CLASSIFICATION,
            ModelType.PURCHASE_PROPENSITY,
        } and not isinstance(self.metrics, ClassificationMetrics):
            raise ValueError(f"{self.model_type.value} requires ClassificationMetrics.")
        if self.model_type == ModelType.VALUE_REGRESSION and not isinstance(
            self.metrics, RegressionMetrics
        ):
            raise ValueError("value_regression requires RegressionMetrics.")

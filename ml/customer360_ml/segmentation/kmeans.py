"""Deterministic K-Means customer segmentation (no fabricated business segment labels)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sklearn.cluster import KMeans
from sklearn.pipeline import Pipeline

from customer360_ml.config import CURRENT_TRAINING_CONFIG_VERSION, DEFAULT_RANDOM_SEED
from customer360_ml.contracts import (
    DataReadinessStatus,
    EvaluationResultContract,
    FeatureDatasetContract,
    ModelMetadataContract,
    ModelStatus,
    ModelType,
    PredictionBatchContract,
    PredictionRecordContract,
    PredictionType,
    TrainingConfigContract,
)
from customer360_ml.evaluation.segmentation import evaluate_segmentation
from customer360_ml.features.validation import validate_feature_dataset
from customer360_ml.preprocessing.pipelines import (
    assert_all_finite,
    build_numeric_preprocessor,
    dataset_to_matrix,
)
from customer360_ml.training.trainer import ModelTrainingResult


@dataclass(frozen=True, slots=True)
class KMeansConfig:
    """Configuration for deterministic K-Means segmentation."""

    n_clusters: int = 3
    random_seed: int = DEFAULT_RANDOM_SEED
    n_init: int = 10
    max_iter: int = 300
    min_customers: int = 6

    def __post_init__(self) -> None:
        if self.n_clusters < 2:
            raise ValueError("n_clusters must be >= 2.")
        if self.random_seed < 0:
            raise ValueError("random_seed must be non-negative.")
        if self.min_customers < self.n_clusters:
            raise ValueError("min_customers must be >= n_clusters.")


@dataclass(frozen=True, slots=True)
class ClusterProfile:
    """Measured centroid summary for one cluster (neutral label until interpreted)."""

    cluster_id: int
    label: str
    size: int
    feature_means: dict[str, float]


def _build_profiles(
    x_raw_imputed: np.ndarray[Any, Any],
    labels: np.ndarray[Any, Any],
    feature_names: tuple[str, ...],
) -> tuple[ClusterProfile, ...]:
    profiles: list[ClusterProfile] = []
    for cid in sorted(int(v) for v in np.unique(labels)):
        mask = labels == cid
        means = {
            name: round(float(np.mean(x_raw_imputed[mask, idx])), 4)
            for idx, name in enumerate(feature_names)
        }
        profiles.append(
            ClusterProfile(
                cluster_id=cid,
                label=f"cluster_{cid}",
                size=int(np.sum(mask)),
                feature_means=means,
            )
        )
    return tuple(profiles)


def train_kmeans_segmentation(
    dataset: FeatureDatasetContract,
    *,
    model_id: str,
    model_version: str,
    config: KMeansConfig | None = None,
) -> ModelTrainingResult:
    """Train deterministic K-Means pipeline strictly inside a reproducible sklearn Pipeline."""
    cfg = config or KMeansConfig()
    report = validate_feature_dataset(dataset, min_rows=cfg.min_customers)
    if report.readiness_status == DataReadinessStatus.BLOCKED:
        msgs = "; ".join(i.message for i in report.issues if i.severity == "error")
        return ModelTrainingResult(
            status=ModelStatus.FAILED,
            model_metadata=None,
            fitted_pipeline=None,
            evaluation=None,
            readiness_reason=f"Dataset blocked by validation errors: {msgs}",
        )
    if report.readiness_status == DataReadinessStatus.INSUFFICIENT_DATA:
        return ModelTrainingResult(
            status=ModelStatus.INSUFFICIENT_DATA,
            model_metadata=None,
            fitted_pipeline=None,
            evaluation=None,
            readiness_reason=(
                f"Insufficient customers ({report.row_count}) for K-Means "
                f"(minimum {cfg.min_customers})."
            ),
        )

    x_raw, feature_names = dataset_to_matrix(dataset)
    preprocessor = build_numeric_preprocessor(scale=True)
    x_scaled = preprocessor.fit_transform(x_raw)
    assert_all_finite(x_scaled, label="scaled segmentation features")

    n_distinct = int(np.unique(x_scaled, axis=0).shape[0])
    if n_distinct < cfg.n_clusters:
        return ModelTrainingResult(
            status=ModelStatus.INSUFFICIENT_DATA,
            model_metadata=None,
            fitted_pipeline=None,
            evaluation=None,
            readiness_reason=(
                f"Only {n_distinct} distinct feature vector(s) available for "
                f"n_clusters={cfg.n_clusters}."
            ),
        )

    kmeans = KMeans(
        n_clusters=cfg.n_clusters,
        n_init=cfg.n_init,
        max_iter=cfg.max_iter,
        random_state=cfg.random_seed,
    )
    labels = kmeans.fit_predict(x_scaled)

    # Full self-contained sklearn Pipeline for reproducible prediction.
    pipeline = Pipeline(
        [
            ("preprocess", preprocessor),
            ("cluster", kmeans),
        ]
    )
    x_imputed = preprocessor.named_steps["imputer"].transform(x_raw)
    profiles = _build_profiles(x_imputed, labels, feature_names)
    metrics = evaluate_segmentation(x_scaled, labels, inertia=float(kmeans.inertia_))
    now = datetime.now(UTC)

    training_cfg = TrainingConfigContract(
        model_type=ModelType.KMEANS_SEGMENTATION,
        algorithm="KMeans",
        hyperparameters={
            "n_clusters": cfg.n_clusters,
            "n_init": cfg.n_init,
            "max_iter": cfg.max_iter,
        },
        random_seed=cfg.random_seed,
        observation_window_start=dataset.observation_window_start,
        observation_window_end=dataset.observation_window_end,
        feature_schema_version=dataset.feature_schema_version,
        training_config_version=CURRENT_TRAINING_CONFIG_VERSION,
        currency_code=dataset.currency_code,
    )
    evaluation = EvaluationResultContract(
        model_type=ModelType.KMEANS_SEGMENTATION,
        model_version=model_version,
        feature_schema_version=dataset.feature_schema_version,
        dataset_id=dataset.dataset_id,
        dataset_provenance=dataset.provenance,
        evaluated_at=now,
        metrics=metrics,
        split_strategy="unsupervised_snapshot",
        notes=(
            "Cluster IDs are not inherently stable across model versions.",
            "Neutral labels (cluster_N) assigned until business profiling is reviewed.",
        ),
        extra={
            "cluster_profiles": [
                {
                    "cluster_id": p.cluster_id,
                    "label": p.label,
                    "size": p.size,
                    "feature_means": p.feature_means,
                }
                for p in profiles
            ]
        },
    )
    metadata = ModelMetadataContract(
        model_id=model_id,
        organization_id=dataset.organization_id,
        model_type=ModelType.KMEANS_SEGMENTATION,
        model_version=model_version,
        algorithm="KMeans",
        feature_schema_version=dataset.feature_schema_version,
        dataset_reference=dataset.dataset_id,
        dataset_provenance=dataset.provenance,
        training_config=training_cfg,
        status=ModelStatus.TRAINED,
        is_active=False,
        evaluation=evaluation,
        trained_at=now,
    )
    return ModelTrainingResult(
        status=ModelStatus.TRAINED,
        model_metadata=metadata,
        fitted_pipeline=pipeline,
        evaluation=evaluation,
        extra={"cluster_profiles": profiles},
    )


def predict_kmeans_segments(
    pipeline: Pipeline,
    dataset: FeatureDatasetContract,
    *,
    model_id: str,
    model_version: str,
) -> PredictionBatchContract:
    """Assign cluster IDs deterministically using a fitted segmentation Pipeline."""
    x_raw, _ = dataset_to_matrix(dataset)
    labels = pipeline.predict(x_raw)
    now = datetime.now(UTC)
    records = tuple(
        PredictionRecordContract(
            customer_id=cid,
            model_id=model_id,
            model_version=model_version,
            model_type=ModelType.KMEANS_SEGMENTATION,
            prediction_type=PredictionType.SEGMENT_ASSIGNMENT,
            prediction_value=float(lbl),
            predicted_at=now,
            feature_schema_version=dataset.feature_schema_version,
            currency_code=dataset.currency_code,
            explanation={"cluster_label": f"cluster_{int(lbl)}"},
        )
        for cid, lbl in zip(dataset.customer_ids, labels, strict=True)
    )
    return PredictionBatchContract(
        organization_id=dataset.organization_id,
        model_id=model_id,
        model_version=model_version,
        feature_schema_version=dataset.feature_schema_version,
        predicted_at=now,
        predictions=records,
    )

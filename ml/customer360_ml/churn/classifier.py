"""Churn binary classification (Logistic Regression baseline & Random Forest comparison)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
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
from customer360_ml.evaluation.classification import evaluate_binary_classifier
from customer360_ml.features.validation import validate_feature_dataset
from customer360_ml.preprocessing.pipelines import (
    build_numeric_preprocessor,
    dataset_to_matrix,
    extract_target_array,
)
from customer360_ml.training.trainer import ModelTrainingResult

ClassifierAlgorithm = Literal["logistic_regression", "random_forest"]


@dataclass(frozen=True, slots=True)
class ChurnClassifierConfig:
    """Configuration for churn binary classification."""

    algorithm: ClassifierAlgorithm = "logistic_regression"
    random_seed: int = DEFAULT_RANDOM_SEED
    decision_threshold: float = 0.5
    horizon_days: int = 90
    min_samples: int = 20
    min_class_count: int = 4
    n_estimators: int = 100
    max_depth: int = 8
    c_reg: float = 1.0

    def __post_init__(self) -> None:
        if self.algorithm not in {"logistic_regression", "random_forest"}:
            raise ValueError(f"Unsupported churn algorithm: {self.algorithm!r}")
        if not (0.0 <= self.decision_threshold <= 1.0):
            raise ValueError("decision_threshold must be within [0.0, 1.0].")
        if self.horizon_days <= 0:
            raise ValueError("horizon_days must be positive.")
        if self.c_reg <= 0:
            raise ValueError("c_reg must be positive.")


def _build_estimator(cfg: ChurnClassifierConfig) -> tuple[Pipeline, str, dict[str, Any]]:
    if cfg.algorithm == "logistic_regression":
        pre = build_numeric_preprocessor(scale=True)
        est = LogisticRegression(
            alpha=1.0 / cfg.c_reg,
            class_weight="balanced",
            max_iter=500,
            random_state=cfg.random_seed,
        )
        return (
            Pipeline([("preprocess", pre), ("model", est)]),
            "LogisticRegression",
            {"C": cfg.c_reg, "class_weight": "balanced", "max_iter": 500},
        )
    pre = build_numeric_preprocessor(scale=False)
    est_rf = RandomForestClassifier(
        n_estimators=cfg.n_estimators,
        max_depth=cfg.max_depth,
        class_weight="balanced",
        random_state=cfg.random_seed,
        n_jobs=1,
    )
    return (
        Pipeline([("preprocess", pre), ("model", est_rf)]),
        "RandomForestClassifier",
        {
            "n_estimators": cfg.n_estimators,
            "max_depth": cfg.max_depth,
            "class_weight": "balanced",
        },
    )


def _risk_band(prob: float) -> str:
    if prob >= 0.7:
        return "high"
    if prob >= 0.4:
        return "medium"
    return "low"


def train_churn_classifier(
    train_dataset: FeatureDatasetContract,
    eval_dataset: FeatureDatasetContract,
    *,
    model_id: str,
    model_version: str,
    split_strategy: str = "temporal_validation",
    config: ChurnClassifierConfig | None = None,
) -> ModelTrainingResult:
    """Fit churn pipeline strictly on `train_dataset` and evaluate on `eval_dataset`."""
    cfg = config or ChurnClassifierConfig()
    if train_dataset.feature_schema_version != eval_dataset.feature_schema_version:
        raise ValueError("feature_schema_version mismatch between train and eval datasets.")
    if train_dataset.target_window_end is not None and (
        train_dataset.target_window_end > eval_dataset.observation_cutoff
    ):
        raise ValueError("Temporal leakage: train target window ends after evaluation cutoff.")

    train_rep = validate_feature_dataset(
        train_dataset,
        min_rows=cfg.min_samples,
        require_binary_classes=True,
        min_class_count=cfg.min_class_count,
    )
    if train_rep.readiness_status == DataReadinessStatus.BLOCKED:
        msgs = "; ".join(i.message for i in train_rep.issues if i.severity == "error")
        return ModelTrainingResult(
            status=ModelStatus.FAILED,
            model_metadata=None,
            fitted_pipeline=None,
            evaluation=None,
            readiness_reason=f"Training dataset blocked: {msgs}",
        )
    if train_rep.readiness_status == DataReadinessStatus.INSUFFICIENT_DATA:
        return ModelTrainingResult(
            status=ModelStatus.INSUFFICIENT_DATA,
            model_metadata=None,
            fitted_pipeline=None,
            evaluation=None,
            readiness_reason=(
                f"Insufficient churn training data (rows={train_rep.row_count}, "
                f"classes={train_rep.class_distribution})."
            ),
        )

    x_train, feature_names = dataset_to_matrix(train_dataset)
    y_train = extract_target_array(train_dataset).astype(np.int64)
    x_eval, _ = dataset_to_matrix(eval_dataset, feature_names=feature_names)
    y_eval = extract_target_array(eval_dataset).astype(np.int64)

    pipeline, algo_name, hyperparams = _build_estimator(cfg)
    pipeline.fit(x_train, y_train)
    eval_proba = pipeline.predict_proba(x_eval)[:, 1]
    metrics = evaluate_binary_classifier(y_eval, eval_proba, threshold=cfg.decision_threshold)
    now = datetime.now(UTC)

    training_cfg = TrainingConfigContract(
        model_type=ModelType.CHURN_CLASSIFICATION,
        algorithm=algo_name,
        hyperparameters={**hyperparams, "decision_threshold": cfg.decision_threshold},
        random_seed=cfg.random_seed,
        observation_window_start=train_dataset.observation_window_start,
        observation_window_end=train_dataset.observation_window_end,
        feature_schema_version=train_dataset.feature_schema_version,
        training_config_version=CURRENT_TRAINING_CONFIG_VERSION,
        target_horizon_days=cfg.horizon_days,
        currency_code=train_dataset.currency_code,
    )
    evaluation = EvaluationResultContract(
        model_type=ModelType.CHURN_CLASSIFICATION,
        model_version=model_version,
        feature_schema_version=train_dataset.feature_schema_version,
        dataset_id=eval_dataset.dataset_id,
        dataset_provenance=eval_dataset.provenance,
        evaluated_at=now,
        metrics=metrics,
        split_strategy=split_strategy,
        notes=("Evaluated with balanced class weighting; threshold configurable.",),
    )
    metadata = ModelMetadataContract(
        model_id=model_id,
        organization_id=train_dataset.organization_id,
        model_type=ModelType.CHURN_CLASSIFICATION,
        model_version=model_version,
        algorithm=algo_name,
        feature_schema_version=train_dataset.feature_schema_version,
        dataset_reference=train_dataset.dataset_id,
        dataset_provenance=train_dataset.provenance,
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
    )


def predict_churn_probabilities(
    pipeline: Pipeline,
    dataset: FeatureDatasetContract,
    *,
    model_id: str,
    model_version: str,
    horizon_days: int = 90,
) -> PredictionBatchContract:
    """Predict churn probabilities strictly bounded to [0.0, 1.0]."""
    x_raw, _ = dataset_to_matrix(dataset)
    probas = np.clip(pipeline.predict_proba(x_raw)[:, 1], 0.0, 1.0)
    now = datetime.now(UTC)
    records = tuple(
        PredictionRecordContract(
            customer_id=cid,
            model_id=model_id,
            model_version=model_version,
            model_type=ModelType.CHURN_CLASSIFICATION,
            prediction_type=PredictionType.CHURN_PROBABILITY,
            prediction_value=round(float(p), 6),
            probability=round(float(p), 6),
            risk_band=_risk_band(float(p)),
            horizon_days=horizon_days,
            predicted_at=now,
            feature_schema_version=dataset.feature_schema_version,
        )
        for cid, p in zip(dataset.customer_ids, probas, strict=True)
    )
    return PredictionBatchContract(
        organization_id=dataset.organization_id,
        model_id=model_id,
        model_version=model_version,
        feature_schema_version=dataset.feature_schema_version,
        predicted_at=now,
        predictions=records,
    )

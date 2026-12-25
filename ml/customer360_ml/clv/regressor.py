"""Single-currency future CLV regression using RandomForestRegressor (not Historical CLV)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
from sklearn.ensemble import RandomForestRegressor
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
from customer360_ml.evaluation.regression import evaluate_regressor
from customer360_ml.features.validation import validate_feature_dataset
from customer360_ml.preprocessing.pipelines import (
    build_numeric_preprocessor,
    dataset_to_matrix,
    extract_target_array,
)
from customer360_ml.training.trainer import ModelTrainingResult


@dataclass(frozen=True, slots=True)
class ClvRegressorConfig:
    """Configuration for single-currency future CLV RandomForestRegressor."""

    random_seed: int = DEFAULT_RANDOM_SEED
    horizon_days: int = 180
    min_samples: int = 20
    n_estimators: int = 100
    max_depth: int = 10
    min_samples_leaf: int = 2

    def __post_init__(self) -> None:
        if self.horizon_days <= 0:
            raise ValueError("horizon_days must be positive.")
        if self.n_estimators <= 0:
            raise ValueError("n_estimators must be positive.")


def train_clv_regressor(
    train_dataset: FeatureDatasetContract,
    eval_dataset: FeatureDatasetContract,
    *,
    model_id: str,
    model_version: str,
    split_strategy: str = "temporal_validation",
    config: ClvRegressorConfig | None = None,
) -> ModelTrainingResult:
    """Fit single-currency CLV regressor on `train_dataset` and evaluate on `eval_dataset`."""
    cfg = config or ClvRegressorConfig()
    if train_dataset.feature_schema_version != eval_dataset.feature_schema_version:
        raise ValueError("feature_schema_version mismatch between train and eval datasets.")
    if train_dataset.currency_code is None or eval_dataset.currency_code is None:
        raise ValueError("CLV regression requires explicit single ISO currency_code.")
    if train_dataset.currency_code != eval_dataset.currency_code:
        raise ValueError(
            f"Currency mismatch: train={train_dataset.currency_code}, "
            f"eval={eval_dataset.currency_code}."
        )
    if train_dataset.target_window_end is not None and (
        train_dataset.target_window_end > eval_dataset.observation_cutoff
    ):
        raise ValueError("Temporal leakage: train target window ends after evaluation cutoff.")

    train_rep = validate_feature_dataset(
        train_dataset,
        min_rows=cfg.min_samples,
        require_binary_classes=False,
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
                f"Insufficient CLV training data (rows={train_rep.row_count}, "
                f"min={cfg.min_samples})."
            ),
        )

    x_train, feature_names = dataset_to_matrix(train_dataset)
    y_train = extract_target_array(train_dataset)
    x_eval, _ = dataset_to_matrix(eval_dataset, feature_names=feature_names)
    y_eval = extract_target_array(eval_dataset)

    if np.any(y_train < 0.0) or np.any(y_eval < 0.0):
        return ModelTrainingResult(
            status=ModelStatus.FAILED,
            model_metadata=None,
            fitted_pipeline=None,
            evaluation=None,
            readiness_reason="Negative future CLV target values detected; verify refund linkage.",
        )

    pipeline = Pipeline(
        [
            ("preprocess", build_numeric_preprocessor(scale=False)),
            (
                "model",
                RandomForestRegressor(
                    n_estimators=cfg.n_estimators,
                    max_depth=cfg.max_depth,
                    min_samples_leaf=cfg.min_samples_leaf,
                    random_state=cfg.random_seed,
                    n_jobs=1,
                ),
            ),
        ]
    )
    pipeline.fit(x_train, y_train)
    y_pred = pipeline.predict(x_eval)
    metrics = evaluate_regressor(y_eval, y_pred, currency_code=train_dataset.currency_code)
    now = datetime.now(UTC)

    training_cfg = TrainingConfigContract(
        model_type=ModelType.VALUE_REGRESSION,
        algorithm="RandomForestRegressor",
        hyperparameters={
            "n_estimators": cfg.n_estimators,
            "max_depth": cfg.max_depth,
            "min_samples_leaf": cfg.min_samples_leaf,
        },
        random_seed=cfg.random_seed,
        observation_window_start=train_dataset.observation_window_start,
        observation_window_end=train_dataset.observation_window_end,
        feature_schema_version=train_dataset.feature_schema_version,
        training_config_version=CURRENT_TRAINING_CONFIG_VERSION,
        target_horizon_days=cfg.horizon_days,
        currency_code=train_dataset.currency_code,
    )
    evaluation = EvaluationResultContract(
        model_type=ModelType.VALUE_REGRESSION,
        model_version=model_version,
        feature_schema_version=train_dataset.feature_schema_version,
        dataset_id=eval_dataset.dataset_id,
        dataset_provenance=eval_dataset.provenance,
        evaluated_at=now,
        metrics=metrics,
        split_strategy=split_strategy,
        notes=(
            "Target is future realized net spend inside (T0, T0 + H] (NOT Historical CLV).",
            "No target transformation or prediction clipping applied.",
            "R2 should be interpreted cautiously on zero-inflated or skewed spend targets.",
        ),
    )
    metadata = ModelMetadataContract(
        model_id=model_id,
        organization_id=train_dataset.organization_id,
        model_type=ModelType.VALUE_REGRESSION,
        model_version=model_version,
        algorithm="RandomForestRegressor",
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


def predict_clv_values(
    pipeline: Pipeline,
    dataset: FeatureDatasetContract,
    *,
    model_id: str,
    model_version: str,
    horizon_days: int = 180,
) -> PredictionBatchContract:
    """Forecast future net spend strictly in the dataset's single ISO currency."""
    if dataset.currency_code is None:
        raise ValueError("CLV predictions require an explicit ISO 4217 currency_code.")
    x_raw, _ = dataset_to_matrix(dataset)
    preds = pipeline.predict(x_raw)
    now = datetime.now(UTC)
    records = tuple(
        PredictionRecordContract(
            customer_id=cid,
            model_id=model_id,
            model_version=model_version,
            model_type=ModelType.VALUE_REGRESSION,
            prediction_type=PredictionType.PREDICTED_CLV,
            prediction_value=round(float(val), 2),
            currency_code=dataset.currency_code,
            horizon_days=horizon_days,
            predicted_at=now,
            feature_schema_version=dataset.feature_schema_version,
        )
        for cid, val in zip(dataset.customer_ids, preds, strict=True)
    )
    return PredictionBatchContract(
        organization_id=dataset.organization_id,
        model_id=model_id,
        model_version=model_version,
        feature_schema_version=dataset.feature_schema_version,
        predicted_at=now,
        predictions=records,
    )

"""Unit tests for Phase 7 Stage 2 ML contracts and lifecycle rules (no model training)."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path

import pytest

from customer360_ml.contracts import (
    ArtifactReference,
    ClassificationMetrics,
    DataReadinessStatus,
    DatasetProvenance,
    EvaluationResultContract,
    FeatureDatasetContract,
    FeatureSpec,
    LifecycleTransitionError,
    ModelMetadataContract,
    ModelStatus,
    ModelType,
    PredictionBatchContract,
    PredictionRecordContract,
    PredictionType,
    RegressionMetrics,
    SegmentationMetrics,
    TrainingConfigContract,
    validate_activation_eligibility,
    validate_model_transition,
)

T0 = datetime(2026, 6, 1, tzinfo=UTC)
OBS_START = datetime(2026, 1, 1, tzinfo=UTC)
OBS_END = datetime(2026, 5, 31, tzinfo=UTC)
TGT_START = datetime(2026, 6, 2, tzinfo=UTC)
TGT_END = datetime(2026, 8, 30, tzinfo=UTC)


def _sample_training_config(
    model_type: ModelType = ModelType.CHURN_CLASSIFICATION,
    *,
    horizon: int | None = 90,
    schema_version: str = "v1.0.0",
) -> TrainingConfigContract:
    return TrainingConfigContract(
        model_type=model_type,
        algorithm="LogisticRegression",
        hyperparameters={"C": 1.0},
        random_seed=42,
        observation_window_start=OBS_START,
        observation_window_end=OBS_END,
        feature_schema_version=schema_version,
        training_config_version="v1.0.0",
        target_horizon_days=horizon,
        currency_code="USD",
    )


def test_ml_package_has_no_backend_or_db_imports() -> None:
    forbidden = {"fastapi", "sqlalchemy", "psycopg", "app", "starlette", "uvicorn"}
    pkg_root = Path(__file__).resolve().parent.parent
    for py_file in pkg_root.rglob("*.py"):
        if "tests" in py_file.parts:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in forbidden, f"{py_file} imports forbidden module '{top}'"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in forbidden, f"{py_file} imports forbidden module '{top}'"


def test_feature_dataset_rejects_temporal_leakage_and_missing_currency() -> None:
    monetary_spec = FeatureSpec(
        name="monetary_net",
        dtype="float64",
        nullable=False,
        missing_policy="zero_fill",
        source_table="orders",
        is_monetary=True,
    )
    # Valid dataset
    ds = FeatureDatasetContract(
        dataset_id="ds-1",
        organization_id="org-1",
        feature_schema_version="v1.0.0",
        features=(monetary_spec,),
        observation_cutoff=T0,
        observation_window_start=OBS_START,
        observation_window_end=OBS_END,
        target_window_start=TGT_START,
        target_window_end=TGT_END,
        currency_code="USD",
        customer_ids=("c1",),
        rows=({"monetary_net": 100.0},),
        provenance=DatasetProvenance.SYNTHETIC_TEST,
        readiness_status=DataReadinessStatus.READY,
        missing_value_policy="zero_fill",
    )
    assert ds.feature_names == ("monetary_net",)

    # Observation end after cutoff -> leakage error
    with pytest.raises(ValueError, match="Temporal leakage"):
        FeatureDatasetContract(
            dataset_id="ds-leak-1",
            organization_id="org-1",
            feature_schema_version="v1.0.0",
            features=(monetary_spec,),
            observation_cutoff=T0,
            observation_window_start=OBS_START,
            observation_window_end=TGT_START,
            currency_code="USD",
            customer_ids=(),
            rows=(),
            provenance=DatasetProvenance.SYNTHETIC_TEST,
            readiness_status=DataReadinessStatus.READY,
            missing_value_policy="zero_fill",
        )

    # Target start <= cutoff -> leakage error
    with pytest.raises(ValueError, match="Temporal leakage"):
        FeatureDatasetContract(
            dataset_id="ds-leak-2",
            organization_id="org-1",
            feature_schema_version="v1.0.0",
            features=(monetary_spec,),
            observation_cutoff=T0,
            observation_window_start=OBS_START,
            observation_window_end=OBS_END,
            target_window_start=T0,
            target_window_end=TGT_END,
            currency_code="USD",
            customer_ids=(),
            rows=(),
            provenance=DatasetProvenance.SYNTHETIC_TEST,
            readiness_status=DataReadinessStatus.READY,
            missing_value_policy="zero_fill",
        )

    # Monetary feature without ISO currency -> rejected
    with pytest.raises(ValueError, match="currency_code"):
        FeatureDatasetContract(
            dataset_id="ds-nocur",
            organization_id="org-1",
            feature_schema_version="v1.0.0",
            features=(monetary_spec,),
            observation_cutoff=T0,
            observation_window_start=OBS_START,
            observation_window_end=OBS_END,
            currency_code=None,
            customer_ids=(),
            rows=(),
            provenance=DatasetProvenance.SYNTHETIC_TEST,
            readiness_status=DataReadinessStatus.READY,
            missing_value_policy="zero_fill",
        )


def test_lifecycle_transitions_and_activation_guards() -> None:
    validate_model_transition(ModelStatus.NOT_STARTED, ModelStatus.INSUFFICIENT_DATA)
    validate_model_transition(ModelStatus.INSUFFICIENT_DATA, ModelStatus.TRAINING)
    validate_model_transition(ModelStatus.TRAINING, ModelStatus.TRAINED)
    validate_model_transition(ModelStatus.TRAINED, ModelStatus.RETIRED)
    validate_model_transition(ModelStatus.TRAINING, ModelStatus.FAILED)
    validate_model_transition(ModelStatus.FAILED, ModelStatus.TRAINING)

    # Forbidden transitions
    with pytest.raises(LifecycleTransitionError):
        validate_model_transition(ModelStatus.RETIRED, ModelStatus.TRAINING)
    with pytest.raises(LifecycleTransitionError):
        validate_model_transition(ModelStatus.NOT_STARTED, ModelStatus.TRAINED)
    with pytest.raises(LifecycleTransitionError):
        validate_model_transition(ModelStatus.INSUFFICIENT_DATA, ModelStatus.TRAINED)

    # Only trained + production models may become active
    validate_activation_eligibility(
        status=ModelStatus.TRAINED, provenance=DatasetProvenance.PRODUCTION
    )
    with pytest.raises(LifecycleTransitionError, match="synthetic_test"):
        validate_activation_eligibility(
            status=ModelStatus.TRAINED, provenance=DatasetProvenance.SYNTHETIC_TEST
        )
    with pytest.raises(LifecycleTransitionError, match="insufficient_data"):
        validate_activation_eligibility(
            status=ModelStatus.INSUFFICIENT_DATA, provenance=DatasetProvenance.PRODUCTION
        )
    with pytest.raises(LifecycleTransitionError, match="retired"):
        validate_activation_eligibility(
            status=ModelStatus.RETIRED, provenance=DatasetProvenance.PRODUCTION
        )


def test_model_metadata_schema_mismatch_and_artifact_validation() -> None:
    cfg = _sample_training_config(schema_version="v1.0.0")
    valid_sha = "a" * 64
    art = ArtifactReference(
        storage_key="org-1/churn/model-1.joblib",
        checksum_sha256=valid_sha,
        size_bytes=1234,
        serializer="joblib",
        created_at=T0,
    )
    assert art.size_bytes == 1234

    # Path traversal rejected
    with pytest.raises(ValueError, match="traversal"):
        ArtifactReference(
            storage_key="../secrets/model.joblib",
            checksum_sha256=valid_sha,
            size_bytes=10,
            serializer="joblib",
            created_at=T0,
        )

    # Schema mismatch rejected
    with pytest.raises(ValueError, match="feature_schema_version mismatch"):
        ModelMetadataContract(
            model_id="m-1",
            organization_id="org-1",
            model_type=ModelType.CHURN_CLASSIFICATION,
            model_version="2026.12.25-1",
            algorithm="LogisticRegression",
            feature_schema_version="v2.0.0",
            dataset_reference="ds-1",
            dataset_provenance=DatasetProvenance.PRODUCTION,
            training_config=cfg,
            status=ModelStatus.TRAINED,
            is_active=False,
        )

    # Synthetic model cannot be active
    with pytest.raises(LifecycleTransitionError, match="synthetic_test"):
        ModelMetadataContract(
            model_id="m-2",
            organization_id="org-1",
            model_type=ModelType.CHURN_CLASSIFICATION,
            model_version="2026.12.25-2",
            algorithm="LogisticRegression",
            feature_schema_version="v1.0.0",
            dataset_reference="ds-syn",
            dataset_provenance=DatasetProvenance.SYNTHETIC_TEST,
            training_config=cfg,
            status=ModelStatus.TRAINED,
            is_active=True,
        )


def test_evaluation_and_prediction_contract_type_guards() -> None:
    # Mismatched metrics type rejected
    with pytest.raises(ValueError, match="ClassificationMetrics"):
        EvaluationResultContract(
            model_type=ModelType.CHURN_CLASSIFICATION,
            model_version="v1",
            feature_schema_version="v1.0.0",
            dataset_id="ds-1",
            dataset_provenance=DatasetProvenance.SYNTHETIC_TEST,
            evaluated_at=T0,
            metrics=RegressionMetrics(sample_count=10, currency_code="USD"),
            split_strategy="temporal_holdout",
        )

    # Valid distinct metric containers (with None allowed — never fabricated!)
    seg_eval = EvaluationResultContract(
        model_type=ModelType.KMEANS_SEGMENTATION,
        model_version="v1",
        feature_schema_version="v1.0.0",
        dataset_id="ds-seg",
        dataset_provenance=DatasetProvenance.SYNTHETIC_TEST,
        evaluated_at=T0,
        metrics=SegmentationMetrics(cluster_count=3, inertia=0.0, cluster_sizes={0: 1, 1: 1, 2: 1}),
        split_strategy="unsupervised_snapshot",
    )
    assert seg_eval.metrics.silhouette_score is None  # type: ignore[union-attr]

    cls_eval = EvaluationResultContract(
        model_type=ModelType.PURCHASE_PROPENSITY,
        model_version="v1",
        feature_schema_version="v1.0.0",
        dataset_id="ds-prop",
        dataset_provenance=DatasetProvenance.SYNTHETIC_TEST,
        evaluated_at=T0,
        metrics=ClassificationMetrics(sample_count=20, positive_count=5, negative_count=15),
        split_strategy="temporal_holdout",
    )
    assert cls_eval.metrics.roc_auc is None  # type: ignore[union-attr]

    # Prediction currency & probability bounds enforced
    with pytest.raises(ValueError, match="currency_code"):
        PredictionRecordContract(
            customer_id="c1",
            model_id="m1",
            model_version="v1",
            model_type=ModelType.VALUE_REGRESSION,
            prediction_type=PredictionType.PREDICTED_CLV,
            prediction_value=250.0,
            predicted_at=T0,
            feature_schema_version="v1.0.0",
        )

    with pytest.raises(ValueError, match="probability"):
        PredictionRecordContract(
            customer_id="c1",
            model_id="m1",
            model_version="v1",
            model_type=ModelType.CHURN_CLASSIFICATION,
            prediction_type=PredictionType.CHURN_PROBABILITY,
            prediction_value=1.2,
            probability=1.2,
            predicted_at=T0,
            feature_schema_version="v1.0.0",
        )

    rec = PredictionRecordContract(
        customer_id="c1",
        model_id="m1",
        model_version="v1",
        model_type=ModelType.CHURN_CLASSIFICATION,
        prediction_type=PredictionType.CHURN_PROBABILITY,
        prediction_value=0.42,
        probability=0.42,
        predicted_at=T0,
        feature_schema_version="v1.0.0",
    )
    with pytest.raises(ValueError, match="feature_schema_version mismatch"):
        PredictionBatchContract(
            organization_id="org-1",
            model_id="m1",
            model_version="v1",
            feature_schema_version="v2.0.0",
            predicted_at=T0,
            predictions=(rec,),
        )

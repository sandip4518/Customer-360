"""Framework-independent inference and prediction helpers (Phase 7 Stage 6)."""

from customer360_ml.prediction.inference import (
    SUPPORTED_INFERENCE_MODEL_TYPES,
    CustomerPredictionOutcome,
    InferenceBatchResult,
    InferenceFeaturePrepResult,
    InferenceStatus,
    expected_feature_specs,
    load_verified_pipeline,
    prediction_type_for_model,
    prepare_inference_features,
    run_model_inference,
    validate_inference_schema_and_features,
    validate_prediction_outputs,
)

__all__ = [
    "SUPPORTED_INFERENCE_MODEL_TYPES",
    "CustomerPredictionOutcome",
    "InferenceBatchResult",
    "InferenceFeaturePrepResult",
    "InferenceStatus",
    "expected_feature_specs",
    "load_verified_pipeline",
    "prediction_type_for_model",
    "prepare_inference_features",
    "run_model_inference",
    "validate_inference_schema_and_features",
    "validate_prediction_outputs",
]

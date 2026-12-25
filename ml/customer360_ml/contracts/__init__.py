"""Public typed ML contracts (zero FastAPI, SQLAlchemy, or database dependencies)."""

from customer360_ml.contracts.evaluation import (
    ClassificationMetrics,
    EvaluationResultContract,
    ModelMetrics,
    RegressionMetrics,
    SegmentationMetrics,
)
from customer360_ml.contracts.features import FeatureDatasetContract, FeatureSpec
from customer360_ml.contracts.models import ArtifactReference, ModelMetadataContract
from customer360_ml.contracts.predictions import PredictionBatchContract, PredictionRecordContract
from customer360_ml.contracts.status import (
    ALLOWED_MODEL_TRANSITIONS,
    DataReadinessStatus,
    DatasetProvenance,
    LifecycleTransitionError,
    ModelStatus,
    ModelType,
    PredictionType,
    validate_activation_eligibility,
    validate_model_transition,
)
from customer360_ml.contracts.training import TrainingConfigContract

__all__ = [
    "ALLOWED_MODEL_TRANSITIONS",
    "ArtifactReference",
    "ClassificationMetrics",
    "DataReadinessStatus",
    "DatasetProvenance",
    "EvaluationResultContract",
    "FeatureDatasetContract",
    "FeatureSpec",
    "LifecycleTransitionError",
    "ModelMetadataContract",
    "ModelMetrics",
    "ModelStatus",
    "ModelType",
    "PredictionBatchContract",
    "PredictionRecordContract",
    "PredictionType",
    "RegressionMetrics",
    "SegmentationMetrics",
    "TrainingConfigContract",
    "validate_activation_eligibility",
    "validate_model_transition",
]

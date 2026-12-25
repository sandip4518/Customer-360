"""Training contracts, temporal splits, and label generation exports."""

from customer360_ml.training.targets import (
    LABEL_DEFINITION_VERSION,
    ChurnTargetResult,
    ClvTargetResult,
    PropensityTargetResult,
    build_churn_targets,
    build_clv_targets,
    build_propensity_targets,
)
from customer360_ml.training.trainer import (
    ModelTrainingResult,
    select_best_by_validation_metric,
)
from customer360_ml.training.validation import (
    TemporalSplitWindows,
    assert_temporal_partition_ordering,
)

__all__ = [
    "LABEL_DEFINITION_VERSION",
    "ChurnTargetResult",
    "ClvTargetResult",
    "ModelTrainingResult",
    "PropensityTargetResult",
    "TemporalSplitWindows",
    "assert_temporal_partition_ordering",
    "build_churn_targets",
    "build_clv_targets",
    "build_propensity_targets",
    "select_best_by_validation_metric",
]

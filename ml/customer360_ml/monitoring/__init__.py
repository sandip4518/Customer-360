"""Framework-independent ML monitoring, drift detection, and performance evaluation."""

from customer360_ml.monitoring.contracts import (
    MONITORING_THRESHOLDS_VERSION,
    CategoricalDistributionSummary,
    FeatureDriftResult,
    MonitoringEvaluationFinding,
    MonitoringEventType,
    MonitoringSeverity,
    MonitoringStatus,
    MonitoringThresholds,
    NumericDistributionSummary,
    PerformanceMonitoringResult,
    PredictionDriftResult,
)
from customer360_ml.monitoring.drift import (
    compute_ks_statistic,
    compute_psi,
    detect_categorical_feature_drift,
    detect_numeric_feature_drift,
    detect_prediction_drift,
    summarize_categorical,
    summarize_numeric,
)
from customer360_ml.monitoring.performance import (
    PredictionObservation,
    evaluate_churn_monitoring,
    evaluate_clv_monitoring,
    evaluate_per_prediction_outcomes,
    evaluate_propensity_monitoring,
)

__all__ = [
    "MONITORING_THRESHOLDS_VERSION",
    "CategoricalDistributionSummary",
    "FeatureDriftResult",
    "MonitoringEvaluationFinding",
    "MonitoringEventType",
    "MonitoringSeverity",
    "MonitoringStatus",
    "MonitoringThresholds",
    "NumericDistributionSummary",
    "PerformanceMonitoringResult",
    "PredictionDriftResult",
    "PredictionObservation",
    "compute_ks_statistic",
    "compute_psi",
    "detect_categorical_feature_drift",
    "detect_numeric_feature_drift",
    "detect_prediction_drift",
    "evaluate_churn_monitoring",
    "evaluate_clv_monitoring",
    "evaluate_per_prediction_outcomes",
    "evaluate_propensity_monitoring",
    "summarize_categorical",
    "summarize_numeric",
]

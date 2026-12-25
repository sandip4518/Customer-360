"""Framework-independent contracts and versioned thresholds for ML monitoring (Stage 7).

Zero FastAPI, SQLAlchemy, or database dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

MONITORING_THRESHOLDS_VERSION = "v1.0.0"


class MonitoringStatus(StrEnum):
    """Canonical monitoring health and evaluation states."""

    NOT_MONITORED = "NOT_MONITORED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    HEALTHY = "HEALTHY"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"
    ERROR = "ERROR"


class MonitoringSeverity(StrEnum):
    """Severity levels for persisted monitoring events."""

    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class MonitoringEventType(StrEnum):
    """Supported monitoring event categories."""

    ARTIFACT_INTEGRITY_FAILURE = "ARTIFACT_INTEGRITY_FAILURE"
    HIGH_INFERENCE_FAILURE_RATE = "HIGH_INFERENCE_FAILURE_RATE"
    EXCESSIVE_INFERENCE_LATENCY = "EXCESSIVE_INFERENCE_LATENCY"
    DATA_DRIFT = "DATA_DRIFT"
    PREDICTION_DRIFT = "PREDICTION_DRIFT"
    INSUFFICIENT_REFERENCE_POPULATION = "INSUFFICIENT_REFERENCE_POPULATION"
    PERFORMANCE_DEGRADATION = "PERFORMANCE_DEGRADATION"


@dataclass(frozen=True, slots=True)
class MonitoringThresholds:
    """Versioned, validated thresholds with explicit source label (`default` | `configured`)."""

    version: str = MONITORING_THRESHOLDS_VERSION
    source: str = "default"

    # Minimum sample counts before statistical drift or evaluation is reported
    min_drift_samples: int = 30
    min_prediction_drift_samples: int = 30
    min_performance_samples: int = 20

    # Population Stability Index (standard industry heuristic: 0.10 moderate, 0.25 significant)
    psi_warning: float = 0.10
    psi_critical: float = 0.25

    # Two-sample Kolmogorov-Smirnov statistic (D in [0, 1])
    ks_warning: float = 0.10
    ks_critical: float = 0.20

    # Categorical total variation distance (TVD in [0, 1])
    categorical_tvd_warning: float = 0.10
    categorical_tvd_critical: float = 0.20

    # Operational inference telemetry
    failure_rate_warning: float = 0.05
    failure_rate_critical: float = 0.15
    p95_latency_ms_warning: float = 500.0
    p95_latency_ms_critical: float = 2000.0

    # Outcome-based performance degradation deltas vs baseline
    auc_drop_warning: float = 0.05
    auc_drop_critical: float = 0.10
    brier_increase_warning: float = 0.05
    brier_increase_critical: float = 0.10
    mae_rel_increase_warning: float = 0.15
    mae_rel_increase_critical: float = 0.30

    def __post_init__(self) -> None:
        if self.min_drift_samples < 2 or self.min_prediction_drift_samples < 2:
            raise ValueError("Drift minimum sample sizes must be >= 2.")
        if self.min_performance_samples < 1:
            raise ValueError("min_performance_samples must be >= 1.")
        if not (0.0 < self.psi_warning < self.psi_critical):
            raise ValueError("PSI thresholds must satisfy 0 < warning < critical.")
        if not (0.0 < self.ks_warning < self.ks_critical <= 1.0):
            raise ValueError("KS thresholds must satisfy 0 < warning < critical <= 1.")
        if not (0.0 < self.categorical_tvd_warning < self.categorical_tvd_critical <= 1.0):
            raise ValueError("TVD thresholds must satisfy 0 < warning < critical <= 1.")
        if not (0.0 <= self.failure_rate_warning < self.failure_rate_critical <= 1.0):
            raise ValueError("Failure rate thresholds must satisfy 0 <= warning < critical <= 1.")
        if not (0.0 < self.p95_latency_ms_warning < self.p95_latency_ms_critical):
            raise ValueError("Latency thresholds must satisfy 0 < warning < critical.")
        if self.source not in {"default", "configured"}:
            raise ValueError("threshold source must be 'default' or 'configured'.")


@dataclass(frozen=True, slots=True)
class NumericDistributionSummary:
    """Compact summary statistics for a numerical feature or prediction series."""

    count: int
    missing_count: int
    missing_rate: float
    mean: float | None = None
    std: float | None = None
    min_value: float | None = None
    p10: float | None = None
    p25: float | None = None
    median: float | None = None
    p75: float | None = None
    p90: float | None = None
    max_value: float | None = None


@dataclass(frozen=True, slots=True)
class CategoricalDistributionSummary:
    """Frequency summary for a categorical feature."""

    count: int
    missing_count: int
    missing_rate: float
    frequencies: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FeatureDriftResult:
    """Drift assessment for a single numerical or categorical feature."""

    feature_name: str
    feature_type: str  # "numeric" | "categorical"
    status: MonitoringStatus
    method: str
    psi: float | None = None
    ks_statistic: float | None = None
    ks_p_value_approx: float | None = None
    tvd: float | None = None
    unseen_categories: tuple[str, ...] = ()
    zero_variance: bool = False
    reference_summary: NumericDistributionSummary | CategoricalDistributionSummary | None = None
    current_summary: NumericDistributionSummary | CategoricalDistributionSummary | None = None
    threshold_warning: float | None = None
    threshold_critical: float | None = None
    threshold_source: str = "default"
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class PredictionDriftResult:
    """Output distribution comparison (explicitly distinct from performance degradation)."""

    model_type: str
    status: MonitoringStatus
    currency_code: str | None
    psi: float | None
    ks_statistic: float | None
    reference_summary: NumericDistributionSummary | None
    current_summary: NumericDistributionSummary | None
    threshold_positive_rate_ref: float | None = None
    threshold_positive_rate_cur: float | None = None
    decision_threshold: float | None = None
    invalid_output_count: int = 0
    note: str = "Prediction drift indicates distribution shift, not confirmed accuracy loss."
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class PerformanceMonitoringResult:
    """Outcome-based evaluation result respecting target maturation and temporal boundaries."""

    model_type: str
    status: MonitoringStatus
    is_follow_up_complete: bool
    evaluation_window_start: datetime
    evaluation_window_end: datetime
    data_available_through: datetime
    currency_code: str | None
    sample_count: int
    excluded_count: int
    metrics: dict[str, Any] = field(default_factory=dict)
    baseline_metrics: dict[str, Any] = field(default_factory=dict)
    degradation_deltas: dict[str, float] = field(default_factory=dict)
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class MonitoringEvaluationFinding:
    """Structured finding eligible to be persisted as an `ml_monitoring_events` row."""

    event_type: MonitoringEventType
    severity: MonitoringSeverity
    measured_value: float | None
    threshold_value: float | None
    message: str
    metadata: dict[str, Any] = field(default_factory=dict)

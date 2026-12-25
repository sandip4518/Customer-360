"""Default reproducibility and ML configuration constants (no I/O or backend imports)."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_RANDOM_SEED = 42
CURRENT_FEATURE_SCHEMA_VERSION = "v1.0.0"
CURRENT_TRAINING_CONFIG_VERSION = "v1.0.0"


@dataclass(frozen=True, slots=True)
class MLPackageDefaults:
    """Immutable baseline defaults shared by future Stage 3-4 implementations."""

    random_seed: int = DEFAULT_RANDOM_SEED
    feature_schema_version: str = CURRENT_FEATURE_SCHEMA_VERSION
    training_config_version: str = CURRENT_TRAINING_CONFIG_VERSION
    min_segmentation_customers: int = 20
    min_supervised_samples: int = 50
    min_class_count: int = 10
    default_churn_horizon_days: int = 90
    default_propensity_horizon_days: int = 30
    default_clv_horizon_days: int = 180

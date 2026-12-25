"""Typed contract for reproducible ML training configurations."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from customer360_ml.contracts.status import ModelType

_ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True, slots=True)
class TrainingConfigContract:
    """Explicit, reproducible configuration for one model training run."""

    model_type: ModelType
    algorithm: str
    hyperparameters: dict[str, Any]
    random_seed: int
    observation_window_start: datetime
    observation_window_end: datetime
    feature_schema_version: str
    training_config_version: str
    target_horizon_days: int | None = None
    currency_code: str | None = None
    extra_options: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.algorithm.strip():
            raise ValueError("algorithm must not be blank.")
        if self.random_seed < 0:
            raise ValueError("random_seed must be non-negative.")
        if (
            self.observation_window_start.tzinfo is None
            or self.observation_window_end.tzinfo is None
        ):
            raise ValueError("observation window timestamps must be timezone-aware (UTC).")
        if self.observation_window_start > self.observation_window_end:
            raise ValueError("observation_window_start must be <= observation_window_end.")
        if not self.feature_schema_version.strip():
            raise ValueError("feature_schema_version must not be blank.")
        if not self.training_config_version.strip():
            raise ValueError("training_config_version must not be blank.")

        if self.model_type != ModelType.KMEANS_SEGMENTATION:
            if self.target_horizon_days is None or self.target_horizon_days <= 0:
                raise ValueError(
                    f"target_horizon_days > 0 is required for supervised model "
                    f"'{self.model_type.value}'."
                )
        elif self.target_horizon_days is not None and self.target_horizon_days <= 0:
            raise ValueError("target_horizon_days must be positive when provided.")

        if self.currency_code is not None and not _ISO_CURRENCY_RE.match(self.currency_code):
            raise ValueError("currency_code must be a 3-letter uppercase ISO 4217 code.")

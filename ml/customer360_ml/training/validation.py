"""Strict temporal validation splits (non-overlapping labels + optional group isolation)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from customer360_ml.contracts.features import FeatureDatasetContract
from customer360_ml.features.temporal_features import require_utc


@dataclass(frozen=True, slots=True)
class TemporalSplitWindows:
    """Three strictly ordered, non-overlapping temporal snapshot cutoffs for model selection."""

    train_cutoff: datetime
    validation_cutoff: datetime
    holdout_cutoff: datetime
    horizon_days: int

    def __post_init__(self) -> None:
        require_utc(self.train_cutoff, "train_cutoff")
        require_utc(self.validation_cutoff, "validation_cutoff")
        require_utc(self.holdout_cutoff, "holdout_cutoff")
        if self.horizon_days <= 0:
            raise ValueError("horizon_days must be positive.")
        h = timedelta(days=self.horizon_days)
        if self.train_cutoff + h > self.validation_cutoff:
            raise ValueError(
                "Temporal leakage detected: training labels are not fully observable "
                "before validation_cutoff."
            )
        if self.validation_cutoff + h > self.holdout_cutoff:
            raise ValueError(
                "Temporal leakage detected: validation labels are not fully observable "
                "before holdout_cutoff."
            )


def assert_temporal_partition_ordering(
    train_ds: FeatureDatasetContract,
    val_ds: FeatureDatasetContract,
    holdout_ds: FeatureDatasetContract,
    *,
    require_disjoint_customers: bool = False,
) -> None:
    """Verify strict temporal ordering and optional canonical customer-group isolation."""
    if train_ds.feature_schema_version != val_ds.feature_schema_version:
        raise ValueError("feature_schema_version mismatch between train and validation datasets.")
    if train_ds.feature_schema_version != holdout_ds.feature_schema_version:
        raise ValueError("feature_schema_version mismatch between train and holdout datasets.")

    if (
        train_ds.target_window_end is not None
        and train_ds.target_window_end > val_ds.observation_cutoff
    ):
        raise ValueError("Temporal leakage: train target window ends after validation cutoff.")
    if (
        val_ds.target_window_end is not None
        and val_ds.target_window_end > holdout_ds.observation_cutoff
    ):
        raise ValueError("Temporal leakage: validation target window ends after holdout cutoff.")

    if require_disjoint_customers:
        train_ids = set(train_ds.customer_ids)
        val_ids = set(val_ds.customer_ids)
        holdout_ids = set(holdout_ds.customer_ids)
        if train_ids & val_ids:
            raise ValueError("Customer overlap detected between train and validation splits.")
        if train_ids & holdout_ids:
            raise ValueError("Customer overlap detected between train and holdout splits.")
        if val_ids & holdout_ids:
            raise ValueError("Customer overlap detected between validation and holdout splits.")

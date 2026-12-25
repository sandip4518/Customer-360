"""Typed contracts for versioned, leak-free ML feature datasets."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from customer360_ml.contracts.status import DataReadinessStatus, DatasetProvenance

_ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    """Metadata specification for one feature column."""

    name: str
    dtype: str
    nullable: bool
    missing_policy: str
    source_table: str
    is_monetary: bool = False
    description: str = ""

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("FeatureSpec.name must not be blank.")
        if not self.dtype.strip():
            raise ValueError("FeatureSpec.dtype must not be blank.")
        if not self.missing_policy.strip():
            raise ValueError("FeatureSpec.missing_policy must not be blank.")


@dataclass(frozen=True, slots=True)
class FeatureDatasetContract:
    """Immutable metadata envelope describing a validated, point-in-time feature dataset."""

    dataset_id: str
    organization_id: str
    feature_schema_version: str
    features: tuple[FeatureSpec, ...]
    observation_cutoff: datetime
    observation_window_start: datetime
    observation_window_end: datetime
    customer_ids: tuple[str, ...]
    rows: tuple[dict[str, Any], ...]
    provenance: DatasetProvenance
    readiness_status: DataReadinessStatus
    missing_value_policy: str
    target_window_start: datetime | None = None
    target_window_end: datetime | None = None
    currency_code: str | None = None
    target_values: tuple[float | int | None, ...] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.dataset_id.strip():
            raise ValueError("dataset_id must not be blank.")
        if not self.organization_id.strip():
            raise ValueError("organization_id must not be blank.")
        if not self.feature_schema_version.strip():
            raise ValueError("feature_schema_version must not be blank.")
        if self.observation_cutoff.tzinfo is None:
            raise ValueError("observation_cutoff must be timezone-aware (UTC).")
        if (
            self.observation_window_start.tzinfo is None
            or self.observation_window_end.tzinfo is None
        ):
            raise ValueError("observation window boundaries must be timezone-aware (UTC).")
        if self.observation_window_start > self.observation_window_end:
            raise ValueError("observation_window_start must be <= observation_window_end.")
        if self.observation_window_end > self.observation_cutoff:
            raise ValueError(
                "Temporal leakage detected: observation_window_end > observation_cutoff."
            )
        if self.target_window_start is not None or self.target_window_end is not None:
            if self.target_window_start is None or self.target_window_end is None:
                raise ValueError("Both target_window_start and target_window_end must be set.")
            if self.target_window_start.tzinfo is None or self.target_window_end.tzinfo is None:
                raise ValueError("target window boundaries must be timezone-aware (UTC).")
            if self.target_window_start <= self.observation_cutoff:
                raise ValueError(
                    "Temporal leakage detected: target_window_start must be > observation_cutoff."
                )
            if self.target_window_start > self.target_window_end:
                raise ValueError("target_window_start must be <= target_window_end.")

        has_monetary = any(f.is_monetary for f in self.features)
        if has_monetary:
            if self.currency_code is None or not _ISO_CURRENCY_RE.match(self.currency_code):
                raise ValueError(
                    "Single ISO 4217 currency_code is required when monetary features are present."
                )
        elif self.currency_code is not None and not _ISO_CURRENCY_RE.match(self.currency_code):
            raise ValueError("currency_code must be a 3-letter uppercase ISO 4217 code.")

        if len(self.customer_ids) != len(self.rows):
            raise ValueError("customer_ids length must match rows length.")
        if self.target_values is not None and len(self.target_values) != len(self.rows):
            raise ValueError("target_values length must match rows length.")

        names = [f.name for f in self.features]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate feature names in FeatureDatasetContract.features.")

    @property
    def feature_names(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.features)

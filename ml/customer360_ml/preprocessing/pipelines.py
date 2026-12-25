"""Reusable sklearn preprocessing pipelines (fit ONLY on training data)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import numpy.typing as npt
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from customer360_ml.contracts.features import FeatureDatasetContract

FloatArray = npt.NDArray[np.float64]


def dataset_to_matrix(
    dataset: FeatureDatasetContract,
    *,
    feature_names: tuple[str, ...] | None = None,
) -> tuple[FloatArray, tuple[str, ...]]:
    """Convert validated FeatureDatasetContract rows into a finite-or-NaN float64 matrix.

    Raises ValueError loudly on missing required keys or +/-inf values so estimators
    never silently receive corrupt numeric inputs.
    """
    selected = feature_names if feature_names is not None else dataset.feature_names
    available = set(dataset.feature_names)
    missing_cols = [col for col in selected if col not in available]
    if missing_cols:
        raise ValueError(f"Requested feature(s) missing from dataset schema: {missing_cols}")

    if not dataset.rows:
        return np.empty((0, len(selected)), dtype=np.float64), selected

    matrix = np.full((len(dataset.rows), len(selected)), np.nan, dtype=np.float64)
    for r_idx, row in enumerate(dataset.rows):
        for c_idx, name in enumerate(selected):
            val: Any = row.get(name)
            if val is None:
                continue
            fval = float(val)
            if math.isinf(fval):
                raise ValueError(f"Infinite value detected in feature '{name}' at row {r_idx}.")
            matrix[r_idx, c_idx] = fval
    return matrix, selected


def extract_target_array(dataset: FeatureDatasetContract) -> FloatArray:
    """Extract target values as a finite float64 numpy array."""
    if dataset.target_values is None:
        raise ValueError("Dataset contains no target_values.")
    values: list[float] = []
    for idx, raw in enumerate(dataset.target_values):
        if raw is None:
            raise ValueError(f"Target value at index {idx} is None; exclude unlabelable rows.")
        fval = float(raw)
        if not math.isfinite(fval):
            raise ValueError(f"Non-finite target value at index {idx}: {fval!r}")
        values.append(fval)
    return np.asarray(values, dtype=np.float64)


def assert_all_finite(arr: FloatArray, *, label: str = "transformed features") -> None:
    """Guard ensuring no NaN or infinity reaches an estimator."""
    if arr.size > 0 and not np.all(np.isfinite(arr)):
        raise ValueError(f"Non-finite values (NaN/Inf) remain in {label}.")


def build_numeric_preprocessor(
    *,
    scale: bool = True,
    imputer_strategy: str = "median",
) -> Pipeline:
    """Build a reproducible sklearn numeric preprocessor (median impute + optional scaling)."""
    if imputer_strategy not in {"median", "mean", "constant"}:
        raise ValueError(f"Unsupported imputer_strategy: {imputer_strategy!r}")
    steps: list[tuple[str, Any]] = [
        (
            "imputer",
            SimpleImputer(strategy=imputer_strategy, fill_value=0.0, keep_empty_features=True),
        )
    ]
    if scale:
        steps.append(("scaler", StandardScaler()))
    return Pipeline(steps)

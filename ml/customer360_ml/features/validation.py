"""Feature dataset validation, outlier diagnostics (IQR), and readiness classification."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from customer360_ml.contracts.features import FeatureDatasetContract
from customer360_ml.contracts.status import DataReadinessStatus


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One structured validation or data-quality diagnostic."""

    code: str
    severity: str  # 'error' | 'warning'
    message: str
    feature: str | None = None
    count: int = 0


@dataclass(frozen=True, slots=True)
class DatasetValidationReport:
    """Explicit readiness & quality report returned for every built feature dataset."""

    dataset_id: str
    readiness_status: DataReadinessStatus
    row_count: int
    issues: tuple[ValidationIssue, ...] = ()
    missing_counts: dict[str, int] = field(default_factory=dict)
    outlier_counts: dict[str, int] = field(default_factory=dict)
    class_distribution: dict[str, int] = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)


def _iqr_outlier_count(values: list[float]) -> int:
    if len(values) < 4:
        return 0
    arr = np.asarray(values, dtype=np.float64)
    q1, q3 = np.percentile(arr, [25.0, 75.0])
    iqr = float(q3 - q1)
    if iqr == 0.0:
        return 0
    lower = float(q1) - 1.5 * iqr
    upper = float(q3) + 1.5 * iqr
    return int(np.sum((arr < lower) | (arr > upper)))


def validate_feature_dataset(
    dataset: FeatureDatasetContract,
    *,
    min_rows: int = 1,
    require_binary_classes: bool = False,
    min_class_count: int = 1,
    unresolved_merged_count: int = 0,
    mixed_currency_records_excluded: int = 0,
) -> DatasetValidationReport:
    """Validate completeness, duplicates, NaN/Inf, outliers, and target class balance."""
    issues: list[ValidationIssue] = []
    missing_counts: dict[str, int] = {}
    outlier_counts: dict[str, int] = {}
    class_dist: dict[str, int] = {}

    n = len(dataset.rows)

    if n == 0:
        issues.append(
            ValidationIssue(
                code="EMPTY_DATASET",
                severity="warning",
                message="Dataset contains zero eligible customer records.",
                count=0,
            )
        )
    elif n < min_rows:
        issues.append(
            ValidationIssue(
                code="INSUFFICIENT_CUSTOMERS",
                severity="warning",
                message=f"Found {n} customer(s); minimum required is {min_rows}.",
                count=n,
            )
        )

    # Duplicate customer identifier check
    seen_ids: set[str] = set()
    dup_count = 0
    for cid in dataset.customer_ids:
        if cid in seen_ids:
            dup_count += 1
        else:
            seen_ids.add(cid)
    if dup_count > 0:
        issues.append(
            ValidationIssue(
                code="DUPLICATE_CUSTOMER_IDS",
                severity="error",
                message=f"Detected {dup_count} duplicate customer identifier(s).",
                count=dup_count,
            )
        )

    if unresolved_merged_count > 0:
        issues.append(
            ValidationIssue(
                code="UNRESOLVED_MERGED_CUSTOMERS_EXCLUDED",
                severity="warning",
                message=(
                    f"Excluded {unresolved_merged_count} unresolved merged customer(s) "
                    "(cycle, depth > 10, or missing target)."
                ),
                count=unresolved_merged_count,
            )
        )

    if mixed_currency_records_excluded > 0:
        issues.append(
            ValidationIssue(
                code="MIXED_CURRENCY_EXCLUDED",
                severity="warning",
                message=(
                    f"Excluded {mixed_currency_records_excluded} order/transaction record(s) "
                    f"outside dataset currency {dataset.currency_code}."
                ),
                count=mixed_currency_records_excluded,
            )
        )

    # Feature-level NaN, Inf, missing & IQR outlier checks
    for spec in dataset.features:
        miss = 0
        non_finite = 0
        numeric_vals: list[float] = []
        for row in dataset.rows:
            if spec.name not in row:
                miss += 1
                continue
            val: Any = row[spec.name]
            if val is None:
                miss += 1
                continue
            if isinstance(val, (int, float)):
                fval = float(val)
                if math.isnan(fval) or math.isinf(fval):
                    non_finite += 1
                else:
                    numeric_vals.append(fval)
        missing_counts[spec.name] = miss
        if miss > 0 and not spec.nullable:
            issues.append(
                ValidationIssue(
                    code="MISSING_REQUIRED_FEATURE",
                    severity="error",
                    message=f"Non-nullable feature '{spec.name}' has {miss} missing value(s).",
                    feature=spec.name,
                    count=miss,
                )
            )
        if non_finite > 0:
            issues.append(
                ValidationIssue(
                    code="NON_FINITE_VALUE",
                    severity="error",
                    message=f"Feature '{spec.name}' contains {non_finite} NaN/Inf value(s).",
                    feature=spec.name,
                    count=non_finite,
                )
            )
        outliers = _iqr_outlier_count(numeric_vals)
        outlier_counts[spec.name] = outliers
        if outliers > 0:
            issues.append(
                ValidationIssue(
                    code="OUTLIERS_DETECTED",
                    severity="warning",
                    message=(
                        f"Feature '{spec.name}' has {outliers} IQR outlier(s); "
                        "preserved for downstream scaling/clipping."
                    ),
                    feature=spec.name,
                    count=outliers,
                )
            )

    # Target balance check for supervised datasets
    if dataset.target_values is not None:
        if require_binary_classes:
            pos = sum(1 for y in dataset.target_values if y == 1)
            neg = sum(1 for y in dataset.target_values if y == 0)
            class_dist = {"positive": pos, "negative": neg}
            if pos < min_class_count or neg < min_class_count:
                issues.append(
                    ValidationIssue(
                        code="INSUFFICIENT_TARGET_CLASSES",
                        severity="warning",
                        message=(
                            f"Class counts (pos={pos}, neg={neg}) below minimum "
                            f"{min_class_count} per class."
                        ),
                        count=pos + neg,
                    )
                )
        else:
            # Regression finite check
            bad_targets = sum(
                1
                for y in dataset.target_values
                if y is not None and (math.isnan(float(y)) or math.isinf(float(y)))
            )
            if bad_targets > 0:
                issues.append(
                    ValidationIssue(
                        code="NON_FINITE_TARGET",
                        severity="error",
                        message=f"Target contains {bad_targets} NaN/Inf value(s).",
                        count=bad_targets,
                    )
                )

    has_errors = any(i.severity == "error" for i in issues)
    insufficient_codes = {"EMPTY_DATASET", "INSUFFICIENT_CUSTOMERS", "INSUFFICIENT_TARGET_CLASSES"}
    is_insufficient = any(i.code in insufficient_codes for i in issues)

    if has_errors:
        status = DataReadinessStatus.BLOCKED
    elif is_insufficient:
        status = DataReadinessStatus.INSUFFICIENT_DATA
    else:
        status = DataReadinessStatus.READY

    return DatasetValidationReport(
        dataset_id=dataset.dataset_id,
        readiness_status=status,
        row_count=n,
        issues=tuple(issues),
        missing_counts=missing_counts,
        outlier_counts=outlier_counts,
        class_distribution=class_dist,
    )

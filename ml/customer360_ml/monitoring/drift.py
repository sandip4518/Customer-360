"""Numerical/categorical feature drift (PSI, KS, TVD) and prediction distribution monitoring.

Zero FastAPI, SQLAlchemy, scipy, or DB dependencies (pure NumPy).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence

import numpy as np
import numpy.typing as npt

from customer360_ml.monitoring.contracts import (
    CategoricalDistributionSummary,
    FeatureDriftResult,
    MonitoringStatus,
    MonitoringThresholds,
    NumericDistributionSummary,
    PredictionDriftResult,
)


def _split_numeric(
    values: Sequence[float | int | None],
) -> tuple[npt.NDArray[np.float64], int, int]:
    """Return finite non-missing floats, missing count, and non-finite invalid count."""
    valid: list[float] = []
    missing = 0
    invalid = 0
    for v in values:
        if v is None:
            missing += 1
        elif isinstance(v, bool) or not isinstance(v, (int, float)):
            invalid += 1
        else:
            fv = float(v)
            if math.isnan(fv):
                missing += 1
            elif not math.isfinite(fv):
                invalid += 1
            else:
                valid.append(fv)
    return np.asarray(valid, dtype=np.float64), missing, invalid


def summarize_numeric(values: Sequence[float | int | None]) -> NumericDistributionSummary:
    """Compute robust summary statistics and quantiles over finite non-missing values."""
    arr, missing, _ = _split_numeric(values)
    total = len(values)
    miss_rate = float(missing / total) if total > 0 else 0.0
    if arr.size == 0:
        return NumericDistributionSummary(
            count=0,
            missing_count=missing,
            missing_rate=round(miss_rate, 6),
        )
    qs = np.quantile(arr, [0.10, 0.25, 0.50, 0.75, 0.90])
    return NumericDistributionSummary(
        count=int(arr.size),
        missing_count=missing,
        missing_rate=round(miss_rate, 6),
        mean=round(float(np.mean(arr)), 6),
        std=round(float(np.std(arr, ddof=0)), 6),
        min_value=round(float(np.min(arr)), 6),
        p10=round(float(qs[0]), 6),
        p25=round(float(qs[1]), 6),
        median=round(float(qs[2]), 6),
        p75=round(float(qs[3]), 6),
        p90=round(float(qs[4]), 6),
        max_value=round(float(np.max(arr)), 6),
    )


def compute_psi(
    reference: npt.NDArray[np.float64],
    current: npt.NDArray[np.float64],
    *,
    n_bins: int = 10,
    eps: float = 1e-4,
) -> tuple[float, bool]:
    """Compute Population Stability Index using reference quantile bins.

    Returns `(psi_value, zero_variance_flag)`.
    """
    if reference.size == 0 or current.size == 0:
        raise ValueError("PSI requires non-empty reference and current arrays.")
    ref_min, ref_max = float(np.min(reference)), float(np.max(reference))
    if ref_min == ref_max:
        # Constant reference feature: zero PSI if current matches constant, else > 0 via 2 bins.
        if float(np.min(current)) == ref_min and float(np.max(current)) == ref_min:
            return 0.0, True
        cur_same = float(np.mean(current == ref_min))
        cur_diff = 1.0 - cur_same
        p_ref = np.asarray([1.0 - eps, eps], dtype=np.float64)
        p_cur = np.asarray([max(cur_same, eps), max(cur_diff, eps)], dtype=np.float64)
        p_ref = p_ref / np.sum(p_ref)
        p_cur = p_cur / np.sum(p_cur)
        psi = float(np.sum((p_cur - p_ref) * np.log(p_cur / p_ref)))
        return round(max(0.0, psi), 6), True

    quantiles = np.linspace(0.0, 1.0, n_bins + 1)
    edges = np.unique(np.quantile(reference, quantiles))
    if edges.size < 2:
        return 0.0, True
    edges = edges.copy()
    edges[0] = -np.inf
    edges[-1] = np.inf

    ref_counts, _ = np.histogram(reference, bins=edges)
    cur_counts, _ = np.histogram(current, bins=edges)
    ref_pct = np.maximum(ref_counts / float(reference.size), eps)
    cur_pct = np.maximum(cur_counts / float(current.size), eps)
    ref_pct = ref_pct / np.sum(ref_pct)
    cur_pct = cur_pct / np.sum(cur_pct)
    psi = float(np.sum((cur_pct - ref_pct) * np.log(cur_pct / ref_pct)))
    return round(max(0.0, psi), 6), False


def compute_ks_statistic(
    reference: npt.NDArray[np.float64],
    current: npt.NDArray[np.float64],
) -> tuple[float, float | None]:
    """Pure-NumPy two-sample Kolmogorov-Smirnov statistic `D` and asymptotic p-value approx."""
    n1, n2 = int(reference.size), int(current.size)
    if n1 == 0 or n2 == 0:
        raise ValueError("KS statistic requires non-empty reference and current arrays.")
    r_sorted = np.sort(reference)
    c_sorted = np.sort(current)
    grid = np.concatenate([r_sorted, c_sorted])
    cdf_r = np.searchsorted(r_sorted, grid, side="right") / float(n1)
    cdf_c = np.searchsorted(c_sorted, grid, side="right") / float(n2)
    d_stat = float(np.max(np.abs(cdf_r - cdf_c)))

    # Asymptotic Kolmogorov distribution survival approximation (valid for large n_eff).
    n_eff = math.sqrt((n1 * n2) / float(n1 + n2))
    lam = (n_eff + 0.12 + 0.11 / n_eff) * d_stat
    p_val: float | None = 1.0 if lam == 0.0 else None
    if lam > 0.0:
        total = 0.0
        for k in range(1, 50):
            term = 2.0 * ((-1) ** (k - 1)) * math.exp(-2.0 * (k * k) * (lam * lam))
            total += term
            if abs(term) < 1e-10:
                break
        p_val = round(min(1.0, max(0.0, total)), 6)
    return round(d_stat, 6), p_val


def _status_from_thresholds(value: float, warn: float, crit: float) -> MonitoringStatus:
    if value >= crit:
        return MonitoringStatus.CRITICAL
    if value >= warn:
        return MonitoringStatus.WARNING
    return MonitoringStatus.HEALTHY


def _worst_status(a: MonitoringStatus, b: MonitoringStatus) -> MonitoringStatus:
    rank = {
        MonitoringStatus.HEALTHY: 0,
        MonitoringStatus.INSUFFICIENT_DATA: 1,
        MonitoringStatus.NOT_MONITORED: 1,
        MonitoringStatus.WARNING: 2,
        MonitoringStatus.CRITICAL: 3,
        MonitoringStatus.ERROR: 4,
    }
    return a if rank[a] >= rank[b] else b


def detect_numeric_feature_drift(
    feature_name: str,
    reference: Sequence[float | int | None],
    current: Sequence[float | int | None],
    *,
    thresholds: MonitoringThresholds | None = None,
) -> FeatureDriftResult:
    """Assess drift for one numerical feature using PSI and two-sample KS statistic."""
    cfg = thresholds or MonitoringThresholds()
    ref_sum = summarize_numeric(reference)
    cur_sum = summarize_numeric(current)
    ref_arr, _, _ = _split_numeric(reference)
    cur_arr, _, _ = _split_numeric(current)

    if ref_arr.size < cfg.min_drift_samples or cur_arr.size < cfg.min_drift_samples:
        return FeatureDriftResult(
            feature_name=feature_name,
            feature_type="numeric",
            status=MonitoringStatus.INSUFFICIENT_DATA,
            method="psi+ks",
            reference_summary=ref_sum,
            current_summary=cur_sum,
            threshold_warning=cfg.psi_warning,
            threshold_critical=cfg.psi_critical,
            threshold_source=cfg.source,
            reason=(
                f"Sample size below minimum ({cfg.min_drift_samples}): "
                f"ref={ref_arr.size}, cur={cur_arr.size}."
            ),
        )

    psi, zero_var = compute_psi(ref_arr, cur_arr)
    ks_d, ks_p = compute_ks_statistic(ref_arr, cur_arr)
    st_psi = _status_from_thresholds(psi, cfg.psi_warning, cfg.psi_critical)
    st_ks = _status_from_thresholds(ks_d, cfg.ks_warning, cfg.ks_critical)
    status = _worst_status(st_psi, st_ks)
    return FeatureDriftResult(
        feature_name=feature_name,
        feature_type="numeric",
        status=status,
        method="psi+ks",
        psi=psi,
        ks_statistic=ks_d,
        ks_p_value_approx=ks_p,
        zero_variance=zero_var,
        reference_summary=ref_sum,
        current_summary=cur_sum,
        threshold_warning=cfg.psi_warning,
        threshold_critical=cfg.psi_critical,
        threshold_source=cfg.source,
    )


def summarize_categorical(values: Sequence[str | None]) -> CategoricalDistributionSummary:
    """Compute category frequencies over non-missing string values."""
    total = len(values)
    non_null = [v for v in values if v is not None and str(v) != ""]
    missing = total - len(non_null)
    miss_rate = float(missing / total) if total > 0 else 0.0
    if not non_null:
        return CategoricalDistributionSummary(
            count=0,
            missing_count=missing,
            missing_rate=round(miss_rate, 6),
        )
    counts = Counter(non_null)
    n = float(len(non_null))
    freqs = {k: round(counts[k] / n, 6) for k in sorted(counts)}
    return CategoricalDistributionSummary(
        count=len(non_null),
        missing_count=missing,
        missing_rate=round(miss_rate, 6),
        frequencies=freqs,
    )


def detect_categorical_feature_drift(
    feature_name: str,
    reference: Sequence[str | None],
    current: Sequence[str | None],
    *,
    thresholds: MonitoringThresholds | None = None,
) -> FeatureDriftResult:
    """Assess drift for one categorical feature via Total Variation Distance + unseen categories."""
    cfg = thresholds or MonitoringThresholds()
    ref_sum = summarize_categorical(reference)
    cur_sum = summarize_categorical(current)

    if ref_sum.count < cfg.min_drift_samples or cur_sum.count < cfg.min_drift_samples:
        return FeatureDriftResult(
            feature_name=feature_name,
            feature_type="categorical",
            status=MonitoringStatus.INSUFFICIENT_DATA,
            method="tvd+unseen_categories",
            reference_summary=ref_sum,
            current_summary=cur_sum,
            threshold_warning=cfg.categorical_tvd_warning,
            threshold_critical=cfg.categorical_tvd_critical,
            threshold_source=cfg.source,
            reason=(
                f"Sample size below minimum ({cfg.min_drift_samples}): "
                f"ref={ref_sum.count}, cur={cur_sum.count}."
            ),
        )

    ref_non_null = [v for v in reference if v is not None and str(v) != ""]
    cur_non_null = [v for v in current if v is not None and str(v) != ""]
    ref_counts = Counter(ref_non_null)
    cur_counts = Counter(cur_non_null)
    all_cats = set(ref_counts) | set(cur_counts)
    unseen = tuple(sorted(set(cur_counts) - set(ref_counts)))
    tvd = 0.5 * sum(
        abs(ref_counts[c] / float(len(ref_non_null)) - cur_counts[c] / float(len(cur_non_null)))
        for c in all_cats
    )
    tvd = round(min(1.0, max(0.0, tvd)), 6)
    status = _status_from_thresholds(tvd, cfg.categorical_tvd_warning, cfg.categorical_tvd_critical)
    return FeatureDriftResult(
        feature_name=feature_name,
        feature_type="categorical",
        status=status,
        method="tvd+unseen_categories",
        tvd=tvd,
        unseen_categories=unseen,
        reference_summary=ref_sum,
        current_summary=cur_sum,
        threshold_warning=cfg.categorical_tvd_warning,
        threshold_critical=cfg.categorical_tvd_critical,
        threshold_source=cfg.source,
    )


def detect_prediction_drift(
    *,
    model_type: str,
    reference_values: Sequence[float | int | None],
    current_values: Sequence[float | int | None],
    currency_code: str | None = None,
    decision_threshold: float | None = None,
    thresholds: MonitoringThresholds | None = None,
) -> PredictionDriftResult:
    """Compare output prediction distributions without conflating drift with accuracy loss."""
    cfg = thresholds or MonitoringThresholds()
    if model_type == "value_regression" and not currency_code:
        raise ValueError("CLV prediction drift requires an explicit ISO 4217 currency_code.")

    ref_arr, _, ref_inv = _split_numeric(reference_values)
    cur_arr, _, cur_inv = _split_numeric(current_values)
    invalid_total = ref_inv + cur_inv

    if model_type == "value_regression":
        invalid_total += int(np.sum(ref_arr < 0.0)) + int(np.sum(cur_arr < 0.0))

    ref_sum = summarize_numeric(reference_values)
    cur_sum = summarize_numeric(current_values)

    if cur_arr.size == 0 and ref_arr.size == 0:
        return PredictionDriftResult(
            model_type=model_type,
            status=MonitoringStatus.INSUFFICIENT_DATA,
            currency_code=currency_code,
            psi=None,
            ks_statistic=None,
            reference_summary=ref_sum,
            current_summary=cur_sum,
            decision_threshold=decision_threshold,
            invalid_output_count=invalid_total,
            reason="No prediction values available for distribution monitoring.",
        )

    if (
        ref_arr.size < cfg.min_prediction_drift_samples
        or cur_arr.size < cfg.min_prediction_drift_samples
    ):
        return PredictionDriftResult(
            model_type=model_type,
            status=MonitoringStatus.INSUFFICIENT_DATA,
            currency_code=currency_code,
            psi=None,
            ks_statistic=None,
            reference_summary=ref_sum,
            current_summary=cur_sum,
            decision_threshold=decision_threshold,
            invalid_output_count=invalid_total,
            reason=(
                f"Sample size below minimum ({cfg.min_prediction_drift_samples}): "
                f"ref={ref_arr.size}, cur={cur_arr.size}."
            ),
        )

    psi, _ = compute_psi(ref_arr, cur_arr)
    ks_d, _ = compute_ks_statistic(ref_arr, cur_arr)
    st = _worst_status(
        _status_from_thresholds(psi, cfg.psi_warning, cfg.psi_critical),
        _status_from_thresholds(ks_d, cfg.ks_warning, cfg.ks_critical),
    )
    if invalid_total > 0:
        st = _worst_status(st, MonitoringStatus.CRITICAL)

    ref_pos_rate: float | None = None
    cur_pos_rate: float | None = None
    if decision_threshold is not None and model_type in {
        "churn_classification",
        "purchase_propensity",
    }:
        ref_pos_rate = round(float(np.mean(ref_arr >= decision_threshold)), 6)
        cur_pos_rate = round(float(np.mean(cur_arr >= decision_threshold)), 6)

    return PredictionDriftResult(
        model_type=model_type,
        status=st,
        currency_code=currency_code,
        psi=psi,
        ks_statistic=ks_d,
        reference_summary=ref_sum,
        current_summary=cur_sum,
        threshold_positive_rate_ref=ref_pos_rate,
        threshold_positive_rate_cur=cur_pos_rate,
        decision_threshold=decision_threshold,
        invalid_output_count=invalid_total,
    )

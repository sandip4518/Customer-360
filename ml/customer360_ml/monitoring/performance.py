"""Outcome-based model performance monitoring reusing Stage 4 target & evaluation contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from customer360_ml.evaluation.classification import evaluate_binary_classifier
from customer360_ml.evaluation.regression import evaluate_regressor
from customer360_ml.features.customer_features import (
    CustomerRecord,
    OrderRecord,
    TransactionRecord,
)
from customer360_ml.features.temporal_features import TemporalWindow, require_utc
from customer360_ml.monitoring.contracts import (
    MonitoringStatus,
    MonitoringThresholds,
    PerformanceMonitoringResult,
)
from customer360_ml.training.targets import (
    build_churn_targets,
    build_clv_targets,
    build_propensity_targets,
)


@dataclass(frozen=True, slots=True)
class PredictionObservation:
    """One persisted prediction preserving its own historical cutoff, horizon, and version."""

    customer_id: str  # canonical customer ID
    prediction_value: float
    observation_cutoff: datetime
    horizon_days: int
    model_version: str = ""

    def __post_init__(self) -> None:
        require_utc(self.observation_cutoff, "PredictionObservation.observation_cutoff")
        if self.horizon_days <= 0:
            raise ValueError("PredictionObservation.horizon_days must be positive.")


def _compare_binary_degradation(
    current: dict[str, Any],
    baseline: dict[str, Any],
    cfg: MonitoringThresholds,
) -> tuple[MonitoringStatus, dict[str, float]]:
    deltas: dict[str, float] = {}
    status = MonitoringStatus.HEALTHY

    for metric in ("roc_auc", "pr_auc"):
        cur_v, base_v = current.get(metric), baseline.get(metric)
        if isinstance(cur_v, (int, float)) and isinstance(base_v, (int, float)):
            drop = round(float(base_v) - float(cur_v), 6)
            deltas[f"{metric}_drop"] = drop
            if drop >= cfg.auc_drop_critical:
                status = MonitoringStatus.CRITICAL
            elif drop >= cfg.auc_drop_warning and status == MonitoringStatus.HEALTHY:
                status = MonitoringStatus.WARNING

    cur_b, base_b = current.get("brier_score"), baseline.get("brier_score")
    if isinstance(cur_b, (int, float)) and isinstance(base_b, (int, float)):
        inc = round(float(cur_b) - float(base_b), 6)
        deltas["brier_increase"] = inc
        if inc >= cfg.brier_increase_critical:
            status = MonitoringStatus.CRITICAL
        elif inc >= cfg.brier_increase_warning and status == MonitoringStatus.HEALTHY:
            status = MonitoringStatus.WARNING

    return status, deltas


def _compare_regression_degradation(
    current: dict[str, Any],
    baseline: dict[str, Any],
    cfg: MonitoringThresholds,
) -> tuple[MonitoringStatus, dict[str, float]]:
    deltas: dict[str, float] = {}
    status = MonitoringStatus.HEALTHY

    cur_mae, base_mae = current.get("mae"), baseline.get("mae")
    if isinstance(cur_mae, (int, float)) and isinstance(base_mae, (int, float)) and base_mae > 0:
        rel_inc = round((float(cur_mae) - float(base_mae)) / float(base_mae), 6)
        deltas["mae_relative_increase"] = rel_inc
        if rel_inc >= cfg.mae_rel_increase_critical:
            status = MonitoringStatus.CRITICAL
        elif rel_inc >= cfg.mae_rel_increase_warning:
            status = MonitoringStatus.WARNING

    return status, deltas


def evaluate_churn_monitoring(
    *,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    data_available_through: datetime,
    churn_inactivity_days: int,
    predictions_by_customer: dict[str, float],
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    decision_threshold: float = 0.5,
    baseline_metrics: dict[str, Any] | None = None,
    thresholds: MonitoringThresholds | None = None,
) -> PerformanceMonitoringResult:
    """Evaluate churn predictions ONLY on matured, eligible actual outcomes."""
    cfg = thresholds or MonitoringThresholds()
    tgt = build_churn_targets(
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        data_available_through=data_available_through,
        churn_inactivity_days=churn_inactivity_days,
        customers=customers,
        orders=orders,
        transactions=transactions,
    )
    if not tgt.is_follow_up_complete:
        return PerformanceMonitoringResult(
            model_type="churn_classification",
            status=MonitoringStatus.INSUFFICIENT_DATA,
            is_follow_up_complete=False,
            evaluation_window_start=window.cutoff,
            evaluation_window_end=tgt.outcome_end,
            data_available_through=data_available_through,
            currency_code=currency_code,
            sample_count=0,
            excluded_count=tgt.excluded_count,
            baseline_metrics=baseline_metrics or {},
            reason="Churn outcome window has not matured yet (incomplete follow-up).",
        )

    matched = sorted(set(predictions_by_customer) & set(tgt.labels))
    if len(matched) < cfg.min_performance_samples:
        return PerformanceMonitoringResult(
            model_type="churn_classification",
            status=MonitoringStatus.INSUFFICIENT_DATA,
            is_follow_up_complete=True,
            evaluation_window_start=window.cutoff,
            evaluation_window_end=tgt.outcome_end,
            data_available_through=data_available_through,
            currency_code=currency_code,
            sample_count=len(matched),
            excluded_count=tgt.excluded_count,
            baseline_metrics=baseline_metrics or {},
            reason=(
                f"Matched matured churn outcomes ({len(matched)}) below minimum "
                f"({cfg.min_performance_samples})."
            ),
        )

    y_true = np.asarray([tgt.labels[c] for c in matched], dtype=np.int64)
    y_proba = np.asarray([predictions_by_customer[c] for c in matched], dtype=np.float64)
    cm = evaluate_binary_classifier(y_true, y_proba, threshold=decision_threshold)
    metrics_dict: dict[str, Any] = {
        "sample_count": cm.sample_count,
        "positive_count": cm.positive_count,
        "negative_count": cm.negative_count,
        "precision": cm.precision,
        "recall": cm.recall,
        "f1": cm.f1,
        "roc_auc": cm.roc_auc,
        "pr_auc": cm.pr_auc,
        "brier_score": cm.brier_score,
        "confusion_matrix": cm.confusion_matrix,
        "decision_threshold": decision_threshold,
    }
    status, deltas = _compare_binary_degradation(metrics_dict, baseline_metrics or {}, cfg)
    return PerformanceMonitoringResult(
        model_type="churn_classification",
        status=status,
        is_follow_up_complete=True,
        evaluation_window_start=window.cutoff,
        evaluation_window_end=tgt.outcome_end,
        data_available_through=data_available_through,
        currency_code=currency_code,
        sample_count=len(matched),
        excluded_count=tgt.excluded_count,
        metrics=metrics_dict,
        baseline_metrics=baseline_metrics or {},
        degradation_deltas=deltas,
    )


def evaluate_propensity_monitoring(
    *,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    data_available_through: datetime,
    horizon_days: int,
    predictions_by_customer: dict[str, float],
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    decision_threshold: float = 0.5,
    baseline_metrics: dict[str, Any] | None = None,
    thresholds: MonitoringThresholds | None = None,
) -> PerformanceMonitoringResult:
    """Evaluate purchase propensity predictions ONLY on matured actual purchase outcomes."""
    cfg = thresholds or MonitoringThresholds()
    tgt = build_propensity_targets(
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        data_available_through=data_available_through,
        horizon_days=horizon_days,
        customers=customers,
        orders=orders,
        transactions=transactions,
    )
    if not tgt.is_follow_up_complete:
        return PerformanceMonitoringResult(
            model_type="purchase_propensity",
            status=MonitoringStatus.INSUFFICIENT_DATA,
            is_follow_up_complete=False,
            evaluation_window_start=window.cutoff,
            evaluation_window_end=tgt.outcome_end,
            data_available_through=data_available_through,
            currency_code=currency_code,
            sample_count=0,
            excluded_count=tgt.excluded_count,
            baseline_metrics=baseline_metrics or {},
            reason="Propensity outcome window has not matured yet (incomplete follow-up).",
        )

    matched = sorted(set(predictions_by_customer) & set(tgt.labels))
    if len(matched) < cfg.min_performance_samples:
        return PerformanceMonitoringResult(
            model_type="purchase_propensity",
            status=MonitoringStatus.INSUFFICIENT_DATA,
            is_follow_up_complete=True,
            evaluation_window_start=window.cutoff,
            evaluation_window_end=tgt.outcome_end,
            data_available_through=data_available_through,
            currency_code=currency_code,
            sample_count=len(matched),
            excluded_count=tgt.excluded_count,
            baseline_metrics=baseline_metrics or {},
            reason=(
                f"Matched matured propensity outcomes ({len(matched)}) below minimum "
                f"({cfg.min_performance_samples})."
            ),
        )

    y_true = np.asarray([tgt.labels[c] for c in matched], dtype=np.int64)
    y_proba = np.asarray([predictions_by_customer[c] for c in matched], dtype=np.float64)
    cm = evaluate_binary_classifier(y_true, y_proba, threshold=decision_threshold)
    metrics_dict: dict[str, Any] = {
        "sample_count": cm.sample_count,
        "positive_count": cm.positive_count,
        "negative_count": cm.negative_count,
        "precision": cm.precision,
        "recall": cm.recall,
        "f1": cm.f1,
        "roc_auc": cm.roc_auc,
        "pr_auc": cm.pr_auc,
        "brier_score": cm.brier_score,
        "confusion_matrix": cm.confusion_matrix,
        "decision_threshold": decision_threshold,
    }
    status, deltas = _compare_binary_degradation(metrics_dict, baseline_metrics or {}, cfg)
    return PerformanceMonitoringResult(
        model_type="purchase_propensity",
        status=status,
        is_follow_up_complete=True,
        evaluation_window_start=window.cutoff,
        evaluation_window_end=tgt.outcome_end,
        data_available_through=data_available_through,
        currency_code=currency_code,
        sample_count=len(matched),
        excluded_count=tgt.excluded_count,
        metrics=metrics_dict,
        baseline_metrics=baseline_metrics or {},
        degradation_deltas=deltas,
    )


def evaluate_clv_monitoring(
    *,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    data_available_through: datetime,
    horizon_days: int,
    predictions_by_customer: dict[str, float],
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    baseline_metrics: dict[str, Any] | None = None,
    thresholds: MonitoringThresholds | None = None,
) -> PerformanceMonitoringResult:
    """Evaluate single-currency CLV forecasts strictly against matured future net value."""
    cfg = thresholds or MonitoringThresholds()
    tgt = build_clv_targets(
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        data_available_through=data_available_through,
        horizon_days=horizon_days,
        customers=customers,
        orders=orders,
        transactions=transactions,
    )
    if not tgt.is_follow_up_complete:
        return PerformanceMonitoringResult(
            model_type="value_regression",
            status=MonitoringStatus.INSUFFICIENT_DATA,
            is_follow_up_complete=False,
            evaluation_window_start=window.cutoff,
            evaluation_window_end=tgt.outcome_end,
            data_available_through=data_available_through,
            currency_code=currency_code,
            sample_count=0,
            excluded_count=tgt.excluded_count,
            baseline_metrics=baseline_metrics or {},
            reason="CLV outcome window has not matured yet (incomplete follow-up).",
        )

    matched = sorted(set(predictions_by_customer) & set(tgt.targets))
    if len(matched) < cfg.min_performance_samples:
        return PerformanceMonitoringResult(
            model_type="value_regression",
            status=MonitoringStatus.INSUFFICIENT_DATA,
            is_follow_up_complete=True,
            evaluation_window_start=window.cutoff,
            evaluation_window_end=tgt.outcome_end,
            data_available_through=data_available_through,
            currency_code=currency_code,
            sample_count=len(matched),
            excluded_count=tgt.excluded_count,
            baseline_metrics=baseline_metrics or {},
            reason=(
                f"Matched matured CLV outcomes ({len(matched)}) below minimum "
                f"({cfg.min_performance_samples})."
            ),
        )

    y_true = np.asarray([float(tgt.targets[c]) for c in matched], dtype=np.float64)
    y_pred = np.asarray([predictions_by_customer[c] for c in matched], dtype=np.float64)
    rm = evaluate_regressor(y_true, y_pred, currency_code=currency_code)
    metrics_dict: dict[str, Any] = {
        "sample_count": rm.sample_count,
        "currency_code": rm.currency_code,
        "mae": rm.mae,
        "rmse": rm.rmse,
        "median_absolute_error": rm.median_absolute_error,
        "mean_residual": rm.mean_residual,
        "r2": rm.r2,
    }
    status, deltas = _compare_regression_degradation(metrics_dict, baseline_metrics or {}, cfg)
    return PerformanceMonitoringResult(
        model_type="value_regression",
        status=status,
        is_follow_up_complete=True,
        evaluation_window_start=window.cutoff,
        evaluation_window_end=tgt.outcome_end,
        data_available_through=data_available_through,
        currency_code=currency_code,
        sample_count=len(matched),
        excluded_count=tgt.excluded_count,
        metrics=metrics_dict,
        baseline_metrics=baseline_metrics or {},
        degradation_deltas=deltas,
    )


def evaluate_per_prediction_outcomes(
    *,
    model_type: str,
    organization_id: str,
    currency_code: str,
    lookback_days: int,
    data_available_through: datetime,
    observations: list[PredictionObservation],
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    decision_threshold: float = 0.5,
    baseline_metrics: dict[str, Any] | None = None,
    thresholds: MonitoringThresholds | None = None,
) -> PerformanceMonitoringResult:
    """Evaluate every prediction strictly against its own `(observation_cutoff, cutoff+horizon]`.

    Groups observations by `(observation_cutoff, horizon_days)` so no prediction is ever shifted
    onto a later query `window_end`. Incomplete follow-up groups (`data_available_through <
    cutoff + horizon`) are excluded rather than treated as negative labels or zero CLV.
    """
    require_utc(data_available_through, "data_available_through")
    cfg = thresholds or MonitoringThresholds()

    if not observations:
        return PerformanceMonitoringResult(
            model_type=model_type,
            status=MonitoringStatus.INSUFFICIENT_DATA,
            is_follow_up_complete=False,
            evaluation_window_start=data_available_through,
            evaluation_window_end=data_available_through,
            data_available_through=data_available_through,
            currency_code=currency_code,
            sample_count=0,
            excluded_count=0,
            baseline_metrics=baseline_metrics or {},
            reason="No eligible persisted predictions in the selected evaluation window.",
        )

    groups: dict[tuple[datetime, int], list[PredictionObservation]] = {}
    for obs in observations:
        groups.setdefault((obs.observation_cutoff, obs.horizon_days), []).append(obs)

    eval_start = min(c for c, _ in groups)
    eval_end = max(c + timedelta(days=h) for c, h in groups)

    y_true_list: list[float] = []
    y_pred_list: list[float] = []
    incomplete_groups = 0
    excluded_total = 0

    for (cutoff, horizon_days), grp_obs in sorted(groups.items()):
        win = TemporalWindow.for_observation(cutoff=cutoff, lookback_days=lookback_days)
        if model_type == "churn_classification":
            c_tgt = build_churn_targets(
                organization_id=organization_id,
                currency_code=currency_code,
                window=win,
                data_available_through=data_available_through,
                churn_inactivity_days=horizon_days,
                customers=customers,
                orders=orders,
                transactions=transactions,
            )
            excluded_total += c_tgt.excluded_count
            if not c_tgt.is_follow_up_complete:
                incomplete_groups += 1
                continue
            for obs in grp_obs:
                if obs.customer_id in c_tgt.labels:
                    y_true_list.append(float(c_tgt.labels[obs.customer_id]))
                    y_pred_list.append(obs.prediction_value)
        elif model_type == "purchase_propensity":
            p_tgt = build_propensity_targets(
                organization_id=organization_id,
                currency_code=currency_code,
                window=win,
                data_available_through=data_available_through,
                horizon_days=horizon_days,
                customers=customers,
                orders=orders,
                transactions=transactions,
            )
            excluded_total += p_tgt.excluded_count
            if not p_tgt.is_follow_up_complete:
                incomplete_groups += 1
                continue
            for obs in grp_obs:
                if obs.customer_id in p_tgt.labels:
                    y_true_list.append(float(p_tgt.labels[obs.customer_id]))
                    y_pred_list.append(obs.prediction_value)
        else:
            v_tgt = build_clv_targets(
                organization_id=organization_id,
                currency_code=currency_code,
                window=win,
                data_available_through=data_available_through,
                horizon_days=horizon_days,
                customers=customers,
                orders=orders,
                transactions=transactions,
            )
            excluded_total += v_tgt.excluded_count
            if not v_tgt.is_follow_up_complete:
                incomplete_groups += 1
                continue
            for obs in grp_obs:
                if obs.customer_id in v_tgt.targets:
                    y_true_list.append(float(v_tgt.targets[obs.customer_id]))
                    y_pred_list.append(obs.prediction_value)

    all_complete = incomplete_groups == 0
    matched_count = len(y_true_list)
    if matched_count < cfg.min_performance_samples:
        reason = (
            "Outcome window has not matured yet (incomplete follow-up)."
            if not all_complete and matched_count == 0
            else (
                f"Matched matured outcomes ({matched_count}) below minimum "
                f"({cfg.min_performance_samples})."
            )
        )
        return PerformanceMonitoringResult(
            model_type=model_type,
            status=MonitoringStatus.INSUFFICIENT_DATA,
            is_follow_up_complete=all_complete,
            evaluation_window_start=eval_start,
            evaluation_window_end=eval_end,
            data_available_through=data_available_through,
            currency_code=currency_code,
            sample_count=matched_count,
            excluded_count=excluded_total,
            baseline_metrics=baseline_metrics or {},
            reason=reason,
        )

    if model_type in {"churn_classification", "purchase_propensity"}:
        cm = evaluate_binary_classifier(
            np.asarray(y_true_list, dtype=np.int64),
            np.asarray(y_pred_list, dtype=np.float64),
            threshold=decision_threshold,
        )
        metrics_dict: dict[str, Any] = {
            "sample_count": cm.sample_count,
            "positive_count": cm.positive_count,
            "negative_count": cm.negative_count,
            "precision": cm.precision,
            "recall": cm.recall,
            "f1": cm.f1,
            "roc_auc": cm.roc_auc,
            "pr_auc": cm.pr_auc,
            "brier_score": cm.brier_score,
            "confusion_matrix": cm.confusion_matrix,
            "decision_threshold": decision_threshold,
        }
        status, deltas = _compare_binary_degradation(metrics_dict, baseline_metrics or {}, cfg)
    else:
        rm = evaluate_regressor(
            np.asarray(y_true_list, dtype=np.float64),
            np.asarray(y_pred_list, dtype=np.float64),
            currency_code=currency_code,
        )
        metrics_dict = {
            "sample_count": rm.sample_count,
            "currency_code": rm.currency_code,
            "mae": rm.mae,
            "rmse": rm.rmse,
            "median_absolute_error": rm.median_absolute_error,
            "mean_residual": rm.mean_residual,
            "r2": rm.r2,
        }
        status, deltas = _compare_regression_degradation(metrics_dict, baseline_metrics or {}, cfg)

    return PerformanceMonitoringResult(
        model_type=model_type,
        status=status,
        is_follow_up_complete=all_complete,
        evaluation_window_start=eval_start,
        evaluation_window_end=eval_end,
        data_available_through=data_available_through,
        currency_code=currency_code,
        sample_count=matched_count,
        excluded_count=excluded_total,
        metrics=metrics_dict,
        baseline_metrics=baseline_metrics or {},
        degradation_deltas=deltas,
    )

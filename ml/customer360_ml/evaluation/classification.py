"""Holdout evaluation metrics for binary classifiers (churn & purchase propensity)."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

from customer360_ml.contracts.evaluation import ClassificationMetrics


def evaluate_binary_classifier(
    y_true: npt.NDArray[np.float64] | npt.NDArray[np.int64],
    y_proba: npt.NDArray[np.float64],
    *,
    threshold: float = 0.5,
) -> ClassificationMetrics:
    """Compute precision/recall/F1, ROC-AUC, PR-AUC, Brier, and confusion matrix safely."""
    if not (0.0 <= threshold <= 1.0):
        raise ValueError("threshold must be within [0.0, 1.0].")
    y_int = np.asarray(y_true, dtype=np.int64)
    proba = np.asarray(y_proba, dtype=np.float64)
    if y_int.shape[0] != proba.shape[0]:
        raise ValueError("y_true and y_proba lengths must match.")
    n = int(y_int.shape[0])
    pos = int(np.sum(y_int == 1))
    neg = int(np.sum(y_int == 0))

    if n == 0:
        return ClassificationMetrics(sample_count=0, positive_count=0, negative_count=0)

    y_pred = (proba >= threshold).astype(np.int64)
    cm_arr = confusion_matrix(y_int, y_pred, labels=[0, 1])
    cm = {
        "tn": int(cm_arr[0, 0]),
        "fp": int(cm_arr[0, 1]),
        "fn": int(cm_arr[1, 0]),
        "tp": int(cm_arr[1, 1]),
    }

    roc: float | None = None
    pr: float | None = None
    if pos > 0 and neg > 0:
        roc = float(roc_auc_score(y_int, proba))
        pr = float(average_precision_score(y_int, proba))

    return ClassificationMetrics(
        sample_count=n,
        positive_count=pos,
        negative_count=neg,
        precision=float(precision_score(y_int, y_pred, zero_division=0)),
        recall=float(recall_score(y_int, y_pred, zero_division=0)),
        f1=float(f1_score(y_int, y_pred, zero_division=0)),
        roc_auc=roc,
        pr_auc=pr,
        brier_score=float(brier_score_loss(y_int, proba)),
        confusion_matrix=cm,
    )

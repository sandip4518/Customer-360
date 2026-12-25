"""Holdout evaluation metrics for continuous CLV value regression."""

from __future__ import annotations

import math

import numpy as np
import numpy.typing as npt
from sklearn.metrics import (
    mean_absolute_error,
    median_absolute_error,
    r2_score,
    root_mean_squared_error,
)

from customer360_ml.contracts.evaluation import RegressionMetrics


def evaluate_regressor(
    y_true: npt.NDArray[np.float64],
    y_pred: npt.NDArray[np.float64],
    *,
    currency_code: str,
) -> RegressionMetrics:
    """Compute MAE, RMSE, median AE, mean residual, and R2 (None when undefined)."""
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.asarray(y_pred, dtype=np.float64)
    if yt.shape[0] != yp.shape[0]:
        raise ValueError("y_true and y_pred lengths must match.")
    n = int(yt.shape[0])
    if n == 0:
        return RegressionMetrics(sample_count=0, currency_code=currency_code)

    mae = float(mean_absolute_error(yt, yp))
    rmse = float(root_mean_squared_error(yt, yp))
    medae = float(median_absolute_error(yt, yp))
    mean_res = float(np.mean(yt - yp))

    r2: float | None = None
    if n >= 2 and float(np.var(yt)) > 0.0:
        raw_r2 = float(r2_score(yt, yp))
        if math.isfinite(raw_r2):
            r2 = raw_r2

    return RegressionMetrics(
        sample_count=n,
        currency_code=currency_code,
        mae=mae,
        rmse=rmse,
        r2=r2,
        mean_residual=mean_res,
        median_absolute_error=medae,
    )

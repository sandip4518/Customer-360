"""Unsupervised evaluation metrics for K-Means customer segmentation."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
from sklearn.metrics import (
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_score,
)

from customer360_ml.contracts.evaluation import SegmentationMetrics


def evaluate_segmentation(
    x_scaled: npt.NDArray[np.float64],
    labels: npt.NDArray[np.int64],
    *,
    inertia: float,
) -> SegmentationMetrics:
    """Compute clustering metrics safely (returns None where mathematically undefined)."""
    n_samples = int(x_scaled.shape[0])
    unique_labels, counts = np.unique(labels, return_counts=True)
    n_clusters = len(unique_labels)
    sizes = {int(k): int(v) for k, v in zip(unique_labels, counts, strict=True)}

    sil: float | None = None
    db: float | None = None
    ch: float | None = None
    if 2 <= n_clusters < n_samples:
        sil = float(silhouette_score(x_scaled, labels))
        db = float(davies_bouldin_score(x_scaled, labels))
        ch = float(calinski_harabasz_score(x_scaled, labels))

    return SegmentationMetrics(
        cluster_count=n_clusters,
        inertia=float(inertia),
        cluster_sizes=sizes,
        silhouette_score=sil,
        davies_bouldin_index=db,
        calinski_harabasz_score=ch,
    )

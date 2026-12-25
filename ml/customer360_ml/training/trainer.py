"""Shared structured training result and candidate selection (never uses final holdout)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from customer360_ml.contracts.evaluation import EvaluationResultContract
from customer360_ml.contracts.models import ModelMetadataContract
from customer360_ml.contracts.status import ModelStatus


@dataclass(frozen=True, slots=True)
class ModelTrainingResult:
    """Unified immutable outcome returned by all four Stage 4 model trainers."""

    status: ModelStatus
    model_metadata: ModelMetadataContract | None
    fitted_pipeline: Any | None
    evaluation: EvaluationResultContract | None
    readiness_reason: str | None = None
    warnings: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)


def select_best_by_validation_metric(
    candidates: list[ModelTrainingResult],
    *,
    metric_name: str,
    higher_is_better: bool = True,
) -> ModelTrainingResult | None:
    """Select the best trained candidate using VALIDATION evaluation only (never final holdout)."""
    scored: list[tuple[float, ModelTrainingResult]] = []
    for cand in candidates:
        if cand.status != ModelStatus.TRAINED or cand.evaluation is None:
            continue
        if cand.evaluation.split_strategy == "final_holdout":
            raise ValueError("Model selection must never inspect the final holdout evaluation.")
        val = getattr(cand.evaluation.metrics, metric_name, None)
        if val is None:
            continue
        scored.append((float(val), cand))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=higher_is_better)
    return scored[0][1]

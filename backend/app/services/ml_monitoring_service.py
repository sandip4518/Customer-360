"""Tenant-scoped ML model health, observability, drift, performance, and event services."""

from __future__ import annotations

import math
import uuid
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from customer360_ml.contracts.status import DatasetProvenance, ModelType
from customer360_ml.features.customer_features import (
    CustomerRecord,
    OrderRecord,
    TransactionRecord,
    resolve_canonical_customers,
)
from customer360_ml.features.dataset_builder import (
    build_churn_dataset,
    build_clv_dataset,
    build_propensity_dataset,
)
from customer360_ml.features.temporal_features import TemporalWindow
from customer360_ml.monitoring import (
    MonitoringEventType,
    MonitoringSeverity,
    MonitoringStatus,
    MonitoringThresholds,
    detect_numeric_feature_drift,
    detect_prediction_drift,
    evaluate_churn_monitoring,
    evaluate_clv_monitoring,
    evaluate_propensity_monitoring,
)
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ConflictError, ResourceNotFoundError, ValidationAppError
from app.core.permissions import Permission
from app.models.commerce import Order, Transaction
from app.models.customer import Customer
from app.models.identity import Organization
from app.models.ml import CustomerPrediction, MLModel, MLMonitoringEvent
from app.schemas.ml_monitoring import (
    ModelDriftResponse,
    ModelHealthResponse,
    ModelPerformanceResponse,
    MonitoringLatencySummary,
    MonitoringThresholdsResponse,
    PredictionObservabilityResponse,
)
from app.services.audit import record_audit_event
from app.services.authorization import TenantPrincipal, require_permission
from app.services.ml_registry_service import verify_registry_artifact_integrity

_MAX_WINDOW_DAYS = 366
_MAX_SAMPLE_ROWS = 5_000
_INFERENCE_SUCCESS_ACTIONS = ("ml_inference.executed", "ml_inference.batch_executed")
_INFERENCE_FAIL_ACTION = "ml_inference.unavailable"


def _thresholds_dto(cfg: MonitoringThresholds) -> MonitoringThresholdsResponse:
    return MonitoringThresholdsResponse(
        version=cfg.version,
        source=cfg.source,
        min_drift_samples=cfg.min_drift_samples,
        min_prediction_drift_samples=cfg.min_prediction_drift_samples,
        min_performance_samples=cfg.min_performance_samples,
        psi_warning=cfg.psi_warning,
        psi_critical=cfg.psi_critical,
        ks_warning=cfg.ks_warning,
        ks_critical=cfg.ks_critical,
        categorical_tvd_warning=cfg.categorical_tvd_warning,
        categorical_tvd_critical=cfg.categorical_tvd_critical,
        failure_rate_warning=cfg.failure_rate_warning,
        failure_rate_critical=cfg.failure_rate_critical,
        p95_latency_ms_warning=cfg.p95_latency_ms_warning,
        p95_latency_ms_critical=cfg.p95_latency_ms_critical,
    )


def _resolve_window(
    window_start: datetime | None,
    window_end: datetime | None,
    *,
    default_days: int = 30,
) -> tuple[datetime, datetime]:
    end = window_end.astimezone(UTC) if window_end is not None else datetime.now(UTC)
    if window_end is not None and (window_end.tzinfo is None or window_end.utcoffset() is None):
        raise ValidationAppError(message="window_end must be timezone-aware (UTC).")
    if window_start is not None and (
        window_start.tzinfo is None or window_start.utcoffset() is None
    ):
        raise ValidationAppError(message="window_start must be timezone-aware (UTC).")
    start = (
        window_start.astimezone(UTC)
        if window_start is not None
        else end - timedelta(days=default_days)
    )
    if start > end:
        raise ValidationAppError(message="window_start must be <= window_end.")
    if (end - start) > timedelta(days=_MAX_WINDOW_DAYS):
        raise ValidationAppError(
            message=f"Monitoring window cannot exceed {_MAX_WINDOW_DAYS} days."
        )
    return start, end


def _get_org_model(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_id: uuid.UUID,
) -> MLModel:
    model = session.execute(
        select(MLModel).where(
            MLModel.id == model_id,
            MLModel.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if model is None:
        raise ResourceNotFoundError(message="ML model not found.")
    return model


def _collect_telemetry(
    session: Session,
    *,
    organization_id: uuid.UUID,
    model_id: uuid.UUID,
    model_type: str,
    window_start: datetime,
    window_end: datetime,
) -> dict[str, Any]:
    """Aggregate tenant-scoped inference volume, failure rates, and latency percentiles in SQL."""
    agg_sql = text(
        """
        SELECT
            COUNT(*) FILTER (
                WHERE action IN ('ml_inference.executed', 'ml_inference.batch_executed')
            )::INT AS ok_cnt,
            COUNT(*) FILTER (
                WHERE action IN ('ml_inference.unavailable', 'ml_inference.failed')
            )::INT AS fail_cnt,
            MAX(created_at) FILTER (
                WHERE action IN ('ml_inference.executed', 'ml_inference.batch_executed')
            ) AS last_ok,
            MAX(created_at) FILTER (
                WHERE action IN ('ml_inference.unavailable', 'ml_inference.failed')
            ) AS last_fail,
            AVG((metadata_json->>'latency_ms')::DOUBLE PRECISION)
                FILTER (WHERE metadata_json ? 'latency_ms') AS avg_ms,
            percentile_cont(0.50) WITHIN GROUP (
                ORDER BY (metadata_json->>'latency_ms')::DOUBLE PRECISION
            ) FILTER (WHERE metadata_json ? 'latency_ms') AS p50_ms,
            percentile_cont(0.95) WITHIN GROUP (
                ORDER BY (metadata_json->>'latency_ms')::DOUBLE PRECISION
            ) FILTER (WHERE metadata_json ? 'latency_ms') AS p95_ms,
            percentile_cont(0.99) WITHIN GROUP (
                ORDER BY (metadata_json->>'latency_ms')::DOUBLE PRECISION
            ) FILTER (WHERE metadata_json ? 'latency_ms') AS p99_ms,
            COUNT(*) FILTER (WHERE metadata_json ? 'latency_ms')::INT AS lat_cnt
        FROM audit_logs
        WHERE organization_id = :org_id
          AND action IN (
              'ml_inference.executed',
              'ml_inference.batch_executed',
              'ml_inference.unavailable',
              'ml_inference.failed'
          )
          AND created_at >= :w_start
          AND created_at <= :w_end
          AND (
              resource_id = :model_id
              OR (resource_id IS NULL AND metadata_json->>'model_type' = :model_type)
          )
        """
    )
    row = (
        session.execute(
            agg_sql,
            {
                "org_id": organization_id,
                "model_id": model_id,
                "model_type": model_type,
                "w_start": window_start,
                "w_end": window_end,
            },
        )
        .mappings()
        .one()
    )

    err_rows = session.execute(
        text(
            """
            SELECT COALESCE(metadata_json->>'status', 'UNKNOWN') AS code, COUNT(*)::INT AS cnt
            FROM audit_logs
            WHERE organization_id = :org_id
              AND action IN ('ml_inference.unavailable', 'ml_inference.failed')
              AND created_at >= :w_start
              AND created_at <= :w_end
              AND (
                  resource_id = :model_id
                  OR (resource_id IS NULL AND metadata_json->>'model_type' = :model_type)
              )
            GROUP BY 1
            """
        ),
        {
            "org_id": organization_id,
            "model_id": model_id,
            "model_type": model_type,
            "w_start": window_start,
            "w_end": window_end,
        },
    ).all()

    pred_count = int(
        session.execute(
            select(func.count())
            .select_from(CustomerPrediction)
            .where(
                CustomerPrediction.organization_id == organization_id,
                CustomerPrediction.model_id == model_id,
                CustomerPrediction.predicted_at >= window_start,
                CustomerPrediction.predicted_at <= window_end,
            )
        ).scalar_one()
    )

    ok_cnt = int(row["ok_cnt"])
    fail_cnt = int(row["fail_cnt"])
    total_req = ok_cnt + fail_cnt
    latency = MonitoringLatencySummary(
        avg_ms=round(float(row["avg_ms"]), 2) if row["avg_ms"] is not None else None,
        median_ms=round(float(row["p50_ms"]), 2) if row["p50_ms"] is not None else None,
        p95_ms=round(float(row["p95_ms"]), 2) if row["p95_ms"] is not None else None,
        p99_ms=round(float(row["p99_ms"]), 2) if row["p99_ms"] is not None else None,
        sample_count=int(row["lat_cnt"]),
    )
    return {
        "request_count": total_req,
        "success_count": ok_cnt,
        "failure_count": fail_cnt,
        "failure_rate": round(fail_cnt / total_req, 6) if total_req > 0 else None,
        "success_rate": round(ok_cnt / total_req, 6) if total_req > 0 else None,
        "last_success_at": row["last_ok"],
        "last_failure_at": row["last_fail"],
        "error_categories": {str(c): int(n) for c, n in err_rows},
        "latency": latency,
        "prediction_count": pred_count,
    }


def _evaluate_artifact_status(
    model: MLModel,
    *,
    settings: Settings,
    verify_checksum: bool,
) -> str:
    if (
        not model.artifact_key
        or not model.artifact_checksum_sha256
        or model.artifact_size_bytes is None
    ):
        return "MISSING_METADATA"
    if not verify_checksum:
        return "METADATA_COMPLETE_UNVERIFIED"
    try:
        verify_registry_artifact_integrity(
            Path(settings.ML_ARTIFACTS_DIR),
            organization_id=model.organization_id,
            model=model,
        )
        return "VERIFIED"
    except Exception:
        return "INTEGRITY_FAILED"


def _compute_health_status(
    model: MLModel,
    telemetry: dict[str, Any],
    artifact_status: str,
    open_events: int,
    cfg: MonitoringThresholds,
) -> tuple[MonitoringStatus, str | None]:
    if artifact_status == "INTEGRITY_FAILED":
        return MonitoringStatus.CRITICAL, "Artifact integrity check failed."
    if model.status == "failed":
        return MonitoringStatus.ERROR, "Model training lifecycle status is failed."
    if telemetry["request_count"] == 0 and telemetry["prediction_count"] == 0:
        return (
            MonitoringStatus.NOT_MONITORED,
            "No inference requests recorded in the selected monitoring window.",
        )
    fr = telemetry["failure_rate"]
    p95 = telemetry["latency"].p95_ms
    if (fr is not None and fr >= cfg.failure_rate_critical) or (
        p95 is not None and p95 >= cfg.p95_latency_ms_critical
    ):
        return MonitoringStatus.CRITICAL, "Critical failure rate or P95 latency breach."
    if (
        (fr is not None and fr >= cfg.failure_rate_warning)
        or (p95 is not None and p95 >= cfg.p95_latency_ms_warning)
        or open_events > 0
    ):
        return MonitoringStatus.WARNING, "Warning threshold breach or open monitoring event."
    return MonitoringStatus.HEALTHY, None


def get_model_health(
    session: Session,
    *,
    principal: TenantPrincipal,
    settings: Settings,
    model_id: uuid.UUID,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    verify_artifact: bool = False,
) -> ModelHealthResponse:
    """Compute tenant-scoped model health without deserializing any model artifact."""
    require_permission(principal, Permission.ML_READ)
    start, end = _resolve_window(window_start, window_end)
    model = _get_org_model(session, principal=principal, model_id=model_id)
    cfg = MonitoringThresholds()

    tel = _collect_telemetry(
        session,
        organization_id=principal.organization_id,
        model_id=model.id,
        model_type=model.model_type,
        window_start=start,
        window_end=end,
    )
    art_status = _evaluate_artifact_status(
        model, settings=settings, verify_checksum=verify_artifact
    )
    open_events = int(
        session.execute(
            select(func.count())
            .select_from(MLMonitoringEvent)
            .where(
                MLMonitoringEvent.organization_id == principal.organization_id,
                MLMonitoringEvent.model_id == model.id,
                MLMonitoringEvent.resolution_status == "open",
            )
        ).scalar_one()
    )
    health_status, note = _compute_health_status(model, tel, art_status, open_events, cfg)

    return ModelHealthResponse(
        model_id=model.id,
        organization_id=model.organization_id,
        model_type=model.model_type,
        model_version=model.version,
        lifecycle_status=model.status,
        is_active=model.is_active,
        dataset_provenance=model.dataset_provenance,
        health_status=health_status.value,
        artifact_integrity_status=art_status,
        window_start=start,
        window_end=end,
        request_count=tel["request_count"],
        success_count=tel["success_count"],
        failure_count=tel["failure_count"],
        prediction_count=tel["prediction_count"],
        failure_rate=tel["failure_rate"],
        last_success_at=tel["last_success_at"],
        last_failure_at=tel["last_failure_at"],
        error_categories=tel["error_categories"],
        latency=tel["latency"],
        open_event_count=open_events,
        note=note,
    )


def list_monitored_models(
    session: Session,
    *,
    principal: TenantPrincipal,
    settings: Settings,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.ML_READ)
    start, end = _resolve_window(window_start, window_end)
    total = int(
        session.execute(
            select(func.count())
            .select_from(MLModel)
            .where(MLModel.organization_id == principal.organization_id)
        ).scalar_one()
    )
    rows = (
        session.execute(
            select(MLModel)
            .where(MLModel.organization_id == principal.organization_id)
            .order_by(MLModel.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    items = [
        get_model_health(
            session,
            principal=principal,
            settings=settings,
            model_id=m.id,
            window_start=start,
            window_end=end,
            verify_artifact=False,
        )
        for m in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, math.ceil(total / page_size)) if total > 0 else 1,
    }


def _load_prediction_values(
    session: Session,
    *,
    organization_id: uuid.UUID,
    model: MLModel,
    start: datetime,
    end: datetime,
    currency_code: str | None,
) -> list[float]:
    col = (
        CustomerPrediction.prediction_probability
        if model.model_type in {"churn_classification", "purchase_propensity"}
        else CustomerPrediction.prediction_value
    )
    stmt = (
        select(col)
        .where(
            CustomerPrediction.organization_id == organization_id,
            CustomerPrediction.model_id == model.id,
            CustomerPrediction.predicted_at >= start,
            CustomerPrediction.predicted_at <= end,
        )
        .order_by(CustomerPrediction.predicted_at.desc())
        .limit(_MAX_SAMPLE_ROWS)
    )
    if currency_code is not None and model.model_type == "value_regression":
        stmt = stmt.where(CustomerPrediction.currency_code == currency_code)
    return [float(v) for v in session.execute(stmt).scalars().all() if v is not None]


def get_model_prediction_observability(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_id: uuid.UUID,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    reference_start: datetime | None = None,
    reference_end: datetime | None = None,
    currency_code: str | None = None,
) -> PredictionObservabilityResponse:
    require_permission(principal, Permission.ML_READ)
    start, end = _resolve_window(window_start, window_end)
    model = _get_org_model(session, principal=principal, model_id=model_id)
    cfg = MonitoringThresholds()

    tel = _collect_telemetry(
        session,
        organization_id=principal.organization_id,
        model_id=model.id,
        model_type=model.model_type,
        window_start=start,
        window_end=end,
    )
    horizon_rows = session.execute(
        select(
            func.coalesce(CustomerPrediction.prediction_horizon_days, 0),
            func.count(),
        )
        .where(
            CustomerPrediction.organization_id == principal.organization_id,
            CustomerPrediction.model_id == model.id,
            CustomerPrediction.predicted_at >= start,
            CustomerPrediction.predicted_at <= end,
        )
        .group_by(CustomerPrediction.prediction_horizon_days)
    ).all()

    eff_cur = (
        currency_code.strip().upper()
        if currency_code
        else (model.currency_code if model.model_type == "value_regression" else None)
    )
    if model.model_type == "value_regression" and eff_cur != model.currency_code:
        raise ValidationAppError(
            message="currency_code must match CLV model currency_code for monitoring."
        )

    cur_vals = _load_prediction_values(
        session,
        organization_id=principal.organization_id,
        model=model,
        start=start,
        end=end,
        currency_code=eff_cur,
    )
    ref_vals: list[float] = []
    if reference_start is not None and reference_end is not None:
        r_start, r_end = _resolve_window(reference_start, reference_end)
        ref_vals = _load_prediction_values(
            session,
            organization_id=principal.organization_id,
            model=model,
            start=r_start,
            end=r_end,
            currency_code=eff_cur,
        )
    elif isinstance(model.evaluation_metrics_json.get("prediction_baseline_values"), list):
        ref_vals = [
            float(x) for x in model.evaluation_metrics_json["prediction_baseline_values"][:5000]
        ]

    if model.model_type == "value_regression" and eff_cur is None:
        drift_status = MonitoringStatus.INSUFFICIENT_DATA.value
        drift_dict: dict[str, Any] = {"reason": "No ISO currency_code available."}
    else:
        dr = detect_prediction_drift(
            model_type=model.model_type,
            reference_values=ref_vals,
            current_values=cur_vals,
            currency_code=eff_cur,
            thresholds=cfg,
        )
        drift_status = dr.status.value
        drift_dict = {
            "psi": dr.psi,
            "ks_statistic": dr.ks_statistic,
            "invalid_output_count": dr.invalid_output_count,
            "reference_summary": asdict(dr.reference_summary) if dr.reference_summary else None,
            "current_summary": asdict(dr.current_summary) if dr.current_summary else None,
            "note": dr.note,
            "reason": dr.reason,
        }

    return PredictionObservabilityResponse(
        model_id=model.id,
        model_type=model.model_type,
        model_version=model.version,
        window_start=start,
        window_end=end,
        currency_code=eff_cur,
        request_count=tel["request_count"],
        success_count=tel["success_count"],
        failure_count=tel["failure_count"],
        success_rate=tel["success_rate"],
        failure_rate=tel["failure_rate"],
        persisted_prediction_count=tel["prediction_count"],
        horizon_breakdown={str(h): int(c) for h, c in horizon_rows},
        latency=tel["latency"],
        distribution_drift_status=drift_status,
        distribution_drift=drift_dict,
        thresholds=_thresholds_dto(cfg),
    )


def _load_org_commerce(
    session: Session,
    *,
    organization_id: uuid.UUID,
    cutoff_end: datetime,
) -> tuple[list[CustomerRecord], list[OrderRecord], list[TransactionRecord]]:
    db_c = (
        session.execute(
            select(Customer)
            .where(Customer.organization_id == organization_id)
            .limit(_MAX_SAMPLE_ROWS)
        )
        .scalars()
        .all()
    )
    db_o = (
        session.execute(
            select(Order)
            .where(Order.organization_id == organization_id, Order.ordered_at <= cutoff_end)
            .limit(_MAX_SAMPLE_ROWS * 4)
        )
        .scalars()
        .all()
    )
    db_t = (
        session.execute(
            select(Transaction)
            .where(
                Transaction.organization_id == organization_id,
                Transaction.occurred_at <= cutoff_end,
            )
            .limit(_MAX_SAMPLE_ROWS * 4)
        )
        .scalars()
        .all()
    )
    return (
        [
            CustomerRecord(
                customer_id=str(c.id),
                organization_id=str(c.organization_id),
                lifecycle_status=c.lifecycle_status,
                first_seen_at=c.first_seen_at,
                merged_into_customer_id=(
                    str(c.merged_into_customer_id) if c.merged_into_customer_id else None
                ),
            )
            for c in db_c
        ],
        [
            OrderRecord(
                order_id=str(o.id),
                organization_id=str(o.organization_id),
                customer_id=str(o.customer_id),
                source_system_id=str(o.source_system_id),
                external_order_id=o.external_order_id,
                order_status=o.order_status,
                currency_code=o.currency_code,
                total_amount=o.total_amount,
                ordered_at=o.ordered_at,
            )
            for o in db_o
        ],
        [
            TransactionRecord(
                transaction_id=str(t.id),
                organization_id=str(t.organization_id),
                customer_id=str(t.customer_id),
                source_system_id=str(t.source_system_id),
                external_transaction_id=t.external_transaction_id,
                transaction_type=t.transaction_type,
                status=t.status,
                currency_code=t.currency_code,
                amount=t.amount,
                occurred_at=t.occurred_at,
                order_id=str(t.order_id) if t.order_id else None,
            )
            for t in db_t
        ],
    )


def _build_features_at(
    *,
    organization_id: str,
    model_type: str,
    currency_code: str,
    cutoff: datetime,
    lookback_days: int,
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
) -> list[dict[str, Any]]:
    win = TemporalWindow.for_observation(cutoff=cutoff, lookback_days=lookback_days)
    if model_type == ModelType.CHURN_CLASSIFICATION.value:
        ds = build_churn_dataset(
            dataset_id="mon-ch",
            organization_id=organization_id,
            currency_code=currency_code,
            window=win,
            customers=customers,
            orders=orders,
            transactions=transactions,
            provenance=DatasetProvenance.PRODUCTION,
            include_labels=False,
            min_samples=1,
            min_class_count=0,
        ).dataset
    elif model_type == ModelType.PURCHASE_PROPENSITY.value:
        ds = build_propensity_dataset(
            dataset_id="mon-pr",
            organization_id=organization_id,
            currency_code=currency_code,
            window=win,
            customers=customers,
            orders=orders,
            transactions=transactions,
            provenance=DatasetProvenance.PRODUCTION,
            include_labels=False,
            min_samples=1,
            min_class_count=0,
        ).dataset
    else:
        ds = build_clv_dataset(
            dataset_id="mon-clv",
            organization_id=organization_id,
            currency_code=currency_code,
            window=win,
            customers=customers,
            orders=orders,
            transactions=transactions,
            provenance=DatasetProvenance.PRODUCTION,
            include_targets=False,
            min_samples=1,
        ).dataset
    return list(ds.rows)


def get_model_drift(
    session: Session,
    *,
    principal: TenantPrincipal,
    settings: Settings,
    model_id: uuid.UUID,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    reference_start: datetime | None = None,
    reference_end: datetime | None = None,
    currency_code: str | None = None,
) -> ModelDriftResponse:
    """Compare Stage 3 feature distributions strictly against a real reference window/baseline."""
    require_permission(principal, Permission.ML_READ)
    start, end = _resolve_window(window_start, window_end)
    model = _get_org_model(session, principal=principal, model_id=model_id)
    cfg = MonitoringThresholds()

    org_cur = session.execute(
        select(Organization.default_currency).where(Organization.id == principal.organization_id)
    ).scalar_one_or_none()
    eff_cur = (currency_code.strip().upper() if currency_code else model.currency_code) or (
        org_cur or "USD"
    )
    if (
        model.model_type == "value_regression"
        and model.currency_code
        and (eff_cur != model.currency_code)
    ):
        raise ValidationAppError(message="currency_code must match CLV model currency_code.")

    if reference_start is not None and reference_end is not None:
        r_start, r_end = _resolve_window(reference_start, reference_end)
        baseline_source = "explicit_reference_window"
    elif model.training_window_start is not None and model.training_window_end is not None:
        r_start, r_end = model.training_window_start, model.training_window_end
        baseline_source = "model_training_window"
    else:
        return ModelDriftResponse(
            model_id=model.id,
            model_type=model.model_type,
            model_version=model.version,
            overall_status=MonitoringStatus.INSUFFICIENT_DATA.value,
            window_start=start,
            window_end=end,
            currency_code=eff_cur,
            baseline_source=None,
            features=[],
            thresholds=_thresholds_dto(cfg),
            reason="No valid reference window exists (no synthetic baseline fabricated).",
        )

    customers, orders, txs = _load_org_commerce(
        session, organization_id=principal.organization_id, cutoff_end=max(end, r_end)
    )
    lookback = settings.ML_OBSERVATION_WINDOW_DAYS
    ref_rows = _build_features_at(
        organization_id=str(principal.organization_id),
        model_type=model.model_type,
        currency_code=eff_cur,
        cutoff=r_end,
        lookback_days=lookback,
        customers=customers,
        orders=orders,
        transactions=txs,
    )
    cur_rows = _build_features_at(
        organization_id=str(principal.organization_id),
        model_type=model.model_type,
        currency_code=eff_cur,
        cutoff=end,
        lookback_days=lookback,
        customers=customers,
        orders=orders,
        transactions=txs,
    )
    if not ref_rows or not cur_rows:
        return ModelDriftResponse(
            model_id=model.id,
            model_type=model.model_type,
            model_version=model.version,
            overall_status=MonitoringStatus.INSUFFICIENT_DATA.value,
            window_start=start,
            window_end=end,
            reference_window_start=r_start,
            reference_window_end=r_end,
            currency_code=eff_cur,
            baseline_source=baseline_source,
            features=[],
            thresholds=_thresholds_dto(cfg),
            reason="Insufficient feature records in reference or current window.",
        )

    feature_names = sorted(ref_rows[0].keys())
    results: list[dict[str, Any]] = []
    worst = MonitoringStatus.HEALTHY
    rank = {
        "HEALTHY": 0,
        "INSUFFICIENT_DATA": 1,
        "NOT_MONITORED": 1,
        "WARNING": 2,
        "CRITICAL": 3,
        "ERROR": 4,
    }
    for fname in feature_names:
        fr = detect_numeric_feature_drift(
            fname,
            [r.get(fname) for r in ref_rows],
            [r.get(fname) for r in cur_rows],
            thresholds=cfg,
        )
        if rank[fr.status.value] > rank[worst.value]:
            worst = fr.status
        results.append(
            {
                "feature_name": fr.feature_name,
                "feature_type": fr.feature_type,
                "status": fr.status.value,
                "method": fr.method,
                "psi": fr.psi,
                "ks_statistic": fr.ks_statistic,
                "ks_p_value_approx": fr.ks_p_value_approx,
                "zero_variance": fr.zero_variance,
                "threshold_warning": fr.threshold_warning,
                "threshold_critical": fr.threshold_critical,
                "reason": fr.reason,
            }
        )

    return ModelDriftResponse(
        model_id=model.id,
        model_type=model.model_type,
        model_version=model.version,
        overall_status=worst.value,
        window_start=start,
        window_end=end,
        reference_window_start=r_start,
        reference_window_end=r_end,
        currency_code=eff_cur,
        baseline_source=baseline_source,
        features=results,
        thresholds=_thresholds_dto(cfg),
    )


def get_model_performance(
    session: Session,
    *,
    principal: TenantPrincipal,
    settings: Settings,
    model_id: uuid.UUID,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    data_available_through: datetime | None = None,
    currency_code: str | None = None,
) -> ModelPerformanceResponse:
    """Evaluate predictions strictly against matured actual outcomes (never from preds alone)."""
    require_permission(principal, Permission.ML_READ)
    start, end = _resolve_window(window_start, window_end)
    avail = (
        data_available_through.astimezone(UTC)
        if data_available_through is not None
        else datetime.now(UTC)
    )
    model = _get_org_model(session, principal=principal, model_id=model_id)
    cfg = MonitoringThresholds()

    org = session.execute(
        select(Organization).where(Organization.id == principal.organization_id)
    ).scalar_one()
    eff_cur = (currency_code.strip().upper() if currency_code else model.currency_code) or (
        org.default_currency
    )
    if (
        model.model_type == "value_regression"
        and model.currency_code
        and (eff_cur != model.currency_code)
    ):
        raise ValidationAppError(message="currency_code must match CLV model currency_code.")

    pred_stmt = (
        select(CustomerPrediction)
        .where(
            CustomerPrediction.organization_id == principal.organization_id,
            CustomerPrediction.model_id == model.id,
            CustomerPrediction.predicted_at >= start,
            CustomerPrediction.predicted_at <= end,
        )
        .order_by(CustomerPrediction.predicted_at.desc())
        .limit(_MAX_SAMPLE_ROWS)
    )
    if model.model_type == "value_regression":
        pred_stmt = pred_stmt.where(CustomerPrediction.currency_code == eff_cur)
    preds = session.execute(pred_stmt).scalars().all()

    customers, orders, txs = _load_org_commerce(
        session, organization_id=principal.organization_id, cutoff_end=avail
    )
    resolution = resolve_canonical_customers(
        customers, organization_id=str(principal.organization_id)
    )
    unresolved_ids = set(resolution.unresolved_merged_ids)

    pred_map: dict[str, float] = {}
    horizon = (
        90
        if model.model_type == "churn_classification"
        else (30 if model.model_type == "purchase_propensity" else 180)
    )
    horizon_locked = False
    for p in preds:
        raw_cid = str(p.customer_id)
        if raw_cid in unresolved_ids:
            continue
        canon_cid = resolution.id_map.get(raw_cid, raw_cid)
        if canon_cid in pred_map:
            # Keep only the most recent prediction per canonical customer (no outcome duplication).
            continue
        if p.prediction_horizon_days is not None:
            if not horizon_locked:
                horizon = p.prediction_horizon_days
                horizon_locked = True
            elif p.prediction_horizon_days != horizon:
                # Avoid mixing distinct prediction horizons inside one evaluation cohort.
                continue
        val = (
            float(p.prediction_probability)
            if p.prediction_probability is not None
            and model.model_type in {"churn_classification", "purchase_propensity"}
            else float(p.prediction_value)
        )
        pred_map[canon_cid] = val

    win = TemporalWindow.for_observation(
        cutoff=end, lookback_days=settings.ML_OBSERVATION_WINDOW_DAYS
    )
    baseline = dict(model.evaluation_metrics_json or {})

    if model.model_type == "churn_classification":
        res = evaluate_churn_monitoring(
            organization_id=str(principal.organization_id),
            currency_code=eff_cur,
            window=win,
            data_available_through=avail,
            churn_inactivity_days=org.churn_inactivity_days,
            predictions_by_customer=pred_map,
            customers=customers,
            orders=orders,
            transactions=txs,
            baseline_metrics=baseline,
            thresholds=cfg,
        )
    elif model.model_type == "purchase_propensity":
        res = evaluate_propensity_monitoring(
            organization_id=str(principal.organization_id),
            currency_code=eff_cur,
            window=win,
            data_available_through=avail,
            horizon_days=horizon,
            predictions_by_customer=pred_map,
            customers=customers,
            orders=orders,
            transactions=txs,
            baseline_metrics=baseline,
            thresholds=cfg,
        )
    else:
        res = evaluate_clv_monitoring(
            organization_id=str(principal.organization_id),
            currency_code=eff_cur,
            window=win,
            data_available_through=avail,
            horizon_days=horizon,
            predictions_by_customer=pred_map,
            customers=customers,
            orders=orders,
            transactions=txs,
            baseline_metrics=baseline,
            thresholds=cfg,
        )

    return ModelPerformanceResponse(
        model_id=model.id,
        model_type=model.model_type,
        model_version=model.version,
        status=res.status.value,
        is_follow_up_complete=res.is_follow_up_complete,
        evaluation_window_start=res.evaluation_window_start,
        evaluation_window_end=res.evaluation_window_end,
        data_available_through=res.data_available_through,
        currency_code=res.currency_code,
        sample_count=res.sample_count,
        excluded_count=res.excluded_count,
        metrics=res.metrics,
        baseline_metrics=res.baseline_metrics,
        degradation_deltas=res.degradation_deltas,
        thresholds=_thresholds_dto(cfg),
        reason=res.reason,
    )


def record_monitoring_event(
    session: Session,
    *,
    organization_id: uuid.UUID,
    model: MLModel,
    event_type: MonitoringEventType,
    severity: MonitoringSeverity,
    summary_message: str,
    measured_value: float | None = None,
    threshold_value: float | None = None,
    threshold_version: str = "v1.0.0",
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> MLMonitoringEvent:
    """Persist a non-PII monitoring event (never mutates/deactivates any model)."""
    ev = MLMonitoringEvent(
        organization_id=organization_id,
        model_id=model.id,
        model_version=model.version,
        event_type=event_type.value,
        severity=severity.value,
        resolution_status="open",
        window_start=window_start,
        window_end=window_end,
        measured_value=measured_value,
        threshold_value=threshold_value,
        threshold_version=threshold_version,
        summary_message=summary_message[:500],
        metadata_json=metadata or {},
        detected_at=datetime.now(UTC),
    )
    session.add(ev)
    session.flush()
    session.refresh(ev)
    return ev


def list_monitoring_events(
    session: Session,
    *,
    principal: TenantPrincipal,
    model_id: uuid.UUID | None = None,
    event_type: str | None = None,
    severity: str | None = None,
    resolution_status: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    require_permission(principal, Permission.ML_READ)
    stmt = select(MLMonitoringEvent).where(
        MLMonitoringEvent.organization_id == principal.organization_id
    )
    count_stmt = (
        select(func.count())
        .select_from(MLMonitoringEvent)
        .where(MLMonitoringEvent.organization_id == principal.organization_id)
    )
    if model_id is not None:
        stmt = stmt.where(MLMonitoringEvent.model_id == model_id)
        count_stmt = count_stmt.where(MLMonitoringEvent.model_id == model_id)
    if event_type:
        stmt = stmt.where(MLMonitoringEvent.event_type == event_type)
        count_stmt = count_stmt.where(MLMonitoringEvent.event_type == event_type)
    if severity:
        stmt = stmt.where(MLMonitoringEvent.severity == severity)
        count_stmt = count_stmt.where(MLMonitoringEvent.severity == severity)
    if resolution_status:
        stmt = stmt.where(MLMonitoringEvent.resolution_status == resolution_status)
        count_stmt = count_stmt.where(MLMonitoringEvent.resolution_status == resolution_status)

    total = int(session.execute(count_stmt).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(MLMonitoringEvent.detected_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return {
        "items": list(rows),
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, math.ceil(total / page_size)) if total > 0 else 1,
    }


def get_monitoring_event(
    session: Session,
    *,
    principal: TenantPrincipal,
    event_id: uuid.UUID,
) -> MLMonitoringEvent:
    require_permission(principal, Permission.ML_READ)
    ev = session.execute(
        select(MLMonitoringEvent).where(
            MLMonitoringEvent.id == event_id,
            MLMonitoringEvent.organization_id == principal.organization_id,
        )
    ).scalar_one_or_none()
    if ev is None:
        raise ResourceNotFoundError(message="Monitoring event not found.")
    return ev


def update_monitoring_event_status(
    session: Session,
    *,
    principal: TenantPrincipal,
    event_id: uuid.UUID,
    target_status: str,
) -> MLMonitoringEvent:
    require_permission(principal, Permission.ML_MANAGE)
    ev = session.execute(
        select(MLMonitoringEvent)
        .where(
            MLMonitoringEvent.id == event_id,
            MLMonitoringEvent.organization_id == principal.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if ev is None:
        raise ResourceNotFoundError(message="Monitoring event not found.")
    if ev.resolution_status == "resolved":
        raise ConflictError(
            message="Monitoring event is already resolved.",
            code="EVENT_ALREADY_RESOLVED",
        )
    ev.resolution_status = target_status
    if target_status == "resolved":
        ev.resolved_at = datetime.now(UTC)

    record_audit_event(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        action=f"ml_monitoring_event.{target_status}",
        resource_type="ml_monitoring_event",
        resource_id=ev.id,
        metadata={"event_type": ev.event_type, "model_id": str(ev.model_id)},
    )
    session.flush()
    session.refresh(ev)
    session.commit()
    return ev

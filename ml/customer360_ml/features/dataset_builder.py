"""Four independent, deterministic feature dataset builders for Phase 7 ML models.

Zero model training, zero DB/SQLAlchemy imports, zero synthetic data fabrication.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from customer360_ml.config import MLPackageDefaults
from customer360_ml.contracts.features import FeatureDatasetContract, FeatureSpec
from customer360_ml.contracts.status import DataReadinessStatus, DatasetProvenance
from customer360_ml.features.customer_features import (
    CustomerRecord,
    OrderRecord,
    TransactionRecord,
    compute_customer_feature_rows,
    reconcile_eligible_orders,
)
from customer360_ml.features.feature_definitions import (
    CHURN_FEATURES,
    CLV_FEATURES,
    FEATURE_DEFINITIONS_VERSION,
    FEATURE_SCHEMA_VERSION,
    PROPENSITY_FEATURES,
    SEGMENTATION_FEATURES,
)
from customer360_ml.features.temporal_features import TemporalWindow
from customer360_ml.features.validation import DatasetValidationReport, validate_feature_dataset

_DEFAULTS = MLPackageDefaults()
_ZERO = Decimal("0.00")
_TWO_DP = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class BuiltFeatureDataset:
    """Validated dataset envelope paired with its explicit quality & readiness report."""

    dataset: FeatureDatasetContract
    validation: DatasetValidationReport


def _project_rows(
    rows: tuple[dict[str, Any], ...],
    specs: tuple[FeatureSpec, ...],
) -> tuple[dict[str, Any], ...]:
    names = tuple(s.name for s in specs)
    return tuple({name: r[name] for name in names} for r in rows)


def _count_other_currency(
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    *,
    organization_id: str,
    currency_code: str,
) -> int:
    other_orders = sum(
        1
        for o in orders
        if o.organization_id == organization_id and o.currency_code != currency_code
    )
    other_tx = sum(
        1
        for t in transactions
        if t.organization_id == organization_id and t.currency_code != currency_code
    )
    return other_orders + other_tx


def _finalize_dataset(
    *,
    dataset_id: str,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    specs: tuple[FeatureSpec, ...],
    customer_ids: tuple[str, ...],
    rows: tuple[dict[str, Any], ...],
    provenance: DatasetProvenance,
    target_values: tuple[float | int | None, ...] | None,
    min_rows: int,
    require_binary_classes: bool,
    min_class_count: int,
    unresolved_merged_count: int,
    mixed_currency_excluded: int,
    extra_metadata: dict[str, Any],
) -> BuiltFeatureDataset:
    projected = _project_rows(rows, specs)
    draft = FeatureDatasetContract(
        dataset_id=dataset_id,
        organization_id=organization_id,
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        features=specs,
        observation_cutoff=window.cutoff,
        observation_window_start=window.observation_start,
        observation_window_end=window.observation_end,
        target_window_start=window.target_start,
        target_window_end=window.target_end,
        currency_code=currency_code,
        customer_ids=customer_ids,
        rows=projected,
        target_values=target_values,
        provenance=provenance,
        readiness_status=DataReadinessStatus.INSUFFICIENT_DATA,
        missing_value_policy="explicit_none_for_missing_zero_for_counts",
        metadata={
            "feature_definitions_version": FEATURE_DEFINITIONS_VERSION,
            "outlier_policy": "iqr_flagged_preserved",
            **extra_metadata,
        },
    )
    report = validate_feature_dataset(
        draft,
        min_rows=min_rows,
        require_binary_classes=require_binary_classes,
        min_class_count=min_class_count,
        unresolved_merged_count=unresolved_merged_count,
        mixed_currency_records_excluded=mixed_currency_excluded,
    )
    final_ds = FeatureDatasetContract(
        dataset_id=draft.dataset_id,
        organization_id=draft.organization_id,
        feature_schema_version=draft.feature_schema_version,
        features=draft.features,
        observation_cutoff=draft.observation_cutoff,
        observation_window_start=draft.observation_window_start,
        observation_window_end=draft.observation_window_end,
        target_window_start=draft.target_window_start,
        target_window_end=draft.target_window_end,
        currency_code=draft.currency_code,
        customer_ids=draft.customer_ids,
        rows=draft.rows,
        target_values=draft.target_values,
        provenance=draft.provenance,
        readiness_status=report.readiness_status,
        missing_value_policy=draft.missing_value_policy,
        metadata=draft.metadata,
    )
    return BuiltFeatureDataset(dataset=final_ds, validation=report)


def build_segmentation_dataset(
    *,
    dataset_id: str,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    provenance: DatasetProvenance,
    min_customers: int = _DEFAULTS.min_segmentation_customers,
) -> BuiltFeatureDataset:
    """Build single-currency RFM + behavioural dataset for K-Means (purchasing customers only)."""
    cids, rows, res = compute_customer_feature_rows(
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        customers=customers,
        orders=orders,
        transactions=transactions,
        purchasing_only=True,
    )
    other_cur = _count_other_currency(
        orders, transactions, organization_id=organization_id, currency_code=currency_code
    )
    return _finalize_dataset(
        dataset_id=dataset_id,
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        specs=SEGMENTATION_FEATURES,
        customer_ids=cids,
        rows=rows,
        provenance=provenance,
        target_values=None,
        min_rows=min_customers,
        require_binary_classes=False,
        min_class_count=0,
        unresolved_merged_count=len(res.unresolved_merged_ids),
        mixed_currency_excluded=other_cur,
        extra_metadata={"model_type": "kmeans_segmentation", "purchasing_only": True},
    )


def build_churn_dataset(
    *,
    dataset_id: str,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    provenance: DatasetProvenance,
    include_labels: bool = True,
    min_samples: int = _DEFAULTS.min_supervised_samples,
    min_class_count: int = _DEFAULTS.min_class_count,
) -> BuiltFeatureDataset:
    """Build point-in-time churn dataset.

    Label definition (`y = 1` churned, `y = 0` retained):
    - Included customers: eligible prior buyers with >= 1 eligible order in observation window.
    - `y = 1` iff zero eligible orders occur in the future target window `(T0, T0 + H]`.
    - `y = 0` iff >= 1 eligible order occurs in `(T0, T0 + H]`.
    """
    cids, rows, res = compute_customer_feature_rows(
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        customers=customers,
        orders=orders,
        transactions=transactions,
        purchasing_only=True,
    )
    targets: tuple[float | int | None, ...] | None = None
    if include_labels:
        if window.target_end is None:
            raise ValueError("build_churn_dataset(include_labels=True) requires target window.")
        future_orders = reconcile_eligible_orders(
            organization_id=organization_id,
            currency_code=currency_code,
            resolution=res,
            orders=orders,
            transactions=transactions,
            as_of=window.target_end,
            strictly_after=window.cutoff,
        )
        buyers_in_horizon = {o.canonical_customer_id for o in future_orders}
        targets = tuple(0 if cid in buyers_in_horizon else 1 for cid in cids)

    other_cur = _count_other_currency(
        orders, transactions, organization_id=organization_id, currency_code=currency_code
    )
    return _finalize_dataset(
        dataset_id=dataset_id,
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        specs=CHURN_FEATURES,
        customer_ids=cids,
        rows=rows,
        provenance=provenance,
        target_values=targets,
        min_rows=min_samples,
        require_binary_classes=include_labels,
        min_class_count=min_class_count,
        unresolved_merged_count=len(res.unresolved_merged_ids),
        mixed_currency_excluded=other_cur,
        extra_metadata={
            "model_type": "churn_classification",
            "label_definition": "1 if zero eligible orders in (T0, T0 + H], else 0",
        },
    )


def build_propensity_dataset(
    *,
    dataset_id: str,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    provenance: DatasetProvenance,
    include_labels: bool = True,
    min_samples: int = _DEFAULTS.min_supervised_samples,
    min_class_count: int = _DEFAULTS.min_class_count,
) -> BuiltFeatureDataset:
    """Build point-in-time purchase propensity dataset (`y = 1` if >= 1 order in `(T0, T0+H]`)."""
    cids, rows, res = compute_customer_feature_rows(
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        customers=customers,
        orders=orders,
        transactions=transactions,
        purchasing_only=False,
    )
    targets: tuple[float | int | None, ...] | None = None
    if include_labels:
        if window.target_end is None:
            raise ValueError(
                "build_propensity_dataset(include_labels=True) requires target window."
            )
        future_orders = reconcile_eligible_orders(
            organization_id=organization_id,
            currency_code=currency_code,
            resolution=res,
            orders=orders,
            transactions=transactions,
            as_of=window.target_end,
            strictly_after=window.cutoff,
        )
        buyers_in_horizon = {o.canonical_customer_id for o in future_orders}
        targets = tuple(1 if cid in buyers_in_horizon else 0 for cid in cids)

    other_cur = _count_other_currency(
        orders, transactions, organization_id=organization_id, currency_code=currency_code
    )
    return _finalize_dataset(
        dataset_id=dataset_id,
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        specs=PROPENSITY_FEATURES,
        customer_ids=cids,
        rows=rows,
        provenance=provenance,
        target_values=targets,
        min_rows=min_samples,
        require_binary_classes=include_labels,
        min_class_count=min_class_count,
        unresolved_merged_count=len(res.unresolved_merged_ids),
        mixed_currency_excluded=other_cur,
        extra_metadata={
            "model_type": "purchase_propensity",
            "label_definition": "1 if >= 1 eligible order in (T0, T0 + H], else 0",
        },
    )


def build_clv_dataset(
    *,
    dataset_id: str,
    organization_id: str,
    currency_code: str,
    window: TemporalWindow,
    customers: list[CustomerRecord],
    orders: list[OrderRecord],
    transactions: list[TransactionRecord],
    provenance: DatasetProvenance,
    include_targets: bool = True,
    min_samples: int = _DEFAULTS.min_supervised_samples,
) -> BuiltFeatureDataset:
    """Build single-currency future CLV regression dataset (separate from Phase 6 Historical CLV).

    Target `y`: net eligible order value strictly inside `(T0, T0 + H]` (`0.00` if no orders).
    """
    cids, rows, res = compute_customer_feature_rows(
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        customers=customers,
        orders=orders,
        transactions=transactions,
        purchasing_only=True,
    )
    targets: tuple[float | int | None, ...] | None = None
    if include_targets:
        if window.target_end is None:
            raise ValueError("build_clv_dataset(include_targets=True) requires target window.")
        future_orders = reconcile_eligible_orders(
            organization_id=organization_id,
            currency_code=currency_code,
            resolution=res,
            orders=orders,
            transactions=transactions,
            as_of=window.target_end,
            strictly_after=window.cutoff,
        )
        spend_by_cust: dict[str, Decimal] = {}
        for o in future_orders:
            spend_by_cust[o.canonical_customer_id] = (
                spend_by_cust.get(o.canonical_customer_id, _ZERO) + o.net_order_value
            )
        targets = tuple(float(spend_by_cust.get(cid, _ZERO).quantize(_TWO_DP)) for cid in cids)

    other_cur = _count_other_currency(
        orders, transactions, organization_id=organization_id, currency_code=currency_code
    )
    return _finalize_dataset(
        dataset_id=dataset_id,
        organization_id=organization_id,
        currency_code=currency_code,
        window=window,
        specs=CLV_FEATURES,
        customer_ids=cids,
        rows=rows,
        provenance=provenance,
        target_values=targets,
        min_rows=min_samples,
        require_binary_classes=False,
        min_class_count=0,
        unresolved_merged_count=len(res.unresolved_merged_ids),
        mixed_currency_excluded=other_cur,
        extra_metadata={
            "model_type": "value_regression",
            "target_definition": (
                f"Net eligible order value in {currency_code} strictly inside (T0, T0 + H]"
            ),
        },
    )

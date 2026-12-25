"""Phase 7 Stage 3 leak-free, single-currency customer feature engineering."""

from customer360_ml.features.customer_features import (
    CanonicalResolutionResult,
    CustomerRecord,
    OrderRecord,
    ReconciledOrder,
    TransactionRecord,
    compute_customer_feature_rows,
    deduplicate_orders,
    deduplicate_transactions,
    reconcile_eligible_orders,
    resolve_canonical_customers,
)
from customer360_ml.features.dataset_builder import (
    BuiltFeatureDataset,
    build_churn_dataset,
    build_clv_dataset,
    build_propensity_dataset,
    build_segmentation_dataset,
)
from customer360_ml.features.feature_definitions import (
    BLOCKED_PHASE_8_FEATURES,
    CHURN_FEATURES,
    CLV_FEATURES,
    FEATURE_DEFINITIONS_VERSION,
    FEATURE_SCHEMA_VERSION,
    PROPENSITY_FEATURES,
    SEGMENTATION_FEATURES,
)
from customer360_ml.features.temporal_features import (
    TemporalWindow,
    build_rolling_cutoffs,
    filter_historical_events,
    filter_observation_events,
    filter_target_events,
    require_utc,
)
from customer360_ml.features.validation import (
    DatasetValidationReport,
    ValidationIssue,
    validate_feature_dataset,
)

__all__ = [
    "BLOCKED_PHASE_8_FEATURES",
    "CHURN_FEATURES",
    "CLV_FEATURES",
    "FEATURE_DEFINITIONS_VERSION",
    "FEATURE_SCHEMA_VERSION",
    "PROPENSITY_FEATURES",
    "SEGMENTATION_FEATURES",
    "BuiltFeatureDataset",
    "CanonicalResolutionResult",
    "CustomerRecord",
    "DatasetValidationReport",
    "OrderRecord",
    "ReconciledOrder",
    "TemporalWindow",
    "TransactionRecord",
    "ValidationIssue",
    "build_churn_dataset",
    "build_clv_dataset",
    "build_propensity_dataset",
    "build_rolling_cutoffs",
    "build_segmentation_dataset",
    "compute_customer_feature_rows",
    "deduplicate_orders",
    "deduplicate_transactions",
    "filter_historical_events",
    "filter_observation_events",
    "filter_target_events",
    "reconcile_eligible_orders",
    "require_utc",
    "resolve_canonical_customers",
    "validate_feature_dataset",
]

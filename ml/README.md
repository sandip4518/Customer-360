# Machine Learning (`ml/`)

**Status:** Phase 7 Stage 3 Complete — Independent package skeleton, pinned dependencies, typed contracts, and leak-free feature engineering verified on `SYNTHETIC_TEST` fixtures. **No model training, predictions, registry persistence, APIs, or trained models exist yet.**  
**Target Stack:** Python 3.12, NumPy `2.5.5`, Pandas `2.3.3`, Scikit-learn `1.10.0`, Joblib `1.6.0` (zero FastAPI/SQLAlchemy/DB dependencies).

## Structure

- `customer360_ml/config.py` — Reproducibility & baseline threshold defaults.
- `customer360_ml/contracts/` — Immutable typed contracts for feature datasets, training configs, evaluation metrics, model metadata, artifact references, predictions, and lifecycle state transitions.
- `customer360_ml/features/` — Versioned `v1.0.0` feature definitions, UTC `TemporalWindow` builders, Phase 6-faithful `Decimal` reconciliation, dataset validation (missing/NaN/Inf/duplicates/IQR outliers/class balance), and 4 model-specific dataset builders.
- `preprocessing/`, `segmentation/`, `churn/`, `propensity/`, `clv/`, `evaluation/`, `training/`, `prediction/`, `artifacts/` — Stage 4–5 placeholders (not yet implemented).
- `customer360_ml/tests/` — Contract (`test_contracts.py`) and feature engineering (`test_features.py`) unit tests.

See [PHASE_7_FEATURE_ENGINEERING.md](../docs/phase-7/PHASE_7_FEATURE_ENGINEERING.md), [PHASE_7_TEMPORAL_VALIDATION.md](../docs/phase-7/PHASE_7_TEMPORAL_VALIDATION.md), [PHASE_7_FEATURE_DICTIONARY.md](../docs/phase-7/PHASE_7_FEATURE_DICTIONARY.md), [PHASE_7_ML_ARCHITECTURE.md](../docs/phase-7/PHASE_7_ML_ARCHITECTURE.md), and [PHASE_7_DATA_CONTRACTS.md](../docs/phase-7/PHASE_7_DATA_CONTRACTS.md).

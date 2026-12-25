# Machine Learning (`ml/`)

**Status:** Phase 7 Stage 2 Complete — Independent package skeleton, pinned dependencies, and typed data contracts verified. **No model training, feature engineering, predictions, or trained models exist yet.**  
**Target Stack:** Python 3.12, NumPy `2.5.5`, Pandas `2.3.3`, Scikit-learn `1.10.0`, Joblib `1.6.0` (zero FastAPI/SQLAlchemy/DB dependencies).

## Structure

- `customer360_ml/config.py` — Reproducibility & baseline threshold defaults.
- `customer360_ml/contracts/` — Immutable typed contracts for feature datasets, training configs, evaluation metrics, model metadata, artifact references, predictions, and lifecycle state transitions.
- `features/`, `preprocessing/`, `segmentation/`, `churn/`, `propensity/`, `clv/`, `evaluation/`, `training/`, `prediction/`, `artifacts/` — Stage 3–5 placeholders (not yet implemented).
- `customer360_ml/tests/test_contracts.py` — Contract, lifecycle, leakage-guard, and package-isolation tests.

See [PHASE_7_ML_ARCHITECTURE.md](../docs/phase-7/PHASE_7_ML_ARCHITECTURE.md), [PHASE_7_DATA_CONTRACTS.md](../docs/phase-7/PHASE_7_DATA_CONTRACTS.md), [PHASE_7_MODEL_LIFECYCLE.md](../docs/phase-7/PHASE_7_MODEL_LIFECYCLE.md), [PHASE_7_DATABASE_DESIGN.md](../docs/phase-7/PHASE_7_DATABASE_DESIGN.md), [PHASE_7_ARTIFACT_STORAGE_DESIGN.md](../docs/phase-7/PHASE_7_ARTIFACT_STORAGE_DESIGN.md), and [PHASE_7_TESTING_DESIGN.md](../docs/phase-7/PHASE_7_TESTING_DESIGN.md).

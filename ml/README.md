# Machine Learning (`ml/`)

**Status:** Phase 7 Stage 5 Complete — Independent ML contracts, leak-free feature engineering, preprocessing pipelines, target contracts, all four model families (K-Means, Churn, Propensity, CLV), evaluation utilities, and safe local `joblib` serialization implemented and verified on `SYNTHETIC_TEST` fixtures. Stage 5 backend persistence and `/api/v1/ml` registry endpoints are integrated via migration `0006_phase7_ml_registry` while keeping `ml/customer360_ml/` completely free of FastAPI/SQLAlchemy/DB dependencies. **No production-trained models, predictions, segments, training orchestration endpoints, or frontend ML screens exist yet.**  
**Target Stack:** Python 3.12, NumPy `2.5.5`, Pandas `2.3.3`, Scikit-learn `1.10.0`, Joblib `1.6.0` (zero FastAPI/SQLAlchemy/DB dependencies).

## Structure

- `customer360_ml/config.py` — Reproducibility & baseline threshold defaults.
- `customer360_ml/contracts/` — Immutable typed contracts for features, training, evaluation, model metadata, artifacts, predictions, and lifecycle state transitions.
- `customer360_ml/features/` — Versioned `v1.0.0` feature definitions, UTC `TemporalWindow`, Phase 6-faithful reconciliation, validation, and 4 dataset builders.
- `customer360_ml/preprocessing/` — Sklearn numeric preprocessor (`SimpleImputer` + optional `StandardScaler`) and finite-array guards.
- `customer360_ml/training/` — Formal label contracts (`targets.py`), temporal splits (`validation.py`), and candidate selection (`trainer.py`).
- `customer360_ml/evaluation/` — Model-specific metrics (`segmentation`, `classification`, `regression`).
- `customer360_ml/segmentation/`, `churn/`, `propensity/`, `clv/` — Four independent model families.
- `customer360_ml/artifacts/` — Safe atomic `joblib` serialization with SHA-256 verification and path-traversal guards.
- `customer360_ml/tests/` — Contract (`test_contracts.py`), feature (`test_features.py`), and model (`test_models.py`) suites.

See [PHASE_7_MODEL_IMPLEMENTATIONS.md](../docs/phase-7/PHASE_7_MODEL_IMPLEMENTATIONS.md), [PHASE_7_TARGET_DEFINITIONS.md](../docs/phase-7/PHASE_7_TARGET_DEFINITIONS.md), [PHASE_7_MODEL_EVALUATION.md](../docs/phase-7/PHASE_7_MODEL_EVALUATION.md), and [PHASE_7_TEMPORAL_MODEL_VALIDATION.md](../docs/phase-7/PHASE_7_TEMPORAL_MODEL_VALIDATION.md).

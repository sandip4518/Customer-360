# Phase 7 — ML Testing Architecture (Stage 2)

**Status:** Test strategy defined; Stage 2 contract tests implemented (`ml/customer360_ml/tests/test_contracts.py`). Zero model training or fake performance results.

## 1. Test Layers & Coverage Targets

| Layer | Location | Focus |
|---|---|---|
| **Package isolation & contracts** *(Stage 2 — done)* | `ml/customer360_ml/tests/test_contracts.py` | Zero backend/DB imports (AST scan); temporal leakage guards; ISO currency enforcement; lifecycle transition matrix; synthetic activation ban; schema version mismatch; path traversal rejection; prediction bounds |
| **Feature engineering** *(Stage 3)* | `ml/customer360_ml/tests/test_features.py` | Missing values, outliers, duplicate customers, currency separation, merged/unresolved canonical IDs, strict `<= T_0` observation cutoff vs `(T_0, T_0 + H]` targets |
| **Model unit tests** *(Stage 4)* | `ml/customer360_ml/tests/test_{segmentation,churn,propensity,clv}.py` | Small datasets, identical feature vectors, cluster count bounds, deterministic seeds, imbalanced/single-class labels, zero-target regression, outlier robustness, probability bounds `[0, 1]` |
| **Persistence & RLS** *(Stage 5–6)* | `backend/tests/integration/test_ml_registry.py` | Migration upgrade/downgrade/re-upgrade, partial unique active index, composite tenant FKs, forced RLS under `customer360_app`, SHA-256 tamper rejection, invalid artifact path rejection |
| **API & RBAC security** *(Stage 7)* | `backend/tests/integration/test_ml_api.py` | Full RBAC matrix (`OWNER`/`ADMIN`/`ANALYST`/`SUPPORT_AGENT`/`VIEWER`), cross-tenant model/prediction isolation, forged `organization_id`, invalid lifecycle activation, synthetic-provenance activation block, audit events |
| **Frontend UI** *(Stage 8)* | `frontend/tests/customerIntelligence.test.tsx` | All 6 readiness/lifecycle UI states (`not_started`, `insufficient_data`, `training`, `trained`, `failed`, `retired`), empty DB states, API errors, permission-gated navigation, prediction explanations, responsive mobile `390px` layout |

## 2. Provenance & Integrity Policy

- All automated tests use **explicitly tagged `DatasetProvenance.SYNTHETIC_TEST`** fixtures.
- Synthetic metrics verify *code correctness and mathematical invariants only* — they must never be presented as production accuracy, AUC, RMSE, or silhouette claims.
- Every test database run executes under isolated `customer360_test` and cleans up via `TRUNCATE ... CASCADE`.

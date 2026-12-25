# Phase 7 — Inference Architecture

```mermaid
flowchart LR
    Client["Authenticated Client"] --> API["FastAPI /api/v1/ml/predictions/*"]
    API --> Auth["JWT + Active Org + RBAC (ml:predict / ml:read)"]
    Auth --> Service["ml_inference_service.py"]
    Service --> Loader["ml_model_loader.py (10 Eligibility Checks + Bounded LRU Cache)"]
    Loader --> Registry["PostgreSQL ml_models (Forced RLS)"]
    Loader --> Artifact["Private ML_ARTIFACTS_DIR (SHA-256 + Size + Symlink Check)"]
    Service --> Adapter["ml_feature_adapter.py (Canonical CTE + SQL <= T0)"]
    Adapter --> ML["ml/customer360_ml/prediction (Stage 3 Features + Stage 4 Predictors)"]
    Service --> Persist["customer_predictions (Append-Only, Idempotent, Forced RLS)"]
```

## Separation of Responsibilities

- **`ml/customer360_ml/` (framework-independent):** Feature generation, temporal cutoff enforcement, schema validation, verified `joblib` Pipeline loading, prediction execution, output validation. Zero FastAPI, SQLAlchemy, or database imports.
- **`backend/app/`:** Authentication, server-derived tenant context, RBAC, forced RLS, registry lookup, artifact metadata verification, bounded LRU cache lifecycle, atomic idempotent persistence, structured logging, audit trail.

## Model Cache Invariants

- Cache key: `(organization_id, model_id, version, artifact_checksum_sha256)`.
- Eligibility rules run against the live `ml_models` row **before** every cache lookup.
- Bounded size (`ML_MODEL_CACHE_MAX_ITEMS=4`) suited to 8 GB RAM / CPU-only hosts.
- Explicit eviction wired into `ml_registry_service.py` on `activate_model` (old active version) and `transition_model_status` / `retire_model`.
- Zero Redis or external cache dependencies.

## Temporal & Identity Safety

- `ml_feature_adapter.py` uses Phase 6 `CANONICAL_CUSTOMER_CTE` (`depth < 10`, cycle-safe) so historical orders/transactions attached to merged stubs resolve to the canonical profile.
- Both SQL (`ordered_at <= observation_cutoff`, `occurred_at <= observation_cutoff`) and `ml/customer360_ml/prediction/inference.py` strictly exclude future events (`> T0`).
- Customers with no eligible purchase history return `INSUFFICIENT_DATA`; missing, archived, unresolved-merged, or cross-tenant IDs return `CUSTOMER_INELIGIBLE`. No fake zero-valued histories are manufactured.

# Phase 7 — Model Registry (Stage 5)

**Status:** Implemented & verified on isolated test DB (`customer360_test`). Production DB (`customer360`) remains at `0` real commerce/model rows.  
**Backend Module:** `backend/app/services/ml_registry_service.py` · **ORM:** `backend/app/models/ml.py` · **Migration:** `0006_phase7_ml_registry`

## 1. Versioning Decision

- Scope: **`UNIQUE (organization_id, model_type, version)`**.
- Currency-specific model variants (e.g., `value_regression` for `USD` vs `INR`) carry distinct version labels (e.g., `v1.0.0-usd`, `v1.0.0-inr`), keeping active-model lookup unambiguous per `(organization_id, model_type)`.
- `ml_models.is_active` is strictly separate from `ml_models.status`. A PostgreSQL partial unique index (`uq_ml_models_active_org_type WHERE is_active = true`) guarantees at most one active model per organization and model type.

## 2. Artifact Reference Security

- Model binaries are **never** stored in PostgreSQL.
- `ml_models` stores only trusted server-side metadata: `artifact_key`, `artifact_checksum_sha256`, `artifact_size_bytes`, `serializer`.
- Public API responses (`MLModelResponse`) expose `has_artifact: bool`, `artifact_checksum_sha256`, `artifact_size_bytes`, and `serializer` — **never** the internal filesystem path or `artifact_key`.
- `verify_registry_artifact_integrity()` checks organization prefix, path containment (`is_relative_to`), symlink rejection, SHA-256 checksum, and exact byte size.
- Local `var/ml_artifacts/` storage remains **single-instance only**; object storage is deferred to Phase 10.

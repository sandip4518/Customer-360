# Phase 7 — Inference Security & Threat Controls

## Production Model Eligibility (Fail-Closed)
Every inference request verifies all 10 invariants on the live `ml_models` row before cache lookup or deserialization:
1. Authenticated organization ownership.
2. Matching `model_type`.
3. `status == 'trained'`.
4. `is_active == TRUE`.
5. `dataset_provenance == 'production'` (`synthetic_test` and `benchmark` models are never loaded).
6. Complete artifact metadata (`artifact_key`, `artifact_checksum_sha256`, `artifact_size_bytes`, `serializer == 'joblib'`).
7. Artifact integrity verification succeeds before `joblib.load`.
8. `feature_schema_version` compatibility (`v1.0.0`).
9. `feature_definitions_version` compatibility (`v1.0.0`) and matching horizon when set.
10. Matching ISO 4217 `currency_code` for `value_regression` (CLV).

## Artifact Deserialization Trust Boundary
- Only server-managed artifacts under `ML_ARTIFACTS_DIR` matching `<org_id>/<model_type>/<model_id>.joblib` are accepted.
- Zero client-supplied file paths and zero uploaded pickle/joblib files are accepted for inference.
- `verify_registry_artifact_integrity` and `load_model_artifact` enforce resolved path containment, symlink rejection, SHA-256 digest verification (read before `stat().st_size`), byte-size check, and `isinstance(obj, sklearn.pipeline.Pipeline)`.

## RBAC & Multi-Tenant Isolation
- `ml:predict` required for `POST /predictions/churn|propensity|clv|batch` (`OWNER`, `ADMIN`, `ANALYST`). `VIEWER` and `SUPPORT_AGENT` receive `403`.
- `ml:read` required for `GET /predictions` and `GET /predictions/{prediction_id}` (`OWNER`, `ADMIN`, `ANALYST`, `VIEWER`). `SUPPORT_AGENT` receives `403`.
- Forced PostgreSQL RLS (`customer360_app`, non-superuser, `NOBYPASSRLS`) isolates `ml_models`, `customer_predictions`, `customers`, `orders`, and `transactions`.
- `customer_predictions` remains append-only (`SELECT, INSERT` only).
- Cross-tenant customer UUIDs passed in inference requests are never queried or leaked and return `CUSTOMER_INELIGIBLE` (`"Customer not found in organization."`).

## Observability & Redaction
- Structured JSON logs record request receipt, eligibility outcomes, artifact verification, feature counts, cache hit/miss, persistence counts, and failures.
- No passwords, JWTs, secrets, full customer PII payloads, raw artifact bytes, or internal filesystem paths are logged or returned in API error envelopes.
- **Compliance note:** This documentation does **not** claim DPDP Act or regulatory compliance; legal review is required before ingesting real personal data.

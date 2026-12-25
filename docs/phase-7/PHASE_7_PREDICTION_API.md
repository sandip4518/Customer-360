# Phase 7 — Prediction & Inference API Reference

All endpoints live under `/api/v1/ml` and derive tenant identity exclusively from the verified JWT `org_id` claim + active membership. Internal `artifact_key` paths and server filesystem roots are never returned.

## Endpoints

| Method | Path | Permission | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/ml/predictions/churn` | `ml:predict` | Single-customer churn probability (`0..1`, default horizon `90d`) |
| `POST` | `/api/v1/ml/predictions/propensity` | `ml:predict` | Single-customer purchase propensity (`0..1`, default horizon `30d`) |
| `POST` | `/api/v1/ml/predictions/clv` | `ml:predict` | Single-customer single-currency future CLV (`>= 0`, default horizon `180d`) |
| `POST` | `/api/v1/ml/predictions/batch` | `ml:predict` | Bounded batch inference (`<= ML_INFERENCE_MAX_BATCH_SIZE`, default `100`) |
| `GET` | `/api/v1/ml/predictions` | `ml:read` | Paginated prediction history (existing Stage 5 endpoint) |
| `GET` | `/api/v1/ml/predictions/{prediction_id}` | `ml:read` | Single tenant-scoped prediction record (`404` if missing/cross-tenant) |

## Request Schemas

### `SingleInferenceRequest` (`extra="forbid"`)
- `customer_id`: UUID (required)
- `observation_cutoff`: timezone-aware UTC datetime (optional; defaults to `now(UTC)`)
- `horizon_days`: integer `1..730` (optional; defaults by model type)
- `currency_code`: 3-letter ISO 4217 uppercase (optional; must match active CLV model currency)
- `model_id`: UUID (optional; still subject to all 10 production eligibility checks)
- `idempotency_key`: string `1..128` (optional; scoped per organization)

### `BatchInferenceRequest` (`extra="forbid"`)
- `model_type`: `churn_classification` | `purchase_propensity` | `value_regression`
- `customer_ids`: non-empty list of UUIDs (deduplicated; rejected with `422` if `> ML_INFERENCE_MAX_BATCH_SIZE`)
- Same optional fields as `SingleInferenceRequest`.

## Response Schema (`InferenceRunResponse`)
- `status`: `OK`, `INSUFFICIENT_DATA`, or `CUSTOMER_INELIGIBLE`
- `model_id`, `model_type`, `model_version`, `feature_schema_version`, `feature_definitions_version`
- `observation_cutoff`, `horizon_days`, `currency_code` (CLV only), `predicted_at`, `cache_hit`
- `requested_count`, `persisted_count`, `replayed_count`, `ineligible_count`
- `outcomes`: array of `{customer_id, status, prediction, replayed, reason}` (no customer silently dropped)

## Error Status Codes

| Code | HTTP | Meaning |
|---|---|---|
| `MODEL_UNAVAILABLE` | `503` | No active production model, inactive/retired/synthetic/benchmark model, or horizon mismatch |
| `FEATURE_SCHEMA_MISMATCH` | `409` | Incompatible `feature_schema_version`, `feature_definitions_version`, or feature column mismatch |
| `IDEMPOTENCY_KEY_CONFLICT` | `409` | Reused `idempotency_key` with materially different request fingerprint |
| `INVALID_CURRENCY` | `422` | Missing or mismatched ISO 4217 currency code |
| `VALIDATION_ERROR` | `422` | Invalid payload, naive timestamp, or batch size exceeding limit |
| `ARTIFACT_INTEGRITY_FAILURE` | `500` | Missing file, symlink, traversal, size mismatch, or SHA-256 mismatch (never deserialized) |

## Idempotency Semantics
- Single-customer stores `idempotency_key` directly; batch derives `f"{base_key}:{customer_id}"` (or hashed suffix if `> 128` chars).
- Canonical `request_fingerprint` (SHA-256 of model type, customer ID, UTC cutoff, horizon, currency, requested `model_id`) stored in `prediction_metadata_json`.
- Concurrent duplicate inserts use SQLAlchemy savepoints (`begin_nested`) catching `IntegrityError`, then re-fetch and verify `request_fingerprint` before returning `replayed=true`.
- Batch persistence commits inside a single database transaction (zero partial batch writes on failure).

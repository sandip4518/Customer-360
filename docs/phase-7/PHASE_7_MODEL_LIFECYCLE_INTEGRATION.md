# Phase 7 — Model Lifecycle Integration (Stage 5)

**Service:** `backend/app/services/ml_registry_service.py`

## 1. Transition Matrix (Mirrors Stage 2 `customer360_ml.contracts.status`)

| Current Status | Allowed Targets |
|---|---|
| `not_started` | `insufficient_data`, `training`, `retired` |
| `insufficient_data` | `insufficient_data`, `training`, `retired` |
| `training` | `trained`, `failed`, `insufficient_data` |
| `trained` | `retired` |
| `failed` | `training`, `retired` |
| `retired` | *(terminal — none)* |

## 2. Atomic Activation Transaction (`activate_model`)

1. Require `Permission.ML_MANAGE`.
2. Acquire transaction-scoped advisory lock `pg_advisory_xact_lock(sha256(org_id:model_type)[:8])` to serialize concurrent promotions even when zero active rows exist.
3. Lock target row `FOR UPDATE`; verify `status == 'trained'` AND `dataset_provenance == 'production'`.
4. Lock and deactivate any existing active row for `(organization_id, model_type)`; log `ml_model.deactivated`; **`session.flush()`** before activating target so `uq_ml_models_active_org_type` stays satisfied atomically.
5. Set `is_active = True`, `activated_at = now()`, log `ml_model.activated`, and commit once. Any failure rolls back cleanly leaving the prior active model active.

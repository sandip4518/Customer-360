# Phase 7 — Model Lifecycle Specification (Stage 2)

**Source of truth:** `ml/customer360_ml/contracts/status.py`

## 1. Approved Statuses & Separate Active Flag

- `status` (`ModelStatus`): `not_started` | `insufficient_data` | `training` | `trained` | `failed` | `retired`
- `is_active` (`bool`): **Strictly separate** from `status`.

Keeping `is_active` separate avoids conflating *training completion* (`trained`) with *production routing* (`is_active = true`).

## 2. Lifecycle Transition Diagram

```mermaid
stateDiagram-v2
    [*] --> not_started
    not_started --> insufficient_data
    not_started --> training
    not_started --> retired
    insufficient_data --> insufficient_data
    insufficient_data --> training
    insufficient_data --> retired
    training --> trained
    training --> failed
    training --> insufficient_data
    failed --> training
    failed --> retired
    trained --> retired
    retired --> [*]
```

## 3. Mandatory Rules & Invalid Transitions

1. **Only `trained` models may become active** (`is_active = true`).
2. **Retired models cannot be active** and cannot transition back to `training` or `trained`.
3. **At most one active model per `(organization_id, model_type)`** — enforced by a PostgreSQL partial unique index in Stage 5 (`WHERE is_active = true`).
4. **Atomic promotion:** Activating a new version must deactivate the previously active version in the same database transaction (and emit an audit log event).
5. **`insufficient_data` is NOT a failure:** It is a valid data-readiness outcome that may transition to `training` once sufficient customer history arrives.
6. **No synthetic activation:** Models trained on `synthetic_test` or `benchmark` provenance datasets are **blocked** from `is_active = true` by both contract validation and backend service logic.
7. **Safe failure diagnostics:** `failed` models store redacted diagnostic metadata (`error_metadata_json`) containing error code, stage, and safe message — never secrets, DSNs, raw customer records, or full stack traces exposed to clients.

### Invalid Transitions (Rejected by `LifecycleTransitionError`)

- `not_started` → `trained` / `failed`
- `insufficient_data` → `trained` / `failed`
- `trained` → `training` / `failed` / `insufficient_data` (retraining always creates a new version row)
- `retired` → any state (terminal)

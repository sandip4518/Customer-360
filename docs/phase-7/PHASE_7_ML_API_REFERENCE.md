# Phase 7 — Minimal Stage 5 ML Registry API Reference

**Prefix:** `/api/v1/ml` · **Auth:** Bearer JWT (`get_active_org_principal`)  
**Scope note:** Stage 5 exposes registry, lifecycle, persistence, and read APIs only. Training orchestration and live inference endpoints are **NOT** implemented yet (Stage 6+).

| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/ml/models` | `ml:read` | Paginated model registry list (filters: `model_type`, `status`, `is_active`) |
| `POST` | `/ml/models` | `ml:train` | Register new model version (`is_active=False` always) |
| `GET` | `/ml/models/active/{model_type}` | `ml:read` | Retrieve active production model metadata (or `null`) |
| `GET` | `/ml/models/{model_id}` | `ml:read` | Retrieve single model metadata (never exposes `artifact_key`) |
| `GET` | `/ml/models/{model_id}/versions` | `ml:read` | List all versions for the model's type within organization |
| `GET` | `/ml/models/{model_id}/evaluation` | `ml:read` | Retrieve persisted evaluation metrics and sample counts |
| `PATCH` | `/ml/models/{model_id}/status` | `ml:train` (`ml:manage` for `retired`) | Apply validated lifecycle transition |
| `POST` | `/ml/models/{model_id}/activate` | `ml:manage` | Atomically promote a `trained` `production` model |
| `POST` | `/ml/models/{model_id}/retire` | `ml:manage` | Retire model and deactivate if active |
| `GET` | `/ml/predictions` | `ml:read` | Paginated append-only prediction history |
| `POST` | `/ml/predictions` | `ml:predict` | Persist supervised predictions (idempotent via `idempotency_key`) |
| `GET` | `/ml/segments` | `ml:read` | Paginated customer segment snapshots |
| `POST` | `/ml/segments/snapshots` | `ml:predict` | Atomically persist segment snapshot & memberships |
| `GET` | `/ml/segments/{segment_id}/members` | `ml:read` | Paginated customer memberships for a segment snapshot |

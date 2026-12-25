# Phase 7 — Monitoring API Reference

All endpoints live under `/api/v1/ml/monitoring`, derive tenant scope exclusively from the verified JWT `org_id` + active membership, validate UTC windows (`window_start <= window_end`, max `366` days), and never expose artifact paths or customer PII.

| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/ml/monitoring/models` | `ml:read` | Paginated model health snapshots |
| `GET` | `/api/v1/ml/monitoring/models/{model_id}/health` | `ml:read` | Health status, telemetry, error categories, optional checksum check (`verify_artifact=false` default; never deserializes) |
| `GET` | `/api/v1/ml/monitoring/models/{model_id}/predictions` | `ml:read` | Volume, success/failure rates, latency (`avg/p50/p95/p99`), horizon breakdown, output drift |
| `GET` | `/api/v1/ml/monitoring/models/{model_id}/drift` | `ml:read` | Feature drift vs explicit reference window or `training_window` (`INSUFFICIENT_DATA` if absent) |
| `GET` | `/api/v1/ml/monitoring/models/{model_id}/performance` | `ml:read` | Outcome-based evaluation strictly on matured actual outcomes |
| `GET` | `/api/v1/ml/monitoring/events` | `ml:read` | Paginated monitoring events filtered by model, type, severity, status |
| `GET` | `/api/v1/ml/monitoring/events/{event_id}` | `ml:read` | Single tenant-scoped monitoring event (`404` if missing/cross-tenant) |
| `PATCH` | `/api/v1/ml/monitoring/events/{event_id}/status` | `ml:manage` | Transition event to `acknowledged` or `resolved` (`409` if already resolved) |

## Key Safety Rules
- Invalid date windows (`start > end`), naive timestamps, or spans `> 366` days return `422`.
- Cross-tenant model IDs or event IDs return `404`.
- `SUPPORT_AGENT` receives `403` on all monitoring routes; `ANALYST`/`VIEWER` receive `403` on event status updates.

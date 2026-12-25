# Phase 7 — Monitoring Architecture

```mermaid
flowchart LR
    Inf["Stage 6 Inference Service"] -->|latency_ms + status| Audit["audit_logs (Forced RLS)"]
    Inf -->|predictions| Preds["customer_predictions (Append-Only, Forced RLS)"]
    API["FastAPI /api/v1/ml/monitoring/*"] --> Auth["JWT + Active Org + RBAC (ml:read / ml:manage)"]
    Auth --> Svc["ml_monitoring_service.py"]
    Svc --> Audit
    Svc --> Preds
    Svc --> Models["ml_models (No Deserialization)"]
    Svc --> Events["ml_monitoring_events (Forced RLS)"]
    Svc --> MLMon["ml/customer360_ml/monitoring (Pure NumPy + Stage 4 Targets)"]
```

## Status Model & Transition Semantics
- `NOT_MONITORED`: Registered/trained model has `0` inference requests and `0` predictions in the selected window (never reported as `HEALTHY`).
- `INSUFFICIENT_DATA`: Below minimum sample threshold (`30` drift / `20` performance), missing reference baseline, or incomplete target follow-up window.
- `HEALTHY`: Active telemetry present, zero critical/warning threshold breaches, zero open events.
- `WARNING`: Warning threshold breach (`failure_rate >= 0.05`, `p95 >= 500 ms`, `PSI >= 0.10`, `KS >= 0.10`, `TVD >= 0.10`, metric drop warning) or open monitoring event.
- `CRITICAL`: Critical threshold breach (`failure_rate >= 0.15`, `p95 >= 2000 ms`, `PSI >= 0.25`, `KS >= 0.20`, `TVD >= 0.20`, critical degradation) or `ARTIFACT_INTEGRITY_FAILURE`.
- `ERROR`: Model training lifecycle status is `failed`.

## Event Lifecycle
`open` → `acknowledged` → `resolved` (or `open` → `resolved`, recording `resolved_at` UTC). Already-resolved events reject further mutations with `409 EVENT_ALREADY_RESOLVED`. Zero raw customer PII is stored in events.

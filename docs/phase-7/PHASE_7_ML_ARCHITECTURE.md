# Phase 7 — ML Architecture (Stage 2)

**Status:** Approved architecture blueprint (Stage 2 — zero models implemented yet)  
**Baseline:** `f417b0f` · **Alembic Head:** `0005_phase6_analytics_indexes`

## 1. Architectural Principle: Framework-Agnostic ML Package

Customer 360 follows a **modular monolith** architecture with an independent, reusable ML package (`ml/customer360_ml/`) — mirroring the existing separation between `backend/` and `data-engine/`. No microservices, Kafka, Redis, Celery, or Kubernetes are introduced.

```text
┌────────────────────────────────────────────────────────────────┐
│                  React Frontend (/intelligence)                │
└───────────────────────────────┬────────────────────────────────┘
                                │ Bearer JWT (server-derived org_id)
┌───────────────────────────────▼────────────────────────────────┐
│          FastAPI Backend (backend/app/ml/ — Stage 6–7)         │
│  • AuthN / AuthZ (ml:read, ml:train, ml:predict, ml:manage)    │
│  • Tenant isolation & PostgreSQL RLS (`customer360_app`)       │
│  • Point-in-time SQL feature extraction (`<= T_0`)             │
│  • Training & inference orchestration                          │
│  • Model registry & append-only prediction persistence         │
│  • Safe local artifact storage (`var/ml_artifacts/`)           │
│  • Audit logging (`audit_logs`)                                │
└───────────────────────────────┬────────────────────────────────┘
                                │ Typed dataclasses (zero ORM/HTTP)
┌───────────────────────────────▼────────────────────────────────┐
│     Independent ML Package (ml/customer360_ml/)                │
│  • config.py          Reproducibility & threshold defaults     │
│  • contracts/         Typed immutable data contracts           │
│  • features/          Stage 3: feature transforms & validation │
│  • preprocessing/     Stage 4: sklearn Pipelines/scalers       │
│  • segmentation/      Stage 4: K-Means                         │
│  • churn/             Stage 4: Churn classifier                │
│  • propensity/        Stage 4: Purchase propensity classifier  │
│  • clv/               Stage 4: Future CLV regressor            │
│  • evaluation/        Stage 4: Model-specific metrics          │
│  • training/          Stage 4: Temporal split & fitting        │
│  • prediction/        Stage 4: Batch scoring                   │
│  • artifacts/         Stage 5: Safe serialize/checksum spec    │
└────────────────────────────────────────────────────────────────┘
```

## 2. Responsibility Boundaries

| Concern | `ml/customer360_ml/` | `backend/` |
|---|---|---|
| FastAPI, HTTP, OpenAPI | **Forbidden** | Owned |
| SQLAlchemy, psycopg, DB sessions | **Forbidden** | Owned |
| Authentication, RBAC, RLS, `organization_id` | **Forbidden** | Owned |
| Audit logging | **Forbidden** | Owned |
| Filesystem artifact persistence | Contract only | Owned (private `var/ml_artifacts/`) |
| Typed data/evaluation/lifecycle contracts | Owned | Consumed |
| Feature transformation, scaling, fitting, scoring | Owned (Stages 3–4) | Orchestrated (Stage 6) |

Automated AST test `test_ml_package_has_no_backend_or_db_imports` enforces that `customer360_ml` never imports `fastapi`, `sqlalchemy`, `psycopg`, `app`, `starlette`, or `uvicorn`.

## 3. Minimal Pinned Dependencies (Python 3.12)

Declared in [ml/pyproject.toml](../../ml/pyproject.toml) (no Python `plotly`; frontend uses zero-dependency SVG/HTML charts):
- `numpy==2.5.5`
- `pandas==2.3.3`
- `scikit-learn==1.10.0`
- `joblib==1.6.0`

Transitive dependencies resolved cleanly in `backend/.venv`: `scipy`, `narwhals`, `threadpoolctl`, `cloudpickle`, `python-dateutil`, `pytz`, `tzdata`.

## 4. Approved RBAC Mapping (To Implement in Stage 7 — NOT Modified Yet)

| Role | `ml:read` | `ml:train` | `ml:predict` | `ml:manage` |
|---|---|---|---|---|
| `OWNER` | Yes | Yes | Yes | Yes |
| `ADMIN` | Yes | Yes | Yes | Yes |
| `ANALYST` | Yes | Yes | Yes | No |
| `SUPPORT_AGENT` | No | No | No | No |
| `VIEWER` | Yes | No | No | No |

Stage 7 will add these four values to `backend/app/core/permissions.py` and seed updated `roles.permissions_json` via a reversible Alembic migration.

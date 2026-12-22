# Phase 1 Setup & Architectural Decisions

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-22

---

## 1. Key Technical Decisions

| Decision | Choice Made | Rationale |
|---|---|---|
| **Python Runtime** | Python `3.12.10` in isolated `backend/.venv` | Explicitly resolved Phase 1 decision; avoids unverified Python 3.14 wheel risks and keeps system Python clean |
| **Package & Tooling Config** | `backend/pyproject.toml` + `backend/requirements.lock` | Single standards-based configuration for runtime deps, dev deps, pytest, coverage, Ruff, and mypy |
| **Dependency Injection / App Factory** | `create_app(settings: Settings \| None = None)` in `app/main.py` | Enables deterministic isolated test instances with zero global state leakage; run locally via `uvicorn app.main:create_app --factory --reload` |
| **Database Driver & ORM** | SQLAlchemy 2.x + `psycopg[binary]` 3.x | Modern async/sync-ready typed driver; avoids deprecated SQLAlchemy 1.x patterns |
| **Database Runtime** | PostgreSQL 17 via Docker Compose (`postgres:17-alpine`) | Reproducible across Windows/Linux without depending on local Windows `postgresql-x64-17` |
| **Local Host Port** | Host port `5433` mapped to container `5432` via local `.env` | Host Windows `postgresql-x64-17` service already listens on port `5432`; mapping to `5433` leaves the user's service completely untouched |
| **Alembic URL Source** | Empty `sqlalchemy.url` in `alembic.ini`; resolved at runtime from `Settings` (or `ALEMBIC_DATABASE_URL`) | Zero hardcoded credentials in version control |
| **Health Endpoints** | `GET /health/live` and `GET /health/ready` at root (outside `/api/v1`) | Aligns with Phase 1 directive and standard container orchestrator probe conventions; documented as refinement over Phase 0's `/health` & `/ready` |
| **Error Envelope** | Canonical Phase 0 `{ "error": { "code", "message", "details", "request_id" } }` | Keeps error responses uniform and hides stack traces, SQL, and DSNs from clients |
| **Logging** | Stdlib `logging` + JSON formatter + `SensitiveDataFilter` + `X-Request-ID` middleware | Zero extra observability dependencies while delivering correlation IDs and credential redaction |
| **Static Type Checking** | `mypy --strict` with `pydantic.mypy` plugin | Enforces end-to-end typing across core config, DB session, middleware, and endpoints |
| **Formatting & Linting** | `ruff check` + `ruff format --check` (`target-version = "py312"`) | Fast, unified lint + format toolchain |

---

## 2. Environment Variable Reference

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `APP_NAME` | No | `Customer 360` | Service title shown in OpenAPI and `/health/live` |
| `APP_ENV` | No | `development` | One of `development`, `test`, `staging`, `production` (controls safety rules & OpenAPI visibility) |
| `DEBUG` | No | `false` | FastAPI debug mode; rejected when `APP_ENV=production` |
| `API_V1_PREFIX` | No | `/api/v1` | Prefix for future versioned business routers (must start with `/`, no trailing `/`) |
| `LOG_LEVEL` | No | `INFO` | Python logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `DATABASE_URL` | **Yes** | *(none)* | PostgreSQL connection URL (`postgresql+psycopg://...`); stored as `SecretStr` |
| `TEST_DATABASE_URL` | Tests only | *(none)* | Dedicated disposable test PostgreSQL URL; integration tests skip if unset |
| `DB_POOL_SIZE` | No | `5` | SQLAlchemy connection pool size (1–50) |
| `DB_MAX_OVERFLOW` | No | `10` | Max overflow connections beyond pool size (0–100) |
| `DB_POOL_TIMEOUT` | No | `30` | Seconds to wait for pooled connection (1–120) |
| `DB_CONNECT_TIMEOUT` | No | `5` | psycopg 3 TCP connect timeout in seconds (1–60) |
| `CORS_ALLOWED_ORIGINS` | No | `["http://localhost:5173"]` | Comma-separated origins or JSON list; `*` rejected when `APP_ENV=production` |

> **Security Note:** Never commit `.env` or real credentials. `docker-compose.yml` uses `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_PORT` from the local `.env` file.

---

## 3. Deferred Responsibilities (Not Implemented in Phase 1)

Per Phase 1 scope rules and `SECURITY.md`, the following remain **explicitly deferred** to their designated future phases:
- **Authentication & Refresh Tokens:** Registration, Argon2id hashing, JWT issuance/rotation/revocation.
- **Authorization & Multi-Tenancy:** Organization membership, RBAC role checks, tenant-scoped business repositories, PostgreSQL Row-Level Security (RLS).
- **Schema & Domain Features:** All 16 MVP Core tables, customer CRUD, ETL/ingestion, identity resolution, analytics, ML, CX, and frontend screens.

---

## 4. Phase 0 Reconciliation Notes

- `docs/api/API_SPECIFICATION.md` and `docs/architecture/SYSTEM_ARCHITECTURE.md` originally referenced `/health` and `/ready`. Phase 1 implements `/health/live` and `/health/ready` as requested without altering Phase 0 documents.
- `docs/project/ROADMAP.md` originally grouped Auth/Orgs/RBAC into Phase 1. Phase 1 strictly implements backend setup & foundation only; Auth/Orgs/RBAC move to the next approved implementation step.

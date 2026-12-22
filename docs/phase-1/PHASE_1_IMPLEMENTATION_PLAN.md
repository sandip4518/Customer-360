# Phase 1 Implementation Plan

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Phase:** Phase 1 — Project Setup and Core Backend Foundation  
**Status:** Completed (Phase 1 verified; stopped prior to Phase 2)  
**Date:** 2026-12-22

---

## 1. Phase 0 Inspection Summary & Scope Reconciliation

All key Phase 0 artifacts in `d:\Customer 360` were inspected prior to implementation:
`README.md`, `PRD.md`, `FUNCTIONAL_REQUIREMENTS.md`, `NON_FUNCTIONAL_REQUIREMENTS.md`, `SYSTEM_ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `ERD.md`, `API_SPECIFICATION.md`, `SECURITY.md`, `DATA_ENGINEERING.md`, `TESTING_STRATEGY.md`, `ROADMAP.md`, `DEVELOPMENT_SETUP.md`, `PHASE_0_VALIDATION_REPORT.md`, `.gitignore`, `.env.example`, `docker-compose.yml`, and `scripts/validate_docs.py`.

### Documented Conflicts / Refinements Between Phase 0 and Phase 1 Directive

| Topic | Phase 0 Baseline | Phase 1 Directive | Resolution for Phase 1 |
|---|---|---|---|
| **Phase 1 Scope (Auth/Orgs)** | `ROADMAP.md` included `FR-001`–`FR-003` and `FR-005`–`FR-007` (Auth, RBAC, Orgs) in Phase 1 | Explicitly **excludes** auth, refresh tokens, RBAC, org membership, tenant repos, and RLS from Phase 1 (deferred to designated later phase) | Follow Phase 1 directive strictly: build core backend foundation only; document deferred auth/RBAC/org modules clearly |
| **Health Endpoint Paths** | `API_SPECIFICATION.md` / `SYSTEM_ARCHITECTURE.md` listed `GET /health` and `GET /ready` outside `/api/v1` | Requires `GET /health/live` and `GET /health/ready` | Implement `/health/live` and `/health/ready` at root (outside `/api/v1`, matching ops/orchestrator convention) and document final paths |
| **Python Version** | `WORKSPACE_INSPECTION.md` noted local Python `3.14.5` with version pin unresolved | Resolved decision: **Python 3.12** in isolated `backend/.venv`; do **not** silently switch to Python 3.14 | Stop and install/request Python 3.12 before creating `backend/.venv` |
| **PostgreSQL Port** | `docker-compose.yml` defaults to host port `5432` | Must use Docker Compose PostgreSQL 17, not local Windows PostgreSQL service (`postgresql-x64-17` currently occupies port `5432`) | Configure local Docker Compose mapping via `POSTGRES_PORT=5433` in local `.env` (never committed) |

---

## 2. Phase 1 Expected Deliverables

1. Isolated **Python 3.12** virtual environment at `backend/.venv` with reproducible `pyproject.toml` and pinned constraints/lock file.
2. Modular FastAPI skeleton under `backend/app/`:
   - `main.py` (app factory, lifespan, middleware, exception handlers, router registration)
   - `api/v1/router.py` and `api/v1/endpoints/health.py` (wait: root health routes `GET /health/live` & `GET /health/ready` mounted explicitly, documented clearly alongside empty versioned `/api/v1` router ready for future endpoints)
   - `core/config.py` (Pydantic Settings v2, strict validation, masked secrets repr)
   - `core/logging.py` (structured JSON/dev logging with correlation ID and secret/PII redaction)
   - `core/exceptions.py` (typed application exceptions + safe consistent JSON error envelope matching Phase 0 `SYSTEM_ARCHITECTURE.md`)
   - `core/middleware.py` (request ID correlation ID + request logging middleware)
   - `db/base.py` (SQLAlchemy 2.x `DeclarativeBase` with naming conventions)
   - `db/session.py` (centralized engine factory, `sessionmaker`, request-scoped dependency with rollback & cleanup)
3. Alembic migration infrastructure (`backend/alembic/`, `backend/alembic.ini`) wired to `app.core.config` and `app.db.base.Base.metadata` — **zero hardcoded credentials**, **zero permanent demo tables**.
4. PostgreSQL 17 via `docker-compose.yml` with persistent named volume, health check, configurable host port (`5433` locally to avoid conflict with Windows service on `5432`), and verified SQLAlchemy + Alembic connectivity.
5. Meaningful unit & integration test suite (`backend/tests/unit/`, `backend/tests/integration/`, `backend/tests/conftest.py`) using Pytest + HTTPX against isolated disposable test DB.
6. Code quality gates passing: `ruff check .`, `ruff format --check .`, `mypy app`, `pytest`, and coverage report.
7. Git initialized in `d:\Customer 360`, `.env` and `backend/.venv` excluded, Phase 0 docs preserved, meaningful commit on passing validation.
8. Updated docs: `README.md`, `backend/README.md`, `docs/phase-1/PHASE_1_SETUP_DECISIONS.md`, `docs/phase-1/PHASE_1_TEST_REPORT.md`.

---

## 3. Relevant Phase 0 Requirements

- **`NFR-005`** (Maintainability): Modular monolith boundaries, type hints, Ruff + mypy checks.
- **`NFR-007`** (Reliability): Atomic session lifecycle, rollback on error, clean connection disposal.
- **`NFR-010`** (Security): Env-driven secrets/config, `.env` gitignored, `.env.example` placeholders only.
- **`NFR-014`** (Data Integrity): SQLAlchemy 2.x naming conventions and PostgreSQL 17 baseline.
- **`NFR-015`** (Observability): Structured logging, `request_id` correlation ID, redacted secrets, health endpoints.
- **`NFR-018`** (Testability): Meaningful unit/integration tests and measured coverage.
- **`NFR-019`** (Portability): Windows 11 PowerShell + Linux/macOS compatible commands and Docker Compose PostgreSQL.

---

## 4. Planned Implementation Steps

1. Confirm/install Python 3.12 and start Docker Desktop engine; configure local non-committed `.env` with `POSTGRES_PORT=5433`.
2. Create `backend/pyproject.toml`, `backend/.env.example`, and Python 3.12 `backend/.venv`; install dependencies and export `backend/requirements.lock` (pinned `pip freeze` or lock file).
3. Implement `app/core/` (`config.py`, `logging.py`, `exceptions.py`, `middleware.py`).
4. Implement `app/db/` (`base.py`, `session.py`) using SQLAlchemy 2.x and `psycopg` 3.
5. Configure Alembic (`alembic.ini`, `alembic/env.py`, `alembic/script.py.mako`, `alembic/versions/`).
6. Implement `app/api/v1/` and `app/main.py` with `GET /health/live` and `GET /health/ready`.
7. Start Docker Compose PostgreSQL 17 (`db` service), verify healthy status, create disposable test database (`customer360_test`), verify Alembic upgrade/downgrade cycle safely using a temporary reversible migration test (cleaned up afterwards).
8. Write and execute unit, integration, migration, and security baseline tests with coverage.
9. Run `ruff check`, `ruff format --check`, and `mypy`.
10. Update docs (`README.md`, `backend/README.md`, `PHASE_1_SETUP_DECISIONS.md`, `PHASE_1_TEST_REPORT.md`), initialize Git, verify `git status` excludes secrets/venv, commit Phase 1, and produce Final Engineering Report.

---

## 5. Planned Files

### Created
- `docs/phase-1/PHASE_1_IMPLEMENTATION_PLAN.md`
- `docs/phase-1/PHASE_1_SETUP_DECISIONS.md`
- `docs/phase-1/PHASE_1_TEST_REPORT.md`
- `backend/pyproject.toml`, `backend/requirements.lock`, `backend/.env.example`, `backend/alembic.ini`
- `backend/app/__init__.py`, `backend/app/main.py`
- `backend/app/api/__init__.py`, `backend/app/api/v1/__init__.py`, `backend/app/api/v1/router.py`, `backend/app/api/v1/endpoints/__init__.py`, `backend/app/api/v1/endpoints/health.py`
- `backend/app/core/__init__.py`, `backend/app/core/config.py`, `backend/app/core/logging.py`, `backend/app/core/exceptions.py`, `backend/app/core/middleware.py`
- `backend/app/db/__init__.py`, `backend/app/db/base.py`, `backend/app/db/session.py`
- `backend/app/models/__init__.py`, `backend/app/schemas/__init__.py`, `backend/app/repositories/__init__.py`, `backend/app/services/__init__.py`
- `backend/alembic/env.py`, `backend/alembic/script.py.mako`, `backend/alembic/versions/.gitkeep`
- `backend/tests/conftest.py`, `backend/tests/unit/*`, `backend/tests/integration/*`
- `backend/scripts/README.md` (notes where Phase 1+ backend scripts live without empty dirs)

### Modified
- `README.md` (preserve Phase 0 content; add Phase 1 status & backend links)
- `backend/README.md` (full developer setup, migration, test, and troubleshooting guide)
- `docker-compose.yml` (only if refinement needed; existing config already meets Phase 1 requirements)
- `.gitignore` (ensure `backend/.venv/` and `backend/.env` are unambiguously covered — already covered by `.venv/` and `.env`)

---

## 6. Testing Approach

- **Unit tests (`backend/tests/unit/`):** Settings validation/overrides/redaction, logging redaction, exception envelope, middleware correlation ID, FastAPI app init & OpenAPI & 404, liveness/readiness with mocked DB failure/success, CORS headers, security checks (no hardcoded secrets, no `.env` tracked, no debug leak in prod mode).
- **Integration tests (`backend/tests/integration/`):** Real PostgreSQL 17 connection via Docker Compose (`customer360_test`), SQLAlchemy session rollback & cleanup, `/health/ready` returning `200` with live DB and `503` when unreachable, Alembic migration inspection + temporary reversible upgrade/downgrade against disposable test DB.

---

## 7. Risks, Blockers & Dependencies

| Item | Status | Mitigation |
|---|---|---|
| **Python 3.12 missing** | **BLOCKER** (only Python 3.14.5 detected) | Install Python 3.12 via `winget` (with user approval) before creating `backend/.venv` |
| **Docker Desktop daemon stopped** | **BLOCKER** (executable installed, pipe not running) | Launch Docker Desktop before PostgreSQL container startup |
| **Port `5432` occupied by Windows `postgresql-x64-17`** | Active conflict if default port used | Use `POSTGRES_PORT=5433` for Docker Compose in local `.env` |
| **PowerShell blocks `npm.ps1`** | Noted environment fact | Use `npm.cmd`; backend scripts invoke `backend\.venv\Scripts\python.exe` directly without altering execution policy |

---

## 8. Explicitly Excluded From Phase 1

- Full 16-table MVP database schema or permanent demo tables.
- Authentication, JWT issuance/refresh revocation, Argon2id user registration, RBAC, organization membership, tenant-scoped business repositories, and PostgreSQL RLS.
- Customer CRUD, ingestion/ETL pipelines, CSV/XLSX processing, identity resolution, analytics, RFM, ML models, support tickets, campaigns, frontend business screens, and cloud deployment.

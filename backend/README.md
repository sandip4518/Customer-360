# Customer 360 Backend (`backend/`)

**Status:** Phase 7 Stage 7 implemented — Core foundation, Auth/Orgs/RBAC/RLS (`customer360_app`), source-system management (`/api/v1/source-systems`), chunked CSV/XLSX ingestion (`/api/v1/ingestion`), identity resolution & customer management (`/api/v1/customers`, `/api/v1/identity-reviews`, `/api/v1/customer-merges`), analytics (`/api/v1/analytics`), ML model registry/predictions/segments persistence (`/api/v1/ml`), prediction & inference APIs (`/api/v1/ml/predictions/*`), and model monitoring/observability APIs (`/api/v1/ml/monitoring/*`, migration `0007_phase7_ml_monitoring`) operational. Training orchestration endpoints and frontend ML screens are **not yet implemented**.

---

## 1. Backend Architecture

Layered modular monolith foundation:
- `app/main.py`: FastAPI application factory (`create_app`), lifespan management (engine startup/disposal), CORS, middleware, exception handlers, router registration.
- `app/api/v1/`: Versioned API router (`router.py`) and root operational health endpoints (`endpoints/health.py`).
- `app/core/`:
  - `config.py`: Pydantic Settings v2 configuration with validation and `SecretStr` redaction.
  - `logging.py`: Structured JSON UTC logging with `request_id` correlation and credential/token scrubbing.
  - `exceptions.py`: Typed `AppError` hierarchy + canonical `{ "error": { "code", "message", "details", "request_id" } }` error envelope.
  - `middleware.py`: `RequestContextMiddleware` attaching safe `X-Request-ID` headers and request timing logs.
- `app/db/`:
  - `base.py`: SQLAlchemy 2.x `DeclarativeBase` with deterministic PostgreSQL constraint naming conventions.
  - `session.py`: Engine factory (`psycopg` 3), `sessionmaker`, request-scoped `get_db` dependency with rollback & cleanup, and `check_database_health`.
- `app/models/`, `app/schemas/`, `app/repositories/`, `app/services/`: Reserved Phase 2+ packages.
- `alembic/`: Migration infrastructure wired to `app.core.config.Settings` and `app.db.base.Base.metadata`.

---

## 2. Python Version

- **Required:** Python **3.12** (`>=3.12,<3.13`), isolated inside `backend/.venv`.
- Verified locally with **Python 3.12.10**. Do not use the global Python 3.14 interpreter for this project.

---

## 3. Environment Creation

### Windows (PowerShell)
```powershell
cd "d:\Customer 360"
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1
```
*(If PowerShell blocks `Activate.ps1`, do **not** change machine-wide execution policy; invoke `backend\.venv\Scripts\python.exe` directly or activate in CMD with `backend\.venv\Scripts\activate.bat`.)*

### Linux / macOS (bash)
```bash
cd /path/to/customer-360
python3.12 -m venv backend/.venv
source backend/.venv/bin/activate
```

---

## 4. Dependency Installation

Dependencies are declared in `pyproject.toml` and pinned in `requirements.lock`.

### Windows (PowerShell)
```powershell
cd "d:\Customer 360\backend"
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

### Linux / macOS (bash)
```bash
cd backend
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

---

## 5. Environment Variable Configuration

Copy the template to `.env` (gitignored — **never commit `.env`**):

### Windows (PowerShell)
```powershell
cd "d:\Customer 360"
Copy-Item .env.example .env
```

### Linux / macOS (bash)
```bash
cp .env.example .env
```

Set a strong local-only `POSTGRES_PASSWORD`, update `DATABASE_URL` and `TEST_DATABASE_URL`, and set `POSTGRES_PORT=5433` if another PostgreSQL service already uses port `5432`. For Phase 7 Stage 5+, configure `ML_ARTIFACTS_DIR` (defaults to `var/ml_artifacts`, gitignored, private server-managed root) for local artifact integrity verification. Full variable reference: [PHASE_1_SETUP_DECISIONS.md](../docs/phase-1/PHASE_1_SETUP_DECISIONS.md).

---

## 6. PostgreSQL Startup (Docker Compose)

From the repository root (`d:\Customer 360`):
```bash
docker compose config --quiet
docker compose up -d --wait db
docker compose ps
```

Create the disposable test database once if it does not exist:
```powershell
# Windows (PowerShell) - uses psycopg inside backend/.venv to avoid shell quoting issues
Get-Content "d:\Customer 360\.env" | ForEach-Object {
    if ($_ -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
        Set-Item -Path "Env:$($Matches[1])" -Value $Matches[2]
    }
}
@'
import os, psycopg
url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
with psycopg.connect(url, autocommit=True) as conn:
    if not conn.execute("SELECT 1 FROM pg_database WHERE datname = 'customer360_test'").fetchone():
        conn.execute("CREATE DATABASE customer360_test")
    print("customer360_test ready")
'@ | "d:\Customer 360\backend\.venv\Scripts\python.exe" -
```

---

## 7. Backend Startup

### Windows (PowerShell)
```powershell
cd "d:\Customer 360\backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000
```

### Linux / macOS (bash)
```bash
cd backend
uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000
```

---

## 8. API Documentation URLs

Enabled when `APP_ENV` is `development`, `test`, or `staging` (automatically disabled in `production` unless `DEBUG=true`):
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

---

## 9. Health Endpoint URLs

Mounted at root (outside `/api/v1`):
- `GET http://127.0.0.1:8000/health/live` — returns `200 {"status": "alive", "service": "Customer 360"}` (no DB dependency).
- `GET http://127.0.0.1:8000/health/ready` — checks PostgreSQL via `SELECT 1`; returns `200 {"status": "ready", "database": "connected"}` or `503` with safe error envelope (no DSN/driver leaks).

---

## 10. Database Migration Commands (Alembic)

From `backend/` (uses `Settings.DATABASE_URL` or optional `ALEMBIC_DATABASE_URL`):
```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic history
# Phase 2+:
# .\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe_change"
# .\.venv\Scripts\python.exe -m alembic upgrade head
# .\.venv\Scripts\python.exe -m alembic downgrade -1
```

Phase 2–7 migrations live in `alembic/versions/` (`0001_phase2_core_schema`, `0002_phase2_rls_and_security`, `0003_phase3_ingestion`, `0004_phase4_identity`, `0005_phase6_analytics_indexes`, `0006_phase7_ml_registry`). Before running `alembic upgrade head`, bootstrap the restricted non-superuser runtime role (`customer360_app`) with `backend/scripts/bootstrap_db_roles.py`. See [PHASE_2_DATABASE_MIGRATIONS.md](../docs/phase-2/PHASE_2_DATABASE_MIGRATIONS.md), [PHASE_3_INGESTION_API.md](../docs/phase-3/PHASE_3_INGESTION_API.md), and [PHASE_7_ML_DATABASE_PERSISTENCE.md](../docs/phase-7/PHASE_7_ML_DATABASE_PERSISTENCE.md).

---

## 11. Running Unit Tests

```powershell
# Windows (PowerShell)
cd "d:\Customer 360\backend"
.\.venv\Scripts\python.exe -m pytest -m unit -v
```

```bash
# Linux / macOS
cd backend
pytest -m unit -v
```

---

## 12. Running Integration Tests & Coverage

Requires Docker PostgreSQL running and `TEST_DATABASE_URL` set in the environment:
```powershell
# Windows (PowerShell)
Get-Content "d:\Customer 360\.env" | ForEach-Object {
    if ($_ -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
        Set-Item -Path "Env:$($Matches[1])" -Value $Matches[2]
    }
}
cd "d:\Customer 360\backend"
.\.venv\Scripts\python.exe -m pytest -v --cov=app --cov-report=term-missing
```

```bash
# Linux / macOS
set -a && source .env && set +a
cd backend
pytest -v --cov=app --cov-report=term-missing
```

---

## 13. Linting, Formatting & Type Checking

```powershell
# Windows (PowerShell)
cd "d:\Customer 360\backend"
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy app
```

```bash
# Linux / macOS
cd backend
ruff check .
ruff format --check .
mypy app
```

---

## 14. Troubleshooting Common Windows Issues

| Issue | Fix |
|---|---|
| `Activate.ps1 cannot be loaded` | Do not modify machine execution policy; run `.\.venv\Scripts\python.exe` directly or use CMD `activate.bat` |
| `npm.ps1 cannot be loaded` | Use `npm.cmd` and `npx.cmd` instead of `npm` / `npx` (for future frontend phases) |
| Port `5432` already in use | Windows `postgresql-x64-17` service occupies `5432`; keep `POSTGRES_PORT=5433` in local `.env` |
| Docker daemon pipe not found | Start Docker Desktop GUI and wait until `docker info` reports a server version |
| PowerShell mangles quotes in inline `python -c` | Use single-quoted PowerShell here-strings (`@' ... '@ | python -`) |

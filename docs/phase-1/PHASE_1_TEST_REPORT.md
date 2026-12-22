# Phase 1 Test & Verification Report

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Validation Date:** 2026-12-22  
**Python Interpreter:** `Python 3.12.10` (`d:\Customer 360\backend\.venv\Scripts\python.exe`)  
**PostgreSQL Container:** `postgres:17-alpine` (`PostgreSQL 17.12`, Docker Compose port `5433->5432`)

---

## 1. Summary Status Table

| Check | Status | Evidence |
|---|---|---|
| Python 3.12 isolated venv | PASS | `py -3.12 --version` → `Python 3.12.10`; `backend/.venv` created and populated via `pip install -e ".[dev]"`. |
| Lock file generated | PASS | `backend/requirements.lock` exported via `pip freeze`. |
| Docker Compose config | PASS | `docker compose config --quiet` exited `0`. |
| PostgreSQL 17 container healthy | PASS | `customer360-postgres` started with `Up ... (healthy)` on `0.0.0.0:5433->5432/tcp`. |
| Disposable test DB connectivity | PASS | Connected via `psycopg` 3 to `PostgreSQL 17.12 on x86_64-pc-linux-musl` (`customer360_test`). |
| Unit tests (`pytest -m unit`) | PASS | `25 passed, 9 deselected, 1 warning in 1.65s` (unit-only coverage: 91%). |
| Full pytest suite (unit + integration + migrations) | PASS | `34 passed, 0 failed, 0 skipped, 1 warning in 3.91s`. |
| Alembic config & history | PASS | `alembic heads`, `alembic current` exited `0` (`Context impl PostgresqlImpl`). |
| Alembic upgrade/downgrade cycle | PASS | Temporary migration `0001_phase1_smoke` upgraded twice (idempotent), verified table & revision, downgraded cleanly, and dropped temp artifacts. |
| Live Uvicorn smoke test | PASS | `/health/live` (`200`), `/health/ready` (`200`), `/openapi.json` (`200`, OpenAPI 3.1.0), `/docs` (`200`). |
| Ruff lint (`ruff check .`) | PASS | `All checks passed!` (exit `0`). |
| Ruff format (`ruff format --check .`) | PASS | `32 files already formatted` (exit `0`). |
| Type checking (`mypy app`) | PASS | `Success: no issues found in 19 source files` (exit `0`). |
| Security baseline tests | PASS | No hardcoded DB passwords in `app/`, empty `sqlalchemy.url` in `alembic.ini`, `.gitignore` protects `.env` & `.venv/`. |
| Phase 0 validation regression | PASS | Verified prior to commit (see Final Engineering Report). |

---

## 2. Coverage Breakdown (Full 34-Test Run)

```text
Name                             Stmts   Miss  Cover   Missing
--------------------------------------------------------------
app\api\v1\endpoints\health.py      23      0   100%
app\api\v1\router.py                 3      0   100%
app\core\config.py                 112     13    88%   21-22, 91, 94, 97, 99, 107, 113, 117, 121, 126, 143, 153
app\core\exceptions.py              50      1    98%   57
app\core\logging.py                 60      4    93%   48, 61-62, 91
app\core\middleware.py              28      0   100%
app\db\base.py                       6      0   100%
app\db\session.py                   30      0   100%
app\main.py                         40      0   100%
--------------------------------------------------------------
TOTAL                              352     18    95%
```

### Explanation of Untested Lines (18 statements)
- `app/core/config.py` (13 lines): Edge-case branches in `redact_database_url` exception handler, empty/non-string `TEST_DATABASE_URL` validator branches, non-string `LOG_LEVEL`, non-list/invalid-JSON `CORS_ALLOWED_ORIGINS` branches, `is_production` property, and `get_settings()` cache wrapper (bypassed during isolated tests).
- `app/core/exceptions.py` (1 line): `ValidationAppError.__init__` (reserved for Phase 2+ domain validation errors; HTTP 422 FastAPI `RequestValidationError` handler is tested).
- `app/core/logging.py` (4 lines): Nested dict/dict-args sanitization branches and `exc_info` stack-trace formatting branch.

---

## 3. Issues Discovered & Fixed During Phase 1

1. **Python 3.12 missing locally** → Installed `Python 3.12.10` via `winget` (user-approved) instead of using Python 3.14.
2. **Docker Desktop daemon stopped** → Launched Docker Desktop via `explorer.exe`; verified Engine `29.9.3`.
3. **Host port `5432` conflict** → Windows `postgresql-x64-17` occupied `5432`; mapped Docker Compose PostgreSQL to `5433` in local `.env`.
4. **Ruff / mypy minor findings** → Removed unused `create_session_factory` import in `tests/conftest.py`, wrapped long line in `tests/unit/test_app.py`, removed unused `# type: ignore[call-arg]` in `app/core/config.py`, formatted 2 files.
5. **`test_alembic_ini_has_no_hardcoded_url` regex bug** → `\s*` matched across newline onto `[loggers]`; tightened to `[ \t]*`.
6. **Alembic `path_separator` deprecation warning** → Added `path_separator = os` in `backend/alembic.ini`.
7. **PowerShell quoting during `customer360_test` creation** → Switched to single-quoted PowerShell here-string piped to `psycopg` in Python; created `customer360_test` cleanly and re-ran all 34 tests.

---

## 4. Known Non-Blocking Warnings

- `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` — emitted by upstream `starlette`/`fastapi` `TestClient` compatibility notice. Does not affect test execution or runtime.

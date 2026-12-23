# Phase 3 Setup & Design Decisions

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-23

---

## 1. Key Decisions

| Decision | Choice | Rationale |
|---|---|---|
| **Reusable Package Boundary** | `data-engine/` (`c360_data_engine`) installed editable into `backend/.venv` | Zero duplication; pure ETL logic stays decoupled from FastAPI, SQLAlchemy, and auth |
| **CSV/XLSX Parsing** | Stdlib `csv` + `openpyxl(read_only=True)` + `defusedxml` | Streaming bounded memory (`6.4–14.6 MB` peak for 1k–25k rows) and safer XML parsing without heavy DataFrame copies |
| **Added Dependencies** | `python-multipart 0.0.37`, `openpyxl 3.1.5`, `defusedxml 0.7.1` | Strictly required for FastAPI uploads, XLSX parsing, and XML expansion protection |
| **Tenant Authority** | JWT `claims.org_id` + `get_active_org_principal` | Never trusts form fields, headers, or CSV `organization_id` columns |
| **Duplicate Strategy** | File checksum + optional `Idempotency-Key` + intra-file & prior-batch `record_hash` | Prevents duplicate loads while leaving cross-source person matching strictly to Phase 4 |
| **Storage Abstraction** | `FileStorage` protocol + `LocalPrivateStorage` (`backend/var/uploads`) | Keeps uploads private outside static roots while staying swap-ready for S3/GCS |
| **Revision ID Length** | `0003_phase3_ingestion` (21 chars) | Fits Alembic's default `alembic_version.version_num VARCHAR(32)` |

---

## 2. Reproducible Commands

### Windows (PowerShell)
```powershell
# Load .env safely into current session
Get-Content "d:\Customer 360\.env" | ForEach-Object {
    if ($_ -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') { Set-Item -Path "Env:$($Matches[1])" -Value $Matches[2] }
}
# Regenerate synthetic fixtures
backend\.venv\Scripts\python.exe data-engine\scripts\generate_fixtures.py
# Run data-engine tests & lint
Set-Location "d:\Customer 360\data-engine"; ..\backend\.venv\Scripts\python.exe -m pytest -v; ..\backend\.venv\Scripts\python.exe -m ruff check .
# Apply migrations & run backend suite
Set-Location "d:\Customer 360\backend"
$env:ALEMBIC_DATABASE_URL = $env:MIGRATION_DATABASE_URL
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m ruff check .; .\.venv\Scripts\python.exe -m ruff format --check .; .\.venv\Scripts\python.exe -m mypy app
.\.venv\Scripts\python.exe -m pytest -v --cov=app --cov-report=term-missing
```

### Linux / macOS (bash)
```bash
set -a && source .env && set +a
backend/.venv/bin/python data-engine/scripts/generate_fixtures.py
(cd data-engine && ../backend/.venv/bin/pytest -v && ../backend/.venv/bin/ruff check .)
(cd backend && ALEMBIC_DATABASE_URL="$MIGRATION_DATABASE_URL" .venv/bin/alembic upgrade head \
  && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy app \
  && .venv/bin/pytest -v --cov=app --cov-report=term-missing)
```

# Development Environment Setup

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.1.0 (Phase 0 Foundation)  
**Supported OS:** Windows 11 (PowerShell / CMD) and Linux (bash)

> **Phase 0 Note:** No backend or frontend application dependencies are installed yet. The instructions below cover Phase 0 validation immediately and document the standard setup workflow for Phase 1+.

---

## 1. Prerequisites

| Tool | Recommended Version | Detected Locally (2026-12-22) | Required For |
|---|---|---|---|
| Git | >= 2.40 | `2.54.0.windows.1` | Version control |
| Python | 3.12+ (verify 3.14 wheels in Phase 1) | `3.14.5` | Phase 0 scripts & Phase 1+ backend/ETL/ML |
| Node.js | >= 20 LTS | `v24.21.0` | Phase 5+ frontend |
| npm | >= 10 | `11.19.0` (`npm.cmd`) | Phase 5+ frontend packages |
| Docker & Compose | Current Docker Desktop / Engine | `29.9.3` / Compose `v5.7.0` | Local PostgreSQL container |
| PostgreSQL CLI (`psql`) | 16 or 17 | `17.10` | Optional direct DB inspection |
| Pytest | >= 8 | `9.2.0` | Phase 0 & Phase 1+ tests |

---

## 2. Phase 0 Quick Validation (Works Right Now)

### Windows (PowerShell)
```powershell
cd "d:\Customer 360"
python scripts\validate_docs.py
pytest tests\test_phase0_foundation.py -v
docker compose config
```

### Windows (CMD)
```cmd
cd /d "d:\Customer 360"
python scripts\validate_docs.py
pytest tests\test_phase0_foundation.py -v
docker compose config
```

### Linux (bash)
```bash
cd /path/to/customer-360
python3 scripts/validate_docs.py
pytest tests/test_phase0_foundation.py -v
docker compose config
```

---

## 3. Environment Variables Setup

1. Copy `.env.example` to `.env` **only when starting local runtime services (Phase 1+)**.
2. Replace placeholder values with strong local-only random values. **Never commit `.env`.**

### Windows (PowerShell)
```powershell
Copy-Item .env.example .env
```

### Linux (bash)
```bash
cp .env.example .env
```

Key variable categories documented in `.env.example`:
- App metadata (`APP_ENV`, `APP_NAME`, `LOG_LEVEL`)
- PostgreSQL connection (`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT`, `DATABASE_URL`, `TEST_DATABASE_URL`)
- Auth/JWT (`JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`)
- CORS & uploads (`CORS_ALLOWED_ORIGINS`, `MAX_UPLOAD_SIZE_MB`)
- Frontend target URL (`VITE_API_BASE_URL`)

---

## 4. Python Virtual Environment Setup *(Phase 1+)*

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```
*(If PowerShell blocks `Activate.ps1`, use CMD: `.venv\Scripts\activate.bat` or run `.\.venv\Scripts\python.exe` directly.)*

### Linux (bash)
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

---

## 5. Node.js Frontend Setup *(Phase 5+)*

On Windows PowerShell systems where script execution policy blocks `npm.ps1`, use `npm.cmd`:
```powershell
npm.cmd --version
# Phase 5+: cd frontend; npm.cmd install; npm.cmd run dev
```

On Linux:
```bash
npm --version
# Phase 5+: cd frontend && npm install && npm run dev
```

---

## 6. Local PostgreSQL via Docker Compose *(Phase 1+)*

Start only the PostgreSQL 17 database container defined in `docker-compose.yml`:
```bash
docker compose up -d db
docker compose ps
docker compose down
```
To verify connectivity once running:
```bash
psql "postgresql://customer360_dev:<password>@localhost:5432/customer360" -c "SELECT version();"
```

---

## 7. Git Initialization *(Optional — Perform When Ready)*

```bash
git init
git status
git add .
git commit -m "chore(phase-0): establish foundation documentation and validation"
```

---

## 8. Common Troubleshooting

| Issue | Likely Cause | Fix |
|---|---|---|
| `npm.ps1 cannot be loaded ... execution policy` (Windows PowerShell) | Host PowerShell policy blocks unsigned `.ps1` wrappers | Use `npm.cmd` and `npx.cmd` instead of `npm` / `npx` |
| `python` resolves to Microsoft Store stub | Windows App Execution Alias | Use `py -3.14` or adjust App Execution Aliases in Windows Settings |
| `docker compose up` fails to connect to daemon | Docker Desktop not started | Start Docker Desktop and wait until engine status is running |
| Port `5432` already in use | Local PostgreSQL service running alongside Docker | Stop local service or change `POSTGRES_PORT` in `.env` (e.g., `5433`) |
| `mmdc` Mermaid validator missing | Optional Node CLI not installed | Phase 0 Python validator checks block presence/structure; install `@mermaid-js/mermaid-cli` only if full SVG render validation is desired |

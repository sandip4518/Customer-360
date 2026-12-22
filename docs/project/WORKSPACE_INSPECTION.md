# Workspace Inspection Summary

**Inspection Date:** 2026-12-22  
**Workspace Path:** `d:\Customer 360`  
**Operating System:** Windows 11 (PowerShell 5.1 shell)  
**Product:** Customer 360 – Unified Customer Intelligence Platform

## 1. Existing Files, Folders, and Git State

| Item | Observed Result |
|---|---|
| Workspace directory contents | Empty (0 files, 0 folders, no hidden files) |
| Git repository (`.git`) | Not initialized |
| Existing documentation | None |
| Existing dependency/config files | None (`pyproject.toml`, `package.json`, `docker-compose.yml`, `.env` not present) |
| Existing project skeleton | None |

> **Note:** No user files existed prior to Phase 0, so nothing required backup or overwrite protection. All files created in Phase 0 are net-new foundation artifacts.

## 2. Installed Toolchain Inventory

Commands were executed directly in the workspace PowerShell environment.

| Tool | Detected | Version / Location | Notes |
|---|---|---|---|
| Git | Yes | `2.54.0.windows.1` | Available on `PATH` |
| Python (`python`) | Yes | `Python 3.14.5` (`C:\Users\Sandip\AppData\Local\Programs\Python\Python314\python.exe`) | 64-bit; `py -V:3.14 *` |
| Python Launcher (`py`) | Yes | `C:\Windows\py.exe` | Defaults to Python 3.14 |
| pip | Yes | `C:\Users\Sandip\AppData\Local\Programs\Python\Python314\Scripts\pip.exe` | Installed |
| Node.js | Yes | `v24.21.0` (`C:\Program Files\nodejs\node.exe`) | Available on `PATH` |
| npm | Yes | `11.19.0` (`npm.cmd`) | `npm.ps1` blocked by PowerShell execution policy (`PSSecurityException`); use `npm.cmd` in PowerShell |
| Docker | Yes | `29.9.3, build 5457199` | Docker Desktop CLI detected (daemon status not started/verified in Phase 0) |
| Docker Compose | Yes | `v5.7.0` | Plugin subcommand `docker compose` available |
| PostgreSQL CLI (`psql`) | Yes | `psql (PostgreSQL) 17.10` | Client binary available; local server instance not probed in Phase 0 |
| Pytest | Yes | `9.2.0` | Available globally |
| Mermaid CLI (`mmdc`) | No | Not found on `PATH` | Full Mermaid rendering validation must be reported as `SKIPPED` unless installed |

## 3. Existing Global Python Packages (Spot Check)

No project virtual environment exists yet. Spot-checking the global Python 3.14 interpreter (without installing anything):

| Package | Present in Global Env | Required for Phase 0 |
|---|---|---|
| `pytest` | Yes | Yes (validation runner) |
| `pyyaml` (`yaml`) | Yes | Optional (YAML validation of `docker-compose.yml`) |
| `pandas` | Yes | No (Phase 3+) |
| `scikit-learn` (`sklearn`) | Yes | No (Phase 7) |
| `fastapi` | No | No (Phase 1) |
| `pydantic` | No | No (Phase 1) |
| `sqlalchemy` | No | No (Phase 1/2) |
| `alembic` | No | No (Phase 2) |

Per Phase 0 rules, **no packages were installed** into global Python or Node environments.

## 4. Assumptions & Unresolved Decisions

### Assumptions
1. Developers may work on **Windows 11 (PowerShell/CMD)** or **Linux/macOS (bash/zsh)**; setup docs cover both.
2. Python 3.12+ is the target baseline for Phase 1 application dependencies. Compatibility of all pinned packages (e.g., `psycopg`, `pydantic-core`, `scikit-learn`) with **Python 3.14** must be verified before Phase 1 locks a Python version.
3. Git initialization (`git init`) is deferred to the repository owner unless explicitly requested, or performed when approving Phase 1.
4. No real customer data, API keys, or cloud credentials are used or stored in Phase 0.

### Unresolved Decisions
1. **Python version pin:** Stay on Python 3.14 vs. pin Python 3.12/3.13 for broad wheel compatibility in Phase 1.
2. **PostgreSQL runtime for local dev:** Local PostgreSQL 17 service vs. Docker Compose PostgreSQL 17 container (compose file is provided for portability).
3. **PowerShell execution policy:** Whether developer workstations allow signed local scripts for `npm.ps1` or standardize on `npm.cmd`.
4. **Repository remote & CI provider:** GitHub repository URL and GitHub Actions activation remain pending owner setup.
5. **Mermaid CLI validator:** Whether to add Node-based `@mermaid-js/mermaid-cli` in CI for automated diagram rendering checks.
6. **Multi-tenant PostgreSQL Row-Level Security (RLS):** Recommended for evaluation and defense-in-depth in Phase 2/9 alongside mandatory application-layer tenant filtering.

# Phase 9 — Stage 3: Dependency & Supply-Chain Security Report

> **Scan Date:** `2026-12-30`  
> **Scope:** `SEC-004`, `SEC-005`, `SEC-017`, plus `backend/requirements.lock` hygiene  
> **Outcome:** **0 known vulnerabilities** in both frontend (`npm.cmd audit`) and Python backend/ML (`pip-audit 2.10.1`).

---

## 1. Frontend Dependency Remediation (`SEC-004`, `SEC-005`)

- **Runtime:** Node `v24.21.0`, React `^19.1.0`, Vite `6.4.6`, TypeScript `~5.8.3`, `@hookform/resolvers` `^5.0.1` (peer supports `zod ^3.25.0 || ^4.0.0`).
- **Pre-remediation (`npm.cmd audit`, `2026-12-30`):** `7` vulnerable packages (`2` moderate, `3` high, `2` critical):

| Package | Scope | Pre-Fix Severity | Advisory ID(s) | Summary |
|---|---|---|---|---|
| `zod <4.6.6` | **Runtime (`dist/`)** | **High** (`SEC-004`) | `GHSA-mrhx-c7xc-m3w5` | Memory exhaustion validating oversized constrained collections |
| `tinypool <=2.1.1` | Dev/CI only (`SEC-005`) | Critical | `GHSA-5gmw-xhrv-c9v3`, `GHSA-85c8-ppgw-ccpr` | Prototype pollution to RCE in worker/`run()` options |
| `vitest 0.0.95–4.1.10` | Dev/CI only (`SEC-005`) | Critical | transitive (`tinypool`, `@vitest/mocker`) | Test runner dependency chain |
| `parse5 7.0.0–8.1.0` | Dev/CI only (`SEC-005`) | High | `GHSA-wp8c-jm64-5g84` | DoS via incorrect low-surrogate pairing |
| `jsdom 20.0.0–27.0.0` | Dev/CI only (`SEC-005`) | High | transitive (`parse5`) | DOM test environment dependency chain |
| `@vitest/mocker <=4.1.11` | Dev/CI only (`SEC-005`) | Moderate | `GHSA-82fw-gwwq-j7x9`, `GHSA-qxg6-89mg-rqv8` | Redirect mock path traversal & code injection |
| `minimatch 11.0.0–11.0.24` | Dev/CI only (new on `2026-12-30`) | Moderate | `GHSA-p9q2-3w37-w9wr` | Superlinear CPU DoS in `mergeRows` (via `@typescript-eslint/typescript-estree`) |

### Targeted Minimal Upgrades Applied
- `zod`: `^3.24.4` → **`4.6.7`** (runtime fix; zero code changes required across all 7 Zod schema files)
- `vitest`: `^3.1.2` → **`5.1.2`** (dev-only; compatible with Vite `6.4.6` & Node `24.21.0`)
- `jsdom`: `^26.1.0` → **`31.3.0`** (dev-only; compatible with Node `24.21.0`)
- `minimatch`: patched via non-breaking `npm.cmd audit fix` (2 packages changed)

*(No blind `npm audit fix --force` was executed; each major upgrade's `peerDependencies` and `engines` were inspected prior to installation.)*

### Post-Remediation Verification
- `npm.cmd audit`: **`found 0 vulnerabilities`** (`exit 0`).
- `tsc -p tsconfig.app.json --noEmit`: **`0 errors`**.
- `npm.cmd run lint` (ESLint): **`0 errors, 0 warnings`**.
- `npm.cmd run test` (Vitest `5.1.2` + `jsdom 31.3.0`): **`10 files passed, 43 tests passed`**.
- `npx.cmd vite build`: **Succeeded** (`index` `389.76 kB` / `121.98 kB` gzip; `schemas` chunk grew `53.36 kB` → `82.29 kB` due to Zod 4; 2 harmless Rollup `@__PURE__` annotation notices inside `node_modules/zod/v4/core`).

*(Supply-chain note: `npm` reported `esbuild@0.25.12` postinstall script not covered by `allowScripts` — existing Vite dependency, unchanged.)*

---

## 2. Python Dependency Verification (`SEC-017`)

- **Scanner:** `pip-audit 2.10.1` installed in an isolated scratch virtualenv (did **not** pollute `backend/.venv`).
- **Live environment scan:** `pip-audit --path backend\.venv\Lib\site-packages --skip-editable` → **`No known vulnerabilities found`** (`exit 0`). Skipped solely the 3 local editable workspace packages (`customer360-backend`, `customer360-data-engine`, `customer360-ml`).
- **Filtered PyPI lockfile scan:** `pip-audit -r requirements_pypi_only.lock --no-deps --disable-pip` → **`No known vulnerabilities found`** (`exit 0`). *(Hash verification with `--require-hashes` is not yet enabled; noted as future hardening.)*
- **Conflict check:** `pip check` → **`No broken requirements found.`**
- **Key audited runtime versions:** `fastapi==0.168.4`, `starlette==1.11.2`, `pydantic==2.14.4`, `pydantic-settings==2.16.4`, `SQLAlchemy==2.0.59`, `alembic==1.20.1`, `psycopg==3.3.10`, `argon2-cffi==25.1.0`, `PyJWT==2.15.1`, `python-multipart==0.0.37`, `openpyxl==3.1.5`, `defusedxml==0.7.1`, `numpy==2.5.5`, `pandas==2.3.3`, `scikit-learn==1.10.0`, `scipy==1.18.1`, `joblib==1.6.0`, `uvicorn==0.58.0`.

---

## 3. Lockfile Hygiene Remediation (`backend/requirements.lock`)

Initial scan against raw `backend/requirements.lock` failed because of two hygiene defects:
1. Stale `-e git+https://github.com/sandip4518/Customer-360.git@4f3c94b...` editable VCS lines pointing to an older commit whose `data-engine/` subdirectory predated `pyproject.toml`.
2. Missing Phase 7 ML pins (`numpy`, `pandas`, `scikit-learn`, `scipy`, `joblib`, `threadpoolctl`, `cloudpickle`, `narwhals`, `python-dateutil`, `pytz`).

**Fix applied:** Regenerated `backend/requirements.lock` cleanly with all **65 exact pinned PyPI packages** installed in `backend/.venv` (including Phase 7 ML dependencies) and clear header instructions to install local editable workspace packages separately via `pip install --no-deps -e ../data-engine -e ../ml -e .`.

### Remaining Supply-Chain Caveats
- No `--require-hashes` SHA-256 wheel pinning in `requirements.lock` yet (consider `pip-compile --generate-hashes` or `uv lock` before commercial CI/CD).
- Automated `pip-audit` and `npm audit` CI gates are not yet wired into GitHub Actions (Phase 10).
- `pip-audit` checks known advisory databases as of `2026-12-30`; ongoing scheduled scans remain necessary.

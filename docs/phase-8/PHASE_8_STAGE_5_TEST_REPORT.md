# Phase 8 Stage 5 — Test & Verification Report

> **Status:** Verification complete — awaiting formal engineering review (NOT yet accepted).  
> **Baseline Commit:** `c02f4f1` (`main`).  
> **Migration:** `0011_phase8_campaigns` (revises `0010_phase8_support_tickets`).  
> **Environment:** Windows 11, Python 3.12.10, PostgreSQL 17 (Docker Compose), Node v24.21.0, headless Chromium (`chromium-1248`).

## 1. Static Checks & Build Results

| Check | Result | Notes |
|---|---|---|
| Ruff format (`app alembic tests`) | PASS | `146 files already formatted` |
| Ruff lint (`app alembic tests`) | PASS | `All checks passed!` |
| Strict `mypy` (`app alembic/versions/0011_phase8_campaigns.py`) | PASS | `Success: no issues found in 104 source files` |
| Frontend `tsc -p tsconfig.app.json --noEmit` | PASS | `0` errors |
| Frontend ESLint (`npm.cmd run lint`) | PASS | `0` errors (`1` pre-existing warning in `src/app/router.tsx:92`) |
| Frontend Vite production build (`npx.cmd vite build`) | PASS | Clean (`CampaignsPage` 6.93 kB, `CampaignDetailPage` 12.65 kB, main bundle 388.37 kB / 121.70 kB gzip) |

## 2. Automated Test Suite Results

| Suite | Result | Notes |
|---|---|---|
| Full backend suite (with repo-root `.env` & PG 17, `--cov=app`) | `139 passed, 2 failed, 8 warnings` (`88%` total coverage across 9,162 stmts) | Both failures were test-fixture-only typos in `test_campaigns_api.py` (expected `200` instead of `201` on merge; `system_type="marketing"` instead of `"other"`; `/ingestion/uploads` instead of `/ingestion/upload`). Zero production code changes were required. |
| Targeted Stage 5 integration suite (`test_campaigns_api.py` after fixture fixes) | **`5 passed, 1 warning`** in `11.29s` | Covers CRUD/lifecycle/optimistic lock, frozen audience surviving segment refresh + merge dedup, events/summary/history 10th source/5-role RBAC, CSV/XLSX `campaign_events` ingestion + cross-batch & within-file `EVENT_ID_CONFLICT` + retry + `SUPPORT_AGENT` `403`, and direct `customer360_app` forced RLS + no `DELETE` on all 3 tables + no `UPDATE` on `campaign_events` + composite tenant FKs. Module coverage: `campaign_event_loader.py` `81%`, `campaign_service.py` `75%`. |
| Migration `0011` round-trip (`test_migrations.py`) | PASS (within full run) | Verified `0010 -> 0011 -> 0010 -> 0011` on throwaway DB preserving Stage 4 `support_tickets` rows, forced RLS on all 3 new tables, and `roles.permissions_json` sync/revert. |
| Backend unit tests (isolated) | `62 passed, 1 failed` (without `.env`) | Single failure was `test_app.py::test_openapi_disabled_in_production` missing `JWT_SECRET_KEY` when `.env` was unloaded; passed in the full `.env`-loaded run above. |
| ML package (`ml/customer360_ml/tests`) | **`30 passed, 5 warnings`** in `11.52s` | Pre-existing `sklearn` `FutureWarning` on LogisticRegression `C`. |
| `data-engine` (`data-engine/tests`) | **`7 passed`** in `0.88s` | Existing `campaign_events` contract reused untouched. |
| Phase 0 foundation (`tests/test_phase0_foundation.py`) | **`9 passed, 1 skipped`** in `30.91s` | `mmdc` not installed on host PATH. |
| Frontend Vitest (`npm.cmd test -- --run`) | **`9 files, 37 tests passed`** in `39.19s` | Includes 3 new tests in `tests/campaignsPages.test.tsx`. |

*(Note: After fixing the test-only fixture typos in `test_campaigns_api.py`, only `test_campaigns_api.py` was re-executed; the other 136 backend tests were not re-run since zero production files changed.)*

## 3. Database Hygiene

| Database | Alembic Head | Tables | Forced RLS Tables | Non-Zero Row Counts |
|---|---|---|---|---|
| `customer360` (dev) | `0011_phase8_campaigns` | `32` | `28` | `{'alembic_version': 1, 'roles': 5}` |
| `customer360_test` (test) | `0011_phase8_campaigns` | `32` | `28` | `{'alembic_version': 1, 'roles': 5}` |

Zero synthetic records exist in `customer360`, and all test/browser fixtures were truncated from `customer360_test`.

## 4. Live Headless Chromium Browser Verification

Executed via `playwright-core` + `chromium-1248` against FastAPI (`uvicorn --factory` on `127.0.0.1:8000` backed by `customer360_test`) and Vite (`http://localhost:5173`):

- `A_empty`: PASS (`1366×768`, `scrollWidth=1366`, `overflow=false`)
- `B_create`: PASS (create draft campaign dialog, segment selection, truthful `No engagement events recorded` state)
- `C_snapshot_and_lifecycle`: PASS (freeze audience snapshot `v1`, `Activate -> Pause -> Resume`)
- `D_detail_desktop`: PASS (`1366×768`, `overflow=false`; live counts, 7-type engagement summary + disclaimer, frozen audience snapshot, recorded events table)
- `E_list_populated`: PASS (`1366×768`, `overflow=false`; search filter `Win-Back`)
- `F_customer_profile`: PASS (`Campaign Activity` tab shows events; `History` tab shows `Campaign CMP-000001: Clicked`)
- `G_mobile_detail`: PASS (`390×844`, `scrollWidth=390`, `overflow=false`; tables scroll cleanly inside `.table-scroll`)
- `H_analyst`: PASS (sees events; no `Pause` or `Freeze snapshot` controls)
- `H_viewer`: PASS (`Restricted` KPI cards; no `Recorded Campaign Events` or `Engagement Summary` sections)
- **Console errors:** `[]` · **Page errors:** `[]` · **Unexpected HTTP `>= 400` responses:** `[]`

Screenshots inspected visually in session scratch storage (`stage5-screenshots/01-campaigns-empty-desktop.png` through `05-campaign-detail-mobile.png`).

## 5. Known Minor Notes / Pre-Existing Observations

- Pre-existing ESLint warning in `frontend/src/app/router.tsx:92` (`react-refresh/only-export-components`).
- Pre-existing `sklearn` `FutureWarning` and `starlette.testclient` `DeprecationWarning` warnings.
- At `390px` mobile width, `.org-pill` truncates long organization names near the right edge and wide tables scroll inside `.table-scroll` wrappers (consistent with earlier Phase 8 screens).
- `campaign_service.py` coverage is `75%` (remaining uncovered branches are mostly secondary optional filter combinations and error guards not exercised by the primary happy/negative paths).
- No `EXPLAIN (ANALYZE, BUFFERS)` benchmark was run in Stage 5 because no performance claims are made and production tables are empty.

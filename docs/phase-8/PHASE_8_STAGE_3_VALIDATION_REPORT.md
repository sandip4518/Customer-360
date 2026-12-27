# Phase 8 Stage 3 — Validation Report

- **Branch:** `main`
- **Accepted Baseline Commit:** `b138f60`
- **Migration Head:** `0009_phase8_interactions`
- **Status:** **IMPLEMENTATION COMPLETE — READY FOR REVIEW.** (Formal acceptance pending review; Stage 4 NOT started.)

## 1. Automated Verification Results

| Check | Command | Exact Result |
|---|---|---|
| Backend Ruff format & lint | `ruff format --check` + `ruff check app tests alembic/versions/0009_phase8_interactions.py` | **PASS** — `All checks passed!` (`EXIT=0`) |
| Backend strict mypy | `mypy app alembic/versions/0009_phase8_interactions.py` | **PASS** — `Success: no issues found in 94 source files` (`EXIT=0`) |
| Full backend pytest + coverage | `pytest --cov=app --cov-report=term-missing -q` | **PASS** — `123 passed, 0 failed, 7 warnings` (`157.78s`, **`89%` total coverage**) |
| Stage 3 integration tests | `pytest tests/integration/test_experience_api.py -v` | **PASS** — `6 passed, 1 warning` (`8.63s`) |
| ML package tests | `pytest ml/customer360_ml/tests -q` | **PASS** — `30 passed, 5 warnings` (`5.84s`) |
| Data-engine tests | `pytest data-engine/tests -q` | **PASS** — `7 passed` (`0.71s`) |
| Phase 0 foundation tests | `pytest tests -q` | **PASS** — `9 passed, 1 skipped` (`5.20s`) |
| Frontend strict TypeScript | `npx.cmd tsc -p tsconfig.app.json --noEmit` | **PASS** — `0` errors (`EXIT=0`) |
| Frontend ESLint | `npm.cmd run lint` | **PASS** — `0` errors (`1` pre-existing warning in `router.tsx:72`) |
| Frontend Vitest | `npm.cmd test -- --run` | **PASS** — `7` test files, `30` tests passed (`10.00s`) |
| Frontend production build | `npx.cmd vite build` | **PASS** — lazy chunks verified (`InteractionsPage` `12.38 kB`, `InteractionDetailPage` `4.90 kB`, `ExperienceDialogs` `9.15 kB`, `experienceShared` `3.24 kB`, `index` `383.86 kB`, `EXIT=0`) |

## 2. Database Migration & Hygiene Verification

- Explicit round-trip test `test_migration_0009_roundtrip_and_role_permissions_sync` verified **`0008_phase8_segments_lifecycle` → `0009_phase8_interactions` → `0008_phase8_segments_lifecycle` → `0009_phase8_interactions`** on a disposable PostgreSQL database, confirming table creation/drop, forced RLS, and `roles.permissions_json` sync/revert without affecting prior Stage 2 tables.
- Full `base -> head -> base -> head` test (`test_fresh_disposable_db_upgrade_downgrade_reupgrade`) passed.
- Direct `customer360_app` verification confirmed forced RLS isolation across organizations and rejection of `DELETE` statements on `interactions`, `followups`, and `customer_feedback`.
- Final DB state (zero fake or leftover test rows):
  - `customer360` (dev): `rev=0009_phase8_interactions`, `tables=27`, `forced_rls=23`, `nonzero={'alembic_version': 1, 'roles': 5}`
  - `customer360_test` (test): `rev=0009_phase8_interactions`, `tables=27`, `forced_rls=23`, `nonzero={'alembic_version': 1, 'roles': 5}`

## 3. Customer History Performance Check (Synthetic Test Fixture Only)

Measured on a disposable **600-event** synthetic fixture (`500` interactions + `50` follow-ups + `50` NPS feedback rows) inside `customer360_test`, cleaned up immediately afterward (`CLEANUP_COUNT=0`):

- **Pagination & result:** `total=600`, `returned=25`, `total_pages=24` (no 100-row cap).
- **SQL query count:** **`5`** total statements (`2` RLS `set_config` calls + `1` canonical lookup + `1` `COUNT(*)` + `1` paginated `LIMIT/OFFSET` query — zero N+1).
- **Python elapsed / peak memory:** `148.98 ms` end-to-end; `194.4 KB` peak traced memory (bounded to page size).
- **`EXPLAIN (ANALYZE, BUFFERS)` — `history_count`:** `Planning Time: 10.178 ms`, `Execution Time: 1.086 ms`, `Buffers: shared hit=31` (total node hits incl. RLS metadata).
- **`EXPLAIN (ANALYZE, BUFFERS)` — `history_page`:** `Sort Method: top-N heapsort Memory: 35kB`, `Planning Time: 2.340 ms`, `Execution Time: 1.868 ms`, `Buffers: shared hit=31`.
- **`EXPLAIN (ANALYZE, BUFFERS)` — direct customer-scoped query:** `Index Scan using idx_interactions_org_cust_time`, `Buffers: shared hit=3`, `Planning Time: 0.561 ms`, `Execution Time: 0.044 ms`.
- **Index note:** On the single-tenant 10-page synthetic fixture, PostgreSQL chose `Seq Scan` for the small 500-row `interactions` and 50-row `followups`/`customer_feedback` tables inside the `UNION ALL` while using `Index Scan` / `Index Only Scan` on `customers`, `orders`, `transactions`, `ingestion_records`, `identity_match_reviews`, and `customer_merge_history`. Larger multi-tenant tables leverage `idx_interactions_org_cust_time` directly (verified at `0.044 ms`).

## 4. Module Coverage Highlights (Stage 3)
- `app/core/permissions.py`: `100%`
- `app/models/experience.py`: `100%`
- `app/api/v1/router.py`: `100%`
- `app/api/v1/endpoints/experience.py`: `96%`
- `app/schemas/experience.py`: `96%`
- `app/services/customer_history_service.py`: `87%`
- `app/services/followup_service.py`: `82%`
- `app/services/interaction_service.py`: `80%`
- `app/services/feedback_service.py`: `66%`
- `app/services/ingestion/interaction_loader.py`: `65%`
- **Known gap:** Remaining uncovered error branches in `feedback_service.py` (optional filter combinations) and `interaction_loader.py` (invalid date/scale edge rows) are low-risk validation branches and candidates for follow-up hardening tests.

## 5. Known Warnings (Pre-existing, Non-blocking)
- `sklearn` `FutureWarning` (`'C'` deprecated in 1.10) in ML and Phase 7 inference tests.
- `starlette.testclient` `StarletteDeprecationWarning` (`httpx2`).
- ESLint `react-refresh/only-export-components` warning in `frontend/src/app/router.tsx:72`.

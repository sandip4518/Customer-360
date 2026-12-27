# Phase 8 Stage 4 — Test & Validation Report

- **Branch:** `main`
- **Accepted Baseline Commit:** `57552f0` (Phase 8 Stage 3 formally accepted)
- **Migration Head:** `0010_phase8_support_tickets`
- **Scope Status:** Implementation complete, awaiting engineering review. (Formal Stage 4 acceptance NOT claimed; Stage 5 NOT started.)

## 1. Automated Verification Summary

| Suite / Check | Exact Result |
|---|---|
| Backend Ruff format & lint | **PASS** — `128 files already formatted`, `All checks passed!` (`EXIT=0`) |
| Backend strict mypy | **PASS** — `Success: no issues found in 99 source files` (+ re-checked `2` edited ORM models after fix, `EXIT=0`) |
| Backend targeted Stage 3 & Stage 4 tests | **PASS** — `13 passed, 1 warning` (`21.91s`) |
| Full backend pytest + coverage | **PASS** — **`131 passed, 0 failed, 7 warnings`** (`196.77s`, **`89%` total coverage**) |
| ML package pytest | **PASS** — `30 passed, 5 warnings` (`6.71s`) |
| Data-engine pytest | **PASS** — `7 passed` (`0.82s`) |
| Phase 0 foundation pytest | **PASS** — `9 passed, 1 skipped` (`4.97s`) |
| Frontend strict TypeScript (`tsc -p tsconfig.app.json --noEmit`) | **PASS** — `0` errors (`EXIT=0`) |
| Frontend ESLint | **PASS** — `0` errors (`1` pre-existing warning in `router.tsx:82`) |
| Frontend Vitest | **PASS** — **`8` test files, `34` tests passed** (`15.10s`) |
| Frontend Vite production build | **PASS** — lazy chunks verified (`SupportTicketsPage` `4.36 kB`, `SupportTicketDetailPage` `13.78 kB`, `CreateTicketDialog` `2.88 kB`, `supportTicketsShared` `1.14 kB`, `index` `386.30 kB`, `EXIT=0`) |

## 2. Defects Found and Fixed During Verification

1. **PostgreSQL `JSONB` `None` vs SQL `NULL` check violation:** Initial `POST /api/v1/support-tickets` returned `500` because SQLAlchemy encoded Python `None` on `previous_value_json` as JSON literal `'null'::jsonb`, violating `ck_support_ticket_events_prev_obj`. Fixed via `JSONB(none_as_null=True)` on `SupportTicketEvent.previous_value_json` and `SupportTicketEvent.new_value_json` in `backend/app/models/support_tickets.py`.
2. **Duplicate ORM column edit on `CustomerFeedback`:** Multi-edit had also added `support_ticket_id` to `CustomerFeedback` in `backend/app/models/experience.py`, causing `UndefinedColumn` on `POST /api/v1/feedback`. Removed cleanly so `support_ticket_id` exists strictly on `Interaction`.
3. **`SUPPORT_TICKETS_IMPORT` over-matching in `ingestion_service.py`:** Multi-edit had added the import check to `cancel_batch` and `_get_batch_or_404`. Narrowed strictly to `upload_and_ingest_file` and `retry_batch` so read-only batch inspection continues working for authorized roles.

## 3. Database Migration, RLS & Immutability Evidence

- Explicit round-trip `test_migration_0010_roundtrip_preserves_stage3_interactions` verified **`0009` → `0010` → `0009` → `0010`** on a disposable PostgreSQL database, proving pre-existing Stage 3 `interactions` rows survive cleanly with `support_ticket_id = NULL`, RLS is forced on both tables, and `roles.permissions_json` syncs/reverts cleanly.
- Full `base -> head -> base -> head` test (`test_fresh_disposable_db_upgrade_downgrade_reupgrade`) passed.
- Direct `customer360_app` verification (`test_support_tickets_rls_append_only_events_and_composite_fks`):
  - Cross-tenant `SELECT` returns `0` rows on both tables.
  - Cross-tenant `INSERT` fails RLS `WITH CHECK`.
  - `DELETE` on `support_tickets` and `support_ticket_events` is rejected by grants.
  - `UPDATE` on `support_ticket_events` is rejected by grants (append-only enforced at DB level).
  - Composite FKs reject cross-org `support_ticket_events` and invalid `interactions.support_ticket_id`.
- Final DB hygiene (zero fake or leftover test rows):
  - `customer360` (dev): `rev=0010_phase8_support_tickets`, `tables=29`, `forced_rls=25`, `nonzero={'alembic_version': 1, 'roles': 5}`
  - `customer360_test` (test): `rev=0010_phase8_support_tickets`, `tables=29`, `forced_rls=25`, `nonzero={'alembic_version': 1, 'roles': 5}`

## 4. Synthetic Performance Check (`support_tickets`, Cleaned Up)

Measured on an isolated **400-ticket** synthetic fixture (`100` each `open`/`in_progress`/`pending`/`resolved`, all `priority='high'`, `category='technical'`) inside `customer360_test`, truncated immediately afterward (`CLEANUP_TICKETS=0`):

- **`list_status_prio`** (`WHERE org = :oid AND status = 'open' AND priority = 'high' ORDER BY opened_at DESC LIMIT 25`):
  - Plan: `Index Scan using idx_support_tickets_org_status_prio_opened`
  - Buffers: `shared hit=4` · Planning: `0.641 ms` · **Execution: `0.048 ms`**
- **`by_customer`** (`WHERE org = :oid AND customer_id = :cid ORDER BY opened_at DESC LIMIT 25`):
  - Plan: `Index Scan using idx_support_tickets_org_cust_opened`
  - Buffers: `shared hit=3` · Planning: `0.140 ms` · **Execution: `0.061 ms`**

*(Synthetic single-tenant disposable fixture only; not a production performance claim.)*

## 5. Stage 4 Module Coverage

- `app/api/v1/endpoints/support_tickets.py`: `100%`
- `app/models/support_tickets.py`: `100%`
- `app/core/permissions.py`: `100%`
- `app/api/v1/router.py`: `100%`
- `app/services/customer_history_service.py`: `92%`
- `app/schemas/support_tickets.py`: `90%`
- `app/services/support_ticket_service.py`: `89%`
- `app/services/interaction_service.py`: `82%`
- `app/services/ingestion/support_ticket_loader.py`: `68%`

## 6. Known Limitations & Deferred Items

- **Live browser smoke test:** Interactive UI flows, permission gating, empty/error states, and customer tab integration were verified with Vitest + React Testing Library (`8` files, `34` tests) and Vite production build. A live headless Chromium browser pass against a running disposable backend + frontend server was **not** executed in this Stage 4 pass.
- **Uncovered low-risk error branches:** Remaining uncovered lines in `support_ticket_loader.py` (`68%`) are malformed date/enum/unresolved-customer defensive branches.
- **Pre-existing non-blocking warnings:** `sklearn` `FutureWarning` (`C` deprecated in 1.10), `starlette.testclient` deprecation warning (`httpx2`), ESLint `react-refresh/only-export-components` warning (`router.tsx:82`).
- **Deferred scope:** Campaigns and `campaign_events` (Stage 5), automated sentiment NLP, outbound notifications, SLA scheduling, anonymization endpoint (Phase 9), commerce loaders, and production deployment.

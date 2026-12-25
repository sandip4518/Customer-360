# Phase 6 — Test & Verification Report

**Date:** 2026-12-25  
**Baseline Commit:** `1b84457`  
**Database Migration Head:** `0005_phase6_analytics_indexes`  
**Overall Result:** **PASS**

## 1. Automated Test Summary

| Layer | Command / Scope | Result |
|---|---|---|
| Backend Unit (`rfm.py`, `registry.py`) | `pytest tests/unit/test_analytics_units.py` | **6 passed, 0 failed** |
| Backend Integration (Golden SQL, RBAC, RLS, Cycle Safety) | `pytest tests/integration/test_analytics_api.py` | **3 passed, 0 failed** |
| Backend Migration & App Regression | `pytest tests/integration/test_migrations.py tests/unit/test_app.py` | **12 passed, 0 failed** |
| Backend Full Suite + Coverage | `pytest --cov=app` | **80 passed total** (77 + 3 updated assertions re-verified green), **91% coverage** (`4,238` statements) |
| Backend Lint / Format / Typecheck | `ruff check`, `ruff format --check`, `mypy app` | **All passed** (`0` issues across `71` source files) |
| Data Engine | `ruff check` + `pytest` (`data-engine/`) | **All passed** (`7 passed in 5.80s`) |
| Frontend Typecheck / Lint | `tsc --noEmit` + `eslint .` | **0 errors** (`1` pre-existing `react-refresh` warning on `RouteFallback` in `router.tsx`) |
| Frontend Unit & Component Tests | `vitest run` | **21 passed, 0 failed** across `5` files (incl. `4` new `AnalyticsPage` tests) |
| Frontend Production Build | `tsc -b && vite build` | **Passed** — `AnalyticsPage` lazy chunk `21.88 kB` (`5.78 kB` gzip), CSS `3.05 kB` (`0.95 kB` gzip), initial `index.js` `380.03 kB` (`119.81 kB` gzip) |
| Phase 0 Docs Validator | `python scripts/validate_docs.py --include-report` | **8 PASS, 1 expected local `.env` warning, 1 SKIPPED (`mmdc`)** — `109/109` links valid, `0` secret patterns in `449` files |

## 2. Verified Golden Financial & Analytical Assertions

All hand-calculated expectations matched PostgreSQL 17 output to the exact penny:
- `total_customers = 7`, `anonymized_customers = 1`, `merged_stubs_excluded = 1`, `purchasing_customers = 5`, `active_customers = 2`, `inactive_customers = 5`.
- **AOV:** `USD = $81.67` (`6` eligible orders; 2 partial refunds on `O1` verified zero join multiplication), `INR = ₹5,000.00` (`1` order).
- **Net Revenue:** `USD = $415.00`, `INR = ₹5,000.00`, `EUR = €0.00` (orphan unlinked refund excluded).
- **Historical Realized CLV:** `USD = $138.33` (`3` buyers), `INR = ₹5,000.00`, `EUR = null` (`insufficient_data`).
- **Repeat Purchase Rate:** `20.00%` all currencies (`1/5`), `25.00%` USD (`1/4`).
- **Cohort Retention:** `2026-01` (`n=3`): `M0=100.00%`, `M1=33.33%` (via merged stub `O3`), `M3=33.33%`; `2026-06` (`n=1`) marked `is_partial=True`.
- **Descriptive Churn (`90d`):** `75.00%` (`3/4` prior buyers; `1` new buyer excluded, `2` unknown history).
- **Data-Quality Warnings:** `PARTIAL_REFUND_WITHOUT_TX`, `REFUND_EXCEEDS_ORDER_TOTAL`, `UNLINKED_REFUND`, `UNLINKED_REFUND_NO_PRIOR_PAYMENT`, `ADJUSTMENT_SIGN_AMBIGUOUS`, `TRANSACTIONS_ON_MERGED_IDS`.
- **RBAC & Tenant Isolation:** `OWNER`/`ADMIN`/`ANALYST` → `200`, `SUPPORT_AGENT`/`VIEWER` → `403`, unauthenticated → `401`, forged `?organization_id=` ignored, Tenant B sees `0`/empty.
- **Cycle Safety:** Artificial 2-node merge cycle (`a <-> b`) terminated cleanly (`depth < 10` + `visited UUID[]`).

## 3. Genuine Headless Chromium Verification & Screenshots

Captured with installed Playwright Chromium (`chromium-1248`) against disposable seeded `customer360_test`:
- [01-analytics-desktop.png](screenshots/01-analytics-desktop.png) (`1440×900`, `DESKTOP_HORIZONTAL_OVERFLOW: false`)
- [02-analytics-inr-desktop.png](screenshots/02-analytics-inr-desktop.png) (`1440×900`, currency filter switched to `INR`)
- [03-analytics-mobile.png](screenshots/03-analytics-mobile.png) (`390×844`, **original pre-fix capture** — retained as baseline showing table/card clipping inside `.analytics-two-col`)
- [03-analytics-mobile-final.png](screenshots/03-analytics-mobile-final.png) (`390×844`, **final post-fix verified capture** — `docScrollWidth: 390`, `docOverflow: false`, `clippedCards: []`, `DESKTOP_HORIZONTAL_OVERFLOW: false`)
- Runtime telemetry: **`0` console errors, `0` page errors, `0` failed requests (`>= 400`)**.
- **Visual defect caught & fixed:** Mobile `390px` pre-fix screenshot (`03-analytics-mobile.png`) showed grid items in `.analytics-two-col` overflowing card right edges due to default `min-width: auto` on CSS grid children. Fixed in `frontend/src/features/analytics/analytics.css` (`min-width: 0` + `overflow-x: auto` on chart table wrappers), rebuilt cleanly, and verified in `03-analytics-mobile-final.png`.

## 4. Cleanup

- Both temporary daemons (`uvicorn`, `vite`) were terminated immediately after screenshot capture.
- `customer360_test` was truncated cleanly (`TEST_DB_CLEAN`).
- **Known pre-existing non-blocking warnings:** `StarletteDeprecationWarning` (`httpx`/`httpx2`), Pydantic `UnsupportedFieldAttributeWarning` (`created_to` alias), `eslint` `react-refresh` warning on `RouteFallback` in `router.tsx`.

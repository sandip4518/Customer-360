# Phase 6 — Final Acceptance Verification & Closure Report

**Project:** Customer 360 — Unified Customer Intelligence Platform  
**Date:** 2026-12-25  
**Phase 5 accepted baseline:** `1b84457`  
**Phase 6 implementation commit (preserved intact):** `66869ff`  
**Database / Runtime:** PostgreSQL 17, Alembic head `0005_phase6_analytics_indexes`, restricted role `customer360_app` (`ENABLE` + `FORCE ROW LEVEL SECURITY`)

> Final acceptance commit hash is recorded by `git log -n 1` immediately following this closure commit on `main` (local only, not pushed).

---

## 1. Acceptance Checklist Status

| # | Acceptance Item | Status | Evidence |
|---|---|---|---|
| Task 1 | Final `390px` mobile browser verification & screenshot | **PASS** | `03-analytics-mobile-final.png` (`docScrollWidth: 390`, `docOverflow: false`, `clippedCards: []`, `0` console/page/network errors); distinguished from pre-fix `03-analytics-mobile.png`. |
| Task 2 | Chargeback semantics audit | **PASS** | Pre-aggregated `order_refunds` CTE prevents double deduction; consistent exclusion/deduction across Net Revenue, AOV, RPR, Cohort Retention, and Historical CLV; matches SQL, docs, and golden tests. |
| Task 3 | Unlinked refund attribution audit | **PASS** | Hardened `CUSTOMER_HAS_PAYMENT_CTE` + `RECONCILED_TX_CTE` to require `first_payment_at <= t.occurred_at` (genuine prior payment, same tenant, same currency, `status='succeeded'`). Added targeted regression test. |
| Task 4 | `organizations.default_currency` verification | **PASS** | Verified live in both `customer360` and `customer360_test` (`CHAR(3) NOT NULL DEFAULT 'USD'`, ISO `CHECK`). Hardened `AnalyticsPage.tsx` initial `rfmCurrency` from `activeOrganization.default_currency`. Added non-USD (`INR`) backend propagation test. |
| Task 5 | Recursive canonical customer depth limit | **PASS** | Exposed `is_unresolved_merge` in `CANONICAL_CUSTOMER_CTE`, emitted `UNRESOLVED_MERGE_CHAIN` warning, excluded unresolved stubs from customer-grouped RPR/cohort retention/RFM attribution, and added 12-hop depth-limit test. |
| Task 6 | Documentation validator `.env` classification | **PASS** | Updated `scripts/validate_docs.py` to PASS only when `.env` is verified both Git-ignored and untracked (FAIL if tracked or unignored). Secret scan intact (`449` files, `0` findings); `mmdc` honestly reported `SKIPPED`. |
| Task 7 | Full regression verification across entire stack | **PASS** | Backend `83 passed` (`91%` cov), Ruff/format/mypy green, `data-engine` `7 passed`, frontend `21/21` + build green, migration cycle green, live Chromium green, docs validator `9 PASS / 0 FAIL / 1 SKIPPED`. |

---

## 2. Baseline & Final Commits

- Phase 5 accepted baseline: `1b84457`
- Phase 6 implementation commit: `66869ff` *(preserved intact)*
- Phase 6 acceptance closure commit: committed locally on `main` right after this report (focused on audit fixes, targeted tests, `03-analytics-mobile-final.png`, `validate_docs.py`, and updated Phase 6 docs).

---

## 3. Chargeback & Refund Semantics Confirmed

Audited across [foundation.py](../../backend/app/analytics/queries/foundation.py), [analytics_service.py](../../backend/app/analytics/services/analytics_service.py), [PHASE_6_METRIC_DEFINITIONS.md](PHASE_6_METRIC_DEFINITIONS.md), and [test_analytics_api.py](../../backend/tests/integration/test_analytics_api.py):

- **Pre-aggregation prevents double deductions:** `order_refunds` groups succeeded `refund` + `chargeback` rows by `(organization_id, order_id, currency_code)` *before* joining to `orders` (`1:0..1`).
- **Net Revenue (`reconciled_tx`):** Succeeded `payment` (`+amount`), linked `refund`/`chargeback` (`-amount`), reconciled unlinked `refund`/`chargeback` (`-amount` only when prior same-currency succeeded payment exists).
- **AOV (`eligible_orders`):** Orders in `('paid','fulfilled','partially_refunded')` with `total_amount - linked_refunds_and_chargebacks > 0`. Partial refunds/chargebacks reduce the numerator (denominator `+1`). Full refunds (`order_status='refunded'`) and orders where linked `refund + chargeback >= total_amount` are excluded from both numerator and denominator (`REFUND_EXCEEDS_ORDER_TOTAL`).
- **Repeat Purchase Rate & Cohort Retention:** Count only `eligible_orders` with `net_order_value > 0` and `NOT is_unresolved_merge`.
- **Historical CLV:** Exact per-currency `net_revenue / NULLIF(purchasing_customers, 0)` (not predictive LTV).
- **Currency-mismatched refund:** Join matches on `r.currency_code = o.currency_code`, preventing cross-currency subtraction inside `net_order_value`.
- **Noted documented nuance:** `active_customers` includes eligible orders OR succeeded `payment` transactions (even if later fully reversed), matching `METRIC_REGISTRY["active_customers"]`.

---

## 4. Unlinked Refund Attribution Decision

- **Defect found & fixed:** `CUSTOMER_HAS_PAYMENT_CTE` previously checked only whether a customer *ever* had a succeeded same-currency payment — meaning an unlinked refund dated *before* a customer's first payment could be subtracted from that future payment.
- **Correction:** `CUSTOMER_HAS_PAYMENT_CTE` now computes `MIN(t.occurred_at) AS first_payment_at` grouped by `(canonical_customer_id, currency_code)`. Both `RECONCILED_TX_CTE` and `collect_data_quality_warnings()` require `chp.canonical_customer_id IS NOT NULL AND chp.first_payment_at <= t.occurred_at`.
- **Behavior:** Unlinked refunds/chargebacks without a prior same-currency succeeded payment are excluded (`signed_amount = 0.00`) and emit `UNLINKED_REFUND` + `UNLINKED_REFUND_NO_PRIOR_PAYMENT`. Unlinked refunds are never invented onto an arbitrary order. Duplicate `external_transaction_id` rows remain blocked by the DB unique constraint `uq_tx_source_ext`.
- **Verified by:** `test_unlinked_refund_timestamp_order_and_currency_mismatch`.

---

## 5. Default Currency Finding

- Verified live in PostgreSQL 17 (`customer360` and `customer360_test`): `organizations.default_currency` exists as `CHAR(3) NOT NULL DEFAULT 'USD'::bpchar` with `CHECK ((default_currency ~ '^[A-Z]{3}$'::text))`.
- Backend reads `organizations.default_currency` directly inside RLS scope for `/analytics/overview` and default single-currency `/analytics/rfm` & `/analytics/rfm/segments`.
- Frontend hardening: `AnalyticsPage.tsx` now initializes `rfmCurrency` with `overviewQuery.data?.default_currency || activeOrganization?.default_currency || 'USD'`, eliminating a transient `'USD'` query on non-USD organizations while the overview loads.
- **Verified by:** `test_default_currency_non_usd_org_propagation`.

---

## 6. Recursive Depth-Limit Behavior

- `CANONICAL_CUSTOMER_CTE` remains strictly tenant-scoped (`organization_id = :org_id`), cycle-safe (`ARRAY[c.id]` + `NOT (p.id = ANY(w.visited))`), and bounded (`depth < 10`).
- **Defect found & fixed:** Previously, chains exceeding depth 10 (or cycles/missing targets) stopped at an intermediate row with `lifecycle_status = 'merged'`, which `repeat_purchase_rate` and `cohort_retention` did not filter out and no warning flagged.
- **Correction:** `canonical_map` now projects `is_unresolved_merge` (`lifecycle_status = 'merged'`), surfaced via `UNRESOLVED_MERGE_CHAIN` in `collect_data_quality_warnings()`. Customer-grouped queries (`repeat_purchase_rate`, `cohort_retention`, and `rfm`) exclude `is_unresolved_merge` rows so activity is never silently attributed to an intermediate merged stub.
- **Verified by:** `test_recursive_canonical_cte_cycle_safety` (`UNRESOLVED_MERGE_CHAIN == 3`) and `test_canonical_merge_chain_exceeding_depth_limit` (12-hop chain emits `UNRESOLVED_MERGE_CHAIN == 2`; only depth-5 order resolves to `Root Active`).

---

## 7. Final Mobile Screenshot Evidence

- **Pre-fix capture (retained for audit trail):** [03-analytics-mobile.png](screenshots/03-analytics-mobile.png) (`390×844`, table/card clipping inside `.analytics-two-col`).
- **Final post-fix verified capture:** [03-analytics-mobile-final.png](screenshots/03-analytics-mobile-final.png) (`390×844`, headless Chromium `chromium-1248`).
- **Telemetry:** `{"vw":390,"docScrollWidth":390,"docOverflow":false,"clippedCards":[]}`, `DESKTOP_HORIZONTAL_OVERFLOW: false`, `CONSOLE_ERRORS: 0`, `PAGE_ERRORS: 0`, `FAILED_REQUESTS: 0`.
- Desktop captures remain valid: [01-analytics-desktop.png](screenshots/01-analytics-desktop.png) and [02-analytics-inr-desktop.png](screenshots/02-analytics-inr-desktop.png).

---

## 8. Full Regression Test Results & Coverage

| Suite | Result |
|---|---|
| Backend full `pytest --cov=app` | **`83 passed, 0 failed, 1 warning`** in `245.71s`, **91% total coverage** (`4,238` statements; `foundation.py` `100%`, `registry.py` `100%`, `schemas/analytics.py` `100%`, `router.py` `98%`, `rfm.py` `98%`, `analytics_service.py` `97%`) |
| Backend `ruff check app tests` | **All checks passed** |
| Backend `ruff format --check` (Phase 6 files) | **15 files already formatted** |
| Backend `mypy app` (strict) | **Success: no issues found in 71 source files** |
| `data-engine` Ruff + pytest | **All checks passed; 7 passed in 0.53s** |
| Frontend `tsc --noEmit` | **0 errors** |
| Frontend `eslint .` | **0 errors** (`1` pre-existing `react-refresh` warning on `RouteFallback`) |
| Frontend `vitest run` | **`21 passed, 0 failed`** across `5` files (`7.73s`) |
| Frontend `vite build` | **Passed** — `AnalyticsPage` lazy chunk `21.91 kB` (`5.79 kB` gzip), CSS `3.05 kB` (`0.95 kB` gzip), initial `index.js` `380.03 kB` (`119.81 kB` gzip) |
| Phase 0 `tests/test_phase0_foundation.py` | **`9 passed, 1 skipped`** (`2.15s`) |

---

## 9. Migration Verification

- Alembic head: **`0005_phase6_analytics_indexes`** (adds `idx_tx_org_occurred_at` and partial `idx_tx_org_order_id` on `transactions`; zero column/constraint changes).
- Verified via `test_fresh_disposable_db_upgrade_downgrade_reupgrade` inside the full `83 passed` backend run (plus direct `upgrade head → downgrade -1 → upgrade head` on `customer360_test`).
- Confirmed live `customer360_test` was truncated cleanly (`TEST_DB_CLEAN`) and temporary `uvicorn`/`vite` daemons were terminated.

---

## 10. Documentation Validator Results

Executed `python scripts/validate_docs.py --include-report`:
- **Totals:** **`9 PASS, 0 FAIL, 1 SKIPPED`**
- All `109/109` relative Markdown links resolved cleanly.
- Security & env check: `PASS` — `.gitignore` verified, **`local .env present (verified Git-ignored and untracked)`**, `.env.example` uses placeholders, `docker-compose.yml` valid (`services=['db']`).
- Secret pattern scan: `PASS` — `449` text files scanned, `0` hardcoded secret patterns detected.
- Mermaid CLI (`mmdc`): `SKIPPED` (executable not installed on host PATH; all `18` Mermaid blocks passed structural validation).

---

## 11. Remaining Risks & Deferred Work

- **Commerce ingestion loader:** Intentionally out of scope for Phase 6.
- **FX conversion:** Not implemented; monetary KPIs remain strictly separated by ISO 4217 currency.
- **Predictive ML & CX/Campaigns:** Deferred to Phase 7 (predictive churn/CLV, K-Means) and Phase 8 (support tickets, interactions, campaigns).
- **Pre-existing non-blocking warnings:** `StarletteDeprecationWarning` (`httpx`/`httpx2`), `eslint` `react-refresh` warning on `RouteFallback` in `frontend/src/app/router.tsx`, and pre-existing `zod` advisory tracked for Phase 9 upgrade.
- **Scale note:** Benchmarks reflect local single-tenant Docker PostgreSQL 17 (`2k` customers, `10k` orders, `11.5k` tx); re-benchmark when multi-tenant volume exceeds 100k+ rows/tenant.

---

## 12. Phase 7 Boundary Confirmation

**Phase 7 has NOT been started.** No ML pipelines, predictive models, `customer_predictions` tables, or new infrastructure were added.

---

**PHASE 6 ACCEPTED — READY FOR PHASE 7**

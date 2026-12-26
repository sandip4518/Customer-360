# Phase 8 Stage 2 — Validation & Test Report

**Baseline:** `d3a16c0` · **Alembic Head:** `0008_phase8_segments_lifecycle` · **Date:** 2026-12-26  
**Databases:** `customer360` and `customer360_test` (PostgreSQL 17 — both verified at `0008_phase8_segments_lifecycle`, `24` tables, non-zero rows: `alembic_version = 1`, `roles = 5` only).

---

## 1. Migration Upgrade / Downgrade Evidence

| Check | Target DB | Command / Test | Result |
|---|---|---|---|
| Upgrade `0007` → `0008` | `customer360_test` | `alembic upgrade head` | PASS |
| Downgrade `0008` → `0007` | `customer360_test` | `alembic downgrade 0007_phase7_ml_monitoring` | PASS |
| Re-upgrade `0007` → `0008` | `customer360_test` | `alembic upgrade head` | PASS |
| Fresh disposable DB `base` → `0008` → `base` → `0008` | throwaway PG DB | `test_fresh_disposable_db_upgrade_downgrade_reupgrade` | PASS |
| Upgrade `0007` → `0008` | `customer360` (dev/prod) | `alembic upgrade head` | PASS (`0` mutable rows) |

---

## 2. Executed Test & Static-Check Matrix

| Suite / Check | Exact Command | Result | Coverage / Notes |
|---|---|---|---|
| **Backend Pytest (final post-fix run)** | `pytest --cov=app --cov-report=term-missing -q` | **`100 passed, 0 failed, 7 warnings`** (`144.42s`) | **`89%` total** (`segments.py` `100%`, `segment_rule_engine.py` `96%`, `schemas/segments.py` `88%`, `segment_service.py` `69%`, `permissions.py` `100%`, `ml.py` `100%`) |
| **Ruff Lint** | `ruff check .` | `All checks passed!` | 0 errors |
| **Ruff Format** | `ruff format --check .` | `121 files already formatted` | 0 drift |
| **Strict Mypy** | `mypy app alembic/versions/0008_phase8_segments_lifecycle.py` | `Success: no issues found in 86 source files` | 0 errors |
| **ML Package Suite** | `pytest ml/customer360_ml/tests -q` | **`30 passed, 5 warnings`** (`6.31s`) | Pre-existing sklearn `FutureWarning` only |
| **Data-Engine Suite** | `pytest data-engine/tests -q` | **`7 passed`** (`1.22s`) | 0 warnings |
| **Phase 0 Foundation Suite** | `pytest tests/test_phase0_foundation.py -q` | **`9 passed, 1 skipped`** (`6.25s`) | `mmdc` CLI not installed (skipped) |
| **Frontend Strict Typecheck** | `npx.cmd tsc -p tsconfig.app.json --noEmit` | PASS (`0` errors) | Preserves `frontend/tsconfig.app.tsbuildinfo` |
| **Frontend ESLint** | `npm.cmd run lint` | PASS (`0` errors, `1` pre-existing warning in `router.tsx`) | No new warnings |
| **Frontend Vitest + RTL** | `npm.cmd test` | **`6 files passed, 25 tests passed`** (`11.46s`) | Includes 4 new `segmentsPages.test.tsx` tests |
| **Frontend Vite Build** | `npx.cmd vite build` | PASS (`6.45s`) | Lazy chunks: `SegmentsPage` `12.70 kB`, `SegmentDetailPage` `15.35 kB`, main `381.61 kB` |

---

## 3. Security, RLS & RBAC Verification Summary

- **5-Role RBAC (`test_security.py` + `test_segments_api.py`):**
  - `OWNER` / `ADMIN`: all 7 `segments:*` permissions verified.
  - `ANALYST`: read, create, update, refresh, members:read verified; archive (`segments:manage`) and static member edits (`segments:members:manage`) returned `403`.
  - `SUPPORT_AGENT`: zero segment access (`403` on list & create).
  - `VIEWER`: read-only (`200` on list & members; `403` on create & refresh).
- **Direct PostgreSQL `customer360_app` Checks (`test_segments_api.py`):**
  - Org B session context sees `0` Org A rows on `customer_segments` under forced RLS.
  - `DELETE FROM customer_segments` and `DELETE FROM customer_segment_members` rejected with `DBAPIError` (permission denied).
- **DB Constraints & NULL-Safe Uniqueness:**
  - Non-ML row with non-NULL `model_id` rejected (`IntegrityError`).
  - Duplicate current non-ML `(organization_id, segment_key)` rejected (`IntegrityError`).
- **Rule AST Security (`test_segment_rules.py`):**
  - All 11 operators compiled to named bind parameters (`:p_0`, …).
  - Unallowlisted field, `extra` keys, incompatible operator, missing currency on monetary field, `is_null` with value, nesting depth `4 > 3`, and `21 > 20` predicates all rejected via Pydantic `ValidationError`.
  - SQL injection string literal stays strictly parameterized (`DROP TABLE` absent from SQL text).
- **ML Provenance & Compatibility:**
  - `synthetic_test` K-Means model rejected (`409 SYNTHETIC_MODEL_ACTIVATION_FORBIDDEN`).
  - Missing active production K-Means model returns `503 MODEL_UNAVAILABLE` and preserves prior `v1` snapshot intact.
  - Legacy `GET /api/v1/ml/segments` returns `200` cleanly alongside non-ML segments.

---

## 4. Skipped / Deferred Verification

- External Mermaid CLI render check (`mmdc`) — skipped (`mmdc` not installed).
- Live headless Chromium browser screenshot smoke test for `/segments` — deferred to Stage 6 full UI acceptance pass (component/DOM tests pass in jsdom).
- Fitted production K-Means `.joblib` positive refresh test — noted as known limitation (see [PHASE_8_STAGE_2_IMPLEMENTATION.md](PHASE_8_STAGE_2_IMPLEMENTATION.md)).

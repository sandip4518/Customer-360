# Phase 8 Stage 2 — Targeted Acceptance Corrections Report

**Baseline Implementation Commit:** `a4c5493` (preserved untouched)  
**Branch:** `main`  
**Alembic Head:** `0008_phase8_segments_lifecycle`  
**Date:** 2026-12-27  
**Status:** `CORRECTIONS COMPLETE — READY FOR FINAL REVIEW` *(Formal Stage 2 acceptance NOT claimed; Stage 3 NOT started)*

---

## 1. Root Cause of the Membership-History Issue (Correction A)

In `a4c5493`, `refresh_segment()` in `backend/app/services/segment_service.py` executed a single bulk `UPDATE` retiring the prior snapshot's memberships:

```python
.values(is_current=False, removed_at=now)
```

This conflated **snapshot retirement** (`is_current = false`) with **actual customer membership removal** (`removed_at = now`). Every customer in the prior snapshot received a `removed_at` timestamp even when they remained a member in the newly published snapshot.

No schema change was required: `ck_segment_members_removed_state` in `0008_phase8_segments_lifecycle` already enforces `(is_current = true AND removed_at IS NULL) OR (is_current = false)`, cleanly permitting `is_current = false, removed_at = NULL` for retired-but-retained rows.

---

## 2. Final Membership Semantics

- **`is_current = true, removed_at = NULL`:** Active membership on the current snapshot.
- **`is_current = false, removed_at = NULL`:** Snapshot retired, customer **retained** in the newer snapshot (NOT removed).
- **`is_current = false, removed_at = <UTC timestamp>`:** Customer **actually departed** the segment (absent from the newly published snapshot, or explicitly soft-removed from a `static` segment).

---

## 3. Before / After Behavior

| Scenario | Before (`a4c5493`) | After (this commit) |
|---|---|---|
| Refresh `S1 {A, B}` → `S2 {A, C}` | Both `A` and `B` got `removed_at = now` on `S1` | `A` on `S1`: `is_current = false, removed_at = NULL`; `B` on `S1`: `is_current = false, removed_at = now`; `A` and `C` on `S2`: `is_current = true, removed_at = NULL` |
| Refresh `S1 {A, B}` → `S2 {A, B}` (no change) | Both `A` and `B` falsely got `removed_at = now` | Zero customers receive `removed_at` |
| Failed refresh during snapshot publication | Rollback relied implicitly on SQLAlchemy error propagation | Explicit `try / except Exception: session.rollback(); raise` around snapshot insert/swap/audit; prior snapshot stays current with zero partial rows |
| Static explicit removal & re-add | `removed_at` stamped; re-add inserted fresh row | Unchanged and explicitly regression-tested under forced RLS |

---

## 4. Tests for Retained, Removed, Unchanged, Rollback & Re-Added Customers

Added in [test_segment_acceptance_corrections.py](../../backend/tests/integration/test_segment_acceptance_corrections.py):

- **`test_membership_history_semantics_retained_departed_noop_rollback_and_static`** — `PASSED`:
  - **Case 1 (Retained `A`, departed `B`, added `C`):** Verified `A` has `is_current=False, removed_at=None` on retired `S2`, `B` has `removed_at != None`, `A` and `C` are current with `removed_at=None` on `S3`, only `S3` is current, and `S2` stays historically queryable.
  - **Case 2 (No membership changes):** Verified `S1 {A, B}` → `S2 {A, B}` reports `retained=2, added=0, removed=0` and zero rows on `S1` carry `removed_at`.
  - **Case 3 (Failed refresh rollback):** Injected failure in `segment_service.record_audit_event`; verified HTTP `500`, snapshot count unchanged, `S3` remains the sole current snapshot, and members `{A, C}` remain intact.
  - **Case 4 (Static remove & re-add + forced RLS):** Explicitly removed `A` (`is_current=False, removed_at != None`), re-added `A` (exact 1 current row + 1 historical removed row), verified cross-tenant API returns `404`, and direct `customer360_app` SQL under Org B context sees `0` Org A rows.

---

## 5. Successful ML Refresh Orchestration Test Design (Correction B)

Added a minimal internal-only keyword seam (`_model_resolver: _ModelResolverFn | None = None`) on `_evaluate_ml_kmeans_members` and `refresh_segment` in `backend/app/services/segment_service.py`:

- **Production boundary unchanged:** No FastAPI route, Pydantic schema, or query/body parameter accepts `_model_resolver`. Every HTTP call unconditionally executes `resolve_and_load_production_model`.
- **Test-only fixture:** `test_ml_kmeans_refresh_orchestration_with_test_only_provider` fits a real in-memory scikit-learn `Pipeline` (`build_numeric_preprocessor` + `KMeans(n_clusters=2, random_state=42)`) against synthetic fixture rows and binds `ml_models` rows strictly marked `dataset_provenance = 'synthetic_test'`, `is_active = false`, `model_name = 'TEST_ONLY_ORCHESTRATION_KMEANS'` inside `customer360_test` (cleaned up in `finally:`). **Zero `production` models were fabricated or activated.**
- **Coverage:** This test validates **orchestration only** (feature loading `<= observation_cutoff`, `build_segmentation_dataset`, canonical customer mapping with merged stub rollup & stub exclusion, `predict_kmeans_segments`, neutral `cluster_0` persistence, snapshot swap `v1` → `v2`, duplicate `409 SEGMENT_SNAPSHOT_EXISTS` rejection, and rollback on injected publication failure). It does **not** claim real-world model quality.

---

## 6. Production Eligibility Safeguards Verified

Confirmed independently inside `test_ml_kmeans_refresh_orchestration_with_test_only_provider`:
1. `resolve_and_load_production_model(..., requested_model_id=m2_id)` rejects the `synthetic_test` model (`ModelLoadFailure`).
2. HTTP `POST /api/v1/segments/{seg1_id}/refresh` returns `503 MODEL_UNAVAILABLE` when no active production model exists.
3. HTTP `POST /api/v1/segments/{seg1_id}/refresh` with JSON `{"_model_resolver": "forbidden"}` returns `422` (`extra="forbid"`).
4. Existing `test_segments_api.py` confirms `409 SYNTHETIC_MODEL_ACTIVATION_FORBIDDEN` when attempting to create an `ml_kmeans` segment backed by a `synthetic_test` model.

---

## 7. Migration Backfill & Compatibility Results (Correction C)

Inspected `backend/alembic/versions/0008_phase8_segments_lifecycle.py`:
- Pre-existing rows already received `segment_type = 'ml_kmeans'` and `source_type = 'ml_kmeans'` via `server_default` while retaining `model_id`, `id`, and `organization_id`.
- **Gap identified & fixed:** `member_count` previously defaulted to `0` without backfilling counts from pre-existing `customer_segment_members` rows. Added explicit idempotent backfill `UPDATE`s for `customer_segments.member_count` (counted from `customer_segment_members`), `customer_segments.segment_type = 'ml_kmeans'`, and `customer_segment_members.source_type = 'ml_kmeans'` where `model_id IS NOT NULL`.
- Added `test_migration_0008_preserves_and_backfills_preexisting_ml_segments` in `backend/tests/integration/test_migrations.py`:
  1. Upgraded throwaway DB to `0007_phase7_ml_monitoring`.
  2. Seeded representative org, 2 customers, `ml_models` row, `customer_segments` row (`cluster_0`), and 2 `customer_segment_members` rows.
  3. Upgraded to `0008_phase8_segments_lifecycle` and verified `model_id`, `segment_type='ml_kmeans'`, `source_type='ml_kmeans'`, `snapshot_version=1`, `is_current=True`, `removed_at=None`, **`member_count=2`**, and forced RLS intact.
  4. Downgraded back to `0007_phase7_ml_monitoring` and confirmed all ML segment and member rows survived intact.
  5. Re-upgraded to `0008_phase8_segments_lifecycle` and confirmed idempotent `member_count=2`.

---

## 8. Complete Regression Results

| Suite / Check | Exact Result |
|---|---|
| **Backend Pytest + Coverage** | **`103 passed, 0 failed, 7 warnings`** (`295.61s`), **`90%` total coverage** (`segment_service.py` `77%`, `segment_rule_engine.py` `96%`, `schemas/segments.py` `89%`, `segments.py` `100%`) |
| **Targeted Corrections + Migrations** | **`7 passed, 1 warning`** (`26.16s`) — `test_segment_acceptance_corrections.py`, `test_segments_api.py`, `test_migrations.py` |
| **Ruff Lint / Format** | `All checks passed!` / `122 files already formatted` |
| **Strict Mypy** | `Success: no issues found in 86 source files` |
| **ML Package Suite** | **`30 passed, 5 warnings`** (`4.43s`) |
| **Data-Engine Suite** | **`7 passed`** (`0.84s`) |
| **Phase 0 Foundation Suite** | **`9 passed, 1 skipped`** (`8.39s`; `mmdc` not installed) |
| **Frontend Strict Typecheck** | `npx.cmd tsc -p tsconfig.app.json --noEmit` — `0` errors |
| **Frontend ESLint** | `0` errors, `1` pre-existing warning (`router.tsx:62` `react-refresh/only-export-components`) |
| **Frontend Vitest + RTL** | **`6 files passed, 25 tests passed`** (`13.10s`) |
| **Frontend Vite Build** | Clean (`vite v6.4.6`, `SegmentsPage` `12.70 kB`, `SegmentDetailPage` `15.35 kB`, main `381.61 kB`) |
| **Live DBs (`customer360` & `customer360_test`)** | Both at `0008_phase8_segments_lifecycle`, `24` tables, non-zero rows: `alembic_version=1, roles=5` only |
| **Docs Validator** | Executed immediately before commit (see commit message / final reply for exact tally) |

*Warnings reported honestly:* 1 `StarletteDeprecationWarning` (`httpx2`), 6 scikit-learn `FutureWarning`s (`'C'` parameter deprecation in `LogisticRegression` during Phase 7 tests). Pre-existing `mmdc` render check skipped (`mmdc` absent).

---

## 9. Commit Hash

See final report output for the exact follow-up commit hash on `main` (preserving `a4c5493` and all earlier commits; no GitHub push performed; `frontend/tsconfig.app.tsbuildinfo` preserved unstaged).

---

## 10. Remaining Limitations

- Both PostgreSQL databases contain zero production customers, orders, or ML models; production UI displays truthful empty states.
- `segment_service.py` line coverage is `77%` (remaining uncovered lines are minor error/validation branches and optional update paths).
- Headless Chromium visual smoke verification for `/segments` remains scheduled for Stage 6 full UI acceptance.
- No scheduled/background refresh, no ML model retraining, and no Stage 3+ features exist yet.

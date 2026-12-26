# Phase 8 Stage 2 — Customer Segmentation Lifecycle Implementation

**Baseline:** `d3a16c0` · **Branch:** `main` · **Alembic Head:** `0008_phase8_segments_lifecycle`  
**Status:** `IMPLEMENTATION COMPLETE — READY FOR REVIEW` *(Stage 2 acceptance NOT claimed; Stage 3 NOT started)*

---

## 1. Summary of Changes

1. **Database Migration (`backend/alembic/versions/0008_phase8_segments_lifecycle.py`):**
   - Evolved `customer_segments` and `customer_segment_members` additively (Option A — zero competing tables).
   - Made `model_id` nullable with strict `CHECK` tying `model_id IS NOT NULL` iff `segment_type = 'ml_kmeans'`.
   - Added `segment_type`, `description`, `definition_json`, `snapshot_version`, `is_current`, `is_active`, `lifecycle_status`, `member_count`, `last_refreshed_at`, `created_by_user_id`, `updated_by_user_id`, `updated_at` on `customer_segments`.
   - Added `snapshot_version`, `is_current`, `removed_at`, `source_type`, `added_by_user_id` on `customer_segment_members`.
   - Replaced table-level unique constraints with PostgreSQL NULL-safe partial unique indexes (`uq_customer_segments_org_model_key_ml`, `uq_customer_segments_org_key_current_nonml`, `uq_customer_segments_org_key_ver_nonml`, `uq_segment_member_org_model_cust_ml`, `uq_segment_member_org_seg_cust_current_nonml`).
   - Retained `ENABLE` + `FORCE ROW LEVEL SECURITY`, composite tenant foreign keys, and `SELECT, INSERT, UPDATE` only (no `DELETE`) for `customer360_app`.
   - Synced seeded `roles.permissions_json` with 7 granular `segments:*` permissions (and reverted cleanly in `downgrade()`, refusing destructive downgrade if non-ML rows exist).
2. **RBAC (`backend/app/core/permissions.py` & `frontend/src/lib/permissions/permissions.ts`):**
   - Added `segments:read`, `segments:create`, `segments:update`, `segments:refresh`, `segments:manage`, `segments:members:read`, `segments:members:manage`.
   - Synced missing live `support:read` and `ml:*` constants into frontend `permissions.ts`.
3. **ORM, Schemas & Services:**
   - `backend/app/models/ml.py` — updated `CustomerSegment` and `CustomerSegmentMember` mappings.
   - `backend/app/schemas/segments.py` — strict Pydantic v2 contracts (`extra="forbid"`, rule AST validator, RFM range validator, ML/static create guards, responses).
   - `backend/app/services/segment_rule_engine.py` — hardcoded allowlist AST → parameterized SQL compiler reusing Phase 6 canonical/refund/eligible-order CTEs.
   - `backend/app/services/segment_service.py` — unified lifecycle, `pg_advisory_xact_lock` atomic refresh, rollback safety, canonical customer resolution, ML reuse (`resolve_and_load_production_model`, `build_segmentation_dataset`, `predict_kmeans_segments`), RFM reuse (`_compute_scored_rfm`), static history preservation, and currency-separated statistics.
   - `backend/app/services/ml_registry_service.py` — scoped Phase 7 `list_segments` and `list_segment_members` with `CustomerSegment.model_id.is_not(None)` to prevent HTTP 500 regression when non-ML segments coexist in `customer_segments`.
4. **API (`backend/app/api/v1/endpoints/segments.py`, `backend/app/api/v1/router.py`):**
   - Added 10 non-colliding `/api/v1/segments*` endpoints (existing `/api/v1/ml/segments/*` preserved).
5. **Frontend (`frontend/src/features/segments/`, `router.tsx`, `AppShell.tsx`, `types/api.ts`, `endpoints.ts`):**
   - Added lazy-loaded `/segments` (`SegmentsPage.tsx`) and `/segments/:segmentId` (`SegmentDetailPage.tsx`) with permission-aware controls, React Hook Form + Zod validation, rule editor, static member curation, snapshot history, refresh banners, and empty/error states.
6. **Living Docs Updated:** `DATABASE_DESIGN.md`, `API_SPECIFICATION.md`, `SECURITY.md`, `ANALYTICS_DESIGN.md`, `ML_DESIGN.md`, `SYSTEM_ARCHITECTURE.md`, `ROADMAP.md`, `README.md`.

---

## 2. Real Defects Found & Fixed During Testing

1. `SegmentSnapshotSummaryResponse` lacked `model_config = ConfigDict(from_attributes=True)` — fixed.
2. `segment_service._raise_model_failure` compared `failure.status.value` to lowercase `"model_unavailable"` instead of `InferenceStatus.MODEL_UNAVAILABLE` — fixed to compare enum members directly (`503 MODEL_UNAVAILABLE` returned accurately).
3. Phase 7 `GET /api/v1/ml/segments` failed with `500 ValidationError` once non-ML segments (`model_id = NULL`) existed in `customer_segments` — fixed by filtering `CustomerSegment.model_id.is_not(None)` in `ml_registry_service.py::list_segments` and `list_segment_members`.
4. `SegmentsPage.tsx` and `SegmentDetailPage.tsx` omitted required `pageSize` on `<Pagination>` (rendering `NaN`), plus `EmptyState` `icon` prop and nullable `ops[0]` caught by `tsc -p tsconfig.app.json --noEmit` — all fixed.

---

## 3. Known Limitations

- `segment_service.py` line coverage is `69%`: the end-to-end positive refresh path for a **live trained active production K-Means `.joblib` model** is not yet exercised with a fitted K-Means artifact in DB tests (only synthetic rejection, valid production registration, missing-active-model `503`, and legacy `/api/v1/ml/segments` compatibility are tested).
- Both `customer360` and `customer360_test` contain zero production customers, orders, or ML models; all UI screens render truthful empty states.
- No scheduled/background segment refresh, no automated ML retraining, and no Phase 8 Stages 3–6 features exist yet.
- `frontend/src/app/router.tsx` has 1 pre-existing ESLint `react-refresh/only-export-components` warning (not introduced by Stage 2).
- `package.json` `"typecheck"` runs `tsc --noEmit` against root project-ref `tsconfig.json`; `npx tsc -p tsconfig.app.json --noEmit` was executed explicitly to verify strict app typing without mutating `frontend/tsconfig.app.tsbuildinfo`.

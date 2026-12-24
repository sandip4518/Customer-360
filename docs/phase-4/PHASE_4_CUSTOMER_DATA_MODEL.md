# Phase 4 Customer Data Model & Migration `0004_phase4_identity`

**Database:** PostgreSQL 17  
**Migration:** `backend/alembic/versions/0004_phase4_identity.py` (revises `0003_phase3_ingestion`)  
**Reversibility:** Fully reversible (`upgrade -> downgrade 0003_phase3_ingestion -> upgrade` verified on `customer360_test`)

---

## 1. Existing Tables Reused & Enhanced (Zero Redundant Tables)

All 4 customer/identity tables originated in Phase 2 (`0001_phase2_core_schema`) with UUID PKs, UTC `TIMESTAMPTZ`, composite tenant FKs `(id, organization_id)`, and `FORCE ROW LEVEL SECURITY` (`0002_phase2_rls_and_security`).

### `customers`
- Added index `idx_customers_org_created (organization_id, created_at DESC)` for deterministic paginated listing/search and date-range filters.
- Existing invariants preserved: `merged_into_customer_id <> id`, `lifecycle_status <> 'merged' OR merged_into_customer_id IS NOT NULL`.

### `customer_identifiers`
- Added `verification_provenance VARCHAR(60) NULL` (e.g., `manual_admin_verified`, `email_otp`, `sms_otp`, `oauth`).
- Added `verified_at TIMESTAMPTZ NULL`.
- Added `ingestion_record_id UUID NULL` FK → `ingestion_records(id) ON DELETE SET NULL` (staging lineage).
- Added partial index `idx_cust_ident_verified_lookup (organization_id, identifier_type, normalized_value) WHERE is_verified = true`.
- Preserved partial unique index `uq_cust_ident_external_id (organization_id, source_system_id, identifier_type, normalized_value) WHERE identifier_type = 'external_id'`. Zero cross-tenant uniqueness conflicts on email or phone.

### `identity_match_reviews`
- Reconciled `status` CHECK constraint to Phase 4 contract: `pending`, `approved`, `rejected`, `needs_more_information`, `cancelled` (reversible mapping in downgrade).
- Extended `review_type` CHECK constraint: `name_similarity`, `conflict`, `shared_unverified_contact`, `potential_duplicate`, `multi_candidate`, `identifier_conflict`, `unverified_identifier_match`, `external_id_conflict`.
- Added `priority VARCHAR(20) NOT NULL DEFAULT 'medium'` (`low`, `medium`, `high`, `critical`).
- Added `source_system_id UUID NULL` with composite tenant FK `(source_system_id, organization_id)` → `source_systems(id, organization_id)`.
- Added `candidate_customer_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb`.
- Added `conflict_details_json JSONB NOT NULL DEFAULT '{}'::jsonb` (stores conflict evidence and incoming unmaterialized snapshot).
- Added `idx_match_reviews_org_priority_status` and partial unique `uq_match_reviews_pending_record` (`status = 'pending' AND ingestion_record_id IS NOT NULL`).

### `customer_merge_history`
- Added `merge_strategy VARCHAR(40) NOT NULL DEFAULT 'verified_priority'`.
- Added `after_snapshot_json JSONB NOT NULL DEFAULT '{}'::jsonb` (`surviving_after`, `field_decisions`, `unresolved_conflicts`).
- Added `reversal_reason TEXT NULL`.
- Added `idx_merge_history_org_surviving` and `idx_merge_history_org_merged`.

### `ingestion_batches`
- Added `review_required_rows INTEGER NOT NULL DEFAULT 0` with CHECK `review_required_rows >= 0`.

### `roles`
- Synced `permissions_json` for all 5 seeded roles with Phase 4 permissions.

---

## 2. Profile Scope Honesty

Tables **not** yet present in the database (deferred to later phases): `support_tickets`, `interactions`, `campaigns`, `campaign_events`, `customer_segments`, `customer_segment_members`, `ml_models`, `customer_predictions`. The unified profile endpoint `GET /api/v1/customers/{customer_id}` exposes **only** entities backed by real PostgreSQL tables.

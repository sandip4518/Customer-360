# Phase 8 Stage 5 — Frozen Campaign Audience Snapshot Design

> **Status:** Implemented (awaiting formal engineering review — NOT yet accepted).

## 1. Why a Dedicated Snapshot Table?

Live segments in `customer_segments` / `customer_segment_members` evolve over time as RFM scores recalculate, rules re-run, or static members are added/removed. If a campaign merely linked to a `segment_key` or mutable live membership list, historical campaign analysis would silently drift whenever a segment refreshed.

Stage 5 introduces a dedicated tenant-scoped table **`campaign_audience_members`** so every campaign preserves exact point-in-time frozen audiences without modifying `customer_segments` semantics.

## 2. Snapshot Freezing Algorithm (`publish_audience_snapshot`)

1. Lock the `campaigns` row with `SELECT ... FOR UPDATE`; verify status is neither `completed` nor `archived` and verify optional `expected_version`.
2. Accept mutually exclusive `source_type`:
   - `segment_snapshot`: requires `source_segment_id` (forbids `customer_ids`). Reads the exact `(segment_id, snapshot_version)` rows from `customer_segment_members` (filtering `is_current = true` when the segment row itself is current, otherwise reading the immutable historical snapshot rows for that `snapshot_version`). Archived segments are rejected with `409 SEGMENT_ARCHIVED`.
   - `static_list`: requires non-empty `customer_ids` (max 1,000, forbids `source_segment_id`).
3. Verify all referenced customers exist in the active organization (`404` if any ID is missing or cross-tenant).
4. Resolve every customer ID through Phase 6 `CANONICAL_CUSTOMER_CTE`:
   - Exclude unresolved merge chains (`excluded_unresolved_count`).
   - Exclude archived canonical customers (`excluded_archived_count`).
   - Deduplicate multiple IDs that collapse to the same canonical customer (`deduplicated_count`).
5. Increment `audience_snapshot_version = campaign.audience_snapshot_version + 1`.
6. Retire prior current rows (`UPDATE campaign_audience_members SET is_current = false WHERE ... AND is_current = true`). Rows are **never deleted** (`customer360_app` has no `DELETE` privilege).
7. Insert new `campaign_audience_members` rows with `is_current = true`, `source_segment_id`, `source_segment_snapshot_version`, `audience_snapshot_version`, `source_type`, `provenance_json`, and `snapshotted_at`.
8. Update `campaigns.target_segment_id`, `target_segment_snapshot_version`, `audience_snapshot_version`, `audience_member_count`, `audience_published_at`, and `version += 1` inside the same atomic transaction.

## 3. Historical Immutability Guarantee

- Refreshing a source `customer_segments` snapshot (`v1 -> v2`) creates a new segment row; previously frozen `campaign_audience_members` rows continue to reference the exact original customers and `source_segment_id` / `source_segment_snapshot_version`.
- Re-snapshotting a campaign creates `audience_snapshot_version = 2` while keeping `snapshot_version = 1` queryable via `GET /api/v1/campaigns/{id}/audience?snapshot_version=1`.
- Uniqueness is enforced at the database layer via `uq_camp_aud_org_camp_ver_cust (organization_id, campaign_id, audience_snapshot_version, customer_id)`.

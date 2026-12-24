# Phase 4 Customer Merge & Selective Reversal Design

**Module:** `backend/app/services/identity_resolution/merge_service.py`  
**Principles:** Non-destructive, atomic, deadlock-free, auditable, selectively reversible.

---

## 1. Merge Execution Workflow (`POST /api/v1/customers/{id}/merge`)

1. **Authorization & Validation:** Requires `customers:merge`. Rejects empty reason (`422`), invalid strategy (`422`), and self-merge (`409 SELF_MERGE`).
2. **Deadlock-Free Locking:** Locks both `customers` rows in ascending UUID order using `SELECT ... FOR UPDATE`. Missing or cross-tenant IDs return `404`.
3. **State Guards:** Rejects if either customer is already `merged` (`409 ALREADY_MERGED`) or `anonymized` (`409 INVALID_CUSTOMER_STATE`).
4. **Pre-Merge Snapshot:** Captures exact field values for both surviving and merged customers before any mutation.
5. **Deterministic Field Conflict Resolution:**
   - One `NULL`, one non-`NULL` → fill surviving with the non-`NULL` value.
   - Both non-`NULL` and different:
     - `verified_priority` (default): for `primary_email`/`primary_phone`, prefers the customer holding a `is_verified = true` identifier; ties preserve surviving.
     - `prefer_surviving`: preserves surviving.
     - `manual_selection`: applies validated `field_overrides`.
   - Every differing attribute and any competing `external_id`s from the same `source_system_id` are logged explicitly in `after_snapshot_json.unresolved_conflicts`.
6. **Related Record Reassignment (exact IDs captured):**
   - Reassigns `customer_identifiers`, `orders`, `transactions`, and `ingestion_records` (`resolved_entity_type='customer'`).
   - Saves exact moved UUID arrays in `snapshot_before_json`.
7. **Soft-Mark (Never Delete):** Sets merged customer `lifecycle_status = 'merged'`, `merged_into_customer_id = surviving.id`.
8. **Audit Event:** Writes append-only `customer.merged` audit record with IDs, counts, and strategy (zero raw PII).

---

## 2. Safe Selective Reversal (`POST /api/v1/customer-merges/{merge_id}/reverse`)

Reversal rejects unsafe/ambiguous operations rather than blindly moving records backward:

| Ambiguity Check | Condition | HTTP Result |
|---|---|---|
| Already reversed | `history.is_reversed == true` | `409 MERGE_ALREADY_REVERSED` |
| Chained merge | Surviving customer was later merged into customer C | `409 REVERSAL_AMBIGUOUS` |
| State drift | Merged customer no longer points to surviving customer | `409 REVERSAL_AMBIGUOUS` |
| Newer unreversed merge | Another unreversed merge altered surviving after this merge (LIFO required) | `409 REVERSAL_AMBIGUOUS` |
| Conflicting post-merge edit | A field changed by the merge was subsequently edited to a third value | `409 REVERSAL_AMBIGUOUS` |
| Moved identifier relocated/deleted | Any originally moved identifier is no longer owned by surviving | `409 REVERSAL_AMBIGUOUS` |

When all checks pass:
- Reassigns **only** the exact IDs listed in `snapshot_before_json["moved_*_ids"]` still attached to `surviving_customer_id`.
- Records created **after** the merge directly on `surviving_customer_id` remain untouched.
- Restores both customers' pre-merge field values and sets `merged.lifecycle_status` back to its prior status with `merged_into_customer_id = NULL`.
- Records `is_reversed = true`, `reversed_by_user_id`, `reversed_at`, `reversal_reason`, and writes `customer.merge_reversed` audit event.

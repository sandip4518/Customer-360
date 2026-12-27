# Phase 8 Stage 2 — Segment Lifecycle & Snapshot Semantics

**Alembic Head:** `0008_phase8_segments_lifecycle`

---

## 1. Segment Lifecycle States

- `draft` — Definition stored; may be edited or refreshed before activation.
- `active` — Operational current segment (`is_active = true`).
- `archived` — Read-only historical segment; cannot be refreshed or have static members mutated. Transitioning to or editing an `archived` segment requires `segments:manage` (`OWNER`/`ADMIN` only).

No hard `DELETE` endpoint exists, and `customer360_app` holds `SELECT, INSERT, UPDATE` privileges only on `customer_segments` and `customer_segment_members`.

---

## 2. Transactional Snapshot Refresh Protocol

```mermaid
stateDiagram-v2
    [*] --> Lock: POST /segments/{id}/refresh
    Lock --> Compute: Acquire pg_advisory_xact_lock(org_id, segment_key)
    Compute --> Rollback: Model unavailable / validation error / insufficient data
    Rollback --> PriorIntact: Prior current snapshot stays untouched
    Compute --> StageNew: Insert new snapshot (is_current=false, version=max+1)
    StageNew --> InsertMembers: Insert members (is_current=false)
    InsertMembers --> Swap: Retire old snapshot (retained: removed_at=NULL; departed: removed_at=now)
    Swap --> Promote: Promote new snapshot & members (is_current=true)
    Promote --> Audit: Write segment.refreshed audit event (no PII)
    Audit --> [*]
```

### Key Guarantees
1. **Atomic Publication:** New snapshot rows and members are inserted with `is_current = false` first, then promoted only after prior rows flip to `is_current = false` inside the same PostgreSQL transaction — keeping partial unique index `uq_customer_segments_org_key_current_nonml` satisfied without transient gaps.
2. **Failure Safety:** Missing active production ML models (`503 MODEL_UNAVAILABLE`), duplicate model snapshots (`409 SEGMENT_SNAPSHOT_EXISTS`), invalid definitions, or insufficient purchasing customers (`status: "insufficient_data"`) leave the prior current snapshot and its member rows intact.
3. **Immutable History:** Historical snapshots reject definition edits (`409 SEGMENT_SNAPSHOT_IMMUTABLE`).
4. **No Duplicate ML Snapshots:** Refreshing an `ml_kmeans` segment against a `model_id` that already produced a snapshot for the same `(organization_id, segment_key)` returns `409 SEGMENT_SNAPSHOT_EXISTS`.
5. **Static Membership History:** Adding/removing customers on a current `static` segment updates `member_count` in place, soft-removes departed rows (`is_current = false, removed_at = now()`), allows clean re-addition as a new row, and never deletes historical membership rows. Calling `refresh` on a `static` segment creates a new snapshot carrying forward only currently active canonical (non-archived, non-unresolved-merge) members.

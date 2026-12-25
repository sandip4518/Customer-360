# Phase 7 — ML Security, RBAC & Row-Level Security (Stage 5)

## 1. Row-Level Security (All 4 ML Tables)

Every table uses the established transaction-local pattern:

```sql
ALTER TABLE <table> ENABLE ROW LEVEL SECURITY;
ALTER TABLE <table> FORCE ROW LEVEL SECURITY;
CREATE POLICY <table>_tenant_isolation ON <table>
    USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
    WITH CHECK (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);
```

- Runtime role `customer360_app` has **no** `BYPASSRLS` and **no `UPDATE`/`DELETE`** privilege on append-only `customer_predictions`.
- Composite `(id, organization_id)` foreign keys prevent cross-tenant links even against privileged SQL mistakes.

## 2. Approved RBAC Matrix (`backend/app/core/permissions.py` + migration `0006`)

| Role | `ml:read` | `ml:train` | `ml:predict` | `ml:manage` |
|---|---|---|---|---|
| `OWNER` | Yes | Yes | Yes | Yes |
| `ADMIN` | Yes | Yes | Yes | Yes |
| `ANALYST` | Yes | Yes | Yes | No |
| `SUPPORT_AGENT` | No | No | No | No |
| `VIEWER` | Yes | No | No | No |

## 3. Audit Events Logged

All mutations call `record_audit_event()` inside the same transaction:
- `ml_model.registered`
- `ml_model.transitioned`
- `ml_model.activated`
- `ml_model.deactivated`
- `ml_model.retired`
- `ml_predictions.persisted`
- `ml_segments.created`
- `ml_segment_members.assigned`

No secrets, JWTs, serialized artifacts, or raw server filesystem paths are written to logs or API responses.

# Phase 6 — Security & Privacy Review

## 1. Access Control & RBAC
- Every `/api/v1/analytics/*` endpoint applies `_require_analytics_reader`, which runs `get_active_org_principal` and `require_permission(principal, Permission.ANALYTICS_READ)`.
- Verified roles: `OWNER`, `ADMIN`, `ANALYST` → HTTP `200`; `SUPPORT_AGENT`, `VIEWER` → HTTP `403`; unauthenticated → HTTP `401`.
- Frontend `/analytics` route is wrapped in `<ProtectedRoute requiredPermission={PERMISSIONS.ANALYTICS_READ}>` and sidebar link is hidden when unauthorized.

## 2. Multi-Tenant Isolation & RLS
- Active `organization_id` is derived exclusively from the verified JWT `org_id` claim.
- Forged query parameters (e.g., `?organization_id=<other_org>`) are ignored; verified in `test_rbac_tenant_isolation_and_input_validation`.
- All 6 analytics source tables (`organizations`, `customers`, `orders`, `order_items`, `transactions`, `customer_merge_history`) maintain `ENABLE` + `FORCE ROW LEVEL SECURITY` in PostgreSQL 17.
- Integration tests run through the restricted `customer360_app` role (cannot bypass RLS).

## 3. SQL Injection & Input Validation Prevention
- Zero string interpolation of user inputs into SQL. All dynamic values (`:org_id`, `:start_at`, `:end_at`, `:currency`, `:granularity`, `:as_of`, `:cutoff`, `:max_months`) are passed as bound SQLAlchemy parameters.
- `granularity` is strictly allowlisted (`{"day", "week", "month"}`).
- `currency` is strictly validated against `^[A-Z]{3}$`.
- Pagination is bounded (`page_size <= 100`).

## 4. Denial-of-Service & Cycle Safety
- `CANONICAL_CUSTOMER_CTE` is bounded (`depth < 10`) and cycle-safe (`NOT (p.id = ANY(w.visited))`), verified against an artificial 2-node merge cycle (`a <-> b`).
- No heavy external charting dependencies were added to `frontend/package.json` (zero new npm audit advisories).

## 5. Privacy & Anonymization
- Anonymized customers (`lifecycle_status = 'anonymized'`) remain counted separately (`anonymized_customers`) for financial/audit integrity while PII stays redacted in the source row.
- No sensitive secrets, DSNs, or raw customer records are logged by analytics services.

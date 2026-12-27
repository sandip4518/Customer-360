# Phase 8 Stage 3 — Internal Note Security & Visibility Isolation

## 1. Threat Model

Internal notes (`interactions.visibility = 'internal_note'`) may carry sensitive escalation context, account reviews, or operational notes that must remain invisible to unauthorized roles (`ANALYST`, `SUPPORT_AGENT`, `VIEWER` by default) and strictly isolated per tenant.

Potential failure modes mitigated:
1. **Direct ID probing (IDOR):** Requesting `/interactions/{id}` or `PATCH /interactions/{id}` for an `internal_note` without `interactions:read_internal`.
2. **Count / search oracle:** Total counts, pagination metadata, or `q` search matches revealing the presence or text of hidden notes.
3. **Privilege escalation on write:** Creating an `internal_note` or updating a `workspace` note to `internal_note` without `interactions:read_internal`.
4. **Cross-entity metadata leakage:** `followups.interaction_id` pointing to a hidden `internal_note` or linking a new follow-up to an unauthorized note ID.
5. **Ingestion bypass:** Uploading a CSV/XLSX row attempting to set `interaction_type = 'internal_note'` or `visibility = 'internal_note'`.
6. **Audit log leakage:** Writing raw free-text `description` or `subject` into `audit_logs.metadata_json`.

## 2. Default Role Matrix

| Role | `interactions:read` | `interactions:create/update` | `interactions:read_internal` | `followups:read` | `feedback:read` |
|---|---:|---:|---:|---:|---:|
| `OWNER` | Yes | Yes | **Yes** | Yes | Yes |
| `ADMIN` | Yes | Yes | **Yes** | Yes | Yes |
| `ANALYST` | Yes | No | **No** | Yes | Yes |
| `SUPPORT_AGENT` | Yes | Yes | **No** | Yes | Yes |
| `VIEWER` | Yes | No | **No** | No | Yes |

## 3. Enforced Controls

- **SQL Push-Down:** Every read query (`GET /interactions`, `GET /customers/{id}/interactions`, `GET /customers/{id}/history`) injects `visibility = 'workspace'` inside PostgreSQL `WHERE` clauses before `COUNT(*)`, `q` search, and `LIMIT / OFFSET`.
- **Safe `404` on Unauthorized Detail/Patch:** Lacking `interactions:read_internal` on an existing `internal_note` returns `404 Not Found` (never `403` revealing existence).
- **Explicit `403` on Write Escalation:** Explicitly setting `visibility = 'internal_note'` on `POST /interactions` or `PATCH /interactions/{id}` without `interactions:read_internal` returns `403 Forbidden`.
- **Follow-up Link Protection:**
  - Linking a follow-up to an inaccessible `internal_note` returns `404`.
  - Reading follow-ups or customer history masks `interaction_id` to `null` when the target interaction has `visibility = 'internal_note'` and the caller lacks `interactions:read_internal`.
- **Ingestion Hardening:** `interaction_loader.py` unconditionally forces `visibility = 'workspace'` and maps `interaction_type` through an explicit allowlist rejecting `'internal_note'`.
- **Database Defense-in-Depth:** All three Stage 3 tables enforce `ENABLE` + `FORCE ROW LEVEL SECURITY`, composite tenant FKs, and least-privilege `customer360_app` grants (`SELECT, INSERT, UPDATE` only — **no `DELETE`**).
- **Audit Log PII Minimization:** Audit events record action, IDs, type, visibility flag, and changed-field names only — never raw `subject`, `description`, or `feedback_text`.

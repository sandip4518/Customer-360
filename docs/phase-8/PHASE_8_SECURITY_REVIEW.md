# Phase 8 — Security & Multi-Tenancy Review

**Baseline:** `d3a16c0` · **Runtime DB Role:** `customer360_app` · **RLS Status:** 20/24 tables `ENABLE` + `FORCE`  
**Live Roles (5):** `OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER`

> **Compliance Disclaimer:** Neither this review nor Phase 8 implementation constitutes formal legal compliance attestation (including India's DPDP Act 2023, IT Act/SPDI Rules, or GDPR). Formal legal counsel review, retention policy sign-off, and penetration testing are required before real customer personal data enters production.

---

## 1. Existing Security Foundation Preserved

1. **Server-Derived Tenant Context:** `organization_id` is extracted strictly from verified JWT claims validated against active `organization_memberships` — client-supplied `organization_id` values are never trusted.
2. **Defense-in-Depth RLS:** Every new Phase 8 tenant table **must** declare `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` using the existing `app.current_org_id` session context (`set_security_context`), plus composite `(id, organization_id)` unique keys and composite foreign keys.
3. **Append-Only Enforcement:** `customer360_app` holds `SELECT, INSERT` only on `audit_logs` and `customer_predictions`; extend the exact same DB-level restriction to `support_ticket_events` and `campaign_events`.
4. **No Frontend-Only AuthZ:** React visibility checks (`can(...)`) are strictly UX hints; FastAPI dependencies calling `AuthorizationService` / `require_permission` remain the sole security authority.
5. **No `DELETE` Grants on Operational History:** `interactions`, `support_tickets`, `campaigns`, `campaign_members`, `customer_segments`, and `customer_segment_members` grant `SELECT, INSERT, UPDATE` only (status transitions / `is_current=false` / `archived` preserve provenance).

---

## 2. Proposed Granular Phase 8 Permissions & 5-Role Matrix

Existing live permissions remain intact (`org:*`, `members:*`, `roles:read`, `audit:read`, `analytics:read`, `support:read`, `source_systems:*`, `ingestion:*`, `customers:*`, `identity_reviews:*`, `ml:*`).

| Proposed Permission | `OWNER` | `ADMIN` | `ANALYST` | `SUPPORT_AGENT` | `VIEWER` | Rationale |
|---|:-:|:-:|:-:|:-:|:-:|---|
| `segments:read` | YES | YES | YES | YES | YES | View segment context & customer memberships |
| `segments:manage` | YES | YES | YES | NO | NO | Create/edit/refresh rule, RFM, static segments & rename ML labels |
| `interactions:read` | YES | YES | YES | YES | YES | Read standard workspace interactions & feedback |
| `interactions:read_internal` | YES | YES | YES | YES | NO | Read `visibility = 'internal_note'` entries (sensitive internal context hidden from `VIEWER`!) |
| `interactions:create` | YES | YES | NO | YES | NO | Log calls, emails, meetings, feedback, notes, follow-ups |
| `interactions:update` | YES | YES | NO | YES | NO | Edit own/workspace notes & complete follow-ups (never alter ingested raw payloads silently!) |
| `support:read` *(already live!)* | YES | YES | YES | YES | YES | Inspect support tickets & event history |
| `support:create` | YES | YES | NO | YES | NO | Open manual support tickets |
| `support:update` | YES | YES | NO | YES | NO | Edit ticket metadata, priority, category, transition status |
| `support:assign` | YES | YES | NO | YES | NO | Assign ticket to active org member *(optional tightening: restrict cross-agent reassignment to `OWNER`/`ADMIN` if required by policy)* |
| `support:resolve` | YES | YES | NO | YES | NO | Mark ticket `resolved` / `closed` with mandatory resolution summary |
| `campaigns:read` | YES | YES | YES | NO | YES | View campaigns, frozen audiences & engagement metrics |
| `campaigns:preview` | YES | YES | YES | NO | NO | Run audience preview queries across customer cohorts |
| `campaigns:manage` | YES | YES | YES | NO | NO | Create/edit drafts, lock `campaign_members`, transition status, record historical events |

*(Check: `VIEWER` remains strictly read-only with zero `internal_note` visibility and zero audience preview execution. `SUPPORT_AGENT` gains targeted CX/ticket write access while staying blocked from `ingestion:*`, `customers:merge*`, `segments:manage`, `campaigns:*`, `ml:*`, and `audit:read`!)*

---

## 3. Domain-Specific Security Controls & Threat Review

| Area | Threat / Risk | Required Control |
|---|---|---|
| **Cross-Tenant Entity Linking** | Linking Org A's ticket/interaction/campaign to Org B's customer, order, segment, or assignee user | Composite tenant FKs `(customer_id, organization_id)`, `(order_id, organization_id)`, `(segment_id, organization_id)`, `(source_system_id, organization_id)`, `(ticket_id, organization_id)` + forced RLS. For `assigned_to_user_id` / `owner_user_id` (referencing global `users.id`), service **must verify** active `organization_memberships` row for `(user_id, principal.organization_id)`! |
| **Interaction Visibility (`internal_note`)** | `VIEWER` reading sensitive agent notes via `/interactions/{id}`, `/customers/{id}/history`, or search filters | Server-side `WHERE visibility = 'workspace'` injection whenever caller lacks `interactions:read_internal`; return `404` (not `403`, avoiding existence oracle) on direct `GET /interactions/{id}` for hidden internal notes. |
| **Rule-Based Segment Evaluator** | SQL injection or DoS via arbitrary filter expressions in `definition_json` | Strict Pydantic discriminated-union AST (`extra="forbid"`, allowlisted fields/operators, max nesting depth `3`, max predicates `20`, strict typed literals). **Zero** string-interpolated SQL or `eval()`. Always parameterized SQLAlchemy expressions scoped by `organization_id`. |
| **Campaign Audience Bulk PII Leakage** | `POST /campaigns/{id}/audience-preview` acting as a stealth PII exporter | Return aggregate counts & exclusion breakdown by default; cap optional sample rows (e.g., max `10`), omit raw email/phone unless explicitly authorized, and emit an audit event on audience lock. |
| **Stored XSS & CSV Formula Injection** | Malicious HTML/script or `=cmd|...` inside ticket `subject`/`description`, feedback `content_text`, or segment `display_name` | React escapes plain text (ban `dangerouslySetInnerHTML`); API stores raw text safely with length limits; reuse existing `c360_data_engine` CSV formula-injection neutralization before adding any future CSV export. |
| **Audit Log PII Minimization** | Copying ticket descriptions, feedback text, emails, or note contents into immutable `audit_logs.metadata_json` | Audit events record UUIDs, action names, changed field names, enum transitions (`old_status → new_status`), and counts — **never** free-text note bodies or customer PII. |
| **Feedback / Raw Payload Integrity** | Overwriting original customer feedback when editing notes or adding sentiment | Keep `sentiment_label`, `sentiment_score`, `sentiment_model_version` separate from `content_text`; record `updated_at` and audit events on manual edits. |
| **Customer Merge & Anonymization Readiness** | Orphaned or leaked PII across CX tables after merges or future `FR-049` anonymization | All queries resolve canonical customer identity consistently; document explicit anonymization scope for `interactions.content_text`, `support_tickets.description/subject`, and `campaign_members` before handling real personal data. |
| **Ingested CX File Uploads** | Malicious `.xlsm`/oversized/traversal uploads via existing `/ingestion/upload` | New DB loaders for `interactions`, `support_tickets`, `campaign_events` reuse Phase 3's `inspect_file`, size/row caps, private UUID storage, and `read_only=True, data_only=True` parsing untouched. |

---

## 4. Required Negative Security Tests (Stages 2–6)

1. Cross-tenant `SELECT`, `INSERT`, and `UPDATE` directly as `customer360_app` on all 6 new + 2 altered tables (`customer_segments`, `customer_segment_members`, `interactions`, `support_tickets`, `support_ticket_events`, `campaigns`, `campaign_members`, `campaign_events`).
2. Composite FK violation tests (Org A ticket referencing Org B customer/order; Org A campaign referencing Org B segment; Org A ticket assigned to Org B non-member user).
3. Append-only DB role check confirming `UPDATE` / `DELETE` fail with permission denied on `support_ticket_events` and `campaign_events`.
4. Full 5-role RBAC matrix tests (`401`/`403`) across every new endpoint — explicitly proving `VIEWER` cannot read `internal_note` directly or via unified `/customers/{id}/history`, and `SUPPORT_AGENT` cannot manage segments/campaigns/ML.
5. Rule-segment AST rejection tests (`extra` fields, SQL keywords, depth > 3, unallowlisted fields, cross-currency aggregations).
6. Audit log PII-redaction check confirming `content_text`/`description` never appear in `audit_logs.metadata_json`.

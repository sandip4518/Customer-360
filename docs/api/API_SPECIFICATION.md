# API Specification (Planned)

**API Prefix:** `/api/v1`  
**Framework:** FastAPI + Pydantic (OpenAPI 3.1 auto-generated once implemented)  
**Format:** JSON (`application/json`), except file uploads (`multipart/form-data`)  
**Status:** **Phases 1–7 + Phase 8 Stage 2 implemented** (`/health`, `/api/v1/auth`, `/organizations`, `/invitations`, `/source-systems`, `/ingestion`, `/customers`, `/identity-reviews`, `/customer-merges`, `/analytics`, `/ml`, `/segments`). Remaining Phase 8 groups (interactions, support tickets, campaigns) are **PLANNED**. *(Live paths use `/source-systems`, `/ingestion`, `/customer-merges`, and `/organizations/{id}/audit-logs`.)*

---

## 1. API Conventions

- **Base URL (local target):** `http://localhost:8000/api/v1`
- **Health Endpoints (outside `/api/v1`):** `GET /health` (liveness), `GET /ready` (DB readiness)
- **Authentication:** `Authorization: Bearer <access_jwt>` for all protected endpoints.
- **Tenant Context:** Derived exclusively from the verified JWT active organization (`org_id`) and checked against active `organization_memberships` in PostgreSQL. Client-supplied `organization_id` fields in request bodies/query params are ignored or rejected if mismatched.
- **Pagination Standard:** Query params `?page=1&page_size=25` (`page_size` max `100`). Response envelope:
  ```json
  {
    "items": [],
    "total": 0,
    "page": 1,
    "page_size": 25,
    "total_pages": 0
  }
  ```
- **Sorting & Filtering:** `?sort_by=<allowlisted_field>&sort_order=asc|desc`. Non-allowlisted sort fields return `422`.
- **Standard Error Envelope:**
  ```json
  {
    "error": {
      "code": "STRING_ERROR_CODE",
      "message": "Clear human-readable message",
      "details": [],
      "request_id": "uuid"
    }
  }
  ```
- **Standard Status Codes:** `200 OK`, `201 Created`, `202 Accepted`, `204 No Content`, `400 Bad Request`, `401 Unauthorized`, `403 Forbidden`, `404 Not Found`, `409 Conflict`, `413 Payload Too Large`, `415 Unsupported Media Type`, `422 Unprocessable Entity`, `429 Too Many Requests`, `500 Internal Server Error`.

---

## 2. Endpoint Groups Overview

| Group | Base Path | Phase |
|---|---|---|
| 1. Authentication | `/api/v1/auth` | Phase 1 |
| 2. Organizations | `/api/v1/organizations` | Phase 1 |
| 3. Users & Roles | `/api/v1/users` | Phase 1–2 |
| 4. Customers | `/api/v1/customers` | Phase 2 |
| 5. Customer Identifiers & Identity Resolution | `/api/v1/customers/{id}/identifiers`, `/api/v1/identity-reviews` | Phase 4 |
| 6. Orders | `/api/v1/orders` | Phase 2–3 |
| 7. Transactions | `/api/v1/transactions` | Phase 2–3 |
| 8. Interactions & Feedback | `/api/v1/interactions` | Phase 8 |
| 9. Support Tickets | `/api/v1/support-tickets` | Phase 8 |
| 10. Data Sources | `/api/v1/sources` | Phase 3 |
| 11. Data Imports & Data Quality | `/api/v1/imports` | Phase 3 |
| 12. Analytics | `/api/v1/analytics` | Phase 6 (basic in MVP) |
| 13. Segments | `/api/v1/segments` | Phase 6–8 |
| 14. Predictions & ML Models | `/api/v1/predictions`, `/api/v1/ml-models` | Phase 7 |
| 15. Administration & Audit Logs | `/api/v1/admin` | Phase 2 (audit) / Phase 9 |

---

## 3. Detailed Endpoint Specifications

### 3.1 Authentication (`/api/v1/auth`) *(Updated Phase 9 Stage 2)*

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `POST` | `/auth/register` | Register user account & initial organization (`OWNER`) (`FR-005`) | Public | Any | `{email, full_name, password, organization_name, organization_slug, default_currency?, timezone?}` | `201 AuthResponse` | Generic `409 REGISTRATION_UNAVAILABLE` on duplicate email/slug (`SEC-007`); `422` weak password; `429` rate limit (`10/300s` per IP) |
| `POST` | `/auth/login` | Issue JWT access & refresh tokens (`FR-006`) | Public | Any | `{email, password, organization_slug?}` | `200 AuthResponse` | Dummy Argon2id check on missing account (`SEC-006`); generic `401 INVALID_CREDENTIALS`; `429` rate limit (`20/60s` IP, `5/60s` IP+email) |
| `POST` | `/auth/refresh` | Exchange valid refresh token for new token pair (`FR-006`) | Refresh token | Any | `{refresh_token}` | `200 TokenPairResponse` | Row-locked rotation; reuse revokes family (`401 REFRESH_TOKEN_REUSED`); `429` rate limit (`30/60s` IP) |
| `POST` | `/auth/logout` | Revoke active refresh session (`FR-006`) | Bearer JWT | Any | `{refresh_token}` | `204` | `401` invalid token |
| `GET` | `/auth/me` | Current authenticated user, orgs, and roles (`FR-006`) | Bearer JWT | Any | — | `200 MeResponse` | `401` unauthenticated |

### 3.2 Organizations (`/api/v1/organizations`)

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `POST` | `/organizations` | Create tenant organization (`FR-001`) | Bearer JWT | Authenticated user | `{name, slug, default_currency, timezone}` | `201 {Organization}` | Unique slug (`409`); ISO 4217 currency (`422`) |
| `GET` | `/organizations/current` | Get active org details & settings (`FR-001`, `FR-004`) | Bearer JWT | Any member | — | `200 {Organization}` | `401`, `403` |
| `PATCH` | `/organizations/current/settings` | Update currency, timezone, churn days, retention (`FR-004`) | Bearer JWT | `org_admin` | `{default_currency?, timezone?, churn_inactivity_days?, retention_days?}` | `200 {Organization}` | `churn_inactivity_days > 0` (`422`); `403` |
| `GET` | `/organizations/current/members` | List org members & roles (`FR-002`) | Bearer JWT | `org_admin` | Query: pagination, `status?` | `200 Paginated<Member>` | `403` |
| `POST` | `/organizations/current/members` | Add member to org (`FR-002`) | Bearer JWT | `org_admin` | `{user_email, role_name}` | `201 {Member}` | `404` user not found; `409` duplicate member |
| `PATCH` | `/organizations/current/members/{user_id}` | Update member status or role (`FR-002`, `FR-007`) | Bearer JWT | `org_admin` | `{status?, role_name?}` | `200 {Member}` | `409` if removing last `org_admin` |

### 3.3 Users (`/api/v1/users`)

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `GET` | `/users/me` | View own profile | Bearer JWT | Any | — | `200 {User}` | `401` |
| `PATCH` | `/users/me` | Update own display name | Bearer JWT | Any | `{full_name}` | `200 {User}` | `422` invalid name |
| `GET` | `/users/roles` | List available RBAC roles & permission matrix (`FR-007`, `FR-008`) | Bearer JWT | `org_admin` | — | `200 [Role]` | `403` |

### 3.4 Customers (`/api/v1/customers`)

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `GET` | `/customers` | Search, filter, and paginate customers (`FR-010`) | Bearer JWT | All member roles | Query: `q?`, `status?`, `country_code?`, `page`, `page_size`, `sort_by?` | `200 Paginated<CustomerSummary>` | Allowlisted sort; parameterized `q`; `422` |
| `POST` | `/customers` | Manually create unified customer (`FR-009`) | Bearer JWT | `org_admin`, `crm_manager`, `data_engineer` | `{full_name?, primary_email?, primary_phone?, country_code?, city?, metadata_json?}` | `201 {Customer}` | Email/phone validation (`422`); `403` |
| `GET` | `/customers/{customer_id}` | Fetch core customer record (`FR-009`) | Bearer JWT | All member roles | — | `200 {Customer}` | `404` if missing or belongs to another org |
| `PATCH` | `/customers/{customer_id}` | Update customer attributes (`FR-009`) | Bearer JWT | `org_admin`, `crm_manager`, `data_engineer` | Partial customer fields | `200 {Customer}` | Rejects cross-org / merged edits (`404`/`409`) |
| `GET` | `/customers/{customer_id}/profile` | Unified Customer 360 profile + spend summary (`FR-011`) | Bearer JWT | All member roles | — | `200 {customer, identifiers, metrics_by_currency, recent_activity, merged_into_customer_id}` | `404` cross-org |
| `GET` | `/customers/{customer_id}/timeline` | Chronological customer activity timeline (`FR-013`, `FR-044`) | Bearer JWT | All member roles | Query: `event_type?`, `from?`, `to?`, pagination | `200 Paginated<TimelineEvent>` | `422` invalid date range |
| `GET` | `/customers/{customer_id}/export` | Export tenant-scoped customer personal & operational data (`FR-049`) | Bearer JWT | `OWNER`, `ADMIN` (`org:update`) | — | `200 CustomerExportResponse` | `403`, `404`; audit logged (counts only) |
| `POST` | `/customers/{customer_id}/anonymize` | Anonymize structured PII on authorized privacy request (`FR-049`) | Bearer JWT | `OWNER`, `ADMIN` (`org:update`) | `{reason}` | `200 CustomerAnonymizeResponse` | `403`, `404`, `409` (`ALREADY_ANONYMIZED`/`CUSTOMER_MERGED`); reason SHA-256 hashed in audit log; discloses preserved & free-text/staging counts |

### 3.5 Customer Identifiers & Identity Resolution

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `GET` | `/customers/{customer_id}/identifiers` | List linked external identifiers (`FR-012`) | Bearer JWT | All member roles | — | `200 [CustomerIdentifier]` | `404` cross-org |
| `POST` | `/customers/{customer_id}/identifiers` | Link new identifier with provenance (`FR-012`, `FR-026`) | Bearer JWT | `org_admin`, `crm_manager`, `data_engineer` | `{identifier_type, raw_value, source_system_id?, is_verified?}` | `201 {CustomerIdentifier}` | `409` verified conflict on another customer |
| `DELETE` | `/customers/{customer_id}/identifiers/{identifier_id}` | Unlink identifier (`FR-012`) | Bearer JWT | `org_admin`, `crm_manager`, `data_engineer` | — | `204` | `404`; audit logged |
| `GET` | `/identity-reviews` | List uncertain/conflicting match reviews (`FR-027`–`FR-029`) | Bearer JWT | `org_admin`, `crm_manager`, `data_engineer`, `data_analyst` | Query: `status?`, `review_type?`, pagination | `200 Paginated<IdentityReview>` | `403` |
| `GET` | `/identity-reviews/{review_id}` | Side-by-side review candidate detail (`FR-029`) | Bearer JWT | `org_admin`, `crm_manager`, `data_engineer` | — | `200 {review, primary_customer, candidate_customer}` | `404` |
| `POST` | `/identity-reviews/{review_id}/resolve` | Approve merge, reject distinct, or defer (`FR-029`, `FR-030`) | Bearer JWT | `org_admin`, `crm_manager`, `data_engineer` | `{decision, surviving_customer_id?, reason}` | `200 {review, merge_history_id?}` | Atomic merge; `409` already resolved |
| `POST` | `/identity-merges/{merge_id}/reverse` | Reverse an erroneous merge (`FR-030`) | Bearer JWT | `org_admin`, `crm_manager` | `{reason}` | `200 {merge_id, is_reversed: true}` | `409` already reversed |

### 3.6 Orders (`/api/v1/orders`)

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `GET` | `/orders` | List/filter orders | Bearer JWT | All member roles | Query: `customer_id?`, `status?`, `from?`, `to?`, pagination | `200 Paginated<OrderSummary>` | `422` invalid range |
| `GET` | `/orders/{order_id}` | Order detail with line items | Bearer JWT | All member roles | — | `200 {Order, items}` | `404` cross-org |

### 3.7 Transactions (`/api/v1/transactions`)

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `GET` | `/transactions` | List/filter payments & refunds | Bearer JWT | `org_admin`, `data_analyst`, `data_engineer`, `crm_manager`, `support_agent` | Query: `customer_id?`, `order_id?`, `type?`, `status?`, pagination | `200 Paginated<Transaction>` | `403`, `422` |

### 3.8 Interactions & Feedback (`/api/v1/interactions`) *(Phase 8)*

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `GET` | `/interactions` | List customer interactions & feedback (`FR-043`, `FR-044`) | Bearer JWT | All member roles | Query: `customer_id?`, `type?`, `sentiment?`, pagination | `200 Paginated<Interaction>` | `422` |
| `POST` | `/interactions` | Record customer feedback/interaction (`FR-043`) | Bearer JWT | `org_admin`, `crm_manager`, `support_agent` | `{customer_id, interaction_type, channel?, content_text?, rating_value?, rating_scale?, occurred_at}` | `201 {Interaction}` | Validate rating vs scale (`422`) |

### 3.9 Support Tickets (`/api/v1/support-tickets`) *(Phase 8)*

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `GET` | `/support-tickets` | List/filter support tickets (`FR-042`) | Bearer JWT | All member roles | Query: `customer_id?`, `status?`, `priority?`, pagination | `200 Paginated<SupportTicket>` | `422` |
| `GET` | `/support-tickets/{ticket_id}` | Support ticket detail (`FR-042`) | Bearer JWT | All member roles | — | `200 {SupportTicket}` | `404` cross-org |

### 3.10 Data Sources (`/api/v1/sources`)

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `GET` | `/sources` | List registered source systems (`FR-014`) | Bearer JWT | `org_admin`, `data_engineer`, `data_analyst` | Query: `is_active?` | `200 [SourceSystem]` | `403` |
| `POST` | `/sources` | Register source system (`FR-014`) | Bearer JWT | `org_admin`, `data_engineer`, `data_analyst` | `{system_key, name, system_type}` | `201 {SourceSystem}` | `409` duplicate `system_key` |
| `PATCH` | `/sources/{source_id}` | Update name or active flag (`FR-014`) | Bearer JWT | `org_admin`, `data_engineer` | `{name?, is_active?}` | `200 {SourceSystem}` | `404` cross-org |

### 3.11 Data Imports & Quality (`/api/v1/imports`)

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `POST` | `/imports/upload` | Upload CSV/XLSX and execute/stage batch (`FR-015`–`FR-020`) | Bearer JWT | `org_admin`, `data_engineer`, `data_analyst` | `multipart/form-data`: `file`, `source_system_id`, `dataset_type` | `201 {IngestionBatch}` | `413` too large; `415` bad type (`.xlsm`, `.exe`); `409` duplicate checksum |
| `GET` | `/imports/batches` | List ingestion batches (`FR-020`, `FR-048`) | Bearer JWT | `org_admin`, `data_engineer`, `data_analyst` | Query: `status?`, `source_system_id?`, pagination | `200 Paginated<IngestionBatch>` | `403` |
| `GET` | `/imports/batches/{batch_id}` | Batch detail & status counts (`FR-020`) | Bearer JWT | `org_admin`, `data_engineer`, `data_analyst` | — | `200 {IngestionBatch}` | `404` cross-org |
| `GET` | `/imports/batches/{batch_id}/errors` | Row-level validation errors (`FR-021`) | Bearer JWT | `org_admin`, `data_engineer`, `data_analyst` | Query: pagination | `200 Paginated<IngestionRecordError>` | `404` cross-org |
| `GET` | `/imports/batches/{batch_id}/quality` | Data quality summary report (`FR-022`) | Bearer JWT | `org_admin`, `data_engineer`, `data_analyst` | — | `200 {DataQualityReport}` | `404` cross-org |
| `POST` | `/imports/batches/{batch_id}/retry` | Retry failed rows idempotently (`FR-019`, `FR-021`) | Bearer JWT | `org_admin`, `data_engineer`, `data_analyst` | — | `200 {IngestionBatch}` | Zero duplicate loads |

### 3.12 Analytics (`/api/v1/analytics`)

| Method | Path | Purpose | Auth | Role | Request Schema | Response Schema | Key Validation & Errors |
|---|---|---|---|---|---|---|---|
| `GET` | `/analytics/overview` | Total/active/new customers, CLV, AOV, Repeat Purchase Rate (`FR-031`–`FR-034`) | Bearer JWT | `org_admin`, `data_analyst`, `crm_manager`, `marketing_analyst`, `viewer` | Query: `from?`, `to?`, `active_window_days?` | `200 {metrics, by_currency, window_metadata}` | Zero-order safe (`null`/`0.00`) |
| `GET` | `/analytics/retention` | Cohort & period retention (`FR-035`) *(Phase 6)* | Bearer JWT | Analytics roles | Query: `cohort_period=month|quarter`, `from?`, `to?` | `200 {cohorts, formula_metadata}` | `422` invalid period |
| `GET` | `/analytics/churn` | Domain-configured churn rate (`FR-036`) *(Phase 6)* | Bearer JWT | Analytics roles | Query: `inactivity_days?`, `as_of_date?` | `200 {churn_rate, numerator, denominator, inactivity_days, window}` | Uses org default if omitted |
| `GET` | `/analytics/rfm` | RFM scores and segment counts (`FR-037`) *(Phase 6)* | Bearer JWT | Analytics roles | Query: `as_of_date?`, pagination | `200 {summary, items}` | Handles `< 5` customers cleanly |
| `GET` | `/analytics/data-quality` | Org-wide data quality roll-up (`FR-022`) | Bearer JWT | `org_admin`, `data_engineer`, `data_analyst` | Query: `from?`, `to?` | `200 {dimensions, by_source}` | `403` |

### 3.13 Segments (`/api/v1/segments`) *(Phase 8 Stage 2 — Active; `/api/v1/ml/segments/*` preserved)*

| Method | Path | Purpose | Permission |
|---|---|---|---|
| `POST` | `/segments` | Create unified segment (`ml_kmeans`, `rfm`, `rule`, `static`) | `segments:create` |
| `GET` | `/segments` | List paginated segments (type/status/currency/historical filters) | `segments:read` |
| `GET` | `/segments/{segment_id}` | Single tenant-scoped segment snapshot detail | `segments:read` |
| `PATCH` | `/segments/{segment_id}` | Update metadata, definition, or lifecycle (`archived` requires `segments:manage`) | `segments:update` |
| `POST` | `/segments/{segment_id}/refresh` | Atomically publish a new immutable snapshot version | `segments:refresh` |
| `GET` | `/segments/{segment_id}/members` | Paginated current or historical memberships | `segments:members:read` |
| `GET` | `/segments/{segment_id}/snapshots` | Immutable snapshot version history for logical segment | `segments:read` |
| `GET` | `/segments/{segment_id}/statistics` | Currency-separated segment KPIs (Phase 6 CTEs) | `segments:read` |
| `POST` | `/segments/{segment_id}/members` | Add canonical customers to a `static` segment | `segments:members:manage` |
| `DELETE` | `/segments/{segment_id}/members/{customer_id}` | Soft-remove member from `static` segment (preserves history) | `segments:members:manage` |

### 3.13b Customer Experience (`/api/v1/interactions`, `/followups`, `/feedback`) *(Phase 8 Stage 3 — Active)*

| Method | Path | Purpose | Permission |
|---|---|---|---|
| `POST` | `/interactions` | Create interaction or note (`internal_note` requires `interactions:read_internal`) | `interactions:create` |
| `GET` | `/interactions` | Paginated authorized interactions (SQL visibility push-down) | `interactions:read` |
| `GET` | `/interactions/{interaction_id}` | Interaction detail (`404` on unauthorized `internal_note`) | `interactions:read` |
| `PATCH` | `/interactions/{interaction_id}` | Update authorized interaction/note | `interactions:update` |
| `GET` | `/customers/{customer_id}/interactions` | Customer-scoped authorized interactions | `interactions:read` |
| `GET` | `/customers/{customer_id}/history` | SQL-backed `UNION ALL` timeline across 8 event types (filterable, paginated) | `customers:read` |
| `POST` | `/followups` | Create customer follow-up task | `followups:create` |
| `GET` | `/followups` | List follow-up tasks (`status`, `priority`, `due_state=overdue|upcoming`) | `followups:read` |
| `GET` | `/followups/{followup_id}` | Single follow-up (masks internal `interaction_id` when unauthorized) | `followups:read` |
| `PATCH` | `/followups/{followup_id}` | Update, assign, complete, or cancel follow-up | `followups:update` |
| `POST` | `/feedback` | Record structured feedback (`nps`, `csat`, `ces`, `survey`, `review`, `general`) | `feedback:create` |
| `GET` | `/feedback` | List tenant-scoped feedback entries | `feedback:read` |
| `GET` | `/feedback/nps` | Currency-independent aggregate NPS (`insufficient_data` when 0 scored) | `feedback:read` |
| `GET` | `/feedback/{feedback_id}` | Single tenant-scoped feedback record | `feedback:read` |

### 3.13c Support Tickets (`/api/v1/support-tickets`) *(Phase 8 Stage 4 — Active)*

| Method | Path | Purpose | Permission |
|---|---|---|---|
| `POST` | `/support-tickets` | Create support ticket with atomic org-scoped `ticket_number` | `support_tickets:create` |
| `GET` | `/support-tickets` | Paginated tickets (status/priority/category/assignee/unassigned/date/search filters) | `support_tickets:read` |
| `GET` | `/support-tickets/{ticket_id}` | Single tenant-scoped ticket detail | `support_tickets:read` |
| `PATCH` | `/support-tickets/{ticket_id}` | Metadata-only update (`subject`/`description`/`category`/`priority`/`channel`, optimistic `expected_version`) | `support_tickets:update` |
| `POST` | `/support-tickets/{ticket_id}/assign` | Assign or unassign active organization member | `support_tickets:assign` |
| `POST` | `/support-tickets/{ticket_id}/status` | Operational transition among `open`, `in_progress`, `pending` | `support_tickets:update` |
| `POST` | `/support-tickets/{ticket_id}/resolve` | Resolve ticket with required `resolution_summary` | `support_tickets:resolve` |
| `POST` | `/support-tickets/{ticket_id}/reopen` | Reopen resolved ticket (clears `resolved_at`/`summary`, preserves history) | `support_tickets:resolve` |
| `POST` | `/support-tickets/{ticket_id}/close` | Close resolved ticket (terminal state) | `support_tickets:close` |
| `GET` | `/support-tickets/{ticket_id}/events` | Paginated append-only lifecycle events | `support_tickets:read_events` |
| `GET` | `/customers/{customer_id}/support-tickets` | Customer-scoped tickets | `support_tickets:read` |

### 3.13d Campaigns (`/api/v1/campaigns`) *(Phase 8 Stage 5 — Active)*

| Method | Path | Purpose | Permission |
|---|---|---|---|
| `POST` | `/campaigns` | Create draft campaign with sequential `CMP-000001` code | `campaigns:create` |
| `GET` | `/campaigns` | Paginated campaigns (status/type/objective/owner/segment/search filters) | `campaigns:read` |
| `GET` | `/campaigns/{campaign_id}` | Single tenant-scoped campaign detail | `campaigns:read` |
| `PATCH` | `/campaigns/{campaign_id}` | Metadata-only update (`status`/`code`/`org` forbidden; `expected_version`) | `campaigns:update` |
| `POST` | `/campaigns/{campaign_id}/activate` | Transition `draft -> active` (no outbound send) | `campaigns:activate` |
| `POST` | `/campaigns/{campaign_id}/pause` | Transition `active -> paused` | `campaigns:activate` |
| `POST` | `/campaigns/{campaign_id}/resume` | Transition `paused -> active` | `campaigns:activate` |
| `POST` | `/campaigns/{campaign_id}/complete` | Transition `active/paused -> completed` | `campaigns:manage` |
| `POST` | `/campaigns/{campaign_id}/archive` | Transition `draft/completed -> archived` (terminal) | `campaigns:manage` |
| `GET` | `/campaigns/{campaign_id}/audience` | List frozen audience members (current or `snapshot_version`) | `campaigns:read` |
| `POST` | `/campaigns/{campaign_id}/audience/snapshot` | Freeze canonical audience snapshot (`segment_snapshot` or `static_list`) | `campaigns:manage_audience` |
| `GET` | `/campaigns/{campaign_id}/events` | Paginated append-only engagement events | `campaigns:read`, `campaigns:read_events` |
| `POST` | `/campaigns/{campaign_id}/events` | Append manual engagement event (dedup vs `EVENT_ID_CONFLICT`) | `campaigns:create` |
| `GET` | `/campaigns/{campaign_id}/summary` | Canonical-deduplicated event counts (`insufficient_data` if 0; no ROI) | `campaigns:read`, `campaigns:read_events` |
| `GET` | `/customers/{customer_id}/campaign-events` | Customer-scoped campaign events | `customers:read`, `campaigns:read`, `campaigns:read_events` |

### 3.14 ML Model Registry, Predictions & Segments (`/api/v1/ml`) *(Phase 7 Stage 5 — Active)*

Full request/response schemas, RBAC permissions, and error codes are documented in [PHASE_7_ML_API_REFERENCE.md](../phase-7/PHASE_7_ML_API_REFERENCE.md). Note: Stage 5 exposes persistence/registry APIs only — no `/training/*` or live inference endpoints exist yet.

| Method | Path | Purpose | Permission |
|---|---|---|---|
| `GET` | `/ml/models` | List registered ML models (paginated, filterable) | `ml:read` |
| `POST` | `/ml/models` | Register a new ML model version (`is_active` starts `false`) | `ml:train` |
| `GET` | `/ml/models/active/{model_type}` | Get active production model for `model_type` | `ml:read` |
| `GET` | `/ml/models/{model_id}` | Single model metadata (never leaks `artifact_key`) | `ml:read` |
| `GET` | `/ml/models/{model_id}/versions` | List all versions for the model's type | `ml:read` |
| `GET` | `/ml/models/{model_id}/evaluation` | Retrieve evaluation metrics & sample counts | `ml:read` |
| `PATCH` | `/ml/models/{model_id}/status` | Transition lifecycle state (never activates) | `ml:train` (`ml:manage` for `retired`) |
| `POST` | `/ml/models/{model_id}/activate` | Atomically promote a trained `production` model | `ml:manage` |
| `POST` | `/ml/models/{model_id}/retire` | Retire model version (deactivates if active) | `ml:manage` |
| `GET` | `/ml/predictions` | Read paginated append-only supervised predictions | `ml:read` |
| `GET` | `/ml/predictions/{prediction_id}` | Read single tenant-scoped prediction record | `ml:read` |
| `POST` | `/ml/predictions` | Persist idempotent supervised prediction records | `ml:predict` |
| `POST` | `/ml/predictions/churn` | Run churn probability inference (active production model only) | `ml:predict` |
| `POST` | `/ml/predictions/propensity` | Run purchase propensity inference (active production model only) | `ml:predict` |
| `POST` | `/ml/predictions/clv` | Run single-currency predicted CLV inference | `ml:predict` |
| `POST` | `/ml/predictions/batch` | Bounded batch inference with per-customer outcomes | `ml:predict` |
| `GET` | `/ml/monitoring/models` | Paginated model health snapshots (`NOT_MONITORED` if 0 requests) | `ml:read` |
| `GET` | `/ml/monitoring/models/{model_id}/health` | Model health, telemetry, and error categories | `ml:read` |
| `GET` | `/ml/monitoring/models/{model_id}/predictions` | Volume, latency percentiles (`p50/p95/p99`), and output drift | `ml:read` |
| `GET` | `/ml/monitoring/models/{model_id}/drift` | Feature drift vs reference window | `ml:read` |
| `GET` | `/ml/monitoring/models/{model_id}/performance` | Outcome-based evaluation on matured labels | `ml:read` |
| `GET` | `/ml/monitoring/events` | Paginated monitoring events | `ml:read` |
| `GET` | `/ml/monitoring/events/{event_id}` | Single tenant-scoped monitoring event | `ml:read` |
| `PATCH` | `/ml/monitoring/events/{event_id}/status` | Acknowledge or resolve monitoring event | `ml:manage` |
| `GET` | `/ml/segments` | List customer segment snapshots | `ml:read` |
| `POST` | `/ml/segments/snapshots` | Persist segment snapshot and memberships atomically | `ml:predict` |
| `GET` | `/ml/segments/{segment_id}/members` | Read paginated segment memberships | `ml:read` |

### 3.15 Administration & Audit Logs *(Live Organization-Scoped Routes — Updated Phase 9)*

> **Route Alignment Note (`SEC-016`):** The Phase 0 draft originally proposed `/api/v1/admin/*` routes. The live implementation mounts organization-scoped governance routes directly under `/api/v1/organizations/{organization_id}/*` enforcing the 5-role / 68-permission RBAC model (`roles:read`, `audit:read`).

| Method | Path | Purpose | Auth | Permission | Query / Response | Key Validation & Errors |
|---|---|---|---|---|---|---|
| `GET` | `/organizations/{organization_id}/audit-logs` | Query immutable org audit logs (`FR-046`) | Bearer JWT | `audit:read` (`OWNER`/`ADMIN`) | Query: `action?`, `resource_type?`, `actor_user_id?`, `date_from?`, `date_to?`, `limit` (`1..500`, default `100`), `offset` (`>=0`) → `200 list[AuditLogResponse]` | `403` without `audit:read`; read-only |
| `GET` | `/organizations/{organization_id}/permissions` | View caller's effective roles/permissions & role matrix (`FR-047`) | Bearer JWT | Active org member (`role_matrix` requires `roles:read`) | `200 PermissionsResponse` | `403` non-member |
| `GET` | `/ingestion/batches` | List operational import batches & counts (`FR-048`) | Bearer JWT | `ingestion:read` | Paginated batches | `403` |

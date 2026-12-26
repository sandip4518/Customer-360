# Phase 8 — API Gap Analysis

**Baseline:** `d3a16c0` · **Live FastAPI OpenAPI Routes:** **88**  
**API Prefix:** `/api/v1` (except `/health/live`, `/health/ready`)

---

## 1. Existing Live Route Inventory (88 Routes Verified)

| Tag / Group | Base Path | Live Count | Key Capabilities & Permission Scope |
|---|---|---:|---|
| Health | `/health/live`, `/health/ready` | 2 | Public liveness & DB readiness |
| Authentication | `/api/v1/auth/*` | 5 | `register`, `login`, `refresh`, `logout`, `me` |
| Invitations | `/api/v1/invitations/*` | 2 | `accept`, `reject` |
| Organizations | `/api/v1/organizations/*` | 11 | Org CRUD, settings, members, invitations, roles/perms, ownership transfer, read-only `audit-logs` |
| Source Systems | `/api/v1/source-systems/*` | 5 | Registry CRUD + soft deactivate (`source_systems:*`) |
| Data Ingestion | `/api/v1/ingestion/*` | 8 | Upload, list/get batches, records, errors, validation summary, retry, cancel (`ingestion:*`) |
| Customers | `/api/v1/customers/*` | 10 | CRUD, search, profile, identifiers, history, sources, merge, merge-history (`customers:*`) |
| Identity Reviews | `/api/v1/identity-reviews/*` | 5 | Queue list/detail, approve, reject, request-information (`identity_reviews:*`) |
| Customer Merges | `/api/v1/customer-merges/{merge_id}/reverse` | 1 | Reversible merge (`customers:merge_reverse`) |
| Analytics | `/api/v1/analytics/*` | 12 | `overview`, `customers`, `revenue`, `orders`, `aov`, `clv`, `repeat-purchase-rate`, `retention`, `churn`, `rfm`, `rfm/segments`, `definitions` (`analytics:read`) |
| ML Registry & Inference | `/api/v1/ml/*` | 19 | Models (9), Predictions (7 incl. `/churn`, `/propensity`, `/clv`, `/batch`), Segments (3: `GET /ml/segments`, `POST /ml/segments/snapshots`, `GET /ml/segments/{id}/members`) |
| ML Monitoring | `/api/v1/ml/monitoring/*` | 8 | Models health/drift/predictions/performance, events list/detail/status (`ml:read`, `ml:manage`) |
| **Total** | — | **88** | Zero endpoints for non-ML segments, interactions, notes, follow-ups, support tickets, or campaigns |

### Route Naming Drift vs Phase 0 Spec
Phase 0 [API_SPECIFICATION.md](../api/API_SPECIFICATION.md) proposed `/sources`, `/imports`, `/identity-merges`, and `/admin/audit-logs`. Live routes use `/source-systems`, `/ingestion`, `/customer-merges`, and `/organizations/{id}/audit-logs`. **Phase 8 must follow the live route conventions** and never create duplicate aliases.

---

## 2. Proposed Phase 8 REST API Surface (Non-Colliding)

All endpoints follow existing project conventions:
- Tenant derived strictly from verified JWT active organization (never trusting client `organization_id`).
- Pagination: `?page=1&page_size=25` (`page_size <= 100`) returning `{items, total, page, page_size, total_pages}`.
- Standard error envelope `{error: {code, message, details, request_id}}`.
- Allowlisted `sort_by` and `sort_order=asc|desc` (`422` otherwise).
- Empty states return `200` with `items: [], total: 0` (and `null` ratios where denominator is `0` — never fake metrics).

### 2.1 Business & Lifecycle Segments (`/api/v1/segments`) — Stage 2
*(Existing `/api/v1/ml/segments/*` remains untouched for ML K-Means snapshots!)*

| Method | Path | Permission | Filters / Sorting / Notes |
|---|---|---|---|
| `GET` | `/api/v1/segments` | `segments:read` | `segment_type?`, `is_active?`, `q?`, `sort_by` (`name`, `member_count`, `last_refreshed_at`, `created_at`), pagination |
| `POST` | `/api/v1/segments` | `segments:manage` | Create `rule`, `rfm`, or `static` segment; validates rule AST (`extra="forbid"`); `409` duplicate `segment_key` |
| `GET` | `/api/v1/segments/{segment_id}` | `segments:read` | Segment detail, definition JSON, snapshot version, refresh metadata |
| `PATCH` | `/api/v1/segments/{segment_id}` | `segments:manage` | Update `display_name`, `description`, `is_active`, or rule `definition_json` (works for renaming ML `cluster_N` labels too!) |
| `POST` | `/api/v1/segments/{segment_id}/refresh` | `segments:manage` | Re-evaluate `rule` or `rfm` segment into `snapshot_version + 1` atomically; `409` on `ml_kmeans` (must run ML snapshot) |
| `GET` | `/api/v1/segments/{segment_id}/members` | `segments:read` | `snapshot_version?`, `include_historical?`, `q?`, pagination |
| `POST` | `/api/v1/segments/{segment_id}/members` | `segments:manage` | Add canonical customer IDs to `static` segment (`409` on non-static) |
| `DELETE` | `/api/v1/segments/{segment_id}/members/{customer_id}` | `segments:manage` | Soft-remove (`is_current=false, removed_at=now()`) from `static` segment |
| `GET` | `/api/v1/segments/{segment_id}/analytics` | `segments:read` + `analytics:read` | Currency-separated customer count, active %, revenue, AOV, historical CLV reusing Phase 6 CTEs |
| `GET` | `/api/v1/customers/{customer_id}/segments` | `customers:read` + `segments:read` | Active & historical memberships across ML, RFM, rule, and static segments |

### 2.2 Customer Interactions, Notes & Follow-Ups (`/api/v1/interactions`) — Stage 3

| Method | Path | Permission | Filters / Sorting / Notes |
|---|---|---|---|
| `GET` | `/api/v1/interactions` | `interactions:read` | `customer_id?`, `interaction_type?`, `channel?`, `visibility?`, `owner_user_id?`, `follow_up_status?`, `from?`, `to?`, `overdue_only?`, pagination *(excludes `internal_note` unless caller holds `interactions:read_internal`!)* |
| `POST` | `/api/v1/interactions` | `interactions:create` | Create interaction/note/feedback/NPS; validates `rating_value` vs `rating_scale` (`422`) and `internal_note` permission |
| `GET` | `/api/v1/interactions/{interaction_id}` | `interactions:read` | Single record (`404` cross-org or unauthorized `internal_note`) |
| `PATCH` | `/api/v1/interactions/{interaction_id}` | `interactions:update` | Update note/follow-up fields (preserves `content_text` raw feedback integrity or logs edit audit) |
| `GET` | `/api/v1/customers/{customer_id}/interactions` | `customers:read` + `interactions:read` | Scoped alias returning paginated interactions for profile tab (avoids client-side filtering errors) |
| `GET` | `/api/v1/customers/{customer_id}/history` *(extended)* | `customers:read` | **Non-breaking extension** adding `?event_types=&channel=&from=&to=` and unifying `interaction`, `support_ticket`, `campaign_event`, `ml_prediction`, `segment_membership` with existing 5 types; replace hardcoded `100`/`50` Python caps with proper SQL `UNION ALL` / keyset or bounded pagination! |

*(Note: `GET /api/v1/customers/{id}/timeline` is NOT added to avoid duplicating `/customers/{id}/history`!)*

### 2.3 Support Tickets (`/api/v1/support-tickets`) — Stage 4

| Method | Path | Permission | Filters / Sorting / Notes |
|---|---|---|---|
| `GET` | `/api/v1/support-tickets` | `support:read` | `customer_id?`, `status?`, `priority?`, `category?`, `assigned_to_user_id?`, `channel?`, `unassigned_only?`, `from?`, `to?`, `q?`, pagination |
| `POST` | `/api/v1/support-tickets` | `support:create` | Manual ticket creation; validates canonical `customer_id` (and optional `order_id` & active-org assignee) |
| `GET` | `/api/v1/support-tickets/{ticket_id}` | `support:read` | Ticket detail + linked customer/order summary + optional event count |
| `PATCH` | `/api/v1/support-tickets/{ticket_id}` | `support:update` | Update `subject`, `description`, `category`, `priority`, `channel` |
| `POST` | `/api/v1/support-tickets/{ticket_id}/assign` | `support:assign` | Assign/unassign active organization member (`404`/`422` for non-member or cross-org user) |
| `POST` | `/api/v1/support-tickets/{ticket_id}/status` | `support:update` (`support:resolve` for `resolved`/`closed`) | Enforced transition state machine; requires `resolution_summary` for `resolved`; writes `support_ticket_events` |
| `GET` | `/api/v1/support-tickets/{ticket_id}/events` | `support:read` | Paginated append-only ticket audit/transition history |
| `GET` | `/api/v1/customers/{customer_id}/support-tickets` | `customers:read` + `support:read` | Customer profile ticket tab view |

### 2.4 Campaigns & Audience Targeting (`/api/v1/campaigns`) — Stage 5

| Method | Path | Permission | Filters / Sorting / Notes |
|---|---|---|---|
| `GET` | `/api/v1/campaigns` | `campaigns:read` | `status?`, `channel?`, `target_segment_id?`, `q?`, pagination |
| `POST` | `/api/v1/campaigns` | `campaigns:manage` | Create `draft` campaign linked optionally to tenant-scoped `target_segment_id` |
| `GET` | `/api/v1/campaigns/{campaign_id}` | `campaigns:read` | Campaign detail, audience definition, lifecycle timestamps, member count |
| `PATCH` | `/api/v1/campaigns/{campaign_id}` | `campaigns:manage` | Edit `draft`/`scheduled` metadata & target segment (`409` if `completed`/`archived`) |
| `POST` | `/api/v1/campaigns/{campaign_id}/audience-preview` | `campaigns:preview` | Returns deduplicated canonical customer count, exclusion counts (merged/anonymized/unsubscribed), and optional bounded sample (no PII bulk dump!) |
| `POST` | `/api/v1/campaigns/{campaign_id}/lock-audience` | `campaigns:manage` | Atomically freezes `campaign_members` snapshot from target segment/rules (`409` if already locked unless explicit re-snapshot flag in `draft`) |
| `POST` | `/api/v1/campaigns/{campaign_id}/status` | `campaigns:manage` | Transition `draft` → `scheduled` → `active` → `completed` → `archived` (`active` requires locked audience or explicit event-tracking-only flag) |
| `GET` | `/api/v1/campaigns/{campaign_id}/members` | `campaigns:read` | Paginated frozen audience snapshot (`status?`) |
| `GET` | `/api/v1/campaigns/{campaign_id}/events` | `campaigns:read` | Paginated `campaign_events` (`event_type?`, `customer_id?`, `from?`, `to?`) |
| `POST` | `/api/v1/campaigns/{campaign_id}/events` | `campaigns:manage` | Record validated historical engagement event (optional idempotent `external_event_id`) |
| `GET` | `/api/v1/campaigns/{campaign_id}/analytics` | `campaigns:read` + `analytics:read` | Funnel counts (`sent`, `delivered`, `opened`, `clicked`, `converted`, `bounced`, `unsubscribed`), rates (`null` if denominator `0`), truthful empty state when `0` events |
| `GET` | `/api/v1/customers/{customer_id}/campaigns` | `customers:read` + `campaigns:read` | Campaign memberships & engagement summary for customer profile |

---

## 3. Existing Endpoint Reuse & Duplication Avoidance

- **Do NOT add** `/api/v1/customers/{id}/timeline` (extend `/customers/{id}/history`).
- **Do NOT duplicate** `/api/v1/ml/segments/*` (leave ML snapshot persistence intact; `/api/v1/segments` handles unified listing/management across all 4 `segment_type`s).
- **Do NOT add** `/api/v1/campaigns/{id}/send` (no outbound delivery integration).
- **Do NOT add** `DELETE` endpoints for `interactions`, `support_tickets`, `support_ticket_events`, `campaigns`, or `campaign_events` (soft status transitions / `archived` preserve provenance).
- **Reuse** `POST /api/v1/ingestion/upload` with `dataset_type` values `interactions`, `support_tickets`, `campaign_events` by adding DB loaders behind `ingestion_service.py` — no separate upload routes needed!

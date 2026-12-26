# Phase 8 — Requirements Gap Analysis

**Baseline:** `d3a16c0` (Alembic head `0007_phase7_ml_monitoring`)  
**Reference Specs:** [PRD.md](../product/PRD.md), [FUNCTIONAL_REQUIREMENTS.md](../product/FUNCTIONAL_REQUIREMENTS.md), [USER_STORIES.md](../product/USER_STORIES.md)

Priority legend uses MoSCoW scoped to **Phase 8 MVP** vs **Post-MVP / Deferred**:
- **MVP (Phase 8 Core):** Essential operational workflow with clear dependency chain and proportionate effort.
- **Post-MVP (Phase 8+ / Deferred):** High value later, but adds disproportionate complexity, external dependencies, or premature scope.

---

## 1. Segmentation Management (`FR-038`, `US-022`)

| Requirement | Existing Capability | Gap | Dependency | Effort | Recommendation |
|---|---|---|---|---|---|
| **ML-generated segment snapshots** | `kmeans.py` + `customer_segments` / `customer_segment_members` + 3 `/api/v1/ml/segments/*` endpoints | Cannot trigger K-Means snapshot creation from stored model via API; no business-friendly `display_name`/description rename endpoint | `ml_models` (`0006`) | Small | **MVP (Stage 2)** — add rename/metadata update & snapshot comparison without altering K-Means algorithm |
| **Business-defined / rule-based segments** | None persisted (RFM is computed dynamically only) | No `segment_type`, `definition_json`, safe AST rule evaluator, or refresh endpoint; `model_id` is currently `NOT NULL` | `customer_segments` evolution | Medium | **MVP (Stage 2)** — structured JSON rule AST translated strictly via parameterized SQLAlchemy (never raw SQL strings) |
| **RFM segment snapshots** | Ephemeral `/api/v1/analytics/rfm*` | Cannot persist/freeze RFM labels for campaign targeting or historical movement tracking | Phase 6 RFM utils | Small | **MVP (Stage 2)** — reuse `analytics/utils/rfm.py` directly; zero duplicated formula |
| **Static customer lists** | None | No manual add/remove membership endpoints with audit logging | `customers` | Small | **MVP (Stage 2)** — simple curated canonical customer set |
| **Customer membership history & refresh versioning** | Partial (`uq_segment_member_org_model_customer` versions ML snapshots only) | Non-ML segments need `snapshot_version` / `is_current` or membership history table to inspect churn/movement across refreshes | Stage 2 schema | Medium | **MVP (Stage 2)** — snapshot-append versioning for rule/RFM refreshes; explicit audit for static add/remove |
| **Segment-level analytics** | Global KPIs only in Phase 6 | Cannot inspect customer count, revenue, AOV, active %, or churn rate per segment | Stage 2 + Phase 6 CTEs | Medium | **MVP (Stage 2/6)** — currency-separated roll-up reusing Phase 6 canonical CTEs |
| **Automated scheduled segment refreshes** | None | No cron/worker infrastructure (Redis/Celery excluded) | Async worker | Large | **Post-MVP** — manual on-demand refresh only in Phase 8 |

---

## 2. Customer Experience & Interactions (`FR-043`, `FR-044`, `FR-045`, `US-021`)

| Requirement | Existing Capability | Gap | Dependency | Effort | Recommendation |
|---|---|---|---|---|---|
| **Unified interaction record model** | `SCHEMA_REGISTRY["interactions"]` only | Missing `interactions` table, ORM, DB loader, APIs, and UI | `customers`, `source_systems` | Medium | **MVP (Stage 3)** — covers `call`, `email`, `meeting`, `web_event`, `app_event`, `sales_interaction`, `support_interaction`, `feedback`, `nps`, `note` |
| **Unified interaction timeline (`FR-044`)** | `GET /customers/{id}/history` merges 5 tables in memory (`100`/`50` caps) | Missing interactions, notes, follow-ups, tickets, campaign events, ML predictions/segments; no type/channel/date filter; in-memory caps distort pagination past 100 rows | Stage 3–5 tables | Medium | **MVP (Stage 3, extended in 4 & 5)** — refactor to clean paginated union/query with allowlisted `event_type` & date filters |
| **Customer notes & visibility** | None | No `note` / `internal_note` distinction or owner visibility guard | Stage 3 + RBAC | Small | **MVP (Stage 3)** — `visibility` (`workspace` vs `internal_note`) enforced server-side |
| **Follow-up tracking** | None | No `follow_up_due_at`, `follow_up_status`, `follow_up_completed_at`, or overdue list query | Stage 3 | Small | **MVP (Stage 3)** — lightweight fields on `interactions` (no calendar sync or notification emails) |
| **Interaction ownership & provenance** | None | Missing `owner_user_id`, nullable `source_system_id`, `external_interaction_id`, `created_by_user_id`, audit trail | `users`, `source_systems` | Small | **MVP (Stage 3)** — supports both ingested external events and manually logged interactions |
| **Customer feedback / NPS (`FR-043`)** | Validation fields `rating_value`, `rating_scale` in `data-engine` | Missing scale-aware validation (`1-5` CSAT, `0-10` NPS), optional `order_id` / `support_ticket_id` links | Stage 3 & Stage 4 | Small | **MVP (Stage 3; ticket link added in Stage 4)** — server-side numeric range checks against declared scale |
| **Bulk CSV/XLSX interaction ingestion** | Header/row validation in `data-engine` | `ingestion_service.py` persists `customers` only | Phase 3 ETL | Medium | **MVP-Recommended (Stage 3)** — add targeted DB loader for `interactions` reusing `resolve_customer_record` |
| **Automated sentiment analysis (`FR-045`)** | None | No vetted local NLP model or dependency; `sentiment_*` fields missing | `interactions` text | Large | **Post-MVP** — add nullable `sentiment_label`, `sentiment_score`, `sentiment_model_version` columns now (always `NULL` unless externally supplied/scored later); **do not** fake scores or add heavy LLM dependencies |

---

## 3. Support Ticket Management (`FR-042`, `US-021`)

| Requirement | Existing Capability | Gap | Dependency | Effort | Recommendation |
|---|---|---|---|---|---|
| **Ticket schema & customer association** | `SCHEMA_REGISTRY["support_tickets"]` only | Missing `support_tickets` table, ORM, APIs, UI; `source_system_id` must be nullable for manual UI creation | `customers`, `users` | Medium | **MVP (Stage 4)** — canonical customer FK + optional `order_id` FK |
| **Ticket creation, editing & priority/category** | None | No `POST`/`PATCH` endpoints, `category`, `description`, or `resolution_summary` | Stage 4 + RBAC | Small | **MVP (Stage 4)** — `low`/`normal`/`high`/`urgent` + configurable text category |
| **Assignment & ownership** | None | No `assigned_to_user_id`, `created_by_user_id`, or member-existence validation within active org | `organization_memberships` | Small | **MVP (Stage 4)** — validate assignee is an **active member of the same org** |
| **Status transitions & resolution tracking** | Enum check in `data-engine` (`open`, `in_progress`, `waiting`, `resolved`, `closed`) | No enforced state-machine transition rules, `resolved_at`/`closed_at` auto-stamping, or reopen policy | Stage 4 | Small | **MVP (Stage 4)** — explicit transition table + mandatory `resolution_summary` on `resolved` |
| **Ticket history & audit logs** | None | Missing append-only `support_ticket_events` table | Stage 4 + `audit_logs` | Small | **MVP (Stage 4)** — `SELECT, INSERT` grants only for `customer360_app` |
| **Bulk CSV/XLSX ticket ingestion** | Validation contract in `data-engine` | No DB loader in `ingestion_service.py` | Phase 3 ETL | Medium | **MVP-Recommended (Stage 4)** — idempotent upsert keyed by `(organization_id, source_system_id, external_ticket_id)` |
| **SLA timers, escalation rules, email-to-ticket** | None | Requires scheduler, inbound mail parsing, webhook infra | External infra | Large | **Post-MVP** — explicitly out of scope for Phase 8 |

---

## 4. Campaign Management & Audience Targeting

| Requirement | Existing Capability | Gap | Dependency | Effort | Recommendation |
|---|---|---|---|---|---|
| **Campaign definitions & lifecycle** | None (`campaigns` deferred from Phase 0) | No table, schema, APIs, or UI; no `draft`/`scheduled`/`active`/`completed`/`archived` transition rules | `organizations`, `users` | Medium | **MVP (Stage 5)** — operational internal record only (**no outbound sending**) |
| **Audience definition & segment-based targeting** | None | No linkage between `campaigns` and `customer_segments` (or optional JSON rule criteria) | Stage 2 segments | Medium | **MVP (Stage 5)** — link campaign to one or more tenant-scoped `customer_segments` |
| **Audience preview (deduplicated canonical count)** | None | Cannot preview exact eligible non-merged, non-anonymized customer count (excluding unsubscribed if opted out in `campaign_events`) | Stage 2 + Stage 5 | Small | **MVP (Stage 5)** — read-only preview returning count + sample (gated by `campaigns:preview`) |
| **Frozen campaign membership snapshots** | None | Missing `campaign_members` table preserving who was targeted at campaign lock/activation | Stage 5 | Small | **MVP (Stage 5)** — reproducible snapshot immune to later segment drift |
| **Historical campaign event tracking (`campaign_events`)** | `SCHEMA_REGISTRY["campaign_events"]` only | Missing `campaign_events` table, DB loader, and ingestion linkage | Phase 3 ETL + Stage 5 | Medium | **MVP (Stage 5)** — tracks `sent`, `delivered`, `opened`, `clicked`, `converted`, `unsubscribed`, `bounced` |
| **Campaign analytics (funnel / conversion rates)** | None | Missing event count roll-ups, conversion %, bounce %, unsubscribe %, attributed order revenue (optional) | Stage 5 + Phase 6 | Small | **MVP (Stage 5/6)** — zero-denominator safe (`null` when `sent == 0`) |
| **External ESP/SMS sending, webhooks, A/B testing** | None | Explicitly out of scope in [PRD.md](../product/PRD.md) §19 | External SaaS APIs | Very Large | **Post-MVP / Out of Scope** |

---

## 5. Related Cross-Phase Gaps Discovered

| Item | Requirement | Current State | Phase 8 Recommendation |
|---|---|---|---|
| **Customer PII anonymization** | `FR-049` (`COULD HAVE`) | `CustomerProfilePage.tsx` checks `lifecycle_status !== 'anonymized'`, but **no** anonymize endpoint exists | Defer endpoint to Phase 9 (`FR-049` privacy lifecycle), **documenting** that new CX tables (`interactions`, `support_tickets`, `campaign_members`) must store PII minimally and support future anonymization! |
| **Commerce CSV/XLSX DB loaders** | `FR-015`–`FR-019` | `data-engine` validates `orders`/`order_items`/`transactions`, yet `ingestion_service.py` loads `customers` only | **Flagged as cross-phase decision** — do NOT silently widen Phase 8 scope; track separately for operational analytics/ML readiness. |
| **Frontend ML views & permission constants** | `FR-038`–`FR-041` | Zero UI for ML registry/predictions/monitoring; `permissions.ts` lacks `ml:*` and `support:read` | Sync `permissions.ts` in Stage 2; optionally surface read-only ML predictions/segments tabs on `CustomerProfilePage` in Stage 6 (full ML Studio UI stays out of Phase 8 MVP or Phase 8b). |
| **Customer Merge Interaction with Phase 8 Tables** | `FR-029`, `FR-030` | `merge` and `reverse` handle `identifiers`, `orders`, `transactions`, `ingestion_records` | **CRITICAL:** Any new table holding `customer_id` (`interactions`, `support_tickets`, `campaign_members`, `campaign_events`) must define explicit canonical-customer & merge/reversal behavior! Recommend resolving to canonical ID on write/query and documenting merge-reassignment rules in each stage. |

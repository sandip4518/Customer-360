# Phase 8 — Stage 1: Product & Architecture Readiness Audit

**Project:** Customer 360 – Unified Customer Intelligence Platform  
**Phase:** 8 — Customer Experience & Segmentation  
**Stage:** 1 — Product & Architecture Readiness Audit *(Audit Only — No Implementation)*  
**Audit Date:** 2026-12-26  
**Repository Branch:** `main`  
**Actual Git HEAD:** `d3a16c0` (`fix(ml): align performance monitoring strictly to each prediction cutoff`)  
**Prompt Reference Baseline:** `d3a1a16` *(typo noted; verified HEAD is `d3a16c0` — see §2)*  
**Database Head:** `0007_phase7_ml_monitoring` (PostgreSQL 17, 24 tables, 20 with forced RLS)  
**Status:** `AUDIT COMPLETE — READY FOR REVIEW` *(Stage 1 acceptance NOT claimed)*

> **Integrity Notice:** This audit is strictly read-only. Zero application code, migrations, schemas, packages, permissions, or frontend pages were modified. Both PostgreSQL databases (`customer360` and `customer360_test`) contain **zero** customer, order, transaction, ML, ticket, interaction, or campaign rows (`alembic_version = 1`, `roles = 5`). No production metrics, engagement outcomes, or legal privacy compliance (including DPDP Act 2023) are claimed.

---

## 1. Executive Summary

Customer 360 enters Phase 8 with a mature, well-tested modular monolith covering authentication/RBAC/RLS (Phases 1–2), CSV/XLSX staging ETL for customers (Phase 3), deterministic identity resolution and reversible merges (Phase 4), a lazy-loaded React 19 + TypeScript SPA (Phase 5), currency-safe descriptive BI analytics (Phase 6), and a complete framework-independent ML stack with registry, batch-idempotent inference, and temporal-aligned monitoring (Phase 7).

However, **Phase 8's business workflows are largely unbuilt**:

1. **Segmentation:** ML K-Means snapshot persistence exists (`customer_segments`, `customer_segment_members`, 3 `/api/v1/ml/segments/*` endpoints), and RFM labels are computed dynamically via `/api/v1/analytics/rfm*` — **zero** persistence, API, or UI exists for **business-defined**, **dynamic rule-based**, or **static customer list** segments (`FR-038`).
2. **Customer Experience & Interactions:** Only a `data-engine` validation contract (`SCHEMA_REGISTRY["interactions"]`) exists. **Zero** database table, DB ingestion loader, API, or UI exists for omni-channel interactions, notes, follow-ups, feedback, or sentiment (`FR-043`–`FR-045`).
3. **Customer Support:** Only a `data-engine` validation contract (`SCHEMA_REGISTRY["support_tickets"]`) exists. **Zero** database table, DB ingestion loader, API, or UI exists for ticket creation, assignment, status transitions, or resolution history (`FR-042`). `SUPPORT_AGENT` currently holds read-only permissions with no write capability.
4. **Campaign Management:** Only a `data-engine` validation contract (`SCHEMA_REGISTRY["campaign_events"]`) exists. **Zero** `campaigns` contract, **zero** tables (`campaigns`, `campaign_events`, `campaign_members`), **zero** APIs, and **zero** UI exist. Operational audience targeting is cleanly separated from outbound delivery (out of scope).
5. **Cross-Cutting Readiness Findings:**
   - **No hard architectural blockers** prevent Phase 8 Stages 2–6 from starting on the existing modular monolith, PostgreSQL 17 RLS foundation, and React SPA.
   - **Key prerequisite gaps** to resolve before or inside early Phase 8 stages:
     - `frontend/src/lib/permissions/permissions.ts` is missing **5** live backend permissions (`support:read`, `ml:read`, `ml:train`, `ml:predict`, `ml:manage`).
     - `backend/app/services/ingestion/ingestion_service.py` validates 7 `dataset_type` values via `c360_data_engine`, yet executes DB persistence **only** for `dataset_type == "customers"`.
     - `frontend/src/features/dashboard/OverviewPage.tsx` still displays a stale `"Phase 6–7"` / `"not yet implemented"` badge.
     - Living docs (`README.md`, `docs/project/ROADMAP.md`, `docs/database/DATABASE_DESIGN.md`) lag behind HEAD `d3a16c0` (Phases 7 Stages 1–7).
     - `customer360` and `customer360_test` hold zero real commerce or customer records; Phase 8 APIs and UIs must render truthful empty states and rely on isolated synthetic test fixtures only.

---

## 2. Git & Repository Baseline

| Check | Result |
|---|---|
| Branch | `main` |
| Actual HEAD | `d3a16c0` (`fix(ml): align performance monitoring strictly to each prediction cutoff`) |
| Prompt Baseline String | `d3a1a16` *(non-existent hash — likely transcription typo for `d3a16c0`)* |
| Recent Commit Chain | `d3a16c0` ← `e3a1a16` ← `ee2e920` ← `3727b8c` ← `21d4f52` |
| Pre-existing Unstaged File | `frontend/tsconfig.app.tsbuildinfo` *(preserved untouched)* |
| Remote / Push Policy | Local repository only; **no GitHub push performed** |
| Alembic Migration Head | `0007_phase7_ml_monitoring` (identical on `customer360` and `customer360_test`) |

### Accepted Baseline Verification Context (Cited from Prior `d3a16c0` Run)

At `d3a16c0`, prior Phase 7 Stage 7 verification recorded: backend `96 passed, 0 failed, 90% coverage` (Ruff/format/strict mypy `81` files clean), ML `30 passed, 92% coverage` (Ruff/format/mypy `47` files clean), `data-engine` `7 passed`, `tests/test_phase0_foundation.py` `9 passed, 1 skipped`, and `scripts/validate_docs.py --include-report` `9 PASS, 0 FAIL, 1 SKIPPED`. *(These application suites were NOT re-run during this read-only audit; only `scripts/validate_docs.py --include-report` is executed after authoring the 7 Phase 8 audit docs.)*

---

## 3. Existing Functionality Inventory

| Domain | Backend / Package Location | Live Routes | DB Tables | Frontend UI | Phase 8 Readiness |
|---|---|---:|---|---|---|
| Health & Runtime | `backend/app/api/v1/` | 2 | — | — | Ready |
| Auth, Invitations, Orgs, RBAC, Audit | `backend/app/api/v1/endpoints/`, `backend/app/core/permissions.py` | 18 | 9 (`organizations`, `organization_memberships`, `user_roles`, `organization_invitations`, `audit_logs`, `users`, `roles`, `refresh_tokens`, `alembic_version`) | `/login`, `/register`, `/organization` | Ready (5 roles live) |
| Source Systems & Ingestion ETL | `data-engine/`, `backend/app/services/ingestion/` | 13 | 3 (`source_systems`, `ingestion_batches`, `ingestion_records`) | `/data-integration` | Partial (`customers` DB loader only) |
| Unified Customers & Identity Resolution | `backend/app/services/identity_resolution/` | 16 | 4 (`customers`, `customer_identifiers`, `identity_match_reviews`, `customer_merge_history`) | `/customers`, `/customers/:id`, `/identity-reviews`, `/identity-reviews/:id`, `/merge-history` | Ready (timeline lacks CX/ML events; no `FR-049` anonymize endpoint) |
| Commerce & BI Analytics | `backend/app/analytics/` | 12 | 3 (`orders`, `order_items`, `transactions`) | `/analytics` (lazy) | Ready (schema live; no commerce CSV loader) |
| ML Registry, Inference & Monitoring | `ml/customer360_ml/`, `backend/app/services/ml_*.py` | 27 | 5 (`ml_models`, `customer_predictions`, `customer_segments`, `customer_segment_members`, `ml_monitoring_events`) | **None** | Backend ready; UI missing; `permissions.ts` stale |
| **Total Live Surface** | — | **88** | **24** (20 forced RLS) | **11 routes** (2 public + 9 auth) | — |

### Confirmed Schema Facts (Live PostgreSQL 17 Catalog)

- `organizations` columns verified directly: `id`, `name`, `slug`, `default_currency`, `timezone`, `churn_inactivity_days`, `retention_days`, `is_active`, `created_at`, `updated_at`.
- `customers` columns verified directly: `id`, `organization_id`, `full_name`, `first_name`, `last_name`, `primary_email`, `primary_phone`, `country_code`, `city`, `lifecycle_status`, `merged_into_customer_id`, `first_seen_at`, `last_activity_at`, `metadata_json`, `created_at`, `updated_at`.
- **Non-zero row counts (both `customer360` and `customer360_test`):** `{'alembic_version': 1, 'roles': 5}` — every other table has `0` rows.

---

## 4. Capability Readiness by Phase 8 Area

### 4.1 Customer Management
- **Implemented:** Full CRUD (create, list, search, profile, patch), identifier provenance, source attribution, deterministic matching (external ID → normalized email → normalized phone; never name-only), conflict review queue, reversible merges with snapshot history, and `GET /api/v1/customers/{customer_id}/history`.
- **Gaps:**
  - `list_customer_history()` (`backend/app/services/identity_resolution/profile_service.py`) merges 5 sources in Python memory with per-table caps (`100` ingestion records, `100` orders, `100` transactions, `50` identity reviews, `50` merge events). It does **not** include interactions, notes, follow-ups, support tickets, campaign events, ML predictions, or segment memberships, and cannot filter by event type, channel, or date range (`FR-044`).
  - No `POST /api/v1/customers/{id}/anonymize` endpoint (`FR-049`).

### 4.2 Customer Segmentation
Exact taxonomy separating all four concepts:

| Segment Type | Definition & Refresh Mechanism | Current Status |
|---|---|---|
| **ML-Generated Clusters** (`ml_kmeans`) | Unsupervised K-Means (`ml/customer360_ml/segmentation/kmeans.py`) persisted as versioned snapshots tied to `ml_models.id`; neutral `cluster_N` labels. | **Partial:** Persistence schema (`customer_segments`, `customer_segment_members`) & 3 APIs (`POST /ml/segments/snapshots`, `GET /ml/segments`, `GET /ml/segments/{id}/members`) exist. **Missing:** inference execution trigger endpoint, business display renaming/description UI, segment-level analytics. |
| **Dynamic RFM Segments** (`rfm`) | Deterministic 1–5 quintile scoring across single-currency spend (`backend/app/analytics/utils/rfm.py`), 7 priority-ordered labels (`Champions`, `Loyal Customers`, `New Customers`, `Potential Loyalists`, `At Risk`, `Hibernating`, `Needs Attention`). | **Ephemeral only:** Computed on-read via `/api/v1/analytics/rfm*`; **not persisted** in `customer_segments` and cannot be targeted by campaigns. |
| **Business-Defined / Dynamic Rule-Based Segments** (`rule`) | Declarative filter criteria (e.g., spend, recency, country, order count, RFM band, lifecycle status) evaluated dynamically or snapshotted on demand. | **Missing:** Blocked today because `customer_segments.model_id` is `NOT NULL` FK → `ml_models`. |
| **Static Customer Lists** (`static`) | Manually curated set of canonical `customer_id`s with explicit add/remove auditability and snapshot version. | **Missing:** No table constraint, API, or UI support. |

### 4.3 Customer Interactions & Experience
- **Implemented:** `SCHEMA_REGISTRY["interactions"]` (`data-engine/c360_data_engine/validation/schema_registry.py`) defines `external_interaction_id`, `external_customer_id`, `interaction_type`, `channel`, `content_text`, `rating_value`, `rating_scale`, `occurred_at`.
- **Missing:** Database table, DB ingestion loader, APIs, UI, event-type catalog (`call`, `email`, `meeting`, `web_event`, `app_event`, `sales_note`, `support_interaction`, `feedback`, `nps`, `internal_note`), `owner_user_id`, `visibility` (`workspace` vs `internal_note`), `follow_up_due_at`/`follow_up_status`, linked `order_id`/`support_ticket_id`, sentiment columns (`sentiment_label`, `sentiment_score`, `sentiment_model_version`), and audit events.

### 4.4 Customer Support Management
- **Implemented:** `SCHEMA_REGISTRY["support_tickets"]` defines `external_ticket_id`, `external_customer_id`, `subject`, `status`, `priority`, `channel`, `opened_at`, `resolved_at`; backend role catalog defines `SUPPORT_AGENT` with `support:read` (currently unused by any route).
- **Missing:** `support_tickets` and append-only `support_ticket_events` tables, DB ingestion loader, CRUD/workflow APIs (create, assign, status transition, resolve, reopen), `category`, `description`, `assigned_to_user_id`, `created_by_user_id`, `resolution_summary`, `closed_at`, nullable `source_system_id` for manually opened tickets, write permissions for `SUPPORT_AGENT`, and UI screens.

### 4.5 Campaign Management
- **Implemented:** `SCHEMA_REGISTRY["campaign_events"]` defines `external_event_id`, `external_campaign_id`, `external_customer_id`, `event_type` (`sent`, `delivered`, `opened`, `clicked`, `converted`, `unsubscribed`, `bounced`), `occurred_at`.
- **Distinct Concepts:**
  - **Historical Campaign Analytics (in-scope):** Ingesting and reporting past campaign engagement events tied to unified customers and campaigns (`campaign_events`).
  - **Operational Campaign Management (in-scope, no delivery):** Creating internal campaign definitions, attaching segment/rule audiences, previewing deduplicated canonical counts, managing lifecycle (`draft` → `scheduled` → `active` → `completed` → `archived`), and freezing `campaign_members` snapshots.
  - **External Outbound Execution (OUT OF SCOPE):** Email/SMS/push sending via SendGrid/SES/Twilio, webhook tracking receivers, A/B send engines, and unsubscribe preference portals.

---

## 5. Documentation Drift Inventory

| Document | Current Stale Claim | Actual State at `d3a16c0` | Recommended Update Timing |
|---|---|---|---|
| [README.md](../../README.md) | Header says `Phase 6 Complete`; ML/CX marked planned | Phase 7 Stages 1–7 complete (`0007_phase7_ml_monitoring`) | Update after Phase 8 Stage 1 review |
| [ROADMAP.md](../project/ROADMAP.md) | `Version: 0.6.0 (Phases 0–6 Implemented; Phase 7+ Planned)` | Phases 0–7 complete; Phase 8 Stage 1 audited | Keep untouched until audit approved |
| [DATABASE_DESIGN.md](../database/DATABASE_DESIGN.md) | Documents `0006_phase7_ml_registry` tables; omits `ml_monitoring_events` (`0007`) | 24 live tables at `0007_phase7_ml_monitoring` | Update during Phase 8 Stage 2 |
| [API_SPECIFICATION.md](../api/API_SPECIFICATION.md) | Lists `/api/v1/sources`, `/imports`, `/identity-merges`, `/admin/*` legacy paths | Live routes use `/source-systems`, `/ingestion`, `/customer-merges`, `/organizations/{id}/audit-logs` (88 routes) | Reconcile non-breaking docs in Stage 2 |
| [SECURITY.md](../security/SECURITY.md) | References `org_admin`/`crm_manager`/`data_analyst` Phase 0 role names | Live DB enforces 5 roles: `OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER` | Reconcile during Phase 8 Stage 2 |
| [OverviewPage.tsx](../../frontend/src/features/dashboard/OverviewPage.tsx) | Badge says `"Phase 6–7"` / `"not yet implemented"` | Phase 6 UI & Phase 7 APIs are implemented | Fix in Phase 8 Stage 6 |

---

## 6. Cross-Document Audit Suite Index

1. [PHASE_8_READINESS_AUDIT.md](PHASE_8_READINESS_AUDIT.md) — Executive findings, baseline, capability & drift inventory *(this document)*.
2. [PHASE_8_REQUIREMENTS_GAP_ANALYSIS.md](PHASE_8_REQUIREMENTS_GAP_ANALYSIS.md) — Requirement-by-requirement gap matrix & MVP vs Post-MVP scoping.
3. [PHASE_8_DATABASE_GAP_ANALYSIS.md](PHASE_8_DATABASE_GAP_ANALYSIS.md) — 24 live tables, 4 missing tables, `customer_segments` evolution options, composite FKs, RLS, and indexes.
4. [PHASE_8_API_GAP_ANALYSIS.md](PHASE_8_API_GAP_ANALYSIS.md) — Complete 88-route live inventory vs non-colliding Phase 8 REST endpoints.
5. [PHASE_8_FRONTEND_GAP_ANALYSIS.md](PHASE_8_FRONTEND_GAP_ANALYSIS.md) — 11 live routes, reusable UI kit, permission sync gaps, and proposed Phase 8 views.
6. [PHASE_8_SECURITY_REVIEW.md](PHASE_8_SECURITY_REVIEW.md) — 5-role RBAC expansion, internal-note visibility, RLS/FK enforcement, XSS/CSV-formula & PII controls.
7. [PHASE_8_IMPLEMENTATION_ROADMAP.md](PHASE_8_IMPLEMENTATION_ROADMAP.md) — Evaluated Stages 1–6 execution plan with dependencies, criteria, and out-of-scope guards.

---

## 7. Key Risks & Pre-Stage-2 Decisions Required

1. **`customer_segments` evolution:** Approve Option A (additive evolution making `model_id` nullable with `segment_type` CHECKs & partial unique indexes) vs Option B (separate `business_segments` tables). See [PHASE_8_DATABASE_GAP_ANALYSIS.md](PHASE_8_DATABASE_GAP_ANALYSIS.md).
2. **Ingestion loader scope:** Confirm whether `support_tickets`, `interactions`, and `campaign_events` CSV/XLSX DB loaders belong inside Phase 8 Stages 4–5 (recommended for end-to-end usability without blocking API CRUD) while `orders`/`order_items`/`transactions` loaders remain a separate cross-phase decision.
3. **RBAC expansion:** Approve the proposed granular Phase 8 permission matrix for `OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, and `VIEWER` — especially `SUPPORT_AGENT` write access on tickets and interactions, and `internal_note` visibility rules.
4. **Sentiment Analysis (`FR-045`):** Confirm deferral of automated NLP sentiment scoring to post-MVP (schema columns included nullable now, leaving `sentiment_label = NULL` cleanly until a verified analyzer is justified — zero fake scores or LLM API dependencies).
5. **No production data:** Confirm acceptance that all Phase 8 screens will display truthful empty states against empty production databases and be validated strictly via isolated synthetic fixtures in `customer360_test`.

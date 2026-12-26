# Phase 8 — Implementation Roadmap (Stages 1–6)

**Baseline:** `d3a16c0` · **Alembic Head:** `0007_phase7_ml_monitoring`  
**Architecture:** Existing modular monolith (React/TS/Vite + FastAPI + PostgreSQL 17 + SQLAlchemy 2.x + Alembic). **No microservices, Kafka, Redis, Celery, Kubernetes, duplicate ML algorithms, or duplicate identity logic.**

---

## 1. Evaluation of Proposed 6-Stage Breakdown

| Stage | Proposed Title | Recommended Adjustment |
|---|---|---|
| **1** | Product & Architecture Readiness Audit | **Keep as-is** *(current audit stage; zero code changes)*. |
| **2** | Customer Segmentation Lifecycle & Management | **Keep as Stage 2** + include syncing `permissions.ts` (`support:read`, `ml:*`, `segments:*`) and reconciling stale `DATABASE_DESIGN.md` / `API_SPECIFICATION.md` refs. |
| **3** | Customer Experience & Interaction Timeline | **Swap order recommendation: run Support Tickets (Stage 4) BEFORE Interactions (Stage 3), OR keep Stage 3 and add `interactions.support_ticket_id` FK in Stage 4.** Keeping the prompt's Stage 3 → Stage 4 order works cleanly with one additive nullable FK (`interactions.support_ticket_id`) in `0010_phase8_support_tickets` — **minimal disruption!** |
| **4** | Support Ticket Management & Customer Feedback | **Keep feedback (`rating_value`/`rating_scale`) in Stage 3** on `interactions` (matching `DATABASE_DESIGN.md` & `FR-043`) and keep Stage 4 focused on `support_tickets`, `support_ticket_events`, ticket workflow, and optional ticket-linked feedback! |
| **5** | Campaign Management & Audience Targeting | **Keep as Stage 5** (depends on Stage 2 `customer_segments`!). Include `campaign_members` frozen snapshot + `campaign_events` ingestion loader. Explicitly exclude outbound delivery. |
| **6** | Integration, Frontend Workflows & Acceptance Testing | **Keep as Stage 6** — deliver cohesive UI workflows across `/segments`, `/interactions`, `/support-tickets`, `/campaigns`, modular `CustomerProfilePage` tabs, fix stale `OverviewPage` badge, cross-domain E2E + 390px mobile browser verification, full regression suite, and Phase 8 acceptance report. |

> **Why `docs/project/ROADMAP.md` was NOT edited in Stage 1:** Per Stage 1 instructions, the main roadmap should only be updated once the Phase 8 sequence is approved after review.

> **Cross-Phase Ingestion Prerequisite Note:** `data-engine` already validates `orders`, `order_items`, `transactions`, `support_tickets`, `interactions`, and `campaign_events`, while `ingestion_service.py` loads `customers` only. Adding targeted DB loaders for `interactions` (Stage 3), `support_tickets` (Stage 4), and `campaign_events` (Stage 5) makes Phase 8 bulk-operable without blocking API CRUD or widening scope into commerce ETL (`orders`/`order_items`/`transactions` remain tracked separately!).

```mermaid
flowchart LR
    S1["Stage 1: Readiness Audit"]
    S2["Stage 2: Segments Lifecycle"]
    S3["Stage 3: Interactions and Timeline"]
    S4["Stage 4: Support Tickets"]
    S5["Stage 5: Campaigns and Targeting"]
    S6["Stage 6: UI Integration and Acceptance"]

    S1 --> S2
    S2 --> S3
    S3 --> S4
    S2 --> S5
    S4 --> S5
    S3 --> S6
    S4 --> S6
    S5 --> S6
```

---

## 2. Stage-by-Stage Execution Plan

### Stage 1 — Product & Architecture Readiness Audit *(Current)*
- **Objectives:** Audit repository, live DB/OpenAPI/UI/security state, document gaps, propose Stage 2–6 plan.
- **Deliverables:** All 7 documents in `docs/phase-8/`.
- **Out of Scope:** All code, schema, migration, package, permission, and UI changes.
- **Exit Gate:** Independent review and approval of decisions listed in [PHASE_8_READINESS_AUDIT.md](PHASE_8_READINESS_AUDIT.md) §7.

---

### Stage 2 — Customer Segmentation Lifecycle & Management
- **Objectives:** Evolve `customer_segments` / `customer_segment_members` to unify `ml_kmeans`, `rfm`, `rule`, and `static` segments with versioning, safe rule evaluation, and segment-level analytics.
- **Functional Scope:** Create/list/detail/edit/rename segments; snapshot-versioned refresh for `rule` & `rfm` (reusing Phase 6 `rfm.py`); manual add/remove for `static`; currency-separated segment analytics; customer segment memberships endpoint.
- **Database Changes (`0008_phase8_segments_lifecycle`):** Option A additive alterations to `customer_segments` & `customer_segment_members` (nullable `model_id`, `segment_type` CHECK, `definition_json`, `snapshot_version`, `is_current`, `removed_at`, partial unique indexes preserving ML uniqueness). Reversible downgrade to `0007`.
- **API Changes:** 10 `/api/v1/segments*` and `/api/v1/customers/{id}/segments` endpoints (existing `/api/v1/ml/segments/*` untouched).
- **Frontend Changes:** Permission sync (`permissions.ts` adding `support:read`, `ml:*`, `segments:*`) only if keeping UI consolidated in Stage 6 (or minimal API types in `types/api.ts`).
- **Security Requirements:** `segments:read` / `segments:manage`; strict Pydantic rule AST (zero raw SQL); forced RLS & partial unique indexes tested via `customer360_app`.
- **Tests:** Migration up/down/up, rule AST injection rejection, RFM snapshot parity with Phase 6, static add/remove audit, ML Stage 5–7 regression, cross-tenant RLS tests.
- **Dependencies:** Stage 1 approval (Option A confirmation).
- **Acceptance Criteria:** All 4 `segment_type`s coexist cleanly; zero regressions in ML endpoints; segment analytics reuse Phase 6 canonical CTEs with `null`/zero safety.
- **Out of Scope:** Scheduled/cron refreshes; new ML clustering algorithms; outbound audience exports.

---

### Stage 3 — Customer Experience & Interaction Timeline
- **Objectives:** Persist omni-channel interactions, customer notes, feedback/NPS (`FR-043`), follow-ups, and extend `/customers/{id}/history` (`FR-044`).
- **Functional Scope:** Log/list/update calls, emails, meetings, web/app events, sales/support interactions, notes (`workspace` vs `internal_note`), feedback/NPS with scale validation, pending/overdue follow-ups, plus `interactions` CSV/XLSX DB loader reusing `resolve_customer_record`.
- **Database Changes (`0009_phase8_interactions`):** Create `interactions` (composite tenant FKs to `customers`, `source_systems`, `orders`; partial unique external ID index; nullable `sentiment_*` columns; `SELECT, INSERT, UPDATE` grants; forced RLS).
- **API Changes:** `/api/v1/interactions*`, `/api/v1/customers/{id}/interactions`, non-breaking filter/SQL-pagination upgrade of `GET /api/v1/customers/{id}/history`.
- **Frontend Changes:** Type/client definitions prepared for Stage 6 (defer full pages to Stage 6 or land incrementally if approved).
- **Security Requirements:** `interactions:read`, `interactions:read_internal`, `interactions:create`, `interactions:update`; `404` on unauthorized `internal_note`; active-org member check for `owner_user_id`; zero note body in `audit_logs`.
- **Tests:** Scale validation (`1-5`, `0-10`), `internal_note` hiding for `VIEWER` across direct & history routes, ingestion idempotency retry, RLS cross-tenant checks, pagination beyond 100 events.
- **Dependencies:** Stage 1 approval; Stage 2 migration head `0008`.
- **Acceptance Criteria:** Raw `content_text` preserved intact; `sentiment_label` remains `NULL` without fake scores; timeline paginates accurately without in-memory 100-row truncation.
- **Out of Scope:** Automated NLP/LLM sentiment analysis (`FR-045`); calendar/email sync; push notifications.

---

### Stage 4 — Support Ticket Management & Ticket-Linked Feedback
- **Objectives:** Deliver full multi-tenant support ticket lifecycle (`FR-042`) with append-only event history and ticket-linked interactions/feedback.
- **Functional Scope:** Create/list/filter/edit/assign/transition/resolve/reopen tickets; mandatory `resolution_summary` on `resolved`; append-only event log; ticket-linked feedback via `interactions.support_ticket_id`; optional `support_tickets` CSV/XLSX DB loader.
- **Database Changes (`0010_phase8_support_tickets`):** Create `support_tickets` (`SELECT, INSERT, UPDATE`) and `support_ticket_events` (**`SELECT, INSERT` only**); add nullable `interactions.support_ticket_id` composite FK; forced RLS.
- **API Changes:** 8 endpoints under `/api/v1/support-tickets*` and `/api/v1/customers/{id}/support-tickets`; extend `/customers/{id}/history` to include `support_ticket`.
- **Frontend Changes:** Type/client definitions prepared for Stage 6.
- **Security Requirements:** `support:read` (existing), `support:create`, `support:update`, `support:assign`, `support:resolve`; active-org membership check on `assigned_to_user_id`; append-only DB enforcement on `support_ticket_events`.
- **Tests:** Invalid state transitions (`409`/`422`), missing resolution summary rejected, cross-org assignee rejected, `SUPPORT_AGENT` granted write on tickets while blocked on ML/campaigns/merges, ticket ingestion idempotency, RLS tests.
- **Dependencies:** Stage 3 (`0009`).
- **Acceptance Criteria:** Complete ticket lifecycle audited immutably; merge/canonical customer association verified; truthful empty states.
- **Out of Scope:** SLA countdown engines, inbound email-to-ticket polling, live chat widget, escalation queues.

---

### Stage 5 — Campaign Management & Audience Targeting
- **Objectives:** Provide operational campaign lifecycle, segment-based audience targeting, deduplicated audience preview, frozen `campaign_members` snapshots, and historical `campaign_events` analytics.
- **Functional Scope:** Create/edit `draft`/`scheduled` campaigns linked to Stage 2 segments; preview deduplicated eligible canonical customer counts (excluding merged/anonymized/unsubscribed); atomically lock `campaign_members`; transition status (`draft` → `scheduled` → `active` → `completed` → `archived`); record/ingest `campaign_events` (`sent`/`delivered`/`opened`/`clicked`/`converted`/`unsubscribed`/`bounced`); funnel & rate analytics (`null` on zero denominator).
- **Database Changes (`0011_phase8_campaigns`):** Create `campaigns` (`SELECT, INSERT, UPDATE`), `campaign_members` (`SELECT, INSERT, UPDATE`), `campaign_events` (**`SELECT, INSERT` only**); forced RLS; composite tenant FKs.
- **API Changes:** 12 endpoints under `/api/v1/campaigns*` and `/api/v1/customers/{id}/campaigns`; extend `/customers/{id}/history` to include `campaign_event`.
- **Frontend Changes:** Type/client definitions prepared for Stage 6.
- **Security Requirements:** `campaigns:read`, `campaigns:preview`, `campaigns:manage`; preview PII minimization & bounded sample; audit event on lock & status transitions; append-only `campaign_events`.
- **Tests:** Cross-tenant segment link rejected, audience deduplication across merged customers, frozen snapshot immunity after segment refresh, zero-denominator funnel safety, `campaign_events` ingestion retry idempotency, RLS tests.
- **Dependencies:** Stage 2 (segments) and Stage 4 (`0010` migration chain).
- **Acceptance Criteria:** Audience counts match SQL golden fixtures; campaign history survives later segment changes; zero outbound sending code.
- **Out of Scope:** Email/SMS/push delivery integrations, webhooks, A/B experimentation, marketing automation workflows.

---

### Stage 6 — Integration, Frontend Workflows & Acceptance Testing
- **Objectives:** Deliver responsive, lazy-loaded React workflows connecting Stages 2–5, resolve stale Overview/profile gaps, and execute full acceptance verification.
- **Functional Scope:**
  - Lazy routes: `/segments`, `/segments/:segmentId`, `/interactions`, `/support-tickets`, `/support-tickets/:ticketId`, `/campaigns`, `/campaigns/:campaignId`.
  - Modularized `CustomerProfilePage` tabs (`Segments`, `Interactions & Notes`, `Support Tickets`, `Campaigns`, upgraded filterable `History`; optional read-only `Intelligence` summary strip if authorized).
  - Replace stale `OverviewPage.tsx` `"Phase 6–7"` badge with live permission-gated operational cards.
  - Full org-switching cache isolation, RBAC gating, truthful empty states on empty DBs.
- **Database / API Changes:** Defect fixes only (if discovered during integration).
- **Security Requirements:** Zero `dangerouslySetInnerHTML`, frontend permission constants 100% synced with backend `app/core/permissions.py`, org-ID-scoped TanStack Query keys.
- **Tests:**
  - Vitest + RTL tests for all new routes, tabs, forms, modals, internal-note hiding, permission gating, empty states, and org switch.
  - Headless Chromium smoke test across desktop (1280px) and mobile (390px) verifying zero overflow, zero console/page/network errors.
  - Full backend, ML, `data-engine`, Phase 0, Ruff, format, strict mypy, `tsc`, ESLint, Prettier, Vite build, and `validate_docs.py` regression.
  - Final `docs/phase-8/PHASE_8_ACCEPTANCE_REPORT.md`.
- **Dependencies:** Stages 2–5 complete.
- **Acceptance Criteria:** All Phase 8 acceptance tests pass; production DBs remain clean (`0` fake rows); migration chain `0007` ↔ `0011` verified reversible; `docs/project/ROADMAP.md` & living docs updated honestly.
- **Out of Scope:** Phase 9 hardening/load benchmarks/FR-049 anonymization execution; Phase 10 cloud deployment; outbound campaign sending; automated sentiment ML.

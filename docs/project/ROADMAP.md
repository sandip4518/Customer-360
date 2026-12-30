# Development Roadmap

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.8.0-stage2 (Phases 0–7 + Phase 8 Stages 1–2 Implemented; Phase 8 Stages 3–6 Planned)

> **MVP Boundary:** Phases **0–5** plus the **basic analytics** slice of Phase 6 (`FR-031`–`FR-034`: total/active/new customers, historical CLV, AOV, Repeat Purchase Rate) constitute the **Initial MVP**. Phases 6 (full), 7, 8, 9, and 10 deliver the complete SaaS-ready portfolio platform.

---

## Roadmap Overview

```text
[MVP Core]
Phase 0: Foundation Blueprint  ──► Phase 1: Setup & Core Backend ──► Phase 2: DB & Customers
    ──► Phase 3: Data Ingestion & ETL ──► Phase 4: Identity Resolution ──► Phase 5: Frontend UI
    ──► Phase 6a: Basic Analytics (CLV, AOV, RPR, Overview)

[Complete Product — Post-MVP]
Phase 6b: Full Analytics (Retention, Churn, RFM) ──► Phase 7: Machine Learning
    ──► Phase 8: Customer Experience & Segments ──► Phase 9: Security & Optimization
    ──► Phase 10: Cloud Deployment & Final Docs
```

---

## Phase 0: Foundation and Engineering Blueprint *(Current)*
- **Objectives:** Establish complete, internally consistent, validated documentation and minimal repo skeleton with zero application code.
- **Tasks:** Workspace inspection, PRD, FR/NFR, user stories, system & data engineering architecture, database design & ERD, API spec, security architecture, analytics & ML designs, testing strategy, roadmap, dev setup, README, `.gitignore`, `.env.example`, `docker-compose.yml`, automated Phase 0 validator.
- **Dependencies:** None.
- **Deliverables:** All 18 documents in `docs/` + `README.md` + config skeleton + `scripts/validate_docs.py` + `tests/test_phase0_foundation.py` + validation report.
- **Testing Requirements:** Execute `scripts/validate_docs.py` and `pytest tests/test_phase0_foundation.py`; document PASS/FAIL/SKIPPED honestly.
- **Definition of Done:** All mandatory docs present, zero critical contradictions, traceability verified, explicit user approval before Phase 1.

## Phase 1: Project Setup and Core Backend *(MVP)*
- **Objectives:** Bootstrap FastAPI modular monolith, environment settings, PostgreSQL connectivity, auth (`FR-005`, `FR-006`), RBAC (`FR-007`), and organization management (`FR-001`–`FR-003`).
- **Tasks:** Verify Python 3.14 wheel compatibility (or pin 3.12/3.13); create `backend/pyproject.toml`, Pydantic settings, structured logging, error envelope, `/health` & `/ready`, Argon2id + JWT auth, org & membership services, initial GitHub Actions CI.
- **Dependencies:** Phase 0 approval; Git init.
- **Deliverables:** Runnable FastAPI backend skeleton with OpenAPI docs and auth/org endpoints.
- **Testing Requirements:** Unit & integration tests for registration, Argon2id hashing, JWT validation, refresh revocation, org creation, and RBAC (`401`/`403`).
- **Definition of Done:** All Phase 1 tests pass on local PostgreSQL; CI green; zero secrets committed.

## Phase 2: Database and Customer Management *(MVP)*
- **Objectives:** Implement Alembic migrations for the 16 MVP Core tables, unified customer CRUD, search, identifiers, activity timeline, and audit logs (`FR-009`–`FR-013`, `FR-046`).
- **Tasks:** SQLAlchemy 2.x models with composite tenant FKs, Alembic baseline migration, repository base class enforcing `organization_id`, customer & identifier endpoints, immutable audit log writer.
- **Dependencies:** Phase 1.
- **Deliverables:** Migrated PostgreSQL schema, seeded RBAC roles, customer APIs, synthetic seed script.
- **Testing Requirements:** Migration up/down tests, constraint violation tests, cross-tenant negative tests, SQLi search tests, audit immutability tests.
- **Definition of Done:** All 16 MVP tables migrated cleanly; 0 cross-tenant leaks in integration tests.

## Phase 3: Data Ingestion and ETL *(MVP)*
- **Objectives:** Build `data-engine/` pipeline and upload/batch/DQ APIs (`FR-014`–`FR-022`).
- **Tasks:** Source registry, CSV & `.xlsx` adapters, chunked validation, email/phone/currency/`Decimal` normalization, SHA-256 checksum & idempotent retry logic, row-level error storage, 6-dimension data quality reporting.
- **Dependencies:** Phase 2.
- **Deliverables:** Repeatable ingestion pipeline, batch tracking APIs, synthetic multi-source sample datasets.
- **Testing Requirements:** Invalid file/macro rejection, missing header failure, duplicate retry test (0 duplicate transactions), DQ metric accuracy tests.
- **Definition of Done:** Re-uploading sample files creates zero duplicate orders/transactions; DQ report persisted accurately.

## Phase 4: Identity Resolution *(MVP — Complete)*
- **Status:** Complete (2026-12-24, migration `0004_phase4_identity`). See [PHASE_4_IMPLEMENTATION_PLAN.md](../phase-4/PHASE_4_IMPLEMENTATION_PLAN.md) and [PHASE_4_TEST_REPORT.md](../phase-4/PHASE_4_TEST_REPORT.md).
- **Objectives:** Implement deterministic matching, conflict detection, manual review queue, and reversible merges (`FR-023`–`FR-030`).
- **Tasks:** Priority matching engine (external ID → verified email → unambiguous phone), conflict detector, name-only non-merge guard, review queue APIs, transactional merge + snapshot unmerge service.
- **Dependencies:** Phase 3.
- **Deliverables:** Identity resolution module integrated into ingestion + `/identity-reviews` & `/identity-merges` APIs.
- **Testing Requirements:** Name-only non-merge test, cross-customer conflict test, approve/reject review RBAC test, merge + unmerge state restoration test.
- **Definition of Done:** 0% auto-merge on name alone; 100% of merges reversible via snapshot tests.

## Phase 5: Customer 360 Frontend *(MVP — Complete)*
- **Status:** Complete (2026-12-24). See [PHASE_5_IMPLEMENTATION_PLAN.md](../phase-5/PHASE_5_IMPLEMENTATION_PLAN.md) and [PHASE_5_TEST_REPORT.md](../phase-5/PHASE_5_TEST_REPORT.md).
- **Objectives:** Build responsive React + TypeScript + Vite UI covering MVP workflows.
- **Tasks:** Auth screens, org selector, customer search/filter table, unified Customer 360 profile + timeline, source & CSV/XLSX upload wizard, data quality report view, manual identity review queue, accessible layout.
- **Dependencies:** Phases 1–4.
- **Deliverables:** Functional frontend connected to `/api/v1` with loading, empty, and error states.
- **Testing Requirements:** Vitest + React Testing Library component/form/error tests; manual + automated E2E MVP journey smoke test.
- **Definition of Done:** Complete MVP journey works cleanly via UI with zero console errors and `tsc --noEmit` passing.

## Phase 6: Analytics and Business Intelligence *(6a = MVP Basic, 6b = Post-MVP Full)*
- **Objectives:**
  - **6a (MVP):** Total/active/new customers, historical CLV, AOV, Repeat Purchase Rate (`FR-031`–`FR-034`) + KPI cards.
  - **6b (Post-MVP):** Cohort/period retention, domain-configured churn rate, RFM segmentation (`FR-035`–`FR-037`) + Plotly visualizations.
- **Dependencies:** Phase 4 (accurate unified customers/orders) and Phase 5 (UI dashboard).
- **Deliverables:** `analytics/` SQL/Python engine, `/analytics/*` endpoints, interactive Plotly dashboard views.
- **Testing Requirements:** Golden SQL fixture validation for every formula, zero-order/zero-cohort guards, currency grouping tests, RFM `< 5` customer fallback test.
- **Definition of Done:** Metrics match documented formulas in `ANALYTICS_DESIGN.md` to exact `NUMERIC` precision.

## Phase 7: Machine Learning *(Post-MVP)*
- **Objectives:** Implement leak-free Scikit-learn pipelines, model registry, and prediction history (`FR-038`–`FR-041`).
- **Tasks:** Migrations for `ml_models` and `customer_predictions`; temporal feature builder; K-Means segmentation; churn classification; purchase propensity; value regression; baseline comparisons; promotion gates.
- **Dependencies:** Phase 6b.
- **Deliverables:** Reproducible `ml/` training/scoring scripts, `/ml-models` & `/predictions` APIs, UI prediction cards showing model version & horizon.
- **Testing Requirements:** Temporal leakage assertions (`max(feature_ts) <= T_0 < min(label_ts)`), promotion-gate test, append-only history test.
- **Definition of Done:** All models evaluated against baselines on temporal splits with reproducible seeds; zero fabricated metrics.

## Phase 8: Customer Experience and Segmentation *(Stages 1–5 Accepted; Stage 6 Awaiting Review)*
- **Stage 1 (Readiness Audit):** Completed across 7 audit documents under `docs/phase-8/`.
- **Stage 2 (Segmentation Lifecycle & Management):** Accepted (`0008_phase8_segments_lifecycle`, unified `ml_kmeans`/`rfm`/`rule`/`static` segments, snapshot versioning, parameterized AST rule engine, `/api/v1/segments`, lazy `/segments` & `/segments/:segmentId` UI, 7 granular RBAC permissions). See [PHASE_8_STAGE_2_IMPLEMENTATION.md](../phase-8/PHASE_8_STAGE_2_IMPLEMENTATION.md).
- **Stage 3 (Customer Experience & Interaction Timeline):** Accepted (`0009_phase8_interactions`, `interactions`, `followups`, `customer_feedback`, SQL-backed 8-source `/customers/{id}/history`, `workspace` vs `internal_note` visibility push-down, `dataset_type="interactions"` CSV/XLSX DB loader, lazy `/interactions` & `/interactions/:interactionId` UI, and `CustomerProfilePage` CX tabs). See [PHASE_8_STAGE_3_IMPLEMENTATION.md](../phase-8/PHASE_8_STAGE_3_IMPLEMENTATION.md).
- **Stage 4 (Support Ticket Management):** Accepted (`0010_phase8_support_tickets`, `support_tickets`, append-only `support_ticket_events`, `interactions.support_ticket_id` composite FK, 8 granular RBAC permissions, controlled lifecycle + optimistic locking, `dataset_type="support_tickets"` CSV/XLSX loader, 9-source history timeline, lazy `/support-tickets` & `/support-tickets/:ticketId` UI, `CustomerSupportTicketsTab`). See [PHASE_8_STAGE_4_SUPPORT_TICKET_DESIGN.md](../phase-8/PHASE_8_STAGE_4_SUPPORT_TICKET_DESIGN.md).
- **Stage 5 (Campaign Management & Event Tracking):** Accepted (`0011_phase8_campaigns`, `campaigns`, `campaign_audience_members` frozen snapshots, append-only `campaign_events`, 8 granular RBAC permissions, `dataset_type="campaign_events"` CSV/XLSX loader with duplicate vs conflict handling, 10-source history timeline, lazy `/campaigns` & `/campaigns/:campaignId` UI, `CustomerCampaignActivityTab`). See [PHASE_8_STAGE_5_CAMPAIGN_DESIGN.md](../phase-8/PHASE_8_STAGE_5_CAMPAIGN_DESIGN.md).
- **Stage 6 (Integration, Frontend Workflows & Acceptance Testing):** Implemented, awaiting formal engineering review (route-level error boundaries, ESLint `0` warnings, live Phase 8 `OverviewPage`, modular `CustomerProfilePage`, `42/42` Vitest, `141/141` backend pytest, 10-workflow / 5-role Chromium acceptance). See [PHASE_8_ACCEPTANCE_REPORT.md](../phase-8/PHASE_8_ACCEPTANCE_REPORT.md).
- **Dependencies:** Phases 5–7.

## Phase 9: Security and Optimization *(Complete — Local Commits `d29ffea`, `4a61447`)*
- **Completed:** Migrations `0012_phase9_rate_limits` & `0013_phase9_db_privileges`, PostgreSQL-backed rate limiting, pure-ASGI security headers/CSP, CORS `Idempotency-Key`, Argon2id dummy verification, generic `409 REGISTRATION_UNAVAILABLE`, hardened `staging`/`production` defaults, `0` npm/`pip-audit` vulnerabilities, recursive log/audit sanitization, XLSX ZIP entry cap + full-stream CSV NUL scan, 5-role/14-domain tenant isolation & DB attack matrix, repeatable `500`/`2k` benchmarks + `GROUPING SETS` optimization, and **`FR-049`** customer PII export (`GET /customers/{id}/export`) and structured anonymization (`POST /customers/{id}/anonymize`) with React UI & tests.
- **Deliverables:** [PHASE_9_FINAL_SECURITY_AND_RELEASE_READINESS_REPORT.md](../phase-9/PHASE_9_FINAL_SECURITY_AND_RELEASE_READINESS_REPORT.md), [PHASE_9_PERFORMANCE_BENCHMARK_REPORT.md](../phase-9/PHASE_9_PERFORMANCE_BENCHMARK_REPORT.md), [PHASE_9_TENANT_ISOLATION_TEST_REPORT.md](../phase-9/PHASE_9_TENANT_ISOLATION_TEST_REPORT.md).
- **Deferred to Commercial SaaS GA:** `SEC-007` async `202` email verification/password reset, `SEC-011` `HttpOnly` refresh cookies, `SEC-015` S3/antivirus scanning, `SEC-019` non-pickle ML serialization (`skops`/`ONNX`), automated `retention_days` purge, and formal DPDP Act 2023 legal review.

## Phase 10: Deployment and Documentation *(Local Deliverables Complete; Live Cloud Deployment Pending)*
- **Local Artifacts Completed:** Production `backend/Dockerfile` + root `.dockerignore` (built and smoke-tested locally as non-root `app` user against PG 17), `render.yaml` Render Blueprint (zero hardcoded secrets), `frontend/vercel.json` (SPA fallback rewrite + security headers/CSP), `.github/workflows/ci.yml` (backend + PG 17, ML/data-engine/Phase 0/docs, frontend checks & audits), `backend/scripts/maintenance.py` (`purge-rate-limits` & `analyze-tables`), opt-in synthetic `backend/scripts/seed_demo.py`, and runbooks under `docs/phase-10/`.
- **Deliverables:** [PHASE_10_DEPLOYMENT_RUNBOOK.md](../phase-10/PHASE_10_DEPLOYMENT_RUNBOOK.md), [PHASE_10_BACKUP_RECOVERY_AND_ROLLBACK.md](../phase-10/PHASE_10_BACKUP_RECOVERY_AND_ROLLBACK.md), [PHASE_10_PORTFOLIO_DEMO_GUIDE.md](../phase-10/PHASE_10_PORTFOLIO_DEMO_GUIDE.md), [PHASE_10_VALIDATION_REPORT.md](../phase-10/PHASE_10_VALIDATION_REPORT.md).
- **Remaining External Actions:** Push to GitHub when authorized, provision Managed PG 17 + Render + Vercel, configure exact `TRUSTED_PROXY_CIDRS` / `CORS_ALLOWED_ORIGINS` / CSP `connect-src`, run pre-onboarding restore drill, and execute live post-deploy smoke & DAST tests.

## Phase 11: Frontend ML Intelligence & Monitoring UI *(Complete Locally)*
- **Completed:** Added lazy-loaded `/ml` (`MLIntelligencePage`), `/ml/models/:modelId` (`MLModelDetailPage`), `CustomerPredictionsTab` on `CustomerProfilePage`, `mlApi` / `mlMonitoringApi` clients & TypeScript contracts, `ml:read`/`ml:predict`/`ml:manage` RBAC gating, sidebar navigation link, and `frontend/tests/mlIntelligencePages.test.tsx`. Zero fabricated models, metrics, or predictions; zero backend changes required.
- **Deliverables:** [PHASE_11_ML_UI_REPORT.md](../phase-11/PHASE_11_ML_UI_REPORT.md).

## Phase 12: Pre-Deployment Hardening, Verification Gate & Live Deployment *(Live on Free Tier)*
- **Completed:** Extracted shared `scrub_customer_structured_pii()` helper, added dry-run-default `maintenance.py purge-retention`, migrated sklearn `LogisticRegression` `C` -> `alpha` (`0` warnings), normalized `postgres://`/`postgresql://` URLs to `postgresql+psycopg://`, fixed CI `RATE_LIMIT_BACKEND` override, deployed **Render Managed PostgreSQL 17** (`customer360_zhi0`, `0013_phase9_db_privileges`, `33` tables, `28` forced RLS), **Render Docker API** (`https://customer360-api-8y5f.onrender.com`), and **Vercel SPA** (`https://customer-360-five.vercel.app`, CSP `connect-src` locked), aligned `CORS_ALLOWED_ORIGINS`, and verified live health, security headers, CORS preflights (`Idempotency-Key`), and `/login` -> `/register` routing.
- **Deliverables:** [PHASE_12_PRE_DEPLOYMENT_CHECKLIST.md](../phase-12/PHASE_12_PRE_DEPLOYMENT_CHECKLIST.md), [PHASE_12_HARDENING_AND_CHECKS_REPORT.md](../phase-12/PHASE_12_HARDENING_AND_CHECKS_REPORT.md), [PHASE_12_LIVE_DEPLOYMENT_REPORT.md](../phase-12/PHASE_12_LIVE_DEPLOYMENT_REPORT.md).
- **Open Follow-Ups:** Rotate `customer360_admin` password on Render, inspect remaining GitHub Actions `CI #3` backend failure log (requires GitHub sign-in), and upgrade/back up DB before `2027-01-29`.

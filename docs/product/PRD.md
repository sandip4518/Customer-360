# Product Requirements Document (PRD)

**Product Name:** Customer 360 – Unified Customer Intelligence Platform  
**Project Name:** Customer 360  
**Document Version:** 0.1.0 (Phase 0 Foundation)  
**Status:** Draft for Phase 0 Review — No application code implemented  
**Last Updated:** 2026-12-22

---

## 1. Executive Summary

**Customer 360** is an industry-independent, multi-tenant-ready Unified Customer Intelligence Platform that consolidates fragmented customer records, transactions, and interactions from multiple business systems into a single, auditable customer profile.

Phase 0 establishes the product, architectural, database, API, security, data engineering, analytics, machine learning, and testing blueprint. The initial **MVP (Minimum Viable Product)** focuses strictly on reliable customer data ingestion, deterministic identity resolution with manual review for uncertain matches, a unified customer database, search, unified profile views, core descriptive analytics, and basic data quality reporting. Predictive machine learning, omni-channel customer experience, and campaign management are deliberately deferred to post-MVP releases.

---

## 2. Product Vision

Empower organizations of any industry to understand every customer accurately through clean, consolidated data, transparent identity resolution, descriptive analytics, and explainable intelligence—built on a clean, maintainable architecture capable of evolving from a portfolio reference implementation into a multi-tenant SaaS product.

---

## 3. Problem Statement

Organizations frequently scatter customer data across disconnected tools such as e-commerce stores, spreadsheets, CRMs, billing tools, and support desks. This fragmentation causes:

1. **Duplicate and conflicting customer records** (same person stored with slightly different emails, phone formats, or external IDs).
2. **Incomplete customer context** (sales, marketing, and support teams see only a slice of customer history).
3. **Unreliable metrics** (CLV, AOV, repeat purchase rate, and churn are distorted by duplicate profiles and unvalidated imports).
4. **Poor data governance** (no lineage from source file to unified record, no audit trail for merges, and weak tenant isolation in home-grown tools).
5. **High barrier to ML adoption** (predictive modeling fails when built on dirty, unlinked, or leaked datasets).

---

## 4. Proposed Solution

Customer 360 provides a modular monolith SaaS platform with a dedicated logical data-processing layer that:

- Registers external source systems and ingests structured customer and transactional data (CSV first, Excel `.xlsx` included in Phase 3).
- Validates schemas, normalizes fields (email, phone, currency, timestamps), detects duplicates, and tracks row-level data quality metrics.
- Resolves customer identities deterministically using verified external IDs, normalized emails, and normalized phones—never auto-merging solely on names—and queues uncertain or conflicting matches for manual human review with reversible merge history.
- Exposes a tenant-isolated PostgreSQL database via a documented FastAPI REST API (`/api/v1`) and responsive React + TypeScript UI.
- Computes auditable descriptive analytics (CLV, AOV, Repeat Purchase Rate, Retention, Churn, RFM) in SQL/Python.
- Lays clean, schema-ready foundations for future ML models (K-Means segmentation, churn classification, propensity, value prediction), support tickets, customer feedback, sentiment analysis, and campaigns.

---

## 5. Business Objectives

| ID | Objective | Measurement Approach | Target Horizon |
|---|---|---|---|
| BO-1 | Consolidate multi-source customer data into a single trustworthy profile | Successful ingestion and resolution of multi-source synthetic test datasets with zero silent data loss | MVP (Phases 1–5) |
| BO-2 | Prevent silent identity corruption | 0% automatic merges based solely on customer name; 100% of merges logged and reversible | MVP (Phase 4) |
| BO-3 | Deliver reproducible core customer metrics | 100% of MVP metrics defined mathematically and verified against SQL golden test fixtures | MVP (Phase 6) |
| BO-4 | Demonstrate production-oriented full-stack, data engineering, SQL, and ML engineering | Complete documentation, automated tests, CI checks, and deployable architecture | Complete Product (Phases 0–10) |
| BO-5 | Maintain strict multi-tenant SaaS readiness | Zero cross-tenant data leakage in integration and security test suites | MVP and ongoing |

---

## 6. Target Users

- **Organization Administrators:** Manage workspace settings, users, roles, audit logs, and data governance.
- **Data Engineers:** Register sources, run and monitor ingestion pipelines, inspect data quality and failures.
- **Data Analysts / Business Analysts:** Analyze customer metrics, RFM segments, and data quality trends.
- **Customer Relationship Managers (CRMs):** Search customers, inspect unified profiles, review identity matches, track activity timelines.
- **Customer Support Teams:** View unified customer context and (in Phase 8) ticket history and feedback.
- **Marketing Teams:** Understand customer segments and (in Phase 7–8) predictive scores and campaign engagement.

---

## 7. User Personas

Detailed persona profiles are linked to the stories in [USER_STORIES.md](USER_STORIES.md).

| Persona | Primary Role | Goals | Pain Points | Key Modules Used |
|---|---|---|---|---|
| **Priya (Org Admin)** | `org_admin` | Secure tenant access, clear audit trails, reliable user management | Fear of data leaks, unauthorized exports, untracked config changes | Organizations, Users/RBAC, Audit Logs, Settings |
| **Arjun (Data Analyst)** | `data_analyst` | Clean data imports, trustworthy CLV/AOV/RFM metrics, transparent quality scores | Messy CSVs, duplicate rows skewing revenue, unclear metric definitions | Data Imports, Data Quality, Analytics |
| **Meera (CRM Manager)** | `crm_manager` | Fast customer search, unified 360 profile, accurate match resolution | Switching between 4 tools, accidentally merged unrelated customers | Customers, Identity Reviews, Timelines |
| **Karthik (Support Agent)** | `support_agent` | Instant customer context during inquiries and full ticket history | Missing order/refund context when answering customer complaints | Customer Search, Profile, Support Tickets (Phase 8) |
| **Neha (Marketing Analyst)** | `marketing_analyst` | Actionable customer segments and churn-risk lists | Static spreadsheets, stale segments, opaque ML scores | Analytics, Segments (Phase 6–8), Predictions (Phase 7) |

---

## 8. Core Product Modules

| Module | Summary | MVP or Future |
|---|---|---|
| Organization & Tenant Management | Multi-tenant workspace, membership, data ownership boundaries | **MVP** |
| Identity, Auth & RBAC | Registration, Argon2id hashing, JWT auth, role-based access control | **MVP** |
| Unified Customer Management | Golden profiles, identifiers, search, activity timeline | **MVP** |
| Data Integration & Quality | Source registry, CSV/Excel import, validation, normalization, DQ reporting | **MVP** |
| Identity Resolution Engine | Deterministic matching, conflicts, manual review queue, reversible merges | **MVP** |
| Descriptive Analytics | Total/active/new customers, CLV, AOV, Repeat Purchase Rate; Retention/Churn/RFM | **MVP** (basic) / **Phase 6** (full) |
| Customer Intelligence & ML | K-Means segmentation, churn/propensity/value models, version registry | **Future (Phase 7)** |
| Customer Experience & Campaigns | Support tickets, feedback, sentiment analysis, campaign events | **Future (Phase 8)** |
| Administration & Hardening | Audit logs (MVP), permissions UI, monitoring dashboard, RLS hardening | **MVP** (audit logs) / **Phase 9** (full) |

---

## 9. Functional Requirements

All functional requirements are uniquely identified (`FR-001` through `FR-049`), prioritized using MoSCoW (`Must Have` / `Should Have` / `Could Have`), and detailed with expected behavior, acceptance criteria, and dependencies in:

- [FUNCTIONAL_REQUIREMENTS.md](FUNCTIONAL_REQUIREMENTS.md)

Summary by domain:

| Domain | ID Range | Count | MVP Must Have Count |
|---|---|---|---|
| A. Organization Management | `FR-001` – `FR-004` | 4 | 3 |
| B. User Management | `FR-005` – `FR-008` | 4 | 3 |
| C. Customer Management | `FR-009` – `FR-013` | 5 | 5 |
| D. Data Integration | `FR-014` – `FR-022` | 9 | 8 |
| E. Identity Resolution | `FR-023` – `FR-030` | 8 | 8 |
| F. Analytics | `FR-031` – `FR-037` | 7 | 4 |
| G. Customer Intelligence | `FR-038` – `FR-041` | 4 | 0 |
| H. Customer Experience | `FR-042` – `FR-045` | 4 | 0 |
| I. Administration | `FR-046` – `FR-049` | 4 | 1 |
| **Total** | `FR-001` – `FR-049` | **49** | **32** |

---

## 10. Non-Functional Requirements

All measurable targets, architectural qualities, security baselines, and unverified status notes (`NFR-001` through `NFR-019`) are documented in:

- [NON_FUNCTIONAL_REQUIREMENTS.md](NON_FUNCTIONAL_REQUIREMENTS.md)

Key highlights (proposed local targets — **not yet verified**):
- Customer search API p95 < 500 ms on a local test dataset (10,000 customers).
- Simple database-backed API endpoints p95 < 500 ms under local baseline load.
- Argon2id password hashing; zero secrets in source control.
- Server-side and database-aware tenant isolation.
- Idempotent ingestion retries with zero duplicate transactions.

---

## 11. User Journeys

### Journey 1: Initial Workspace Onboarding (Org Admin)
1. Admin registers an account and creates an organization (`FR-001`, `FR-005`, `FR-006`).
2. Admin invites/adds a Data Analyst and CRM Manager with scoped roles (`FR-002`, `FR-007`).
3. Audit logs record workspace creation and role assignments (`FR-046`).

### Journey 2: Multi-Source Customer Data Ingestion (Data Analyst)
1. Analyst registers two source systems (e.g., `shopify_csv`, `crm_export`) (`FR-014`).
2. Analyst uploads customer and order CSV files (`FR-015`).
3. Platform validates schemas, normalizes emails/phones, checks duplicates, and creates an ingestion batch with row-level status (`FR-017`–`FR-021`).
4. Analyst reviews the data quality report to fix rejected rows and retries safely without creating duplicate transactions (`FR-021`, `FR-022`).

### Journey 3: Identity Resolution & Manual Review (CRM Manager)
1. Exact normalized email / external ID matches link records deterministically (`FR-023`, `FR-026`).
2. Records with matching names only or conflicting email/phone values are **flagged** into the manual review queue instead of auto-merged (`FR-028`, `FR-029`).
3. Manager inspects both candidate records side-by-side, approves merge or marks distinct, and the decision is written to the reversible merge history and audit log (`FR-030`, `FR-046`).

### Journey 4: Unified Profile Lookup & Basic Analytics (CRM Manager / Analyst)
1. User searches by email, phone, name, or external ID (`FR-010`).
2. User opens the unified profile displaying identifiers, order/transaction summary, and chronological activity timeline (`FR-011`–`FR-013`).
3. Analyst reviews org-level dashboard metrics: total/active/new customers, basic CLV, AOV, and Repeat Purchase Rate (`FR-031`–`FR-034`).

---

## 12. User Stories

All role-based user stories (`US-001` through `US-025`) with business value, priorities, negative scenarios, and Given/When/Then acceptance criteria are specified in:

- [USER_STORIES.md](USER_STORIES.md)

---

## 13. Acceptance Criteria

Release-level acceptance criteria for the MVP require:
1. All 32 `Must Have` functional requirements pass automated unit, integration, and security tests.
2. Zero automated cross-tenant leakage across API and repository queries.
3. Zero automatic merges solely on matching customer names.
4. Repeated import of the exact same batch file creates zero duplicate `orders`, `transactions`, or `customers`.
5. Every ingestion batch produces a persisted completeness, validity, and uniqueness summary.
6. Frontend displays clear loading, empty, validation error, and API failure states.

Detailed requirement-level acceptance criteria live in [FUNCTIONAL_REQUIREMENTS.md](FUNCTIONAL_REQUIREMENTS.md) and story-level Given/When/Then criteria live in [USER_STORIES.md](USER_STORIES.md).

---

## 14. MVP Scope

The initial MVP (completed across Phases 1–5 plus core descriptive metrics from Phase 6) includes **only**:

1. **Organization & Auth Foundation:** Organization creation, membership, registration, Argon2id + JWT authentication, RBAC (`FR-001`–`FR-003`, `FR-005`–`FR-007`).
2. **Customer Data Ingestion:** Source system registration, CSV upload (and Excel `.xlsx` if time permits in Phase 3), schema validation, normalization, duplicate detection, batch status tracking, error reporting, and retry safety (`FR-014`–`FR-021`).
3. **Data Quality Reporting:** Batch-level and org-level quality summaries (`FR-022`).
4. **Identity Resolution:** Deterministic matching (external ID, normalized email, normalized phone), conflict flagging, manual review queue, and reversible merge audit trail (`FR-023`–`FR-030`).
5. **Unified Customer Database & UI:** Customer CRUD, search, unified profile, external identifiers, and core activity timeline (`FR-009`–`FR-013`).
6. **Basic Customer Analytics:** Total/active/new customers, basic historical CLV, AOV, and Repeat Purchase Rate (`FR-031`–`FR-034`).
7. **Auditability:** Append-only audit logs for auth, ingestion, and merge actions (`FR-046`).

---

## 15. Future Scope

Explicitly scheduled **after** MVP validation:
- **Phase 6 (Full Descriptive Analytics):** Retention cohorts, domain-configured Churn Rate, RFM segmentation (`FR-035`–`FR-037`).
- **Phase 7 (Machine Learning):** K-Means customer segmentation, churn classification, purchase propensity, customer value prediction, prediction history, ML model version registry (`FR-038`–`FR-041`).
- **Phase 8 (Customer Experience & Segmentation):** Support tickets, customer feedback, omni-channel interaction timeline, sentiment analysis, campaign entities & events (`FR-004`, `FR-042`–`FR-045`).
- **Phase 9 (Security & Optimization):** Advanced permissions UI, enhanced import monitoring, retention settings, PostgreSQL RLS enforcement, load testing (`FR-047`–`FR-049`).
- **Phase 10 (Deployment):** Production deployment to Vercel, Render, and Managed PostgreSQL with CI/CD.

---

## 16. Business Success Metrics

> **Status Note:** All metrics below are **target definitions**, not achieved results.

| Metric | Definition | MVP Target |
|---|---|---|
| Ingestion Success Rate | Valid rows loaded / total valid-schema rows submitted (excluding intentional bad rows in tests) | >= 99% on test suite |
| Duplicate Transaction Rate on Retry | Duplicate transactions created when re-running the same file | 0 |
| Identity False Auto-Merge Rate | Unrelated customers auto-merged solely by name | 0% |
| Cross-Tenant Leak Count | Records belonging to Org A returned to Org B user | 0 |
| Search Latency (local benchmark) | p95 response time on 10,000 synthetic customers | < 500 ms (unverified) |
| Data Quality Completeness | % of loaded customer records with at least one verified/normalized identifier | Tracked per batch |

---

## 17. Risks and Dependencies

| Risk / Dependency | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Python 3.14 wheel incompatibility for pinned Phase 1 libraries | Medium | Medium | Verify wheels before Phase 1; pin Python 3.12/3.13 if required |
| False-positive customer merges corrupting profiles | Medium | High | Strict deterministic rules; never auto-merge on name alone; reversible merge history |
| Cross-tenant query omission leading to data leak | Low | Critical | Mandatory `organization_id` scoping in repository base class, composite FKs, integration tests, RLS evaluation |
| Unbounded CSV/Excel memory usage during uploads | Medium | Medium | File size limits, chunked/streaming parsing, explicit timeouts |
| Scope creep into ML/Kafka/microservices before MVP works | High | Medium | Enforce modular monolith & phased roadmap gates |
| Regulatory privacy obligations (e.g., India DPDP Act 2023) | Medium | High | Legal review before handling real personal data; synthetic data only during portfolio dev |

---

## 18. Assumptions

1. Initial development and testing use **synthetic datasets** only—no real personal customer data.
2. Customers are uniquely identified within an organization; cross-organization identity sharing is **prohibited**.
3. Monetary amounts may arrive in different currencies; each order/transaction stores an explicit ISO 4217 currency code. Cross-currency aggregation requires future FX conversion rules (MVP assumes single primary currency per org for aggregate CLV/AOV or groups by currency).
4. Synchronous FastAPI processing (with Pandas chunking) is sufficient for initial MVP CSV sizes (up to ~50k rows / 10 MB); async worker queues (Redis/Celery) are deferred until justified by measured bottlenecks.
5. Frontend (Vercel), Backend (Render), and Managed PostgreSQL are deployment targets for Phase 10, not Phase 0 provisioning tasks.

---

## 19. Out-of-Scope Features

The following are explicitly **out of scope** for MVP and not promised in Phase 0:
- Real-time streaming ingestion (Kafka, CDC, webhooks).
- Microservices architecture, Kubernetes, Redis, or Celery queues.
- Direct OAuth connectors to live Shopify/Salesforce/HubSpot APIs.
- Automated outbound marketing/email/SMS campaign execution.
- Payment processing or billing/subscription invoicing for the SaaS platform itself.
- SSO/SAML/SCIM enterprise identity federation.
- Production SLA guarantees or formal legal privacy certification (e.g., GDPR/DPDP compliance attestation).
- Real-time ML inference pipelines or deep-learning LLM chatbots.

---

## 20. Release Strategy

| Release | Included Phases | Audience / Purpose | Exit Gate |
|---|---|---|---|
| **v0.0 – Blueprint** | Phase 0 | Engineering review | All docs validated, zero critical contradictions |
| **v0.1 – Core MVP** | Phases 1–5 + Phase 6 basic metrics | Local demo & portfolio baseline | All 32 Must Have FRs tested & passing |
| **v0.2 – Analytics** | Phase 6 complete | Analysts & business dashboards | Retention, churn, and RFM verified against SQL fixtures |
| **v0.3 – Intelligence** | Phase 7 | Data science & retention teams | Reproducible, leakage-free ML pipeline & model registry |
| **v0.4 – CX & Hardening** | Phases 8–9 | Full platform demo | Tickets, feedback, sentiment, RLS review, load benchmark |
| **v1.0 – Cloud Launch** | Phase 10 | Live portfolio / pilot SaaS | Vercel + Render + Managed PostgreSQL deployed with smoke tests |

See [ROADMAP.md](../project/ROADMAP.md) for task-level phase breakdowns.

# Customer 360 – Unified Customer Intelligence Platform

> **Current Status — Phases 0–9 Complete (`4a61447`, `0013_phase9_db_privileges`) + Phase 10 Local Deliverables Ready *(Live Cloud Deployment Pending)*:**  
> Phase 0 blueprint, Phase 1 FastAPI/PostgreSQL skeleton, Phase 2 Auth/Orgs/RBAC/RLS (`customer360_app`), Phase 3 `data-engine/` ETL, Phase 4 deterministic identity resolution & unified customer APIs, Phase 5 React + TypeScript + Vite SPA, Phase 6 Customer Analytics & BI (`0005_phase6_analytics_indexes`), Phase 7 ML platform (Stages 1–7, `0006_phase7_ml_registry` & `0007_phase7_ml_monitoring`), Phase 8 Stages 1–6 (`0008_phase8_segments_lifecycle`, `0009_phase8_interactions`, `0010_phase8_support_tickets`, `0011_phase8_campaigns`), **Phase 9 Stages 1–9 + `FR-049`** (`0012_phase9_rate_limits`, `0013_phase9_db_privileges`, PostgreSQL-backed rate limiting, security headers/CSP, CORS `Idempotency-Key`, login timing hardening, generic registration conflicts, hardened `staging`/`production` defaults, `0` npm/`pip-audit` vulnerabilities, recursive log/audit sanitization, XLSX entry cap + full CSV NUL scan, 5-role/14-domain authorization matrix, repeatable benchmarks + `GROUPING SETS` optimization, and customer PII export/anonymization), and **Phase 10 local deployment artifacts** (`backend/Dockerfile`, `.dockerignore`, `render.yaml`, `frontend/vercel.json`, `.github/workflows/ci.yml`, `backend/scripts/maintenance.py`, opt-in `backend/scripts/seed_demo.py`, and runbooks under `docs/phase-10/`) are complete. **No live cloud deployment has been performed.** See [PHASE_9_FINAL_SECURITY_AND_RELEASE_READINESS_REPORT.md](docs/phase-9/PHASE_9_FINAL_SECURITY_AND_RELEASE_READINESS_REPORT.md) and [PHASE_10_DEPLOYMENT_RUNBOOK.md](docs/phase-10/PHASE_10_DEPLOYMENT_RUNBOOK.md).

See [PHASE_6_IMPLEMENTATION_PLAN.md](docs/phase-6/PHASE_6_IMPLEMENTATION_PLAN.md), [PHASE_6_METRIC_DEFINITIONS.md](docs/phase-6/PHASE_6_METRIC_DEFINITIONS.md), [PHASE_6_ANALYTICS_ARCHITECTURE.md](docs/phase-6/PHASE_6_ANALYTICS_ARCHITECTURE.md), [PHASE_6_DATA_QUALITY.md](docs/phase-6/PHASE_6_DATA_QUALITY.md), [PHASE_6_PERFORMANCE_REPORT.md](docs/phase-6/PHASE_6_PERFORMANCE_REPORT.md), [PHASE_6_TEST_REPORT.md](docs/phase-6/PHASE_6_TEST_REPORT.md), [frontend/README.md](frontend/README.md), [backend/README.md](backend/README.md), and [analytics/README.md](analytics/README.md).

Customer 360 is a generic, industry-independent platform designed to consolidate customer data, transactions, and interactions from multiple business systems into a single, auditable, multi-tenant customer profile—supporting descriptive analytics, transparent identity resolution, and future machine learning intelligence.

---

## Problem Statement

Customer data is routinely fragmented across e-commerce platforms, CRMs, billing systems, spreadsheets, and support desks. This leads to duplicate profiles, inconsistent customer metrics (CLV, AOV, repeat purchase rate, churn), poor data lineage, and unreliable predictive modeling.

## Planned Product Capabilities

- **MVP Core (Phases 1–5 + Phase 6a):**
  - Multi-tenant organization management, Argon2id + JWT authentication, and RBAC.
  - Source system registration and CSV (plus `.xlsx`) data ingestion with schema validation, normalization, idempotent retry safety, and data quality reporting.
  - Deterministic identity resolution (external ID, normalized email, normalized phone) with conflict detection, manual review queue (**never** auto-merging on name alone), and reversible merge audit trail.
  - Unified Customer 360 profiles, external identifier provenance, search, and chronological activity timelines.
  - Core descriptive analytics: total/active/new customers, historical CLV, AOV, and Repeat Purchase Rate.
  - Immutable append-only audit logs.
- **Post-MVP Enhancements (Phases 6b–10):**
  - Cohort retention, configurable inactivity-based churn rate, and RFM segmentation.
  - Scikit-learn ML models (K-Means segmentation, churn classification, purchase propensity, customer value regression) with version tracking and temporal leakage prevention.
  - Support tickets, customer feedback, omni-channel timeline, sentiment analysis, and campaign engagement tracking.
  - Security hardening (RLS evaluation, rate limiting, load benchmarking) and cloud deployment.

---

## Architecture Overview

Customer 360 uses a **modular monolith** architecture with a separate logical data-processing layer—no microservices, Redis, Celery, Kafka, or Kubernetes in the initial design.

- **Presentation:** React + TypeScript + Vite
- **API:** FastAPI + Pydantic (`/api/v1`)
- **Business Logic:** Modular Python domain services
- **Data Access:** SQLAlchemy 2.x tenant-scoped repositories
- **Database:** PostgreSQL + Alembic migrations
- **Data Engineering:** Python + Pandas + SQL (`Extract → Validate → Normalize → Transform → Match → Load → Monitor`)
- **Analytics:** SQL + Python + Plotly
- **Machine Learning (Phase 7):** Scikit-learn

See [SYSTEM_ARCHITECTURE.md](docs/architecture/SYSTEM_ARCHITECTURE.md) and [ERD.md](docs/database/ERD.md).

---

## Approved Baseline Technology Stack

| Area | Baseline Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy 2.x |
| Database | PostgreSQL, Alembic |
| Data Engineering | Python, Pandas, SQL |
| Analytics | SQL, Python, Plotly |
| Machine Learning | Scikit-learn |
| Testing | Pytest, HTTPX, Vitest, React Testing Library |
| Infrastructure | Docker, Docker Compose, Git, GitHub |
| Deployment Targets *(Planned)* | Vercel (frontend), Render (backend), Managed PostgreSQL |

---

## Repository Structure

```text
customer-360/
├── frontend/                  # Planned React + TypeScript UI (Phase 5+)
├── backend/                   # Planned FastAPI API, services & repos (Phase 1+)
├── data-engine/               # Planned ingestion, validation & identity resolution (Phase 3–4)
├── analytics/                 # Planned SQL/Python KPI & RFM engines (Phase 6+)
├── ml/                        # Planned Scikit-learn pipelines & registry (Phase 7)
├── database/                  # Planned Alembic migrations & SQL scripts (Phase 2+)
├── scripts/
│   └── validate_docs.py       # Phase 0 automated documentation & consistency validator
├── tests/
│   └── test_phase0_foundation.py  # Phase 0 executable pytest suite
├── docs/
│   ├── product/               # PRD, Functional/Non-Functional Requirements, User Stories
│   ├── architecture/          # System Architecture & Data Engineering Design
│   ├── database/              # Database Design & Mermaid ERD
│   ├── api/                   # Planned /api/v1 REST Specification
│   ├── security/              # Security Architecture, RBAC & Privacy Governance
│   ├── analytics/             # Descriptive Analytics Metric Definitions
│   ├── ml/                    # ML Design & Leakage Prevention Spec
│   ├── testing/               # Testing Strategy, Traceability & Phase 0 Validation Report
│   └── project/               # Workspace Inspection, Roadmap & Development Setup
├── docker-compose.yml         # Minimal local PostgreSQL 17 service definition
├── .env.example               # Placeholder environment variables (no real secrets)
├── .gitignore                 # Excludes secrets, virtualenvs, caches & build artifacts
└── README.md
```

---

## Documentation Index

| Domain | Document |
|---|---|
| Inspection | [WORKSPACE_INSPECTION.md](docs/project/WORKSPACE_INSPECTION.md) |
| Product | [PRD.md](docs/product/PRD.md) · [FUNCTIONAL_REQUIREMENTS.md](docs/product/FUNCTIONAL_REQUIREMENTS.md) · [NON_FUNCTIONAL_REQUIREMENTS.md](docs/product/NON_FUNCTIONAL_REQUIREMENTS.md) · [USER_STORIES.md](docs/product/USER_STORIES.md) |
| Architecture | [SYSTEM_ARCHITECTURE.md](docs/architecture/SYSTEM_ARCHITECTURE.md) · [DATA_ENGINEERING.md](docs/architecture/DATA_ENGINEERING.md) |
| Database | [DATABASE_DESIGN.md](docs/database/DATABASE_DESIGN.md) · [ERD.md](docs/database/ERD.md) |
| API | [API_SPECIFICATION.md](docs/api/API_SPECIFICATION.md) |
| Security | [SECURITY.md](docs/security/SECURITY.md) |
| Analytics & ML | [ANALYTICS_DESIGN.md](docs/analytics/ANALYTICS_DESIGN.md) · [ML_DESIGN.md](docs/ml/ML_DESIGN.md) |
| Testing | [TESTING_STRATEGY.md](docs/testing/TESTING_STRATEGY.md) · [PHASE_0_VALIDATION_REPORT.md](docs/testing/PHASE_0_VALIDATION_REPORT.md) |
| Phase 1 | [PHASE_1_IMPLEMENTATION_PLAN.md](docs/phase-1/PHASE_1_IMPLEMENTATION_PLAN.md) · [PHASE_1_SETUP_DECISIONS.md](docs/phase-1/PHASE_1_SETUP_DECISIONS.md) · [PHASE_1_TEST_REPORT.md](docs/phase-1/PHASE_1_TEST_REPORT.md) · [backend/README.md](backend/README.md) |
| Phase 2 | [PHASE_2_IMPLEMENTATION_PLAN.md](docs/phase-2/PHASE_2_IMPLEMENTATION_PLAN.md) · [PHASE_2_SECURITY_DESIGN.md](docs/phase-2/PHASE_2_SECURITY_DESIGN.md) · [PHASE_2_DATABASE_MIGRATIONS.md](docs/phase-2/PHASE_2_DATABASE_MIGRATIONS.md) · [PHASE_2_API_REFERENCE.md](docs/phase-2/PHASE_2_API_REFERENCE.md) · [PHASE_2_SETUP_DECISIONS.md](docs/phase-2/PHASE_2_SETUP_DECISIONS.md) · [PHASE_2_TEST_REPORT.md](docs/phase-2/PHASE_2_TEST_REPORT.md) |
| Phase 3 | [PHASE_3_IMPLEMENTATION_PLAN.md](docs/phase-3/PHASE_3_IMPLEMENTATION_PLAN.md) · [PHASE_3_ETL_ARCHITECTURE.md](docs/phase-3/PHASE_3_ETL_ARCHITECTURE.md) · [PHASE_3_DATA_VALIDATION.md](docs/phase-3/PHASE_3_DATA_VALIDATION.md) · [PHASE_3_INGESTION_API.md](docs/phase-3/PHASE_3_INGESTION_API.md) · [PHASE_3_SECURITY_REVIEW.md](docs/phase-3/PHASE_3_SECURITY_REVIEW.md) · [PHASE_3_SETUP_DECISIONS.md](docs/phase-3/PHASE_3_SETUP_DECISIONS.md) · [PHASE_3_TEST_REPORT.md](docs/phase-3/PHASE_3_TEST_REPORT.md) |
| Phase 4 | [PHASE_4_IMPLEMENTATION_PLAN.md](docs/phase-4/PHASE_4_IMPLEMENTATION_PLAN.md) · [PHASE_4_IDENTITY_RESOLUTION.md](docs/phase-4/PHASE_4_IDENTITY_RESOLUTION.md) · [PHASE_4_CUSTOMER_DATA_MODEL.md](docs/phase-4/PHASE_4_CUSTOMER_DATA_MODEL.md) · [PHASE_4_MERGE_REVERSAL.md](docs/phase-4/PHASE_4_MERGE_REVERSAL.md) · [PHASE_4_API.md](docs/phase-4/PHASE_4_API.md) · [PHASE_4_SECURITY_REVIEW.md](docs/phase-4/PHASE_4_SECURITY_REVIEW.md) · [PHASE_4_TEST_REPORT.md](docs/phase-4/PHASE_4_TEST_REPORT.md) |
| Phase 5 | [PHASE_5_IMPLEMENTATION_PLAN.md](docs/phase-5/PHASE_5_IMPLEMENTATION_PLAN.md) · [PHASE_5_FRONTEND_ARCHITECTURE.md](docs/phase-5/PHASE_5_FRONTEND_ARCHITECTURE.md) · [PHASE_5_UI_DESIGN_SYSTEM.md](docs/phase-5/PHASE_5_UI_DESIGN_SYSTEM.md) · [PHASE_5_API_INTEGRATION.md](docs/phase-5/PHASE_5_API_INTEGRATION.md) · [PHASE_5_AUTHENTICATION.md](docs/phase-5/PHASE_5_AUTHENTICATION.md) · [PHASE_5_TEST_REPORT.md](docs/phase-5/PHASE_5_TEST_REPORT.md) · [frontend/README.md](frontend/README.md) |
| Phase 9 | [PHASE_9_FINAL_SECURITY_AND_RELEASE_READINESS_REPORT.md](docs/phase-9/PHASE_9_FINAL_SECURITY_AND_RELEASE_READINESS_REPORT.md) · [PHASE_9_PERFORMANCE_BENCHMARK_REPORT.md](docs/phase-9/PHASE_9_PERFORMANCE_BENCHMARK_REPORT.md) · [PHASE_9_TENANT_ISOLATION_TEST_REPORT.md](docs/phase-9/PHASE_9_TENANT_ISOLATION_TEST_REPORT.md) · [PHASE_9_DEPENDENCY_SECURITY_REPORT.md](docs/phase-9/PHASE_9_DEPENDENCY_SECURITY_REPORT.md) |
| Phase 10 | [PHASE_10_DEPLOYMENT_RUNBOOK.md](docs/phase-10/PHASE_10_DEPLOYMENT_RUNBOOK.md) · [PHASE_10_BACKUP_RECOVERY_AND_ROLLBACK.md](docs/phase-10/PHASE_10_BACKUP_RECOVERY_AND_ROLLBACK.md) · [PHASE_10_PORTFOLIO_DEMO_GUIDE.md](docs/phase-10/PHASE_10_PORTFOLIO_DEMO_GUIDE.md) · [PHASE_10_VALIDATION_REPORT.md](docs/phase-10/PHASE_10_VALIDATION_REPORT.md) |
| Phase 11 | [PHASE_11_ML_UI_REPORT.md](docs/phase-11/PHASE_11_ML_UI_REPORT.md) |
| Phase 12 | [PHASE_12_PRE_DEPLOYMENT_CHECKLIST.md](docs/phase-12/PHASE_12_PRE_DEPLOYMENT_CHECKLIST.md) · [PHASE_12_HARDENING_AND_CHECKS_REPORT.md](docs/phase-12/PHASE_12_HARDENING_AND_CHECKS_REPORT.md) |
| Project | [ROADMAP.md](docs/project/ROADMAP.md) · [DEVELOPMENT_SETUP.md](docs/project/DEVELOPMENT_SETUP.md) |

---

## Running Phase 0 Validation Checks

```powershell
# Windows PowerShell
python scripts\validate_docs.py
pytest tests\test_phase0_foundation.py -v
docker compose config
```

```bash
# Linux
python3 scripts/validate_docs.py
pytest tests/test_phase0_foundation.py -v
docker compose config
```

Full setup guidance (including Windows PowerShell `npm.cmd` notes) is available in [DEVELOPMENT_SETUP.md](docs/project/DEVELOPMENT_SETUP.md).

---

## Roadmap Summary

- **Phase 0:** Foundation & Engineering Blueprint *(complete)*
- **Phases 1–8:** Core Platform, Analytics, ML, Experience, Support, Campaigns & UI *(complete)*
- **Phase 9:** Security Hardening, Benchmarks & `FR-049` PII Export/Anonymization *(complete, local commit `4a61447`)*
- **Phase 10:** Local Deployment Artifacts, CI & Runbooks *(complete locally; live cloud deployment pending)*

Details: [ROADMAP.md](docs/project/ROADMAP.md).

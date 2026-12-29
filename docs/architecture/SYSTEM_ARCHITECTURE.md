# System Architecture

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.1.0 (Phase 0 Foundation)  
**Architectural Style:** Modular Monolith with a Separate Logical Data-Processing Layer

> **Scope Rule:** Customer 360 intentionally starts as a **modular monolith**, **not** microservices. No Redis, Celery, Kafka, Kubernetes, or external message brokers are introduced in Phase 0 or the initial MVP. Every component below maps strictly to the approved baseline technology stack.

---

## 1. Architectural Principles

1. **Modular Monolith First:** Fast development, simple local debugging, strong transactional integrity in PostgreSQL, and clear domain module boundaries that can be extracted later only if measured scale justifies it.
2. **Tenant Isolation by Design:** Every business operation carries a server-verified `organization_id` derived from authenticated membership—never blindly trusted from client input.
3. **Clear Layer Separation:** HTTP routing, business logic, persistence, data engineering, analytics, and ML live in separate logical packages with unidirectional dependencies.
4. **Source Lineage & Non-Destructive Identity:** Raw ingestion payloads are preserved; customer merges are explicit, audited, and reversible.
5. **Reproducibility & Testability:** Every layer is testable in isolation using Pytest, HTTPX, Vitest, and React Testing Library against isolated PostgreSQL test databases.

---

## 2. Layered Architecture

| Layer | Technology Baseline | Responsibilities | Must NOT Do |
|---|---|---|---|
| **1. Presentation Layer** (`frontend/`) | React, TypeScript, Vite | Responsive UI, forms, tables, Plotly chart rendering, client-side UX validation, auth token lifecycle | Enforce authoritative security/RBAC or hold DB logic |
| **2. API Layer** (`backend/app/api/`) | FastAPI, Pydantic | Route definitions (`/api/v1`), request/response validation, auth/RBAC dependencies, OpenAPI schema, consistent error envelope | Execute raw SQL or complex ETL transformations directly |
| **3. Business Logic Layer** (`backend/app/services/`) | Python modular services | Domain workflows (org onboarding, customer CRUD, identity merge/unmerge, import orchestration, audit logging), transaction boundaries | Parse HTTP request objects or build UI payloads |
| **4. Data Access Layer** (`backend/app/repositories/`) | SQLAlchemy 2.x | Parameterized queries, tenant-scoped CRUD (`organization_id` filter enforced), eager/lazy loading control, constraint translation | Bypass tenant scope or contain HTTP status mapping |
| **5. Database Layer** (`database/`) | PostgreSQL, Alembic | Relational integrity, UUID PKs, `TIMESTAMPTZ`, `NUMERIC` money, composite tenant FKs, indexes, migrations, optional RLS evaluation | Store plaintext passwords or unvalidated JSON blobs as primary relational model |
| **6. Data Engineering Layer** (`data-engine/`) | Python, Pandas, SQL | Source adapters, CSV/Excel extraction, schema validation, email/phone normalization, deduplication, quality scoring, staging/load | Expose public HTTP endpoints directly |
| **7. Analytics Layer** (`analytics/`) | SQL, Python, Plotly | Metric queries (CLV, AOV, Repeat Purchase, Retention, Churn, RFM), cohort definitions, chart-ready DTO builders | Mix predictive ML scores into historical observed metrics |
| **8. Machine Learning Layer** (`ml/`) | Scikit-learn (Phase 7) | Feature extraction with temporal cutoffs, K-Means segmentation, churn/propensity/value training, evaluation, versioning, batch scoring | Auto-promote un-evaluated models or read future-leaking target windows |

---

## 3. Module Responsibilities & Dependency Direction

```text
frontend (React/TS)
   │  HTTPS JSON (/api/v1)
   ▼
backend/api (FastAPI routers + Pydantic schemas + Auth/RBAC deps)
   │
   ▼
backend/services (domain logic + transaction orchestration)
   ├──► backend/repositories (SQLAlchemy 2.x, tenant-scoped) ──► PostgreSQL
   ├──► data-engine (ingest, validate, normalize, resolve)
   ├──► analytics (SQL/Python metric engines)
   └──► ml (Phase 7 training/scoring jobs, model registry)
```

- **Strict rule:** `repositories` never import `api` or `services`. `data-engine`, `analytics`, and `ml` operate on explicit typed inputs/dataframes or repository interfaces—never FastAPI `Request` objects.
- **Phase 8 Stage 2 Segmentation Layer:** Unified `segment_service.py` and parameterized `segment_rule_engine.py` sit inside `backend/app/services/` exposed via `/api/v1/segments` and lazy React routes (`/segments`, `/segments/:segmentId`), reusing Phase 6 canonical/RFM logic and Phase 7 ML registry/model-loader/K-Means scoring without adding background workers or separate services.

---

## 4. Cross-Cutting Concerns

### 4.1 Configuration Management
- Managed via typed Pydantic `BaseSettings` reading environment variables (`.env` locally, host env vars in Render/Vercel).
- `.env` is ignored by Git; `.env.example` documents placeholders only.
- Fail fast on startup when required variables (e.g., `DATABASE_URL`, `JWT_SECRET_KEY`) are missing or insecure in non-test environments.

### 4.2 Error Handling
- Single consistent JSON error envelope returned by FastAPI exception handlers:
  ```json
  {
    "error": {
      "code": "VALIDATION_ERROR",
      "message": "Human-readable description",
      "details": [],
      "request_id": "uuid-correlation-id"
    }
  }
  ```
- Internal stack traces, SQL queries, and secrets are **never** returned to clients.
- Database constraint violations (`IntegrityError`) are translated to meaningful HTTP statuses (`409 Conflict` for duplicates, `400`/`422` for invalid references).

### 4.3 Logging & Observability
- Structured JSON logs with timestamp (UTC), severity, logger name, `request_id`, `organization_id` (non-PII UUID), `user_id` (UUID), route, status code, and latency ms.
- Sensitive fields (`password`, `authorization`, raw email/phone payloads, tokens) are redacted.
- Health endpoints planned: `GET /health` (liveness) and `GET /ready` (PostgreSQL connectivity check).

### 4.4 Authentication & Authorization Summary
- Password hashing: **Argon2id**.
- Access tokens: short-lived signed JWT (e.g., 15–30 minutes).
- Refresh tokens: longer-lived opaque/JWT token with server-side revocation support (see [SECURITY.md](../security/SECURITY.md)).
- Tenant and role checks happen on every protected API request via dependency injection.

---

## 5. Architecture Diagrams

### A. High-Level System Architecture

```mermaid
flowchart TB
    User["User Browser (Desktop / Tablet)"]
    FE["Presentation Layer: React + TypeScript + Vite (Vercel target)"]
    API["API Layer: FastAPI + Pydantic /api/v1 (Render target)"]
    SVC["Business Logic Layer: Modular Domain Services"]
    REPO["Data Access Layer: SQLAlchemy 2.x Repositories"]
    DE["Data Engineering Layer: Python + Pandas (Extract, Validate, Normalize, Match)"]
    AN["Analytics Layer: SQL + Python + Plotly Metrics"]
    ML["ML Layer (Phase 7): Scikit-learn Pipelines"]
    DB["Database Layer: PostgreSQL + Alembic Migrations"]

    User -->|"HTTPS"| FE
    FE -->|"REST JSON + Bearer JWT"| API
    API --> SVC
    SVC --> REPO
    SVC --> DE
    SVC --> AN
    SVC --> ML
    DE --> REPO
    AN --> REPO
    ML --> REPO
    REPO -->|"Parameterized SQL"| DB
```

### B. Data Ingestion Pipeline

```mermaid
flowchart LR
    Upload["CSV or XLSX Upload"]
    SecCheck["File Validation (Extension, MIME, Size, Checksum)"]
    Stage["Stage Raw Rows (ingestion_batches + ingestion_records)"]
    SchemaVal["Schema Validation (Required Columns & Types)"]
    Norm["Normalize Fields (Email, Phone, Dates UTC, ISO Currency, Decimal)"]
    Dedup["Duplicate & Idempotency Check"]
    Resolve["Identity Resolution Engine"]
    Load["Atomic Load (customers, identifiers, orders, transactions)"]
    DQ["Data Quality Summary & Error Report"]
    DB["PostgreSQL"]

    Upload --> SecCheck
    SecCheck --> Stage
    Stage --> SchemaVal
    SchemaVal -->|"Valid Rows"| Norm
    SchemaVal -->|"Invalid Rows"| DQ
    Norm --> Dedup
    Dedup -->|"New / Valid"| Resolve
    Dedup -->|"Duplicate"| DQ
    Resolve --> Load
    Load --> DB
    Load --> DQ
    DQ --> DB
```

### C. Customer Identity Resolution

```mermaid
flowchart TD
    In["Normalized Incoming Customer Record"]
    ExtCheck{"Exact external_id match in same source & org?"}
    EmailCheck{"Exact verified normalized email match in org?"}
    PhoneCheck{"Unambiguous verified normalized phone match in org?"}
    ConflictCheck{"Matches multiple distinct customer IDs?"}
    NameCheck{"Exact name / partial attribute overlap?"}
    AutoLink["Auto-Link to Existing Unified Customer UUID"]
    Review["Queue in identity_match_reviews (Manual Review)"]
    NewCust["Create New Unified Customer UUID"]
    Audit["Write Audit Trail & Match Metadata"]

    In --> ExtCheck
    ExtCheck -->|"Yes"| ConflictCheck
    ExtCheck -->|"No"| EmailCheck
    EmailCheck -->|"Yes"| ConflictCheck
    EmailCheck -->|"No"| PhoneCheck
    PhoneCheck -->|"Yes"| ConflictCheck
    PhoneCheck -->|"No"| NameCheck
    ConflictCheck -->|"No (Single Match)"| AutoLink
    ConflictCheck -->|"Yes (Conflict)"| Review
    NameCheck -->|"Yes (Never Auto-Merge on Name)"| Review
    NameCheck -->|"No"| NewCust
    AutoLink --> Audit
    Review --> Audit
    NewCust --> Audit
```

### D. Authentication Flow

```mermaid
sequenceDiagram
    actor Client as React Client
    participant API as FastAPI Auth Router
    participant SVC as Auth Service
    participant DB as PostgreSQL

    Client->>API: POST /api/v1/auth/login (email, password)
    API->>SVC: Validate credentials payload
    SVC->>DB: Fetch user by normalized email
    DB-->>SVC: User record + Argon2id hash
    SVC->>SVC: Verify password with Argon2id
    alt Invalid credentials
        SVC-->>API: Auth error (generic message)
        API-->>Client: 401 Unauthorized
    else Valid credentials
        SVC->>DB: Verify active organization membership & role
        SVC->>DB: Write login event to audit_logs
        SVC-->>API: Access JWT (short-lived) + Refresh token
        API-->>Client: 200 OK (tokens + user & org summary)
    end
    Client->>API: GET /api/v1/customers (Authorization: Bearer JWT)
    API->>SVC: Verify JWT signature, exp, active membership & RBAC
    SVC->>DB: Query customers WHERE organization_id = token.org_id
    DB-->>SVC: Tenant-scoped rows
    SVC-->>API: Paginated response
    API-->>Client: 200 OK
```

### E. Customer Profile Data Flow

```mermaid
flowchart LR
    Req["GET /api/v1/customers/{id}/profile"]
    Guard["Auth + RBAC + Active org_id Guard"]
    Svc["Customer Profile Service"]
    CustRepo["Customer & Identifiers Repo"]
    OrderRepo["Orders & Transactions Repo"]
    Timeline["Activity Timeline Aggregator"]
    Future["Phase 8 Stages 3-5 Active: Interactions, Notes, Follow-ups, Feedback, Support Tickets, Campaigns (ML Serving Active via Stage 6)"]
    DB["PostgreSQL"]
    Resp["Unified Customer 360 JSON Response"]

    Req --> Guard
    Guard --> Svc
    Svc --> CustRepo
    Svc --> OrderRepo
    Svc --> Timeline
    Svc -.->|"Post-MVP"| Future
    CustRepo --> DB
    OrderRepo --> DB
    Timeline --> DB
    Future -.-> DB
    DB --> Resp
```

---

## 6. Future Scaling Strategy (Post-MVP Only)

Only introduce additional infrastructure when measured metrics prove a bottleneck:

1. **Database Optimization First:** Indexes, query tuning (`EXPLAIN ANALYZE`), materialized views for heavy analytics, and connection pooling (PgBouncer via managed PostgreSQL).
2. **Partitioning:** Partition `ingestion_records`, `audit_logs`, and `transactions` by time or `organization_id` hash if row counts reach tens of millions.
3. **Async Background Processing (When Justified):** Move large imports (> 50k rows) and ML training jobs to a separate worker process reusing the exact same `data-engine/` and `ml/` packages.
4. **Row-Level Security (RLS):** Enable PostgreSQL RLS policies for defense-in-depth multi-tenancy (evaluated in Phase 2/9).
5. **Service Extraction (Last Resort):** Extract `data-engine/` or `ml/` into standalone deployable services only when independent scaling or SLAs demand it.

# Non-Functional Requirements (NFR)

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.1.0 (Phase 0 Foundation)

> **Important:** All quantitative performance, availability, and scalability figures below are **proposed engineering targets** for future implementation and load testing. **None have been benchmarked or verified in Phase 0.**

---

## 1. Requirements Table

| ID | Category | Requirement | Proposed Target / Rule | Verification Method | Status |
|---|---|---|---|---|---|
| `NFR-001` | Performance | Customer search latency | p95 < 500 ms under local test workload (10,000 customers, 10 concurrent users, indexed PostgreSQL) | Locust / pytest-benchmark / k6 in Phase 9 | Target (Unverified) |
| `NFR-002` | Performance | Simple DB-backed API latency | p95 < 500 ms for GET/POST single-record and paginated endpoints under local test workload | Automated API benchmark in Phase 9 | Target (Unverified) |
| `NFR-003` | Performance | CSV batch ingestion throughput | Process 10,000 valid customer CSV rows in < 30 s locally without exhausting memory | Ingestion benchmark test in Phase 3/9 | Target (Unverified) |
| `NFR-004` | Scalability | Stateless API & tenant partitioning readiness | Backend holds zero local in-memory session state (except stateless JWT / DB-backed refresh revocation); supports horizontal worker scaling later without rewriting schemas | Architecture review & Docker scaling check | Target (Planned) |
| `NFR-005` | Maintainability | Modular monolith & code quality | Strict separation of API, service, repository, and data-engine layers; Python type hints; TypeScript `strict: true`; formatting/linting configured in Phase 1 | Static checks (`ruff`, `mypy`, `tsc`, `eslint`) | Target (Planned) |
| `NFR-006` | Reliability | Idempotent pipeline retries | Re-running or retrying an ingestion batch creates **0** duplicate `orders`, `transactions`, or `customers` | Integration & DQ retry tests in Phase 3 | Target (Planned) |
| `NFR-007` | Reliability | Atomic database transactions | Multi-table operations (org creation, merge/unmerge, order+items load) execute in atomic SQL transactions with rollback on error | Integration rollback tests in Phase 2–4 | Target (Planned) |
| `NFR-008` | Availability | Proposed availability posture | Local dev: best-effort. Future cloud target: 99.5% monthly uptime objective for MVP SaaS **after** hosting SLA & monitoring review (no SLA claimed today) | Synthetic health monitoring in Phase 10 | Target (Unverified) |
| `NFR-009` | Security | Credential protection | Passwords hashed strictly with **Argon2id**; plaintext passwords never stored, logged, or returned | Unit & security review tests in Phase 1 | Target (Planned) |
| `NFR-010` | Security | Secrets management | All secrets (JWT keys, DB credentials, API tokens) injected via environment variables or secrets manager; `.env` excluded via `.gitignore` | Automated secret scan + CI check | Target (Enforced in Phase 0 for repo hygiene) |
| `NFR-011` | Security | Multi-tenant isolation | Server-side tenant enforcement on every query + composite tenant-aware FKs + evaluation of PostgreSQL Row-Level Security (RLS) | Negative cross-tenant integration tests | Target (Planned) |
| `NFR-012` | Security | Upload security | File extension/MIME validation, max upload size (10 MB default), UTF-8 checks, no macro/formula execution, CSV formula-injection neutralization | Malicious file upload test suite in Phase 3 | Target (Planned) |
| `NFR-013` | Privacy | Privacy & data minimization | Collect minimum required personal data; support retention policies, export, and customer anonymization; synthetic data only in portfolio dev. Legal review required before real Indian SaaS use (DPDP Act 2023) | Privacy review checklist + export/delete tests | Target (Planned; Legal review required) |
| `NFR-014` | Data Integrity | Precision & referential integrity | UUID PKs, `TIMESTAMPTZ` UTC timestamps, `NUMERIC` for money + explicit ISO 4217 currency, FKs enforced at DB level, source lineage retained | Alembic schema inspection & constraint tests | Target (Designed in Phase 0) |
| `NFR-015` | Observability | Structured logging & health checks | JSON structured logs with `request_id` correlation ID, redacted PII/secrets, `/health` and `/ready` endpoints, append-only `audit_logs` | Log inspection & health endpoint tests | Target (Planned) |
| `NFR-016` | Accessibility | WCAG baseline | Target WCAG 2.1 Level AA for keyboard navigation, contrast, form labels, and ARIA attributes in React UI | Axe/Lighthouse audit & RTL role queries | Target (Planned) |
| `NFR-017` | Usability | Responsive UI & clear states | Desktop + tablet responsive layout; explicit loading, empty, validation, and recoverable error states on all primary screens | Component & E2E tests in Phase 5 | Target (Planned) |
| `NFR-018` | Testability | Automated test coverage | Target >= 80% line coverage on critical backend business logic, identity resolution, and data-engine transforms (measured only after execution; **no coverage claimed in Phase 0**) | Pytest + coverage / Vitest in Phases 1–10 | Target (Unverified) |
| `NFR-019` | Portability | Cross-platform developer experience | Works on Windows 11 (PowerShell/CMD) and Linux (bash); containerized PostgreSQL via Docker Compose; `pathlib` for file paths | Tested setup instructions & compose config | Target (Partially validated in Phase 0) |

---

## 2. Explicit Distinction: Proposed Targets vs. Verified Results

| Area | Proposed Target | Verified in Phase 0? | Reason |
|---|---|---|---|
| API / Search Latency (`NFR-001`, `NFR-002`) | p95 < 500 ms | **No** | No API or database exists in Phase 0 |
| Ingestion Throughput (`NFR-003`) | 10,000 rows < 30 s | **No** | No ingestion pipeline exists in Phase 0 |
| Availability (`NFR-008`) | 99.5% future target | **No** | Not deployed; no load testing or SLA |
| Code Coverage (`NFR-018`) | >= 80% critical modules | **No** | No application code in Phase 0 |
| Secret Exclusion (`NFR-010`) | 0 secrets committed | **Checked** | Phase 0 validation script scans created files |
| Documentation & Schema Rules (`NFR-014`) | All rules documented & consistent | **Checked** | Phase 0 ERD/docs validation script |

---

## 3. Environment & Workload Assumptions for Future Benchmarks

When Phase 9 runs performance tests for `NFR-001`–`NFR-003`, benchmarks must document:
- CPU cores, RAM, disk type, OS, Python/PostgreSQL versions.
- Dataset size: e.g., 10,000 customers, 25,000 identifiers, 50,000 orders, 100,000 order items.
- Concurrency profile: e.g., 10 concurrent virtual users over 60 seconds.
- Cold vs. warm database buffer cache.
- Query execution plans (`EXPLAIN ANALYZE`) for top search and analytics queries.

# Testing Strategy & Traceability Matrix

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.1.0 (Phase 0 Foundation)  
**Test Stack:** Pytest, HTTPX, Vitest, React Testing Library

> **Evidence Rule:** Testing is embedded in every phase. **Zero application code coverage is claimed in Phase 0** because no application code exists yet. Only executed Phase 0 foundation checks are reported in [PHASE_0_VALIDATION_REPORT.md](PHASE_0_VALIDATION_REPORT.md).

---

## 1. Test Categories

### A. Unit Testing (`Pytest` / `Vitest`)
- Email & phone normalization (`FR-024`, `FR-025`).
- Schema validation & type parsing (`Decimal` money, ISO currency, UTC dates).
- Deterministic identity matching rules & name-only non-merge guard (`FR-023`, `FR-027`).
- Metric formulas: CLV, AOV, Repeat Purchase Rate, Retention, Churn, RFM tie-breaking (`FR-031`–`FR-037`).
- Pydantic schemas, password hashing wrapper, JWT claims helper.
- Zero external DB or network dependency; fast execution (< 10 s target).

### B. Integration Testing (`Pytest` + `HTTPX` + PostgreSQL)
- FastAPI route handlers against a real isolated PostgreSQL test database (never SQLite-only substitutes for JSONB/UUID/TIMESTAMPTZ/composite FK checks).
- SQLAlchemy 2.x relationships, check constraints, unique constraints, and composite tenant foreign keys.
- End-to-end CSV/XLSX ingestion batch lifecycle, status transitions, and atomic rollback on error.
- Authentication (`401`), RBAC (`403`), and cross-tenant isolation (`404`/`403` zero leakage).
- Alembic migration up/down smoke tests.

### C. Frontend Testing (`Vitest` + `React Testing Library`)
- Component rendering (customer search table, profile view, import upload form, analytics KPI cards).
- Client-side form validation & accessible labels (`getByRole`, `getByLabelText`).
- API error handling (`401`, `403`, `422`, `500`), empty states, and loading states.
- Navigation guards and role-conditional UI hiding.

### D. End-to-End (E2E) Testing (Phase 5+)
- User login → source registration → CSV upload → schema validation → customer search → unified Customer 360 profile display → manual review resolution → analytics summary verification.
- Playwright or Cypress evaluated at Phase 5 kickoff (not installed in Phase 0).

### E. Security Testing
- Unauthenticated access returns `401` on all protected endpoints.
- Cross-tenant resource UUID probing returns `404`/`403` with zero data leaked.
- Tampered, expired, wrong-type, or revoked JWT tokens rejected.
- SQL injection strings in search/filter/sort parameters return zero unintended rows.
- Malicious file uploads (`.exe`, `.xlsm`, oversized CSV, path-traversal filename, CSV formula cells) rejected or neutralized.
- Permission escalation attempts (`viewer` calling admin/merge/import routes) return `403`.

### F. Data Quality Testing
- Missing required columns & missing optional fields.
- Intra-batch duplicate rows and repeated file upload (idempotency check: 0 duplicate transactions).
- Invalid email formats (`bad@@example`, missing domain).
- Invalid/ambiguous phone numbers (`0000`, short strings).
- Conflicting customer identity attributes (same email as A, same phone as B).
- Exact same name with different emails/phones (**must NOT auto-merge**).
- Invalid transactions (negative amount, bad currency code, null FK, cancelled order exclusion).

### G. Performance Testing (Phase 9)
- Customer search p95 < 500 ms target on 10,000 synthetic customers (`NFR-001`).
- Simple paginated API endpoints p95 < 500 ms target (`NFR-002`).
- Large CSV import (10,000+ rows) runtime and memory profile (`NFR-003`).
- `EXPLAIN ANALYZE` verification on search, identity lookup, and analytics queries.

---

## 2. Conventions, Fixtures & Isolation

- **Naming Conventions:**
  - Python test files: `test_<module_or_feature>.py`
  - Python test functions: `test_<action>_<condition>_<expected_outcome>`
  - Frontend test files: `<ComponentName>.test.tsx`
- **Directory Structure (Planned across Phases 0–10):**
  ```text
  tests/
  ├── test_phase0_foundation.py   # Active in Phase 0
  ├── unit/                       # Phase 1+
  ├── integration/                # Phase 1+
  ├── security/                   # Phase 1+
  ├── data_quality/               # Phase 3+
  ├── performance/                # Phase 9
  └── fixtures/                   # Synthetic CSV/XLSX samples (never real PII)
  ```
- **Test Database Isolation:** Dedicated `customer360_test` database; wrap each integration test in a rolled-back transaction or truncate deterministically between tests. Never touch dev or production databases.
- **Mocking Strategy:** Avoid mocking PostgreSQL inside integration tests; mock only external boundaries (clock/time via explicit `as_of_date`, future optional external APIs).
- **CI Strategy (Phase 1+):** Run `scripts/validate_docs.py`, `pytest`, `ruff`, `vitest`, and `tsc --noEmit` on every pull request via GitHub Actions.
- **Test Reporting:** Record exact command, exit code, passed/failed/skipped counts, and failure reasons. Never report unexecuted tests as passed.

---

## 3. Requirement-to-Test Traceability Matrix

Every `Must Have` functional requirement maps to at least one planned automated test ID (`T-xxx`). All `Should Have` and `Could Have` FRs are also mapped for completeness.

| FR ID | Priority | Phase | Planned Test ID(s) | Test Category | Expected Verification |
|---|---|---|---|---|---|
| `FR-001` | Must Have | 1 | `T-ORG-001`, `T-ORG-002` | Integration | Create org sets creator `org_admin`; duplicate slug returns `409` |
| `FR-002` | Must Have | 1 | `T-ORG-003`, `T-ORG-004` | Integration, Security | Add/suspend member; cannot remove last active `org_admin` |
| `FR-003` | Must Have | 1–2 | `T-SEC-001`, `T-SEC-002` | Integration, Security | Cross-tenant read/write blocked; composite FKs reject cross-org link |
| `FR-004` | Should Have | 8–9 | `T-ORG-005` | Integration | Settings validation and audit trail on update |
| `FR-005` | Must Have | 1 | `T-AUTH-001`, `T-AUTH-002` | Unit, Integration | Register hashes with Argon2id; duplicate email `409`; weak password `422` |
| `FR-006` | Must Have | 1 | `T-AUTH-003`, `T-AUTH-004` | Integration, Security | Valid login issues JWT; bad creds generic `401`; tampered/revoked token rejected |
| `FR-007` | Must Have | 1 | `T-SEC-003`, `T-SEC-004` | Integration, Security | Role matrix enforcement (`403` for unauthorized role) |
| `FR-008` | Should Have | 9 | `T-SEC-005` | Integration | Permission catalog lookup and guard evaluation |
| `FR-009` | Must Have | 2 | `T-CUST-001`, `T-CUST-002` | Integration | Manual customer create/update; invalid email/phone returns `422` |
| `FR-010` | Must Have | 2 | `T-CUST-003`, `T-SEC-006` | Integration, Security | Paginated search + SQLi payload safety + perf check |
| `FR-011` | Must Have | 2 | `T-CUST-004` | Integration | Unified profile aggregates identifiers, spend by currency, merged redirect |
| `FR-012` | Must Have | 2–4 | `T-CUST-005` | Integration | Identifier add/list/unlink with provenance; verified conflict returns `409` |
| `FR-013` | Must Have | 2 | `T-CUST-006` | Integration | Chronological activity timeline with type/date filtering |
| `FR-014` | Must Have | 3 | `T-SRC-001` | Integration | Source registration unique key; deactivation preserves lineage |
| `FR-015` | Must Have | 3 | `T-ING-001`, `T-SEC-007` | Integration, Security | Valid CSV creates batch; oversized/`.exe`/empty rejected |
| `FR-016` | Should Have | 3 | `T-ING-002`, `T-SEC-008` | Integration, Security | `.xlsx` imports cleanly; `.xlsm` rejected; formula injection safe |
| `FR-017` | Must Have | 3 | `T-DQ-001` | Unit, Data Quality | Missing header fails batch early; bad row isolates error |
| `FR-018` | Must Have | 3 | `T-DQ-002` | Unit, Data Quality | Email, phone, UTC date, currency, `Decimal` normalization |
| `FR-019` | Must Have | 3 | `T-DQ-003`, `T-ING-003` | Integration, Data Quality | Repeated file upload creates 0 duplicate orders/transactions |
| `FR-020` | Must Have | 3 | `T-ING-004` | Integration | Batch status transitions & row counter reconciliation invariant |
| `FR-021` | Must Have | 3 | `T-ING-005` | Integration | Row error inspection and idempotent failed-row retry |
| `FR-022` | Must Have | 3 | `T-DQ-004` | Integration, Data Quality | 6-dimension data quality report persisted & returned |
| `FR-023` | Must Have | 4 | `T-IDR-001`, `T-IDR-002` | Unit, Integration | Deterministic match priority; org-scoped only |
| `FR-024` | Must Have | 4 | `T-IDR-003` | Unit, Data Quality | Email trim/lowercase/syntax rejection |
| `FR-025` | Must Have | 4 | `T-IDR-004` | Unit, Data Quality | Phone E.164 normalization & dummy string rejection |
| `FR-026` | Must Have | 4 | `T-IDR-005` | Integration | Multiple external IDs map to one internal UUID |
| `FR-027` | Must Have | 4 | `T-IDR-006` | Integration, Data Quality | Exact-name-only pairs queue for review, never auto-merge |
| `FR-028` | Must Have | 4 | `T-IDR-007` | Integration, Data Quality | Cross-customer email/phone conflict halts merge & creates review |
| `FR-029` | Must Have | 4 | `T-IDR-008`, `T-SEC-009` | Integration, Security | Approve/reject review; `viewer` blocked with `403` |
| `FR-030` | Must Have | 4 | `T-IDR-009` | Integration | Merge snapshot stored; unmerge restores customer & logs reversal |
| `FR-031` | Must Have | 6 (basic MVP) | `T-AN-001` | Unit, Integration | Total/active/new counts exclude merged stubs |
| `FR-032` | Must Have | 6 (basic MVP) | `T-AN-002` | Unit, Integration | Historical CLV subtracts refunds, groups by currency, zero-order safe |
| `FR-033` | Must Have | 6 (basic MVP) | `T-AN-003` | Unit, Integration | AOV excludes cancelled orders; zero orders return `null` |
| `FR-034` | Must Have | 6 (basic MVP) | `T-AN-004` | Unit, Integration | Repeat Purchase Rate matches golden SQL fixture |
| `FR-035` | Should Have | 6 | `T-AN-005` | Unit, Integration | Cohort & period retention with zero-cohort guard |
| `FR-036` | Should Have | 6 | `T-AN-006` | Unit, Integration | Churn rate returns threshold & observation window |
| `FR-037` | Should Have | 6 | `T-AN-007` | Unit, Integration | RFM handles `< 5` distinct values gracefully |
| `FR-038` | Could Have | 7–8 | `T-SEG-001` | Integration | Segment creation, refresh timestamp, membership counts |
| `FR-039` | Could Have | 7 | `T-ML-001` | Unit, Integration | Churn temporal cutoff leakage check + scoring output schema |
| `FR-040` | Could Have | 7 | `T-ML-002` | Integration | Prediction history appends without overwriting prior rows |
| `FR-041` | Could Have | 7 | `T-ML-003` | Integration | Model registry blocks promotion of un-evaluated models |
| `FR-042` | Should Have | 8 | `T-CX-001` | Integration | Support ticket ingest, dedup, customer linkage |
| `FR-043` | Could Have | 8 | `T-CX-002` | Integration | Feedback rating scale validation |
| `FR-044` | Should Have | 8 | `T-CX-003` | Integration | Omni-channel timeline unifies orders, tickets, feedback |
| `FR-045` | Could Have | 8 | `T-CX-004` | Unit | Empty text skips sentiment cleanly |
| `FR-046` | Must Have | 2 | `T-AUD-001`, `T-SEC-010` | Integration, Security | Audit logs append-only, admin-only, zero secrets stored |
| `FR-047` | Should Have | 9 | `T-ADM-001` | Integration | Admin permissions matrix read/update audit |
| `FR-048` | Should Have | 9 | `T-ADM-002` | Integration | Import monitoring summary filters by status/source |
| `FR-049` | Could Have | 9 | `T-PRIV-001` | Integration | Customer PII anonymization preserves financial integrity |

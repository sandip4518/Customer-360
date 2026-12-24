# Phase 4 Test, Security & Performance Report

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-24  
**Environment:** Windows 11, Python `3.12.10` (`backend/.venv`), Docker PostgreSQL `17-alpine` (`customer360_test`, port `5433`, restricted role `customer360_app`)  
**Alembic Head:** `0004_phase4_identity`

---

## 1. Automated Verification Summary

| Check | Status | Actual Result |
|---|---|---|
| Alembic migration `0004_phase4_identity` | PASS | Applied to `customer360` and `customer360_test`; `upgrade → downgrade 0003_phase3_ingestion → upgrade` passed cleanly |
| `data-engine` Ruff lint | PASS | `All checks passed!` |
| `data-engine` unit tests (`pytest -q`) | PASS | `7 passed in 0.91s` |
| Backend Ruff format check | PASS | `83 files already formatted` |
| Backend Ruff lint | PASS | `All checks passed!` |
| Backend strict `mypy app` | PASS | `Success: no issues found in 58 source files` |
| Backend full pytest suite (Phases 1–4) | PASS | `71 passed, 0 failed, 0 skipped, 1 warning in 208.54s` |
| Backend code coverage (`--cov=app`) | PASS | **89%** (`3,657` statements, `384` missed) |
| Live smoke check (`/health/live`, `/health/ready`, `/openapi.json`) | PASS | `200`, `200`, `200` with **14** Phase 4 routes registered |
| `scripts/validate_docs.py` secret scan | PASS | `0` hardcoded secret patterns across `300` text files *(local gitignored `.env` flagged as expected)* |
| Mermaid CLI render (`mmdc`) | SKIPPED | `mmdc` executable not installed on host `PATH` (18 blocks structurally valid) |

### Key Module Coverage
- `app/services/identity_resolution/match_evaluator.py`: **100%**
- `app/api/v1/endpoints/customer_merges.py`: **100%**
- `app/api/v1/endpoints/identity_reviews.py`: **100%**
- `app/models/customer.py` & `app/core/permissions.py`: **100%**
- `app/schemas/customer.py`: **98%**
- `app/services/identity_resolution/conflict_detector.py`: **96%**
- `app/services/identity_resolution/normalizers.py`: **94%**
- `app/services/identity_resolution/merge_service.py`: **90%**
- `app/services/identity_resolution/identifier_matcher.py`: **88%**
- `app/services/identity_resolution/review_service.py`: **86%**
- `app/services/identity_resolution/resolution_service.py`: **82%**
- `app/services/identity_resolution/profile_service.py`: **63%** (uncovered optional filter/history branches; endpoints covered by integration tests)

---

## 2. Local Performance & Query Plan Measurements

Measured locally against Docker PostgreSQL 17 (`customer360_test`, `customer360_app`, forced RLS enabled; benchmark tenant truncated afterward):

| Operation | Workload | Measured Result |
|---|---|---|
| Identity resolution (new customers) | 500 unique records (single org, 3 idents/row) | **5,881.8 ms** (**85.0 rec/s**) |
| Customer search (`external_id`) | 20 requests over 500 customers | **p50 63.0 ms** / max **135.7 ms** |
| Unified customer profile (`GET /customers/{id}`) | 20 requests | **p50 57.7 ms** / max **315.1 ms** |
| Identity review queue (`GET /identity-reviews`) | 20 requests | **p50 31.1 ms** / max **62.3 ms** |
| Customer merge (`POST /customers/{id}/merge`) | 1 merge | **79.2 ms** |
| Merge reversal (`POST /customer-merges/{id}/reverse`) | 1 selective reversal | **56.5 ms** |

### PostgreSQL `EXPLAIN` Check (`external_id` lookup)
```text
Result  (cost=0.27..6.04 rows=1 width=32)
  One-Time Filter: ((NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid = '<org_uuid>'::uuid)
  ->  Index Scan using uq_cust_ident_external_id on customer_identifiers  (cost=0.27..6.04 rows=1 width=32)
        Index Cond: ((organization_id = '<org_uuid>'::uuid) AND (source_system_id = '<src_uuid>'::uuid) AND ((normalized_value)::text = 'B-00100'::text))
```
Confirms index usage under forced RLS (`One-Time Filter`). Note: these are single-user local baseline measurements, not multi-tenant production load tests.

---

## 3. Issues Discovered & Fixed During Phase 4

1. **`identity_match_reviews.status` `VARCHAR(20)` truncation:** `'needs_more_information'` (22 chars) raised `StringDataRightTruncation`. Fixed by widening `status` to `VARCHAR(30)` in both `app/models/customer.py` and reversible migration `0004_phase4_identity.py`.
2. **Real conflict discovered across Phase 3 synthetic fixtures:** `customers_valid.csv` (`CUST-002`, `9876543210` + `IN`) and `mixed_quality.xlsx` (`XLSX-001`, `+91 98765 43210`) both normalize to `+919876543210`. Phase 4 rightly refused to auto-merge Maya into Bob and routed `XLSX-001` to manual review (`review_required_rows == 1`). Updated the Phase 3 integration assertion accurately without weakening matching rules.
3. **Bulk ingestion query roundtrips:** Combined `external_id`, `email`, and `phone` lookups into a single `customer_identifiers` query, skipped `existing_review` checks on non-retry fresh rows, and inserted brand-new customer identifiers directly in one `flush()`.
4. **Concurrent merge test isolation:** Instantiated a dedicated `create_app()` per worker thread so one thread's lifespan shutdown cannot dispose the other thread's engine.
5. **Strict `mypy` dict annotation:** Added explicit `dict[uuid.UUID, uuid.UUID]` typing in `merge_service.py` line 565.

---

## 4. Non-Blocking Warning

- `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` (upstream notice; unchanged from Phases 1–3).

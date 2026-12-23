# Phase 3 Test & Performance Report

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-23  
**Environment:** Windows 11, Python `3.12.10` (`backend/.venv`), Docker PostgreSQL `17.12` (`customer360_test`, port `5433`, restricted role `customer360_app`)

---

## 1. Test & Quality Summary

| Check | Status | Actual Result |
|---|---|---|
| `data-engine` unit tests (`pytest -v`) | PASS | `7 passed in 0.71s` |
| `data-engine` Ruff (`ruff check .`) | PASS | `All checks passed!` (exit `0`) |
| Backend full suite (Phases 1 + 2 + 3) | PASS | `61 passed, 0 failed, 0 skipped, 1 warning in 39.38s` |
| Backend code coverage (`--cov=app`) | PASS | **91%** (`2,281` statements, `213` missed) |
| Backend Ruff lint (`ruff check .`) | PASS | `All checks passed!` (67 files, exit `0`) |
| Backend Ruff format (`ruff format --check .`) | PASS | `67 files already formatted` (exit `0`) |
| Strict type check (`mypy app` incl. `c360_data_engine`) | PASS | `Success: no issues found in 45 source files` (exit `0`) |
| Alembic migration `0003_phase3_ingestion` | PASS | Applied cleanly to `customer360` and `customer360_test`; fresh DB `upgrade → downgrade base → upgrade` passed |
| Cross-tenant & RLS ingestion tests | PASS | Org B gets `404` on all Org A batches/errors/retries/sources; spoofed CSV `organization_id` cannot override Org A |
| Idempotency & retry tests | PASS | Duplicate `Idempotency-Key` & checksum return existing batch; different source creates new batch; intra-file & cross-batch duplicates flagged; retry preserves loaded rows |

---

## 2. Local Ingestion Performance Measurements (Synthetic CSV, Chunk Size = 1,000)

Measured end-to-end through FastAPI `TestClient` → `c360_data_engine` → Docker PostgreSQL `17.12` (`customer360_app`, forced RLS), with `tracemalloc` peak Python memory:

| Rows | File Size | Loaded (New) | Prior-Batch Dups | Total Wall Time | Throughput | Validation Time | Peak Python RAM |
|---:|---:|---:|---:|---:|---:|---:|---:|
| `1,000` | 89.9 KB | `1,000` | `0` | **2.86 s** | **349.4 rows/s** | 336.0 ms | **6.4 MB** |
| `5,000` | 457.9 KB | `4,000` | `1,000` | **12.57 s** | **397.9 rows/s** | 887.6 ms | **7.8 MB** |
| `25,000` | 2.33 MB | `20,000` | `5,000` | **56.91 s** | **439.3 rows/s** | 3,937.9 ms | **14.6 MB** |

*(Benchmark tenant data was truncated cleanly after measurement.)*

### Engineering Interpretation
- **Memory bounded:** A **25×** row increase (1k → 25k) increased peak Python RAM from only **6.4 MB → 14.6 MB**, validating streaming chunked design.
- **Comparison to Phase 0 `NFR-003` target (`10,000 rows < 30 s`):** At ~400–440 rows/s locally, 10,000 rows projects to ~23–25 s (within the proposed local target, though not benchmarked under multi-user concurrency or production latency).
- **Primary bottleneck:** SQLAlchemy ORM `add_all()` row-by-row roundtrip/hydration during persistence — validation itself took only **3.94 s** for 25,000 rows (~6,350 rows/s). Future Phase 9 optimization can switch to Core bulk `INSERT` or PostgreSQL `COPY`.

---

## 3. Issues Discovered & Fixed

1. **`alembic_version.version_num` `VARCHAR(32)` limit:** Shortened initial revision ID from `0003_phase3_ingestion_enhancements` (35 chars) to `0003_phase3_ingestion` (21 chars). Transactional DDL rolled back cleanly.
2. **Phase 2 `test_rbac_permission_catalog_boundaries` expectation:** Updated `VIEWER` assertion to include Phase 3 read-only `SOURCE_SYSTEMS_READ` and `INGESTION_READ`.
3. **Cross-package `mypy` strict checking:** Added PEP 561 `py.typed` marker to `c360_data_engine`, configured `mypy_path = "../data-engine"`, typed `status_counts: dict[str, int]`, typed `file_format: FileFormat`, and removed an unreachable fallback return line in `validation_engine.py`.

---

## 4. Non-Blocking Warning

- `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` (upstream notice; unchanged from Phases 1–2).

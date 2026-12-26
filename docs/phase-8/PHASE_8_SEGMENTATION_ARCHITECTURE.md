# Phase 8 Stage 2 — Segmentation Architecture

**Baseline:** `d3a16c0` · **Alembic Head:** `0008_phase8_segments_lifecycle`  
**Strategy:** Option A — additive evolution of `customer_segments` and `customer_segment_members` (single source of truth; zero competing segment tables).

---

## 1. Architectural Boundaries

```mermaid
flowchart TB
    FE["React SPA: /segments and /segments/:id"]
    API["FastAPI: /api/v1/segments (segments_router)"]
    SVC["segment_service.py (Lifecycle, Locking, Audit, Stats)"]
    RE["segment_rule_engine.py (Allowlisted AST -> Parameterized SQL)"]
    RFM["Phase 6: analytics_service._compute_scored_rfm"]
    ML["Phase 7: ml_model_loader + build_segmentation_dataset + predict_kmeans_segments"]
    CTE["Phase 6: CANONICAL_CUSTOMER_CTE + PREAGG_ORDER_REFUNDS_CTE + ELIGIBLE_ORDERS_CTE"]
    DB["PostgreSQL 17 (Forced RLS, Composite Tenant FKs, No DELETE Grants)"]

    FE --> API
    API --> SVC
    SVC --> RE
    SVC --> RFM
    SVC --> ML
    SVC --> CTE
    RE --> CTE
    CTE --> DB
```

- **Zero duplicated algorithms:** K-Means scoring delegates to `ml/customer360_ml/segmentation/kmeans.py` + `build_segmentation_dataset`; RFM scoring delegates to `app.analytics.services.analytics_service._compute_scored_rfm`; canonical identity resolution and net-revenue aggregation delegate to `app.analytics.queries.foundation`.
- **Phase 7 ML route preservation:** `/api/v1/ml/segments/*` and `app/services/ml_registry_service.py` remain backward compatible and untouched.
- **No unnecessary infrastructure:** Synchronous, transactional API execution with PostgreSQL transaction-scoped advisory locks (`pg_advisory_xact_lock`). No Redis, Celery, Kafka, cron schedulers, or microservices.

---

## 2. Unified Four-Type Segment Model

| `segment_type` | `model_id` Constraint | Source of Membership | Currency Rule |
|---|---|---|---|
| `ml_kmeans` | **`NOT NULL`** (composite FK → `ml_models`) | Eligible `trained` + `is_active` + `production` K-Means model (`cluster_N` neutral index only) | Model currency or org default |
| `rfm` | **`NULL`** | Explicit numeric/score range criteria over Phase 6 single-currency RFM output (no hardcoded labels) | **Required** ISO 4217 (`CHECK` enforced) |
| `rule` | **`NULL`** | Versioned JSON AST (`v1.0`) compiled to parameterized SQL over allowlisted fields/operators | **Required** if `net_spend` or `avg_order_value` used |
| `static` | **`NULL`** | Manually curated canonical customer UUIDs (cross-tenant rejected; merged stubs resolved) | Optional |

---

## 3. PostgreSQL NULL-Safe Uniqueness & Constraint Matrix

Because standard PostgreSQL `UNIQUE` constraints treat `NULL` values as distinct, `0008_phase8_segments_lifecycle` replaces the Phase 7 table-level unique constraints with **partial unique indexes**:

### `customer_segments`
- `uq_customer_segments_org_model_key_ml`: `UNIQUE (organization_id, model_id, segment_key) WHERE model_id IS NOT NULL`
- `uq_customer_segments_org_key_current_nonml`: `UNIQUE (organization_id, segment_key) WHERE model_id IS NULL AND is_current = true`
- `uq_customer_segments_org_key_ver_nonml`: `UNIQUE (organization_id, segment_key, snapshot_version) WHERE model_id IS NULL`
- `ck_customer_segments_model_ref_match`: `(segment_type = 'ml_kmeans' AND model_id IS NOT NULL) OR (segment_type <> 'ml_kmeans' AND model_id IS NULL)`
- `ck_customer_segments_rfm_currency_req`: `segment_type <> 'rfm' OR currency_code IS NOT NULL`
- `ck_customer_segments_definition_obj`: `jsonb_typeof(definition_json) = 'object'`

### `customer_segment_members`
- `uq_segment_member_org_model_cust_ml`: `UNIQUE (organization_id, model_id, customer_id) WHERE model_id IS NOT NULL`
- `uq_segment_member_org_seg_cust_current_nonml`: `UNIQUE (organization_id, segment_id, customer_id) WHERE model_id IS NULL AND is_current = true`
- `ck_segment_members_model_match`: `(source_type = 'ml_kmeans' AND model_id IS NOT NULL) OR (source_type <> 'ml_kmeans' AND model_id IS NULL)`
- `ck_segment_members_removed_state`: `(is_current = true AND removed_at IS NULL) OR (is_current = false)`

---

## 4. Safe Rule AST Compiler (`segment_rule_engine.py`)

- **Approved Fields (14):** `lifecycle_status`, `country_code`, `city`, `has_email`, `has_phone`, `first_seen_at`, `last_activity_at`, `days_since_first_seen`, `days_since_last_activity`, `order_count`, `net_spend`, `avg_order_value`, `recency_days`, `refund_count`.
- **Approved Operators (11):** `equals`, `not_equals`, `greater_than`, `greater_than_or_equal`, `less_than`, `less_than_or_equal`, `in`, `not_in`, `between`, `is_null`, `is_not_null`.
- **Complexity Bounds:** Max nesting depth `3`, max total predicates `20`, max `in`/`not_in` list items `50`.
- **Safety Guarantees:** Strict Pydantic `extra="forbid"`, hardcoded field-to-SQL dictionary, named SQLAlchemy bind parameters (`:p_0`, `:p_1`, …), zero `eval()`/`exec()`, zero string-interpolated user values, and hard exclusion of `merged`/`archived` canonical customer stubs.

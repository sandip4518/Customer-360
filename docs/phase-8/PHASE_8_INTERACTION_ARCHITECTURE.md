# Phase 8 Stage 3 — Interaction, Follow-up & Feedback Architecture

## 1. Purpose and Scope

Stage 3 implements tenant-isolated Customer Experience (CX) foundations within the existing Customer 360 modular monolith:

- **Interactions & Notes (`interactions`)** with explicit visibility (`workspace` vs `internal_note`).
- **Follow-up Tasks (`followups`)** with assignment, due-date filters (`overdue`/`upcoming`), and completion timestamps.
- **Structured Customer Feedback & NPS (`customer_feedback`)** with validated rating scales and currency-independent aggregate NPS.
- **CSV/XLSX Interaction Ingestion Loader** wired into the existing Phase 3 `POST /api/v1/ingestion/upload` pipeline (`dataset_type="interactions"`).
- **SQL-Backed Customer History** (`GET /api/v1/customers/{customer_id}/history`).
- **Lazy React UI** (`/interactions`, `/interactions/:interactionId`, and modular tabs on `CustomerProfilePage`).

Out of scope in Stage 3: support tickets, campaigns, outbound email/SMS/push delivery, automated sentiment NLP/LLM, customer anonymization endpoints, commerce DB loaders, and new infrastructure (Redis/Celery/Kafka/microservices).

## 2. Database Schema (`0009_phase8_interactions`)

### 2.1 `interactions`
- Tenant-scoped with composite FK `(customer_id, organization_id) -> customers(id, organization_id)` and optional `(source_system_id, organization_id) -> source_systems(id, organization_id)`.
- Allowlisted `interaction_type`: `call`, `email`, `meeting`, `website_activity`, `app_activity`, `sales_interaction`, `support_interaction`, `note`, `feedback`.
- Visibility: `workspace` (default) or `internal_note`.
- Direction: nullable `inbound`, `outbound`, `internal`.
- Partial unique index `uq_interactions_source_ext` on `(organization_id, source_system_id, source_record_id) WHERE source_system_id IS NOT NULL AND source_record_id IS NOT NULL` guarantees idempotent external imports.
- Indexes: `idx_interactions_org_cust_time`, `idx_interactions_org_type_time`, `idx_interactions_org_vis_time`, `idx_interactions_org_owner_time`.

### 2.2 `followups`
- Composite FKs to `customers` and optional `interactions` (same organization enforced by PostgreSQL).
- Status CHECK: `pending`, `in_progress`, `completed`, `cancelled`.
- Priority CHECK: `low`, `medium`, `high`, `urgent`.
- Invariant CHECK: `status <> 'completed' OR completed_at IS NOT NULL`.
- Indexes: `idx_followups_org_status_due`, `idx_followups_org_cust_due`, `idx_followups_org_assigned_status`.

### 2.3 `customer_feedback`
- Composite FKs to `customers`, optional `interactions`, and optional `source_systems`.
- Feedback types: `nps`, `csat`, `ces`, `survey`, `review`, `general`.
- Rating scales: `0-10`, `1-5`, `1-7`, `1-10`.
- NPS integrity CHECKs require `rating_scale = '0-10'` for `feedback_type = 'nps'` and restrict `nps_category` to `detractor` (0–6), `passive` (7–8), or `promoter` (9–10) when `score IS NOT NULL`.
- Partial unique indexes: `uq_feedback_interaction` (prevents duplicate feedback attached to one interaction) and `uq_feedback_source_ext`.

## 3. Service & API Boundaries

| Layer | Responsibility |
|---|---|
| `backend/app/models/experience.py` | SQLAlchemy 2.x ORM definitions with composite tenant FKs |
| `backend/app/schemas/experience.py` | Strict Pydantic v2 (`extra="forbid"`, UTC checks, NPS/scale validators) |
| `backend/app/services/interaction_service.py` | Canonical customer check, SQL push-down visibility filtering, PII-minimized audit events |
| `backend/app/services/followup_service.py` | Active-org member validation, lifecycle transitions, masked `interaction_id` for unauthorized `internal_note` links |
| `backend/app/services/feedback_service.py` | Scale validation, duplicate `interaction_id -> 409`, exact `% Promoters - % Detractors` NPS aggregation |
| `backend/app/services/customer_history_service.py` | Single SQL `UNION ALL` timeline across 8 sources with pre-count authorization push-down |
| `backend/app/services/ingestion/interaction_loader.py` | Chunk-transactional loader for `dataset_type='interactions'`, forced `visibility='workspace'`, atomic linked `customer_feedback` |
| `backend/app/api/v1/endpoints/experience.py` | FastAPI routers (`/interactions`, `/customers/{id}/interactions`, `/followups`, `/feedback`, `/feedback/nps`) |

# Phase 8 Stage 3 — Implementation Summary

- **Branch:** `main`
- **Accepted Baseline Commit:** `b138f60` (Phase 8 Stage 2 formally accepted)
- **Migration Head:** `0009_phase8_interactions` (additive, reversible)
- **Scope Status:** **Implementation complete — ready for review.** (Formal Stage 3 acceptance NOT claimed; Stage 4 NOT started.)

## 1. Delivered Components

### Database & Migrations
- `backend/alembic/versions/0009_phase8_interactions.py`:
  - Creates `interactions`, `followups`, and `customer_feedback` with composite tenant foreign keys, domain CHECK constraints, and NULL-safe partial unique indexes (`uq_interactions_source_ext`, `uq_feedback_interaction`, `uq_feedback_source_ext`).
  - Enables and forces Row-Level Security (`ENABLE` + `FORCE ROW LEVEL SECURITY`) on all 3 tables.
  - Grants `SELECT, INSERT, UPDATE` only (**no `DELETE`**) to `customer360_app`.
  - Syncs all 12 Stage 3 permissions into `roles.permissions_json` on `upgrade()` and removes them cleanly on `downgrade()`.
- `backend/app/models/experience.py` & `backend/app/models/__init__.py`: SQLAlchemy 2.x ORM definitions matching migration `0009`.

### RBAC & Security
- `backend/app/core/permissions.py`: added 12 permissions (`interactions:read/create/update/manage/read_internal`, `followups:read/create/update/manage`, `feedback:read/create/manage`). Only `OWNER` and `ADMIN` receive `interactions:read_internal` by default.
- Enforced visibility push-down (`visibility = 'workspace'`) inside SQL before `COUNT(*)`, search, and pagination; `404` on unauthorized detail/update; `403` on write escalation; follow-up `interaction_id` masking; PII-minimized audit logs.

### Backend Schemas, Services & APIs
- `backend/app/schemas/experience.py`: strict Pydantic v2 DTOs (`extra="forbid"`, UTC validation, integer NPS `0–10`, scales `0-10`/`1-5`/`1-7`/`1-10`).
- `backend/app/services/interaction_service.py`: CRUD, canonical customer checks, SQL visibility push-down, audit minimization.
- `backend/app/services/followup_service.py`: lifecycle transitions, active-org member validation, `overdue`/`upcoming` filters, `interaction_id` masking.
- `backend/app/services/feedback_service.py`: structured feedback persistence, duplicate `interaction_id -> 409`, currency-independent aggregate NPS (`insufficient_data` when `0` scored).
- `backend/app/services/customer_history_service.py`: single SQL `UNION ALL` timeline across 8 sources with pre-count authorization push-down, canonical merge traversal (`CANONICAL_CUSTOMER_CTE`), and feedback anchor deduplication.
- `backend/app/services/ingestion/interaction_loader.py` & `ingestion_service.py`: chunk-transactional DB loader for `dataset_type="interactions"` via existing `POST /api/v1/ingestion/upload`, forced `visibility='workspace'`, allowlisted type mapping (`web_event`, `app_event`, `nps`, etc.), and atomic linked `customer_feedback`.
- `backend/app/api/v1/endpoints/experience.py`, `customers.py`, and `router.py`: registered `/interactions`, `/customers/{id}/interactions`, `/followups`, `/feedback`, `/feedback/nps`, and upgraded `/customers/{id}/history`.

### Frontend (React 19 + TypeScript + Vite)
- `frontend/src/lib/permissions/permissions.ts`, `frontend/src/types/api.ts`, `frontend/src/lib/api/endpoints.ts`.
- `frontend/src/features/experience/`:
  - `experienceShared.ts` (constants, badges, Zod schemas, UTC conversion)
  - `ExperienceDialogs.tsx` (reusable interaction/note, follow-up, and feedback dialogs)
  - `InteractionsPage.tsx` (lazy `/interactions` route with Interactions, Follow-ups, and Feedback & NPS tabs; truthful empty NPS state)
  - `InteractionDetailPage.tsx` (lazy `/interactions/:interactionId` route with safe `404` and permission-gated editing)
  - `CustomerExperienceTabs.tsx` (filterable `History`, `Interactions`, `Notes`, `Follow-ups`, and `Feedback` tabs)
- Wired into `frontend/src/features/customers/CustomerProfilePage.tsx`, `frontend/src/app/router.tsx`, and `frontend/src/components/layout/AppShell.tsx`.

## 2. Explicit Out-of-Scope Items (Untouched)
- Support ticket management or ticket events.
- Campaign creation, audience snapshots, or execution.
- Outbound email/SMS/push delivery.
- Automated sentiment NLP/LLM pipelines.
- Customer anonymization endpoint.
- Commerce (`orders`/`transactions`) CSV/XLSX DB loaders.
- Scheduled jobs, Redis, Celery, Kafka, microservices, or new ML algorithms.

## 3. Related Documents
- [PHASE_8_INTERACTION_ARCHITECTURE.md](PHASE_8_INTERACTION_ARCHITECTURE.md)
- [PHASE_8_CUSTOMER_HISTORY_DESIGN.md](PHASE_8_CUSTOMER_HISTORY_DESIGN.md)
- [PHASE_8_INTERNAL_NOTE_SECURITY.md](PHASE_8_INTERNAL_NOTE_SECURITY.md)
- [PHASE_8_STAGE_3_VALIDATION_REPORT.md](PHASE_8_STAGE_3_VALIDATION_REPORT.md)

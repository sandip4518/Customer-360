# Phase 8 Stage 5 — Campaign Management RBAC Matrix

> **Status:** Implemented (awaiting formal engineering review — NOT yet accepted).  
> **Source of truth:** `backend/app/core/permissions.py` (synced into `roles.permissions_json` by migration `0011_phase8_campaigns`).

## 1. Five-Role Permission Matrix

| Permission | `OWNER` | `ADMIN` | `ANALYST` | `SUPPORT_AGENT` | `VIEWER` |
|---|:---:|:---:|:---:|:---:|:---:|
| `campaigns:read` | YES | YES | YES | YES | YES |
| `campaigns:create` | YES | YES | — | — | — |
| `campaigns:update` | YES | YES | — | — | — |
| `campaigns:manage` | YES | YES | — | — | — |
| `campaigns:activate` | YES | YES | — | — | — |
| `campaigns:manage_audience` | YES | YES | — | — | — |
| `campaigns:read_events` | YES | YES | YES | YES | — |
| `campaigns:import` | YES | YES | — | — | — |

## 2. Boundary Rationale

- **`OWNER` / `ADMIN`:** Full operational control over campaign definitions, lifecycle transitions, frozen audience snapshots, manual event appends, and CSV/XLSX `campaign_events` ingestion.
- **`ANALYST` & `SUPPORT_AGENT`:** Read campaigns, frozen audiences, engagement summaries, raw `campaign_events`, and `campaign_event` entries on the customer history timeline. Cannot create, modify, activate, archive, snapshot audiences, append events, or import CSV/XLSX batches (`403 Forbidden`).
- **`VIEWER`:** Read-only campaign metadata and frozen audience list (`campaigns:read` only). Cannot inspect raw `campaign_events`, engagement summaries (`/summary`), `/customers/{id}/campaign-events`, or `campaign_event` rows inside `/customers/{id}/history` (filtered in SQL before `COUNT(*)` and `LIMIT/OFFSET`).
- **Paired Ingestion Guard:** Uploading or retrying `dataset_type="campaign_events"` requires **both** `ingestion:upload` (or `ingestion:retry`) **and** `campaigns:import`. Read/cancel routes remain governed by `ingestion:read` / `ingestion:cancel`.
- **Cross-Tenant Isolation:** Forced PostgreSQL RLS (`organization_id = app.current_org_id`) plus explicit service tenant filters ensure cross-tenant requests return `404 Not Found` (never leaking record existence).
- **Frontend UI Parity:** Navigation link, action buttons, snapshot controls, events table, summary card, and `CustomerProfilePage` `Campaign Activity` tab all gate on exact permission constants — while backend enforcement remains authoritative.

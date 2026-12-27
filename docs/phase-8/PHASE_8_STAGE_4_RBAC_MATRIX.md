# Phase 8 Stage 4 — Support Ticket RBAC Matrix

## 1. Permission Catalog (`backend/app/core/permissions.py`)

| Permission Code | Purpose |
|---|---|
| `support_tickets:read` | List/view tickets, customer ticket tabs, and `support_ticket` history entries |
| `support_tickets:create` | Create manual support tickets (`POST /support-tickets`) |
| `support_tickets:update` | Edit metadata (`PATCH`) and operational transitions (`open`/`in_progress`/`pending`) |
| `support_tickets:assign` | Assign or unassign active org members (`POST /assign` or `assigned_to_user_id` on create) |
| `support_tickets:resolve` | Resolve (`POST /resolve`) and reopen resolved tickets (`POST /reopen`) |
| `support_tickets:close` | Close resolved tickets permanently (`POST /close`) |
| `support_tickets:read_events` | Read append-only lifecycle event log (`GET /{ticket_id}/events`) |
| `support_tickets:import` | Upload and retry `dataset_type="support_tickets"` batches (paired with `ingestion:upload` / `ingestion:retry`) |

## 2. Five-Role Default Matrix

| Permission | `OWNER` | `ADMIN` | `SUPPORT_AGENT` | `ANALYST` | `VIEWER` |
|---|---:|---:|---:|---:|---:|
| `support_tickets:read` | Yes | Yes | Yes | Yes | Yes |
| `support_tickets:create` | Yes | Yes | Yes | No | No |
| `support_tickets:update` | Yes | Yes | Yes | No | No |
| `support_tickets:assign` | Yes | Yes | Yes | No | No |
| `support_tickets:resolve` | Yes | Yes | Yes | No | No |
| `support_tickets:close` | Yes | Yes | Yes | No | No |
| `support_tickets:read_events` | Yes | Yes | Yes | Yes | No |
| `support_tickets:import` | Yes | Yes | No | No | No |

## 3. Enforcement Boundaries

- All permissions are enforced server-side inside `support_ticket_service.py` and `ingestion_service.py` (never frontend-only).
- Migration `0010_phase8_support_tickets` syncs these permissions into `roles.permissions_json` on `upgrade()` and removes them on `downgrade()`.
- Cross-tenant ticket IDs always return `404 Not Found`; unauthorized actions inside the active organization return `403 Forbidden`.
- Assigning a user without an active membership in the caller's organization returns `422 Validation Error`.
- `SUPPORT_AGENT` cannot import ticket CSV/XLSX files (`403`), and `VIEWER` cannot read append-only event logs (`403`) or mutate tickets (`403`).
- `customer_history_service` applies `support_tickets:read` inside the SQL query before `COUNT(*)` and pagination.

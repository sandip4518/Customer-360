# Phase 8 Stage 4 — Support Ticket Design

## 1. Purpose and Scope

Stage 4 delivers operational Support Ticket Management within the existing Customer 360 modular monolith:

- Tenant-scoped `support_tickets` table with sequential org-scoped `ticket_number` (`SUP-000001`, ...).
- Append-only `support_ticket_events` table recording lifecycle history permanently (`SELECT, INSERT` only for `customer360_app`).
- Additive nullable `support_ticket_id` composite FK on existing `interactions` (zero duplicate interaction table).
- Controlled state machine, optimistic concurrency (`version` + `expected_version`), canonical customer association, active org-member assignment.
- Reuse of the Stage 3 SQL-backed customer history timeline (`support_ticket` event branch).
- Secure CSV/XLSX ingestion via `dataset_type="support_tickets"`.
- Lazy React UI (`/support-tickets`, `/support-tickets/:ticketId`, `CustomerSupportTicketsTab`, and interaction ticket linking).

## 2. Customer Association Decision

`support_tickets.customer_id` is **`NOT NULL`** with composite FK `(customer_id, organization_id) -> customers(id, organization_id) ON DELETE RESTRICT`. This matches `interactions`, `followups`, `customer_feedback`, and the existing `data-engine` `support_tickets` schema contract (`external_customer_id` required), ensuring every operational ticket belongs cleanly to a canonical customer profile in the same organization.

## 3. Ticket Numbering & Concurrency

- `ticket_number` (`SUP-000001`, `SUP-000002`, ...) is allocated per organization inside the caller's transaction using `pg_advisory_xact_lock(hashtext('c360_ticket_num:' || org_id))` and backed by `UNIQUE (organization_id, ticket_number)`.
- Every state-changing operation acquires a row lock (`SELECT ... FOR UPDATE`), validates optional `expected_version` (`409 VERSION_CONFLICT`), increments `version`, and commits ticket mutations, `support_ticket_events`, and PII-minimized `audit_logs` atomically.

## 4. Controlled Lifecycle & Status Transitions

| Current Status | Allowed Targets | Endpoint |
|---|---|---|
| `open` | `in_progress`, `pending` | `POST /support-tickets/{id}/status` |
| `in_progress` | `open`, `pending` | `POST /support-tickets/{id}/status` |
| `pending` | `open`, `in_progress` | `POST /support-tickets/{id}/status` |
| `open`, `in_progress`, `pending` | `resolved` | `POST /support-tickets/{id}/resolve` (requires `resolution_summary`) |
| `resolved` | `open` (reopen) | `POST /support-tickets/{id}/reopen` (requires `reason`; clears `resolved_at`/`resolution_summary`) |
| `resolved` | `closed` | `POST /support-tickets/{id}/close` (terminal state; stamps `closed_at`) |
| `closed` | *(none — terminal)* | Rejects edits/reopen/assign with `409 TICKET_CLOSED` or `409 INVALID_STATUS_TRANSITION` |

Generic `PATCH /support-tickets/{id}` enforces `extra="forbid"` and **never** accepts `status`, `assigned_to_user_id`, or `organization_id`.

## 5. Controlled Enums

- **Priority:** `low`, `medium`, `high`, `urgent`.
- **Category:** `general`, `billing`, `technical`, `account`, `onboarding`, `product`, `order`, `feedback`, `other`.
- **Status:** `open`, `in_progress`, `pending`, `resolved`, `closed`.
- **Event types (`support_ticket_events`):** `created`, `imported`, `status_changed`, `priority_changed`, `category_changed`, `assigned`, `unassigned`, `updated`, `resolved`, `reopened`, `closed`.

## 6. Interactions & Customer History Integration

- Existing `interactions` gains nullable `support_ticket_id` with composite FK `(support_ticket_id, organization_id) -> support_tickets(id, organization_id)` and partial index `idx_interactions_org_ticket_time`.
- `interaction_service` verifies the linked ticket belongs to the active organization (`404` otherwise) **and** resolves to the same canonical customer (`422` otherwise).
- `customer_history_service` adds a `support_ticket` branch (`occurred_at = opened_at`, `summary = "Ticket <num>: <subject> (<status>)"`, gated on `support_tickets:read` inside PostgreSQL before `COUNT(*)` and `LIMIT/OFFSET`). Linked interactions remain separate `interaction` events so neither record duplicates the other.

## 7. Security & Privacy Controls

- `ENABLE` + `FORCE ROW LEVEL SECURITY` on `support_tickets` and `support_ticket_events`.
- Least-privilege `customer360_app` grants: `SELECT, INSERT, UPDATE` on `support_tickets` (no `DELETE`); `SELECT, INSERT` ONLY on `support_ticket_events` (no `UPDATE`, no `DELETE`).
- Audit logs and ticket events omit raw ticket descriptions and free-text PII.
- No DPDP Act compliance claim is made.

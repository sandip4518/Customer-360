# Phase 8 Stage 5 — Campaign Management Design

> **Status:** Implemented (awaiting formal engineering review — NOT yet accepted).  
> **Migration:** `0011_phase8_campaigns` (revises `0010_phase8_support_tickets`).  
> **Scope Boundary:** Operational campaign definitions, versioned frozen audience snapshots, and append-only engagement event tracking. Customer 360 **does not** send outbound emails, SMS, or push notifications, does not run schedulers or automated journeys, does not integrate external ad connectors, and does not infer revenue attribution windows or ROI.

## 1. Architecture & Data Model

Stage 5 introduces three tenant-scoped tables under PostgreSQL 17 with `ENABLE` + `FORCE ROW LEVEL SECURITY` and composite `(..., organization_id)` foreign keys:

| Table | Purpose | Runtime Role Grants (`customer360_app`) |
|---|---|---|
| `campaigns` | Operational campaign definitions, metadata dates, lifecycle timestamps, optimistic `version`, and audience snapshot summary counters | `SELECT, INSERT, UPDATE` (no `DELETE`) |
| `campaign_audience_members` | Immutable versioned audience snapshots linked to canonical customers (`segment_snapshot` or `static_list`) | `SELECT, INSERT, UPDATE` (no `DELETE`) |
| `campaign_events` | Append-only customer campaign engagement event log (`manual_api` or `ingestion_upload`) | `SELECT, INSERT` ONLY (no `UPDATE`, no `DELETE`) |

### `campaigns` Key Design Decisions
- Sequential per-organization `campaign_code` (`CMP-000001`) allocated inside the caller's transaction via `pg_advisory_xact_lock(hashtext('c360_campaign_code:' || organization_id))`.
- Controlled enums enforced via both Pydantic v2 `Literal` types and PostgreSQL `CHECK` constraints:
  - `campaign_type`: `email`, `sms`, `push`, `in_app`, `web`, `direct_mail`, `multi_channel`, `other`
  - `objective`: `acquisition`, `activation`, `retention`, `win_back`, `cross_sell`, `upsell`, `feedback`, `announcement`, `other`
  - `status`: `draft`, `active`, `paused`, `completed`, `archived`
- `start_at` and `end_at` are **informational metadata only** (`end_at >= start_at` CHECK). No background scheduler transitions campaign statuses automatically.
- `source_system_id` and `source_record_id` must be supplied together or both omitted; partial unique index `uq_campaigns_source_ext` prevents duplicate external campaign mappings per org+source.
- `metadata_json` is non-null JSONB with `jsonb_typeof(metadata_json) = 'object'`.

## 2. Controlled Lifecycle State Machine

Generic `PATCH /api/v1/campaigns/{campaign_id}` strictly forbids `status`, `campaign_code`, and `organization_id` (`extra="forbid"` → `422`). All status transitions run through dedicated endpoints with row-level locks (`SELECT ... FOR UPDATE`) and optional `expected_version` optimistic concurrency checks (`409 VERSION_CONFLICT`):

| Action Endpoint | Allowed From | Target Status | Permission |
|---|---|---|---|
| `POST /{id}/activate` | `draft` | `active` | `campaigns:activate` |
| `POST /{id}/pause` | `active` | `paused` | `campaigns:activate` |
| `POST /{id}/resume` | `paused` | `active` | `campaigns:activate` |
| `POST /{id}/complete` | `active`, `paused` | `completed` | `campaigns:manage` |
| `POST /{id}/archive` | `draft`, `completed` | `archived` | `campaigns:manage` |

- `completed` blocks metadata updates (`409 CAMPAIGN_COMPLETED`) and audience snapshot changes (`409 CAMPAIGN_COMPLETED`).
- `archived` is terminal (`409 CAMPAIGN_ARCHIVED`) and blocks transitions, edits, snapshots, and new events.
- Lifecycle transitions record PII-minimized entries in `audit_logs` (`campaign.created`, `campaign.updated`, `campaign.activated`, `campaign.paused`, `campaign.resumed`, `campaign.completed`, `campaign.archived`, `campaign.audience_snapshotted`, `campaign_event.recorded`).

## 3. Engagement Summary Semantics

`GET /api/v1/campaigns/{campaign_id}/summary` returns transparent, canonical-deduplicated counts directly from `campaign_events`:

- `availability`: `"insufficient_data"` when `total_events == 0`, else `"available"`.
- `total_events`: total rows in `campaign_events` for the campaign.
- `distinct_customers`: distinct canonical customers (`CANONICAL_CUSTOMER_CTE`, excluding `NULL` and unresolved merged stubs).
- `unresolved_customer_events`: count of events with `customer_id IS NULL` or pointing to an unresolved merge chain.
- `breakdown`: all 7 event types (`sent`, `delivered`, `opened`, `clicked`, `bounced`, `unsubscribed`, `converted`), each reporting both `event_count` and `unique_customer_count`.
- Explicit `disclaimer` stating no delivery guarantees, revenue attribution, attribution windows, or ROI are inferred.
- Customer-level `campaign_event` is integrated as the 10th source in `GET /api/v1/customers/{customer_id}/history` (gated in SQL on both `campaigns:read` and `campaigns:read_events` prior to `COUNT(*)` and `LIMIT/OFFSET`).

## 4. API Surface Summary

| Method | Path | Purpose | Permission |
|---|---|---|---|
| `POST` | `/api/v1/campaigns` | Create draft campaign | `campaigns:create` |
| `GET` | `/api/v1/campaigns` | Paginated campaigns list & filters | `campaigns:read` |
| `GET` | `/api/v1/campaigns/{campaign_id}` | Single campaign detail | `campaigns:read` |
| `PATCH` | `/api/v1/campaigns/{campaign_id}` | Metadata-only update (`expected_version`) | `campaigns:update` |
| `POST` | `/api/v1/campaigns/{campaign_id}/activate` | `draft -> active` | `campaigns:activate` |
| `POST` | `/api/v1/campaigns/{campaign_id}/pause` | `active -> paused` | `campaigns:activate` |
| `POST` | `/api/v1/campaigns/{campaign_id}/resume` | `paused -> active` | `campaigns:activate` |
| `POST` | `/api/v1/campaigns/{campaign_id}/complete` | `active/paused -> completed` | `campaigns:manage` |
| `POST` | `/api/v1/campaigns/{campaign_id}/archive` | `draft/completed -> archived` | `campaigns:manage` |
| `GET` | `/api/v1/campaigns/{campaign_id}/audience` | Current or historical `snapshot_version` members | `campaigns:read` |
| `POST` | `/api/v1/campaigns/{campaign_id}/audience/snapshot` | Freeze immutable audience snapshot | `campaigns:manage_audience` |
| `GET` | `/api/v1/campaigns/{campaign_id}/events` | Paginated append-only events | `campaigns:read` + `campaigns:read_events` |
| `POST` | `/api/v1/campaigns/{campaign_id}/events` | Append manual engagement event | `campaigns:create` |
| `GET` | `/api/v1/campaigns/{campaign_id}/summary` | Canonical-deduplicated event counts | `campaigns:read` + `campaigns:read_events` |
| `GET` | `/api/v1/customers/{customer_id}/campaign-events` | Customer-scoped campaign events | `customers:read` + `campaigns:read` + `campaigns:read_events` |

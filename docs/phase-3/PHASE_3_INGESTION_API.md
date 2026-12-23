# Phase 3 Ingestion & Source-Systems API Reference

**Prefix:** `/api/v1`  
**Tenant Context:** Derived exclusively from verified JWT `org_id` claim + active membership check (`get_active_org_principal`).  
**Error Envelope:** `{ "error": { "code", "message", "details", "request_id" } }`

---

## 1. Source Systems (`/api/v1/source-systems`)

| Method | Path | Required Permission | Summary | Status Codes |
|---|---|---|---|---|
| `POST` | `/source-systems` | `source_systems:create` | Register source system (`system_key` unique per org) | `201`, `401`, `403`, `409`, `422` |
| `GET` | `/source-systems` | `source_systems:read` | List org source systems (optional `?is_active=true\|false`) | `200`, `401`, `403` |
| `GET` | `/source-systems/{id}` | `source_systems:read` | Get source system detail | `200`, `401`, `403`, `404` |
| `PATCH` | `/source-systems/{id}` | `source_systems:update` | Update name, type, or active status | `200`, `401`, `403`, `404`, `422` |
| `DELETE` | `/source-systems/{id}` | `source_systems:deactivate` | **Deactivates** source system (preserves historical ingestion lineage) | `200`, `401`, `403`, `404` |

## 2. Data Ingestion (`/api/v1/ingestion`)

| Method | Path | Required Permission | Summary | Status Codes |
|---|---|---|---|---|
| `POST` | `/ingestion/upload` | `ingestion:upload` | Upload `.csv`/`.xlsx` (`multipart/form-data`: `file`, `source_system_id`, `dataset_type`, optional `worksheet_name`, `column_mapping_json`, header `Idempotency-Key`) | `201`, `400`, `401`, `403`, `404`, `409`, `413`, `415`, `422` |
| `GET` | `/ingestion/batches` | `ingestion:read` | Paginated batch list (`status?`, `source_system_id?`, `page`, `page_size`) | `200`, `401`, `403` |
| `GET` | `/ingestion/batches/{batch_id}` | `ingestion:read` | Batch detail & reconciled counters (excludes internal `storage_key`) | `200`, `401`, `403`, `404` |
| `POST` | `/ingestion/batches/{batch_id}/retry` | `ingestion:retry` | Safely retry `failed` or `completed_with_errors` batch without duplicating loaded rows | `200`, `401`, `403`, `404`, `409` |
| `POST` | `/ingestion/batches/{batch_id}/cancel` | `ingestion:cancel` | Cancel non-terminal batch | `200`, `401`, `403`, `404`, `409` |
| `GET` | `/ingestion/batches/{batch_id}/validation-summary` | `ingestion:read` | Factual unweighted validation & data-quality summary | `200`, `401`, `403`, `404` |
| `GET` | `/ingestion/batches/{batch_id}/errors` | `ingestion:errors:read` | Paginated `failed` and `duplicate` row errors (`errors` multi-error array) | `200`, `401`, `403`, `404` |
| `GET` | `/ingestion/batches/{batch_id}/records` | `ingestion:read` | Paginated staging records with `normalized_payload` (optional `?validation_status=`) | `200`, `401`, `403`, `404` |

## 3. Role Access Summary

| Role | Source Systems | Upload / Retry / Cancel | Read Batches & Summary | Read Errors |
|---|---|---|---|---|
| `OWNER` | Full | YES | YES | YES |
| `ADMIN` | Full | YES | YES | YES |
| `ANALYST` | Read | NO (`403`) | YES | YES |
| `SUPPORT_AGENT` | NO (`403`) | NO (`403`) | NO (`403`) | NO (`403`) |
| `VIEWER` | Read | NO (`403`) | YES | NO (`403`) |

*(Note: Phase 0 `API_SPECIFICATION.md` drafted `/sources` and `/imports/...`; Phase 3 implements `/source-systems` and `/ingestion/...` per the approved Phase 3 contract.)*

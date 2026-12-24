# Phase 4 API Reference — Customers, Identity Reviews & Merges

**Prefix:** `/api/v1`  
**Tenant Context:** Strictly derived from verified JWT `claims.org_id` + active membership (`get_active_org_principal`).  
**Error Envelope:** `{ "error": { "code", "message", "details", "request_id" } }`

---

## 1. Customers (`/api/v1/customers`)

| Method | Path | Permission | Summary | Status Codes |
|---|---|---|---|---|
| `GET` | `/customers` | `customers:read` | Paginated unified customers (`status?`, `include_merged`, `sort_by`, `sort_order`, `page`, `page_size`) | `200`, `401`, `403`, `422` |
| `GET` | `/customers/search` | `customers:search` | Parameterized search (`q?`, `full_name?`, `email?`, `phone?`, `external_id?`, `source_system_id?`, `status?`, `created_from?`, `created_to?`, `include_merged`, sort, pagination) | `200`, `401`, `403`, `422` |
| `POST` | `/customers` | `customers:create` | Manually create unified customer profile | `201`, `401`, `403`, `422` |
| `GET` | `/customers/{customer_id}` | `customers:read` | Unified profile (existing tables only: customer, identifiers, sources, orders, transactions, provenance, reviews, merges, data_quality) | `200`, `401`, `403`, `404` |
| `PATCH` | `/customers/{customer_id}` | `customers:update` | Update canonical attributes (blocks `merged`/`anonymized`) | `200`, `401`, `403`, `404`, `409`, `422` |
| `GET` | `/customers/{customer_id}/identifiers` | `customers:read` | Paginated linked identifiers with verification provenance | `200`, `401`, `403`, `404` |
| `GET` | `/customers/{customer_id}/history` | `customers:read` | Paginated chronological provenance & activity history | `200`, `401`, `403`, `404` |
| `GET` | `/customers/{customer_id}/sources` | `customers:read` | Distinct source systems linked to this customer | `200`, `401`, `403`, `404` |
| `POST` | `/customers/{customer_id}/merge` | `customers:merge` | Non-destructive reversible merge of `merged_customer_id` into `customer_id` | `201`, `401`, `403`, `404`, `409`, `422` |
| `GET` | `/customers/{customer_id}/merge-history` | `customers:read` | Merge & reversal history involving this customer | `200`, `401`, `403`, `404` |

*(Note: `/customers/search` is registered **before** `/customers/{customer_id}` so FastAPI resolves the literal route cleanly.)*

## 2. Identity Reviews (`/api/v1/identity-reviews`)

| Method | Path | Permission | Summary | Status Codes |
|---|---|---|---|---|
| `GET` | `/identity-reviews` | `identity_reviews:read` | Paginated review queue (`status?`, `priority?`, `review_type?`, `page`, `page_size`) | `200`, `401`, `403` |
| `GET` | `/identity-reviews/{review_id}` | `identity_reviews:read` | Review detail + candidate customer identifier comparison | `200`, `401`, `403`, `404` |
| `POST` | `/identity-reviews/{review_id}/approve` | `identity_reviews:approve` (+ `customers:merge` for 2-customer merge) | Approve proposed match (merges existing pair or links incoming staging record) | `200`, `401`, `403`, `404`, `409`, `422` |
| `POST` | `/identity-reviews/{review_id}/reject` | `identity_reviews:reject` | Reject proposed match (optionally creates distinct customer for staging record) | `200`, `401`, `403`, `404`, `409`, `422` |
| `POST` | `/identity-reviews/{review_id}/request-information` | `identity_reviews:approve` or `identity_reviews:reject` | Transition case to `needs_more_information` | `200`, `401`, `403`, `404`, `409`, `422` |

## 3. Customer Merges (`/api/v1/customer-merges`)

| Method | Path | Permission | Summary | Status Codes |
|---|---|---|---|---|
| `POST` | `/customer-merges/{merge_id}/reverse` | `customers:merge_reverse` | Safely & selectively reverse a merge (rejects ambiguous post-merge mutations) | `200`, `401`, `403`, `404`, `409`, `422` |

# Phase 5 API Integration

**Client:** `frontend/src/lib/api/client.ts`  
**Endpoint Modules:** `frontend/src/lib/api/endpoints.ts`  
**Base URL:** `VITE_API_BASE_URL` (defaults to `http://localhost:8000/api/v1`)

---

## 1. Live Backend Endpoint Mapping

| Feature | Endpoints Consumed |
|---|---|
| **Auth** | `POST /auth/login`, `POST /auth/register`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me` |
| **Organizations** | `GET /organizations`, `GET /organizations/{id}`, `PATCH /organizations/{id}`, `GET /organizations/{id}/members`, `GET /organizations/{id}/audit-logs` |
| **Customers** | `GET /customers`, `GET /customers/search`, `POST /customers`, `GET /customers/{id}`, `PATCH /customers/{id}`, `GET /customers/{id}/identifiers`, `GET /customers/{id}/history`, `GET /customers/{id}/sources`, `GET /customers/{id}/merge-history` |
| **Identity Reviews** | `GET /identity-reviews`, `GET /identity-reviews/{id}`, `POST /identity-reviews/{id}/approve`, `POST /identity-reviews/{id}/reject`, `POST /identity-reviews/{id}/request-information` |
| **Customer Merges** | `POST /customers/{id}/merge`, `POST /customer-merges/{id}/reverse` |
| **Data Integration** | `GET /source-systems`, `POST /source-systems`, `DELETE /source-systems/{id}`, `GET /ingestion/batches`, `GET /ingestion/batches/{id}/validation-summary`, `GET /ingestion/batches/{id}/errors`, `POST /ingestion/upload`, `POST /ingestion/batches/{id}/retry`, `POST /ingestion/batches/{id}/cancel` |

---

## 2. Documented Backend Contract Gaps (Zero Out-of-Scope Backend Edits)

1. **No global `/customer-merges` list endpoint:** `/merge-history` queries `GET /customers/{id}/merge-history` for a selected customer rather than fabricating a global endpoint.
2. **No `/auth/switch-organization` endpoint:** Org switching prompts password confirmation and calls `POST /auth/login` with `organization_slug`, then clears the TanStack Query cache.
3. **CORS `allow_headers` excludes `Idempotency-Key`:** Browser uploads omit that header and rely on backend SHA-256 file checksum deduplication.
4. **No analytics/ML endpoints:** Overview displays operational counts only (customers, pending reviews, ingestion batches) and labels analytics/ML as Phase 6–7.

---

## 3. Resilience & Error Handling

- Request timeouts (`20 s` JSON, `60 s` file uploads) via `AbortController`.
- Canonical FastAPI `{ error: { code, message, details, request_id } }` parsed into typed `ApiError`.
- Never auto-retries mutations (`retry: false`) so merges, reversals, approvals, and uploads cannot double-submit.
- Special handling for `409 REVERSAL_AMBIGUOUS` displaying clear non-destructive feedback.

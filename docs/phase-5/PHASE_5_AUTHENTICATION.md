# Phase 5 Authentication, Token Security & Permissions

**Module:** `frontend/src/lib/auth/AuthContext.tsx` + `frontend/src/lib/api/client.ts` + `frontend/src/lib/permissions/permissions.ts`

---

## 1. Token Storage Policy & Honest Trade-Off

Because the existing FastAPI backend returns JSON `{ access_token, refresh_token }` (not HttpOnly cookies), the frontend follows the least-exposure client storage model compatible with the live contract:

| Token | Storage | Lifetime / Hygiene |
|---|---|---|
| `access_token` (JWT, 15 min) | **JS memory only** | Never written to `localStorage`, `sessionStorage`, URLs, or logs |
| `refresh_token` (opaque CSPRNG) | **`sessionStorage`** | Cleared on tab close, logout, or failed refresh |

> **Security Disclosure:** `sessionStorage` reduces cross-tab persistence compared to `localStorage` but remains accessible to JavaScript in the same origin if an XSS vulnerability occurs. Production SaaS deployments should migrate refresh tokens to `HttpOnly; Secure; SameSite=Lax` cookies (requires a backend auth update in Phase 9/10).

---

## 2. Single-Flight Refresh Mutex

Backend refresh tokens rotate on every use and revoke the entire token family if a rotated token is reused. To prevent parallel `401` responses from triggering duplicate refresh calls:
1. All concurrent `401` callers await a single shared `refreshInFlight` promise.
2. Only **one** `POST /api/v1/auth/refresh` request executes.
3. On success, tokens update atomically and every paused request retries once with the new Bearer JWT.
4. On failure, tokens clear, TanStack Query cache wipes, and the user redirects to `/login` with a session-expired alert (zero infinite retry loops).

---

## 3. Organization Switching & Permission-Aware UI

- Switching organizations re-authenticates via `POST /api/v1/auth/login` with `organization_slug`, clears the entire TanStack Query cache, and reloads roles/permissions from the new server-issued context.
- Navigation links, route guards (`ProtectedRoute`), and action buttons (Create, Edit, Merge, Reverse, Approve, Reject, Upload, Retry, Cancel, Register/Deactivate Source) check exact backend permission strings (`org:read`, `customers:read`, `customers:merge`, etc.).
- **Authoritative Security Boundary:** Frontend permission checks are UX affordances only; FastAPI RBAC and PostgreSQL forced RLS remain the sole enforcement authority.

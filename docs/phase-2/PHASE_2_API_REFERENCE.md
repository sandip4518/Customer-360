# Phase 2 API Reference

**Prefix:** `/api/v1` (except root `/health/live` and `/health/ready`)  
**Error Envelope:** `{ "error": { "code", "message", "details", "request_id" } }`  
**Auth Header:** `Authorization: Bearer <access_jwt>`

---

## 1. Authentication (`/api/v1/auth`)

| Method | Path | Auth | Summary | Status Codes |
|---|---|---|---|---|
| `POST` | `/auth/register` | Public | Atomically create organization, user, `OWNER` membership, tokens, and audit events (`extra="forbid"` blocks role injection) | `201`, `409`, `422` |
| `POST` | `/auth/login` | Public | Verify Argon2id credentials (optional `organization_slug`), return access JWT + refresh token | `200`, `401`, `403`, `422` |
| `POST` | `/auth/refresh` | Refresh token body | Row-locked rotation; detects reuse and revokes token family | `200`, `401`, `422` |
| `POST` | `/auth/logout` | Bearer JWT + refresh token | Revoke refresh-token family for authenticated user | `204`, `401`, `422` |
| `GET` | `/auth/me` | Bearer JWT | Return current user profile, memberships, and active org context | `200`, `401` |

## 2. Organizations (`/api/v1/organizations`)

| Method | Path | Required Permission | Summary | Status Codes |
|---|---|---|---|---|
| `GET` | `/organizations` | Authenticated | List organizations where caller has active membership | `200`, `401` |
| `GET` | `/organizations/{organization_id}` | `org:read` | Fetch organization details | `200`, `401`, `403`, `404` |
| `PATCH` | `/organizations/{organization_id}` | `org:update` | Update allowed org settings (name, currency, timezone, churn/retention days) | `200`, `401`, `403`, `422` |
| `POST` | `/organizations/{organization_id}/transfer-ownership` | `org:transfer_ownership` (`OWNER` only) | Atomically swap `OWNER` → target active member and demote previous `OWNER` → `ADMIN` | `200`, `401`, `403`, `404`, `409` |
| `GET` | `/organizations/{organization_id}/permissions` | Active membership | Return caller's effective roles/permissions (and full role matrix if `roles:read`) | `200`, `401`, `403` |
| `GET` | `/organizations/{organization_id}/audit-logs` | `audit:read` | List recent organization audit logs (read-only, redacted) | `200`, `401`, `403` |

## 3. Memberships & Invitations

| Method | Path | Required Permission | Summary | Status Codes |
|---|---|---|---|---|
| `GET` | `/organizations/{organization_id}/members` | `members:read` | List active/invited/suspended org members & roles | `200`, `401`, `403` |
| `POST` | `/organizations/{organization_id}/invitations` | `members:invite` (`OWNER` for `OWNER`/`ADMIN`) | Create hashed, expiring invitation (raw token returned only when dev flag enabled) | `201`, `401`, `403`, `409`, `422` |
| `POST` | `/organizations/{organization_id}/invitations/{invitation_id}/revoke` | `members:invite` | Revoke pending invitation | `200`, `401`, `403`, `404`, `409` |
| `PATCH` | `/organizations/{organization_id}/members/{membership_id}/role` | `members:update_role` (`OWNER` for privileged; protects last `OWNER`) | Change member role | `200`, `401`, `403`, `404`, `409` |
| `DELETE` | `/organizations/{organization_id}/members/{membership_id}` | `members:remove` (`OWNER` for privileged; protects last `OWNER`) | Remove member from organization | `204`, `401`, `403`, `404`, `409` |
| `POST` | `/invitations/accept` | Public (new email) or matching Bearer JWT (existing account) | Accept pending invitation atomically inside target org RLS context | `200`, `401`, `403`, `404`, `409`, `422` |
| `POST` | `/invitations/reject` | Public or optional Bearer JWT | Reject pending invitation | `200`, `404`, `409`, `422` |

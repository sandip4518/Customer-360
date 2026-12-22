# Phase 2 Security Design & Diagrams

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-22  
**Status:** Implemented & verified against PostgreSQL 17 with forced RLS (`customer360_app`)

---

## 1. Security Pillars (Distinct Concerns)

| Concern | Question Answered | Phase 2 Mechanism |
|---|---|---|
| **Authentication (AuthN)** | *Who is the caller?* | Argon2id password check → short-lived JWT access token (`15 min`, explicit `HS256` allowlist, `iss`/`aud`/`exp`) + hashed revocable CSPRNG refresh tokens |
| **Authorization (AuthZ)** | *What may they do?* | Centralized `app/core/permissions.py` + `app/services/authorization.py` mapping 5 roles (`OWNER`, `ADMIN`, `ANALYST`, `SUPPORT_AGENT`, `VIEWER`) to explicit permissions |
| **Tenant Isolation** | *Which organization's data?* | Server-verified active `organization_memberships`, composite tenant FKs `(id, organization_id)`, and **forced PostgreSQL RLS** on 15 tenant tables using transaction-local `set_config(..., true)` |

---

## 2. Role & Permission Matrix

| Permission | `OWNER` | `ADMIN` | `ANALYST` | `SUPPORT_AGENT` | `VIEWER` |
|---|---|---|---|---|---|
| `org:read` | YES | YES | YES | YES | YES |
| `org:update` | YES | YES | NO | NO | NO |
| `org:transfer_ownership` | YES | NO | NO | NO | NO |
| `members:read` | YES | YES | NO | NO | NO |
| `members:invite` *(OWNER/ADMIN roles are OWNER-exclusive)* | YES | YES* | NO | NO | NO |
| `members:remove` *(OWNER/ADMIN targets are OWNER-exclusive)* | YES | YES* | NO | NO | NO |
| `members:update_role` *(OWNER/ADMIN targets are OWNER-exclusive)* | YES | YES* | NO | NO | NO |
| `roles:read` | YES | YES | YES | YES | NO |
| `audit:read` | YES | YES | NO | NO | NO |
| `analytics:read` *(foundation only)* | YES | YES | YES | NO | NO |
| `support:read` *(foundation only)* | YES | YES | NO | YES | NO |

---

## 3. Password & Token Security

- **Passwords:** Hashed exclusively with **Argon2id** (`argon2-cffi 25.1.0`). Verified in constant time; transparent rehash check via `check_needs_rehash`. Policy: 8–128 chars, >= 1 uppercase, >= 1 lowercase, >= 1 digit. Never returned in responses or logged.
- **Access Tokens (JWT):** `PyJWT 2.15.1` signed with env-configured `JWT_SECRET_KEY` (>= 32 bytes), explicit algorithm allowlist (`HS256`/`HS384`/`HS512`), validated `iss`, `aud`, `exp`, `iat`, `jti`, `sub`, `type="access"`. Zero PII/passwords in payload.
- **Refresh Tokens:** 32-byte CSPRNG opaque tokens stored solely as SHA-256 hex digest in `refresh_tokens`. Rotated atomically with `SELECT ... FOR UPDATE` row locking; reuse of a rotated/revoked token revokes the entire `token_family_id` and records `auth.refresh_token_reuse_detected`.
- **Invitation Tokens:** 32-byte CSPRNG opaque tokens stored solely as SHA-256 digest with expiry (`72 h`), partial unique index preventing duplicate pending invites per `(organization_id, email)`, and revocation support. Raw token is exposed on creation **only** when `EXPOSE_INVITATION_TOKEN_FOR_DEV=true` (forbidden in `staging`/`production`). Production email delivery is deferred.

---

## 4. PostgreSQL RLS & Runtime DB Role Design

- **Role Separation:**
  - Migration/admin role (`MIGRATION_DATABASE_URL`, `customer360_dev`): owns tables, runs Alembic DDL.
  - Runtime role (`DATABASE_URL`, `customer360_app`): `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS`.
- **Forced RLS (15 tables):**
  - Strict tenant policies (`USING` + `WITH CHECK` on `app.current_org_id`): `organization_invitations`, `source_systems`, `ingestion_batches`, `ingestion_records`, `customers`, `customer_identifiers`, `identity_match_reviews`, `customer_merge_history`, `orders`, `order_items`, `transactions`.
  - User-discoverable tenant tables (`SELECT` on `app.current_org_id` OR `app.current_user_id`; writes strictly on `app.current_org_id`): `organization_memberships`, `user_roles`.
  - Root `organizations` table: one-way `EXISTS` membership lookup for `SELECT` (zero recursion); writes strictly on `id = app.current_org_id`.
  - `audit_logs`: Runtime role granted `SELECT, INSERT` ONLY (no `UPDATE`/`DELETE`/`TRUNCATE`). `record_audit_event()` uses Core `INSERT` without `RETURNING` so global pre-org (`organization_id IS NULL`) events remain write-only and unreadable to tenants.
- **Pool Safety:** `set_config(..., true)` (transaction-local) resets automatically at `COMMIT`/`ROLLBACK`. Verified via a `pool_size=1, max_overflow=0` reuse test.
- **Invitation Resolution:** Narrow `SECURITY DEFINER` function `resolve_invitation_by_token_hash(CHAR(64))` (`SET search_path = pg_catalog, public`) resolves only the exact matching 256-bit hash before binding `app.current_org_id`.

---

## 5. Architecture Diagrams

### 1. Registration Workflow

```mermaid
sequenceDiagram
    actor User
    participant API as FastAPI /api/v1/auth/register
    participant SVC as Auth Service
    participant DB as PostgreSQL (RLS)

    User->>API: POST /auth/register (email, password, org_name, org_slug)
    API->>SVC: Validate RegisterRequest (no role field allowed)
    SVC->>SVC: Generate org_id, user_id, Argon2id hash
    SVC->>DB: set_security_context(user_id, org_id)
    SVC->>DB: INSERT organizations, users, membership, user_roles(OWNER)
    SVC->>DB: INSERT refresh_tokens (SHA-256 hash), audit_logs
    alt Duplicate email or slug
        DB-->>SVC: IntegrityError
        SVC->>DB: ROLLBACK entire transaction
        SVC-->>API: 409 Conflict
    else Success
        SVC->>DB: COMMIT
        SVC-->>API: 201 AuthResponse (access JWT + refresh token + OWNER)
    end
```

### 2. Login and Refresh-Token Lifecycle

```mermaid
flowchart TD
    Login["POST /api/v1/auth/login"]
    Verify["Verify Argon2id Password & Active User"]
    Fail["Log auth.login_failed (global NULL-org) -> 401"]
    Mint["Mint Short-Lived Access JWT + CSPRNG Refresh Token (SHA-256 stored)"]
    Refresh["POST /api/v1/auth/refresh"]
    Lock["SELECT refresh_tokens FOR UPDATE"]
    Reused{"revoked_at IS NOT NULL?"}
    RevokeFam["Revoke Entire token_family_id + Audit Reuse -> 401"]
    Expired{"expires_at <= now?"}
    Rotate["Mark old revoked, insert new token in same family, mint JWT -> 200"]
    Logout["POST /api/v1/auth/logout -> Revoke Family -> 204"]

    Login --> Verify
    Verify -->|"Invalid / Inactive"| Fail
    Verify -->|"Valid"| Mint
    Mint --> Refresh
    Mint --> Logout
    Refresh --> Lock
    Lock --> Reused
    Reused -->|"Yes"| RevokeFam
    Reused -->|"No"| Expired
    Expired -->|"Yes"| Fail
    Expired -->|"No"| Rotate
```

### 3. Organization Membership & Invitation Lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: POST /organizations/{id}/invitations
    pending --> accepted: POST /invitations/accept (valid, unexpired)
    pending --> rejected: POST /invitations/reject
    pending --> revoked: POST /invitations/{inv_id}/revoke
    pending --> expired: expires_at <= now()
    accepted --> [*]: Active OrganizationMembership + UserRole created
    rejected --> [*]
    revoked --> [*]
    expired --> [*]
```

### 4. RBAC Authorization Flow

```mermaid
flowchart LR
    Req["Protected Org Endpoint"]
    JWT["Verify Bearer JWT (alg, sig, iss, aud, exp)"]
    User["Load Active User"]
    Mem["Verify Active Membership in organization_id"]
    Roles["Load UserRole + Permission Set"]
    Perm{"Has Required Permission?"}
    OwnerRule{"OWNER-Exclusive Guard?"}
    Allow["Execute Service Logic"]
    Deny401["401 Unauthorized"]
    Deny403["403 Forbidden"]

    Req --> JWT
    JWT -->|"Invalid / Missing"| Deny401
    JWT -->|"Valid"| User
    User -->|"Inactive"| Deny401
    User -->|"Active"| Mem
    Mem -->|"Missing"| Deny403
    Mem -->|"Verified"| Roles
    Roles --> Perm
    Perm -->|"No"| Deny403
    Perm -->|"Yes"| OwnerRule
    OwnerRule -->|"Blocked"| Deny403
    OwnerRule -->|"Passed"| Allow
```

### 5. Tenant-Isolation Request Flow

```mermaid
flowchart TB
    Client["Authenticated Client"]
    Dep["get_org_principal Dependency"]
    Ctx["set_config('app.current_user_id' & 'app.current_org_id', true)"]
    AppCheck["Service Layer Explicit org_id Scoping + RBAC"]
    RLS["PostgreSQL FORCE ROW LEVEL SECURITY (customer360_app)"]
    FK["Composite Tenant FKs (id, organization_id)"]
    Commit["COMMIT / ROLLBACK (Auto-Clears Transaction-Local Context)"]

    Client -->|"Bearer JWT + organization_id"| Dep
    Dep --> Ctx
    Ctx --> AppCheck
    AppCheck --> RLS
    RLS --> FK
    FK --> Commit
```

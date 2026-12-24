# Phase 5 Implementation Plan — React Frontend & Customer 360 Application

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Phase:** 5 (React Frontend)  
**Baseline HEAD:** `553c3c7` (Phase 4 complete)  
**Frontend Stack:** React 19 + TypeScript (strict) + Vite + React Router + TanStack Query + React Hook Form + Zod + Lucide React + Vitest + React Testing Library  
**Backend Source of Truth:** FastAPI OpenAPI (`43` routes verified live from `app.main:create_app().openapi()`)  
**Date:** 2026-12-24

---

## 1. Pre-Implementation Inspection Findings

- **Git state:** Clean working tree at `553c3c7` (`feat(identity): implement identity resolution, reviews, merges and customer profiles`).
- **Tooling:** Node.js `v24.21.0`, npm `11.19.0` (invoked via `npm.cmd` per Windows PowerShell execution policy).
- **Existing `frontend/`:** Contained only the Phase 0 placeholder `README.md`.
- **Backend contract gaps / constraints (handled honestly with ZERO out-of-scope backend changes):**
  1. **Token transport:** FastAPI returns JSON `{ access_token, refresh_token }` (no HttpOnly cookies yet). Frontend keeps `access_token` **in memory only** and `refresh_token` in `sessionStorage` (cleared on logout/tab close), with single-flight refresh mutex to prevent refresh-token reuse revocation. Documented trade-off in `PHASE_5_AUTHENTICATION.md`.
  2. **Organization switching:** No `/auth/switch-organization` endpoint exists; switching orgs re-authenticates via `POST /api/v1/auth/login` with `organization_slug` and clears the entire TanStack Query cache.
  3. **Global merge history:** Only per-customer `GET /api/v1/customers/{customer_id}/merge-history` exists (no org-wide `/customer-merges` list endpoint). `/merge-history` explicitly supports selecting/searching a customer and optionally aggregates recent loaded customers with clear labeling.
  4. **CORS `allow_headers`:** Backend allows `Authorization`, `Content-Type`, `X-Request-ID` (not `Idempotency-Key`). Browser uploads omit `Idempotency-Key` and rely on backend SHA-256 checksum idempotency.
  5. **No analytics endpoints yet:** Overview page is strictly an operational landing page showing real counts (`customers`, pending `identity-reviews`, recent `ingestion/batches`, and quick actions). No fabricated CLV/churn/RFM/revenue metrics.

---

## 2. Application Routes

| Route | Component | Access / Permission |
|---|---|---|
| `/login` | `LoginPage` | Public |
| `/register` | `RegisterPage` | Public |
| `/` | `OverviewPage` | Authenticated (`org:read`) |
| `/customers` | `CustomerDirectoryPage` | `customers:read` / `customers:search` |
| `/customers/:customerId` | `CustomerProfilePage` | `customers:read` |
| `/identity-reviews` | `IdentityReviewsPage` | `identity_reviews:read` |
| `/identity-reviews/:reviewId` | `IdentityReviewDetailPage` | `identity_reviews:read` |
| `/merge-history` | `MergeHistoryPage` | `customers:read` (merge/reverse gated by `customers:merge` / `customers:merge_reverse`) |
| `/data-integration` | `DataIntegrationPage` | `source_systems:read` / `ingestion:read` |
| `/organization` | `OrganizationPage` | `org:read` (settings/members/audit gated by backend perms) |

---

## 3. Feature Modules & Design System

- **Design System (`src/styles/tokens.css`, `src/styles/global.css`, `src/components/ui/`):** Restrained enterprise SaaS palette (slate neutrals `#f8fafc`/`#ffffff`/`#e2e8f0`/`#0f172a`, deep indigo accent `#3730a3`, semantic emerald/amber/rose/sky status badges), crisp typography (`Inter`/system sans + monospace IDs), subtle borders & shadows, accessible focus rings, keyboard-navigable dialogs, and zero horizontal overflow across `1440px`, `1024px`, `768px`, and `390px`.
- **Reusable UI:** `Button`, `Input`, `Select`, `Textarea`, `Card`, `Badge`, `Table`, `Dialog`, `Tabs`, `Pagination`, `Skeleton`, `EmptyState`, `ErrorState`, `ToastProvider`.
- **API & Auth (`src/lib/api/client.ts`, `src/lib/auth/AuthContext.tsx`, `src/lib/permissions/permissions.ts`):**
  - Single centralized `fetch`-based typed API client with configurable `VITE_API_BASE_URL`, request timeout (`AbortController`), canonical `{ error: { code, message, details, request_id } }` parsing, and single-flight refresh mutex on `401`.
  - Centralized permission helpers mirroring backend `Permission` strings; clears TanStack Query cache on logout and org switch.

---

## 4. Verification Strategy

1. Strict TypeScript (`tsc --noEmit`).
2. ESLint (`npm.cmd run lint`).
3. Vitest + React Testing Library unit/component/security tests (auth + concurrent refresh, customer directory/profile, identity review queue/actions, merge/reversal/ambiguity, data integration, permissions/org cache clearing).
4. Vite production build (`npm.cmd run build`).
5. Live integration smoke test against real FastAPI backend (`:8000`) + PostgreSQL 17 (`:5433`) via browser subagent capturing screenshots at desktop (`1440px`) and mobile (`390px`).

---

## 5. Explicitly Excluded

CLV/AOV/retention/churn/RFM analytics dashboards, ML models, campaign automation, new CRM connectors, backend business-logic modifications, Redis/Kafka/Kubernetes/microservices, and GitHub push.

# Phase 8 — Frontend Gap Analysis

**Baseline:** `d3a16c0` · **Stack:** React `19.1.0`, TypeScript `~5.8.3`, Vite `^6.3.3`, React Router `^7.5.2`, TanStack Query `^5.74.0`, React Hook Form `^7.56.1`, Zod `^3.24.4`, Lucide React `^0.511.0`, Vitest `^3.1.2`, Testing Library `^16.3.0`.

---

## 1. Existing Frontend Inventory

### 1.1 Routes (11 total in `frontend/src/app/router.tsx` — all lazy-loaded via `React.lazy` + `Suspense`)

| Route | Component | Permission Guard | Notes |
|---|---|---|---|
| `/login`, `/register` | `LoginPage`, `RegisterPage` | Public | Argon2id/JWT auth flow |
| `/` | `OverviewPage` | Authenticated | **Stale card:** still displays `"Phase 6–7"` / `"not yet implemented"` badge |
| `/analytics` | `AnalyticsPage` | `analytics:read` | Phase 6 BI dashboard (zero-dependency SVG/HTML charts, mobile `min-width: 0` fix verified) |
| `/customers` | `CustomerDirectoryPage` | `customers:read` | Search/filter/paginate + manual create |
| `/customers/:customerId` | `CustomerProfilePage` (804 lines) | `customers:read` | 7 tabs: `overview`, `identifiers`, `sources`, `commerce`, `history`, `reviews`, `merges` |
| `/identity-reviews` | `IdentityReviewsPage` | `identity_reviews:read` | Queue filter/pagination |
| `/identity-reviews/:reviewId` | `IdentityReviewDetailPage` | `identity_reviews:read` | Side-by-side comparison, approve/reject/request info |
| `/merge-history` | `MergeHistoryPage` | `customers:read` | Merge log + reversal |
| `/data-integration` | `DataIntegrationPage` | `source_systems:read` OR `ingestion:read` | Source registry, CSV/XLSX upload, batch errors/DQ summary |
| `/organization` | `OrganizationPage` | `org:read` | Settings, members, invitations, read-only audit logs |

### 1.2 Reusable UI Kit & Infrastructure
- **Layout:** `AppShell` (responsive drawer sidebar, global customer search, active org pill, sign out), `ProtectedRoute`.
- **UI Components:** `Button`, `Dialog`, `Field` (`Input`, `Select`, `Textarea`), `Pagination`, `Surface` (`Badge`, `Card`, `Tabs`), `Feedback` (`EmptyState`, `ErrorState`, `SkeletonRows`, `useToast`).
- **API & Auth:** Centralized `apiClient` (`src/lib/api/client.ts`) with refresh-token concurrency lock, `AuthContext` with org switching & cache clearing, `endpoints.ts`, `types/api.ts`.
- **Existing Tests (5 test files + `setup.ts`):** `acceptanceVerification.test.tsx`, `analyticsDashboard.test.tsx`, `apiClientAndAuth.test.tsx`, `reviewsMergesAndIntegration.test.tsx`, `uiAndCustomers.test.tsx`.

---

## 2. Critical Frontend Gaps Identified

### 2.1 Permission Constant Drift (`frontend/src/lib/permissions/permissions.ts`)
Backend `app/core/permissions.py` exposes **5 live permissions missing from the frontend**:
- `support:read`
- `ml:read`
- `ml:train`
- `ml:predict`
- `ml:manage`

Plus **13 proposed Phase 8 permissions** (`segments:*`, `interactions:*`, `support:*`, `campaigns:*` — see [PHASE_8_SECURITY_REVIEW.md](PHASE_8_SECURITY_REVIEW.md)) must be added in lockstep with backend stages.

### 2.2 Stale Operational Overview (`OverviewPage.tsx`)
Replace the static `"Phase 6–7"` placeholder stat card with truthful live summaries (links to Analytics, Segments, Open Support Tickets, Pending Follow-Ups, Active Campaigns — each gated by `can(...)` and showing `0` / empty state honestly).

### 2.3 Missing Customer Intelligence & CX UI Pages

| Proposed Route (lazy-loaded) | Sidebar Section | Required Permission | Purpose & Key Components |
|---|---|---|---|
| `/segments` | Intelligence | `segments:read` | Segment directory (type filter: `ml_kmeans`, `rfm`, `rule`, `static`), Create Segment modal (`RuleBuilderForm` with Zod validation) |
| `/segments/:segmentId` | *(detail)* | `segments:read` | Segment detail, snapshot version history, member list table, static add/remove modal, refresh button, currency-safe segment analytics summary cards |
| `/support-tickets` | Customer Experience | `support:read` | Ticket queue (status/priority/assignee/unassigned filters), Create Ticket dialog, quick-assign dropdown |
| `/support-tickets/:ticketId` | *(detail)* | `support:read` | Ticket detail, edit metadata, status transition controls (with mandatory resolution summary dialog), append-only `TicketEventTimeline`, link to customer profile |
| `/interactions` *(optional global inbox / follow-ups view)* | Customer Experience | `interactions:read` | Filterable cross-customer interaction log & pending/overdue **Follow-Ups** queue |
| `/campaigns` | Engagement | `campaigns:read` | Campaign directory, Create Campaign draft modal, lifecycle filter |
| `/campaigns/:campaignId` | *(detail)* | `campaigns:read` | Campaign detail, target segment selector, **Audience Preview** card (deduplicated count + exclusions), Lock Audience action, status transitions, frozen Members tab, Events tab, Funnel Analytics tab (empty-state safe!) |

### 2.4 `CustomerProfilePage.tsx` Extensions (Keep 804-line File Modular!)
Refactor tab bodies into focused feature sub-components rather than growing `CustomerProfilePage.tsx` into a 2,000-line monolith:
- Add **`Segments`** tab (`segments:read`) — current & historical segment chips (`ml_kmeans`, `rfm`, `rule`, `static`).
- Add **`Interactions & Notes`** tab (`interactions:read`) — log call/email/meeting/feedback/NPS/note modal, visibility badge for `internal_note` (hidden if lacking `interactions:read_internal`), follow-up due badge.
- Add **`Support Tickets`** tab (`support:read`) — customer's tickets + inline "New Ticket" trigger (`support:create`).
- Add **`Campaigns`** tab (`campaigns:read`) — campaign memberships & engagement events.
- Upgrade **`History`** tab — add `event_type`, `channel`, and date-range filters; render distinct icons/badges for interactions, tickets, campaign events, ML predictions, and segments alongside existing 5 types.
- *(Optional Stage 6 enhancement, if authorized):* Read-only **`Intelligence`** summary strip displaying latest persisted ML predictions (`ml:read`) with model version and explicit "Predicted — not observed" labeling.

### 2.5 Query Keys, Forms, Security & Accessibility Standards
- **TanStack Query keys:** Always namespace by `orgId` (e.g., `['segments', orgId, params]`, `['support-tickets', orgId, params]`, `['interactions', orgId, customerId, params]`, `['campaigns', orgId, params]`) so org switching invalidates cleanly with zero cross-tenant cache bleed.
- **Forms & Validation:** React Hook Form + Zod matching backend Pydantic constraints (rating range vs scale, required resolution summary on resolve, valid ISO dates, safe URL/text length caps).
- **XSS Safety:** Render all user-entered `content_text`, `description`, `resolution_summary`, and `subject` strictly as plain React text nodes — **never** `dangerouslySetInnerHTML`.
- **Responsive Design:** Verify 390px mobile viewport (`min-width: 0`, `overflow-x: auto` on tables/tabs) matching Phase 6 mobile acceptance criteria.
- **Testing Plan (Vitest + RTL):** Add focused suites per stage (permission gating, empty/error states, rule builder validation, internal note visibility, ticket status transition & resolution modal, audience preview & empty campaign analytics, org-switch cache reset) plus a final Playwright/headless Chromium smoke test across desktop & 390px mobile.

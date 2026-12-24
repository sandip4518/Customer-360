# Phase 5 Frontend Architecture

**Stack:** React `19` + TypeScript `5.8` (strict) + Vite `6.3` + React Router `7` + TanStack Query `5` + React Hook Form + Zod + Lucide React + Vitest + React Testing Library.

---

## 1. Directory Structure

```text
frontend/
├── src/
│   ├── app/
│   │   ├── App.tsx                  # Root RouterProvider + AppProviders
│   │   ├── providers.tsx            # TanStack QueryClient + AuthProvider + ToastProvider
│   │   └── router.tsx               # Public & permission-gated route tree
│   ├── components/
│   │   ├── layout/
│   │   │   ├── AppShell.tsx         # Responsive sidebar, mobile drawer, topbar, search
│   │   │   └── ProtectedRoute.tsx   # Auth & permission route guards
│   │   ├── ui/                      # Button, Field, Surface (Badge/Card/Tabs), Dialog, Pagination
│   │   └── feedback/Feedback.tsx    # ToastProvider, SkeletonRows, EmptyState, ErrorState
│   ├── features/
│   │   ├── auth/                    # LoginPage, RegisterPage
│   │   ├── dashboard/               # OverviewPage (operational landing, zero fake analytics)
│   │   ├── customers/               # CustomerDirectoryPage, CustomerProfilePage
│   │   ├── identity-reviews/        # IdentityReviewsPage, IdentityReviewDetailPage
│   │   ├── customer-merges/         # MergeHistoryPage (lookup, merge, reversal)
│   │   ├── data-integration/        # DataIntegrationPage (sources, CSV/XLSX upload, batches)
│   │   └── organizations/           # OrganizationPage (details, multi-org switch, members, audit)
│   ├── lib/
│   │   ├── api/                     # Centralized fetch client + typed endpoint modules
│   │   ├── auth/AuthContext.tsx     # Session lifecycle, single-flight refresh, cache clearing
│   │   ├── permissions/             # Exact backend Permission constants & helpers
│   │   └── utils/format.ts          # Date, size, score, badge, safe error formatting
│   ├── styles/                      # tokens.css (design tokens), global.css (layout/components)
│   ├── types/api.ts                 # Strict DTOs matching live FastAPI OpenAPI
│   └── main.tsx
└── tests/                           # Vitest + React Testing Library suites
```

---

## 2. State Separation

| Concern | Mechanism | Rule |
|---|---|---|
| **Server state** | TanStack Query | Org-scoped query keys (`['customers', orgId, ...]`); mutations never auto-retry; cache cleared on logout & org switch |
| **Auth & RBAC state** | `AuthContext` | Active user, org, memberships, roles, permissions from backend |
| **Form state** | React Hook Form + Zod / local state | Client-side validation mirroring backend rules |
| **Transient UI state** | Local `useState` / URL `searchParams` | Filters, sort, pagination, dialogs, mobile drawer |

No Redux, no direct database access, and zero duplicated backend identity/merge logic.

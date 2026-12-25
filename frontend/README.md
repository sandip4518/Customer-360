# Customer 360 Frontend (`frontend/`)

**Status:** Phase 6 Complete — Functional React + TypeScript + Vite SPA including lazy-loaded `/analytics` BI dashboard.  
**Stack:** React `19`, TypeScript `5.8` (strict), Vite `6`, React Router `7`, TanStack Query `5`, React Hook Form, Zod, Lucide React, Vitest, React Testing Library.

---

## Quick Start

### 1. Configure Environment
```powershell
Copy-Item .env.example .env
# Edit VITE_API_BASE_URL if backend is not at http://localhost:8000/api/v1
```

### 2. Install & Run Development Server
```powershell
# Use npm.cmd on Windows PowerShell if execution policy blocks npm.ps1
npm.cmd install
npm.cmd run dev        # http://localhost:5173
```

### 3. Quality Checks & Production Build
```powershell
npm.cmd run typecheck  # tsc --noEmit
npm.cmd run lint       # eslint .
npm.cmd run test       # vitest run
npm.cmd run build      # tsc -b && vite build
```

---

## Application Routes

- `/login`, `/register` — Authentication & organization workspace creation
- `/` — Operational Overview (real counts: customers, pending reviews, ingestion batches)
- `/analytics` — Lazy-loaded Customer Analytics & BI (`analytics:read` gated): currency-separated KPIs, revenue & order trends, monthly cohort retention heatmap, deterministic RFM segmentation & customer drill-down, descriptive churn, and reconciliation warnings
- `/customers` — Server-side customer directory, search, filters, sorting, pagination, create modal
- `/customers/:customerId` — Unified profile (overview, identifiers, sources, orders/txs, history, reviews, merges, edit & merge modals)
- `/identity-reviews`, `/identity-reviews/:reviewId` — Review queue, candidate comparison, approve/reject/request-info
- `/merge-history` — Per-customer merge history lookup, controlled merge initiation, selective reversal
- `/data-integration` — Source systems, CSV/XLSX dataset upload, batch status, validation summaries, errors, retry/cancel
- `/organization` — Org details, multi-org switcher (re-auth + cache clear), members, audit logs

See [PHASE_6_IMPLEMENTATION_PLAN.md](../docs/phase-6/PHASE_6_IMPLEMENTATION_PLAN.md), [PHASE_6_ANALYTICS_ARCHITECTURE.md](../docs/phase-6/PHASE_6_ANALYTICS_ARCHITECTURE.md), [PHASE_6_TEST_REPORT.md](../docs/phase-6/PHASE_6_TEST_REPORT.md), and [PHASE_5_TEST_REPORT.md](../docs/phase-5/PHASE_5_TEST_REPORT.md).

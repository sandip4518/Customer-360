# Phase 5 Test & Verification Report

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-24  
**Environment:** Windows 11, Node.js `v24.21.0`, npm `11.19.0`, Vite `6.4.6`, FastAPI (`127.0.0.1:8000`) + PostgreSQL 17 (`customer360_test`, port `5433`, `customer360_app` forced RLS)

---

## 1. Automated & Live Verification Summary

| Check | Command | Status | Actual Result |
|---|---|---|---|
| Dependency install | `npm.cmd install` | PASS | Added 283 packages (audited 284; note dev-dependency npm audit notices below) |
| TypeScript strict check | `npm.cmd run typecheck` (`tsc --noEmit`) | PASS | `0` errors |
| ESLint | `npm.cmd run lint` (`eslint .`) | PASS | `0` errors, `0` warnings |
| Vitest + React Testing Library | `npm.cmd run test` | PASS | `3 passed (3)` files, `12 passed (12)` tests (`37.18s`) |
| Production build | `npm.cmd run build` (`tsc -b && vite build`) | PASS | `dist/index.html` `0.63 kB`, CSS `15.96 kB` (`3.53 kB` gzip), JS `568.10 kB` (`166.78 kB` gzip) in `11.26s` |
| Live SPA server | `GET http://localhost:5173` | PASS | `200 OK` serving Customer 360 SPA shell |
| Live CORS preflight | `OPTIONS /api/v1/customers` (`Origin: http://localhost:5173`) | PASS | `200 OK`, `Access-Control-Allow-Origin: http://localhost:5173` |
| Live E2E API flow (seed + auth + read + refresh + logout) | Real Uvicorn `:8000` + Postgres 17 | PASS | Register `201`, Upload 1 `201` (4 loaded), Upload 2 `201` (1 loaded, 2 review), `/auth/me` `200`, `/customers` `5`, `/search?q=alice` `1`, profile `3` idents, `/identity-reviews` `2` + detail `200`, `/source-systems` `2`, `/ingestion/batches` `2`, `/auth/refresh` `200`, `/auth/logout` `204` |
| Chrome visual & responsive screenshots (1440px / 390px) | Browser subagent via Chrome DevTools | **SKIPPED** | Remote debugging not enabled on host Chrome (`DevToolsActivePort` ENOENT at `%LOCALAPPDATA%\Google\Chrome\User Data\DevToolsActivePort`). To capture screenshots interactively, start Chrome with remote debugging enabled at `chrome://inspect/#remote-debugging`. |

---

## 2. Issues Discovered & Fixed During Phase 5

1. **Real accessibility/UX bug in `Dialog.tsx`:** `onClose` was included in the focus-management `useEffect` dependency array, causing `panelRef.current?.focus()` to fire on every keystroke inside dialog textareas (stealing focus). Split into a mount/open-only focus effect and a ref-backed `Escape` listener.
2. **Missing Vite client types:** Added `src/vite-env.d.ts` (`/// <reference types="vite/client" />`) after `tsc -b` reported `Property 'env' does not exist on type 'ImportMeta'`.
3. **Upload validation test (`accept=".csv,.xlsx"`):** `userEvent.setup()` filters rejected extensions silently unless `applyAccept: false` is configured; updated test to verify our client-side `.exe` rejection alert accurately.

---

## 3. Known Limitations (Honest Disclosure)

- **Browser screenshots skipped:** Chrome remote debugging (`DevToolsActivePort`) was unavailable in this session; no fabricated screenshots are claimed.
- **Refresh token storage:** Stored in `sessionStorage` (access token in memory only) because the current FastAPI backend returns JSON tokens rather than `HttpOnly` cookies.
- **Bundle chunk warning:** Vite noted main JS bundle is `568.10 kB` (> `500 kB` advisory threshold); route-level `React.lazy()` code splitting can be added in Phase 9 optimization.
- **No global merge list / org-switch endpoints:** `/merge-history` queries per-customer merge history; org switching re-authenticates via `POST /api/v1/auth/login` with `organization_slug` and clears cached queries.
- **`npm audit` notices:** `npm install` reported 6 audit advisories (1 moderate, 3 high, 2 critical) across transitive packages; dependency upgrades and security auditing are scheduled for Phase 9 hardening.
- **No analytics/ML views:** Overview displays real operational counts only; CLV/AOV/retention/churn/RFM and ML belong to Phases 6–7.

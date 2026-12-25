# Phase 5 Acceptance Verification Report

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-25  
**Baseline Commit:** `553c220` (`feat(frontend): implement phase 5 react customer 360 application`)  
**Backend Changes:** **None** (zero backend business-logic modifications were required)  
**Scope Confirmation:** Phase 6 has **NOT** been started.

---

## 1. Organization Switching Verification (Item 1)

### Defects Found & Fixed in Frontend
1. **Unrevoked previous refresh token on org switch:** `AuthContext.tsx` previously replaced tokens without calling `POST /api/v1/auth/logout` for the prior refresh token. Fixed to revoke the old refresh token best-effort using the old access token (`accessTokenOverride`) immediately after the new session binds.
2. **In-flight query race during org switch:** `AuthContext.tsx` previously called `queryClient.clear()` without `await queryClient.cancelQueries()`. Fixed to cancel all in-flight queries before clearing cache on login, org switch, register, and logout.
3. **Stale in-flight refresh overwrite risk:** Added a monotonic `sessionEpoch` counter inside `src/lib/api/client.ts`. If the session changes (org switch or logout) while `/auth/refresh` is in flight, the stale refresh response is discarded and cannot overwrite the new organization's tokens.

### Verified Token Behavior (Live Against FastAPI + PostgreSQL 17)
- **Previous refresh token after logout/switch:** `401 REFRESH_TOKEN_REUSED` (revoked in PostgreSQL `refresh_tokens`).
- **Previous access JWT after logout/switch:** `200 OK` on `/auth/me` until its 15-minute `exp` (expected honest trade-off of stateless JWTs without a server-side denylist; the frontend immediately discards it from memory and never sends it again).
- **Live browser org switch (`Northstar Retail OWNER` → `Beta Analytics VIEWER`):** Verified in Chromium — `viewer_sees_reviews_nav=0`, active org badge updated to `Beta Analytics`, role badge updated to `VIEWER` (`5 granted` permissions), and toast displayed `"Switched to organization 'beta-analytics'."`.

---

## 2. Refresh Concurrency, Failure & Logout (Item 2)

- **Live backend concurrent refresh (2 simultaneous threads, same token):** Exactly **`[200, 401]`** (row-level `FOR UPDATE` lock in `backend/app/services/auth.py` guarantees only one rotation succeeds).
- **Frontend single-flight mutex (Vitest):** 3 simultaneous `401` requests share exactly **1** `/auth/refresh` call (`apiClientAndAuth.test.tsx`).
- **Refresh failure (Vitest):** Clears in-memory access token and `sessionStorage` refresh token, triggers global session-expired redirect/message.
- **Logout (live + Vitest):** Calls `/auth/logout` (`204`), revokes refresh-token family, cancels queries, wipes TanStack Query cache, and clears tokens.

---

## 3. Duplicate File Uploads & Idempotency (Item 3)

- **Live backend check with different filenames:**
  - Upload 1: `crm_original.csv` → `201`, batch created (`loaded=4`).
  - Upload 2 (identical bytes, renamed `crm_renamed_copy.csv`): **`same_batch=True`, `is_duplicate_upload=True`, `original_filename="crm_original.csv"`**. Zero duplicate rows or customers created.
- **Frontend UX check (Vitest):** Uploading `renamed_copy.csv` with `is_duplicate_upload: true` displays toast `"Duplicate upload detected; returned existing batch."`.

---

## 4. `npm audit` Advisory Review (Item 4 — All 6 Advisories)

Executed `npm.cmd audit --json` on `frontend/` (`22` prod deps, `312` dev deps):

| Package | Direct / Transitive | Prod / Dev | Severity | Advisories | Vulnerable Range | Fix Available | Remediation Decision |
|---|---|---|---|---|---|---|---|
| `zod` | Direct | **Production** | **High** (CVSS 7.5) | `GHSA-mrhx-c7xc-m3w5` (memory exhaustion on oversized constrained collections) | `<4.6.6` | `zod@4.6.7` (semver major) | **Monitor / Phase 9 upgrade:** Only runtime dependency affected. Current forms validate short user inputs (email, password, names, slugs — no unbounded collection schemas). Upgrading to Zod v4 requires coordinated `@hookform/resolvers` verification; deferred to Phase 9 to avoid breaking Phase 5. |
| `jsdom` | Direct | Dev only | **High** | Via `parse5` | `20.0.0 - 27.0.0` | `jsdom@31.3.0` (semver major) | **Dev-only (test runner):** Not bundled into `dist/`. Upgrade alongside Vitest in Phase 9. |
| `parse5` | Transitive (`jsdom`) | Dev only | **High** (CVSS 7.5) | `GHSA-wp8c-jm64-5g84` (low-surrogate DoS) | `7.0.0 - 8.1.0` | Via `jsdom@31.3.0` | **Dev-only (test runner):** Not shipped to browsers. |
| `vitest` | Direct | Dev only | **Critical** | Via `tinypool` + `@vitest/mocker` + `GHSA-82fw-gwwq-j7x9` | `0.0.95 - 4.1.10` | `vitest@5.1.2` (semver major) | **Dev-only (test runner):** Not shipped to browsers. Planned coordinated major upgrade in Phase 9 (no blind `--force`). |
| `tinypool` | Transitive (`vitest`) | Dev only | **Critical** | `GHSA-5gmw-xhrv-c9v3`, `GHSA-85c8-ppgw-ccpr` (prototype pollution gadget to RCE in worker options) | `<=2.1.1` | Via `vitest@5.1.2` | **Dev-only (test runner):** Not reachable by production app users. |
| `@vitest/mocker` | Transitive (`vitest`) | Dev only | **Moderate** (CVSS 5.9 / 4.7) | `GHSA-82fw-gwwq-j7x9`, `GHSA-qxg6-89mg-rqv8` | `<=4.1.11` | Via `vitest@5.1.2` | **Dev-only (test runner):** Not shipped to browsers. |

*Summary:* **5 of 6 advisories are strictly dev-only test-runner packages** (never included in the Vite production bundle). The single runtime advisory (`zod`) is documented with concrete remediation rather than running a destructive `npm audit fix --force`.

---

## 5. Targeted Acceptance Tests Added (Item 5)

Added [`frontend/tests/acceptanceVerification.test.tsx`](../../frontend/tests/acceptanceVerification.test.tsx) (`5` new tests, bringing frontend total to **`17/17`**):
- Org switching revokes previous refresh token via `/auth/logout` with old access JWT, cancels in-flight queries, clears cache, and updates permissions (`OWNER` → `VIEWER`).
- Stale in-flight refresh response is discarded when org switches mid-refresh (`sessionEpoch` guard).
- Unauthorized merge/reverse controls hidden for `ANALYST`; direct `403` returns safe error message with zero retries.
- Review decisions: `request-information` and `reject` transitions work cleanly; missing `identity_reviews:approve` hides Approve button.
- Duplicate upload with renamed filename surfaces duplicate-upload notification clearly.

*(Combined with existing tests covering single-flight refresh concurrency, refresh failure, logout, approval, `REVERSAL_AMBIGUOUS`, and invalid `.exe` upload rejection.)*

---

## 6. Genuine Browser E2E Smoke Test & Screenshots (Items 6 & 7)

Confirmed the initial Phase 5 live E2E was **HTTP-only** (`httpx`), NOT browser UI. Using the host's installed Playwright Chromium binary (`ms-playwright\chromium-1248`), executed a **real headless Chromium E2E smoke test** covering Login redirect, Sign in, Overview, Customer Directory, Customer Profile (`Identifiers` tab), Identity Review Queue → Detail, Data Integration, live Org Switch (`OWNER` → `VIEWER`), Desktop (`1440×900`), and Mobile (`390×844`):

- **Console errors:** `0` | **Page errors:** `0` | **Failed API requests:** `0`
- **Desktop horizontal overflow (`1440px`):** `false`
- **Mobile horizontal overflow (`390px`):** `false`

### Visual & Console Bugs Caught & Fixed
1. **Desktop stray mobile icons:** `.btn { display: inline-flex }` overrode `.mobile-menu-btn { display: none }` on desktop, showing hamburger & close buttons. Fixed with scoped `.topbar .mobile-menu-btn, .sidebar .mobile-menu-btn` specificity.
2. **Mobile `390px` topbar clipping:** User email beside `Sign out` clipped the button at `390px`. Hidden `.topbar-user-info` below `640px` so both the full org pill and `Sign out` button fit cleanly.
3. **Favicon `404` console error:** Added inline SVG data-URI favicon in `frontend/index.html`.

### Captured Genuine Screenshots (`docs/phase-5/screenshots/`)
- `01-login-desktop.png` — Unauthenticated redirect to `/login`
- `02-overview-desktop.png` — Operational Overview (`Northstar Retail`: 5 customers, 2 pending reviews, 2 batches)
- `03-customers-desktop.png` — Customer Directory (5 real rows)
- `04-customer-profile-desktop.png` — Alice Rivera Unified Profile (`Identifiers` tab showing 3 unverified identifiers)
- `05-identity-review-detail-desktop.png` — Priya Nair name-only review detail & incoming snapshot
- `06-data-integration-desktop.png` — Ingestion batches (`crm_original.csv`, `web_customers.csv`)
- `07-org-switched-viewer-desktop.png` — After live switch to `Beta Analytics` (`VIEWER`, `5 granted`, Identity Reviews hidden)
- `08-customers-mobile.png` — Mobile `390×844` Customer Directory (clean header, zero page overflow)

---

## 7. Bundle Investigation & Code Splitting (Item 8)

Implemented route-level `React.lazy()` + `<Suspense>` across all 9 page routes in `frontend/src/app/router.tsx`:
- **Before:** single `dist/assets/index-Dl3SNq7H.js` = **`568.10 kB`** (`166.78 kB` gzip) — triggered Vite `> 500 kB` chunk warning.
- **After:** initial entry `dist/assets/index-DcIdQpCR.js` = **`378.52 kB`** (`119.42 kB` gzip) — **33.4% smaller**, **zero chunk-size warnings**. Route chunks range from `2.77 kB` (`LoginPage`) to `18.59 kB` (`CustomerProfilePage`).

---

## 8. Complete Regression Results (Item 9)

| Suite | Command | Status | Actual Result |
|---|---|---|---|
| Frontend TypeScript | `npm.cmd run typecheck` | PASS | `0` errors |
| Frontend ESLint | `npm.cmd run lint` | PASS | `0` errors, `1` warning (`RouteFallback` in `router.tsx`) |
| Frontend Vitest + RTL | `npm.cmd run test` | PASS | `4 passed (4)` files, `17 passed (17)` tests (`11.54s`) |
| Frontend production build | `npm.cmd run build` | PASS | Built in `5.93s`, entry chunk `378.52 kB` (`119.42 kB` gzip), `0` warnings |
| `data-engine` Ruff | `ruff check .` | PASS | `All checks passed!` |
| `data-engine` pytest | `pytest -q` | PASS | `7 passed in 0.58s` |
| Backend Ruff lint & format | `ruff check .`, `ruff format --check .` | PASS | `All checks passed!`, `83 files already formatted` |
| Backend strict `mypy` | `mypy app` | PASS | `Success: no issues found in 58 source files` |
| Backend full pytest | `pytest -q` | PASS | `71 passed, 2 warnings in 144.76s` |

*(Non-blocking backend warnings: upstream `StarletteDeprecationWarning` for `httpx`/`httpx2` and Pydantic `UnsupportedFieldAttributeWarning` for `created_to` `alias`.)*

# Phase 10 — Portfolio Demo Walkthrough Guide (Synthetic Data Only)

> **Safety rule:** Only run `backend/scripts/seed_demo.py` against a **local development** or **disposable demo** database. It refuses `APP_ENV=production` unless `--allow-demo-seed` is explicitly supplied, uses `@example.com` RFC 2606 non-routable emails, and never fabricates production ML models.

---

## 1. Prerequisites

1. PostgreSQL 17 running locally (e.g., `docker compose up -d db`).
2. Restricted role bootstrapped (`backend/scripts/bootstrap_db_roles.py`) and migrations at head (`alembic upgrade head` -> `0013_phase9_db_privileges`).
3. Local `.env` configured with `DATABASE_URL` (`customer360_app`) and `MIGRATION_DATABASE_URL` (admin/owner).

---

## 2. Seed Synthetic Demo Workspace (Opt-In)

From `backend/` (with virtual environment activated):

```powershell
$env:DEMO_OWNER_PASSWORD = "ChooseAStrongLocalDemoPassword!"
python scripts/seed_demo.py
```

The script is **idempotent** by `--org-slug` (`northstar-demo`) and creates:

- 1 demo organization (`Northstar Commerce Demo`, `USD`, `UTC`) and 1 `OWNER` account (`demo-owner@example.com`).
- 3 source systems (`demo_shopify`, `demo_crm`, `demo_support`).
- 24 synthetic customers across `IN`, `US`, `GB`, and `CA` (including 1 `inactive` customer).
- Multi-currency `orders`, `order_items`, and `transactions` (**INR** and **USD** kept strictly separate, including partial refunds, a full refund, and a chargeback).
- 18 `interactions` (including 2 `internal_note`s), 8 `followups`, and 18 NPS `customer_feedback` records (detractors, passives, promoters).
- 8 `support_tickets` with append-only `support_ticket_events`.
- 2 `customer_segments`: `demo_vip_customers` (`static`) and `demo_us_active` (`rule`).
- 2 `campaigns`: `CAMP-DEMO-001` (`active`, frozen audience snapshot + funnel `campaign_events`) and `CAMP-DEMO-002` (`draft`).
- **0 rows in `ml_models`** — faithfully showing that no production ML model has been trained yet.

---

## 3. Start Backend & Frontend Locally

Terminal 1 (`backend/`):

```powershell
.\.venv\Scripts\uvicorn.exe app.main:create_app --factory --reload --port 8000
```

Terminal 2 (`frontend/`):

```powershell
npm.cmd run dev
```

Open `http://localhost:5173` and sign in as `demo-owner@example.com` with your chosen `$env:DEMO_OWNER_PASSWORD`.

---

## 4. Suggested Demo Walkthrough Sequence

1. **Overview Dashboard (`/`):** Live KPI summaries for customers, open tickets, follow-ups, segments, and campaigns.
2. **Customer Directory & Unified Profile (`/customers`):** Search across names/emails, inspect multi-source identifiers, provenance, commerce history, and the 10-source chronological History timeline.
3. **Privacy Workflow (`FR-049`):** On a customer profile, click **Export PII** to download the tenant-scoped JSON export (check `disclosures` and `record_counts`), or test **Anonymize PII** on a demo profile to show structured PII scrubbing, deterministic token replacement, preserved order counts, and free-text manual-review notices.
4. **Analytics Dashboard (`/analytics`):** Compare **USD** vs **INR** metrics separately, demonstrating refund/chargeback reconciliation and explicit availability statuses.
5. **Segments (`/segments`):** Inspect the `static` VIP segment and refreshable `rule` US segment with snapshot history.
6. **Interactions & Support Tickets (`/interactions`, `/support-tickets`):** Filter `workspace` vs `internal_note` visibility, update ticket status/resolution, and review append-only ticket events.
7. **Campaigns (`/campaigns`):** Inspect `CAMP-DEMO-001` frozen audience snapshot and `GROUPING SETS` funnel summary (`sent -> delivered -> opened -> clicked -> converted`).
8. **Organization & Audit Logs (`/organization`):** Confirm `customer.pii_exported`, `customer.pii_anonymized`, and workspace events appear with zero plaintext secrets or old PII.

# Phase 8 — Database Gap Analysis

**Baseline:** `d3a16c0` · **Alembic Head:** `0007_phase7_ml_monitoring` · **Engine:** PostgreSQL 17  
**Verified Catalog:** 24 tables total — **20** with `ENABLE` + `FORCE ROW LEVEL SECURITY`, **4** non-RLS (`alembic_version`, `roles`, `users`, `refresh_tokens`).  
**Live Data Counts:** `alembic_version = 1`, `roles = 5`, **all other 22 tables = `0` rows** (both `customer360` and `customer360_test`).

> **Audit Restriction:** Zero migrations or DDL statements were created or executed during Stage 1. All DDL designs below are proposals for review ahead of Stages 2–5.

---

## 1. Status of the Six Planned Phase 0 Analytics/CX Tables

| Phase 0 Table (`DATABASE_DESIGN.md`) | Live Status | Migration | Current Shape / Critical Gap |
|---|---|---|---|
| `customer_segments` | **EXISTS** | `0006_phase7_ml_registry` | **ML-only!** `model_id UUID NOT NULL` FK → `ml_models`. Missing `segment_type`, `description`, `definition_json`, `is_active`, `refresh_status`, `last_refreshed_at`, `member_count`, `updated_at`. |
| `customer_segment_members` | **EXISTS** | `0006_phase7_ml_registry` | **ML-only!** `model_id UUID NOT NULL` FK → `ml_models`; unique `(organization_id, model_id, customer_id)`. Cannot store rule-based, RFM, or static memberships. |
| `support_tickets` | **MISSING** | — | Validation contract exists in `data-engine`; no table/ORM. Needs nullable `source_system_id`, `category`, `description`, `assigned_to_user_id`, `created_by_user_id`, `resolution_summary`, `closed_at`, `order_id`. |
| `interactions` | **MISSING** | — | Validation contract exists in `data-engine`; no table/ORM. Needs `owner_user_id`, `visibility`, `external_interaction_id`, `order_id`, `support_ticket_id`, `follow_up_*`, `sentiment_*`, `updated_at`. |
| `campaigns` | **MISSING** | — | No table/ORM and no `data-engine` contract. Needs target `segment_id` / `audience_definition_json`, `scheduled_at`, `owner_user_id`, lifecycle CHECKs. |
| `campaign_events` | **MISSING** | — | Validation contract exists in `data-engine`; no table/ORM. Needs `source_system_id` + `external_event_id` partial unique index for idempotent ingestion. |

### Additional Proposed Phase 8 Tables (Justified Operational History)

| Proposed Table | Stage | Justification |
|---|---|---|
| `support_ticket_events` | Stage 4 | Append-only audit/timeline history of ticket status changes, assignments, priority edits, and resolutions (`SELECT, INSERT` only for `customer360_app`, matching `audit_logs` & `customer_predictions`). |
| `campaign_members` | Stage 5 | Frozen, reproducible audience snapshot at campaign lock/activation so later dynamic segment refreshes never silently rewrite historical campaign audiences. |

---

## 2. Complete 24 Existing Tables Inventory (`0007_phase7_ml_monitoring`)

| Group | Table | RLS (`enable`/`force`) | `customer360_app` Grants |
|---|---|---|---|
| System / Auth (non-RLS) | `alembic_version`, `roles` | OFF | none / `SELECT` |
| System / Auth (non-RLS) | `users`, `refresh_tokens` | OFF | `SELECT,INSERT,UPDATE,DELETE` |
| Tenant Core | `organizations`, `organization_memberships`, `user_roles`, `organization_invitations` | ON / ON | `SELECT,INSERT,UPDATE,DELETE` |
| Audit | `audit_logs` | ON / ON | `SELECT,INSERT` *(append-only)* |
| Ingestion | `source_systems`, `ingestion_batches`, `ingestion_records` | ON / ON | `SELECT,INSERT,UPDATE,DELETE` |
| Customers & Identity | `customers`, `customer_identifiers`, `identity_match_reviews`, `customer_merge_history` | ON / ON | `SELECT,INSERT,UPDATE,DELETE` |
| Commerce | `orders`, `order_items`, `transactions` | ON / ON | `SELECT,INSERT,UPDATE,DELETE` |
| ML & Segments | `ml_models`, `customer_segments`, `customer_segment_members`, `ml_monitoring_events` | ON / ON | `SELECT,INSERT,UPDATE` |
| ML Predictions | `customer_predictions` | ON / ON | `SELECT,INSERT` *(append-only)* |

---

## 3. Critical Design Decision: Evolving `customer_segments` & `customer_segment_members`

### Option A — Additive Evolution of Existing Tables *(Recommended)*
Keep the single approved Phase 0 table pair (`customer_segments` and `customer_segment_members`) so `FR-038` never splits into two competing "segment" sources of truth:

- **`customer_segments` (live columns retained):** `id`, `organization_id`, `model_id` (alter → **NULLABLE**), `segment_key`, `display_name`, `segment_profile_json`, `currency_code`, `created_at`.
  - **New additive columns:**
    - `segment_type VARCHAR(24) NOT NULL DEFAULT 'ml_kmeans'` with `CHECK IN ('ml_kmeans', 'rfm', 'rule', 'static')` *(existing rows default safely to `'ml_kmeans'`!)*
    - `description TEXT NULL`
    - `definition_json JSONB NOT NULL DEFAULT '{}'::jsonb` *(structured rule AST or RFM snapshot params)*
    - `snapshot_version INTEGER NOT NULL DEFAULT 1 CHECK (snapshot_version >= 1)`
    - `is_active BOOLEAN NOT NULL DEFAULT TRUE`
    - `member_count INTEGER NOT NULL DEFAULT 0 CHECK (member_count >= 0)`
    - `last_refreshed_at TIMESTAMPTZ NULL`
    - `created_by_user_id UUID NULL` FK → `users(id)` `ON DELETE SET NULL`
    - `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`
  - **Integrity CHECKs:**
    - `segment_type <> 'ml_kmeans' OR model_id IS NOT NULL`
    - `segment_type = 'ml_kmeans' OR model_id IS NULL`
    - `currency_code IS NULL OR currency_code ~ '^[A-Z]{3}$'`
  - **Unique Constraints / Partial Unique Indexes** *(handling PostgreSQL NULL distinctness explicitly!)*:
    - Keep `uq_customer_segments_id_org (id, organization_id)`
    - Replace/scope `uq_customer_segments_org_model_key` as partial unique index `WHERE model_id IS NOT NULL` on `(organization_id, model_id, segment_key)`
    - Add partial unique index `uq_customer_segments_org_key_nonml` `WHERE model_id IS NULL` on `(organization_id, segment_key)`
- **`customer_segment_members` (live columns retained):** `id`, `organization_id`, `segment_id`, `model_id` (alter → **NULLABLE**), `customer_id`, `assignment_metadata_json`, `assigned_at`.
  - **New additive columns:**
    - `snapshot_version INTEGER NOT NULL DEFAULT 1 CHECK (snapshot_version >= 1)`
    - `is_current BOOLEAN NOT NULL DEFAULT TRUE`
    - `removed_at TIMESTAMPTZ NULL`
    - `added_by_user_id UUID NULL` FK → `users(id)` `ON DELETE SET NULL`
  - **Integrity & Uniqueness:**
    - Existing ML constraint preserved via partial unique index `WHERE model_id IS NOT NULL` on `(organization_id, model_id, customer_id)`.
    - Non-ML current membership uniqueness via partial unique index `WHERE model_id IS NULL AND is_current = TRUE` on `(organization_id, segment_id, customer_id)`.
    - Historical refreshes flip prior `is_current = FALSE`, set `removed_at = now()`, and insert `snapshot_version + 1` rows (preserving membership history cleanly — zero `DELETE` grant needed!).

- **Pros:** Matches `FR-038` directly; single FK target (`customer_segments(id, organization_id)`) for `campaigns`; zero duplicate segment concept; fully backward compatible with Stage 5–7 ML endpoints (`segment_type = 'ml_kmeans'`).
- **Cons / Risks:** Requires careful Alembic migration converting existing `UNIQUE` constraints to partial unique indexes; Stage 5–7 queries (`list_segments`) must filter or expose `segment_type` cleanly without breaking existing contracts.

### Option B — Separate `business_segments` & `business_segment_members` Tables
- **Pros:** Zero DDL changes to Stage 5 ML tables.
- **Cons:** Creates **two** segment tables, violates `FR-038` canonical schema, and forces `campaigns` to manage polymorphic `ml_segment_id` vs `business_segment_id` FKs.
- **Verdict:** **Reject Option B; recommend Option A** with strict reversible Alembic migration and full Stage 5–7 regression verification.

---

## 4. Detailed Entity Specifications for Missing Phase 8 Tables

### 4.1 `interactions` (Stage 3 — `0009_phase8_interactions`)
- **Existing Columns:** None (table missing).
- **Columns:**
  - `id UUID PK DEFAULT gen_random_uuid()`
  - `organization_id UUID NOT NULL` FK → `organizations(id) ON DELETE RESTRICT`
  - `customer_id UUID NOT NULL` — composite FK `(customer_id, organization_id)` → `customers`
  - `source_system_id UUID NULL` — composite FK `(source_system_id, organization_id)` → `source_systems`
  - `external_interaction_id VARCHAR(120) NULL`
  - `order_id UUID NULL` — composite FK `(order_id, organization_id)` → `orders`
  - `support_ticket_id UUID NULL` — *(added via additive FK in Stage 4 migration once `support_tickets` exists, OR order Stage 4 before Stage 3 FK!)*
  - `interaction_type VARCHAR(40) NOT NULL` CHECK IN (`'call'`, `'email'`, `'meeting'`, `'web_event'`, `'app_event'`, `'sales_interaction'`, `'support_interaction'`, `'feedback'`, `'nps'`, `'note'`)
  - `channel VARCHAR(30) NULL`
  - `visibility VARCHAR(20) NOT NULL DEFAULT 'workspace'` CHECK IN (`'workspace'`, `'internal_note'`)
  - `subject VARCHAR(255) NULL`
  - `content_text TEXT NULL` *(raw text; never overwritten by sentiment)*
  - `rating_value NUMERIC(5,2) NULL`
  - `rating_scale VARCHAR(20) NULL` *(e.g. `'1-5'`, `'0-10'`; scale check enforced in service & CHECK helper)*
  - `sentiment_label VARCHAR(20) NULL` CHECK IN (`'positive'`, `'neutral'`, `'negative'`)
  - `sentiment_score NUMERIC(5,4) NULL` CHECK (`sentiment_score >= 0 AND sentiment_score <= 1`)
  - `sentiment_model_version VARCHAR(50) NULL`
  - `owner_user_id UUID NULL` FK → `users(id) ON DELETE SET NULL`
  - `created_by_user_id UUID NULL` FK → `users(id) ON DELETE SET NULL`
  - `follow_up_due_at TIMESTAMPTZ NULL`
  - `follow_up_status VARCHAR(20) NOT NULL DEFAULT 'none'` CHECK IN (`'none'`, `'pending'`, `'completed'`, `'cancelled'`)
  - `follow_up_completed_at TIMESTAMPTZ NULL`
  - `occurred_at TIMESTAMPTZ NOT NULL`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
  - `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Tenant & Uniqueness:** `UNIQUE (id, organization_id)`; partial unique `uq_interactions_source_ext (organization_id, source_system_id, external_interaction_id) WHERE source_system_id IS NOT NULL AND external_interaction_id IS NOT NULL`.
- **Indexes:** `(organization_id, customer_id, occurred_at DESC)`, `(organization_id, interaction_type, occurred_at DESC)`, partial `(organization_id, owner_user_id, follow_up_due_at) WHERE follow_up_status = 'pending'`.
- **RLS & Grants:** `ENABLE` + `FORCE ROW LEVEL SECURITY`; `customer360_app` granted `SELECT, INSERT, UPDATE` (no `DELETE`).
- **Audit:** Log `interaction.created`, `interaction.updated`, `interaction.follow_up_completed` (never log `content_text` PII in `audit_logs.metadata_json`).

### 4.2 `support_tickets` & `support_ticket_events` (Stage 4 — `0010_phase8_support_tickets`)
- **`support_tickets`:**
  - `id`, `organization_id`, `customer_id` (composite FK → `customers`), `source_system_id UUID NULL` (composite FK → `source_systems`), `order_id UUID NULL` (composite FK → `orders`)
  - `external_ticket_id VARCHAR(120) NULL`
  - `subject VARCHAR(255) NOT NULL`, `description TEXT NULL`, `category VARCHAR(60) NULL`
  - `status VARCHAR(30) NOT NULL DEFAULT 'open'` CHECK IN (`'open'`, `'in_progress'`, `'waiting'`, `'resolved'`, `'closed'`)
  - `priority VARCHAR(20) NOT NULL DEFAULT 'normal'` CHECK IN (`'low'`, `'normal'`, `'high'`, `'urgent'`)
  - `channel VARCHAR(30) NULL`
  - `assigned_to_user_id UUID NULL` FK → `users(id) ON DELETE SET NULL` *(service verifies active membership in `organization_id`!)*
  - `created_by_user_id UUID NULL` FK → `users(id) ON DELETE SET NULL`
  - `resolution_summary TEXT NULL`
  - `opened_at TIMESTAMPTZ NOT NULL`, `resolved_at TIMESTAMPTZ NULL`, `closed_at TIMESTAMPTZ NULL`, `created_at`, `updated_at`
  - **CHECKs:** `status <> 'resolved' OR resolved_at IS NOT NULL`; `status <> 'closed' OR closed_at IS NOT NULL`; `resolved_at IS NULL OR resolved_at >= opened_at`.
  - **Unique:** `uq_support_tickets_id_org (id, organization_id)`; partial unique `uq_tickets_source_ext (organization_id, source_system_id, external_ticket_id) WHERE source_system_id IS NOT NULL AND external_ticket_id IS NOT NULL`.
  - **Indexes:** `(organization_id, customer_id, opened_at DESC)`, `(organization_id, status, priority, opened_at DESC)`, `(organization_id, assigned_to_user_id, status)`.
  - **Grants & RLS:** `ENABLE` + `FORCE ROW LEVEL SECURITY`; `SELECT, INSERT, UPDATE` (no `DELETE`).
- **`support_ticket_events` (append-only):**
  - `id`, `organization_id`, `ticket_id` (composite FK → `support_tickets`), `actor_user_id UUID NULL`, `event_type VARCHAR(40)` CHECK IN (`'created'`, `'status_changed'`, `'assigned'`, `'priority_changed'`, `'updated'`, `'comment_added'`, `'resolved'`, `'reopened'`, `'closed'`), `previous_value_json JSONB`, `new_value_json JSONB`, `note TEXT NULL`, `created_at TIMESTAMPTZ NOT NULL`.
  - **Indexes:** `(organization_id, ticket_id, created_at DESC)`.
  - **Grants & RLS:** `ENABLE` + `FORCE ROW LEVEL SECURITY`; **`SELECT, INSERT` ONLY** (append-only).
- **Deferred Cross-FK:** Add nullable `interactions.support_ticket_id` composite FK → `support_tickets(id, organization_id)` in this migration (or execute `support_tickets` migration cleanly before `interactions` — see [PHASE_8_IMPLEMENTATION_ROADMAP.md](PHASE_8_IMPLEMENTATION_ROADMAP.md)!).

### 4.3 `campaigns`, `campaign_members`, `campaign_events` (Stage 5 — `0011_phase8_campaigns`)
- **`campaigns`:**
  - `id`, `organization_id`, `name VARCHAR(150) NOT NULL`, `description TEXT NULL`, `channel VARCHAR(40) NOT NULL` CHECK IN (`'email'`, `'sms'`, `'push'`, `'in_app'`, `'direct_mail'`, `'other'`)
  - `status VARCHAR(20) NOT NULL DEFAULT 'draft'` CHECK IN (`'draft'`, `'scheduled'`, `'active'`, `'completed'`, `'archived'`)
  - `source_system_id UUID NULL` (composite FK → `source_systems`), `external_campaign_id VARCHAR(120) NULL`
  - `target_segment_id UUID NULL` (composite FK → `customer_segments(id, organization_id)`)
  - `audience_definition_json JSONB NOT NULL DEFAULT '{}'::jsonb` *(optional filters/exclusions snapshot)*
  - `owner_user_id UUID NULL` FK → `users(id) ON DELETE SET NULL`
  - `scheduled_at TIMESTAMPTZ NULL`, `started_at TIMESTAMPTZ NULL`, `ended_at TIMESTAMPTZ NULL`, `audience_locked_at TIMESTAMPTZ NULL`, `audience_count INTEGER NOT NULL DEFAULT 0 CHECK (audience_count >= 0)`
  - `created_at`, `updated_at`
  - **CHECKs:** `ended_at IS NULL OR started_at IS NULL OR ended_at >= started_at`.
  - **Unique:** `uq_campaigns_id_org (id, organization_id)`; partial unique `uq_campaigns_source_ext (organization_id, source_system_id, external_campaign_id) WHERE source_system_id IS NOT NULL AND external_campaign_id IS NOT NULL`.
  - **Grants & RLS:** `ENABLE` + `FORCE ROW LEVEL SECURITY`; `SELECT, INSERT, UPDATE` (no `DELETE`).
- **`campaign_members` (frozen audience snapshot):**
  - `id`, `organization_id`, `campaign_id` (composite FK → `campaigns`), `customer_id` (composite FK → `customers`), `source_segment_id UUID NULL` (composite FK → `customer_segments`), `status VARCHAR(20) NOT NULL DEFAULT 'targeted'` CHECK IN (`'targeted'`, `'excluded'`, `'removed'`), `exclusion_reason VARCHAR(64) NULL`, `snapshot_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
  - **Unique:** `uq_campaign_members_org_camp_cust (organization_id, campaign_id, customer_id)`.
  - **Indexes:** `(organization_id, campaign_id, status)`, `(organization_id, customer_id, snapshot_at DESC)`.
  - **Grants & RLS:** `ENABLE` + `FORCE ROW LEVEL SECURITY`; `SELECT, INSERT, UPDATE` (no `DELETE`).
- **`campaign_events`:**
  - `id`, `organization_id`, `campaign_id` (composite FK → `campaigns`), `customer_id` (composite FK → `customers`), `source_system_id UUID NULL` (composite FK → `source_systems`), `external_event_id VARCHAR(120) NULL`
  - `event_type VARCHAR(30) NOT NULL` CHECK IN (`'sent'`, `'delivered'`, `'opened'`, `'clicked'`, `'converted'`, `'unsubscribed'`, `'bounced'`)
  - `metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb` *(zero secrets/raw payloads)*
  - `occurred_at TIMESTAMPTZ NOT NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
  - **Unique:** partial unique `uq_campaign_events_source_ext (organization_id, source_system_id, external_event_id) WHERE source_system_id IS NOT NULL AND external_event_id IS NOT NULL`.
  - **Indexes:** `(organization_id, campaign_id, event_type)`, `(organization_id, customer_id, occurred_at DESC)`.
  - **Grants & RLS:** `ENABLE` + `FORCE ROW LEVEL SECURITY`; `SELECT, INSERT` *(append-only engagement log)*.

---

## 5. Planned Migration Chain & Reversibility

```text
0007_phase7_ml_monitoring (CURRENT HEAD)
  └── 0008_phase8_segments_lifecycle     (ALTER customer_segments & customer_segment_members)
        └── 0009_phase8_interactions     (CREATE interactions + RLS + grants)
              └── 0010_phase8_support_tickets  (CREATE support_tickets, support_ticket_events + interactions.support_ticket_id FK + RLS + grants)
                    └── 0011_phase8_campaigns  (CREATE campaigns, campaign_members, campaign_events + RLS + grants)
```

Every migration must:
1. Reuse `set_security_context` tenant policy pattern from `0002_phase2_rls_and_security.py` / `0006_phase7_ml_registry.py` (`ENABLE` + `FORCE ROW LEVEL SECURITY` using `current_setting('app.current_org_id', true)::uuid`).
2. Explicitly grant least-privilege privileges to `customer360_app` (never `DELETE` on operational/history tables; `SELECT, INSERT` only on `support_ticket_events` and `campaign_events`).
3. Implement clean, tested `downgrade()` back to `0007_phase7_ml_monitoring` on `customer360_test`.
4. Note how **customer merge / reversal** interacts with `customer_id` FKs: all Stage 3–5 read paths resolve canonical identities via the existing bounded CTE or document explicit merge reassignment rules in `merge_service.py` (never breaking `ON DELETE RESTRICT` or losing historical attribution!).

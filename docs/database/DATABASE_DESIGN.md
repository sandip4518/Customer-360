# Database Design Specification

**Database Engine:** PostgreSQL (17.x local baseline; Managed PostgreSQL deployment target)  
**Migrations Tool:** Alembic (active; head `0006_phase7_ml_registry`)  
**ORM:** SQLAlchemy 2.x (active)  
**Schema Version:** 0.7.0 (Phase 7 Stage 5 ML Registry & Segmentation persistence applied)  
**Total Entities:** 24 planned (16 MVP Core + 2 auth-lifecycle tables + 4 ML/segmentation tables = 22 active in PostgreSQL; 4 CX/campaign tables deferred to Phase 8)

See Phase 4 additive schema deltas in [PHASE_4_CUSTOMER_DATA_MODEL.md](../phase-4/PHASE_4_CUSTOMER_DATA_MODEL.md), Phase 7 Stage 5 ML persistence in [PHASE_7_ML_DATABASE_PERSISTENCE.md](../phase-7/PHASE_7_ML_DATABASE_PERSISTENCE.md), and visual entity-relationship diagram in [ERD.md](ERD.md).

---

## 1. Global Database Design Rules

1. **Primary Keys:** Use `UUID` (generated server-side via `gen_random_uuid()` or Python `uuid4()`) for all business entities; integer surrogate only if justified (small static `roles` table uses `UUID` too for consistency).
2. **Timestamps:** Always use `TIMESTAMPTZ` stored in UTC. Include `created_at` (and `updated_at` on mutable tables).
3. **Monetary Precision:** Always store amounts using `NUMERIC(14, 2)` (never `FLOAT` or `DOUBLE PRECISION`) paired with an explicit `CHAR(3)` ISO 4217 currency code (e.g., `USD`, `INR`). Check constraint: `currency_code ~ '^[A-Z]{3}$'`.
4. **Referential Integrity:** Enforce foreign keys in PostgreSQL. Avoid silent orphan records.
5. **Multi-Tenant Ownership:** Every tenant-owned table includes `organization_id UUID NOT NULL REFERENCES organizations(id)`. Composite unique keys `(id, organization_id)` enable tenant-safe composite foreign keys so records in Org A cannot reference parent rows in Org B.
6. **External vs. Internal IDs:** Internal `customers.id` UUID is completely decoupled from source-system IDs stored in `customer_identifiers`.
7. **Deletion & Retention:**
   - Core financial/audit tables (`orders`, `transactions`, `audit_logs`, `customer_merge_history`): `ON DELETE RESTRICT` (never cascade-delete financial or audit history).
   - Customer deletion/privacy requests: anonymize PII columns on `customers` and `customer_identifiers` while preserving aggregate financial rows when legally permissible.
8. **Data Minimization:** Store only fields required for Customer 360 identity, analytics, and support; no government IDs, payment card PANs, or plaintext secrets.
9. **Identity Safety:** `customer_identifiers` preserves provenance, normalization, verification, match method, and confidence. No auto-merge solely on name.

---

## 2. Schema Justification & Phase Rollout

The prompt listed 20 candidate entities. All 20 are retained with clear phase ownership, plus **4 justified additions** needed directly for functional requirements:

| Added Table | Justifying FR | Rationale |
|---|---|---|
| `organization_memberships` | `FR-002`, `FR-003` | Cleanly supports a user belonging to one or more organizations with `active`/`invited`/`suspended` status |
| `identity_match_reviews` | `FR-027`, `FR-028`, `FR-029` | Persists uncertain/conflicting match candidates for mandatory manual human review |
| `customer_merge_history` | `FR-030` | Enables audited, reversible merges via state snapshots |
| `ml_models` | `FR-041` | Tracks ML algorithm, training window, evaluation metrics, and version metadata referenced by `customer_predictions` |

| Group | Tables | Count | Target Phase |
|---|---|---|---|
| **MVP Core** | `organizations`, `users`, `organization_memberships`, `roles`, `user_roles`, `source_systems`, `ingestion_batches`, `ingestion_records`, `customers`, `customer_identifiers`, `identity_match_reviews`, `customer_merge_history`, `orders`, `order_items`, `transactions`, `audit_logs` | 16 | Phases 2–4 |
| **Analytics & Experience** | `customer_segments`, `customer_segment_members`, `support_tickets`, `interactions`, `campaigns`, `campaign_events` | 6 | Phases 6–8 |
| **Machine Learning** | `ml_models`, `customer_predictions` | 2 | Phase 7 |

> **MVP Migration Strategy:** Alembic migrations in Phase 2–4 will create only the 16 MVP Core tables. Deferred tables (`customer_segments`, `support_tickets`, `interactions`, `campaigns`, `campaign_events`, `ml_models`, `customer_predictions`) will be introduced in their respective phases so unused empty tables do not clutter the initial database.

---

## 3. Detailed Table Specifications

### 3.1 `organizations` *(MVP Core — Tenant Root)*
- **Purpose:** Tenant organization root owning all business records.
- **Tenant Ownership:** Self (tenant root).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `name` | `VARCHAR(150)` | NO | — | Organization display name |
| `slug` | `VARCHAR(80)` | NO | — | UNIQUE; lowercase URL-safe identifier |
| `default_currency` | `CHAR(3)` | NO | `'USD'` | CHECK `^[A-Z]{3}$` |
| `timezone` | `VARCHAR(64)` | NO | `'UTC'` | IANA timezone string |
| `churn_inactivity_days` | `INTEGER` | NO | `90` | CHECK `> 0` (used by `FR-004`, `FR-036`) |
| `retention_days` | `INTEGER` | YES | `NULL` | Optional policy setting (CHECK `> 0`) |
| `is_active` | `BOOLEAN` | NO | `TRUE` | Soft deactivation flag |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Indexes:** `uq_organizations_slug` (UNIQUE on `slug`).
- **Business Rules:** Deleting an organization is restricted if child business records exist; soft-deactivate via `is_active = FALSE`.

---

### 3.2 `users` *(MVP Core)*
- **Purpose:** Platform user accounts capable of belonging to one or more organizations.
- **Tenant Ownership:** Global account linked to tenants via `organization_memberships`.

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `email` | `VARCHAR(255)` | NO | — | UNIQUE normalized lowercase |
| `full_name` | `VARCHAR(150)` | NO | — | Display name |
| `password_hash` | `TEXT` | NO | — | Argon2id hash (never plaintext) |
| `is_active` | `BOOLEAN` | NO | `TRUE` | Global account status |
| `last_login_at` | `TIMESTAMPTZ` | YES | `NULL` | UTC |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Indexes:** `uq_users_email` (UNIQUE on `email`).

---

### 3.3 `organization_memberships` *(MVP Core — Added for FR-002)*
- **Purpose:** Maps users to organizations with membership status.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `user_id` | `UUID` | NO | — | FK → `users(id)` ON DELETE RESTRICT |
| `status` | `VARCHAR(20)` | NO | `'active'` | CHECK IN (`'invited'`, `'active'`, `'suspended'`) |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints:** `uq_org_membership (organization_id, user_id)`.
- **Indexes:** `idx_org_memberships_user (user_id)`.

---

### 3.4 `roles` *(MVP Core)*
- **Purpose:** Reference catalog of RBAC roles (`org_admin`, `data_engineer`, `data_analyst`, `crm_manager`, `support_agent`, `marketing_analyst`, `viewer`).
- **Tenant Ownership:** Global system catalog.

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `name` | `VARCHAR(50)` | NO | — | UNIQUE role key |
| `description` | `TEXT` | NO | — | Human-readable purpose |
| `permissions_json` | `JSONB` | NO | `'[]'::jsonb` | Permission strings (e.g., `customers:read`) |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

---

### 3.5 `user_roles` *(MVP Core)*
- **Purpose:** Assigns roles to users within a specific organization.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `user_id` | `UUID` | NO | — | FK → `users(id)` ON DELETE RESTRICT |
| `role_id` | `UUID` | NO | — | FK → `roles(id)` ON DELETE RESTRICT |
| `assigned_by_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints:** `uq_user_roles (organization_id, user_id, role_id)`.
- **Tenant Integrity FK:** Composite FK `(organization_id, user_id)` → `organization_memberships(organization_id, user_id)`.

---

### 3.6 `source_systems` *(MVP Core)*
- **Purpose:** Registered external data sources per organization for lineage tracking.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `system_key` | `VARCHAR(64)` | NO | — | Lowercase slug (e.g., `shopify_web`) |
| `name` | `VARCHAR(120)` | NO | — | Display name |
| `system_type` | `VARCHAR(40)` | NO | — | CHECK IN (`'ecommerce'`, `'crm'`, `'pos'`, `'support'`, `'spreadsheet'`, `'billing'`, `'other'`) |
| `is_active` | `BOOLEAN` | NO | `TRUE` | Deactivating blocks new uploads |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints:** `uq_source_systems_org_key (organization_id, system_key)`, `uq_source_systems_id_org (id, organization_id)`.

---

### 3.7 `ingestion_batches` *(MVP Core)*
- **Purpose:** Tracks each file upload / ETL run, idempotency checksum, status, and data quality summary.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `source_system_id` | `UUID` | NO | — | Composite FK `(source_system_id, organization_id)` → `source_systems(id, organization_id)` |
| `uploaded_by_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `dataset_type` | `VARCHAR(40)` | NO | — | CHECK IN (`'customers'`, `'orders'`, `'order_items'`, `'transactions'`, `'support_tickets'`, `'interactions'`) |
| `original_filename` | `VARCHAR(255)` | NO | — | Sanitized filename |
| `file_checksum_sha256` | `CHAR(64)` | NO | — | Hex SHA-256 for duplicate-file detection |
| `status` | `VARCHAR(30)` | NO | `'pending'` | CHECK IN (`'pending'`, `'validating'`, `'processing'`, `'completed'`, `'completed_with_errors'`, `'failed'`) |
| `total_rows` | `INTEGER` | NO | `0` | CHECK `>= 0` |
| `loaded_rows` | `INTEGER` | NO | `0` | CHECK `>= 0` |
| `duplicate_rows` | `INTEGER` | NO | `0` | CHECK `>= 0` |
| `failed_rows` | `INTEGER` | NO | `0` | CHECK `>= 0` |
| `skipped_rows` | `INTEGER` | NO | `0` | CHECK `>= 0` |
| `quality_summary_json` | `JSONB` | NO | `'{}'::jsonb` | Completeness, validity, uniqueness metrics |
| `error_summary` | `TEXT` | YES | `NULL` | Batch-level failure reason (e.g., missing header) |
| `started_at` | `TIMESTAMPTZ` | YES | `NULL` | UTC |
| `completed_at` | `TIMESTAMPTZ` | YES | `NULL` | UTC |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints:** `uq_ingestion_batches_id_org (id, organization_id)`.
- **Indexes:** `idx_batches_org_status (organization_id, status, created_at DESC)`, `idx_batches_org_checksum (organization_id, source_system_id, file_checksum_sha256)`.

---

### 3.8 `ingestion_records` *(MVP Core)*
- **Purpose:** Staging table preserving raw source row payloads, validation outcome, and lineage back to resolved entities.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `batch_id` | `UUID` | NO | — | Composite FK `(batch_id, organization_id)` → `ingestion_batches(id, organization_id)` |
| `row_number` | `INTEGER` | NO | — | 1-based row number in source file |
| `record_hash` | `CHAR(64)` | NO | — | Hash of normalized key payload for intra-batch dedup |
| `raw_payload` | `JSONB` | NO | — | Preserved original source row |
| `validation_status` | `VARCHAR(20)` | NO | `'pending'` | CHECK IN (`'pending'`, `'valid'`, `'loaded'`, `'duplicate'`, `'failed'`, `'needs_review'`, `'skipped'`) |
| `error_code` | `VARCHAR(50)` | YES | `NULL` | Machine-readable failure code |
| `error_message` | `TEXT` | YES | `NULL` | Human-readable error description |
| `resolved_entity_type` | `VARCHAR(40)` | YES | `NULL` | e.g., `'customer'`, `'order'` |
| `resolved_entity_id` | `UUID` | YES | `NULL` | Linked target UUID |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints:** `uq_ingestion_records_batch_row (batch_id, row_number)`.
- **Indexes:** `idx_ingestion_records_batch_status (batch_id, validation_status)`, `idx_ingestion_records_org_hash (organization_id, record_hash)`.

---

### 3.9 `customers` *(MVP Core — Unified Golden Profile)*
- **Purpose:** Single unified internal customer entity per person/account within an organization.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK (internal unified ID) |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `full_name` | `VARCHAR(200)` | YES | `NULL` | Display name (never sole auto-merge key) |
| `first_name` | `VARCHAR(100)` | YES | `NULL` | Optional split name |
| `last_name` | `VARCHAR(100)` | YES | `NULL` | Optional split name |
| `primary_email` | `VARCHAR(255)` | YES | `NULL` | Normalized lowercase email |
| `primary_phone` | `VARCHAR(32)` | YES | `NULL` | Normalized E.164 phone |
| `country_code` | `CHAR(2)` | YES | `NULL` | ISO 3166-1 alpha-2 |
| `city` | `VARCHAR(100)` | YES | `NULL` | Optional city |
| `lifecycle_status` | `VARCHAR(20)` | NO | `'active'` | CHECK IN (`'active'`, `'inactive'`, `'merged'`, `'anonymized'`, `'archived'`) |
| `merged_into_customer_id` | `UUID` | YES | `NULL` | Self-FK `(merged_into_customer_id, organization_id)` → `customers(id, organization_id)` |
| `first_seen_at` | `TIMESTAMPTZ` | NO | `now()` | Earliest observed source timestamp |
| `last_activity_at` | `TIMESTAMPTZ` | YES | `NULL` | Latest order/interaction timestamp |
| `metadata_json` | `JSONB` | NO | `'{}'::jsonb` | Extensible non-PII custom attributes |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints:** `uq_customers_id_org (id, organization_id)`.
- **Indexes:** `idx_customers_org_status (organization_id, lifecycle_status)`, `idx_customers_org_email (organization_id, primary_email)`, `idx_customers_org_phone (organization_id, primary_phone)`, `idx_customers_org_name (organization_id, lower(full_name))`.
- **Business Rules:** When `lifecycle_status = 'merged'`, `merged_into_customer_id` MUST NOT be NULL and MUST NOT equal `id`.

---

### 3.10 `customer_identifiers` *(MVP Core)*
- **Purpose:** Maps multiple external source IDs, emails, and phones to a unified customer with provenance and verification metadata.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `customer_id` | `UUID` | NO | — | Composite FK `(customer_id, organization_id)` → `customers(id, organization_id)` |
| `source_system_id` | `UUID` | YES | `NULL` | Composite FK `(source_system_id, organization_id)` → `source_systems(id, organization_id)` (`NULL` for manual entry) |
| `identifier_type` | `VARCHAR(30)` | NO | — | CHECK IN (`'external_id'`, `'email'`, `'phone'`) |
| `raw_value` | `VARCHAR(255)` | NO | — | Original value as received |
| `normalized_value` | `VARCHAR(255)` | NO | — | Lowercased email, E.164 phone, or trimmed external ID |
| `is_verified` | `BOOLEAN` | NO | `FALSE` | Whether identifier is verified for deterministic matching |
| `match_method` | `VARCHAR(40)` | NO | `'manual_entry'` | CHECK IN (`'exact_external_id'`, `'normalized_email'`, `'normalized_phone'`, `'manual_review'`, `'manual_entry'`, `'initial_create'`) |
| `match_confidence` | `NUMERIC(5, 4)` | NO | `1.0000` | CHECK `BETWEEN 0.0000 AND 1.0000` |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints:** Partial unique index for `external_id`: `(organization_id, source_system_id, identifier_type, normalized_value)` WHERE `identifier_type = 'external_id'`.
- **Indexes:** `idx_cust_ident_lookup (organization_id, identifier_type, normalized_value)`, `idx_cust_ident_customer (customer_id)`.

---

### 3.11 `identity_match_reviews` *(MVP Core — Added for FR-027–FR-029)*
- **Purpose:** Manual review queue for uncertain or conflicting identity matches.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `primary_customer_id` | `UUID` | NO | — | Composite FK → `customers(id, organization_id)` |
| `candidate_customer_id` | `UUID` | YES | `NULL` | Composite FK → `customers(id, organization_id)` (or `NULL` if incoming record not yet materialized) |
| `ingestion_record_id` | `UUID` | YES | `NULL` | FK → `ingestion_records(id)` ON DELETE SET NULL |
| `review_type` | `VARCHAR(30)` | NO | — | CHECK IN (`'name_similarity'`, `'conflict'`, `'shared_unverified_contact'`, `'potential_duplicate'`) |
| `confidence_score` | `NUMERIC(5, 4)` | NO | `0.0000` | CHECK `BETWEEN 0 AND 1` |
| `match_reasons_json` | `JSONB` | NO | `'{}'::jsonb` | Conflicting/matching field details |
| `status` | `VARCHAR(20)` | NO | `'pending'` | CHECK IN (`'pending'`, `'approved_merge'`, `'rejected_distinct'`, `'deferred'`) |
| `reviewed_by_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `decision_reason` | `TEXT` | YES | `NULL` | Required on resolve |
| `reviewed_at` | `TIMESTAMPTZ` | YES | `NULL` | UTC |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Indexes:** `idx_match_reviews_org_status (organization_id, status, created_at)`.

---

### 3.12 `customer_merge_history` *(MVP Core — Added for FR-030)*
- **Purpose:** Append-oriented reversible audit record of every customer merge and unmerge decision.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `surviving_customer_id` | `UUID` | NO | — | Composite FK → `customers(id, organization_id)` |
| `merged_customer_id` | `UUID` | NO | — | Composite FK → `customers(id, organization_id)` |
| `review_id` | `UUID` | YES | `NULL` | FK → `identity_match_reviews(id)` ON DELETE SET NULL |
| `match_method` | `VARCHAR(40)` | NO | — | Reason/method used |
| `actor_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `reason` | `TEXT` | NO | — | Human or deterministic rationale |
| `snapshot_before_json` | `JSONB` | NO | — | Reassigned IDs & prior state needed to unmerge |
| `is_reversed` | `BOOLEAN` | NO | `FALSE` | TRUE after unmerge |
| `reversed_by_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `reversed_at` | `TIMESTAMPTZ` | YES | `NULL` | UTC |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Business Rules:** `surviving_customer_id != merged_customer_id`.

---

### 3.13 `orders` *(MVP Core)*
- **Purpose:** Consolidated order header records linked to unified customers.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `customer_id` | `UUID` | NO | — | Composite FK → `customers(id, organization_id)` |
| `source_system_id` | `UUID` | NO | — | Composite FK → `source_systems(id, organization_id)` |
| `external_order_id` | `VARCHAR(120)` | NO | — | Source system order identifier |
| `order_status` | `VARCHAR(30)` | NO | — | CHECK IN (`'pending'`, `'paid'`, `'fulfilled'`, `'cancelled'`, `'refunded'`, `'partially_refunded'`) |
| `currency_code` | `CHAR(3)` | NO | — | CHECK `^[A-Z]{3}$` |
| `subtotal_amount` | `NUMERIC(14, 2)` | NO | `0.00` | CHECK `>= 0` |
| `discount_amount` | `NUMERIC(14, 2)` | NO | `0.00` | CHECK `>= 0` |
| `tax_amount` | `NUMERIC(14, 2)` | NO | `0.00` | CHECK `>= 0` |
| `total_amount` | `NUMERIC(14, 2)` | NO | `0.00` | CHECK `>= 0` |
| `ordered_at` | `TIMESTAMPTZ` | NO | — | UTC order timestamp |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints:** `uq_orders_source_ext (organization_id, source_system_id, external_order_id)`, `uq_orders_id_org (id, organization_id)`.
- **Indexes:** `idx_orders_org_customer_date (organization_id, customer_id, ordered_at DESC)`, `idx_orders_org_date (organization_id, ordered_at DESC)`.

---

### 3.14 `order_items` *(MVP Core)*
- **Purpose:** Line-item detail for each order.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `order_id` | `UUID` | NO | — | Composite FK → `orders(id, organization_id)` ON DELETE RESTRICT |
| `sku` | `VARCHAR(100)` | YES | `NULL` | Product SKU |
| `product_name` | `VARCHAR(255)` | NO | — | Item title |
| `category` | `VARCHAR(100)` | YES | `NULL` | Product category |
| `quantity` | `INTEGER` | NO | — | CHECK `> 0` |
| `currency_code` | `CHAR(3)` | NO | — | CHECK `^[A-Z]{3}$` |
| `unit_price` | `NUMERIC(14, 2)` | NO | — | CHECK `>= 0` |
| `line_total` | `NUMERIC(14, 2)` | NO | — | CHECK `>= 0` |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Indexes:** `idx_order_items_order (order_id)`.

---

### 3.15 `transactions` *(MVP Core)*
- **Purpose:** Financial payments, captures, refunds, and chargebacks tied to orders/customers.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `customer_id` | `UUID` | NO | — | Composite FK → `customers(id, organization_id)` |
| `order_id` | `UUID` | YES | `NULL` | Composite FK → `orders(id, organization_id)` |
| `source_system_id` | `UUID` | NO | — | Composite FK → `source_systems(id, organization_id)` |
| `external_transaction_id` | `VARCHAR(120)` | NO | — | Idempotency key per org+source |
| `transaction_type` | `VARCHAR(20)` | NO | — | CHECK IN (`'payment'`, `'refund'`, `'chargeback'`, `'adjustment'`) |
| `status` | `VARCHAR(20)` | NO | — | CHECK IN (`'succeeded'`, `'pending'`, `'failed'`) |
| `currency_code` | `CHAR(3)` | NO | — | CHECK `^[A-Z]{3}$` |
| `amount` | `NUMERIC(14, 2)` | NO | — | CHECK `>= 0` (type dictates sign in CLV queries) |
| `occurred_at` | `TIMESTAMPTZ` | NO | — | UTC |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints:** `uq_tx_source_ext (organization_id, source_system_id, external_transaction_id)`.
- **Indexes:** `idx_tx_org_customer_date (organization_id, customer_id, occurred_at DESC)`.

---

### 3.16 `audit_logs` *(MVP Core — Immutable Append-Only)*
- **Purpose:** Immutable audit trail of authentication, role, ingestion, merge/unmerge, settings, and privacy events.
- **Tenant Ownership:** `organization_id` (nullable only for pre-org global auth events like failed unknown login).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | YES | `NULL` | FK → `organizations(id)` ON DELETE RESTRICT |
| `actor_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `action` | `VARCHAR(80)` | NO | — | e.g., `customer.merged`, `batch.created`, `auth.login` |
| `resource_type` | `VARCHAR(60)` | NO | — | e.g., `customer`, `ingestion_batch` |
| `resource_id` | `UUID` | YES | `NULL` | Target entity UUID |
| `request_id` | `VARCHAR(64)` | YES | `NULL` | Correlation ID |
| `metadata_json` | `JSONB` | NO | `'{}'::jsonb` | Redacted context only — no secrets/passwords |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Indexes:** `idx_audit_logs_org_time (organization_id, created_at DESC)`, `idx_audit_logs_resource (resource_type, resource_id)`.
- **Business Rules:** Application role has INSERT/SELECT only—no UPDATE or DELETE endpoints.

---

### 3.17 `customer_segments` *(Active — Evolved in `0008_phase8_segments_lifecycle`)*
- **Purpose:** Unified versioned customer segment snapshots supporting all four segment types (`ml_kmeans`, `rfm`, `rule`, `static`). See [PHASE_8_SEGMENTATION_ARCHITECTURE.md](../phase-8/PHASE_8_SEGMENTATION_ARCHITECTURE.md) and [PHASE_8_SEGMENT_LIFECYCLE.md](../phase-8/PHASE_8_SEGMENT_LIFECYCLE.md) for full DDL, CHECKs, and snapshot lifecycle.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`. `customer360_app` granted `SELECT, INSERT, UPDATE` only (no `DELETE`).
- **Key Columns:** `id`, `organization_id`, `model_id` (nullable UUID; composite FK → `ml_models`, **required** iff `segment_type = 'ml_kmeans'`), `segment_type` (`ml_kmeans`, `rfm`, `rule`, `static`), `segment_key` (`VARCHAR(64)`), `display_name`, `description`, `definition_json` (`JSONB` object CHECK), `segment_profile_json` (`JSONB`), `currency_code` (`CHAR(3)`, required for `rfm`), `snapshot_version` (`INT >= 1`), `is_current` (`BOOLEAN`), `is_active` (`BOOLEAN`), `lifecycle_status` (`draft`, `active`, `archived`), `member_count` (`INT >= 0`), `last_refreshed_at`, `created_by_user_id`, `updated_by_user_id`, `created_at`, `updated_at`.
- **NULL-Safe Partial Unique Indexes:**
  - `uq_customer_segments_org_model_key_ml (organization_id, model_id, segment_key) WHERE model_id IS NOT NULL`
  - `uq_customer_segments_org_key_current_nonml (organization_id, segment_key) WHERE model_id IS NULL AND is_current = true`
  - `uq_customer_segments_org_key_ver_nonml (organization_id, segment_key, snapshot_version) WHERE model_id IS NULL`
- **Indexes:** `idx_customer_segments_org_model`, `idx_customer_segments_org_type_current`, `idx_customer_segments_org_key_ver`.

---

### 3.18 `customer_segment_members` *(Active — Evolved in `0008_phase8_segments_lifecycle`)*
- **Purpose:** Historical immutable membership snapshots mapping canonical customers to versioned ML, RFM, rule, or static segments (`removed_at` & `is_current` preserve full history without SQL `DELETE`).
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`. `customer360_app` granted `SELECT, INSERT, UPDATE` only (no `DELETE`).
- **Key Columns:** `id`, `organization_id`, `segment_id` (composite FK → `customer_segments`), `model_id` (nullable; composite FK → `ml_models`, **required** iff `source_type = 'ml_kmeans'`), `customer_id` (composite FK → `customers`), `snapshot_version` (`INT >= 1`), `is_current` (`BOOLEAN`), `removed_at` (`TIMESTAMPTZ`, `NULL` when `is_current = true`), `source_type` (`ml_kmeans`, `rfm`, `rule`, `static`), `added_by_user_id`, `assignment_metadata_json` (`JSONB`), `assigned_at`.
- **NULL-Safe Partial Unique Indexes:**
  - `uq_segment_member_org_model_cust_ml (organization_id, model_id, customer_id) WHERE model_id IS NOT NULL`
  - `uq_segment_member_org_seg_cust_current_nonml (organization_id, segment_id, customer_id) WHERE model_id IS NULL AND is_current = true`
- **Indexes:** `idx_segment_members_org_segment`, `idx_segment_members_org_seg_current`, `idx_segment_members_org_customer_time`.

---

### 3.19 `support_tickets` *(Active — Migration `0010_phase8_support_tickets`)*
- **Purpose:** Tenant-scoped operational support tickets linked to canonical customers with sequential org-scoped `ticket_number`, controlled status lifecycle, optimistic locking (`version`), and ingestion provenance.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`, `customer360_app` granted `SELECT, INSERT, UPDATE` only (no `DELETE`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `customer_id` | `UUID` | NO | — | Composite FK → `customers(id, organization_id)` ON DELETE RESTRICT |
| `ticket_number` | `VARCHAR(40)` | NO | — | Org-scoped `UNIQUE (organization_id, ticket_number)` (`SUP-000001`) |
| `subject` | `VARCHAR(255)` | NO | — | Short subject line |
| `description` | `TEXT` | YES | `NULL` | Issue details (omitted from audit logs & events) |
| `category` | `VARCHAR(32)` | NO | `'general'` | CHECK IN (`'general'`, `'billing'`, `'technical'`, `'account'`, `'onboarding'`, `'product'`, `'order'`, `'feedback'`, `'other'`) |
| `priority` | `VARCHAR(16)` | NO | `'medium'` | CHECK IN (`'low'`, `'medium'`, `'high'`, `'urgent'`) |
| `status` | `VARCHAR(20)` | NO | `'open'` | CHECK IN (`'open'`, `'in_progress'`, `'pending'`, `'resolved'`, `'closed'`) |
| `channel` | `VARCHAR(32)` | YES | `NULL` | e.g., `'email'`, `'chat'`, `'phone'` |
| `assigned_to_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL (active org member verified in service) |
| `created_by_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `source_system_id` | `UUID` | YES | `NULL` | Composite FK → `source_systems(id, organization_id)` ON DELETE RESTRICT |
| `source_record_id` | `VARCHAR(120)` | YES | `NULL` | External ticket ID for idempotent ingestion |
| `provenance_json` | `JSONB` | NO | `'{}'::jsonb` | CHECK `jsonb_typeof = 'object'` |
| `version` | `INTEGER` | NO | `1` | CHECK `>= 1` (optimistic concurrency) |
| `opened_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `resolved_at` | `TIMESTAMPTZ` | YES | `NULL` | Required when `status = 'resolved'`; `>= opened_at` |
| `closed_at` | `TIMESTAMPTZ` | YES | `NULL` | Required when `status = 'closed'`; `>= opened_at` |
| `resolution_summary` | `TEXT` | YES | `NULL` | Required via `/resolve`; cleared on `/reopen` |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints / Indexes:** `uq_support_tickets_id_org`, `uq_support_tickets_org_num`, partial unique `uq_support_tickets_source_ext`, `idx_support_tickets_org_cust_opened`, `idx_support_tickets_org_status_prio_opened`, `idx_support_tickets_org_assigned_status`, `idx_support_tickets_org_cat_opened`.

---

### 3.20 `interactions` *(Active — Migration `0009_phase8_interactions`)*
- **Purpose:** Omni-channel customer interactions and notes with explicit `workspace` vs `internal_note` visibility isolation. Structured feedback/ratings live in `customer_feedback`.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`, `customer360_app` granted `SELECT, INSERT, UPDATE` only (no `DELETE`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `customer_id` | `UUID` | NO | — | Composite FK → `customers(id, organization_id)` ON DELETE RESTRICT |
| `interaction_type` | `VARCHAR(32)` | NO | — | CHECK IN (`'call'`, `'email'`, `'meeting'`, `'website_activity'`, `'app_activity'`, `'sales_interaction'`, `'support_interaction'`, `'note'`, `'feedback'`) |
| `channel` | `VARCHAR(32)` | YES | `NULL` | Channel label |
| `subject` | `VARCHAR(255)` | YES | `NULL` | Concise summary |
| `description` | `TEXT` | YES | `NULL` | Body/note text (omitted from audit logs) |
| `visibility` | `VARCHAR(20)` | NO | `'workspace'` | CHECK IN (`'workspace'`, `'internal_note'`) |
| `direction` | `VARCHAR(16)` | YES | `NULL` | CHECK IN (`'inbound'`, `'outbound'`, `'internal'`) |
| `occurred_at` | `TIMESTAMPTZ` | NO | — | UTC |
| `created_by_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `owner_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `source_system_id` | `UUID` | YES | `NULL` | Composite FK → `source_systems(id, organization_id)` ON DELETE RESTRICT |
| `source_record_id` | `VARCHAR(120)` | YES | `NULL` | External interaction ID for idempotent ingestion |
| `support_ticket_id` | `UUID` | YES | `NULL` | Composite FK → `support_tickets(id, organization_id)` ON DELETE RESTRICT *(Migration `0010`)* |
| `provenance_json` | `JSONB` | NO | `'{}'::jsonb` | CHECK `jsonb_typeof = 'object'` |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints / Indexes:** `uq_interactions_id_org (id, organization_id)`, partial unique `uq_interactions_source_ext (organization_id, source_system_id, source_record_id)`.
- **Indexes:** `idx_interactions_org_cust_time`, `idx_interactions_org_type_time`, `idx_interactions_org_vis_time`, `idx_interactions_org_owner_time`.

---

### 3.21 `campaigns` *(Active — Migration `0011_phase8_campaigns`)*
- **Purpose:** Tenant-scoped operational campaign metadata and lifecycle tracking (no outbound sending, no scheduler, no attribution windows).
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`, `customer360_app` granted `SELECT, INSERT, UPDATE` only (no `DELETE`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `campaign_code` | `VARCHAR(40)` | NO | — | Org-scoped `UNIQUE (organization_id, campaign_code)` (`CMP-000001`) |
| `name` | `VARCHAR(160)` | NO | — | Campaign title |
| `description` | `TEXT` | YES | `NULL` | Optional notes |
| `campaign_type` | `VARCHAR(32)` | NO | `'email'` | CHECK IN (`'email'`, `'sms'`, `'push'`, `'in_app'`, `'web'`, `'direct_mail'`, `'multi_channel'`, `'other'`) |
| `objective` | `VARCHAR(32)` | NO | `'retention'` | CHECK IN (`'acquisition'`, `'activation'`, `'retention'`, `'win_back'`, `'cross_sell'`, `'upsell'`, `'feedback'`, `'announcement'`, `'other'`) |
| `status` | `VARCHAR(20)` | NO | `'draft'` | CHECK IN (`'draft'`, `'active'`, `'paused'`, `'completed'`, `'archived'`) |
| `owner_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `created_by_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `source_system_id` | `UUID` | YES | `NULL` | Composite FK → `source_systems(id, organization_id)` ON DELETE RESTRICT |
| `source_record_id` | `VARCHAR(120)` | YES | `NULL` | External campaign ID (paired with `source_system_id`) |
| `target_segment_id` | `UUID` | YES | `NULL` | Composite FK → `customer_segments(id, organization_id)` ON DELETE RESTRICT |
| `target_segment_snapshot_version` | `INTEGER` | YES | `NULL` | CHECK `IS NULL OR >= 1` |
| `audience_snapshot_version` | `INTEGER` | NO | `0` | CHECK `>= 0` |
| `audience_member_count` | `INTEGER` | NO | `0` | CHECK `>= 0` |
| `audience_published_at` | `TIMESTAMPTZ` | YES | `NULL` | UTC timestamp of latest frozen snapshot |
| `start_at` | `TIMESTAMPTZ` | YES | `NULL` | Metadata only (no scheduler) |
| `end_at` | `TIMESTAMPTZ` | YES | `NULL` | Metadata only; CHECK `>= start_at` |
| `activated_at` | `TIMESTAMPTZ` | YES | `NULL` | UTC |
| `paused_at` | `TIMESTAMPTZ` | YES | `NULL` | UTC |
| `completed_at` | `TIMESTAMPTZ` | YES | `NULL` | UTC |
| `archived_at` | `TIMESTAMPTZ` | YES | `NULL` | UTC |
| `version` | `INTEGER` | NO | `1` | CHECK `>= 1` (optimistic concurrency) |
| `metadata_json` | `JSONB` | NO | `'{}'::jsonb` | CHECK `jsonb_typeof = 'object'` |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints / Indexes:** `uq_campaigns_id_org`, `uq_campaigns_org_code`, partial unique `uq_campaigns_source_ext`, `idx_campaigns_org_status_created`, `idx_campaigns_org_type_status`, `idx_campaigns_org_owner`.

---

### 3.22 `campaign_events` *(Active — Migration `0011_phase8_campaigns` — Append-Only)*
- **Purpose:** Append-only customer-level campaign engagement events (`sent`, `delivered`, `opened`, `clicked`, `bounced`, `unsubscribed`, `converted`).
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`, `customer360_app` granted **`SELECT, INSERT` ONLY** (no `UPDATE`, no `DELETE`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | PK |
| `organization_id` | `UUID` | NO | — | FK → `organizations(id)` ON DELETE RESTRICT |
| `campaign_id` | `UUID` | NO | — | Composite FK → `campaigns(id, organization_id)` ON DELETE RESTRICT |
| `customer_id` | `UUID` | YES | `NULL` | Composite FK → `customers(id, organization_id)` ON DELETE RESTRICT |
| `event_type` | `VARCHAR(24)` | NO | — | CHECK IN (`'sent'`, `'delivered'`, `'opened'`, `'clicked'`, `'bounced'`, `'unsubscribed'`, `'converted'`) |
| `occurred_at` | `TIMESTAMPTZ` | NO | — | UTC |
| `source` | `VARCHAR(24)` | NO | `'manual_api'` | CHECK IN (`'manual_api'`, `'ingestion_upload'`) |
| `source_system_id` | `UUID` | YES | `NULL` | Composite FK → `source_systems(id, organization_id)` ON DELETE RESTRICT |
| `external_event_id` | `VARCHAR(120)` | YES | `NULL` | External event ID for dedup & conflict detection |
| `ingestion_batch_id` | `UUID` | YES | `NULL` | Composite FK → `ingestion_batches(id, organization_id)` ON DELETE RESTRICT |
| `metadata_json` | `JSONB` | NO | `'{}'::jsonb` | CHECK `jsonb_typeof = 'object'` |
| `created_by_user_id` | `UUID` | YES | `NULL` | FK → `users(id)` ON DELETE SET NULL |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | UTC |

- **Unique Constraints / Indexes:** NULL-safe partial unique `uq_camp_events_source_ext`, `uq_camp_events_org_camp_ext`, `idx_camp_events_org_camp_type_time`, `idx_camp_events_org_cust_time`.

---

### 3.23 `ml_models` *(Active — Migration `0006_phase7_ml_registry` — Added for FR-041)*
- **Purpose:** Organization-scoped ML model registry storing metadata, lifecycle state, provenance, metrics, and private artifact metadata references (zero model binaries in PostgreSQL). Full DDL and CHECK constraints are documented in [PHASE_7_ML_DATABASE_PERSISTENCE.md](../phase-7/PHASE_7_ML_DATABASE_PERSISTENCE.md).
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`.
- **Key Columns:** `id`, `organization_id`, `model_type` (`kmeans_segmentation`, `churn_classification`, `purchase_propensity`, `value_regression`), `model_name`, `version`, `algorithm`, `status` (`not_started`, `insufficient_data`, `training`, `trained`, `failed`, `retired`), `is_active`, `dataset_provenance` (`production`, `synthetic_test`, `benchmark`), `dataset_reference`, `feature_schema_version`, `feature_definitions_version`, `label_definition_version`, `training_config_version`, `random_seed`, `training_window_start`, `training_window_end`, `training_cutoff`, `currency_code` (required for `value_regression`), `hyperparameters_json`, `evaluation_metrics_json`, `error_metadata_json`, sample counts, `artifact_key`, `artifact_checksum_sha256`, `artifact_size_bytes`, `serializer`, `created_by_user_id`, `trained_at`, `activated_at`, `retired_at`, `created_at`, `updated_at`.
- **Unique Constraints:** `uq_ml_models_id_org (id, organization_id)`, `uq_ml_models_org_type_ver (organization_id, model_type, version)`.
- **Partial Unique Index:** `uq_ml_models_active_org_type (organization_id, model_type) WHERE is_active = true`.
- **Key CHECKs:** `is_active = FALSE OR (status = 'trained' AND dataset_provenance = 'production' AND activated_at IS NOT NULL)`, `status <> 'retired' OR is_active = FALSE`, complete artifact triplet when `artifact_key IS NOT NULL`, ISO 4217 `currency_code` required for `value_regression`.

---

### 3.24 `customer_predictions` *(Active — Migration `0006_phase7_ml_registry` — Append-Only)*
- **Purpose:** Append-only history of **supervised** ML predictions per customer (`customer360_app` granted `SELECT, INSERT` ONLY). Unsupervised segment assignments live in `customer_segments` / `customer_segment_members`.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`.
- **Key Columns:** `id`, `organization_id`, `customer_id` (composite FK → `customers`), `model_id` (composite FK → `ml_models`), `model_type` (`churn_classification`, `purchase_propensity`, `value_regression`), `model_version`, `prediction_type` (`churn_probability`, `purchase_propensity`, `predicted_clv`), `prediction_value` (`NUMERIC(14,4)`), `prediction_probability` (`NUMERIC(6,5)` CHECK `[0,1]`), `prediction_horizon_days` (CHECK `> 0`), `currency_code` (required for `predicted_clv`), `risk_band`, `feature_schema_version`, `label_definition_version`, `idempotency_key`, `prediction_metadata_json`, `predicted_at`, `created_at`.
- **Indexes:** partial unique `uq_customer_predictions_org_idemp (organization_id, idempotency_key) WHERE idempotency_key IS NOT NULL`, plus `(organization_id, customer_id, predicted_at DESC)`, `(organization_id, model_id, predicted_at DESC)`, `(organization_id, model_type, predicted_at DESC)`.

---

### 3.25 `followups` *(Active — Migration `0009_phase8_interactions`)*
- **Purpose:** Tenant-scoped customer follow-up tasks linked to canonical customers and optional interactions.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`, `SELECT, INSERT, UPDATE` only (no `DELETE`).
- **Key Columns:** `id`, `organization_id`, `customer_id` (composite FK → `customers`), `interaction_id` (nullable composite FK → `interactions`), `title`, `description`, `due_at`, `assigned_to_user_id`, `created_by_user_id`, `status` (`pending`, `in_progress`, `completed`, `cancelled`), `priority` (`low`, `medium`, `high`, `urgent`), `completed_at` (required when `status = 'completed'`), `created_at`, `updated_at`.
- **Indexes:** `idx_followups_org_status_due`, `idx_followups_org_cust_due`, `idx_followups_org_assigned_status`.

---

### 3.26 `customer_feedback` *(Active — Migration `0009_phase8_interactions`)*
- **Purpose:** Structured customer feedback, CSAT/CES/surveys/reviews, and integer NPS (`0–10`) responses.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`, `SELECT, INSERT, UPDATE` only (no `DELETE`).
- **Key Columns:** `id`, `organization_id`, `customer_id` (composite FK → `customers`), `interaction_id` (nullable composite FK → `interactions`), `feedback_type` (`nps`, `csat`, `ces`, `survey`, `review`, `general`), `rating_scale` (`0-10`, `1-5`, `1-7`, `1-10`), `score` (`NUMERIC(4,2)`), `nps_category` (`detractor`, `passive`, `promoter`), `feedback_text`, `feedback_source`, `collected_at`, `created_by_user_id`, `source_system_id`, `source_record_id`, `provenance_json`, `created_at`.
- **Unique Constraints / Indexes:** `uq_customer_feedback_id_org`, partial unique `uq_feedback_interaction (organization_id, interaction_id)`, partial unique `uq_feedback_source_ext (organization_id, source_system_id, source_record_id)`, `idx_feedback_org_cust_time`, `idx_feedback_org_type_time`.

---

### 3.27 `support_ticket_events` *(Active — Migration `0010_phase8_support_tickets` — Append-Only)*
- **Purpose:** Append-only lifecycle history for support tickets (`created`, `imported`, `status_changed`, `priority_changed`, `category_changed`, `assigned`, `unassigned`, `updated`, `resolved`, `reopened`, `closed`).
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`, `customer360_app` granted **`SELECT, INSERT` ONLY** (no `UPDATE`, no `DELETE`).
- **Key Columns:** `id`, `organization_id`, `support_ticket_id` (composite FK → `support_tickets`), `actor_user_id`, `event_type`, `previous_value_json`, `new_value_json`, `metadata_json`, `created_at`.
- **Indexes:** `idx_ticket_events_org_ticket_time (organization_id, support_ticket_id, created_at DESC)`.

---

### 3.28 `campaign_audience_members` *(Active — Migration `0011_phase8_campaigns`)*
- **Purpose:** Immutable versioned audience snapshots mapping canonical customers to a specific campaign snapshot version (`segment_snapshot` or `static_list`). Never silently shifts when live `customer_segments` refresh.
- **Tenant Ownership:** `organization_id` (FK → `organizations.id`), `ENABLE` + `FORCE ROW LEVEL SECURITY`, `customer360_app` granted `SELECT, INSERT, UPDATE` only (no `DELETE`).
- **Key Columns:** `id`, `organization_id`, `campaign_id` (composite FK → `campaigns`), `customer_id` (composite FK → `customers`), `source_segment_id` (nullable composite FK → `customer_segments`), `source_segment_snapshot_version`, `audience_snapshot_version` (`INT >= 1`), `is_current` (`BOOLEAN`), `source_type` (`segment_snapshot`, `static_list`), `provenance_json` (`JSONB` object CHECK), `created_by_user_id`, `snapshotted_at`.
- **Unique Constraints / Indexes:** `uq_camp_aud_org_camp_ver_cust`, `idx_camp_aud_org_camp_curr`, `idx_camp_aud_org_camp_ver`, `idx_camp_aud_org_cust`.

---

## 4. Circular & Self-Reference Review

- `customers.merged_into_customer_id` → `customers.id`: valid nullable self-reference with CHECK `merged_into_customer_id IS NULL OR merged_into_customer_id <> id`.
- No circular mandatory (`NOT NULL`) foreign key chains exist across tables. Insertion order follows a strict DAG:
  1. `organizations`, `users`, `roles`
  2. `organization_memberships`, `user_roles`, `source_systems`, `ml_models`, `campaigns`, `customer_segments`
  3. `ingestion_batches`, `customers`
  4. `ingestion_records`, `customer_identifiers`, `orders`, `support_tickets`, `interactions`, `customer_segment_members`, `campaign_audience_members`, `campaign_events`, `customer_predictions`
  5. `identity_match_reviews`, `customer_merge_history`, `order_items`, `transactions`, `audit_logs`

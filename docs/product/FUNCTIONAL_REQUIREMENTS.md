# Functional Requirements Specification

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.1.0 (Phase 0 Foundation)  
**Priority Scale:** `Must Have` | `Should Have` | `Could Have`  
**Status:** All requirements below are **Planned** (not implemented in Phase 0).

---

## Summary Table

| Domain | Requirement IDs | Target Release |
|---|---|---|
| A. Organization Management | `FR-001` – `FR-004` | MVP (`FR-001`–`FR-003`), Phase 8/9 (`FR-004`) |
| B. User Management | `FR-005` – `FR-008` | MVP (`FR-005`–`FR-007`), Phase 9 (`FR-008`) |
| C. Customer Management | `FR-009` – `FR-013` | MVP |
| D. Data Integration | `FR-014` – `FR-022` | MVP |
| E. Identity Resolution | `FR-023` – `FR-030` | MVP |
| F. Analytics | `FR-031` – `FR-037` | MVP (`FR-031`–`FR-034`), Phase 6 (`FR-035`–`FR-037`) |
| G. Customer Intelligence | `FR-038` – `FR-041` | Phase 7 |
| H. Customer Experience | `FR-042` – `FR-045` | Phase 8 |
| I. Administration | `FR-046` – `FR-049` | MVP (`FR-046`), Phase 9 (`FR-047`–`FR-049`) |

---

## A. Organization Management

### FR-001 — Organization Creation
- **Description:** Allow an authenticated or onboarding user to create a new tenant organization with a unique slug, name, default currency (ISO 4217), and timezone.
- **Priority:** Must Have
- **Expected Behavior:** Creating an organization creates an `organizations` record, assigns the creator the `org_admin` role in `user_roles`, creates an `organization_memberships` record, and writes an audit log entry.
- **Related Module:** Organization & Tenant Management
- **Acceptance Criteria:**
  - Unique organization slug is enforced; duplicates return HTTP `409 Conflict`.
  - Default currency must be a valid 3-letter uppercase ISO 4217 code (e.g., `USD`, `INR`).
  - Creator automatically receives `org_admin` membership within the same DB transaction.
- **Dependencies:** `FR-005`, `FR-046`

### FR-002 — Organization Membership Management
- **Description:** Enable organization administrators to add, list, update status of, and remove member users within their organization.
- **Priority:** Must Have
- **Expected Behavior:** Memberships track `active`, `invited`, or `suspended` status per `(organization_id, user_id)`.
- **Related Module:** Organization & Tenant Management
- **Acceptance Criteria:**
  - Only `org_admin` can add, suspend, or remove members.
  - Suspended members cannot access organization endpoints even with an unexpired token.
  - An organization cannot remove or demote its last active `org_admin`.
- **Dependencies:** `FR-001`, `FR-005`, `FR-007`

### FR-003 — Organization-Specific Data Ownership & Tenant Isolation
- **Description:** Ensure every customer, source, ingestion batch, order, transaction, interaction, ticket, segment, prediction, and audit record is explicitly owned by one `organization_id` and isolated from all other organizations.
- **Priority:** Must Have
- **Expected Behavior:** The API derives the active tenant from the authenticated user's verified membership/token context and never trusts an unvalidated `organization_id` supplied in request bodies or query parameters.
- **Related Module:** Organization & Tenant Management / Security
- **Acceptance Criteria:**
  - Accessing a resource ID belonging to another organization returns HTTP `404 Not Found` or `403 Forbidden` with zero data leaked.
  - Composite foreign keys or service/DB checks prevent linking records across organizations (e.g., an order in Org A cannot reference a customer in Org B).
- **Dependencies:** `FR-001`, `FR-006`

### FR-004 — Organization Settings Management
- **Description:** Allow organization admins to configure operational preferences such as default currency, churn inactivity threshold (days), and data retention period.
- **Priority:** Should Have
- **Expected Behavior:** Settings are validated and persisted per organization, driving analytics windows and retention indicators.
- **Related Module:** Administration / Organization Management
- **Acceptance Criteria:**
  - Churn inactivity threshold must be a positive integer (e.g., 30–730 days).
  - Changes are recorded in `audit_logs`.
- **Dependencies:** `FR-001`, `FR-007`, `FR-046`

---

## B. User Management

### FR-005 — User Registration
- **Description:** Register a new user account with email, full name, and strong password.
- **Priority:** Must Have
- **Expected Behavior:** Emails are normalized (lowercase, trimmed), password policy is enforced, and password hashes are generated using Argon2id.
- **Related Module:** Identity & Auth
- **Acceptance Criteria:**
  - Duplicate email returns HTTP `409 Conflict`.
  - Plaintext password is never logged, returned, or stored.
  - Weak passwords failing configured policy return HTTP `422 Unprocessable Entity`.
- **Dependencies:** None

### FR-006 — User Authentication
- **Description:** Authenticate users via email and password, issue short-lived JWT access tokens and refresh tokens, support token refresh, and support logout/revocation.
- **Priority:** Must Have
- **Expected Behavior:** Failed logins return generic error messages to prevent account enumeration; tokens include `sub`, `org_id` (active org), `exp`, `iat`, `jti`, and token type.
- **Related Module:** Identity & Auth
- **Acceptance Criteria:**
  - Valid credentials return access + refresh tokens and user summary.
  - Invalid/expired/tampered tokens return HTTP `401 Unauthorized`.
  - Logout invalidates/revokes the refresh session.
- **Dependencies:** `FR-005`

### FR-007 — Role-Based Authorization (RBAC)
- **Description:** Enforce role-based access control across all protected endpoints using system roles (`org_admin`, `data_engineer`, `data_analyst`, `crm_manager`, `support_agent`, `marketing_analyst`, `viewer`).
- **Priority:** Must Have
- **Expected Behavior:** FastAPI dependencies validate both authentication and required role before executing service logic.
- **Related Module:** Identity & Auth
- **Acceptance Criteria:**
  - Unauthorized role requests return HTTP `403 Forbidden`.
  - Unauthenticated requests return HTTP `401 Unauthorized`.
  - Frontend navigation hides restricted controls, while backend remains the sole authority.
- **Dependencies:** `FR-002`, `FR-006`

### FR-008 — Granular User Permission Management
- **Description:** Support fine-grained permission mappings per role (e.g., `customers:read`, `customers:write`, `imports:create`, `identity:review`, `audit:read`).
- **Priority:** Should Have
- **Expected Behavior:** Endpoints check logical permissions mapped to roles, enabling future custom roles without rewriting endpoint guards.
- **Related Module:** Identity & Auth / Administration
- **Acceptance Criteria:**
  - Permission catalog is centrally defined and version-controlled.
  - Denied permission checks are logged without exposing sensitive payloads.
- **Dependencies:** `FR-007`

---

## C. Customer Management

### FR-009 — Customer Creation and Updates
- **Description:** Create and update unified customer records manually (e.g., primary name, primary email, primary phone, lifecycle status, country, metadata) within the active organization.
- **Priority:** Must Have
- **Expected Behavior:** Validates field formats, normalizes email/phone, stores optional linked identifier provenance as `manual_entry`, and writes an audit log.
- **Related Module:** Customer Management
- **Acceptance Criteria:**
  - Creating a customer assigns a UUID primary key and `organization_id`.
  - Updates enforce allowed fields and reject cross-org edits.
  - Invalid email or phone formats fail validation with HTTP `422`.
- **Dependencies:** `FR-003`, `FR-007`, `FR-024`, `FR-025`

### FR-010 — Customer Search, Filtering, and Pagination
- **Description:** Search customers by name, normalized email, normalized phone, or external source ID with pagination, sorting, and status filters.
- **Priority:** Must Have
- **Expected Behavior:** Uses parameterized SQLAlchemy queries and indexes; enforces max page size (e.g., 100).
- **Related Module:** Customer Management
- **Acceptance Criteria:**
  - Search returns only active/non-merged (or explicitly requested) customers in the caller's organization.
  - Pagination returns `items`, `total`, `page`, `page_size`, `total_pages`.
  - Malicious input (e.g., SQL injection payloads) is treated strictly as literal text.
- **Dependencies:** `FR-003`, `FR-009`

### FR-011 — Unified Customer Profile Retrieval
- **Description:** Return a consolidated Customer 360 profile view combining core attributes, linked source identifiers, order/spend summary, and recent activity.
- **Priority:** Must Have
- **Expected Behavior:** Aggregates data strictly for the requested unified `customer_id` within the active organization.
- **Related Module:** Customer Management
- **Acceptance Criteria:**
  - Returns core profile fields, list of `customer_identifiers`, summary metrics (order count, total spend by currency, AOV, last order date), and recent timeline items.
  - Merged customer IDs return a redirect/reference indicator (`merged_into_customer_id`) or follow documented resolution behavior.
- **Dependencies:** `FR-003`, `FR-009`, `FR-012`, `FR-013`

### FR-012 — Customer Identifier Management
- **Description:** View, add, verify, or unlink external identifiers (`email`, `phone`, `external_id`) linked to a unified customer with source provenance.
- **Priority:** Must Have
- **Expected Behavior:** Every identifier records `source_system_id`, `identifier_type`, `raw_value`, `normalized_value`, `is_verified`, `match_method`, and `match_confidence`.
- **Related Module:** Customer Management / Identity Resolution
- **Acceptance Criteria:**
  - Adding an identifier already verified on another active customer triggers a conflict error or review queue item instead of silent overwrite.
  - Unlinking requires appropriate role and records an audit event.
- **Dependencies:** `FR-003`, `FR-009`, `FR-014`

### FR-013 — Customer Activity Timeline
- **Description:** Display a chronological, paginated timeline of a customer's key MVP events (orders, transactions, ingestion updates, identity merges).
- **Priority:** Must Have
- **Expected Behavior:** Returns events sorted descending by `occurred_at` with event type, timestamp, source system, and concise summary payload.
- **Related Module:** Customer Management
- **Acceptance Criteria:**
  - Timeline supports optional filter by event type and date range.
  - All events strictly belong to the customer and active organization.
- **Dependencies:** `FR-003`, `FR-011`

---

## D. Data Integration

### FR-014 — Source System Registration
- **Description:** Register external data sources (e.g., `ecommerce_web`, `crm_export`, `pos_store`, `support_csv`) with unique key, type, description, and active status.
- **Priority:** Must Have
- **Expected Behavior:** Every ingestion batch and external identifier links back to a registered `source_systems` record for lineage.
- **Related Module:** Data Integration
- **Acceptance Criteria:**
  - `(organization_id, system_key)` is unique.
  - Deactivating a source prevents new uploads without deleting historical lineage.
- **Dependencies:** `FR-003`, `FR-007`

### FR-015 — CSV File Import
- **Description:** Upload a CSV file for a registered source system and dataset type (`customers`, `orders`, `transactions`, etc.) to create an ingestion batch.
- **Priority:** Must Have
- **Expected Behavior:** Validates file extension, MIME type, UTF-8 encoding, and max file size; computes SHA-256 checksum; persists batch record and stages raw rows in `ingestion_records`.
- **Related Module:** Data Integration
- **Acceptance Criteria:**
  - Oversized, empty, or non-CSV files are rejected with clear HTTP `400`/`413`/`415` errors.
  - Valid upload creates an `ingestion_batches` record with unique batch UUID and checksum.
  - Raw source payloads are preserved for traceability and retry.
- **Dependencies:** `FR-003`, `FR-014`

### FR-016 — Excel (`.xlsx`) File Import
- **Description:** Upload Excel `.xlsx` workbooks (selecting target sheet when multiple exist) through the same validation and staging pipeline as CSV.
- **Priority:** Should Have
- **Expected Behavior:** Reads `.xlsx` safely without executing formulas or macros; rejects legacy binary `.xls` or macro-enabled `.xlsm` files.
- **Related Module:** Data Integration
- **Acceptance Criteria:**
  - Formula-injection cells starting with `=`, `+`, `-`, `@` are neutralized on export and safely treated as data.
  - `.xlsm` and corrupted files are rejected with HTTP `415`/`400`.
- **Dependencies:** `FR-014`, `FR-015`

### FR-017 — Schema Validation
- **Description:** Validate uploaded file headers and row-level data types against expected schema contracts before transformation or loading.
- **Priority:** Must Have
- **Expected Behavior:** Checks required columns, type parsing (numbers, ISO dates, currency codes), allowed enum values, and non-null rules.
- **Related Module:** Data Integration
- **Acceptance Criteria:**
  - Missing required columns fail the entire batch early with explicit list of missing columns.
  - Row-level type errors mark only the affected `ingestion_records` row as `failed` while valid rows may proceed (partial-load policy reported clearly).
- **Dependencies:** `FR-015`

### FR-018 — Data Normalization
- **Description:** Standardize ingested fields including whitespace trimming, email lowercasing, phone normalization, ISO timestamp conversion to UTC, and uppercase ISO 4217 currency codes.
- **Priority:** Must Have
- **Expected Behavior:** Original raw values remain preserved in `ingestion_records.raw_payload`, while normalized values populate target entities.
- **Related Module:** Data Integration
- **Acceptance Criteria:**
  - `"  Alice@Example.COM "` normalizes to `"alice@example.com"`.
  - Monetary amounts parse to exact decimal (`Decimal`/`NUMERIC`), never float.
  - Invalid currency codes fail row validation.
- **Dependencies:** `FR-017`, `FR-024`, `FR-025`

### FR-019 — Duplicate Record Detection & Idempotent Ingestion
- **Description:** Detect duplicate rows within the same batch and prevent duplicate loads across repeated/retried ingestion batches using file checksums and business idempotency keys.
- **Priority:** Must Have
- **Expected Behavior:** Re-uploading the same file checksum for the same org+source is flagged/skipped unless explicitly forced for row retry; orders/transactions use unique `(organization_id, source_system_id, external_id)`.
- **Related Module:** Data Integration
- **Acceptance Criteria:**
  - Submitting the same valid order CSV twice yields **0** duplicate `orders` or `transactions`.
  - Intra-batch duplicates are recorded with `duplicate` status in `ingestion_records`.
- **Dependencies:** `FR-015`, `FR-017`

### FR-020 — Import Status Tracking
- **Description:** Track every ingestion batch through explicit states (`pending`, `validating`, `processing`, `completed`, `completed_with_errors`, `failed`) with counters (`total_rows`, `valid_rows`, `loaded_rows`, `duplicate_rows`, `failed_rows`).
- **Priority:** Must Have
- **Expected Behavior:** API exposes batch list and detail endpoints with timestamps (`started_at`, `completed_at`).
- **Related Module:** Data Integration
- **Acceptance Criteria:**
  - Row counts satisfy `total_rows = loaded_rows + duplicate_rows + failed_rows + skipped_rows`.
  - Status transitions follow a valid state machine.
- **Dependencies:** `FR-015`

### FR-021 — Failed Import Handling & Retry Support
- **Description:** Capture structured row-level error codes and messages for failed records and allow safe reprocessing/retry of transient failures.
- **Priority:** Must Have
- **Expected Behavior:** Users can inspect failed rows, download/view error details, and retry failed records without duplicating already-loaded rows.
- **Related Module:** Data Integration
- **Acceptance Criteria:**
  - Failed rows retain `error_code`, `error_message`, and `row_number`.
  - Retrying a batch does not re-insert previously loaded rows.
- **Dependencies:** `FR-019`, `FR-020`

### FR-022 — Data Quality Reporting
- **Description:** Compute and expose data quality scores and issue counts per batch and organization across completeness, validity, uniqueness, consistency, accuracy checks, and timeliness.
- **Priority:** Must Have
- **Expected Behavior:** Persists a JSONB quality summary on `ingestion_batches` and aggregates org-level metrics via API.
- **Related Module:** Data Integration / Analytics
- **Acceptance Criteria:**
  - Reports null/missing rates for key fields (email, phone, external_id, order_total).
  - Reports duplicate rate, invalid format count, and batch processing lag.
- **Dependencies:** `FR-017`, `FR-020`

---

## E. Identity Resolution

### FR-023 — Deterministic Identifier Matching
- **Description:** Match incoming customer records against existing unified customers in the same organization using deterministic rules on `(source_system_id, external_id)`, normalized email, and normalized phone.
- **Priority:** Must Have
- **Expected Behavior:** Applies a strict priority hierarchy (1: exact external ID from same source; 2: verified normalized email; 3: verified normalized phone when unambiguous).
- **Related Module:** Identity Resolution
- **Acceptance Criteria:**
  - **Never** automatically merges two records based solely on matching names.
  - Matching is strictly scoped within the same `organization_id`.
- **Dependencies:** `FR-018`, `FR-024`, `FR-025`, `FR-026`

### FR-024 — Email Normalization
- **Description:** Normalize email addresses by trimming whitespace, lowercasing, validating RFC-compatible basic syntax, and rejecting malformed addresses.
- **Priority:** Must Have
- **Expected Behavior:** Preserves raw email string while indexing normalized value for matching and search.
- **Related Module:** Identity Resolution
- **Acceptance Criteria:**
  - `USER@Domain.com` matches `user@domain.com`.
  - Strings lacking valid local/domain parts (e.g., `not-an-email`) are marked invalid and excluded from matching.
- **Dependencies:** None

### FR-025 — Phone Normalization
- **Description:** Normalize phone numbers by stripping formatting characters and converting to E.164 format using an explicit country hint or organization default when valid.
- **Priority:** Must Have
- **Expected Behavior:** Stores both raw and normalized phone values; unparseable numbers are flagged invalid and excluded from auto-matching.
- **Related Module:** Identity Resolution
- **Acceptance Criteria:**
  - `+91 98765-43210` and `919876543210` normalize identically to `+919876543210`.
  - Too-short or dummy strings (e.g., `0000`) do not trigger auto-merges.
- **Dependencies:** None

### FR-026 — External ID Mapping
- **Description:** Maintain a durable mapping between each source system's external customer ID and Customer 360's internal unified UUID `customer_id`.
- **Priority:** Must Have
- **Expected Behavior:** Enforces uniqueness on `(organization_id, source_system_id, identifier_type, normalized_value)` for `external_id`.
- **Related Module:** Identity Resolution
- **Acceptance Criteria:**
  - One unified customer can hold multiple external IDs from different source systems.
  - Re-ingesting the same external ID resolves to the existing internal customer UUID.
- **Dependencies:** `FR-003`, `FR-014`

### FR-027 — Duplicate Customer Detection
- **Description:** Identify potential duplicate customers during ingestion or periodic scan and classify matches as `auto_link`, `manual_review`, or `new_customer`.
- **Priority:** Must Have
- **Expected Behavior:** Surfaces exact-name + city/partial-match candidates into `identity_match_reviews` with reason codes and heuristic confidence score.
- **Related Module:** Identity Resolution
- **Acceptance Criteria:**
  - Identical names without matching verified email/phone/external ID create a review candidate, not an automatic merge.
  - Candidates cannot be duplicated repeatedly as open reviews for the same pair.
- **Dependencies:** `FR-023`, `FR-029`

### FR-028 — Conflicting Identity Handling
- **Description:** Detect and flag conflicts when an incoming record shares one strong identifier with Customer A and another strong identifier with Customer B (e.g., same email as A, same phone as B).
- **Priority:** Must Have
- **Expected Behavior:** Halts auto-merge, preserves staging record lineage, and creates a `conflict` review item in `identity_match_reviews`.
- **Related Module:** Identity Resolution
- **Acceptance Criteria:**
  - Conflicting records never silently overwrite existing verified identifiers.
  - Review item clearly displays both candidate customer IDs and the conflicting fields.
- **Dependencies:** `FR-023`, `FR-027`, `FR-029`

### FR-029 — Manual Review Queue for Uncertain Matches
- **Description:** Provide endpoints and UI workflow for authorized users (`crm_manager`, `data_engineer`, `org_admin`) to inspect pending match candidates and decide `approve_merge`, `reject_distinct`, or `defer`.
- **Priority:** Must Have
- **Expected Behavior:** Displays side-by-side attributes, identifiers, match reason, and confidence score; enforces decision rationale.
- **Related Module:** Identity Resolution
- **Acceptance Criteria:**
  - Approving a merge reassigns identifiers, orders, transactions, and marks the losing customer `merged` with `merged_into_customer_id`.
  - Rejecting records the pair as distinct so the same pair is not automatically re-queued.
- **Dependencies:** `FR-007`, `FR-027`, `FR-028`, `FR-030`

### FR-030 — Match & Merge Audit Trail with Reversible Merges
- **Description:** Persist every automatic link, manual review decision, merge, and unmerge inside `customer_merge_history` and `audit_logs` with enough state snapshot to reverse a merge cleanly.
- **Priority:** Must Have
- **Expected Behavior:** Unmerge operation restores previously moved identifiers/records back to the original customer UUID when no subsequent incompatible changes block reversal.
- **Related Module:** Identity Resolution / Administration
- **Acceptance Criteria:**
  - Every merge records `surviving_customer_id`, `merged_customer_id`, `match_method`, `actor_user_id`, `reason`, `snapshot_before` JSONB, and `is_reversed` flag.
  - Reversing a merge restores `merged` customer to `active` and logs a reversal audit event.
- **Dependencies:** `FR-029`, `FR-046`

---

## F. Analytics

### FR-031 — Core Customer Overview Metrics
- **Description:** Compute total customers, active customers (activity/order within configurable lookback window), and new customers (created within selected period).
- **Priority:** Must Have
- **Expected Behavior:** Parameterized by date range and active window; excludes merged/deleted customer stubs from counts.
- **Related Module:** Analytics
- **Acceptance Criteria:**
  - Merged customers are never double-counted in `total_customers`.
  - Matches SQL golden fixture queries exactly.
- **Dependencies:** `FR-003`, `FR-011`, `FR-023`

### FR-032 — Customer Lifetime Value (CLV)
- **Description:** Calculate historical realized CLV (net paid orders minus refunds, grouped by currency) per customer and averaged across the organization.
- **Priority:** Must Have
- **Expected Behavior:** Uses exact `NUMERIC` arithmetic and excludes cancelled/failed transactions; predictive CLV is deferred to Phase 7.
- **Related Module:** Analytics
- **Acceptance Criteria:**
  - Handles zero-order customers (`CLV = 0.00`) without division errors.
  - Refunds reduce net CLV accurately.
- **Dependencies:** `FR-003`, `FR-031`

### FR-033 — Average Order Value (AOV)
- **Description:** Calculate Average Order Value (`total net order revenue / qualifying order count`) globally, over time, and per customer, grouped by currency.
- **Priority:** Must Have
- **Expected Behavior:** Excludes cancelled/draft orders; returns `null` or `0.00` explicitly when order count is zero.
- **Related Module:** Analytics
- **Acceptance Criteria:**
  - Never divides by zero when an org has zero orders.
  - Matches documented formula in `ANALYTICS_DESIGN.md`.
- **Dependencies:** `FR-003`, `FR-031`

### FR-034 — Repeat Purchase Rate
- **Description:** Calculate the percentage of purchasing customers who placed 2 or more qualifying orders within a specified observation window.
- **Priority:** Must Have
- **Expected Behavior:** Returns numerator (`repeat_customers`), denominator (`purchasing_customers`), and ratio rounded deterministically.
- **Related Module:** Analytics
- **Acceptance Criteria:**
  - Returns `null` when `purchasing_customers == 0`.
  - Single-purchase customers are excluded from numerator but included in denominator.
- **Dependencies:** `FR-003`, `FR-031`

### FR-035 — Customer Retention Rate
- **Description:** Calculate cohort and period retention rates across monthly/quarterly cohorts over a configurable observation window.
- **Priority:** Should Have
- **Expected Behavior:** Formula follows `((E - N) / S) * 100` for period retention and cohort active percentages for cohort heatmaps.
- **Related Module:** Analytics
- **Acceptance Criteria:**
  - Explicitly states observation window and cohort definition in API response metadata.
  - Handles zero-size starting cohorts gracefully.
- **Dependencies:** `FR-031`

### FR-036 — Customer Churn Rate
- **Description:** Calculate customer churn rate using an explicit, organization-configurable inactivity threshold (e.g., 90 days for retail e-commerce) and observation window.
- **Priority:** Should Have
- **Expected Behavior:** Never reports churn without returning the `inactivity_threshold_days`, `observation_start`, and `observation_end` used.
- **Related Module:** Analytics
- **Acceptance Criteria:**
  - API requires or defaults explicitly to org-configured threshold from `FR-004` (or documented default clearly returned).
  - Domain assumptions documented in `ANALYTICS_DESIGN.md`.
- **Dependencies:** `FR-031`, `FR-035`

### FR-037 — RFM Segmentation Analytics
- **Description:** Compute Recency, Frequency, and Monetary (RFM) scores (1–5 quintiles) per customer and assign interpretable segment labels (e.g., Champions, Loyal, At Risk, Hibernating).
- **Priority:** Should Have
- **Expected Behavior:** Deterministic tie-breaking and minimum-population guardrails so small datasets do not crash quantile binning.
- **Related Module:** Analytics
- **Acceptance Criteria:**
  - Works gracefully when unique values are fewer than 5 bins.
  - Exposes both raw `(R, F, M)` values and binned `(R_score, F_score, M_score)` scores.
- **Dependencies:** `FR-031`, `FR-032`

---

## G. Customer Intelligence (Post-MVP — Phase 7)

### FR-038 — Customer Segmentation (Rule-Based & ML)
- **Description:** Create, manage, and refresh named customer segments using either rule criteria or K-Means clustering outputs.
- **Priority:** Could Have
- **Expected Behavior:** Stores segment definitions in `customer_segments` and customer assignments in `customer_segment_members`.
- **Related Module:** Customer Intelligence / ML
- **Acceptance Criteria:**
  - Each segment records `segment_type` (`rule`, `rfm`, `ml_kmeans`), version/refresh timestamp, and member count.
- **Dependencies:** `FR-037`, `FR-041`

### FR-039 — Churn Prediction
- **Description:** Generate and expose customer churn probability scores using trained Scikit-learn classification models.
- **Priority:** Could Have
- **Expected Behavior:** Outputs probability `[0, 1]`, risk band, prediction timestamp, and model version ID; clearly distinguishes predicted probabilities from observed churn facts.
- **Related Module:** Customer Intelligence / ML
- **Acceptance Criteria:**
  - Prediction response includes `model_version` and `prediction_horizon_days`.
  - No training leakage from post-cutoff events (enforced per `ML_DESIGN.md`).
- **Dependencies:** `FR-036`, `FR-041`

### FR-040 — Prediction History
- **Description:** Persist historical model predictions per customer rather than overwriting previous scores, enabling drift and calibration review.
- **Priority:** Could Have
- **Expected Behavior:** Queries support filtering by `model_id`, `prediction_type`, and date range.
- **Related Module:** Customer Intelligence / ML
- **Acceptance Criteria:**
  - Running a new batch score appends new rows in `customer_predictions` with `scored_at`.
- **Dependencies:** `FR-039`, `FR-041`

### FR-041 — Model Version Tracking
- **Description:** Track ML model versions, training windows, algorithm names, hyperparameter snapshots, evaluation metrics, and artifact references in `ml_models`.
- **Priority:** Could Have
- **Expected Behavior:** Supports marking one active production/default version per model type per organization.
- **Related Module:** Customer Intelligence / ML
- **Acceptance Criteria:**
  - Every `customer_predictions` row references a valid `ml_models.id`.
  - Unverified or un-evaluated models cannot be marked `active`.
- **Dependencies:** `FR-003`

---

## H. Customer Experience (Post-MVP — Phase 8)

### FR-042 — Support Ticket History *(Implemented — Phase 8 Stage 4)*
- **Description:** Create, assign, transition, resolve, reopen, close, ingest, and display support tickets (`support_tickets` + append-only `support_ticket_events`, migration `0010_phase8_support_tickets`) linked to canonical customers and optional `interactions.support_ticket_id`.
- **Priority:** Should Have
- **Expected Behavior:** Supports filtering by status/priority/category/assignee/date/search, optimistic concurrency (`version`), and customer profile/timeline integration.
- **Related Module:** Customer Experience
- **Acceptance Criteria:**
  - Tickets link to valid `customer_id` within the same organization.
  - External ticket IDs are deduplicated per source system.
- **Dependencies:** `FR-003`, `FR-009`, `FR-014`

### FR-043 — Customer Feedback Capture *(Implemented — Phase 8 Stage 3)*
- **Description:** Store customer survey/NPS/review feedback linked to a unified customer and optional interaction in `customer_feedback` (`0009_phase8_interactions`), plus aggregate NPS (`/api/v1/feedback/nps`).
- **Priority:** Could Have
- **Expected Behavior:** Preserves raw feedback text, rating scale metadata (`0-10`, `1-5`, `1-7`, `1-10`), source, and UTC timestamp; computes `NPS = % Promoters (9–10) - % Detractors (0–6)` with `insufficient_data` when zero scored records exist.
- **Related Module:** Customer Experience
- **Acceptance Criteria:**
  - Rating values validate against the declared scale (e.g., 1–5 or integer 0–10 for NPS).
- **Dependencies:** `FR-003`, `FR-009`

### FR-044 — Omni-Channel Interaction Timeline *(Implemented — Phase 8 Stages 3–5)*
- **Description:** Extend the MVP activity timeline (`FR-013`) via SQL-backed `UNION ALL` (`GET /api/v1/customers/{customer_id}/history`) to unify ingestion records, orders, transactions, identity reviews, merges, interactions/notes (`workspace` vs `internal_note`), follow-ups, structured feedback, support tickets, and campaign engagement events (`campaign_event`, gated on `campaigns:read` + `campaigns:read_events`).
- **Priority:** Should Have
- **Expected Behavior:** Supports unified chronological view and filtering by channel/event category.
- **Related Module:** Customer Experience
- **Acceptance Criteria:**
  - All event types render with consistent schema (`event_type`, `channel`, `occurred_at`, `summary`).
- **Dependencies:** `FR-013`, `FR-042`, `FR-043`

### FR-044a — Operational Campaign Management & Event Tracking *(Implemented — Phase 8 Stage 5)*
- **Description:** Manage tenant-scoped campaign definitions (`campaigns`), freeze immutable versioned audience snapshots (`campaign_audience_members`), record/ingest append-only `campaign_events`, and report canonical-deduplicated engagement summaries (no outbound message sending, schedulers, ad connectors, attribution windows, or ROI estimates).
- **Priority:** Should Have
- **Related Module:** Customer Experience / Campaigns
- **Acceptance Criteria:**
  - Audience snapshots remain immutable when live `customer_segments` refresh.
  - `campaign_events` ingestion distinguishes identical replays (`DUPLICATE_EXTERNAL_EVENT`) from differing payloads (`EVENT_ID_CONFLICT`).
- **Dependencies:** `FR-003`, `FR-007`, `FR-015`, `FR-038`

### FR-045 — Sentiment Analysis
- **Description:** Score customer feedback/interaction text with sentiment label (`positive`, `neutral`, `negative`) and confidence score, storing analyzer version metadata.
- **Priority:** Could Have
- **Expected Behavior:** Stores results on `interactions` without overwriting original feedback text.
- **Related Module:** Customer Experience / ML
- **Acceptance Criteria:**
  - Empty or non-text feedback is skipped cleanly (`sentiment_label = null`).
  - Records analyzer/model version used.
- **Dependencies:** `FR-043`

---

## I. Administration

### FR-046 — Audit Logs
- **Description:** Record immutable, append-only audit logs for sensitive actions (auth events, role changes, customer merges/unmerges, imports, data deletion/exports, settings updates).
- **Priority:** Must Have
- **Expected Behavior:** Captures `organization_id`, `actor_user_id`, `action`, `resource_type`, `resource_id`, `ip_address` (optional/masked), `metadata_json`, and `created_at`. Never stores plaintext passwords or secrets.
- **Related Module:** Administration / Security
- **Acceptance Criteria:**
  - Only `org_admin` can query organization audit logs.
  - Application provides no update/delete endpoint for `audit_logs`.
- **Dependencies:** `FR-003`, `FR-007`

### FR-047 — Administrative Permissions Interface
- **Description:** Provide admin UI/API views to inspect role definitions, assign/revoke member roles, and review permission matrices.
- **Priority:** Should Have
- **Expected Behavior:** Updates reflect immediately on subsequent authenticated requests and emit audit logs.
- **Related Module:** Administration
- **Acceptance Criteria:**
  - Non-admin users receive HTTP `403`.
  - Cannot revoke own `org_admin` role if sole remaining admin.
- **Dependencies:** `FR-002`, `FR-007`, `FR-008`, `FR-046`

### FR-048 — Data Import Monitoring Dashboard
- **Description:** Provide an operational overview of recent ingestion batches, failure rates, processing durations, and source-level health trends.
- **Priority:** Should Have
- **Expected Behavior:** Filters by source system, batch status, and date range.
- **Related Module:** Administration / Data Integration
- **Acceptance Criteria:**
  - Accurately summarizes batch states and links directly to failed-row inspection.
- **Dependencies:** `FR-020`, `FR-021`, `FR-022`

### FR-049 — Organization Settings & Retention Controls
- **Description:** Provide administrative controls for viewing/configuring data retention windows, export requests, and deletion workflow triggers.
- **Priority:** Could Have
- **Expected Behavior:** Supports exporting/anonymizing a single customer's PII on authorized admin request (privacy lifecycle support).
- **Related Module:** Administration / Privacy
- **Acceptance Criteria:**
  - Deletion/anonymization preserves anonymized financial totals for reporting integrity where legally permissible and records an audit event.
- **Dependencies:** `FR-004`, `FR-046`

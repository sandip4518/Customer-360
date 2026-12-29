# User Personas & User Stories

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Version:** 0.1.0 (Phase 0 Foundation)  
**Acceptance Criteria Format:** Given / When / Then (including negative scenarios)

---

## 1. User Personas

### Persona 1: Priya — Organization Administrator (`org_admin`)
- **Context:** Operations/IT lead overseeing tenant setup, security, and team access.
- **Goals:** Create the organization workspace, invite team members with least-privilege roles, monitor audit trails, configure retention settings.
- **Frustrations:** Shared spreadsheets with no access control, silent configuration changes, risk of cross-team data leaks.

### Persona 2: Arjun — Data Analyst (`data_analyst`)
- **Context:** Analytical lead responsible for loading monthly/weekly exports and maintaining reliable KPIs.
- **Goals:** Register sources, import CSV/Excel data cleanly, inspect data quality metrics, view CLV/AOV/Repeat Purchase/Retention/RFM metrics with transparent formulas.
- **Frustrations:** Silent import failures, duplicate transactions after retries, undocumented metric formulas.

### Persona 3: Meera — Customer Relationship Manager (`crm_manager`)
- **Context:** Manages key accounts and oversees customer profile accuracy.
- **Goals:** Search any customer fast, view the unified Customer 360 profile and timeline, resolve uncertain duplicate matches safely, reverse mistakes if needed.
- **Frustrations:** Fragmented profiles across CRM and e-commerce, accidental merges based solely on shared names.

### Persona 4: Karthik — Customer Support Agent (`support_agent`)
- **Context:** Handles customer inquiries, order issues, and complaints.
- **Goals:** Quickly locate a customer by email/phone/ID, verify order and refund history, review past support tickets and feedback (Phase 8).
- **Frustrations:** Asking customers to repeat their order history across channels.

### Persona 5: Neha — Marketing Analyst (`marketing_analyst`)
- **Context:** Builds audience cohorts and retention campaigns.
- **Goals:** Explore RFM segments (Phase 6), review churn-risk predictions and model versions (Phase 7), and monitor customer engagement (Phase 8).
- **Frustrations:** Stale CSV segments and black-box scores with no explanation or model version.

---

## 2. User Stories

### US-001 — Organization Creation
- **Role:** Organization Administrator (`org_admin`)
- **Story:** As an Organization Administrator, I want to create an organization workspace with a name, slug, default currency, and timezone, so that all my team's customer data is owned and isolated inside our tenant.
- **Business Value:** Establishes tenant boundaries and safe data ownership from day one.
- **Priority:** Must Have
- **Related FRs:** `FR-001`, `FR-003`, `FR-046`
- **Acceptance Criteria:**
  - **Positive:** Given an authenticated user without the slug conflict, When they submit a valid organization name, unique slug, ISO currency `USD`, and timezone `UTC`, Then the system creates the organization, grants them `org_admin` membership, and records an audit log.
  - **Negative:** Given an existing organization uses slug `acme-corp`, When another request tries to create `acme-corp`, Then the API returns HTTP `409 Conflict` and creates no partial records.

### US-002 — Member Management & Role Assignment
- **Role:** Organization Administrator (`org_admin`)
- **Story:** As an Organization Administrator, I want to add team members and assign specific roles, so that each user has only the permissions required for their job.
- **Business Value:** Enforces least-privilege access across the organization.
- **Priority:** Must Have
- **Related FRs:** `FR-002`, `FR-007`, `FR-046`
- **Acceptance Criteria:**
  - **Positive:** Given an active `org_admin`, When they assign `data_analyst` to a registered user in the org, Then the user gains read/analytics/import privileges scoped strictly to that org.
  - **Negative:** Given a user with role `viewer`, When they attempt to add or remove a member, Then the API returns HTTP `403 Forbidden`.
  - **Negative:** Given an org has only one active `org_admin`, When that admin attempts to remove their own `org_admin` role, Then the API rejects the request with HTTP `409 Conflict`.

### US-003 — User Registration & Authentication
- **Role:** Organization Administrator (`org_admin`) / Any User
- **Story:** As a new user, I want to register securely and log in with email and password, so that I can access authorized organization data safely.
- **Business Value:** Protects customer data from unauthenticated access.
- **Priority:** Must Have
- **Related FRs:** `FR-005`, `FR-006`
- **Acceptance Criteria:**
  - **Positive:** Given a valid unique email and compliant password, When the user registers and logs in, Then their password is stored as an Argon2id hash and the API issues JWT access and refresh tokens.
  - **Negative:** Given an incorrect password or unknown email, When the user attempts login, Then the API returns HTTP `401 Unauthorized` with a generic error message.
  - **Negative:** Given a tampered or expired JWT, When calling any protected endpoint, Then the API returns HTTP `401 Unauthorized`.

### US-004 — Cross-Tenant Access Blocking
- **Role:** Organization Administrator (`org_admin`)
- **Story:** As an Organization Administrator, I want our organization's data strictly isolated from other organizations, so that no external tenant can view or modify our customer records.
- **Business Value:** Mandatory SaaS security and trust requirement.
- **Priority:** Must Have
- **Related FRs:** `FR-003`, `FR-007`
- **Acceptance Criteria:**
  - **Positive:** Given two organizations Org A and Org B, When a user in Org A searches customers, Then only Org A customers are returned.
  - **Negative:** Given a customer UUID belonging to Org B, When an authenticated user of Org A requests `GET /api/v1/customers/{org_b_id}` or passes Org B's `organization_id` header/body, Then the API denies access (`404`/`403`) with zero Org B data exposed.

### US-005 — View Audit Logs
- **Role:** Organization Administrator (`org_admin`)
- **Story:** As an Organization Administrator, I want to inspect immutable audit logs of imports, logins, role changes, and merges, so that I can investigate changes and demonstrate governance.
- **Business Value:** Enables accountability and incident investigation.
- **Priority:** Must Have
- **Related FRs:** `FR-046`
- **Acceptance Criteria:**
  - **Positive:** Given an `org_admin` requests audit logs filtered by date range and action type, When records exist, Then paginated audit entries are returned without secrets or plaintext passwords.
  - **Negative:** Given a `support_agent` or `viewer`, When they request audit logs, Then the API returns HTTP `403 Forbidden`.

### US-006 — Configure Organization Settings & Retention
- **Role:** Organization Administrator (`org_admin`)
- **Story:** As an Organization Administrator, I want to configure default currency, churn inactivity threshold, and retention preferences, so that analytics and privacy controls match our business domain.
- **Business Value:** Ensures domain-accurate KPIs and data lifecycle governance.
- **Priority:** Should Have
- **Related FRs:** `FR-004`, `FR-049`
- **Acceptance Criteria:**
  - **Positive:** Given an `org_admin` updates `churn_inactivity_days` to `120`, When saved, Then subsequent churn queries use `120` days and an audit log is written.
  - **Negative:** Given an invalid value `-10` or `"abc"`, When submitted, Then the API returns HTTP `422 Unprocessable Entity`.

### US-007 — Register Data Source System
- **Role:** Data Analyst (`data_analyst`)
- **Story:** As a Data Analyst, I want to register each external business system (e.g., e-commerce, CRM, spreadsheet export), so that every imported record retains clear lineage.
- **Business Value:** Enables accurate source provenance and troubleshooting.
- **Priority:** Must Have
- **Related FRs:** `FR-014`
- **Acceptance Criteria:**
  - **Positive:** Given an authorized Data Analyst submits `system_key: "shopify_web"` and `system_type: "ecommerce"`, When valid, Then the source is saved and selectable for uploads.
  - **Negative:** Given `shopify_web` already exists in the org, When submitted again, Then the API returns HTTP `409 Conflict`.

### US-008 — Upload Customer CSV File
- **Role:** Data Analyst (`data_analyst`)
- **Story:** As a Data Analyst, I want to upload a customer CSV file, so that I can integrate external customer data into the platform.
- **Business Value:** Primary onboarding path for multi-source customer data.
- **Priority:** Must Have
- **Related FRs:** `FR-015`, `FR-017`, `FR-018`, `FR-020`
- **Acceptance Criteria:**
  - **Positive:** Given an authorized user is logged in, When they upload a valid customer CSV file for a registered source system, Then the platform validates the schema, normalizes emails/phones, creates an ingestion batch, and tracks row counts.
  - **Negative:** Given a `.exe`, `.txt`, empty file, or file exceeding max size (10 MB), When uploaded, Then the API rejects it with HTTP `400`/`413`/`415` and stores no invalid data.
  - **Negative:** Given a CSV missing a required header column (e.g., `external_id`), When uploaded, Then the batch fails fast with an explicit list of missing columns.

### US-009 — Upload Excel (`.xlsx`) File
- **Role:** Data Analyst (`data_analyst`)
- **Story:** As a Data Analyst, I want to upload `.xlsx` spreadsheet exports, so that teams without CSV tooling can ingest customer data safely.
- **Business Value:** Lowers friction for business teams exporting from Excel.
- **Priority:** Should Have
- **Related FRs:** `FR-016`, `FR-017`
- **Acceptance Criteria:**
  - **Positive:** Given a valid `.xlsx` workbook matching the expected schema, When uploaded, Then rows are staged, validated, and loaded through the standard pipeline.
  - **Negative:** Given a macro-enabled `.xlsm` file, When uploaded, Then the API rejects it with HTTP `415 Unsupported Media Type`.

### US-010 — Idempotent Retry & Duplicate Row Handling
- **Role:** Data Analyst (`data_analyst`)
- **Story:** As a Data Analyst, I want duplicate rows detected and batch retries to be idempotent, so that re-uploading a corrected or repeated file never creates duplicate orders or transactions.
- **Business Value:** Protects revenue metrics from silent inflation.
- **Priority:** Must Have
- **Related FRs:** `FR-019`, `FR-021`
- **Acceptance Criteria:**
  - **Positive:** Given a valid order CSV was already loaded, When the exact same file is uploaded again, Then zero duplicate `orders` or `transactions` are created and duplicates are counted explicitly.
  - **Negative:** Given a batch contains 2 rows with invalid email format and 98 valid rows, When processed, Then the 2 bad rows are marked `failed` with row-level error messages while valid rows are handled per policy and retryable safely.

### US-011 — Inspect Data Quality Report
- **Role:** Data Analyst (`data_analyst`)
- **Story:** As a Data Analyst, I want to view data quality metrics for every ingestion batch, so that I can quantify completeness, validity, and uniqueness before trusting reports.
- **Business Value:** Makes data trustworthiness visible and measurable.
- **Priority:** Must Have
- **Related FRs:** `FR-022`
- **Acceptance Criteria:**
  - **Positive:** Given a completed ingestion batch, When I open its data quality report, Then I see completeness rates, duplicate count, invalid field counts, and timestamps.
  - **Negative:** Given an ingestion batch ID belonging to another org, When requested, Then the API returns HTTP `404`/`403`.

### US-012 — Analyze Core Customer KPIs (MVP)
- **Role:** Data Analyst (`data_analyst`)
- **Story:** As a Data Analyst, I want to view total, active, and new customers plus CLV, AOV, and Repeat Purchase Rate for a selected date range, so that I can report core customer performance accurately.
- **Business Value:** Delivers immediate business insight from unified data.
- **Priority:** Must Have
- **Related FRs:** `FR-031`, `FR-032`, `FR-033`, `FR-034`
- **Acceptance Criteria:**
  - **Positive:** Given loaded orders and resolved customers, When I query the analytics summary endpoint, Then merged customers are excluded from counts, refunds reduce CLV, and amounts are grouped by currency.
  - **Negative:** Given an organization with zero orders, When I query AOV and Repeat Purchase Rate, Then the API returns `null`/`0.00` without crashing or returning HTTP `500`.

### US-013 — Analyze Retention, Churn & RFM (Phase 6)
- **Role:** Data Analyst (`data_analyst`)
- **Story:** As a Data Analyst, I want to inspect cohort retention, domain-configured churn rate, and RFM scores, so that I can understand customer loyalty trends.
- **Business Value:** Surfaces actionable retention opportunities.
- **Priority:** Should Have
- **Related FRs:** `FR-035`, `FR-036`, `FR-037`
- **Acceptance Criteria:**
  - **Positive:** Given historical orders across multiple months, When I request churn and RFM analytics, Then the response includes explicit observation window, inactivity threshold days, and `(R, F, M)` scores.
  - **Negative:** Given fewer than 5 customers with orders, When RFM binning runs, Then scoring handles ties gracefully without throwing quantile errors.

### US-014 — Search Unified Customers
- **Role:** Customer Relationship Manager (`crm_manager`)
- **Story:** As a CRM Manager, I want to search customers by name, email, phone, or external source ID with pagination, so that I can locate the exact unified profile quickly.
- **Business Value:** Eliminates manual lookups across multiple tools.
- **Priority:** Must Have
- **Related FRs:** `FR-010`
- **Acceptance Criteria:**
  - **Positive:** Given a customer has normalized email `alice@example.com`, When I search `ALICE@example.com`, Then the unified profile appears in the paginated result list.
  - **Negative:** Given a search query containing SQL injection text (`' OR 1=1 --`), When submitted, Then it is executed safely as a literal search string and returns no unintended records.

### US-015 — Create & Update Customer Record
- **Role:** Customer Relationship Manager (`crm_manager`)
- **Story:** As a CRM Manager, I want to manually create or edit a customer profile, so that I can keep key contact information current between automated imports.
- **Business Value:** Keeps customer profiles accurate during day-to-day operations.
- **Priority:** Must Have
- **Related FRs:** `FR-009`, `FR-012`
- **Acceptance Criteria:**
  - **Positive:** Given valid customer fields, When a `crm_manager` updates phone number, Then the phone is normalized, saved with provenance, and logged in `audit_logs`.
  - **Negative:** Given an invalid email `alice@@bad`, When submitted, Then the API returns HTTP `422 Unprocessable Entity`.

### US-016 — View Unified Customer 360 Profile & Timeline
- **Role:** Customer Relationship Manager (`crm_manager`)
- **Story:** As a CRM Manager, I want to open a unified customer profile showing all linked source IDs, spend summary, and chronological activity timeline, so that I have full context before reaching out.
- **Business Value:** Provides the core "360-degree" customer view.
- **Priority:** Must Have
- **Related FRs:** `FR-011`, `FR-012`, `FR-013`
- **Acceptance Criteria:**
  - **Positive:** Given a customer unified across 2 sources with 3 orders, When I open their profile, Then I see both external IDs, accurate aggregate spend, and a chronological timeline of events.
  - **Negative:** Given a customer record that was previously merged into another profile, When queried, Then the API clearly returns its `merged_into_customer_id` reference so UI can direct to the surviving record.

### US-017 — Deterministic Identity Matching Without Name-Only Merging
- **Role:** Customer Relationship Manager (`crm_manager`)
- **Story:** As a CRM Manager, I want incoming records matched deterministically on verified external ID, email, or phone—and never auto-merged solely by name—so that distinct customers sharing a common name are never corrupted.
- **Business Value:** Prevents irreversible customer data corruption.
- **Priority:** Must Have
- **Related FRs:** `FR-023`, `FR-024`, `FR-025`, `FR-026`, `FR-027`
- **Acceptance Criteria:**
  - **Positive:** Given two records share normalized email `bob@example.com`, When ingested, Then they resolve to the same unified `customer_id` deterministically.
  - **Negative:** Given two records share exact name `"Rahul Sharma"` but have different emails and phones, When ingested, Then the system **does not** auto-merge them and instead creates a pending review candidate.

### US-018 — Resolve Conflicting & Uncertain Matches Manually
- **Role:** Customer Relationship Manager (`crm_manager`)
- **Story:** As a CRM Manager, I want to review uncertain or conflicting identity match candidates side-by-side and approve a merge or mark them distinct, so that human judgment protects profile quality.
- **Business Value:** Combines automation speed with human accuracy.
- **Priority:** Must Have
- **Related FRs:** `FR-028`, `FR-029`
- **Acceptance Criteria:**
  - **Positive:** Given a pending match review, When a `crm_manager` approves the merge with a reason, Then identifiers and orders transfer to the surviving customer and a snapshot is recorded.
  - **Negative:** Given a `viewer` attempts to approve a merge, Then the API returns HTTP `403 Forbidden`.

### US-019 — Reverse an Erroneous Merge
- **Role:** Customer Relationship Manager (`crm_manager`)
- **Story:** As a CRM Manager, I want to reverse an accidental customer merge using the stored merge history snapshot, so that mistakes are recoverable without losing data.
- **Business Value:** Provides an operational safety net for identity operations.
- **Priority:** Must Have
- **Related FRs:** `FR-030`, `FR-046`
- **Acceptance Criteria:**
  - **Positive:** Given a completed merge recorded in `customer_merge_history`, When an authorized user triggers unmerge, Then moved identifiers/records revert to the original customer UUID, its status returns to `active`, and an audit log is written.
  - **Negative:** Given a merge has already been reversed, When unmerge is requested again, Then the API returns HTTP `409 Conflict`.

### US-020 — Lookup Customer Context During Support Inquiry
- **Role:** Customer Support Agent (`support_agent`)
- **Story:** As a Customer Support Agent, I want to look up a customer by email, phone, or order ID and see their orders, refunds, and recent activity, so that I can resolve inquiries quickly.
- **Business Value:** Reduces average handle time and improves customer satisfaction.
- **Priority:** Must Have
- **Related FRs:** `FR-010`, `FR-011`, `FR-013`
- **Acceptance Criteria:**
  - **Positive:** Given a `support_agent` searches a customer's phone number, When found, Then they see read-only profile details, identifiers, and order/refund timeline.
  - **Negative:** Given a `support_agent` attempts to delete a customer or trigger data ingestion, Then the API returns HTTP `403 Forbidden`.

### US-021 — View Support Ticket History & Feedback (Phase 8) *(Tickets, Feedback, Notes & Timeline Implemented in Stages 3–4; Sentiment Deferred)*
- **Role:** Customer Support Agent (`support_agent`)
- **Story:** As a Customer Support Agent, I want to view a customer's past support tickets, feedback entries, and sentiment labels on their unified timeline, so that I understand recurring issues immediately.
- **Business Value:** Completes the omni-channel Customer Experience view.
- **Priority:** Should Have
- **Related FRs:** `FR-042`, `FR-043`, `FR-044`, `FR-045`
- **Acceptance Criteria:**
  - **Positive:** Given tickets and feedback exist for a customer, When viewing the omni-channel timeline, Then entries appear chronologically alongside orders with sentiment tags where available.
  - **Negative:** Given feedback has empty text, When sentiment scoring runs, Then `sentiment_label` remains `null` rather than failing the import.

### US-022 — Explore Customer Segments (Phase 6–8)
- **Role:** Marketing Analyst (`marketing_analyst`)
- **Story:** As a Marketing Analyst, I want to view and manage customer segments based on RFM, rules, or K-Means clustering, so that I can target relevant customer cohorts.
- **Business Value:** Translates raw analytics into actionable marketing groups.
- **Priority:** Could Have
- **Related FRs:** `FR-037`, `FR-038`
- **Acceptance Criteria:**
  - **Positive:** Given a segment refresh runs, When viewed, Then segment metadata shows type, refresh timestamp, and member count.
  - **Negative:** Given a `marketing_analyst` tries to read another tenant's segment, Then the API returns HTTP `404`/`403`.

### US-022a — Manage Campaigns, Frozen Audiences & Engagement Events (Phase 8 Stage 5)
- **Role:** Organization Owner / Admin (`OWNER`/`ADMIN`); read-only telemetry for `ANALYST`/`SUPPORT_AGENT`; metadata-only for `VIEWER`.
- **Story:** As an Org Admin, I want to define campaigns, freeze point-in-time audience snapshots from segments or static customer lists, and track append-only campaign events via API or CSV/XLSX import, so that campaign engagement remains auditable without outbound send side effects.
- **Business Value:** Connects segmentation to measurable, reproducible campaign history.
- **Priority:** Should Have
- **Related FRs:** `FR-044`, `FR-044a`
- **Acceptance Criteria:**
  - **Positive:** Given a segment v1 is frozen into campaign audience snapshot v1, When the segment later refreshes to v2, Then campaign audience v1 remains unchanged.
  - **Negative:** Given a `VIEWER` requests `/campaigns/{id}/events` or `/summary`, Then the API returns HTTP `403 Forbidden`.

### US-023 — Inspect Churn Risk Predictions & Model Version (Phase 7)
- **Role:** Marketing Analyst (`marketing_analyst`)
- **Story:** As a Marketing Analyst, I want to inspect customer churn probability scores together with the model version and prediction horizon, so that I can prioritize retention efforts transparently.
- **Business Value:** Ensures explainable, auditable predictive intelligence.
- **Priority:** Could Have
- **Related FRs:** `FR-039`, `FR-040`, `FR-041`
- **Acceptance Criteria:**
  - **Positive:** Given predictions exist from an active model version, When queried, Then each prediction includes `probability`, `risk_band`, `scored_at`, `prediction_horizon_days`, and `model_version`.
  - **Negative:** Given a model is not marked evaluated/active, When batch scoring requests that model for production output, Then the service rejects it.

### US-024 — Monitor Ingestion Pipeline Health (Phase 9)
- **Role:** Data Analyst (`data_analyst`) / Organization Administrator (`org_admin`)
- **Story:** As a Data Analyst or Org Admin, I want an overview dashboard of recent ingestion batches, failure rates, and processing durations, so that I can spot broken source feeds quickly.
- **Business Value:** Improves operational reliability across recurring imports.
- **Priority:** Should Have
- **Related FRs:** `FR-020`, `FR-048`
- **Acceptance Criteria:**
  - **Positive:** Given multiple historical batches across sources, When filtered by status `failed` or `completed_with_errors`, Then only matching batches are returned with drill-down links to row errors.
  - **Negative:** Given an unauthenticated request, When accessing the monitoring endpoint, Then HTTP `401 Unauthorized` is returned.

### US-025 — Manage Permissions Matrix (Phase 9)
- **Role:** Organization Administrator (`org_admin`)
- **Story:** As an Organization Administrator, I want to review role-to-permission mappings and adjust member roles from an admin interface, so that access governance remains transparent.
- **Business Value:** Simplifies ongoing access reviews as teams grow.
- **Priority:** Should Have
- **Related FRs:** `FR-008`, `FR-047`
- **Acceptance Criteria:**
  - **Positive:** Given an `org_admin` updates a member's role from `viewer` to `crm_manager`, When the member makes their next request, Then new role permissions apply and an audit log is recorded.
  - **Negative:** Given a non-admin requests permission updates, Then HTTP `403 Forbidden` is returned.

---

## 3. Story-to-FR Coverage Summary

Every `Must Have` functional requirement (`FR-001`–`FR-003`, `FR-005`–`FR-007`, `FR-009`–`FR-015`, `FR-017`–`FR-034`, `FR-046`) is referenced by at least one user story above. Complete requirement-to-test mapping is documented in [TESTING_STRATEGY.md](../testing/TESTING_STRATEGY.md).

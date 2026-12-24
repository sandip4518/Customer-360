# Phase 4 Identity Resolution Architecture & Rules

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Module:** `backend/app/services/identity_resolution/`  
**Reusable Normalizers:** `c360_data_engine.transformation.normalization`  
**Status:** Implemented & verified against PostgreSQL 17 with forced RLS (`customer360_app`)

---

## 1. Strict Deterministic Matching Priority

```mermaid
flowchart TD
    In["Incoming Validated Customer Record"]
    Norm["Normalize Identifiers (reuse c360_data_engine)"]
    Lookup["Tenant-Scoped Indexed Lookup (org_id + FORCE RLS)"]
    Conflict{"Cross-Customer Conflict or Multiple Candidates?"}
    P1{"P1: Exact external_id in (org_id, source_system_id)?"}
    P2{"P2: Verified normalized email (both sides verified)?"}
    P3{"P3: Verified unambiguous E.164 phone (both sides verified)?"}
    Unver{"Unverified email/phone match existing customer?"}
    Name{"Exact normalized full_name match only?"}
    Review["REVIEW_REQUIRED (queue manual review case)"]
    Match["MATCHED_EXISTING_CUSTOMER (fill NULLs only, keep provenance)"]
    Create["NEW_CUSTOMER_CREATED (attach identifiers, unverified by default)"]

    In --> Norm --> Lookup --> Conflict
    Conflict -->|"Yes"| Review
    Conflict -->|"No"| P1
    P1 -->|"1 match"| Match
    P1 -->|"0"| P2
    P2 -->|"1 match"| Match
    P2 -->|"0"| P3
    P3 -->|"1 match"| Match
    P3 -->|"0"| Unver
    Unver -->|"Yes"| Review
    Unver -->|"No"| Name
    Name -->|"Yes"| Review
    Name -->|"No"| Create
```

### Priority Summary

| Priority | Identifier | Scope / Verification Rule | Confidence | Outcome |
|---|---|---|---|---|
| **P1** | `external_id` | Exact trimmed case-preserving match within `(organization_id, source_system_id)` | `1.0000` | `MATCHED_EXISTING_CUSTOMER` |
| **P2** | `email` | Trim + lowercase + syntactic validation; **NO** Gmail dot/`+` stripping; **both** incoming & stored must have `is_verified = true` | `0.9800` | `MATCHED_EXISTING_CUSTOMER` |
| **P3** | `phone` | E.164 format (`+` + 8–15 digits) via explicit `+` prefix or explicit known `country_code` hint; **both** sides must have `is_verified = true`; **never** assumes Indian `+91` | `0.9500` | `MATCHED_EXISTING_CUSTOMER` |
| **P4** | Unverified contact / conflict / multi-candidate / name-only | Any conflict, multiple distinct roots, unverified contact share, or exact name-only match | `0.2500`–`0.6000` | `REVIEW_REQUIRED` |
| — | None | No identifier or name candidate within org | `1.0000` | `NEW_CUSTOMER_CREATED` |

---

## 2. Non-Negotiable Prohibitions

1. **Never auto-merge on name alone**, approximate/fuzzy name similarity, address similarity, date of birth, or purchasing behavior.
2. **Never auto-verify CSV/XLSX imported emails or phones** (`email_verified=False`, `phone_verified=False` hardcoded in the ingestion hook).
3. **Never auto-merge two existing customers during ordinary ingestion.** Merges occur exclusively through the dedicated, audited `/customers/{id}/merge` or approved two-customer review workflow.
4. **Never silently overwrite canonical non-null customer fields** during match enrichment; only `NULL` fields are populated automatically.
5. **Never match across organizations.** Every query explicitly filters `organization_id` and executes under PostgreSQL `FORCE ROW LEVEL SECURITY`.

---

## 3. Ingestion Pipeline Integration

For `dataset_type == "customers"` only, right after Phase 3 validates, normalizes, and stages rows into `ingestion_records`:
1. Newly `'loaded'` records are passed to `resolve_customer_record()` with `ingestion_record_id` provenance and `email_verified=False, phone_verified=False`.
2. Outcomes update:
   - `NEW_CUSTOMER_CREATED` / `MATCHED_EXISTING_CUSTOMER`: `resolved_entity_type='customer'`, `resolved_entity_id=<uuid>`, `validation_status='loaded'`.
   - `REVIEW_REQUIRED`: `validation_status='needs_review'`, `resolved_entity_type='identity_match_review'`, `resolved_entity_id=<review_uuid>`, `error_code=<review_type>`.
   - `REJECTED_INVALID_RECORD`: `validation_status='failed'`, `error_code`, `error_message`.
3. `ingestion_batches.review_required_rows` and `quality_summary_json["identity_resolution"]` persist exact reconciled counts (`total_rows = loaded + review_required + duplicate + failed + skipped`).
4. Retries skip rows already in `('loaded', 'needs_review')`, and partial unique index `uq_match_reviews_pending_record` prevents duplicate pending reviews.

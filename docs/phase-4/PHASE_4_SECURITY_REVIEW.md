# Phase 4 Security Review

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-24

---

## 1. Security Controls Implemented & Verified

| Threat / Risk | Mitigation Implemented | Verification |
|---|---|---|
| **Cross-tenant data leakage / IDOR** | Active `organization_id` derived exclusively from verified JWT `claims.org_id` + active membership + explicit `organization_id` filters + PostgreSQL `FORCE ROW LEVEL SECURITY` (`customer360_app`, `NOBYPASSRLS`) | Cross-tenant Org B requests return `404` on get/patch/merge/search; direct SQL without tenant context returns `0` rows |
| **Unauthorized identity decisions / merges** | Centralized `Permission` enum (`customers:*`, `identity_reviews:*`) enforced in service layer; two-customer review approval additionally requires `customers:merge` | `VIEWER` gets `403` on create/review list; `ANALYST` gets `403` on merge |
| **Account takeover via unsafe auto-merge** | Name-only, unverified email, unverified phone, and ambiguous non-E.164 phone numbers never trigger automatic matching or merging; CSV imports hardcoded `is_verified=False` | Unit + integration tests confirm `REVIEW_REQUIRED` outcomes |
| **SQL injection in customer search** | 100% SQLAlchemy Core/ORM bound parameters + strict allowlisted `sort_by` map (`created_at`, `updated_at`, `full_name`, `last_activity_at`) | `' OR 1=1 --` payload returns `0` rows cleanly |
| **Race conditions / deadlocks on concurrent merges** | `SELECT ... FOR UPDATE` in ascending UUID order prevents deadlocks and double-merges | 2-thread concurrent merge test yields exactly `[201, 409]` |
| **Destructive / irreversible merges** | Merged rows soft-marked (`lifecycle_status='merged'`, never deleted); exact moved record IDs snapshotted; unsafe reversals rejected (`409 REVERSAL_AMBIGUOUS`) | Full merge + selective reversal + post-merge edit ambiguity tests |
| **PII leakage in audit logs & application logs** | Audit metadata records UUIDs, counts, strategy, and method only — zero raw emails, phones, or names | `test_merge_selective_reversal_ambiguity_guards_and_profile` asserts raw emails absent |
| **Cross-tenant uniqueness side channel** | Unique index `uq_cust_ident_external_id` is scoped per `(organization_id, source_system_id)`; no global unique constraint on email or phone | Same verified email & phone created independently in Org A and Org B |

## 2. Known Limitations (Honest Disclosure)

- **No rate limiting yet** on search/merge endpoints (deferred to Phase 9 hardening).
- **No external identity-verification provider** (email OTP / SMS OTP / OAuth verification flows are outside Phase 4; verification flags represent trusted internal or upstream verified feeds).
- **No automated PII deletion/anonymization endpoint yet** (deferred to Phase 9 privacy workflows; `lifecycle_status='anonymized'` is already guarded from merges/updates).

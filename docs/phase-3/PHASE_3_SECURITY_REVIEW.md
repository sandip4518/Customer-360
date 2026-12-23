# Phase 3 Security Review

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-23

---

## 1. Controls Implemented & Verified

| Threat / Boundary | Control Implemented | Verified By |
|---|---|---|
| **Malicious file types** | Extension allowlist (`.csv`, `.xlsx` only), MIME signal check, magic-byte inspection (`PK\x03\x04` for XLSX; rejects OLE `.xls`, `vbaProject.bin` macros, NUL binary CSVs) | `test_upload_security_rejections_and_oversized`, `test_inspect_rejects_bad_encoding_macro_and_zip_bomb` |
| **ZIP/XML expansion bombs** | Total uncompressed size cap (`100 MB` default), per-entry cap, compression ratio guard (`<= 100x`), `defusedxml` installed for `openpyxl` | `test_inspect_rejects_bad_encoding_macro_and_zip_bomb` |
| **Path traversal** | Original filename never used as storage path; blocks `..`, `/`, `\`, `\x00`; `LocalPrivateStorage.resolve_path` enforces `is_relative_to(base_dir)` | `test_local_private_storage_roundtrip_and_traversal_guard`, API test |
| **Oversized uploads / OOM** | Bounded `file.read(max_bytes + 1)` returning `413`; streaming CSV & read-only XLSX chunked parsing | API test (`1 MB` override → `413`) + `25,000`-row benchmark (`14.6 MB` peak Python RAM) |
| **Public file exposure** | Stored in `backend/var/uploads/<org_uuid>/<uuid>.<ext>` (gitignored, zero static routes); `storage_key` omitted from API DTOs | Response assertions + `.gitignore` |
| **Cross-tenant override** | Active `organization_id` derived strictly from verified JWT claim `claims.org_id` + active membership + forced PostgreSQL RLS; CSV `organization_id` column ignored | `test_cross_tenant_isolation_and_rbac_for_ingestion` |
| **Privilege escalation** | Centralized `Permission` enum enforced in service layer; `ANALYST`/`VIEWER`/`SUPPORT_AGENT` blocked from uploads/source mutations | `test_cross_tenant_isolation_and_rbac_for_ingestion` |
| **PII/secret leakage in logs & audit** | Audit events capture counts, dataset type, checksum/ID metadata only — zero raw customer emails, names, phones, or file contents | `test_idempotency_duplicates_retry_and_audit_privacy` |

## 2. Known Limitations (Honest Disclosure)

- **Local disk storage:** `LocalPrivateStorage` is suitable for single-node local/MVP development only. Horizontally scaled production deployments must implement the `FileStorage` protocol against private cloud object storage (S3/GCS/Azure Blob) with encryption at rest and lifecycle expiry.
- **No antivirus/CDR scanning:** Optional future enhancement if untrusted third-party uploads are exposed publicly.
- **Rate limiting:** Upload rate limiting is deferred to Phase 9 hardening.

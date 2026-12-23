# Phase 3 ETL Architecture & Diagrams

**Product:** Customer 360 – Unified Customer Intelligence Platform  
**Date:** 2026-12-23  
**Package Split:** `data-engine/` (`c360_data_engine`, reusable pure ETL) + `backend/app/services/ingestion/` (auth, RBAC, storage, PostgreSQL orchestration)

---

## 1. End-to-End Ingestion Flow

```mermaid
flowchart LR
    Client["Authorized Client"]
    API["FastAPI /api/v1/ingestion/upload"]
    Auth["JWT + Active Membership + RBAC Guard"]
    Idem["Idempotency Check (Key + SHA-256)"]
    Store["LocalPrivateStorage (UUID key, outside web root)"]
    Inspect["c360_data_engine.file_inspector"]
    ETL["Chunked ETL: Extract -> Validate -> Normalize -> Transform"]
    DB["PostgreSQL 17 (FORCE RLS: ingestion_batches & ingestion_records)"]
    Audit["Append-Only audit_logs"]

    Client -->|"multipart CSV/XLSX"| API
    API --> Auth
    Auth --> Idem
    Idem -->|"Duplicate"| API
    Idem -->|"New"| Store
    Store --> Inspect
    Inspect -->|"Rejected"| Audit
    Inspect -->|"Valid"| ETL
    ETL -->|"1,000-row chunk commits"| DB
    ETL --> Audit
    DB --> API
```

## 2. File Upload & Validation Flow

```mermaid
flowchart TD
    Upload["Incoming Upload"]
    Size{"Size <= MAX_UPLOAD_SIZE_MB?"}
    Ext{"Extension in .csv, .xlsx?"}
    Mime{"MIME signal matches?"}
    Traverse{"Filename safe (no .. / \\ NUL)?"}
    Fmt{"Format?"}
    CSV["Check no NUL bytes, no ZIP/OLE header, UTF-8 / BOM"]
    XLSX["Check PK header, no vbaProject.bin, ZIP size & ratio <= limit, worksheet selection"]
    Header["Extract Header Row + Validate Required/Duplicate/Empty/Alias"]
    Ok["Proceed to Chunked Processing"]
    Rej["Delete Stored File + Audit Rejection -> 400/413/415"]
    FailBatch["Mark Batch FAILED with file_errors"]

    Upload --> Size
    Size -->|"No"| Rej
    Size -->|"Yes"| Ext
    Ext -->|"No"| Rej
    Ext -->|"Yes"| Mime
    Mime -->|"No"| Rej
    Mime -->|"Yes"| Traverse
    Traverse -->|"No"| Rej
    Traverse -->|"Yes"| Fmt
    Fmt -->|"CSV"| CSV
    Fmt -->|"XLSX"| XLSX
    CSV -->|"Invalid"| Rej
    XLSX -->|"Invalid"| Rej
    CSV -->|"OK"| Header
    XLSX -->|"OK"| Header
    Header -->|"Invalid"| FailBatch
    Header -->|"Valid"| Ok
```

## 3. Ingestion Batch Lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: Batch created
    pending --> validating: Start header check
    pending --> failed: Unexpected init error
    pending --> cancelled: Authorized cancel
    validating --> processing: Headers valid
    validating --> failed: File/header error
    validating --> cancelled: Authorized cancel
    processing --> completed: 0 failed rows
    processing --> completed_with_errors: >= 1 failed row
    processing --> failed: Chunk DB/parse error
    processing --> cancelled: Authorized cancel
    completed_with_errors --> validating: Safe retry
    failed --> validating: Safe retry
    completed --> [*]
    cancelled --> [*]
```

## 4. Chunked Processing Pipeline

```mermaid
flowchart LR
    File["Private Stored CSV/XLSX"]
    Gen["Streaming Generator (1,000 rows/chunk)"]
    RowVal["Validate & Normalize Each Row"]
    Hash["Compute SHA-256 record_hash"]
    Prior["Query Existing Loaded Hashes (org+source+dataset)"]
    Stage["Batch Persist Chunk in Transaction (RLS Bound)"]
    Commit["COMMIT Chunk"]
    Next["Next Chunk"]

    File --> Gen
    Gen --> RowVal
    RowVal --> Hash
    Hash --> Prior
    Prior --> Stage
    Stage --> Commit
    Commit --> Next
```

## 5. Partial-Failure & Retry Behavior

```mermaid
flowchart TD
    Start["Batch Processing"]
    RowErr{"Invalid row in chunk?"}
    SaveErr["Persist row with validation_status='failed' & errors_json"]
    DbErr{"DB error on chunk commit?"}
    Rollback["ROLLBACK failed chunk only (prior committed chunks remain)"]
    MarkFail["Reconcile counters from DB + mark batch 'failed'"]
    Reconcile["Reconcile counters: total = loaded + dup + failed + skipped"]
    Final{"failed_rows > 0?"}
    CWE["Mark 'completed_with_errors'"]
    OK["Mark 'completed'"]
    Retry["POST /batches/{id}/retry (FOR UPDATE lock, skips already-loaded rows)"]

    Start --> RowErr
    RowErr -->|"Yes"| SaveErr
    RowErr -->|"No"| DbErr
    SaveErr --> DbErr
    DbErr -->|"Yes"| Rollback
    Rollback --> MarkFail
    MarkFail --> Retry
    DbErr -->|"No"| Reconcile
    Reconcile --> Final
    Final -->|"Yes"| CWE
    Final -->|"No"| OK
    CWE --> Retry
```

> **Transaction Honesty:** Earlier committed chunks remain persisted when a later chunk fails. The batch is **never** falsely marked `completed`, and counters are reconciled directly from PostgreSQL `GROUP BY validation_status`.

## 6. Organization-Aware Ingestion Architecture

```mermaid
flowchart TB
    JWT["Bearer Access JWT (verified org_id claim)"]
    Dep["get_active_org_principal (re-checks active membership)"]
    Perm["RBAC Permission Check (source_systems:* / ingestion:*)"]
    RLS["PostgreSQL FORCE ROW LEVEL SECURITY (customer360_app)"]
    FK["Composite Tenant FKs (source_system_id, org_id) & (batch_id, org_id)"]
    Store["Private Storage Path: var/uploads/<org_uuid>/<file_uuid>.<ext>"]

    JWT --> Dep
    Dep --> Perm
    Perm --> Store
    Perm --> RLS
    RLS --> FK
```

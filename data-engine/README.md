# Data Engine (`data-engine/`)

**Status:** Phase 0 placeholder — **no ETL code implemented yet.**  
**Target Phase:** Phase 3 (Data Ingestion & ETL) and Phase 4 (Identity Resolution)  
**Planned Stack:** Python, Pandas, SQL

Planned responsibilities:
- Source adapters for CSV and `.xlsx` uploads.
- Lifecycle stages: `Extract → Validate → Normalize → Transform → Match → Load → Monitor`.
- Deterministic identity resolution (never auto-merging on name alone), conflict flagging, and 6-dimension data quality reporting.

See [DATA_ENGINEERING.md](../docs/architecture/DATA_ENGINEERING.md).

# Data Engine (`data-engine/`)

**Status:** Phase 3 complete — Reusable, framework-agnostic ETL package (`c360_data_engine`) operational. Identity resolution & merging remain deferred to Phase 4.

## Package Structure
- `c360_data_engine/ingestion/`: Safe file inspection (`file_inspector.py`: extensions, MIME signal, magic bytes, UTF-8/BOM, ZIP-bomb ratio & entry caps, macro rejection, worksheet selection) and streaming parsers (`file_parser.py`).
- `c360_data_engine/validation/`: Centralized contracts for 7 dataset types (`schema_registry.py`) and file/row validators supporting multiple errors per row (`validation_engine.py`).
- `c360_data_engine/transformation/`: Deterministic normalizers (`normalization.py`) and non-merging canonical transforms + SHA-256 `record_hash` (`transformation.py`).
- `c360_data_engine/quality/`: Unweighted factual validation & data-quality summary builder (`summary.py`).
- `scripts/generate_fixtures.py`: Programmatically generates 10 synthetic CSV/XLSX test fixtures (zero real PII).
- `tests/test_data_engine.py`: Fast standalone unit tests.

## Commands
```powershell
# Windows (PowerShell)
cd "d:\Customer 360\data-engine"
..\backend\.venv\Scripts\python.exe scripts\generate_fixtures.py
..\backend\.venv\Scripts\python.exe -m pytest -v
..\backend\.venv\Scripts\python.exe -m ruff check .
```

See [PHASE_3_ETL_ARCHITECTURE.md](../docs/phase-3/PHASE_3_ETL_ARCHITECTURE.md) and [PHASE_3_DATA_VALIDATION.md](../docs/phase-3/PHASE_3_DATA_VALIDATION.md).

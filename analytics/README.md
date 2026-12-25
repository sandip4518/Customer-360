# Customer 360 Analytics Package (`analytics/`)

Contains offline validation scripts, SQL reference definitions, and metric registry documentation supporting `backend/app/analytics/`.

- Production online analytical queries execute in PostgreSQL via SQLAlchemy 2.x inside `backend/app/analytics/` under `FORCE ROW LEVEL SECURITY` (`customer360_app`).
- No commerce ingestion loader is implemented in Phase 6 (out of scope).
- See [PHASE_6_METRIC_DEFINITIONS.md](../docs/phase-6/PHASE_6_METRIC_DEFINITIONS.md) and [PHASE_6_IMPLEMENTATION_PLAN.md](../docs/phase-6/PHASE_6_IMPLEMENTATION_PLAN.md).

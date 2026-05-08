# Operations Runbook

> Operator + dev runbook for RenewedProject (trademark-monitor).
> Phase 0 skeleton. Populated per Phase 4 (Database) Step 11 + Phase 10 (Cutover).

---

## Status

🟡 **Phase 0 skeleton** — content added per phase deliverables.

Source: `roadmap/phases/phase_00_workspace_setup.md §4` Deliverables —
"`docs/` skeleton للـ runbook + ops handoff (per `02_database/future/01_*.md §16.1 step 11`)".

---

## Table of Contents (planned)

1. **Local Development Setup** — Phase 0 (this file).
2. **PostgreSQL 16 Setup** — Phase 4 (`02_database/future/01_*.md §16.1 step 11`).
3. **Alembic Migrations** — Phase 4 (`decisions/baseline/A5_alembic.md`).
4. **Backup + Restore** — Phase 4 + Phase 6 (MaintenanceService).
5. **Logging + Sentry** — Phase 3 (`decisions/baseline/F16_sentry.md`).
6. **Server / Client / Standalone Topology** — Phase 9 (`layers/07_lifecycle/future/00_*.md §9`).
7. **Cutover Procedure** — Phase 10 (`roadmap/phases/phase_10_cutover.md`).
8. **Rollback Plan** — Phase 10 (`roadmap/03_migration_strategy.md §3.5`).
9. **Monitoring** — Phase 3 + Phase 10 (24-hour monitoring window).
10. **Disaster Recovery** — Phase 6 (DR drill = MaintenanceService per Manifest §4.14).

---

## Phase 0: Local Development Setup

### Prerequisites

- Python 3.13 (per `decisions/baseline/A1_python.md`).
- Docker + docker-compose (for PostgreSQL 16 test harness).
- Git.

### Quick Start

```bash
# 1. Clone + enter directory
git clone <repo-url>
cd RenewedProject

# 2. Create venv + install
python -m venv .venv
source .venv/bin/activate         # Linux/Mac
# OR
.venv\Scripts\activate            # Windows

pip install -e ".[dev]"

# 3. Install pre-commit hooks
pre-commit install

# 4. Start PostgreSQL test harness
docker compose -f docker-compose.test.yml up -d

# 5. Verify setup
ruff check src tests
ruff format --check src tests
mypy src/shared_primitives src/configuration src/database
pytest
pre-commit run --all-files
```

### Stopping Test Harness

```bash
# Stop containers (preserves data volume)
docker compose -f docker-compose.test.yml down

# Stop + delete data (clean slate)
docker compose -f docker-compose.test.yml down -v
```

---

## Subsequent Sections (Phase-Driven Population)

Each subsequent phase populates its relevant runbook section per phase completion checklist.

| Section | Populated by Phase |
|---------|---------------------|
| §2 PostgreSQL Setup | Phase 4 |
| §3 Alembic | Phase 4 |
| §4 Backup + Restore | Phase 4 + Phase 6 |
| §5 Logging + Sentry | Phase 3 |
| §6 Topology | Phase 9 |
| §7 Cutover | Phase 10 |
| §8 Rollback | Phase 10 |
| §9 Monitoring | Phase 3 + Phase 10 |
| §10 DR | Phase 6 |

---

> **Date**: 2026-05-07.
> **Status**: Phase 0 setup section complete. Other sections deferred per phase ordering.

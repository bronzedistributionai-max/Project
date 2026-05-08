# RenewedProject — Trademark Monitor

> Trademark case monitoring desktop application. Rewrite-from-scratch of legacy `Code/` codebase.

---

## Status

🟡 **Phase 0 — Workspace Setup** (in progress).

Per `reports/roadmap/01_master_roadmap.md`:
- Phase 0: Workspace Setup ← **current**
- Phase 1: Cross-Cutting Primitives (Eventing + Reliability)
- Phase 2: Configuration & Identity
- Phase 3: Logging & Diagnostics
- Phase 4: Database (PostgreSQL 16 + SQLAlchemy 2.0 Core)
- Phase 5: Business Logic (pure functions)
- Phase 6: Services & Jobs
- Phase 7: Communication (FastAPI + SSE)
- Phase 8: UI (PyQt6)
- Phase 9: Lifecycle Composition
- Phase 10: Cutover

---

## Source-of-Truth

كل قَرار في المشروع له citation موَثَّق. Hierarchy (per `layers/00_FUTURE_ARCHITECTURE_RULES.md §10`):

| Tier | المَصدر |
|------|---------|
| 1 | `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` (ownership + cross-layer governance) |
| 1 | `layers/00_FUTURE_ARCHITECTURE_RULES.md` (قَواعِد كل future) |
| 1 | `layers/00_INITIAL_LAYER_MAP.md` (8 layers + Closed by Default) |
| 1 | `layers/00_CROSS_CUTTING_PRIMITIVES_*.md` (Eventing + Reliability primitives) |
| 2 | `layers/[N]/future/` per-layer architectures + blueprints |

Project-specific decisions في `reports/decisions/`:
- `baseline/A1-J25` — 25 baseline tooling decisions.
- `manifest_closures/01-04` — 4 Manifest §7.1 closures (FastAPI / APScheduler / Sentry / msvcrt).
- `user_overrides/01-02` — 2 user overrides (Q-01 no legacy data + Q-02 implicit inferences accepted).

Roadmap في `reports/roadmap/`:
- Master roadmap + 11 phase files + 11 evidence files.

---

## Setup

### Prerequisites

- **Python 3.13** (per `decisions/baseline/A1_python.md`).
- **Docker** (for PostgreSQL 16 test harness, per `decisions/baseline/A2_postgresql.md`).
- **Git** with pre-commit support.

### Installation

```bash
# Clone repository
git clone <repo-url>
cd RenewedProject

# Create virtual environment (Python 3.13)
python -m venv .venv
source .venv/bin/activate   # Linux/Mac
# OR
.venv\Scripts\activate      # Windows

# Install with dev dependencies
pip install -e ".[dev]"

# Install pre-commit hooks (per decisions/baseline/I24_pre_commit.md)
pre-commit install

# Start PostgreSQL test harness (for development + integration tests)
docker compose -f docker-compose.test.yml up -d
```

### Verify Setup

```bash
# Lint + format check
ruff check src tests
ruff format --check src tests

# Type check (core packages only — strict mode)
mypy src/shared_primitives src/configuration src/database

# Run tests (Phase 0 = empty pass)
pytest

# Run pre-commit on all files
pre-commit run --all-files
```

---

## Architecture

### 10 Top-Level Packages تَحت `src/`

Each package corresponds to a layer (per `layers/00_INITIAL_LAYER_MAP.md`):

| Package | Layer | Purpose |
|---------|-------|---------|
| `shared_primitives/` | Cross-Cutting | Eventing + Reliability + threading + correlation primitives |
| `file_safety/` | Shared Foundation | Path/name validation primitives (Manifest §4.6) |
| `configuration/` | 06 | Settings registry + secrets + identity context |
| `logging_diagnostics/` | 08 | Structured logging + Sentry + observability |
| `database/` | 02 | PostgreSQL repositories + Alembic migrations |
| `business_logic/` | 03 | Pure deterministic domain functions |
| `services/` | 05 | Application Services + scheduler + jobs |
| `communication/` | 04 | FastAPI server + ApiClient + SSE |
| `ui/` | 01 | PyQt6 windows + dialogs + Gateway pattern |
| `lifecycle/` | 07 | Composition root + boot orchestration |

### Layered Dependencies (Coding-Time)

```
UI → Application Services (Services) → Business Logic → Database (Repositories)
                                    ↑
        Cross-Cutting + File Safety  (Horizontal foundations — لا تَستورِد من verticals)
                                    ↑
        Lifecycle (orchestrates verticals — boot/shutdown only)
        Logging (consumed by all — cross-cutting)
```

Per `layers/00_FUTURE_ARCHITECTURE_RULES.md §2`.

---

## Project Documentation

- **Roadmap**: `reports/roadmap/01_master_roadmap.md`
- **Phase Specs**: `reports/roadmap/phases/phase_NN_*.md` (11 files)
- **Acceptance Gates**: `reports/roadmap/06_acceptance_gates.md`
- **Risk Register**: `reports/roadmap/05_risk_register.md`
- **Tripwires**: `reports/roadmap/04_carry_forward_tripwires.md`
- **Migration Strategy**: `reports/roadmap/03_migration_strategy.md`

---

## Legacy Code Policy

`Code/` (legacy folder) is **read-only reference**. Per `reports/policies/01_legacy_code_policy.md`:

- ❌ NO Edit / Move / Rename / Delete on `Code/`.
- ❌ NO copy-paste from `Code/` to `src/`.
- ✅ Read + Grep allowed for understanding behavior.
- ✅ Code rewrite from scratch — preserve guarantees, NOT implementations.

---

## Key Design Decisions

### Architecture Stack (per baselines)

| Concern | Choice | Source |
|---------|--------|--------|
| Language | Python 3.13 | A1 |
| Database | PostgreSQL 16 | A2 |
| DB Driver | psycopg 3.2-3.3 | A3 |
| ORM | SQLAlchemy 2.0 Core (NOT ORM/Session) | A4 |
| Migrations | Alembic 1.14+ | A5 |
| Validation | Pydantic v2 (≥2.9) | B6, B7 |
| HTTP Server | FastAPI 0.110+ | C8, manifest_closures/01 |
| ASGI | uvicorn[standard] 0.30+ | C9 |
| HTTP Client | httpx 0.27+ | C11 |
| Scheduler | APScheduler 3.x (NOT 4.x) | D12, manifest_closures/02 |
| UI | PyQt6 6.7+ (GPL v3) | E13 |
| Secrets | pywin32 DPAPI + cryptography Fernet | F14, F15 |
| Error Reporting | sentry-sdk 2.0+ | F16, manifest_closures/03 |
| Excel | openpyxl 3.1.5+ | G17 |
| Single-Instance | msvcrt (stdlib, Windows-only) | H19, manifest_closures/04 |

### Tooling

| Tool | Version | Purpose |
|------|---------|---------|
| pytest | 8.3+ | Test runner |
| Hypothesis | 6.110+ | Property-based testing (selective) |
| ruff | 0.6+ | Lint + format (replaces Flake8 + isort + Black) |
| mypy | 1.13+ | Type checking (strict on core packages) |
| pre-commit | 3.8+ | Pre-commit hooks (mandatory) |

---

## Operations

### Runbook

See `docs/runbook.md` (skeleton — populated per `02_database/future/01_*.md §16.1 step 11` during Phase 4 + Phase 10).

### Topology

The application supports 3 modes (per `layers/00_INITIAL_LAYER_MAP.md §6`):
- **standalone** — single PC, full UI + DB.
- **server** — headless host, serves clients via HTTP/SSE.
- **client** — UI on remote PC, connects to server.

> **Server is headless** (per `01_ui/future/00_*.md line 1668`). NO PyQt6 imports in server-side code.

### Platform

**Windows-first** initially (per `decisions/manifest_closures/04_msvcrt_closure.md`). Cross-platform deferred to future work.

---

## License

GPL v3 or later (constrained by PyQt6 licensing per `decisions/baseline/E13_pyqt6.md` line 65).

---

## Contributing

Phase 0 is currently being executed. Contributing guidelines + dev workflow documented post-Phase-0.

Pre-commit hooks are **mandatory** (per `decisions/baseline/I24_pre_commit.md`). NEVER `git commit --no-verify` بدون توثيق صَريح في `decisions/user_overrides/`.

---

> **Date**: 2026-05-07.
> **Phase**: 0 (Workspace Setup).

"""Test suite for RenewedProject (trademark-monitor).

Source-of-Truth:
- `decisions/baseline/I20_pytest.md` — pytest 8.3+ as foundation.
- `decisions/baseline/I21_hypothesis.md` — Hypothesis 6.110+ for selective property-based testing.
- `reports/roadmap/06_acceptance_gates.md §4` — test categories + coverage targets.

Test Categories:
- `unit`        — pure logic, per function/class.
- `preservation` — invariants from `current/preservation_summary` mapped 1:1.
- `acceptance`   — conditions from `future/00_*.md § Acceptance` mapped 1:1.
- `integration`  — cross-layer flows (marked `@pytest.mark.integration`).
- `smoke`        — end-to-end happy path.

Coverage Targets:
- core packages (shared_primitives, configuration, database) ≥ 90% line + 100% branch on invariants.
- non-core packages ≥ 80% line.

Markers (per pyproject.toml [tool.pytest.ini_options]):
- `integration` — integration tests (require running services).
- `slow` — slow tests (>1s).
"""

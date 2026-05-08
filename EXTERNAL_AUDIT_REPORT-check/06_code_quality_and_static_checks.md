# Code Quality And Static Checks

## Gate results

Independent local command evidence:

| Gate | Result |
| --- | --- |
| Ruff check | PASS |
| Ruff format check | PASS |
| mypy over `src` | PASS |
| pytest | PASS |

These are meaningful but incomplete.

## mypy strictness

Status: **REQUIRED FIX**.

Evidence:

- `pyproject.toml` has global `[tool.mypy] strict = false`.
- Strict overrides exist for `shared_primitives.*`, `database.*`, `configuration.*`, `logging_diagnostics.*`, and `business_logic.*`.
- No equivalent strict override was found for `services.*`.

Conclusion:

`mypy src` passing is not proof that Services are strictly typed. Phase 6 relies heavily on Protocol boundaries, but the package implementing those boundaries is not under strict mypy enforcement.

## Ruff per-file ignores

Status: **WARNING**.

Evidence:

`pyproject.toml` contains broad service-level per-file ignores for:

- `BLE001`
- `S110`
- `SIM105`
- `C901`
- `PLR0911`
- `PLR0912`
- `PLR0915`

Conclusion:

These ignores allow broad exception handling, silent exception handling, and complex methods in the package where orchestration complexity is already highest. Some exceptions may be intentional, but the scope is wider than the audit can accept as low-risk.

## Static event checks

Status: **REQUIRED FIX**.

Evidence:

- `tests/unit/services/test_static_invariants.py` scans `src/services` for publish calls and local event constant classes.
- The same static check does not scan `src/database` or `src/logging_diagnostics`.
- Database code publishes events through `AuditEventPublisher`.
- Logging code subscribes to audit events.

Conclusion:

The static check blocks a narrow Services-only raw-event failure mode. It does not prove the project-wide EventNames invariant.

## Complexity and silent failures

Status: **WARNING**.

Evidence:

- `src/services/application/case_service.py` has `_safe_audit_write(...)` and catches broad `Exception`, then suppresses the failure.
- Broad exception and silent-exception Ruff rules are ignored for services.

Conclusion:

The code intentionally allows degraded audit writes. That may be a product decision, but it conflicts with the repository-level audit design that fails domain writes if audit insert fails.


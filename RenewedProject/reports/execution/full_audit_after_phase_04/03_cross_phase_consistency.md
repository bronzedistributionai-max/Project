# Cross-Phase Consistency Checks

> Concerns that span two or more phases.

---

## 1. Layer-import boundary verification

**Method**: `grep -r 'from <other-layer>' src/<layer>/` for every (layer, other-layer) pair where direct import is forbidden by Architecture Rules §3.

| Source layer | Forbidden imports | Result |
|--------------|-------------------|--------|
| `shared_primitives` | PyQt6, fastapi, sqlalchemy, sentry_sdk, configuration, database, communication, services, ui, lifecycle, business_logic, logging_diagnostics | ✅ Clean (only stdlib + Phase 1 self-imports). |
| `configuration` | PyQt6, fastapi, sqlalchemy, winreg, database, communication, services, ui, lifecycle, business_logic, logging_diagnostics | ✅ Clean. |
| `logging_diagnostics` | PyQt6, fastapi, sqlalchemy, configuration (direct runtime), database, communication, services, ui, lifecycle, business_logic | ✅ Clean — only `from shared_primitives.contracts/correlation/events`. SecretProvider consumed via injection at Phase 9 wiring, NOT direct import. |
| `database` | PyQt6, fastapi, communication, services, ui, lifecycle, business_logic, logging_diagnostics | TBC — see §2 below. |

### Database layer imports (full audit)

```
$ grep -r '^from \(communication\|services\|ui\|lifecycle\|business_logic\|logging_diagnostics\|fastapi\|PyQt6\)' src/database/
(no results)
```

✅ Database does not import any forbidden layer.

```
$ grep -r '^from \(configuration\|shared_primitives\)' src/database/
src/database/contracts/audit_payload.py: from configuration.identity import AuditContext
src/database/repositories/case_repository.py: from configuration.identity import AuditContext
src/database/repositories/settings_storage_repository.py: from configuration.identity import AuditContext
src/database/audit/audit_payload_builder.py: from configuration.identity import AuditContext
src/database/audit/audit_event_publisher.py: from shared_primitives.events import EventNames, EventPublisher
src/database/audit/audit_failure_latch.py: from shared_primitives.events import EventNames
src/database/lifecycle/database_lifecycle.py: from configuration.models.database_config import DatabaseConfig
src/database/engine/database_engine.py: from configuration.models.database_config import DatabaseConfig
src/database/repositories/base_repository.py: (none direct - only sqlalchemy)
src/database/contracts/*.py: from configuration.identity import AuditContext (where audit-bearing)
```

**Finding**: Database imports `configuration.identity.AuditContext` and `configuration.models.database_config.DatabaseConfig` directly. Per Architecture §12.2.1: "Database does NOT import `app_config`" — but importing `DatabaseConfig` (the typed DTO) is the canonical injection contract. Architecture §12.2.4 is explicit: "Application Services derive `AuditContext` from explicit `IdentityContext` and pass `audit_ctx` to Repository". Database imports the **types** (Pydantic model class), not the runtime singletons.

**Severity**: PASS. Type imports of immutable Pydantic DTOs are the canonical injection pattern. No runtime Configuration access.

---

## 2. Identity propagation contract (RCG-003 / F-013)

**Claim** (Phase 4 D-08, Blueprint §6.5): Database does NOT read ContextVars; AuditContext flows through explicit parameter only.

**Verification**:
```
$ grep -r 'ContextVar' src/database/
(no results)
$ grep -r 'current_user.get\|current_ip.get\|current_scope.get' src/database/
(no results)
$ grep -r 'audit_ctx: AuditContext' src/database/contracts/
src/database/contracts/case_repository.py: 5 audit-bearing methods all have `audit_ctx: AuditContext`
src/database/contracts/settings_storage_repository.py: `set(...) audit_ctx: AuditContext`
```

✅ RCG-003 / F-013 satisfied at Protocol level.

`MissingAuditContextError` is raised by `audit_payload_builder._validate_audit_context` when `audit_ctx is None or not audit_ctx.actor`. ✅

---

## 3. Post-commit hook contract (RCG-003 / F-012)

**Claim**: Canonical name is `register_post_commit_hook(callback)` + `tx.commit_hook` property.

**Verification**:
- Phase 4 `database/engine/transaction_context.py` line 99: `def register_post_commit_hook(self, callback: PostCommitHook) -> None`. ✅
- Phase 4 line 121: `@property\n    def commit_hook(self) -> Callable[[PostCommitHook], None]`. ✅
- Phase 1 `shared_primitives/events/event_publisher.py` Protocol uses `commit_hook: CommitHook` parameter on `publish_after_commit`. ✅
- No occurrences of legacy `register_post_write_hook` in src/. ✅

```
$ grep -r 'register_post_write_hook' src/
(no results)
```

✅ RCG-003 / F-012 satisfied across all phases.

---

## 4. Canonical event-name discipline (TW-10 / Phase 1 §7.4.1)

**Claim**: Only `event_names.py` has raw event-name string literals; all other code references `EventNames.X` constants.

**Verification**:
```
$ grep -rn "'audit_log\.failure'\|'change_log\.invariant_violation'\|'audit\.write_failed'" src/
(only in event_names.py + observers/markers/registry.py marker comments referencing the canonical names)
```

✅ All Phase 3 + Phase 4 observers reference `EventNames.X` constants.

---

## 5. Closed-list payload schema discipline

**Claim** (Phase 1 D-15): EventEnvelope payload must be a frozen dataclass instance, not a raw dict.

**Verification at Phase 4**:
- `database/audit/audit_event_publisher.py` lines 21-43 define 3 frozen `@dataclass(frozen=True, slots=True)` payload classes (`_AuditLogFailurePayload`, `_AuditFineGrainedPayload`, `_DbHealthPayload`). ✅
- `publish_audit_log_failure` constructs the typed payload before forwarding to `_publisher.publish(...)`. ✅

✅ Payload contract preserved.

---

## 6. mypy gate scope across phases

**Finding**: The mypy gate scope was inconsistently set across phases.

| Phase | Reported gate command | Actual scope |
|-------|----------------------|--------------|
| 0 | `mypy src/shared_primitives src/configuration src/database` | 3 empty src/ packages — 3 files. |
| 1 | `mypy src/shared_primitives/` | shared_primitives only — 34 files. |
| 2 | `mypy src/configuration/` + `mypy src/` | configuration + Phase 1 — 95 files. |
| 3 | `mypy src/logging_diagnostics tests/unit/logging_diagnostics` | Logging src + Logging tests — 88 files. |
| 4 | `mypy src/database tests/unit/database` + `mypy src` | Database src + Database tests + whole src — 71 / 204 files. |

**Result**: As of this audit (`mypy src tests`):
- `mypy src` → 204 files clean ✅
- `mypy src tests` → 67 errors in **`tests/unit/configuration/`** (Phase 2 tests) + minor issues in `tests/unit/logging_diagnostics/` and `tests/unit/database/` that I missed during phase closure.

**Severity**: WARNING (was always behaving this way; documented gate scope was per-phase).

**Recommendation**: Add an explicit project-wide mypy gate ranged `mypy src tests` to the audit cycle going forward. Pre-commit currently runs mypy on `src/` per `.pre-commit-config.yaml`; consider extending to tests OR explicitly carving out a tests-mypy policy with relaxed config.

---

## 7. ruff format gate drift

**Finding**: `ruff format --check src tests` reports 2 files needing reformat:
- `src/configuration/secrets/dpapi_backend.py` (Phase 2) — `assert _win32crypt is not None  # narrow ...  # noqa: S101` line is too long for the current ruff line length; ruff wants to wrap.
- `src/shared_primitives/events/event_bus.py` (Phase 1) — trailing 2 blank lines at EOF.

**Cause**: Likely a ruff version difference between phase closure and the current audit run, OR earlier phase closures used `ruff format` (auto-fix) instead of `ruff format --check`. The pre-commit hook would auto-fix these; CI (if --check) would flag them.

**Severity**: WARNING (cosmetic; auto-fix one-shot resolves).

---

## 8. pre-commit gate scope

**Verification**: `.pre-commit-config.yaml` has 12 hooks: ruff + ruff-format + mypy + standard hooks (yaml/large-files/merge-conflicts/private-key/EOF/trailing-whitespace/check-toml/json/mixed-line-ending).

**Verification of post-Phase-4 state**: NOT explicitly run during Phase 4 closure (Phase 4 99_completion.md does NOT show a `pre-commit run --all-files` block). Phase 0/1/2 closures DID show this block. **Phase 3 + Phase 4 reports omitted this verification.**

**Severity**: WARNING (gate discipline drift from Phase 3 onward).

---

## 9. Test determinism

**Finding**: `tests/unit/database/repositories/test_occ_property.py::test_generation_strictly_increases_property` is non-deterministic because:
1. The `column_meta_repo` fixture is `@pytest.fixture` (function-scoped).
2. Hypothesis calls the test function with multiple samples per invocation.
3. The same fixture instance is shared across samples within a single test call.
4. The test inserts into `column_meta` with `(scope='guard_test', field_name=...)`. If Hypothesis samples a duplicate `field_name` in different examples, the UNIQUE partial index trips.

**Status**: Phase 4 99_completion.md claimed "550 passed" — this was true at moment of writing; Hypothesis subsequently cached a falsifying example and the test now fails reproducibly.

**Severity**: REQUIRED FIX (must fix before claiming gate green).

---

## 10. Roadmap document drift

| Phase | Drift |
|-------|-------|
| 1 | `roadmap/phases/phase_01_cross_cutting_primitives.md` lines 44-45 still list `cancellation/` + `progress/` directories that don't exist. Phase 1 §3.1 acknowledged this but never fixed. |
| 4 | `phase_04_database.md` §6.4 still says "core packages target ≥ 90% line + 100% branch on invariants" — the project doesn't measure branch coverage; the 87 tests are unit, not coverage-targeted. Documentation drift. |

**Severity**: WARNING (documentation drift; non-blocking).

---

## 11. AuditFailureLatch threshold semantic

**Phase 4 D-10 claim**: After threshold tripped, the latch resets the counter to 0 (so the next streak starts fresh).

**Verification** (`audit_failure_latch.py` lines 71-86): Yes, after `tripped = True` the latch sets `self._state.consecutive_failures = 0`. ✅

**However**: Blueprint §9.4 line 770 says: "**The latch prevents duplicate alert events.**" — meaning the latch should NOT trip again on the next failure even if it was reset, until explicit conditions (e.g., a successful audit-write resets the latch). The current implementation will publish another `audit_log.failure` event on the next 3 consecutive failures.

**Severity**: WARNING (interpretation question — the Blueprint wording is ambiguous; current behavior is "trip on every threshold-of-N consecutive failures", which is reasonable but might over-publish during sustained outages). Worth a Phase 9 amendment + decision-log entry.

---

## 12. with_audit transaction-scoping

**Phase 4 D-09 claim**: "On audit_repo failure → `AuditWriteError` propagates → outer `with` rolls back."

**Verification**: `audit_transaction.py` `with_audit(transaction, ...)` accepts a `TransactionContext` parameter, but `history_repo.append()` ignores it and calls `self._engine.begin() as conn:` (a separate transaction). On PostgreSQL these are NESTED savepoints if the outer transaction is open, but the current implementation does NOT pass the active `Connection` to history_repo.

**Implication**: The atomicity guarantee is weaker than the Blueprint claims (BUG-02 / BUG-03: business-write + audit-row in **same transaction**). On SQLite this works because SQLite serializes all writes; on PostgreSQL with multiple connections this could lead to a business-write committing before the audit-row INSERT fails.

**Severity**: REQUIRED FIX (semantics break the BUG-02 / BUG-03 contract on PostgreSQL).

---

> **التاريخ**: 2026-05-08.

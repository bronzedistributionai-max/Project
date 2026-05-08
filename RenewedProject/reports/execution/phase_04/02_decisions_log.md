# Phase 4 — Decisions Log

> Every decision = file:line citation OR explicit implicit-inference declaration.

---

## D-01: 11 sub-package layout

**Decision**: Create 11 sub-packages under `src/database/`:
`engine/`, `schema/` (with `tables/` sub-folder), `contracts/`, `audit/`, `repositories/`, `dynamic_fields/`, `search/`, `migrations/` (with `versions/`), `lifecycle/`, plus top-level `errors.py` + `__init__.py`.

**Source**: `phase_04_database.md §4` deliverables table; `02_database/future/01_*.md §5/§7/§8/§9/§10/§11/§12` package-shape implications.

**Rationale**: Matches blueprint canonical layout. Each sub-package has clear single responsibility. Public surface re-exported from top-level `__init__.py` per Phase 1+2+3 pattern.

---

## D-02: SQLAlchemy 2.0 Core only — NO ORM/Session

**Decision**: Use SQLAlchemy 2.0 Core (`select`, `insert`, `update`, `delete`, `func`, `MetaData`, `Table`, `Column`); NEVER `from sqlalchemy.orm import Session/sessionmaker/relationship/backref/mapper/declarative_base`.

**Source**: `decisions/baseline/A4_sqlalchemy.md` lines 33-44 (forbidden ORM); Blueprint §4.4-§4.5; Phase 4 spec §9.1 static checks.

**Rationale**: Matches baseline. ORM hides transaction lifecycle + creates implicit Session state which conflicts with explicit `with engine.begin()` pattern needed for OCC + audit-with-operation atomicity.

**Static check**: ruff custom rule (deferred to Phase 9 composition root tests since runtime check requires module imports).

---

## D-03: psycopg 3 driver — `postgresql+psycopg://` URL

**Decision**: `postgresql+psycopg://` SQLAlchemy URL prefix; psycopg 3.2-3.3 binary; NEVER psycopg2 / asyncpg / aiopg.

**Source**: A3 baseline lines 7-9 + 36-39.

**Rationale**: Baseline-mandated; psycopg3 is the only PG3-compatible driver pinned for the project.

---

## D-04: SQLite-as-test-dialect for fast unit/integration tests; PostgreSQL for production + acceptance gates

> 🔴 **REVOKED 2026-05-08 per D-24** (`reports/execution/fixes_after_full_audit/03_fixes_applied.md`).
> Reason: user directive 2026-05-08 — PostgreSQL is the **only** source of truth for the Database layer; SQLite is forbidden as an acceptance test. The implicit inference II-PH4-01 that this decision built on is invalid and never had Blueprint authorization.
> Replacement: see D-24 below.

**Decision**: All Phase 4 unit + integration tests run against **SQLite-via-SQLAlchemy in-memory** by default. Tests that exercise PostgreSQL-specific features (JSONB ops, pg_trgm, declarative partitioning, generated columns STORED, advisory locks, SERIALIZABLE) are gated with `@pytest.mark.integration` markers and skipped on SQLite. Real PostgreSQL container (Docker Compose) is the acceptance harness pre-cutover.

**Source**: Implicit inference (II-PH4-01) declared here: blueprint §15.2 specifies "PostgreSQL test instance per CI run" but acknowledges this requires Docker. The user's environment + dev iteration loop benefits from a SQLite fast-path for the dialect-portable invariants (OCC, soft delete, transaction atomicity, audit-with-operation, generation guard).

**Rationale**:
- Most invariants tested at the SQL-Core abstraction layer are dialect-portable.
- PostgreSQL-specific features (JSONB structural CHECK, pg_trgm GIN partial index) are gated behind `@pytest.mark.integration` skipped on SQLite.
- Docker Compose harness already shipped Phase 0 — available when integration acceptance pass is required.
- Matches industry standard pattern: SQLAlchemy test fixtures use `:memory:` for fast iteration.

**Limitations documented**:
- JSONB type → SQLAlchemy `JSON` type (works on both SQLite + PG); PG-specific operators tested separately.
- pg_trgm not available on SQLite → tests for substring search use SQLite `LIKE` and assert behavioral equivalence at the result-set level.
- Advisory locks (`pg_advisory_xact_lock`) not available on SQLite → tests for advisory locks are integration-only.
- Generated columns STORED — SQLAlchemy emits dialect-aware DDL; SQLite supports generated columns since 3.31.

---

## D-05: `TransactionContext` is the canonical Phase 4 abstraction; uses Phase 1 RCG-003 / F-012 method names

**Decision**: Create `database.engine.transaction_context.TransactionContext` Protocol + concrete `_SqlAlchemyTransactionContext`. Methods:
- `__enter__` / `__exit__` (context manager)
- `connection` (read-only property exposing the SQLAlchemy `Connection`)
- `register_post_commit_hook(callback: Callable[[], None]) -> None` (canonical RCG-003 / F-012)
- `commit_hook` property — same registration token as method (per Architecture §12.1.2)
- `rollback()` (explicit; usually `__exit__` on exception)

**Source**: Blueprint §6.4 + §8.1 + §6.5 + Architecture §12.1.2 + Cross-Cutting Blueprint §11.3 (RCG-003 / F-012 reconciliation).

**Rationale**: Matches canonical naming. `commit_hook` property allows the consumer-facing pattern `event_publisher.publish_after_commit(commit_hook=tx.commit_hook)` straight from Cross-Cutting Eventing.

---

## D-06: Repository contracts as `typing.Protocol` (NOT abstract base classes)

**Decision**: Each Repository contract is `@runtime_checkable Protocol` in `database/contracts/<entity>_repository.py`. Concrete implementations in `database/repositories/<entity>_repository.py` are plain classes (NOT subclasses of an ABC).

**Source**: Phase 1 + 2 + 3 pattern (every Protocol uses `runtime_checkable Protocol` not ABC). Blueprint §7 names them "interfaces / abstract base classes" — both options listed; Protocol chosen for consistency.

**Rationale**:
- Phase 1 EventSubscriber, Phase 2 SecretProvider, Phase 3 Sink + ExternalReporter + DiagnosticCollector + HealthCheck all use Protocol.
- Protocol allows duck-typing in tests (mock objects don't need to inherit from anything).
- `runtime_checkable` enables `isinstance(obj, RepoProto)` checks where useful.

---

## D-07: `DatabaseEngine` private singleton, owned by Lifecycle (Phase 9)

**Decision**: `DatabaseEngine` class lives in `database/engine/database_engine.py`. Constructor takes `DatabaseConfig` + optional `engine_factory`. Provides `transaction()` context manager. NOT exposed via getter. NOT importable as a module-level singleton from outside Database.

**Source**: Blueprint §6.1 line 257-266 (the highlighted blockquote).

**Rationale**: Matches Blueprint constraint. Lifecycle (Phase 9) constructs once and injects into Application Services; no service-locator pattern.

---

## D-08: `AuditContext` consumed as explicit parameter — fail-close on missing

**Decision**: Every audit-bearing Repository write method (`insert`, `update`, `delete_soft`, `restore`, `batch_update`, `mark_notified_batch`, `purge_old`) has `audit_ctx: AuditContext` as **required keyword-only argument**. Repository raises `MissingAuditContextError` when audit_ctx has empty `actor`. Database does NOT read ContextVars.

**Source**: Architecture §12.1.8 + Blueprint §6.5 + Phase 4 spec §6.1.

**Rationale**: RCG-003 / F-013 canonical. AuditContext is from Phase 2 `configuration.identity.AuditContext` (already shipped with `from_identity` factory).

---

## D-09: `with_audit` boundary in `database/audit/audit_transaction.py`

**Decision**: Function `with_audit(transaction, operation_callable, audit_ctx, audit_payload, history_repo)` invokes the operation inside the transaction, then appends audit row via `history_repo.append(...)`. On audit_repo failure → `AuditWriteError` propagates → outer `with` context manager triggers ROLLBACK (PostgreSQL/SQLite both support automatic ROLLBACK on exception).

**Source**: Blueprint §9.1 + §9.2.

**Rationale**: BUG-02 / BUG-03 atomicity. Audit row + business write share single transaction; audit failure invalidates whole.

---

## D-10: BUG-06 atomic-latch counter in `database/audit/audit_failure_latch.py`

**Decision**: `AuditFailureLatch` class holds an integer counter + RLock. `record_failure()` increments + checks threshold; `record_success()` resets. When counter reaches `_FAILURE_ALERT_THRESHOLD` (configurable, default 3), publishes canonical `audit_log.failure` event via injected `EventPublisher`.

**Source**: Blueprint §9.4 lines 770-771.

**Rationale**: Matches Blueprint canonical. Logging subscribes; UI subscriber dispatches tray balloon.

---

## D-11: Schema baseline as canonical (single revision) — no replay of historical 24 SQLite migrations

**Decision**: Alembic initial revision `0001_initial.py` creates ALL tables + indexes + constraints + extensions (pg_trgm + pgcrypto creation guarded with `IF NOT EXISTS`). NO multi-step migration replaying historical SQLite v1→v24 transitions.

**Source**: Architecture §10.1 Phase 1 + Blueprint §13.2 line 1133 ("single canonical version، not historical replay of 24 migrations") + Q-01 closure.

**Rationale**: Q-01 confirmed no legacy data; SQLite history is irrelevant; canonical schema = future-state only.

---

## D-12: Generated columns + JSONB CHECK constraints emitted via SQLAlchemy DDL events

> 🔴 **REVOKED 2026-05-08 per D-24** (`reports/execution/fixes_after_full_audit/03_fixes_applied.md`).
> Reason: user directive 2026-05-08 — JSONB structural CHECK is now emitted **inline** as `CheckConstraint("jsonb_typeof(user_fields) = 'object'", name='user_fields_is_object')` (per Blueprint §10.1 line 826 + §10.4 line 860 + §12.1 line 1028). The DDL-event indirection that this entry described was a SQLite portability hack; it is removed. JSONB column type is `sqlalchemy.dialects.postgresql.JSONB` (not generic `JSON`).
> Replacement: see D-24 below + B-03 fix in `reports/execution/fixes_after_full_audit/03_fixes_applied.md`.

**Decision**: Use SQLAlchemy 2.0 `Column(..., server_default=text(...))` + `CheckConstraint` for JSONB structural checks. Generated columns use `Computed(...)` (PG STORED). On SQLite, `Computed` emits `GENERATED ALWAYS AS (...) STORED` (supported since SQLite 3.31).

**Source**: Blueprint §10.4 + §10.5 + SQLAlchemy 2.0 docs.

**Rationale**: Single source of truth; same DDL emitted on both dialects; PG-specific JSONB operators wrapped in `func.jsonb_typeof`.

---

## D-13: pg_trgm helpers in `database/search/pgtrgm_helpers.py`; SQLite fallback uses `LIKE`

> 🔴 **REVOKED 2026-05-08 per D-24** (`reports/execution/fixes_after_full_audit/03_fixes_applied.md`).
> Reason: user directive 2026-05-08 — `SearchRepository` uses `pg_trgm` operators (`func.similarity(...)`) **directly**; there is no SQLite fallback and no dialect branching. The fallback was a SQLite portability hack that produced different result-set ranking on the two dialects, undermining acceptance.
> Replacement: see D-24 below + B-05 fix in `reports/execution/fixes_after_full_audit/03_fixes_applied.md`.

**Decision**: `SearchRepository.search(query, ...)` builds a `select` with `func.similarity(col, query)` on PostgreSQL; on SQLite (test dialect), falls back to `col.ilike(f'%{query}%')`. Dialect detection via `connection.dialect.name`.

**Source**: Blueprint §11.1-§11.6.

**Rationale**: Same Repository contract; same test behavior at the result-set level; pg_trgm-specific latency tests gated to PostgreSQL harness.

---

## D-14: ruff per-file-ignores for `src/database/**`

**Decision**: Add `[tool.ruff.lint.per-file-ignores]` block for `src/database/**/*.py` covering:
- RUF022 (sorted `__all__`): grouped-by-sub-package order intentional.
- N818 (typed-error names): blueprint names cannot change.
- S105 (hardcoded "passwords"): event-name string literals; column-name string literals; SQL identifier string literals.
- S110 / SIM105 / SIM117 / BLE001: fault-isolation and idiomatic Database resource handling patterns.
- E501: long lines in DDL definitions / Pydantic Field descriptions.
- C901: state machines (transaction lifecycle).
- PLC0415: lazy import of `psycopg` / `sqlalchemy` is not relevant (top-level imports OK), but Alembic `env.py` may need lazy import patterns.

**Source**: Same pattern as Phase 1 / 2 / 3.

---

## D-15: mypy strict for `database.*` with `disallow_any_explicit = false`

**Decision**: Update existing `[[tool.mypy.overrides]]` for `database.*` to **relax `disallow_any_explicit` to `false`** (was `true` from Phase 0).

**Source**: SQLAlchemy 2.0 typing — `Connection.execute(...)` returns `Result[Any]` until you call `.scalar_one()` etc.; raw row access requires `Any`. JSONB columns return `dict[str, Any]`. Same pattern as Phase 2 D-28 + Phase 3 D-14.

**Rationale**: Other strict rules still apply (no-untyped-def, warn-unused-ignores, etc.). Explicit `Any` only for SQLAlchemy result rows + JSONB payloads.

---

## D-16: Pydantic v2 frozen models for read DTOs; SQLAlchemy Core for writes

**Decision**: `Case`, `Status`, `ColumnMeta`, `AuditRow`, `Setting` returned to consumers are frozen Pydantic v2 dataclasses (consumer-facing). Internal SQL writes use SQLAlchemy Core directly without intermediate ORM objects.

**Source**: Phase 2 pattern (DatabaseConfig is Pydantic frozen); Phase 1 pattern (EventEnvelope is dataclass).

**Rationale**: Read DTOs benefit from Pydantic validation + immutability; write paths benefit from raw SQL Core.

---

## D-17: `IsolationLevel` enum + per-method default

**Decision**: `IsolationLevel` enum: `READ_COMMITTED` (default), `REPEATABLE_READ`, `SERIALIZABLE`. `TransactionContext.__init__(..., isolation: IsolationLevel = IsolationLevel.READ_COMMITTED)`. Repository methods accept optional `isolation` override.

**Source**: Blueprint §8.2 isolation-defaults table.

**Rationale**: Documented isolation per operation; SERIALIZABLE candidate for import (Blueprint §8.3) — chosen at runtime via parameter, not baked-in.

---

## D-18: `OptimisticLockError` + `ScopeViolationError` + `MissingAuditContextError` typed errors

**Decision**: All raised as subclasses of `DatabaseError` (which extends `CrossCuttingError` from Phase 1).

**Source**: Blueprint §7.1 failure modes; Phase 4 D-20 mirror of Phase 3 D-20.

**Rationale**: Uniform error hierarchy.

---

## D-19: All test fixtures live under `tests/_db_harness/`

**Decision**: Add `tests/_db_harness/__init__.py` + `tests/_db_harness/postgres_harness.py` (Docker-Compose-aware, gated by env var) + `tests/_db_harness/sqlite_harness.py` (in-memory, default). Fixtures: `db_engine` (session-scoped), `db_transaction` (function-scoped, rolls back).

**Source**: Blueprint §15.2 prerequisites + Phase 0 deliverable extension.

---

## D-20: `MissingAuditContextError` raised on empty actor

**Decision**: `AuditContext` validation: `actor` field non-empty, `actor_kind` non-empty. Repository write methods check at runtime; raise `MissingAuditContextError` if either empty.

**Source**: Architecture §12.1.8 + Blueprint §6.5 + Phase 2 IdentityContext + AuditContext shipped fields.

---

## D-21: Hypothesis tests for OCC + tombstone exclusion + generation guard

**Decision**: Per Phase 4 spec §6.4 + Blueprint §15:
- `test_occ_property`: 2 concurrent UPDATEs with same expected_version → exactly 1 succeeds; other raises OptimisticLockError.
- `test_tombstone_exclusion_property`: any random subset of cases marked deleted → none appear in find / search.
- `test_generation_guard_property`: column_meta.generation snapshot → if changed mid-transaction, verify_generation raises.

**Source**: Phase 4 spec §6.4; baseline I21.

---

## D-22: Step 11 (cutover readiness) = `docs/database_runbook.md` checklist

**Decision**: Document: (1) Alembic upgrade head procedure; (2) backup procedure pre-migration; (3) PG configuration baseline (pool size defaults); (4) pre-cutover verification checklist (Architecture §13.5).

**Source**: Phase 4 spec §4 line 53 + Blueprint §16 step 11 + Architecture §13.6.

---

## D-23: Step 9 (Migration dry-run) explicitly N/A; documented in completion report

**Decision**: Phase 4 reports + completion log explicitly mark Step 9 as N/A with citation `decisions/user_overrides/01_q01_no_legacy_data.md`.

**Source**: Phase 4 spec §4 line 51 + §5 line 71 + §10 line 169.

---

## D-24: PostgreSQL is the only source of truth for the Database layer — REVOKES D-04 + D-12 + D-13

**Decision**: The Database layer's source of truth is **PostgreSQL** (16-alpine via the Phase 0 docker-compose harness, or any operator-supplied PG ≥ 14 reachable via `POSTGRES_TEST_URL`). SQLite is **not** an acceptance test, **not** a proof of correctness for any Database invariant (schema / transactions / isolation / JSONB / Alembic / repositories / post-commit hooks). Production code uses PostgreSQL native types + features only:
- `BIGSERIAL` PKs via plain `BigInteger(autoincrement=True)` (no `PortableBigInteger` variant).
- `JSONB` from `sqlalchemy.dialects.postgresql` (no generic `JSON`).
- `INET` from `sqlalchemy.dialects.postgresql` for `history_log.ip_address`.
- `pg_trgm` similarity + GIN partial-index search; no `LIKE` fallback.
- Native isolation levels (`READ COMMITTED` / `REPEATABLE READ` / `SERIALIZABLE`); no dialect-specific re-mapping.
- PostgreSQL UPSERT via `pg_insert.on_conflict_do_update`; no `sqlite_insert` branch.
- Inline `CheckConstraint("jsonb_typeof(user_fields) = 'object'", ...)` — no DDL event listeners.
- Alembic `0001_initial.py` written with explicit `op.create_table()` + `op.create_index()` + `op.create_check_constraint()` + `op.execute('CREATE EXTENSION ...')`; round-trip (`upgrade head` + `downgrade base` + `upgrade head`) verified against PostgreSQL.

**Test infrastructure** is rewritten so that every Database test session connects to the PostgreSQL test container. If PostgreSQL is unreachable, the entire database test session is **skipped** with a clear operator message (`tests/_db_harness/postgres_harness.py::is_postgres_reachable`). There is **no SQLite fallback** — neither in production code nor in test code.

**REVOKES**:
- **D-04** (SQLite-as-test-dialect): the implicit inference II-PH4-01 that allowed SQLite as an acceptance test had no Blueprint authorization. Blueprint §15.2 lines 1318/1328/1346 explicitly require «PostgreSQL test instance per CI run».
- **D-12** (DDL event listener for JSONB CHECK): the listener existed only because SQLite cannot evaluate `jsonb_typeof(...)`. With SQLite removed, the inline `CheckConstraint` per Blueprint §10.4 line 860 is the canonical form.
- **D-13** (pg_trgm + SQLite LIKE fallback): the dialect branch produced subtly different result-set ranking on the two engines and corrupted acceptance.

**Source**:
- User directive 2026-05-08 (verbatim): «PostgreSQL is the only source of truth for the Database layer. SQLite is forbidden as an acceptance test.»
- Blueprint §15.2 lines 1318 / 1328 / 1346 (PG test instance per CI run).
- Blueprint §16.1 step 1 (PostgreSQL test harness — CI + local).
- Blueprint Tier 1 governance rule: implicit inferences cannot override the Blueprint.
- `reports/execution/fixes_after_full_audit/01_findings_to_fix.md` (BLOCKERS B-01 … B-05 + REQUIRED FIX R-01 + R-05).
- `reports/execution/fixes_after_full_audit/03_fixes_applied.md` (per-fix evidence).

**Rationale**:
- The Database layer's responsibilities (schema invariants, transactional atomicity, isolation, post-commit hooks, audit-with-operation, optimistic concurrency, generation guards, pg_trgm search) all hinge on PostgreSQL semantics. Testing them on SQLite proves nothing about whether they hold on PostgreSQL.
- BUG-02 / BUG-03 atomicity (audit row + business write share single transaction) is masked on SQLite (single-writer, no real concurrency). Removing SQLite forces every test to exercise the canonical engine.
- The «portability» that D-04 / D-12 / D-13 chased was never required by Blueprint or Architecture; it was a developer-convenience inference that entered through II-PH4-01 and never had user approval.

**Production behavior change?** Yes — fixes a correctness bug (BUG-02 / BUG-03 atomicity is now actually enforced) + removes hidden ranking divergence in search. The schema DDL emitted to PostgreSQL is unchanged in shape (BIGSERIAL / JSONB / INET were already the production target).

**Cross-phase impact?** None outside Phase 4. Phase 1 / Phase 2 / Phase 3 do not interact with SQLite.

**Acceptance**: `reports/execution/fixes_after_full_audit/04_verification_results.md` records the post-fix gate runs (ruff + ruff format check + mypy + pytest) executed against the PostgreSQL test harness. Phase 4 §6.1-§6.4 acceptance criteria are now exercised against the canonical engine.

### D-24 §B — Strict-acceptance enforcement: skip-not-fail is forbidden in CI / Phase-4 acceptance

**Decision**: The pytest harness for the Database layer operates in **two modes**:

| Mode | Trigger | Behavior when PG is unreachable |
|------|---------|--------------------------------|
| **Local developer** | env var `REQUIRE_POSTGRES` unset (or any non-truthy value) | The `tests/unit/database` items are **skipped** with a loud reason that cites D-24 §B. Other unit tests still run. **Database acceptance is NOT claimed** in this run. |
| **Acceptance / CI** | env var `REQUIRE_POSTGRES=1` (truthy: `1` / `true` / `yes` / `on`, case-insensitive) | The whole pytest session is **failed** at collect-time via `pytest.UsageError`. Skipping is forbidden. Silent skip would let CI mark a build green without exercising the Database layer, which would defeat the user-directive 2026-05-08 acceptance gate. |

**Source-of-truth**:
- User clarification 2026-05-08 (verbatim): «في acceptance / CI / Phase 4 approval: لازم PostgreSQL يكون شغال، ولازم الاختبارات لا تُعتبر ناجحة إذا تم skip.»
- Blueprint §15.2 lines 1318 / 1328 / 1346 (PostgreSQL test instance per CI run).

**Files affected**:
- `tests/unit/database/conftest.py` — `pytest_collection_modifyitems` reads `REQUIRE_POSTGRES`; raises `pytest.UsageError` in strict mode; otherwise skips with a loud reason.
- `.github/workflows/ci.yml` — `test` job env block sets `REQUIRE_POSTGRES: "1"` + `POSTGRES_TEST_URL`. New step «Install PostgreSQL extensions (pg_trgm + pgcrypto)» creates the extensions explicitly because GitHub Actions service containers do NOT auto-load init scripts. The «Run pytest» step is renamed to «Run pytest (REQUIRE_POSTGRES=1 — strict acceptance mode)» so the intent is visible in the CI log.
- `docs/database_runbook.md §11.6` (operator-facing companion of this rule).

**Rationale**:
1. A silent skip is the worst possible failure mode — a green build that doesn't actually run the Database tests gives false confidence and lets bad code reach Phase 5.
2. A hard skip in **every** environment would block local developers who legitimately need to run unrelated unit tests (Phase 1 / 2 / 3 / cross-cutting) without bringing up PG.
3. The two-mode design (local-skip + CI-fail) satisfies both: CI cannot accidentally accept a build that didn't exercise PG, and local devs are never forced to start Docker just to run Phase-1 tests. The mode flip is a single env var, controlled by the operator who runs the gate.

**Production behavior change?** No (test-harness only).

**User decision required?** No (this records the user's clarification 2026-05-08 verbatim).

**Cross-phase impact?** None.

**Acceptance evidence**: `reports/execution/fixes_after_full_audit/04_verification_results.md §8` (new section — proves the strict mode aborts when PG is down by demonstrating the `pytest.UsageError` raise; proves the local mode skips when PG is down + run normally when PG is up).

---

> **التاريخ**: 2026-05-08 (D-24 added — REVOKES D-04 + D-12 + D-13; D-24 §B added — strict-acceptance enforcement).
> **عَدَد القَرارات**: 24 (D-01 … D-24; D-04 + D-12 + D-13 revoked banner-stamped above; D-24 §B records the strict-mode rule).

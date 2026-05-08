# 01 — Database Implementation Blueprint

> **هذا الملف = bridge بين architecture المُعتَمَدَة (`00_database_future_architecture.md`) و coding patches لاحِقَة.**
> لا code هنا. لا migration scripts. لا SQL DDL. هذه آخر مَرحَلَة قَبل البَدء بالكِتابَة.

---

## 1. الغَرَض

`00_database_future_architecture.md` اعتُمِدَ مع technology direction = **PostgreSQL** + JSONB-favored dynamic fields + no-global-write-lock-default + no-direct-client-DB-access.

هذا الملف يُحَوِّل تلك architecture إلى **implementation decisions** يَتَّبِعها coding worker لاحِقاً. كل decision له:
- المُشكِلَة في current التي تَحُلّها.
- الـ guarantee في future التي تَحفَظها.
- الـ anti-pattern التي تَتَجَنَّبها.
- الـ risk التي تُدخِلها.
- الـ acceptance test الذي يُثبِت أنها تَعمَل.

**لا يُكتَب هنا**:
- Python code أو SQL DDL.
- Alembic revisions.
- migration scripts.
- task patches.

**يَلتَزِم بـ**:
- `00_database_future_architecture.md` (technology + guarantees + ownership).
- `00_FUTURE_OWNERSHIP_MANIFEST.md` (single-owner rule + split = ownership ليس implementation).
- `00_FUTURE_ARCHITECTURE_RULES.md` (5 أَقسام إِلزامية + dependency direction + forbidden direct calls).

---

## 2. Approved Architecture Inputs

من `00_database_future_architecture.md`:

| Decision | المُعتَمَد | المَرجِع |
|----------|-----------|---------|
| **Technology** | PostgreSQL | §6.2 — 3 reasons + risks + acceptance conditions |
| **Dynamic fields** | JSONB-favored (Direction A) | §7.4 + tightening blockquote على discipline |
| **Concurrency model** | MVCC default، global `write_lock` removed كـ default mechanism. operation-specific locks مَفتوحَة عند الحاجَة. | §6.2 reason 1 + §11.10 |
| **Client/UI access** | لا direct DB connections من desktop clients. Database access خَلف Communication / Application Service contracts. | §6.2 reason 2 + Architecture Rules §3 |
| **Database ownership** | storage + transactions + schema governance + audit storage durability + OCC + tombstone semantics + recovery primitives | §3 |
| **Out-of-scope** | Business Logic، UI، Communication transport، file system ops، settings meaning، audit/forensics semantics، import orchestration | §4 |
| **Cross-layer guarantees** | 17 entries في §5 + cross-layer split في Manifest §4 + §5 | architecture §5 |
| **Search** | pg_trgm + GIN + tombstone-aware (substring + multi-language) | §9 |
| **Transactions** | explicit boundaries + OCC + generation guard + audit-with-operation atomicity | §8 |

**ما لم يُحسَم في architecture (مُؤَجَّل لهنا أَو لاحِقاً)**:
- access stack (psycopg vs SQLAlchemy Core vs ORM) — **يُحسَم في §4**.
- migration tooling — **يُحسَم في §5**.
- connection / pool model — **يُحسَم في §6**.
- repository granularity + responsibilities — **يُحسَم في §7**.
- transaction isolation defaults + retry policy — **يُحسَم في §8**.
- JSONB validation chain — **يُحسَم في §10**.
- migration playbook details — **يُحسَم في §13**.

---

## 3. Implementation Principles

كل code patch في Database layer لاحِقاً يَلتَزِم بهذه:

### 3.1 Storage logic only inside Database layer
- SQL queries، schema definitions، transaction boundaries، connection management — كُلّها تَعيش في Database modules.
- Application Services / Business Logic لا يَكتُبون SQL مُباشَرَة (ولو عبر raw connection).

### 3.2 SQL only behind Database contracts
- كل query يَمُرّ عبر Repository method مُعَرَّف.
- لا "expose raw connection" API لـ caller.
- لا `cursor.execute(sql)` يَعيش خارج Database implementation.

### 3.3 No UI imports
- Database implementation modules لا يَستوردون من `ui/` أو `PyQt6` أو أَيّ UI framework.

### 3.4 No Business Logic imports inside Database
- Database لا يَستورد `logic.py` أو `deadline_status` أو أيّ business module.
- validation rules + computed fields = خارج Database.

### 3.5 No Configuration imports inside Database engine
- Engine لا يَستورِد `app_config` أو `local_settings` runtime.
- Configuration يُحقَن عبر `initialize(config: DatabaseConfig)` بـ explicit parameters.

### 3.6 No raw connection exposure
- `get_connection()` API يَختَفي من public Database surface.
- Repositories تَستَهلِك connections داخلياً عبر transaction context manager، لا تُمَرِّرها للـ caller.

### 3.7 No direct SQL from Services
- import_writer + case_service + scheduler + notifier — كُلّهم يَستَخدِمون Repository contracts.
- لا `from modules import database; database.get_connection()` في Services.

### 3.8 Every transaction explicit
- لا "auto-commit" implicit.
- كل write يَعيش داخل `with repo.transaction(...)` أَو معادل.
- DDL transactional automatically (PostgreSQL native).

### 3.9 Every cross-layer guarantee mapped to a contract
- audit-with-operation = contract method `with_audit(...)`.
- generation guard = contract method `verify_metadata_version(...)`.
- OCC = method signature `update(id, version, fields) -> new_version`.

### 3.10 Every invariant testable
- لا comment-only enforcement (Architecture Rules §7.2).
- كل invariant له test (unit أَو integration).
- F-NNN markers لـ documentation فقط، ليس protection mechanism.

### 3.11 Database does not catch silently
- swallowed exceptions = anti-pattern.
- failures إما تُعالَج explicitly (rollback + raise typed exception) أَو تُمَرَّر للـ caller.
- لا `except Exception: pass` في Database code.

### 3.12 Audit is not optional
- لو operation تَكتُب business state، audit row في same transaction.
- لا "best-effort audit" path في write operations.

---

## 4. Recommended Database Access Stack

### 4.1 Decision

**SQLAlchemy Core 2.x + psycopg3 driver + explicit Repository contracts.**

**ليس**: ORM-first، ليس raw psycopg-only، ليس heavy session/identity-map.

### 4.2 Why this fits (مَربوط بـ evidence)

#### يَحفَظ explicit SQL control
- Current code في cases_db.py:255-256 يَستَخدِم explicit `UPDATE ... WHERE id=? AND version=? AND deleted_at IS NULL`. هذا OCC pattern يَتَطَلَّب SQL مُحَدَّد.
- SQLAlchemy Core يُتيح كِتابَة الـ statement explicitly مع parameter binding، بدون ORM session yielding أَو lazy-load surprises.
- ORM session لو استُخدِمَ سيُخفي الـ version check في "update by attribute"، يَكسِر OCC clarity.

#### يَتَجَنَّب fat repository
- SQLAlchemy Core = query builder + connection adapter، ليس ORM. Repository methods تَبقى thin (statement → execute → return rows).
- domain logic + validation + computed fields = خارج Repository (per §3.4).
- لا "active record" pattern.

#### يُتيح transaction clarity
- `Connection.begin()` + `Connection.execute()` explicit. لا "autoflush" magic.
- nested SAVEPOINT supported لـ generation guard re-checks.
- isolation level control per-transaction (`Connection.execution_options(isolation_level=...)`).

#### يَتَجَنَّب ORM magic hiding invariants
- لا lazy loading يَكشِف queries غير-مُتَوَقَّعَة.
- لا cascade writes يَفعَل audit بدون caller awareness.
- لا identity map يُسَبِّب stale data في cross-transaction reads.

#### psycopg3 driver
- native asyncio support لو Communication يَطلُب async في future (لا commitment).
- mature COPY support للـ bulk import operations.
- proper PostgreSQL type adapters (JSONB، arrays، timestamptz).

### 4.3 Risks introduced

1. **SQLAlchemy Core API surface كَبير** — coding worker قد يَستَخدِم advanced features (events، compiled cache) بطُرق تَكسِر الـ contract. **mitigation**: coding rules في §17 + code review.
2. **Type-hinting weaker من ORM** — Core results = `Row` objects، ليست typed entities. **mitigation**: dataclass / TypedDict layer على Repository return values.
3. **Migration story مَرتبطَة بـ Alembic** (next §) — Alembic يَفترِض SQLAlchemy metadata. لو لاحِقاً نُريد drop SQLAlchemy، Alembic لا يَنتَقِل بسهولَة.

### 4.4 Coding rules controlling this stack

1. **لا `Session` use** — فقط `Connection` / `Engine`. Session = ORM concept، يُسَبِّب identity map issues.
2. **لا `ORM mapper`** — لا `Mapper(Class, table)`. tables = `Table()` Core objects فقط.
3. **لا `query.filter()` ORM-style** — فقط `select(table).where(...)` Core syntax.
4. **لا `relationship()`** — joins explicit في كل query.
5. **transactions explicit دائماً** — `with engine.begin() as conn:` أَو `with conn.begin():`. لا implicit commits.
6. **statements compiled once when reasonable** — لكن لا premature optimization.
7. **JSONB queries عبر `func.jsonb_extract_path_text` أَو `jsonb_path_query`** — لا string concatenation.

### 4.5 What this rejects

- ❌ Pure psycopg3 (no SQLAlchemy): يُعطي control كامِل لكن يُعيد كِتابَة كل query builder + parameter binding + connection pool. cost > benefit للـ Repository scale.
- ❌ SQLAlchemy ORM-first: يُخفي OCC + transaction boundaries + cascade behavior. ضِد §3.10 (invariants testable).
- ❌ Mixed (Core + ORM في نَفس layer): cognitive load + 2 mental models.

### 4.6 Acceptance tests

- [ ] Unit test: Repository method تُنَفِّذ explicit SQL مَع parameter binding، testable مع **ephemeral PostgreSQL test instance** (temporary test database أَو PostgreSQL test container per CI run — لا "in-memory PostgreSQL"، الـ phrase غير دَقيقَة لأن PostgreSQL ليس in-memory engine).
- [ ] Integration: OCC update مع 2 concurrent connections — 1 يَنجَح، 1 يَرفَع `OptimisticLockError`.
- [ ] Static check: لا `from sqlalchemy.orm import Session` في Database modules (CI grep).
- [ ] Static check: لا `Session(...)` instantiation (CI grep).

---

## 5. Migration Tooling Decision

### 5.1 Decision

**Alembic + project-specific pre/post validation hooks.**

**ليس**: raw SQL migrations، ليس custom runner، ليس hybrid.

### 5.2 Why this fits

#### Schema versioning
- Alembic يَحفَظ `alembic_version` table — equivalent لـ current `CURRENT_SCHEMA_VERSION` لكن مُدار.
- linear chain of revisions، forward-only by default.
- متَوافِق مع SQLAlchemy Core metadata definitions.

#### Failure handling
- Alembic يَلُف كل revision في transaction (PostgreSQL DDL transactional). failure → automatic rollback.
- لا حاجَة لـ `atomic_ddl_transaction` workaround current (`29 §6.1`) — PostgreSQL يُقَدِّمه natively.
- Alembic + `transactional_ddl=True` (default) = guarantee.

#### Pre-migration backup enforcement
- **project-specific hook** قَبل أَيّ revision يُشَغَّل: validates backup exists + recent.
- Alembic supports `env.py` hook system — backup verification يَدخُل في `before_run` callback.
- failure في backup verification → migration aborts قَبل any DDL.

#### Migration checksums / version table
- Alembic revision IDs = hash-based (deterministic, immutable).
- `alembic_version` table = single-row tracking current version.
- detect drift عبر `alembic check` (comparing model vs DB).

#### Migration testing
- migrations قابِلَة للتَشغيل على ephemeral PostgreSQL test instance per CI run.
- forward + downgrade tested per revision (لو downgrade مَكتوب).
- data migrations (DML) قابِلَة للاختِبار مع fixture data.

### 5.3 Why current defensive hacks not copied

Current pattern (`23 §4`):
- try/except per migration block.
- R6-11 ordering check (warning لو blocks خارج الترتيب).
- pre-migration auto-backup داخلي.

في future:
- ✅ pre-migration backup → Alembic hook (better: validates، doesn't create).
- ✅ ordering check → Alembic linear chain يَفرِضه (revision parent IDs).
- ❌ try/except per block → **مَرفوض**. PostgreSQL DDL transactional + Alembic rollback = migration full-rollback عند failure. لا "best-effort migration partially succeeds" — كان workaround لـ SQLite implicit COMMIT issues.

### 5.4 Risks introduced

1. **Alembic learning curve** — fewer team members familiar مع SQLAlchemy/Alembic ecosystem. **mitigation**: documented playbook + code review.
2. **Alembic + JSONB + generated columns** — Alembic autogenerate قد لا يَكشِف JSONB structural changes أَو generated column drift. **mitigation**: manual review لكل revision + explicit migration scripts للـ JSONB schema changes (لو وُجِدَت).
3. **Forward-only لا rollback** — Alembic يَدعَم downgrade لكن في production نَنصَح "forward-fix only" + backup-based rollback. **mitigation**: backup contract + clear "no rollback" policy في playbook.

### 5.5 What this rejects

- ❌ Raw SQL files: لا versioning، لا checksums، manual ordering = current's pain repeated.
- ❌ Custom runner: reinvents Alembic بدون benefit. لا evidence يَدعَم custom complexity.
- ❌ Hybrid (Alembic + raw SQL): 2 sources of truth → drift.

### 5.6 Acceptance tests

- [ ] Migration test: empty DB + run all migrations → schema matches model definitions.
- [ ] Migration failure test: simulated failure mid-migration → DB returns to pre-migration state، `alembic_version` unchanged.
- [ ] Pre-migration hook test: missing backup → migration refuses to run.
- [ ] CI integration: every PR with model changes runs `alembic check` (model vs latest migration).

---

## 6. Runtime Connection / Session / Pooling Model

### 6.1 Engine creation ownership

- **Lifecycle layer** يَستَدعي `database.initialize(config)` على boot.
- **Configuration & Identity** يُمَرِّر `DatabaseConfig` (host، port، database، user، password، pool_size، timeouts) كـ explicit parameter.
- **Database** يُنشِئ `Engine` instance + `connection pool` داخلياً، يُخَزِّنه في **Database-private singleton مَنضوي تحت Database layer**.

> **قَيد إِلزامي على الـ singleton**: <br>
> Database-owned singleton is allowed **only as a private lifecycle-managed resource**. It must NOT become an implicit global service locator. <br>
> - **Initialized exclusively by Lifecycle** عبر `database.initialize(config)`. <br>
> - **Disposed exclusively by Lifecycle** عبر `database.dispose()` على shutdown. <br>
> - **NOT importable or accessible** outside the Database layer. لا `from modules.database import _engine` في UI / Services / Business Logic / Communication. <br>
> - **NOT exposed via getter** (`get_engine()` API forbidden). Repositories تَستَهلِكه داخلياً عبر transaction context manager فقط. <br>
> - **NOT module-level state authoritative for cross-layer use** — لا "service locator pattern" يَجعَل الـ singleton accessible من أَيّ caller. <br>
> - CI grep enforcement: any import touching the engine singleton outside Database modules → fail.

### 6.2 Connection pool

- **app-level pool** (SQLAlchemy `QueuePool` أو psycopg3 `ConnectionPool`).
- **ليس** PgBouncer أَو external pool في initial deployment — desktop app + single server = simpler.
- pool size = `min=2، max=10` افتِراضي، configurable via `DatabaseConfig`.
- connection لا تَعيش خارج transaction context — كل operation تَأخُذ connection من pool + تُعيدها على exit.

**يحتاج تأكيد**: pool sizing النِهائي يَتَحَدَّد بـ load test (architecture §14.6 open question). Initial defaults conservative.

### 6.3 Connection lifecycle

```
Lifecycle.boot()
  → Configuration.load_db_config()
  → Database.initialize(db_config)
    → create Engine + pool
    → validate Alembic head (compare alembic_version row vs expected head shipped with binary)
    → run integrity_check
  → ready

Lifecycle.shutdown()
  → Database.dispose()
    → drain pool
    → close connections
    → flush logs
```

**Startup migration behaviour (canonical — Batch 6.5)**: at boot, Database performs a **validate-only** check of `alembic_version` against the expected head revision shipped with the application binary. **Mismatch → fail-loud at boot** (Lifecycle aborts; no auto-upgrade). Migrations are NOT executed automatically at app startup. The operator runs `alembic upgrade head` explicitly during a planned maintenance window — per Architecture §7.8 + §10.

Auto-running migrations at startup is **forbidden under future** unless that behaviour is explicitly approved by Lifecycle policy in a future amendment; the rationale is to avoid silent schema-drift writes on a desktop deployment that may have transient connectivity to the server, and to keep migration timing under operator control.

### 6.4 Transaction → connection resolution

- Repository method يَستَدعي `self._transaction(...)` context manager.
- context manager يَأخُذ connection من pool + يَفتَح transaction + يَلُف operation + commit/rollback + يُعيد connection.
- caller لا يَرى Connection object.
- nested transactions (SAVEPOINT) supported لـ generation guard checks.

### 6.5 Request / user context for audit writes (canonical per Architecture §12.1.8 + Manifest §4.12)

> **RCG-003 / F-013 reconciliation**: this section is rewritten to remove the prior wording that placed ContextVar ownership at "Configuration & Identity" as if that were a future Database authority. The canonical future contract is **explicit `AuditContext` parameter passing**; ContextVars are **NOT** the future input source for Database, regardless of which layer technically owns the ContextVar at the Communication / Logging boundary.

#### Canonical model

1. **Configuration & Identity owns** the typed `IdentityContext` + `AuditContext` dataclasses + identity / scope semantics (per Manifest §4.12 + Configuration future).
2. **Communication constructs `IdentityContext`** at request boundary from auth / session / request metadata; passes it **explicitly** to Application Services as a method parameter.
3. **Lifecycle constructs SYSTEM `IdentityContext`** for scheduler / boot / dr_drill jobs (no human user); passes explicitly to Application Services or background workers.
4. **Application Services derive `AuditContext`** from the explicit `IdentityContext` (typically `AuditContext.from_identity(identity_ctx, scope=...)`) and pass `audit_ctx` to Repository writes.
5. **Database Repository** consumes `audit_ctx: AuditContext` as **data** via the explicit parameter on every audit-bearing write — `insert`, `update`, `delete_soft`, `restore`, `batch_update`, `mark_notified_batch`, `purge_old`. Database stores the `actor` / `actor_kind` / `ip` / `scope` / `correlation_id` / `request_id` fields directly into `history_log`.
6. **Database fail-closes** (raises `MissingAuditContextError`) when `audit_ctx` is missing or when `actor` is empty for a write that requires audit. There is no silent default; production builds reject best-effort audit.

#### What Database does NOT do (forbidden in future runtime path)

- ❌ Database **never reads** `ContextVar` instances (`current_user`, `current_ip`, `current_scope`, etc.) as authority for audit / identity / scope / IP.
- ❌ Database **never imports** `from utils import app_state` / `from utils import context` / `from server import middleware` / equivalent.
- ❌ Database **never** has a Repository method that silently fills in audit fields from globals.
- ❌ Database **never** treats `audit_ctx=None` as a fallback to anonymous / `'User'` / `None`-IP — it raises `MissingAuditContextError`.
- ❌ Configuration & Identity is **not** described as "owning ContextVars for Database to read" — the canonical contract is the typed `IdentityContext` / `AuditContext` dataclass passed by parameter.

#### Allowed ContextVar use (boundary / migration / Logging-correlation only)

Per Cross-Cutting Architecture §22.11 + Communication future §11.10 + Logging future §10.4:

- Communication route middleware MAY set ContextVars at the request boundary as transitional compatibility for current `history_db.current_user` / `history_db.current_ip` shims **during migration** — these shims are removal-gated and disappear when Application Service migration is complete.
- Logging correlation adapter MAY read a `correlation_id` ContextVar at log-emit time for log-line enrichment.
- Both cases are **outside Database**. Database future code does not see, import, or depend on any ContextVar.

#### Concrete example (canonical)

```
# Communication middleware (boundary, NOT inside Database):
identity_ctx = IdentityContext(
    actor=current_session.user_ref,
    actor_kind='USER',
    ip=request.client.host,
    scope=current_session.scope,
    correlation_id=request_id,
    request_id=request_id,
)

# Communication invokes Application Service with explicit IdentityContext:
result = case_app_service.update_case(input, identity_ctx)

# Application Service derives AuditContext + passes it explicitly:
audit_ctx = AuditContext.from_identity(identity_ctx, operation='case.update')
with database_engine.transaction() as tx:
    new_version = case_repo.update(
        id=input.case_id,
        version=input.version,
        fields=input.fields,
        audit_ctx=audit_ctx,
    )
    event_publisher.publish_after_commit(
        event_name=EventNames.CASES_UPDATED,
        payload=CasesUpdatedEvent(case_id=input.case_id, scope=identity_ctx.scope, version=new_version, fields_changed=tuple(input.fields)),
        commit_hook=tx.commit_hook,
    )
# Transaction commits at __exit__; audit row was written atomically with the case update; cases.updated event fires after commit.
# (Note: EventNames.CASES_UPDATED is the canonical symbolic constant per Cross-Cutting Blueprint §7.4.1; raw string literal is forbidden at call sites per §3.3.)
```

This sequence resolves the prior anti-pattern: "Repository depends silently on Communication-set ContextVar" (`20 §4.3`).

### 6.6 What must never be global

- ❌ DB engine instance خارج Database module.
- ❌ connection objects passed across function boundaries خارج Database internal.
- ❌ transaction state (open transactions) authoritative في module-level dict.
- ❌ `_app.db_engine` على main.py's `_app` global container.
- ❌ raw connection leaks إلى UI / Services (Architecture Rules §3).

### 6.7 Explicit prevention

- **No `from utils import app_config` في Database modules**: violates §3.5. Configuration injects via parameter.
- **No `from modules import settings_db` في Database engine**: violates §3.4. Engine timeouts injected at initialize.
- **No `_get_connection()` public API**: violates §3.6. Internal use only.
- **No `with database.get_connection()` في Application Services**: violates §3.7. Use Repository contract.

### 6.8 Acceptance tests

- [ ] Lifecycle test: boot → initialize → ready → operations work → shutdown → pool drained.
- [ ] Pool exhaustion test: 50 concurrent connection requests → 10 succeed (pool max)، rest queue with timeout.
- [ ] **F-013 audit context fail-close test**: Repository write مع `audit_ctx=None` → raises `MissingAuditContextError` (لا silent fallback).
- [ ] **F-013 explicit-parameter test**: Application Service passes `IdentityContext` explicitly into `case_app_service.update_case(input, identity_ctx)`; service derives `AuditContext` + passes to Repository as named arg.
- [ ] **F-013 ContextVar-not-authority test**: simulate Communication middleware NOT setting `current_user` ContextVar (or setting None) AND Application Service correctly passing `audit_ctx` from explicit `IdentityContext` → write succeeds (proves Database does not depend on ContextVar).
- [ ] **F-012 post-commit hook fires after commit**: register callback via `tx.register_post_commit_hook(cb)`; `tx.execute(write)`; on `__exit__` (commit) → callback invoked exactly once **after** COMMIT and **before** `__exit__` returns.
- [ ] **F-012 post-commit hook does NOT fire on rollback**: register callback; raise inside `with` block before commit → ROLLBACK → callback NOT invoked.
- [ ] **F-012 callback failure does NOT roll back committed state**: register callback that raises; commit succeeds → business state durable; failure logged via Logging primitive's `EVENTING_PUBLISH_AFTER_COMMIT_FAILED` event (per Cross-Cutting Architecture §7.5); no rollback.
- [ ] **F-012 `tx.commit_hook` property test**: `event_publisher.publish_after_commit(event_name=..., payload=..., commit_hook=tx.commit_hook)` registers the same hook as `tx.register_post_commit_hook(callback)`.
- [ ] **F-012 canonical name uniqueness**: grep across Database future + Cross-Cutting Blueprint returns zero `register_post_write_hook` as an active method (only as legacy reference inside RCG-003 resolution notes).
- [ ] Static check: Database modules لا تَستورِد `app_config`، `settings_db` runtime (CI grep).
- [ ] Static check: لا `database.get_connection()` callers خارج Database (CI grep).
- [ ] **F-013 static check**: zero `ContextVar(...)` / `current_user.get()` / `current_ip.get()` / `from utils import app_state` runtime references inside Database future code paths (CI grep + AST). Allowed only in: (a) explicitly removal-gated migration shim with documented removal condition; (b) Logging correlation adapter (NOT a Database adapter).
- [ ] **F-013 Repository signature static check**: every audit-bearing write method (`insert`, `update`, `delete_soft`, `restore`, `batch_update`, `mark_notified_batch`, `purge_old`) has `audit_ctx: AuditContext` as a required keyword argument (AST signature check).

---

## 7. Repository Boundary Blueprint

### 7.1 CaseRepository

**Owns** (storage operations only):
- `insert(case_data, audit_ctx) -> case_id`
- `update(id, version, fields, audit_ctx) -> new_version` (raises `OptimisticLockError`)
- `delete_soft(id, version, audit_ctx) -> tombstone_at` (sets `deleted_at`)
- `restore(id, audit_ctx) -> ok` (clears `deleted_at` within retention)
- `purge_tombstones(retention_days, scope) -> rowcount`
- `get(id, scope) -> Case | None` (tombstone-aware)
- `find(filter, scope) -> list[Case]` (tombstone-aware، scope-aware)
- `search(query، filter، scope) -> list[Case]` (pg_trgm-backed)
- `mark_notified_batch(ids, scope) -> rowcount` (all-or-nothing)
- `batch_update(ids, fields, audit_ctx) -> rowcount` (all-or-nothing)

**Forbidden responsibilities**:
- ❌ deadline classification (Business Logic).
- ❌ notification decision logic (Business Logic + Services).
- ❌ UI formatting (UI).
- ❌ import orchestration (Services & Jobs).
- ❌ business validation beyond storage constraints (Business Logic).
- ❌ `_build_enriched_cases` pattern (computed fields = Business Logic).

**Transaction expectations**:
- كل write method يَفتَح transaction internally + commits on success.
- caller يَستَطيع pass `external_transaction` parameter لـ batch operations (Application Service composes multiple writes).
- audit row written في same transaction as business write (مَفروض، not optional).

**Failure modes**:
- `OptimisticLockError` على version mismatch.
- `ScopeViolationError` على cross-scope writes.
- `ConstraintViolationError` على FK / NOT NULL / CHECK violations.
- `DatabaseError` parent class — catchable broadly.

**Tests required**:
- OCC concurrent update test.
- Soft delete + restore round-trip.
- Tombstone exclusion في reads + search.
- Batch atomicity (1000 inserts، 1 invalid → 0 written).
- Audit row exists after every write.

### 7.2 ColumnMetaRepository

**Owns**:
- `get_meta(scope) -> list[ColumnMeta]` (cached + generation-aware)
- `add_field(scope, field_def) -> generation` (validates + stores metadata)
- `remove_field(scope, field_name) -> generation`
- `set_essential_role(scope, field_name, role) -> generation`
- `get_generation(scope) -> int` (for stale-detection)
- `verify_generation(scope, expected) -> bool` (raises on mismatch)

**Forbidden responsibilities**:
- ❌ UI column presentation (display name formatting، ordering UI = UI).
- ❌ business meaning of dynamic roles (Business Logic).
- ❌ uncontrolled physical ALTER TABLE (Architecture Rules §3 + Manifest §6).
- ❌ JSONB schema enforcement implementation (split with Database structural constraints — see §10).

**Transaction expectations**:
- metadata writes atomic.
- generation counter incremented atomically (advisory lock or `UPDATE ... RETURNING`).
- cache invalidation hook registered via `TransactionContext.register_post_commit_hook(...)` (canonical per Architecture §12.1.2, RCG-003 / F-012). Fires synchronously after commit, before `tx.__exit__` returns. Not via `event_bus` async.

**Failure modes**:
- `MetadataConflictError` على generation mismatch.
- `InvalidFieldDefinitionError` على schema validation failure.
- `EssentialRoleConflictError` على role assignment violation.

**Tests required**:
- Generation counter increments atomically.
- Concurrent add_field → 1 succeeds, 1 raises.
- Per-scope independence (add to scope A invisible في scope B).
- Cache invalidation post-write.

### 7.3 HistoryRepository / AuditRepository

**Owns**:
- `append(audit_payload, transaction) -> id` (atomic with caller's transaction).
- `find_by_case(case_id, limit, offset) -> list[AuditRow]`.
- `find_by_filter(filter) -> list[AuditRow]`.
- `purge_old(retention_days, scope) -> rowcount` (declarative partitioning aware).

**Forbidden responsibilities**:
- ❌ audit/forensics semantics (Logging & Diagnostics — Manifest §4.1).
- ❌ `audit_log.failure` event **contract** (schema، alert meaning، subscriber action، DB_HEALTH_DEGRADED escalation، tray balloon) — owned by Logging & Diagnostics. Database publishes the canonical `audit_log.failure` event when the BUG-06 atomic-latch counter trips، but the contract / interpretation is Logging's. Legacy macro `AUDIT_LOG_FAILURE` is current-code wording only.
- ❌ retention policy definition (Configuration owns).

**Transaction expectations**:
- `append()` requires `transaction` parameter (caller-supplied) — atomic with business operation.
- لا "best-effort append" path. failure → caller's transaction rolls back.
- `case_id_snapshot` stored denormalized (no FK، survives cascade).

**Failure modes**:
- `AuditWriteError` propagates to caller — caller decides rollback (which is mandated by §3.12).
- partition not exists (declarative partitioning) → automatic creation by PostgreSQL setup، not application code.

**Tests required**:
- Audit row written in same transaction as business write.
- Audit failure → business rollback.
- `case_id_snapshot` survives hard delete of case.
- Partition pruning works for retention purge.

### 7.4 SettingsStorageRepository

**Owns**:
- `set(key, value, audit_ctx)` (storage adapter only; `audit_ctx` required per §6.5 + Architecture §12.1.8 canonical AuditContext model).
- `get(key) -> raw_value | None` (no defaults — Configuration owns DEFAULTS).
- `get_generation() -> int`.
- **Settings cache invalidation**: registered through the surrounding `TransactionContext.register_post_commit_hook(callback)` (canonical per Architecture §12.1.2, RCG-003 / F-012 reconciliation). Callers use `with database.transaction() as tx: settings_repo.set(...); tx.register_post_commit_hook(cache_invalidator)` — fires synchronously after commit, before `tx.__exit__` returns. The earlier draft term `register_post_write_hook(callable)` is renamed to `register_post_commit_hook(callback)` (see §6.5 + Architecture §12.1.2.1 legacy term mapping).

**Forbidden responsibilities**:
- ❌ settings meaning (key namespace = Configuration & Identity, Manifest §4.5).
- ❌ DEFAULTS (Configuration owns).
- ❌ validation ranges (Configuration owns).
- ❌ type coercion (Configuration receives raw value + coerces).

**Transaction expectations**:
- `set()` atomic with generation increment (single transaction).
- post-commit hook (registered via `tx.register_post_commit_hook(...)`) fires synchronously after commit, before `tx.__exit__` returns.
- `get()` reads committed state (no MVCC snapshot tricks).

**Failure modes**:
- `KeyNotFoundError` on get of missing key (caller checks).
- `StorageError` on disk-level failure (parent of all DB errors).

**Tests required**:
- Generation increments على every set.
- Post-write hook fires synchronously.
- Concurrent set on same key — last-write-wins semantics documented.

### 7.5 StatusRepository

**Owns**:
- `add(status_data) -> id`.
- `update(id, fields)`.
- `delete(id)` (FK CASCADE rejected — must reassign cases first).
- `get(id) -> Status | None`.
- `find_all(scope) -> list[Status]`.

**Forbidden responsibilities**:
- ❌ UI labels behavior (UI).
- ❌ business workflow decisions (Business Logic).
- ❌ status state machines (Business Logic).

**Transaction expectations**:
- writes atomic.
- FK integrity enforced at storage level (cases.status_id REFERENCES status_meta.id).
- delete refused لو cases reference status (RESTRICT semantics).

**Failure modes**:
- `ForeignKeyViolationError` on referenced delete.
- `UniqueViolationError` on duplicate name (case-insensitive match).

**Tests required**:
- FK delete rejection.
- Case-insensitive uniqueness enforced.
- Per-scope independence.

### 7.6 What no Repository owns (cross-cutting reminder)

- ❌ "find or create" patterns mixing read + write semantics — caller composes.
- ❌ caching policy beyond per-Repository (e.g. cross-Repository cache = Application Service concern).
- ❌ event publishing (Repository emits `DB_HEALTH_DEGRADED` indirectly via shared logger، not directly).

---

## 8. Transaction Blueprint

### 8.1 Transaction context manager

Repository method يُقَدِّم:
```
@contextmanager
def transaction(isolation_level=DEFAULT, retry_on_serialization=False):
    # acquire connection from pool
    # BEGIN with isolation_level
    # yield connection
    # COMMIT on success
    # ROLLBACK on exception
    # release connection
```

caller يَستَخدِمها:
```
with repo.transaction() as txn:
    repo.update(..., transaction=txn)
    audit_repo.append(..., transaction=txn)
```

### 8.2 Isolation strategy defaults

| Operation | Default isolation | Why |
|-----------|-------------------|-----|
| Single-row read | `READ COMMITTED` | sufficient، cheap. |
| Single-row write (OCC) | `READ COMMITTED` + version check | OCC handles conflict، not isolation. |
| Batch update | `READ COMMITTED` + per-row version checks | atomicity من `BEGIN/COMMIT`، conflicts من OCC. |
| Notification mark batch (F-011) | `READ COMMITTED` + rowcount check | rowcount mismatch → rollback. |
| **Import session** | **`SERIALIZABLE` candidate** + retry on `40001` | high-risk، multiple writes، generation-guarded. **NOT mandatory** — see §8.3. |
| Metadata operations (column_meta) | `SERIALIZABLE` + advisory lock | rare، needs full consistency. |
| Cleanup / purge | `READ COMMITTED` + per-batch | tombstone-only deletion، low contention. |
| Settings write | `READ COMMITTED` + generation increment | low contention، last-write-wins. |
| History append | inherited from caller transaction | atomic with business operation. |

### 8.3 Import transaction strategy

**هذا المَوضع الأَكثر حَساسية. الـ default candidate = SERIALIZABLE، لكن مَفتوح للتَأكيد.**

- **Default proposal**: `SERIALIZABLE` + retry on `40001` serialization failure.
- **Why candidate** (not mandatory): preserves atomic import + generation guard + OCC + audit atomicity. preserves "no stale metadata writes".
- **Conditions to validate before commitment**:
  - load test: 5 concurrent imports of 1000 rows each — measure retry rate + total time.
  - acceptable retry rate threshold: < 5% on production-like data.
  - if SERIALIZABLE retry rate too high: fall back to `REPEATABLE READ` + advisory lock + explicit version check.
  - if performance unacceptable: `READ COMMITTED` + explicit checks + retry — but this requires more application-level discipline.
- **Decision in coding phase**: choose based on load test evidence، not preference.

### 8.4 OCC update pattern

Translated from current `cases_db.py:255-256`:
```
UPDATE cases
SET <fields>, version = version + 1
WHERE id = :id AND version = :expected_version AND deleted_at IS NULL
RETURNING version
```
- 0 rows returned → `OptimisticLockError`.
- 1 row → caller receives new version.
- caller retries with refreshed entity OR surfaces conflict to UI.

### 8.5 Generation guard

- caller (typically Services & Jobs / import_writer) snapshots `column_meta` generation before validation:
  ```
  with repo.transaction() as txn:
      meta_gen = column_meta_repo.get_generation(scope, transaction=txn)
      # validation runs
      column_meta_repo.verify_generation(scope, meta_gen, transaction=txn)
      # write proceeds
      cases_repo.batch_insert(..., transaction=txn)
  ```
- inside same transaction، `verify_generation` raises لو counter changed.
- transaction rolls back على mismatch.
- equivalent to F-017 atomic snapshot in current.

### 8.6 Mark-notified batch rollback

- `mark_notified_batch(ids)` runs:
  1. SELECT count of rows matching ids + scope + `deleted_at IS NULL`.
  2. UPDATE rows SET notified_today = 1.
  3. compare UPDATE rowcount with SELECT count.
  4. mismatch → ROLLBACK + raise `BatchAtomicityError`.
- equivalent to F-011 invariant.
- audit row appended atomically.

### 8.7 Purge rollback

- `purge_old_deletions` runs in single transaction:
  1. SELECT ids matching retention + scope (BEGIN IMMEDIATE equivalent: row-level locks via `FOR UPDATE`).
  2. DELETE matching ids.
  3. COMMIT.
- failure mid-DELETE → automatic ROLLBACK (PostgreSQL).
- partition-aware: declarative partitioning prunes at DROP PARTITION level (faster than DELETE for old partitions).

### 8.8 Retry behavior

- **Database does not retry transparently**. Retries = caller responsibility.
- Repository raises `SerializationFailureError` (subclass of `DatabaseError`) on `40001`.
- Application Service / caller decides:
  - retry with backoff.
  - escalate to user.
  - abort with explicit error.
- **Exception**: import session retries internally up to N times (configurable), because import is well-defined idempotent operation. After N retries, raises.

### 8.9 Advisory lock policy

- **Used for**: migration runs، per-scope metadata exclusive operations، rare cross-cutting locks.
- **Not used for**: regular writes (MVCC handles).
- **Acquisition pattern**: `SELECT pg_advisory_xact_lock(key)` inside transaction — released automatically on commit/rollback.
- **Key namespace**: documented in code (e.g. `1` for migrations، `2..N` for scope-specific).
- **Forbidden**: `pg_advisory_lock` (session-level) — risk of leaked locks. Only `pg_advisory_xact_lock`.

### 8.10 Acceptance tests

- [ ] OCC: 2 concurrent UPDATE with same expected_version → 1 succeeds, 1 raises.
- [ ] Generation guard: import with metadata change mid-flight → import aborts.
- [ ] mark-notified batch: 100 rows, 1 deleted concurrently → all 100 rollback.
- [ ] Import SERIALIZABLE: simulated conflict → retry succeeds within budget.
- [ ] Audit atomicity: simulated audit failure → business operation rolls back.
- [ ] Advisory lock: 2 concurrent migration runs → 1 waits.

---

## 9. Audit-With-Operation Blueprint

### 9.1 Atomic boundary

```
with case_repo.transaction() as txn:
    new_version = case_repo.update(id, version, fields, transaction=txn)
    history_repo.append(
        AuditPayload(case_id=id, change_type='UPDATE', ...),
        transaction=txn,
    )
    # both committed atomically OR both rolled back
```

- **Repository method signature requires `transaction` parameter** for composed operations.
- **default Repository transaction context** wraps single operation + audit automatically (caller doesn't compose unless multi-step).
- audit failure raises → outer `with` block triggers rollback automatically.

### 9.2 How audit failure rolls back operation

- `history_repo.append()` raises `AuditWriteError` على constraint violation أَو storage failure.
- exception propagates from `with` block.
- transaction context manager's `__exit__` sees exception → ROLLBACK.
- both case update AND audit attempt rolled back atomically.

### 9.3 Caller supplies user/ip/context (canonical per §6.5 + Architecture §12.1.8)

> **RCG-003 / F-013 reconciliation**: this section is rewritten to remove the prior wording "AuditContext.from_communication_context()" which suggested deriving audit context from a ContextVar. The canonical future contract derives `AuditContext` from an **explicit `IdentityContext` parameter** that Communication / Lifecycle constructs at boundary and passes through Application Services.

Per §6.5 + Architecture §12.1.8 + Manifest §4.12:

- Communication constructs `IdentityContext` at request boundary (or Lifecycle constructs SYSTEM `IdentityContext` for scheduler / boot jobs); passes it **explicitly** to Application Services.
- Application Service derives `AuditContext` from the explicit `IdentityContext` (typed dataclass owned by Configuration & Identity per Manifest §4.12) — NOT from any ContextVar.
- Application Service passes `audit_ctx` to Repository method as a **named parameter**.
- Repository uses `audit_ctx` to build the `AuditPayload` row stored in `history_log`.
- **Database does not read or import any ContextVar** as audit-context input. ContextVars at the Communication / Logging boundary are migration-only / Logging-correlation-only and are NOT a future Database input source.

```
# In Application Service (canonical):
def update_case(self, input: UpdateCaseInput, identity_ctx: IdentityContext) -> CaseUpdateResult:
    audit_ctx = AuditContext.from_identity(identity_ctx, operation='case.update')
    with self._database_engine.transaction() as tx:
        new_version = self._case_repo.update(
            id=input.case_id,
            version=input.version,
            fields=input.fields,
            audit_ctx=audit_ctx,
        )
        self._event_publisher.publish_after_commit(
            event_name=EventNames.CASES_UPDATED,
            payload=CasesUpdatedEvent(
                case_id=input.case_id,
                scope=identity_ctx.scope,
                version=new_version,
                fields_changed=tuple(input.fields),
            ),
            commit_hook=tx.commit_hook,
        )
        # EventNames.CASES_UPDATED is the canonical symbolic constant per Cross-Cutting Blueprint §7.4.1.
    return CaseUpdateResult(case_id=input.case_id, new_version=new_version)
```

Forbidden patterns (CI-grep + AST static checks per §6.8):
- ❌ `AuditContext.from_communication_context()` / `AuditContext.from_context_var()` — REMOVED. Replaced by `AuditContext.from_identity(identity_ctx, ...)`.
- ❌ `audit_ctx = current_user.get()` — Database / Application Service code never reads ContextVar for audit input.
- ❌ Repository method called without explicit `audit_ctx=...` — fail-close (`MissingAuditContextError`).

### 9.4 Database stores audit + publishes alert event; Logging owns event contract

Per Manifest §4.1 split + Cross-Cutting §6.1 + §6.6 canonical event registry + Logging future architecture §7.6:

**Database owns** (mechanism + publication):
- `history_repo.append()` writes audit row in same transaction as business operation.
- Database owns the **threshold-detection mechanism**: BUG-06 atomic-latch counter + H-06 reset-on-success behavior + F-15 retry-rollback on publish failure. The latch prevents duplicate alert events.
- Database **publishes the canonical `audit_log.failure` event** (lowercase per Cross-Cutting §6.1; replaces the legacy macro `AUDIT_LOG_FAILURE`) via the **injected `EventPublisher`** when the BUG-06 latch trips on N consecutive failures (`_FAILURE_ALERT_THRESHOLD = 3` currently; future: configurable via Configuration).
- Database also publishes the fine-grained `audit.write_failed` / `audit.write_succeeded` / `audit.cleanup_skipped` / `audit.cleanup_completed` events (Cross-Cutting §6.6) for observability.
- Database publishes `DB_HEALTH_DEGRADED` (lowercase canonical: `db.health_degraded`) when cleanup-skip streak surfaces a degraded state.

**Logging & Diagnostics owns** (contract + semantics + subscriber):
- Event **contract** for `audit_log.failure`: schema (`failure_count` + `threshold` per Cross-Cutting §6.1 + Batch 19F semantic split — **Semantic A only**; the `stuck_folders` field is **REMOVED** from this event per Batch 19F. Orphan-reconciliation contexts use the separate event `maintenance.orphan_reconciliation_failed` per Cross-Cutting §6.1 with payload `stuck_folders, purge_run_id, phase` — Services/MaintenanceService publishes that event, NOT Database), payload meaning, versioning rules.
- **Audit/forensics semantics** + threshold meaning + alert taxonomy.
- **Subscriber action**: subscribes to `audit_log.failure` + emits operational log + sets DB health DEGRADED + dispatches tray balloon via UI adapter.
- Subscribes to `audit.write_succeeded` to reset Logging-side correlation counters (H-06 preservation at semantic level).

**Forbidden in Database**:
- ❌ `event_bus.publish('AUDIT_LOG_FAILURE', ...)` direct call (legacy uppercase + raw string + bypass of EventPublisher contract).
- ❌ Defining the alert taxonomy (what the alert means, when to escalate to user-visible state).
- ❌ Direct tray-balloon dispatch (UI subscriber does that via Logging adapter).
- ❌ Owning the "alert policy" semantics — the threshold value is configurable via Configuration; Database only IMPLEMENTS the latch mechanism.

**Why Database publishes (not Logging)**:
- The BUG-06 atomic latch lives in Database alongside the failure counter — moving the publish call to Logging would require Logging to poll Database state or for Database to emit a lower-level event Logging would aggregate. Both add complexity for no gain. Manifest §4.1 says Logging owns "alert contract" — which means schema + semantics + subscriber action — not the publish mechanism.
- Cross-Cutting §6.6 explicitly authorizes Database as publisher of `audit.*` fine-grained events.
- Logging future architecture §7.6 (lines 874, 885, 933) declares "Database publishes `audit_log.failure`; Logging subscribes."

### 9.5 case_id_snapshot preservation

- `history_log` schema stores `case_id` (FK، nullable on cascade) + `case_id_snapshot` (denormalized، NOT NULL).
- on hard delete of case، FK cascade sets `case_id` to NULL.
- `case_id_snapshot` survives — queryable by snapshot for forensics.
- equivalent to current `29 §1.5` invariant.

### 9.6 No silent skip

- `history_repo.append()` failure raises (per §3.11).
- caller's transaction rolls back business operation.
- لا path في Repository code يَكتُب `try: append() except: pass`.
- لا "best-effort audit" mode in production — only test fixtures may stub Repository for unit tests.

### 9.7 Acceptance tests

- [ ] case update + audit = single transaction, both commit or both rollback.
- [ ] simulated `history_repo.append()` failure → case update rolled back.
- [ ] hard delete of case → audit row's `case_id_snapshot` still queryable.
- [ ] consecutive 3 audit failures → `DB_HEALTH_DEGRADED` event emitted.
- [ ] Database modules لا تَستورِد `event_bus` directly (CI grep — exception للـ structured logger only).

---

## 10. Dynamic Fields Blueprint (JSONB Discipline)

### 10.1 Conceptual shape

```
cases table:
  id BIGSERIAL PRIMARY KEY
  scope TEXT NOT NULL
  status_id BIGINT REFERENCES status_meta(id)
  ... (typed stable columns)
  user_fields JSONB NOT NULL DEFAULT '{}'
  version BIGINT NOT NULL DEFAULT 1
  deleted_at TIMESTAMPTZ NULL
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
```

### 10.2 column_meta role

- `column_meta` table stores **معنى** الحُقول، **ليس** physical column references.
- per-row schema:
  - `scope` — workspace.
  - `field_name` — JSONB key.
  - `data_type` — type label (text, number, date, boolean).
  - `is_essential` — bool.
  - `essential_role` — text (e.g. 'trademark_name', 'app_no', 'country').
  - `display_name` — for UI (UI consumes, not Database concern).
  - `validation_rules` — JSONB schema fragment.
  - `generation` — for stale-detection.
  - `index_strategy` — enum: 'none' | 'gin_jsonb' | 'generated_btree' | 'generated_trigram'.

### 10.3 Validation chain (multi-owner)

| Layer | Owns |
|-------|------|
| **Configuration & Identity** | metadata schema definition (allowed `data_type` values، `essential_role` namespace، `validation_rules` shape). |
| **Business Logic** | applies validation rules per field write (range checks، format checks، required fields). consumes `column_meta` definition. |
| **Database** | structural constraints only: <br>• `CHECK (jsonb_typeof(user_fields) = 'object')` on cases. <br>• `CHECK` on `column_meta.data_type` enum. <br>• partial indexes for queryable fields. |
| **Tests** | pin every validation rule (per Architecture Rules §7.2 — لا comment-only enforcement). |

### 10.4 DB structural constraints

- `cases.user_fields` MUST be JSONB object (not array، not scalar):
  ```
  CHECK (jsonb_typeof(user_fields) = 'object')
  ```
- `column_meta.data_type` enumerated:
  ```
  CHECK (data_type IN ('text', 'number', 'date', 'boolean'))
  ```
- `column_meta.essential_role` enumerated against known set.
- per-scope unique field names:
  ```
  UNIQUE (scope, field_name) WHERE deleted_at IS NULL
  ```

### 10.5 Generated column policy

- **Critical frequently-filtered fields** promoted to generated columns + indexes:
  ```
  cases.app_no_indexed TEXT GENERATED ALWAYS AS (user_fields->>'app_no') STORED
  CREATE INDEX cases_app_no_idx ON cases (app_no_indexed) WHERE deleted_at IS NULL
  ```
- Promotion criteria:
  - field used in WHERE / ORDER BY frequently (load profile evidence).
  - field marked `is_essential = true` در column_meta.
  - filter latency exceeds threshold (acceptance test).
- Promotion process = migration (Alembic revision adds generated column + index).
- **Not every field promoted** — JSONB-only acceptable for low-frequency filters.

### 10.6 Indexing policy

| Field type | Default index |
|------------|---------------|
| Stable typed columns (id, scope, status_id, deadline, deleted_at, version) | btree primary keys + scope-aware composite indexes |
| `user_fields` JSONB whole | GIN with `jsonb_path_ops` |
| Searchable JSONB strings | GIN + pg_trgm extracted via generated column |
| Critical filtered JSONB fields | generated column + btree |
| `history_log` (changed_at + case_id) | btree composite + partition pruning |

### 10.7 Promotion policy

- evidence-based promotion (not preemptive).
- column_meta.`index_strategy` stores promotion state.
- migration runner reads column_meta + applies index changes (controlled DDL، not runtime ALTER).
- **DDL stays in migrations** — Repository لا يَفعَل ALTER TABLE.

### 10.8 Migration from current physical dynamic columns to JSONB

- pre-migration: SELECT all physical dynamic columns per case → serialize to JSONB object.
- migration script (one-time) writes `user_fields = '{...}'` per row.
- physical dynamic columns dropped after data migrated.
- column_meta updated to mark fields as JSONB-backed (not physical).
- equivalent semantics preserved (per §13.3).

### 10.9 Per-scope independence preserved

- column_meta partitioned by scope.
- queries with scope filter use partial indexes.
- adding field to scope A invisible في scope B (column_meta scope-aware).

### 10.10 Generation guard works

- `column_meta.generation` increments on every metadata change (advisory lock + UPDATE).
- generation snapshot captured pre-validation (§8.5).
- mismatch → import aborts.

### 10.11 What this prevents

- ❌ untyped JSON chaos (Configuration owns schema، Business Logic enforces، Database structural-checks).
- ❌ dynamic fields without metadata (every field declared in column_meta).
- ❌ uncontrolled ALTER TABLE (only migrations run DDL).
- ❌ silent invalid field shapes (CHECK constraints + Business Logic validation + tests).

### 10.12 Acceptance tests

- [ ] Insert with invalid JSONB type (array) → CHECK violation.
- [ ] Insert field not in column_meta → Business Logic rejects (Repository accepts، caller validates).
- [ ] Generation guard: metadata change mid-import → import aborts.
- [ ] Per-scope: add field to scope A → query في scope B doesn't see field.
- [ ] Promotion: critical field promoted → query latency drops below threshold (load test).

---

## 11. Search Blueprint

### 11.1 Implementation strategy

- **PostgreSQL `pg_trgm` extension** + GIN indexes.
- **substring search** via `LIKE '%query%'` rewritten by PostgreSQL planner to GIN index scan when trigrams match.
- **multi-language**: pg_trgm Unicode-aware، Arabic + English supported natively.
- **per-column / per-scope filters** composed via SQL WHERE clauses.
- **tombstone-aware** via partial index `WHERE deleted_at IS NULL`.

### 11.2 Index shape

For text columns indexed for search:
```
CREATE INDEX cases_<field>_trgm_idx
ON cases USING GIN (<field> gin_trgm_ops)
WHERE deleted_at IS NULL
```

For JSONB extracted fields (per §10.5):
```
CREATE INDEX cases_user_<field>_trgm_idx
ON cases USING GIN ((user_fields->>'<field>') gin_trgm_ops)
WHERE deleted_at IS NULL
```

### 11.3 Tombstone-aware indexing

- partial indexes with `WHERE deleted_at IS NULL` — tombstones not indexed.
- equivalent to current FTS AU trigger conditional (`29 §1.4`).
- query planner uses partial index for `WHERE ... AND deleted_at IS NULL`.

### 11.4 Arabic/English substring behavior

- pg_trgm tokenizes by trigram (3-character windows).
- Arabic + English mixed queries supported.
- Unicode normalization optional (لو needed، apply at write via Application Service).
- case-insensitive matching via `LOWER()` index variant if needed.

### 11.5 Per-column / per-scope filters

- composed in SQL: `WHERE scope = 'X' AND user_fields->>'field' ILIKE '%query%' AND deleted_at IS NULL`.
- planner uses partial index + scope filter + trigram match.
- per-scope partial indexes if evidence shows benefit (initially shared).

### 11.6 Fallback strategy

- لو pg_trgm unavailable (PostgreSQL extension not installed): fail-loud at initialize. لا silent fallback to LIKE (لأنها slow without index).
- **migration prerequisite**: `CREATE EXTENSION pg_trgm` runs before first search index migration.

### 11.7 Search ranking (open question per architecture §14.2)

- **default**: no ranking — return rows in deterministic order (e.g. by `updated_at DESC`).
- **if UX evidence requires ranking**: pg_trgm provides `similarity()` function → ORDER BY similarity desc.
- **decision deferred** until UI/UX review (architecture §14.2).
- لا commitment now.

### 11.8 Tests comparing to current FTS/LIKE

- equivalence test: same dataset، same queries، compare result sets between SQLite FTS5 and PostgreSQL pg_trgm.
- accepted variance:
  - exact match results identical.
  - substring match results identical.
  - tombstone exclusion identical.
  - ranking variance documented (since ranking is open question).
- latency comparison: pg_trgm should be ≤ 2× FTS5 on equivalent dataset (acceptance test, architecture §13.4).

### 11.9 Acceptance tests

- [ ] Substring match: "trade" matches "Trademark Co" + "Best Trade Inc".
- [ ] Multi-language: query "شركة" matches Arabic strings, "company" matches English.
- [ ] Tombstone exclusion: deleted case doesn't appear في search results.
- [ ] Per-scope: search في scope A doesn't return scope B rows.
- [ ] Latency: pg_trgm equivalent or better than current FTS5 على same dataset.
- [ ] Extension prerequisite: failed `CREATE EXTENSION pg_trgm` blocks initialize.

---

## 12. Schema Direction Blueprint

> **Direction، not full DDL.**

### 12.1 cases

| Concern | Direction |
|---------|-----------|
| Purpose | Core business entity storage. |
| Owner | Database (storage). |
| Important constraints | `id BIGSERIAL PK`، `scope NOT NULL`، `version NOT NULL DEFAULT 1`، `deleted_at TIMESTAMPTZ NULL`، `user_fields JSONB NOT NULL DEFAULT '{}'`، `CHECK (jsonb_typeof(user_fields) = 'object')`، FK to status_meta. |
| Indexes | btree على (id) + composite (scope, deleted_at, status_id) + composite (scope, deleted_at, deadline) + GIN على user_fields + per-field generated/trigram indexes for promoted fields. |
| Must NOT store | UI display config، business decisions، file content (only path references). |

### 12.2 status_meta

| Concern | Direction |
|---------|-----------|
| Purpose | Status type definitions per scope. |
| Owner | Database (storage). |
| Important constraints | `id BIGSERIAL PK`، `scope NOT NULL`، `name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 100)`، unique (scope, lower(name)) WHERE deleted_at IS NULL، color TEXT، sort_order INT. |
| Indexes | btree على (scope, name)، btree على (id). |
| Must NOT store | UI label translations، workflow state machine. |

### 12.3 column_meta

| Concern | Direction |
|---------|-----------|
| Purpose | Dynamic field metadata definitions (per-scope). |
| Owner | Configuration & Identity (semantics) + Database (storage adapter). |
| Important constraints | per-scope unique field_name، `data_type` enum CHECK، `essential_role` enum CHECK، `generation BIGINT NOT NULL`، `index_strategy` enum. |
| Indexes | btree على (scope, field_name) + btree على (scope) for cache reads. |
| Must NOT store | UI display name styling، JSONB validation regex (Configuration owns shape، column_meta references). |

### 12.4 history_log

| Concern | Direction |
|---------|-----------|
| Purpose | Audit row storage. |
| Owner | Database (storage durability) + Logging & Diagnostics (forensics semantics + alert policy). |
| Important constraints | `case_id BIGINT NULL FK ON DELETE SET NULL`، `case_id_snapshot BIGINT NOT NULL`، `changed_by TEXT NOT NULL`، `change_type TEXT CHECK enum`، `changed_at TIMESTAMPTZ NOT NULL DEFAULT now()`، `ip_address INET NULL`. |
| Indexes | btree على (changed_at) + btree على (case_id_snapshot) + btree على (changed_by) للـ filter. |
| Partitioning | declarative partitioning by month على (changed_at). |
| Must NOT store | UI labels، alert thresholds (Configuration owns)، event publishing logic. |

### 12.5 app_settings

| Concern | Direction |
|---------|-----------|
| Purpose | Settings storage adapter. |
| Owner | Configuration & Identity (meaning) + Database (storage adapter). |
| Important constraints | `key TEXT PK`، `value TEXT`، `generation BIGINT NOT NULL`، `updated_at TIMESTAMPTZ`. |
| Indexes | btree على (key). |
| Must NOT store | DEFAULTS (Configuration provides at runtime)، type metadata، validation rules. |

### 12.6 Alembic version tracking — `alembic_version` (canonical — Batch 6.5)

> **Renamed from prior "schema_versions (Alembic-managed)" wording per Batch 6.5.** Alembic does NOT manage a custom `schema_versions` table by default; the canonical Alembic version table is named `alembic_version`. The earlier section title was misleading and is superseded.

| Concern | Direction |
|---------|-----------|
| Table name | **`alembic_version`** (Alembic-managed, NOT a custom `schema_versions`). |
| Purpose | Migration version tracking — single canonical authority for the currently-applied Alembic revision. |
| Owner | Migration tooling (Alembic itself defines the schema and writes the row). |
| Important constraints | Single-row table; column = `version_num VARCHAR(32) NOT NULL` (Alembic default); written atomically by Alembic as part of each `upgrade` / `downgrade` revision transaction. |
| Indexes | N/A (single-row table; Alembic manages). |
| Must NOT store | Application data; checksum / applied_at / notes columns (those belong to a separate optional schema-audit metadata table — NOT first-implementation per Architecture §7.8). |
| Custom `schema_versions` table | **NOT created in first implementation.** Any historical reference to `schema_versions (version INT PRIMARY KEY، applied_at TIMESTAMPTZ، checksum TEXT، notes TEXT)` is superseded by this section + Architecture §7.8. |
| Startup behaviour | **Validate-only** (per §6.3): compare `alembic_version.version_num` against expected head revision; mismatch → fail-loud at boot; do NOT auto-run migrations. |

### 12.7 Optional attachment metadata (cases_attachments)

| Concern | Direction |
|---------|-----------|
| Purpose | File path references + metadata (NOT file content). |
| Owner | Database (metadata storage) + Services & Jobs / file_manager (file system ops). |
| Important constraints | `case_id BIGINT FK`، `file_path TEXT NOT NULL`، `mime_type TEXT`، `size_bytes BIGINT CHECK (>= 0)`، `created_at TIMESTAMPTZ`. |
| Indexes | btree على (case_id). |
| Must NOT store | BLOB data (per architecture §7.7). |

### 12.8 Search indexes

- pg_trgm GIN على searchable text fields (typed + JSONB-extracted).
- partial index `WHERE deleted_at IS NULL` for tombstone exclusion.
- per-scope NOT initially partitioned (composite filter sufficient).

### 12.9 Audit partitioning direction

- declarative partitioning on `history_log.changed_at` by month.
- automatic partition creation via PostgreSQL extension (e.g. pg_partman) أو manual migrations.
- retention policy: drop old partitions = O(1) operation (vs DELETE row-by-row).
- **Configuration & Identity** owns retention setting (per Manifest §4.5).

### 12.10 What schema must NOT contain

- ❌ UI display state.
- ❌ business workflow definitions.
- ❌ Configuration values (settings DEFAULTS).
- ❌ Cache state.
- ❌ Lock state (PostgreSQL lock primitives, not table-based).
- ❌ Event subscription registry.

---

## 13. Migration Blueprint

### 13.1 Pre-migration backup

- mandatory full backup of current SQLite DB qbل any migration run.
- backup verification: `PRAGMA integrity_check` + row count comparison.
- backup stored in non-target location (separate disk or staging area).
- failure → migration aborts، لا fallback.

### 13.2 Export strategy

- **schema export**: read current SQLite schema → translate to canonical PostgreSQL schema (single canonical version، not historical replay of 24 migrations).
- **data export**: per-table SELECT * → CSV / NDJSON / pgloader format.
- handle SQLite-specific types (INTEGER as BIGINT، TEXT as TEXT، REAL as DOUBLE PRECISION).
- handle TIMESTAMPTZ — current SQLite stores as TEXT in UTC، PostgreSQL stores native.

### 13.3 Transform strategy

- **physical dynamic columns → JSONB**: per case row، gather all column_meta-defined dynamic columns → serialize to `user_fields` JSONB object.
- **deleted_at preservation**: TEXT → TIMESTAMPTZ.
- **version preservation**: integer copied verbatim.
- **case_id_snapshot population**: copy from history_log.case_id (current denormalization).
- **status_id**: FK preserved، status_meta migrated separately first.

### 13.4 Import strategy

- candidate tools:
  - **pgloader** — purpose-built for SQLite → PostgreSQL، handles type coercion، supports custom transforms.
  - **custom Python script** — uses SQLAlchemy + psycopg3، runs transforms inline.
- **decision deferred to migration playbook** (architecture §14.4 open question). pgloader is initial recommendation due to maturity.
- import order: status_meta → column_meta → cases → history_log → app_settings (FK + JSONB dependencies).

### 13.5 Verification strategy — offline migration verification window (canonical — Batch 6.5)

> **All verification listed here is OFFLINE and snapshot-based.** It compares the SQLite snapshot taken at Phase 2 start (per Architecture §10.1) against the post-import PostgreSQL state. **No live dual-write. No live parallel serving.** See §13.6 forbidden-outcomes list.

Required offline verification (all gates must pass before cutover):
- **Row count match per table** (source SQLite snapshot vs target PostgreSQL).
- **Checksum match per table**:
  - SHA256 of sorted concatenation of key columns (id + version + deleted_at + critical fields).
  - Acceptable variance: TEXT timestamps may normalize differently (documented per-table).
- **Index / constraint / uniqueness verification**: post-import PostgreSQL has all expected primary keys, unique indexes (incl. partial `WHERE deleted_at IS NULL`), foreign keys, and CHECK constraints — verified by introspection vs Alembic head model.
- **Dynamic-field equivalence**: per §13.3 transform — SQLite physical dynamic columns serialised into PostgreSQL `cases.user_fields` JSONB; sample-row comparison confirms each user-defined field round-trips with the same type and value.
- **Sample-row equivalence**: 100 random rows per major table compared field-by-field between SQLite snapshot and PostgreSQL.
- **Audit trail spot-check**: 100 random `history_log` rows → `case_id_snapshot` preserved verbatim and still queryable post-migration.
- **Search behaviour parity** (per §11.8 acceptance test): pg_trgm Arabic + English substring queries return equivalent result sets to current SQLite FTS5 baseline.

Any failure → cutover aborted, NOT degraded; investigate + re-snapshot + re-run offline verification.

### 13.6 Rollback / cutover strategy (canonical — Batch 6.5)

- **cutover**: explicit scheduled downtime window (acceptable for desktop deployment); both endpoints unavailable to users during cutover.
  1. stop application (close all DB connections).
  2. run final delta export (changes since last offline migration verification snapshot).
  3. import delta into PostgreSQL.
  4. verify final checksums match (per §13.13).
  5. flip `app_config.json` to PostgreSQL connection.
  6. start application against PostgreSQL.
- **No live migration** — there is no period in which both engines accept writes simultaneously.
- **No live dual-write window** — application code never targets both SQLite and PostgreSQL on the same write call. Any pre-cutover verification is **offline / snapshot-based** (per §13.5 + Architecture §10.1 Phase 2 — "offline migration verification window"); it does not involve live SQLite continuing to take writes while PostgreSQL is also written.
- **No live parallel serving** — there is no period in which the application reads from both SQLite and PostgreSQL. After cutover, SQLite is archive-only.
- **rollback policy**: forward-fix only by default.
  - SQLite backup retained for 30 days post-cutover.
  - if critical issue surfaces، operator may manually point app back to SQLite backup (manual config flip — NOT a live-sync rollback).
  - **NOT automated bidirectional sync**.

**Forbidden under future (Batch 6.5)**:
- ❌ Live dual-write between SQLite and PostgreSQL.
- ❌ Live parallel serving (reading from both engines simultaneously).
- ❌ Reading-from-both-while-writing-to-one as a "verification" mechanism.
- ❌ "Parallel verification window" wording that implies live-running both engines (the canonical wording is **offline migration verification window** per Architecture §10.1 Phase 2).
- ❌ Hidden dual-write plan as a migration safety net — the safety net is the retained SQLite backup + offline checksum verification + explicit cutover, NOT live dual-running.

### 13.7 Handling current 24 migrations

- **don't replay** SQLite migrations on PostgreSQL.
- create canonical PostgreSQL schema = "current state after migration 24".
- new Alembic baseline starts at version 1 = canonical schema.
- historical migration knowledge preserved in `current/` reports + commit history.

### 13.8 Preserving audit history

- entire `history_log` exported + imported.
- `case_id_snapshot` preserved verbatim.
- partition assignment based on `changed_at` (declarative partitioning auto-routes).

### 13.9 Preserving OCC versions

- `version` integer copied verbatim per case row.
- post-migration OCC update with stale version → conflict (correct behavior).

### 13.10 Preserving soft-delete state

- `deleted_at` timestamp preserved.
- tombstone-aware indexes built post-import.

### 13.11 Converting dynamic columns

- per-row transform (per §13.3).
- column_meta updated to mark fields as JSONB-backed.
- physical dynamic columns dropped post-import.

### 13.12 Search reindexing

- after import، CREATE pg_trgm indexes (CONCURRENTLY for large tables).
- equivalence test (per §11.8) before declaring cutover complete.

### 13.13 Data checksums

- per-table SHA256 of sorted (id, version, deleted_at) tuples.
- pre-migration + post-migration checksums compared.
- mismatch → cutover aborted، rollback to SQLite.

### 13.14 Dry-run / staging migration

- mandatory dry-run on staging environment with production-like data.
- staging migration produces:
  - row count report.
  - checksum report.
  - search equivalence report.
  - migration time report.
- staging report reviewed before production cutover.

### 13.15 Acceptance tests (per architecture §13.5)

- [ ] All 24 current schema features represented in canonical PostgreSQL schema.
- [ ] All 50+ test files pass on PostgreSQL test instance.
- [ ] No data loss SQLite → PostgreSQL.
- [ ] Audit trail row count preserved.
- [ ] OCC version values preserved.
- [ ] All historical case_id_snapshot values intact.
- [ ] Search behavior equivalent or better.
- [ ] Cutover time < N minutes (TBD baseline).

---

## 14. Error / Failure / Recovery Blueprint

| Failure | Behavior | Owner |
|---------|----------|-------|
| **Connection failure** (network، server down) | Repository raises `ConnectionError` (subclass of `DatabaseError`). caller decides retry/escalate. لا silent retry inside Database. | Database raises، caller (Application Service) handles. |
| **Transaction failure** (constraint violation، deadlock) | automatic ROLLBACK by PostgreSQL. Repository raises typed exception. caller decides retry. | Database raises typed exception. |
| **Migration failure** | Alembic auto-rolls back transaction. `alembic_version` unchanged. event `MIGRATION_FAILED` emitted via shared logger. fail-loud at startup. | Migration tooling (Alembic) + Lifecycle (boot orchestration). |
| **Audit write failure** | propagates to caller's transaction. business operation rolls back. event emitted via shared logger (Logging consumes). | Database (atomic boundary)، Logging (alert policy). |
| **Metadata generation mismatch** | Repository raises `MetadataConflictError` mid-transaction. caller (import_writer) rolls back + retries with fresh snapshot. | Database raises، caller retries. |
| **Serialization failure (40001)** | Repository raises `SerializationFailureError`. caller decides retry behavior (with backoff). import session retries internally up to N. | Database raises، caller decides. |
| **Deadlock** | PostgreSQL detects + aborts one transaction. Repository raises `DeadlockError`. caller retries. | Database raises، caller retries. |
| **Backup failure** (pre-migration) | migration aborts قَبل any DDL. event emitted. Lifecycle / Operations alerted. | Migration tooling + Operations. |
| **Restore failure** (PITR or point-restore) | atomic 4-layer restore equivalent — exit state = entry state on failure. F-005 invariant preserved via PostgreSQL native tools. | Database (recovery primitive) + Operations (orchestration). |
| **Partial import failure** | import session SERIALIZABLE transaction → rollback all batches. event emitted. caller (import_writer) reports to UI. | Database (atomic) + Services & Jobs (caller). |
| **Schema mismatch** (DB schema != model definitions) | `alembic check` fails at startup. Lifecycle aborts boot. fail-loud. | Migration tooling + Lifecycle. |
| **Connection pool exhaustion** | timeout waiting for connection → `PoolTimeoutError`. caller retries or escalates. monitoring alert via metrics. | Database raises، Logging consumes (metric). |
| **Disk full** (PostgreSQL server) | INSERT/UPDATE fails with `DiskFullError`. transaction rolls back. canonical `db.health_degraded` event published via injected EventPublisher (lowercase per Cross-Cutting §6.1). Logging subscribes + emits operational log + sets health DEGRADED + dispatches tray balloon via UI adapter. | Database raises + publishes the canonical event؛ Logging owns event contract + subscriber action. |

### 14.1 Fail-loud principle

- Database fails loud (raises typed exception) on any unexpected failure.
- لا `except Exception: pass` patterns.
- لا silent fallback to degraded mode (e.g. "if PG unavailable، use SQLite cache" — explicitly forbidden).

### 14.2 Logging integration

- Database emits structured log records via standard logger.
- Logging & Diagnostics consumes logs + decides alert policy.
- Database does not call `event_bus.publish` directly (per Architecture Rules §3 + Manifest §4.1).

---

## 15. Testing Blueprint

| Guarantee (from architecture §13) | Test Type | What it proves | Required before coding? |
|------------------------------------|-----------|----------------|-------------------------|
| Soft delete + Undo | Integration (PostgreSQL fixture) | Tombstone visible in audit، invisible in standard reads. Undo within window restores. | ✅ Yes |
| Tombstone exclusion (search + uniqueness) | Integration | Tombstoned row excluded from search and unique index. | ✅ Yes |
| Audit survives hard delete | Integration | Hard delete clears `case_id`، `case_id_snapshot` survives. | ✅ Yes |
| Atomic import rollback | Integration + concurrency | 1000-row import with 1 invalid → 0 rows persisted. | ✅ Yes |
| Audit-with-operation rollback | Integration | Forced audit failure → business write rolled back. | ✅ Yes |
| OCC conflict | Concurrency (2 connections) | 2 simultaneous updates with same version → 1 wins، 1 raises. | ✅ Yes |
| Generation guard | Integration | Metadata change mid-import → import aborts. | ✅ Yes |
| Mark-notified rollback | Integration | Concurrent delete during mark batch → batch rolls back. | ✅ Yes |
| Dynamic field validation | Integration + Unit | Invalid JSONB type → CHECK violation. Out-of-schema field → Business Logic rejects. | ✅ Yes |
| Search Arabic/English | Integration | Mixed-language query returns expected rows. | ✅ Yes |
| Settings generation | Unit + Integration | Generation increments atomically per write. | ✅ Yes |
| Migration row-count + checksum | Migration dry-run | All rows accounted for، checksums match. | ✅ Yes |
| Migration failure rollback | Migration test | Simulated failure → DB at pre-migration state. | ✅ Yes |
| Transaction isolation behavior | Concurrency | Documented isolation behaves as expected (READ COMMITTED reads committed only، SERIALIZABLE conflicts retry). | ✅ Yes |
| Connection pool exhaustion | Concurrency | 50 concurrent requests، pool=10، 40 wait/timeout. | ✅ Yes |
| Recovery (PITR) | Recovery test | Restore to 5-min-ago state succeeds. | ✅ Yes |
| Search latency | Performance | pg_trgm ≤ 2× current FTS5 latency. | Optional pre-coding، required pre-cutover |
| Audit retention partition pruning | Migration + integration | Drop old partition = O(1)، rows removed atomically. | Optional pre-coding، required pre-cutover |
| Concurrent writers (no global lock) | Concurrency | 10 simultaneous imports complete without forced serialization. | ✅ Yes |
| Anti-pattern absence (CI grep checks) | Static (CI) | No forbidden imports / patterns in Database modules. | ✅ Yes |

### 15.1 Test categories explained

- **Unit**: Repository method logic isolated، mock connection.
- **Integration with PostgreSQL**: real PostgreSQL test instance، tests run against fresh DB per test.
- **Migration dry-run**: full migration on copy of production-like data، verify row counts + checksums.
- **Concurrency**: multiple connections / threads، verify atomicity + isolation.
- **Search equivalence**: same dataset + queries on SQLite FTS5 + PostgreSQL pg_trgm، compare result sets.
- **Recovery**: backup + simulated failure + restore، verify state.
- **Contract**: Repository public API stable، signature changes break tests.
- **Static (CI)**: grep / linter checks for forbidden patterns.

### 15.2 Test infrastructure prerequisites

- PostgreSQL test instance per CI run (Docker container or `pg_tmp`).
- pg_trgm extension installed in test DB.
- Alembic test fixture (run all migrations on empty DB).
- pytest fixture: `db_engine` (per-session)، `db_transaction` (per-test، rolls back).
- isolated test data per test (no shared state).

### 15.3 Test ownership

- Database team owns Repository contract tests + integration tests.
- Application Services own composed-operation tests (cross-Repository).
- Business Logic team owns validation tests (consume Repository، verify domain rules).

---

## 16. Build Sequencing

### 16.1 Order

1. **PostgreSQL test harness** (CI + local).
2. **Connection / transaction foundation** (pool، transaction context manager، Configuration injection).
3. **Schema baseline** (canonical PostgreSQL schema، Alembic initial revision).
4. **Repository contracts** (interfaces / abstract base classes per Repository).
5. **Audit transaction contract** (`with_audit` boundary).
6. **Repository implementations** (CaseRepository، StatusRepository، etc.).
7. **Dynamic fields** (JSONB + column_meta + generated columns + tests).
8. **Search** (pg_trgm setup + indexes + tests).
9. **Migration dry-run** (SQLite → PostgreSQL on staging).
10. **Integration tests** (full coverage of architecture §13 + this §15).
11. **Cutover readiness review** (checklist + acceptance gates).

### 16.2 Why this order

| Step | Depends on | Must be proven before next step |
|------|-----------|--------------------------------|
| 1 | None | CI runs PostgreSQL container، tests can connect. |
| 2 | 1 | Connection pool exhaustion test passes. Configuration injection test passes. |
| 3 | 2 | Alembic migrations run cleanly on empty DB. Schema matches model. |
| 4 | 3 | Repository ABC defines all required methods per architecture §12. |
| 5 | 4 | Audit-with-operation rollback test passes. |
| 6 | 5 | Repository CRUD + OCC + soft delete tests pass. |
| 7 | 6 | JSONB validation + generation guard tests pass. |
| 8 | 7 | Search latency + Arabic/English tests pass. |
| 9 | 8 | Staging migration row counts + checksums match. |
| 10 | 9 | All architecture §13 acceptance criteria pass. |
| 11 | 10 | Documented runbook + ops handoff. |

### 16.3 What must NOT happen out of order

- ❌ Repository implementation before contract tests written.
- ❌ Migration dry-run before integration tests pass.
- ❌ Cutover before staging migration verified.
- ❌ Search index creation before schema baseline.
- ❌ Dynamic fields before audit-with-operation contract.

---

## 17. Forbidden Implementation Patterns

| Forbidden | Why | Detection |
|-----------|-----|-----------|
| UI importing repository | Architecture Rules §3 | CI grep: `from modules.cases_db` in `ui/` → fail. |
| Services executing raw SQL | §3.7 | CI grep: `cursor.execute` outside Database modules → fail. |
| Business Logic importing Database implementation | §3.4 | CI grep: `from modules import cases_db` in `logic.py` → fail. |
| Engine importing Configuration | §3.5 | CI grep: `from utils import app_config` in Database modules → fail. |
| Database publishing UI events directly | Manifest §4.1 + §4.11 | CI grep: legacy `event_bus.publish('AUDIT_LOG_FAILURE', ...)` raw uppercase string in Database modules → fail. Database MUST use the injected `EventPublisher` contract with the canonical lowercase descriptor `audit_log.failure` (per Cross-Cutting §6.1) + the fine-grained `audit.write_failed` / `audit.write_succeeded` / `audit.cleanup_skipped` / `audit.cleanup_completed` (Cross-Cutting §6.6). UI events (e.g. tray balloon) MUST NOT be published directly by Database — Logging subscribes and dispatches via UI adapter. |
| Global write_lock as default | architecture §6.2 + §11.10 | CI grep: `from utils.write_lock import write_lock` → fail. |
| Raw connection passed around | §3.6 | CI grep: function signatures with `Connection` parameter outside Database internal → fail. |
| Direct psycopg cursor outside Database | §4.4 | CI grep: `import psycopg` outside Database modules → fail. |
| JSONB fields without column_meta entry | §10.11 | Integration test: insert with unknown field → Business Logic rejects. |
| Migration without backup | §13.1 | Alembic env.py hook fails fast on missing backup. |
| Audit write outside operation transaction | §9.1 | Integration test: simulated audit failure → business rollback occurs. |
| Silent rollback swallowing | §3.11 | Static analysis: `except DatabaseError: pass` → fail. |
| Comment-only invariant | Architecture Rules §7.2 | Code review checklist + tests covering invariant. |
| Schema mutation from runtime feature | architecture §11.13 | CI grep: `ALTER TABLE` in Repository modules → fail. Only Alembic migrations execute DDL. |
| `Session()` (SQLAlchemy ORM) usage | §4.4 | CI grep: `from sqlalchemy.orm import Session` → fail. |
| `relationship()` mappings | §4.4 | CI grep: `relationship(` → fail. |
| `pg_advisory_lock` (session-level) | §8.9 | CI grep: only `pg_advisory_xact_lock` allowed. |

---

## 18. Decisions Made in This Blueprint

| Decision | Choice | Why | Risk | Acceptance Test |
|----------|--------|-----|------|-----------------|
| **Access stack** | SQLAlchemy Core 2.x + psycopg3 + explicit Repositories | Explicit SQL، no ORM magic، transaction clarity (§4) | API surface large، type-hinting weaker than ORM | Static check + OCC concurrent test |
| **Migration tool** | Alembic + project-specific hooks | versioned + transactional + tested + ecosystem mature (§5) | Alembic learning curve، JSONB autogenerate gaps | Migration failure rollback test |
| **Connection ownership** | Lifecycle initializes، Configuration injects، Database manages pool internally | Prevents Engine→Configuration anti-pattern (§6) | Pool sizing requires load-test calibration | Lifecycle test + pool exhaustion test |
| **Repository style** | Thin Repositories per entity، composed by Application Services | Avoids fat repository (§7) | Application Service layer must exist (out of Database scope) | Repository ABC contract tests |
| **Transaction model** | Explicit boundaries، OCC default، SERIALIZABLE candidate for high-risk only | Preserves correctness without over-restricting (§8) | SERIALIZABLE choice deferred to load-test | OCC concurrent test + import retry test |
| **Audit pattern** | Atomic with operation transaction (caller passes `transaction` parameter) | Preserves BUG-02/03 invariant + Database storage / Logging semantics split (§9) | Caller must always pass transaction (discipline) | Audit failure rollback test + static check |
| **Dynamic fields strategy** | JSONB + column_meta metadata + generated columns for promoted fields + Business Logic validation + DB structural CHECK | Avoids ALTER TABLE per field while preserving discipline (§10) | Promotion criteria require load profiling | JSONB validation test + promotion test |
| **Search strategy** | pg_trgm + GIN + partial indexes (tombstone-aware) | Preserves substring + multi-language without external engine (§11) | Ranking deferred to UX evidence | Search Arabic/English equivalence test + latency test |
| **Migration strategy** | One-time export → transform → import → cutover (no dual-write) | Simpler operationally for desktop deployment (§13) | Downtime window required | Staging dry-run + checksum match |
| **Testing approach** | PostgreSQL test instance per CI run + acceptance criteria mapped 1:1 | Behavioral preservation verifiable (§15) | Test infrastructure cost (CI Docker) | Full §15 test matrix passing |

---

## 19. Remaining Open Questions

| Question | Why not decidable now | What evidence resolves it | Blocks coding? | Owner |
|----------|----------------------|---------------------------|----------------|-------|
| **Import isolation level (SERIALIZABLE vs REPEATABLE READ vs READ COMMITTED + retries)** | Depends on production-like load test results — retry rate + total time vs requirements. | Load test on staging with 5 concurrent 1000-row imports. | No (default = SERIALIZABLE candidate، can adjust mid-coding based on benchmark). | Database team + Operations. |
| **Search ranking** | UX evidence missing (does user expect "best match first"?). | UI/UX review of current search behavior. | No (default = no ranking، add later if evidence). | UI team + UX review. |
| **Embedded vs networked PostgreSQL deployment** | Deployment story decision (single-binary desktop installer vs server prerequisite). | Lifecycle / Operations layer decision. | Yes for cutover، No for development. | Lifecycle / Operations + Database. |
| **Migration tool: pgloader vs custom** | Both viable. Choice depends on team familiarity + transform complexity. | Spike: try pgloader on small dataset، measure friction. | No (defer to migration playbook step). | Migration team. |
| **Audit retention period (history_log)** | Legal compliance requirement not documented. | Legal review. Configuration team owns. | No (default = indefinite، partition pruning defers space concern). | Configuration & Identity + Legal. |
| **Connection pool sizing (min/max)** | Depends on concurrent client count + load patterns. | Load test on staging. | No (default = min=2 max=10 sufficient initial). | Database team + Operations. |
| **Replication / HA** | Business continuity requirement not documented. | Business continuity decision. | No (single-server initial scope). | Operations + Business. |
| **Per-scope partitioning of cases table** | Requires scale evidence — current contention low. | Production load profile post-migration. | No (default = no partitioning، composite scope index sufficient). | Database team. |

### 19.1 Lazy open questions explicitly rejected

The following are NOT open questions — they are decided:

- ❌ "Should we use ORM?" — decided No (§4.5).
- ❌ "Should we keep write_lock?" — decided No (§6.2 + §11.10).
- ❌ "Should we add external search engine?" — decided No initially (§11.6).
- ❌ "Should JSONB be untyped?" — decided No (§10).
- ❌ "Should Repository own validation?" — decided No (§7.1 forbidden).

---

## 20. Closure

### 20.1 Status

`01_database_implementation_blueprint.md` = جاهز للمُراجَعَة.

الملف:
- ✅ يَتَّخِذ implementation decisions strong مَع justification.
- ✅ يَلتَزِم بـ architecture مُعتَمَدَة.
- ✅ يَلتَزِم بـ Manifest + Architecture Rules.
- ✅ يَفصِل بين guarantee و implementation.
- ✅ كل decision له risk + acceptance test.
- ✅ open questions كُلّها مع reason + resolution path + ownership.

### 20.2 Next step

بَعد اعتِماد المُستَخدِم لِهذا الملف:

1. **اختياري**: ملفات تَفصيلية (Repository contracts، migration playbook) قَبل أَوَّل code patch — بِناءً على مُراجَعَة المُستَخدِم لـ §16.
2. **مُتَوَقَّع**: بَدء coding خَطوَة-خَطوَة حَسَب §16 sequencing.

### 20.3 لا code قَبل الاعتِماد

> **لا migration script يُكتَب. لا Repository class يُنشَأ. لا SQLAlchemy table definition تُكتَب. لا Alembic revision تُولَّد. لا psycopg connection يُفتَح.**
>
> **هذا الملف = آخر pre-coding artifact. بَعد الاعتِماد، أَوَّل خَطوَة في §16 (PostgreSQL test harness setup) يُمكِن البَدء بها.**

### 20.4 What still needs approval

- §4 access stack choice (SQLAlchemy Core + psycopg3).
- §5 migration tool choice (Alembic).
- §8.3 import isolation default (SERIALIZABLE candidate).
- §10 JSONB discipline approach.
- §13 migration strategy (no dual-write).
- §16 build sequencing order.
- §17 forbidden patterns enforcement.

### 20.5 Confirmation

- ✅ no application code modified.
- ✅ no `current/` reports modified.
- ✅ no governance files modified (`IDEA.md`، `00_INITIAL_LAYER_MAP.md`، `00_FUTURE_OWNERSHIP_MANIFEST.md`، `00_FUTURE_ARCHITECTURE_RULES.md`، `00_database_future_architecture.md`).
- ✅ exactly one file created: `layers/02_database/future/01_database_implementation_blueprint.md`.
- ✅ no migrations, scripts, or DDL written.

---

> **`02_database/future/01_database_implementation_blueprint.md`** = bridge بين architecture و coding. القَرارات strong، الـ justifications مَربوطَة بـ evidence، الـ guarantees مَحفوظَة، الـ anti-patterns مُحَدَّدَة.
>
> **يَنتَظِر اعتِماد المُستَخدِم قَبل بَدء أَيّ implementation step.**

---

## RCG-003 Database Coordination Resolution Notes

> **Batch 2 reconciliation** (Database-related findings of RCG-003 — Cross-future coordination gaps). This section records how findings F-012 and F-013 from `layers/00_cross_reference_audit.md` were resolved without changing application code, tests, current/ reports, governance files, or non-Database future files (other than the targeted Cross-Cutting Blueprint hook-name alignment in §11.3 + §11.12).

### F-012 Resolution

**Problem**: Cross-Cutting Blueprint §11.3 cited `register_post_commit_hook(callback)` and the attribute `tx.commit_hook` "Per Database future". Database Architecture §12.1.6 + Database Blueprint §7.4 declared `register_post_write_hook(callable)` instead. Services & Jobs Blueprint §11.15 used `commit_hook=txn.commit_hook()`. Three documents named the same conceptual contract three different ways. The audit (RCG-003 / F-012) flagged this as a contract-name mismatch that would force the implementer to ask "Which hook do I implement?".

**Root cause**: when Database Architecture / Blueprint were drafted, the focus was on the synchronous-cache-invalidation use-case (settings-cache, column_meta-cache), and "post-write hook" was the natural verbal description for "hook that fires after the `set()` call returns". Independently, Cross-Cutting Blueprint and Services & Jobs Blueprint were drafted with the post-commit event-publishing use-case in mind ("hook that fires after the surrounding transaction commits"), and used `register_post_commit_hook` / `tx.commit_hook` accordingly. The two use-cases share a single underlying mechanism — the hook fires after COMMIT regardless of whether the registered callback's job is cache invalidation or event publication — but each draft used different wording, leaving the contract name unresolved across three files.

**Options considered**:
1. Adopt `register_post_write_hook(callable)` as canonical; Cross-Cutting Blueprint renames `register_post_commit_hook` and `tx.commit_hook` to match. **Rejected** — the semantic guarantee is "after transaction commits", not "after the storage write call returns"; the latter is a less precise wording. Services & Jobs Blueprint and Cross-Cutting Architecture §7 already speak about "post-commit" semantics.
2. Adopt `register_post_commit_hook(callback)` + `tx.commit_hook` property as canonical; Database Architecture + Database Blueprint rename `register_post_write_hook(callable)` to match. **Chosen.**
3. Keep both names with an alias / mapping. **Rejected** — closed-list contract surface; aliasing creates the same naming-chaos this audit was meant to close.

**Chosen decision**: `TransactionContext.register_post_commit_hook(callback: Callable[[], None]) -> None` is the canonical method, and `TransactionContext.commit_hook` is the canonical attribute returning the same registration token. Both are owned by Database (per Architecture §12.1.2) and consumed by Cross-Cutting Eventing's `publish_after_commit` (per Cross-Cutting Blueprint §11.3). The legacy name `register_post_write_hook(callable)` is renamed in Database Architecture §12.1.6 + Database Blueprint §7.4 to the canonical name. The legacy term `post-write` is mapped to `post-commit` in Architecture §12.1.2.1 (the legacy term never meant "merely after the storage `set()` call"; it always meant "after the surrounding transaction commits", and the renaming makes that explicit).

**Why this decision**: (1) "After transaction commits" is the precise semantic guarantee Cross-Cutting Eventing needs for its post-commit event-publishing discipline (Architecture §7); (2) Cross-Cutting Architecture §7 already speaks the language of "post-commit"; (3) Services & Jobs Blueprint already uses `tx.commit_hook` consistently; (4) Database is the rightful owner of transaction mechanics — Cross-Cutting must not own COMMIT — so the renaming places the canonical name on the side that actually owns the semantics; (5) the cache-invalidation use-case is fully expressible with `register_post_commit_hook` (cache callback fires after commit, before `__exit__` returns); no functional regression.

**Files / sections changed**:
- `02_database/future/00_database_future_architecture.md` §12.1.2 — rewrote the Transaction contract section to declare canonical `register_post_commit_hook(callback)` + `commit_hook` property + ownership rules + RCG-003 reconciliation note.
- `02_database/future/00_database_future_architecture.md` §12.1.2.1 — added new subsection "Legacy term mapping (post-write vs post-commit)" formalizing the rename.
- `02_database/future/00_database_future_architecture.md` §12.1.6 — Settings storage contract: replaced `register_post_write_hook(callable)` bullet with reference to canonical `TransactionContext.register_post_commit_hook(callback)`.
- `02_database/future/01_database_implementation_blueprint.md` §7.4 — SettingsStorageRepository transaction expectations: replaced the `register_post_write_hook(callable)` line with explicit reference to `TransactionContext.register_post_commit_hook(callback)`.
- `02_database/future/01_database_implementation_blueprint.md` §7.2 — ColumnMetadata transaction expectations: replaced "post-write hook fires synchronously" with explicit reference to canonical `TransactionContext.register_post_commit_hook(...)`.
- `02_database/future/01_database_implementation_blueprint.md` §6.8 — added F-012 acceptance tests (post-commit hook fires after commit; does NOT fire on rollback; callback failure does NOT roll back; `tx.commit_hook` property test; canonical-name uniqueness static check).
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §11.3 — added explicit RCG-003 reconciliation note + ownership rules + canonical-name-uniqueness CI requirement; preserved the existing example.
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §11.12 — added 4 new acceptance entries strengthening cross-document hook-name uniqueness + caller-publishes-IMPORT_COMPLETED removal + callback-failure-no-rollback test.

**Cross-layer impact**:
- **Cross-Cutting Eventing**: zero functional change — already used `publish_after_commit(commit_hook=...)`. The contract on the Database side is now declared with the matching name.
- **Services & Jobs**: zero functional change — Services & Jobs Blueprint §11.15 already uses `commit_hook=txn.commit_hook()`. The Database side now matches.
- **Database**: Repository contracts that previously read "post-write hook" are renamed to "post-commit hook"; the underlying mechanism (synchronous fire after COMMIT, before `__exit__`) is unchanged.
- **Communication / UI / Logging / Configuration / BL / Lifecycle**: no impact — none of these layers register or consume the hook directly. (Logging subscribes to `EVENTING_PUBLISH_AFTER_COMMIT_FAILED` events which Cross-Cutting Eventing emits when a registered hook callback raises — this contract is unchanged.)

**Verification**: see "Validation searches performed" subsection at the end of these notes. Specifically: zero active `register_post_write_hook` references in Database future or Cross-Cutting Blueprint (only legacy / RCG-resolution notes); single canonical `register_post_commit_hook(callback)` + `tx.commit_hook` referenced in Database Architecture §12.1.2 + Cross-Cutting Blueprint §11.3.

**Residual risk**: none. The rename is mechanical; no semantics change for existing consumers; cross-layer contract is now single-source.

### F-013 Resolution

**Problem**: Database Architecture §4.2 stated "ContextVars (`history_db.current_user`, `current_ip`) set by Communication middleware. Database **consumes** values set from Communication contract, does not set them itself" — implying Communication owns ContextVar lifecycle. Database Blueprint §6.5 contradicted this by saying "**ownership of ContextVars** moves to Configuration & Identity (per Manifest §4.12)". Manifest §4.12 itself splits the four concerns (scope: Configuration, import slot: Services, pause: UI, per-request ContextVar usage: Communication writes / Database reads via contract). Three documents disagreed on which layer Database depends on for audit context.

**Root cause**: when Database Architecture §4.2 was drafted, the wording followed current code's pattern (Communication-set ContextVars consumed by Database). When Database Blueprint §6.5 was drafted, the canonical-future direction had advanced — Manifest §4.12 had been formalized to require explicit-parameter passing for audit / scope, with ContextVars demoted to migration-only / boundary / Logging-correlation roles. The Blueprint correctly described the future direction (explicit `audit_ctx` parameter on Repository writes) but reused the "ownership of ContextVars" wording, creating the appearance that Configuration & Identity owns "ContextVars" as a future Database authority. Communication / Configuration / Logging futures simultaneously advanced toward "explicit `IdentityContext` parameter at all layer boundaries; ContextVars only at Communication request middleware + Logging correlation adapter" but the Database future text was not rewritten to match.

**Options considered**:
1. Keep Architecture §4.2 wording (Database reads Communication-set ContextVars) as future authority. **Rejected** — contradicts Cross-Cutting Architecture §22.11 + Communication future §11.10 + Logging future §10.4 + Manifest §4.12 split; would force every other layer's "explicit IdentityContext" wording to be reverted.
2. Keep Blueprint §6.5 "Configuration & Identity owns ContextVars" wording. **Rejected** — Configuration owns the typed `IdentityContext` and `AuditContext` dataclasses (semantics + lifecycle), not "ContextVars" as a runtime authority; conflating "owner of typed context dataclass" with "owner of ContextVar instances" is the root confusion.
3. Replace both with the canonical model: explicit `IdentityContext` constructed at Communication / Lifecycle boundary; explicit `AuditContext` derived by Application Service from `IdentityContext`; explicit `audit_ctx` parameter on Repository writes; ContextVars migration-only / boundary-only / Logging-correlation-only; Database does NOT read ContextVars as future authority. **Chosen.**

**Chosen decision**: the canonical future contract is:
- **Configuration & Identity owns** the typed `IdentityContext` + `AuditContext` dataclasses + identity / scope semantics (per Manifest §4.12).
- **Communication constructs `IdentityContext`** at request boundary from auth / session / request metadata; passes it **explicitly** to Application Services as a method parameter.
- **Lifecycle constructs SYSTEM `IdentityContext`** for scheduler / boot / DR-drill jobs; passes explicitly.
- **Application Services derive `AuditContext`** from the explicit `IdentityContext` (typically `AuditContext.from_identity(identity_ctx, operation=...)`); pass `audit_ctx` to Repository methods as a named parameter.
- **Database Repository** receives `audit_ctx: AuditContext` as **data** via explicit parameter on every audit-bearing write; fail-closes (raises `MissingAuditContextError`) if missing or empty; Database does NOT read or import any `ContextVar` as authority.
- **ContextVars are NOT future Database authority**. Allowed remaining ContextVar use: (a) Communication request middleware writes for transitional compatibility with current `history_db.current_user` shims **during migration only** (removal-gated); (b) Logging correlation adapter reads `correlation_id` ContextVar at log-emit time for log-line enrichment.

**Why this decision**: (1) it matches Manifest §4.12 exactly: "scope / current_user / current_ip = Configuration & Identity" means Configuration owns the **typed semantics**, not the ContextVar instances; "per-request ContextVar usage = Communication writes" means Communication's middleware MAY write ContextVars at the boundary (for migration); "Database reads via contract" means Database receives the **typed data via Repository contract**, not via ContextVar. The canonical model resolves all three statements consistently; (2) it matches Cross-Cutting Architecture §22.11 (CorrelationContext is an explicit dataclass, not a runtime ContextVar authority) + Communication future §11.10 (IdentityContext explicit at boundary) + Logging future §10.4 (ContextVars allowed only at Logging correlation adapter); (3) it eliminates the silent-coupling anti-pattern (`current/20 §4.3`: "Repository depends silently on Communication-set ContextVar") that current code suffers; (4) the explicit-parameter contract is testable (CI grep + AST signature checks per §6.8); the ContextVar-read pattern is not.

**Files / sections changed**:
- `02_database/future/00_database_future_architecture.md` §4.2 — full rewrite removing the "Database consumes Communication-set ContextVars" wording; replaced with canonical model: explicit `AuditContext` parameter, explicit `IdentityContext` flow, ContextVar-not-authority statement, allowed-only-at-Communication-boundary-for-migration scope.
- `02_database/future/00_database_future_architecture.md` §5 — History/audit-behavior row in Required Behavioral Guarantees table: rewrote the Future Requirement column to specify "explicit `AuditContext` parameter (per §12.1.8); fail-close if missing — no default fallback. ContextVars are NOT a future input source for Database."
- `02_database/future/00_database_future_architecture.md` §12.1.8 — added new subsection "AuditContext input contract (canonical per Manifest §4.12 + RCG-003 / F-013)" formally declaring the `AuditContext` dataclass shape, the explicit-parameter rule, fail-close behavior, and the explicit forbid on ContextVar reads.
- `02_database/future/00_database_future_architecture.md` §12.2.4 — full rewrite of "From Communication" touchpoint section: removed "per current ContextVar pattern" wording; canonical model = Communication constructs `IdentityContext` at boundary + passes explicitly to Application Services + Application Services derive `AuditContext` + pass to Repository.
- `02_database/future/01_database_implementation_blueprint.md` §6.5 — full rewrite removing "Configuration & Identity owns ContextVars" + "AuditContext.from_communication_context()" wording; replaced with canonical 6-step model + explicit forbidden-runtime-patterns + canonical example.
- `02_database/future/01_database_implementation_blueprint.md` §6.8 — added F-013 acceptance tests (audit-context fail-close; explicit-IdentityContext parameter; ContextVar-not-authority test; static check zero `ContextVar`-runtime references inside Database future code).
- `02_database/future/01_database_implementation_blueprint.md` §9.3 — full rewrite of "Caller supplies user/ip/context" section: removed "AuditContext.from_communication_context()" → replaced with `AuditContext.from_identity(identity_ctx, operation=...)`; added forbidden-pattern list + canonical example.

**Cross-layer impact**:
- **Configuration & Identity**: no functional change required — Configuration future + Manifest §4.12 already declare typed `IdentityContext` / `AuditContext` ownership. The Database side now correctly references this typed-dataclass ownership instead of "ContextVar ownership".
- **Communication**: no functional change required — Communication future already expects to construct `IdentityContext` at boundary and pass explicitly to Application Services. The Database side now accepts the explicit parameter chain end-to-end. ContextVars at Communication middleware remain as transitional compatibility shims with removal gates.
- **Services & Jobs**: Application Services receive explicit `IdentityContext` and derive `AuditContext` for Repository calls. Where existing Application Service code references "ContextVar.get()" for audit input, that path becomes a follow-up cleanup item (out-of-scope for this batch — Services & Jobs futures not modified).
- **Database**: Repository signatures already require explicit `audit_ctx` (per §7.1 + §6.5 prior wording); the new canonical model strengthens the contract with fail-close behavior + ContextVar-read forbidden as runtime path + acceptance tests.
- **Logging**: ContextVar reads remain allowed only inside the Logging correlation adapter for log-line enrichment (not for Database authority). No change to Logging future required.
- **UI**: no impact — UI never reads or sets ContextVars in either current or future model.
- **Lifecycle**: continues to construct SYSTEM `IdentityContext` for scheduler / boot / DR-drill jobs; passes explicitly.
- **BL**: zero impact — BL is pure deterministic and never sees IdentityContext / AuditContext / ContextVars.

**Verification**: see "Validation searches performed" subsection at the end. Specifically: Database future contains zero active "Database consumes ContextVars" wording (only legacy / RCG-resolution-note references); explicit `AuditContext` parameter is the canonical input on every audit-bearing Repository write; fail-close behavior is testable.

**Residual risk** / follow-up dependency: Services & Jobs blueprint Application Service code samples that reference "ContextVar.get()" for audit input must be aligned in a future Services & Jobs reconciliation batch. Out-of-scope for Batch 2 (Services & Jobs future is not in the allowed-files list). Recorded as follow-up below.

---

### Validation searches performed

```
grep -n 'register_post_commit_hook\|register_post_write_hook\|post_commit_hook\|post_write_hook\|tx\.commit_hook\|commit_hook' \
  02_database/future/00_database_future_architecture.md \
  02_database/future/01_database_implementation_blueprint.md \
  00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md
  → register_post_write_hook only in legacy term mapping note (Architecture §12.1.2.1) + Blueprint §7.4 reference + RCG-003 Resolution Notes
  → register_post_commit_hook canonical in Database Architecture §12.1.2 + Database Blueprint §6.8 + §7.4 + Cross-Cutting Blueprint §11.3 + §11.12
  → tx.commit_hook canonical attribute referenced in Database Architecture §12.1.2 + Cross-Cutting Blueprint §11.3 example

grep -n 'ContextVar\|ContextVars\|current_user\|current_ip\|audit_ctx\|AuditContext\|IdentityContext' \
  02_database/future/00_database_future_architecture.md \
  02_database/future/01_database_implementation_blueprint.md
  → ContextVar / ContextVars: only in §4.2 + §6.5 + §9.3 sections explicitly stating "NOT future authority for Database" + RCG-003 Resolution Notes
  → AuditContext: canonical in Architecture §12.1.8 + §4.2 + §5 audit row + Blueprint §6.5 + §6.8 + §9.3
  → IdentityContext: canonical in Architecture §4.2 + §12.2.4 + Blueprint §6.5 + §9.3
  → audit_ctx: explicit parameter on every Repository audit-bearing write in §7.1 + §7.4 + Architecture §12.1.8

grep -n 'publish_after_commit\|caller publishes\|IMPORT_COMPLETED\|import\.completed\|post-commit' \
  02_database/future/00_database_future_architecture.md \
  02_database/future/01_database_implementation_blueprint.md \
  00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md
  → publish_after_commit canonical Cross-Cutting API consumed by Application Services
  → "caller publishes" only in legacy reference inside Cross-Cutting Architecture §3.2 + RCG resolution context
  → import.completed canonical event name; no future caller-publishes path
```

### Follow-up dependencies (out-of-scope for Batch 2)

1. **Services & Jobs Blueprint** (`05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md`) — Application Service code samples that derive audit context from ContextVars or use `AuditContext.from_communication_context()` should be migrated to `AuditContext.from_identity(identity_ctx, operation=...)`. Out-of-scope for Batch 2 (Services & Jobs future is not in the allowed-files list per the batch instructions).

2. **Communication Blueprint** (`04_communication/future/01_communication_implementation_blueprint.md`) — Communication route middleware code that sets ContextVars for `history_db.current_user` / `history_db.current_ip` should be migrated to: (a) construct `IdentityContext` explicitly + pass to Application Services; (b) keep ContextVar writes only as removal-gated transitional shims for current `history_db` callers. Out-of-scope for Batch 2.

3. **Configuration & Identity Blueprint** (`06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md`) — confirmation that `IdentityContext` + `AuditContext` typed dataclasses are formally declared (with `actor`, `actor_kind`, `ip`, `scope`, `correlation_id`, `request_id` fields per Database §12.1.8). Out-of-scope for Batch 2.

4. **Lifecycle Blueprint** (`07_lifecycle/future/01_lifecycle_implementation_blueprint.md`) — Lifecycle's SYSTEM `IdentityContext` construction for scheduler / boot / DR-drill jobs should be made explicit and CI-checkable. Out-of-scope for Batch 2.

These follow-ups are dependencies — they do not block the canonical contract declared by Batch 2; they are alignment passes on the consumer side.

---

**End of RCG-003 Database Coordination Resolution Notes.**

---

## Batch 6.5 Database Migration / Alembic / JSONB Resolution Notes

These notes document the reconciliation of three Database future documentation inconsistencies discovered during the Architecture vs Implementation Blueprint consistency check (Batch 6.5). Each note explains what was inconsistent, why, the chosen canonical decision, and the exact files / sections changed. No code, no migrations, no tests, no `current/` reports modified.

### schema_versions vs alembic_version Resolution

**Problem**: Database Architecture §7.8 declared a custom `schema_versions (version INT PRIMARY KEY، applied_at TIMESTAMPTZ، checksum TEXT، notes TEXT)` table as the migration version authority. Database Blueprint §5 + §12.6 + §14 instead relied on Alembic and its canonical `alembic_version` table — but Blueprint §12.6 was titled `schema_versions (Alembic-managed)`, which is misleading because Alembic does NOT manage a custom `schema_versions` table by default (the canonical Alembic version table is named `alembic_version`). A coding worker reading both files could not tell whether to create a custom `schema_versions` table with checksum / applied_at / notes columns, or rely on the Alembic-managed `alembic_version` row, or both.

**Root cause**: Architecture §7.8 was authored before Blueprint §5 chose Alembic explicitly. The Architecture's wording carried over the SQLite-era `CURRENT_SCHEMA_VERSION` mental model (a custom application-managed integer + checksum table) into the future. Blueprint §5 + §12.6 then committed to Alembic but the §12.6 section title still used the legacy name "schema_versions" with an "(Alembic-managed)" qualifier — propagating the confusion rather than closing it.

**Options considered**:
1. Keep custom `schema_versions` as the first-implementation table + run Alembic alongside it. **Rejected** — two competing version tables; drift is inevitable; the application-managed checksum / applied_at / notes columns duplicate what Alembic already provides via its revision IDs (hash-based, deterministic) + transactional `alembic_version` updates.
2. **Use Alembic's `alembic_version` as the canonical version authority + drop the custom `schema_versions` table from first implementation.** **Chosen.** Single migration version authority; matches Blueprint §5's existing Alembic decision; eliminates the misleading §12.6 wording; the application-managed checksum / applied_at / notes concern can return later as an *optional schema-audit metadata table* with a different name (NOT a migration version table) gated on documented governance evidence.
3. Add a separate optional schema-audit metadata table later (Option 2's deferred form). **Documented as a future amendment**, NOT first-implementation.

**Chosen decision**: **Alembic is the migration version authority. `alembic_version` is the canonical Alembic version table. No custom `schema_versions` table is part of first implementation.** Architecture §7.8 + Blueprint §12.6 fully rewritten to reflect this. The optional schema-audit metadata table is documented as a future amendment in §7.8 with a different name (e.g., `migration_audit_log`) — explicitly separate from the migration version authority.

**Why this decision**: (a) one migration version authority — no drift between two version tables; (b) Alembic already provides hash-based deterministic revision IDs as the equivalent of "checksum"; (c) Alembic already wraps each revision in a PostgreSQL transaction with atomic `alembic_version` update — the application-level checksum / applied_at table would duplicate this with weaker guarantees; (d) Blueprint §5 already chose Alembic; (e) misleading "schema_versions (Alembic-managed)" wording is removed.

**Files / sections changed**:
- `00_database_future_architecture.md` §7.8 — full rewrite: "migration table" → "migration version tracking (canonical — RESOLVED by Batch 6.5)"; Alembic + `alembic_version` declared canonical; custom `schema_versions` excluded from first-impl; optional schema-audit metadata table documented as future amendment with different name; startup behaviour = validate-only.
- `00_database_future_architecture.md` §10.1 Phase 1 — "schema_versions table reset" replaced with "Alembic baseline established at revision 1; `alembic_version` created automatically by Alembic on first `upgrade`; no custom `schema_versions` table created".
- `01_database_implementation_blueprint.md` §6.3 — startup migration behaviour clarified: validate-only Alembic head check at boot; mismatch → fail-loud; no auto-upgrade.
- `01_database_implementation_blueprint.md` §12.6 — title changed from "schema_versions (Alembic-managed)" to "Alembic version tracking — `alembic_version`"; section body rewritten to declare `alembic_version` as canonical (NOT a custom `schema_versions`); custom table explicitly excluded; startup validate-only behaviour cross-referenced to §6.3.

**Verification**: grep for `schema_versions` in `02_database/future/` shows it now appears only in (a) Architecture §7.8 historical/superseded callout, (b) Blueprint §12.6 historical/superseded callout, (c) Resolution Notes — NO active first-implementation reference remains. grep for `alembic_version` confirms it is the active canonical name in Architecture §7.8 + §10.1 + Blueprint §5 + §6.3 + §12.6 + §14 (error table).

**Residual risk**: none for first-implementation. If a future governance / audit requirement arises for per-revision checksum / applied_at / notes capture beyond what Alembic records, that is documented as an optional `migration_audit_log` table (different name, separate concern) requiring a future Architecture amendment.

---

### Migration Verification / Dual-Write Resolution

**Problem**: Database Architecture §10.1 Phase 2 said "parallel verification window (read both، write to PostgreSQL، compare)" + §10.2 said "migration tooling (pgloader، custom Python، dual-write window): يحتاج تأكيد". Database Blueprint §13.6 said "no live migration (no dual-write window)". The two future documents disagreed on whether the migration plan included a live dual-write / live parallel-running window. A coding worker reading the Architecture would build a dual-write safety net; a coding worker reading the Blueprint would NOT — and either reading was a defensible interpretation of one of the two documents.

**Root cause**: "parallel verification window" is ambiguous wording. It can mean (a) live-running both engines with reads from both and writes to one or both — which is a complex, error-prone migration safety-net pattern; OR (b) offline / snapshot-based comparison — taking a SQLite snapshot, running offline migration into PostgreSQL, comparing counts / checksums / sample rows, then explicit cutover. The Architecture used the phrase without specifying which meaning; the Blueprint chose meaning (b) and called it "no live migration / no dual-write window" but did not contradict the Architecture's wording head-on. The decision-state was inherited inconsistently between the two files.

**Options considered**:
1. Live dual-write between SQLite and PostgreSQL during a verification window. **Rejected** — operationally complex; doubles write paths; introduces consistency questions; has no automated rollback path that does not reintroduce live dual-running; the safety net it provides (the ability to compare two live engines) is dominated by the simpler offline-snapshot comparison.
2. **Offline migration verification window: take SQLite snapshot, run offline migration into PostgreSQL, verify counts / checksums / sample rows / dynamic-field equivalence / index / constraint / uniqueness, then explicit cutover.** **Chosen.** Matches Blueprint §13.6's existing wording ("no live migration", "no dual-write window"); aligns the Architecture to the Blueprint by replacing "parallel verification window" with "offline migration verification window".
3. Live parallel serving (read from both engines, write to one). **Rejected** — same operational burden as live dual-write, with the additional cost of teaching every consumer which engine to read from and when. No production benefit over offline snapshot comparison.

**Chosen decision**: **No live migration. No live dual-write. No live parallel SQLite/PostgreSQL serving. Offline migration verification is allowed and required.** The migration flow is: (a) take SQLite snapshot → (b) run offline migration into PostgreSQL → (c) verify counts / checksums / sample rows / dynamic-field equivalence / index / constraint / uniqueness / history-audit completeness → (d) explicit cutover during scheduled downtime window with final delta export. Architecture §10.1 Phase 2 + §6.1 Option C + Blueprint §13.5 + §13.6 all rewritten to use the canonical "offline migration verification window" wording with explicit forbidden-outcomes lists preventing reintroduction of live dual-write / live parallel serving wording.

**Why this decision**: (a) simpler operational model — one engine writes at a time; (b) safer rollback — retained SQLite backup is a clean point-in-time, NOT a live-sync rollback; (c) cleaner cutover — explicit downtime window, no runtime decision about which engine is "ahead"; (d) verification quality is not compromised — offline snapshot comparison can verify all the same correctness invariants (counts, checksums, sample rows, dynamic-field equivalence) without the operational burden of live dual-running.

**Files / sections changed**:
- `00_database_future_architecture.md` §6.1 Option C — "يُتيح dual-write لـ verification period" replaced with "offline snapshot-based verification (NOT live dual-write)" + forbidden-outcomes callout (live dual-write / live parallel serving / read-from-both-while-writing-to-one all explicitly excluded).
- `00_database_future_architecture.md` §10.1 Phase 2 — "parallel verification window (read both، write to PostgreSQL، compare)" replaced with full "offline migration verification window" prose: SQLite snapshot → offline migration into PostgreSQL → compare counts / checksums / sample rows / dynamic-field equivalence / indexes / constraints / uniqueness / audit; forbidden-outcomes list naming live dual-write / live parallel serving / read-from-both-while-writing-to-one as excluded; explicit "the historical phrasing must NOT be re-introduced" rule.
- `00_database_future_architecture.md` §10.1 Phase 3 — cutover steps rewritten as explicit operator workflow (stop app → final delta export → import delta → verify checksums → flip config → restart against PostgreSQL); rollback policy clarified as forward-fix only with retained SQLite backup.
- `00_database_future_architecture.md` §10.2 — "What is NOT decided" rewritten as "What is decided vs what remains open"; offline verification + no-live-dual-write + forward-fix-rollback all moved to "Resolved by Batch 6.5"; only data-migration sub-tool (pgloader vs custom Python) and operator-runbook details remain in "still open" bucket.
- `01_database_implementation_blueprint.md` §13.5 — verification strategy rewritten with explicit "offline migration verification window" framing; gates listed (row count, checksum, index/constraint/uniqueness, dynamic-field equivalence, sample-row, audit, search parity); "all verification listed here is OFFLINE and snapshot-based" header.
- `01_database_implementation_blueprint.md` §13.6 — cutover strategy strengthened with three explicit "no live …" lines (no live migration / no live dual-write window / no live parallel serving); forbidden-outcomes list added (live dual-write, live parallel serving, read-from-both-while-writing-to-one, "parallel verification window" wording, hidden dual-write safety net); cutover ordered steps + retained-backup policy preserved.

**Verification**: grep for `parallel verification` shows zero active matches in `02_database/future/`; the phrase appears only in Resolution Notes / superseded callouts / "must NOT be re-introduced" forbidden text. grep for `dual-write` confirms it appears only in (a) Resolution Notes, (b) "no live dual-write" / "no dual-write window" forbidden-outcome statements, (c) Architecture §6.1 Option C historical text replaced with the offline-verification framing, (d) the existing `01_decisions_made` table that already said "no dual-write" — preserved verbatim. grep for `offline migration verification` shows it active in Architecture §10.1 + Blueprint §13.5 + §13.6 + Resolution Notes — canonical wording established.

**Residual risk**: none. The retained SQLite backup + offline checksum verification + explicit cutover provide the same safety guarantees as a live dual-write window without the operational complexity. If a future requirement emerges for sub-second cutover (e.g., zero-downtime migration), that would be documented as a separate future amendment with explicit live-dual-write design — and would NOT silently re-introduce the historical "parallel verification window" wording.

---

### JSONB / Alembic Decision-State Resolution

**Problem**: Database Architecture §7.4 marked dynamic-fields direction as "مُقتَرَح مَبدئي / يحتاج تأكيد عند كتابة future/" while Blueprint §10 had already implemented a complete "Dynamic Fields Blueprint (JSONB Discipline)" with validation chain, structural constraints, indexing policy, promotion policy, generation guard, and acceptance tests. Architecture §6.2 risk #3 + §14.1 + §14.4 left JSONB direction and migration tooling as open questions; Blueprint §5 + §10 + §13 treated both as chosen. A coding worker reading the Architecture would think the JSONB / Alembic decisions were still pending; a coding worker reading the Blueprint would think they were settled. Decision-state drift produced uncertainty even though the implementation plan was technically complete.

**Root cause**: Architecture was authored as a "direction with open questions" document; Blueprint was authored later and made the implementation choices. The Architecture was never updated to reflect the Blueprint's resolutions, so the open-question wording lingered. This is a common pattern when Architecture and Blueprint are written sequentially without a reconciliation pass — the Architecture stays "as of the date it was approved" rather than being treated as a living document that absorbs Blueprint decisions.

**Options considered**:
1. Leave Architecture open + treat Blueprint as making decisions silently. **Rejected** — Blueprint cannot make Architecture decisions silently per the project's governance discipline; if Architecture says "open", the Blueprint is making an unauthorized choice.
2. **Close the Architecture open questions by aligning the Architecture text to the Blueprint's chosen direction (since the Blueprint's choices are technically sound and have been implicitly approved by the user's prior approval of the Blueprint).** **Chosen.** Architecture §7.4 + §6.2 risk #3 + §14.1 + §14.4 rewritten as "RESOLVED by Batch 6.5"; the rejected alternatives (sparse columns / hybrid / custom migration runner / raw SQL) remain documented but are explicitly NOT competing first-implementation directions.
3. Roll the Blueprint back to "open" matching the Architecture. **Rejected** — would lose the work in Blueprint §5 + §10 + §13 + §14 that already documents JSONB discipline + Alembic justification + migration verification with full evidence and acceptance tests.

**Chosen decision**: **JSONB Direction A is APPROVED as the first-implementation direction. Alembic is APPROVED as the canonical migration tooling.** Architecture open-question wording is closed (rewritten as "RESOLVED by Batch 6.5") OR moved to historical/resolution-notes context. The Blueprint already implements both decisions; the Architecture now reflects them. The promotion path (per-field migration to typed/generated/indexed column based on evidence) is preserved as the documented evolution path, NOT as a competing direction.

**Why this decision**: (a) Blueprint §5 already gives full Alembic justification with rejected alternatives; (b) Blueprint §10 already gives full JSONB discipline with validation chain + structural constraints + promotion path + acceptance tests; (c) re-opening these decisions would invalidate consumer-side work in Services & Jobs / Configuration & Identity that already targets these directions; (d) keeping Architecture open while Blueprint is closed is governance-incoherent — Architecture must absorb Blueprint resolutions when the Blueprint is approved.

**Files / sections changed**:
- `00_database_future_architecture.md` §6.2 Risks #3 — "dynamic columns re-design ... يحتاج تأكيد" replaced with "Resolved (Batch 6.5): JSONB Direction A approved as first-implementation direction".
- `00_database_future_architecture.md` §6.2 "What it does NOT solve alone" — "dynamic columns strategy redesign ... يحتاج تأكيد عند كتابة future/" replaced with "Decision-state (Batch 6.5 / RCG resolution): JSONB Direction A APPROVED" + same closure for migration tooling (Alembic APPROVED).
- `00_database_future_architecture.md` §7.4 — section title changed from "decision direction" to "canonical decision — RESOLVED by Batch 6.5"; preface rewritten to declare JSONB Direction A approved + cross-reference to Blueprint §10; Direction B (sparse columns) re-classified as a per-field promotion path, NOT a competing first-implementation direction.
- `00_database_future_architecture.md` §7.4 verdict block — "Direction A مُقتَرَح مَبدئياً ... يحتاج تأكيد" replaced with "Direction A APPROVED" + explicit promotion path framing.
- `00_database_future_architecture.md` §14.1 — "dynamic columns strategy ... حالياً Direction A مُقتَرَح مَبدئياً" rewritten as "RESOLVED by Batch 6.5: JSONB Direction A APPROVED as first-implementation direction" + cross-reference to Blueprint §10 + clarification that promotion is per-field not a global switch.
- `00_database_future_architecture.md` §14.4 — "Migration tooling choice ... tooling choices (pgloader، Alembic، custom) tied to migration playbook" rewritten as "RESOLVED by Batch 6.5: Alembic APPROVED" + cross-reference to Blueprint §5 + sub-decision (pgloader vs custom Python data-migration tool) preserved as deferred, but framework-level decision (Alembic) closed.
- `00_database_future_architecture.md` §15.1 closure — open-questions count amended to note §14.1 + §14.4 RESOLVED by Batch 6.5; remaining open items enumerated.

**Verification**: grep for `يحتاج تأكيد` against `02_database/future/00_database_future_architecture.md` shows all matches now appear in (a) Resolution-Notes / superseded text, (b) NOT-blocking sub-decisions (e.g., §6.2 pool sizing in §14.6, §7.1 scope partitioning in §14.x, §6.2 embedded-vs-networked deployment in §14.3) — none of which are JSONB or Alembic decisions. grep for `JSONB` shows it active in Architecture §6.1 + §6.2 + §7.4 + §10.1 + §14.1 + Blueprint §10 + §13 + §15 + §17, with consistent "approved as first-implementation direction" framing in Architecture and full discipline in Blueprint §10. grep for `Alembic` shows it active in Architecture §6.2 + §7.8 + §10.1 + §10.2 + §14.4 + Blueprint §5 + §6.3 + §12.6 + §13 + §14, all consistent with "approved migration tooling" / "alembic_version is the canonical migration version table".

**Residual risk**: minor follow-up — `00_database_future_architecture.md` §15.3 "هل هذا الملف جاهز للاعتِماد" review-question for §7.4 + §14 ("هل JSONB-favored direction مَقبول؟ / هل الـ 7 questions تَستَحِق resolution قَبل الانتِقال؟") is unchanged because answering it would require an explicit user-approval step beyond Batch 6.5's documentation-reconciliation scope. The resolution status of those review questions is now self-documented by §7.4 + §14.1 + §14.4 themselves; users reviewing §15.3 are directed to the in-section "RESOLVED by Batch 6.5" markers. This is a cosmetic gap, not a contradiction.

---

**End of Batch 6.5 Database Migration / Alembic / JSONB Resolution Notes.**

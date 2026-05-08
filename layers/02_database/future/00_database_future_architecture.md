# 00 — Database Future Architecture

> **هذا الملف = future architecture للطبقة Database. ليس refactor plan، ليس migration playbook، ليس implementation spec.**
>
> القَرارات المُتَّخَذَة هنا مَبنية على evidence من `current/` — كل قَرار له مَرجِع.

---

## 1. الغَرَض

تَوصيف `Database/future` — ما تَملِكه الطبقة، ما لا تَملِكه، الـ contracts التي تُقَدِّمها، الـ technology decision، الـ data model direction، الـ transaction strategy، الـ migration approach، والـ acceptance criteria.

**هذا الملف يَلتَزِم بـ**:
- `IDEA.md` (الكود مَصدَر الحَقيقَة، لا rewrite من الصِفر بدون سَبَب).
- `00_INITIAL_LAYER_MAP.md` (Database = storage + retrieval، Closed by Default).
- `00_FUTURE_OWNERSHIP_MANIFEST.md` (single-owner rule، split = ownership ليس implementation).
- `00_FUTURE_ARCHITECTURE_RULES.md` (5 أَقسام إلزامية، dependency direction، forbidden direct calls).

**هذا الملف لا يَكتُب**:
- SQL مُفَصَّل أو schema migrations كامِلَة.
- implementation plan لـ migration tooling.
- قَرارات pattern معماري (Hexagonal/Onion/etc.).
- اختِيار framework للـ Repository (SQLAlchemy/asyncpg/psycopg/etc.).

---

## 2. Current Lessons

من قراءة `current/` (29 تَقريراً + ~9,500 سطر كود)، الدُروس التي تَشكِّل الـ Database future:

### 2.1 Pain points مُؤَكَّدَة بـ evidence
1. **`write_lock` global = forced serialization** (`24_weaknesses §2`، `29 §9.1`، `21 §2.2`). كل write يَنتَظِر، حتى على tables غير مُتَعارِضَة. import كَبير يُجَمِّد UI لو UI يَكتُب. shutdown drain ينتَظِر 30 ثانية.
2. **SQLite + WAL على SMB = أَداء قاسٍ + corruption risk** (`29 §9.2`، `21 §2.1`). 3 ملفات (db + wal + shm)، file lock contention، Stop-Process يُلَوِّث WAL، AV يَمنَع TRUNCATE. F-005 4-layer recovery + `wal_autocheckpoint=200` كُلّها mitigations لا حُلول.
3. **Engine يَستَهلِك Repository + Configuration** (`20 §2.1، §2.2`). `database._resolve_connection_timeout` → `settings_db.get_int`، `database.get_connection` → `app_config.get`. اعتِماد عَكسي مَحمي بـ F-001 re-entrancy guard.
4. **Domain يَستَهلِك Repository** (`logic.py:42` يَستَورِد `cases_db, settings_db`). يَمنَع testing logic بمَعزَل.
5. **UI → Repositories مُباشَرَة** (7+ ملفات `ui/redesign/*.py` + `ui/*.py`). يَجعَل client mode يَعتَمِد على `_RemoteModule` sys.modules monkey-patch.
6. **import_writer يَتَجاوَز cases_db.insert_case** (`20 §4.2`). duplicates validation. تَغييرات في cases_db قد تَفوت import.
7. **column_meta_db يُغَيِّر physical schema** (`ALTER TABLE cases ADD COLUMN`). `CURRENT_SCHEMA_VERSION` لا يَزيد. unique index + FTS triggers يَحتاجون rebuild.
8. **cases_db = fat repository** (2,404 سطر — CRUD + validation + computed fields + OCC + FTS retry + caching). مَسؤوليات مَخلوطَة.
9. **3 acquisition paths لـ write_lock = footgun** (`acquire`/`try_acquire`/legacy). 4 callers يَستَخدِمون legacy.
10. **Engine monolithic 3,760 سطر** يَخلِط 8 مَسؤوليات (connection lifecycle + threading + timeouts + schema + migrations + atomic DDL + FTS + crash recovery).

### 2.2 Strengths لا تَضيع
1. **`atomic_ddl_transaction` pattern** (يَحُلّ Python sqlite3 implicit COMMIT قَبل DDL).
2. **F-005 4-layer restore state machine** (validate → tmp → atomic commit → rollback in reverse).
3. **`check_recovery_needed` قَبل `initialize`** (يَكشِف "DB فارغ + backup فيه cases").
4. **Canonical lock chain** (`write_lock → cycle_lock → cache_lock → failure_lock → app_state._lock → database._lock`) + `_TrackedLock` debug enforcement.
5. **Settings cache + generation counter** (DB-02 — صِفر window للـ stale reads).
6. **`_safe_col` + whitelist + reserved-words check** (defense-in-depth ضِد SQL injection).
7. **history_db transactional mode** (DB-03 — audit row في نَفس tx مع business row، `case_id_snapshot` يَنجو من cascade).
8. **OCC via version field** (UPDATE يَفحَص + يَزيد، lost updates مُستَحيلَة).
9. **FTS retry pattern** (CF-01 — rollback → rebuild → retry once، centralized).
10. **70+ markers تَوثيق historical fixes inline** (audit trail قابِل للأركيولوجيا).

### 2.3 Operational target (per Layer Map + current evidence)
- **server/client multi-user** — مُؤَكَّد في `00_INITIAL_LAYER_MAP.md §1، §4` + 3-role schema (R4-13).
- **central data ownership** — server PC يَستَضيف DB، clients يَتَّصِلوا عبر RPC.
- **concurrent writers** — multiple clients يَكتُبون ضِد نَفس DB (محدود حالياً بـ write_lock).
- **audit-heavy + legal compliance** — `history_log` mandatory، رواية كاملَة لكل تَغيير.
- **dynamic schema** — column_meta-driven (per-scope independence).
- **search load** — substring match + Arabic + English + per-column filters.
- **backup/recovery الـ blast radius** — corruption يُسَبِّب user-visible data loss.

---

## 3. Future Responsibility (ما تَملِك Database)

من `00_INITIAL_LAYER_MAP.md §2`:
> "Database — تخزّن البيانات وتسترجعها."

### 3.1 ما تَملِك Database في future:

1. **Storage primitives**: insert / update / delete / query / batch operations عبر Repository contract.
2. **Transaction integrity**: BEGIN / COMMIT / ROLLBACK + atomicity guarantees + isolation level enforcement.
3. **Schema governance**: managed schema versioning + migrations + DDL atomicity.
4. **Concurrency primitives owned by Database**: connection pool + transaction isolation + lock semantics للـ DB-level operations.
5. **Soft delete + tombstone semantics**: `deleted_at` invariant + invisibility في user-facing reads + uniqueness exclusion + search exclusion.
6. **Audit storage**: `history_log` row writes (atomic with business operation) + `case_id_snapshot` survival across hard delete.
7. **OCC version field storage + check-and-increment** على every UPDATE.
8. **Crash recovery**: detection (`check_recovery_needed`) + atomic restore (4-layer state machine) + integrity verification.
9. **Backup verification**: pre-migration backup mandatory + post-restore validation.
10. **Per-scope storage isolation**: data partitioning مَفرضوض على storage level.
11. **Generation counter exposure** للـ stale-detection patterns (caches outside Database can detect drift).

### 3.2 Database يَملِك الـ contract، ليس كل callsite

Database يَملِك:
- **متى** يَجِب أن تَكون العَمَلية atomic (transaction boundaries).
- **كيف** تَنجو tombstones من purge (semantics).
- **ماذا** يَحدُث على failure (rollback + recovery).

Database **لا يَلزَم** أن يَكتُب كل SQL. Application Services / Commands قَد تَستَهلِك Repository contracts، Repository implementation يُحَوِّلها إلى SQL.

---

## 4. Out of Scope (ما لا تَفعَل Database)

### 4.1 Database لا تَملِك (مُؤَكَّد من Manifest + current evidence):

- ❌ **Business Logic** (validation rules، deadline classification، threshold comparison، duplicate detection rules) — مَملوك Business Logic. cases_db في current يَحوي `_validate_case_fields` + `_normalize_deadline_fields` + `_build_enriched_cases` — هذه **تَنتَقِل خارج Database في future**.
- ❌ **UI rendering** أو user-facing decisions.
- ❌ **Communication transport** (HTTP/RPC) — Database لا تَعرِف أن client/server على PCs مُختَلِفَة.
- ❌ **File system operations** (per-case folders، attachment storage) — مَملوكة Services & Jobs / File Service. Database قد تَخزِّن **metadata** عن الملفات (path references)، لكن operations نَفسها خارج.
- ❌ **Settings meaning** (key namespace + DEFAULTS + range constraints) — مَملوك Configuration & Identity (Manifest §4.5). Database يَملِك **storage adapter** فقط.
- ❌ **Audit/forensics semantics** + `audit_log.failure` event **contract** (schema، threshold meaning، subscriber action، DB_HEALTH_DEGRADED escalation، tray balloon) — مَملوكة Logging & Diagnostics (Manifest §4.1). Database يَملِك storage + threshold mechanism + publication only. Database publishes the canonical `audit_log.failure` event via injected `EventPublisher` when the BUG-06 atomic-latch counter trips؛ Logging owns the event contract and subscribes. Legacy macro `AUDIT_LOG_FAILURE` is current-code wording only — canonical future event name is the lowercase `audit_log.failure` per Cross-Cutting §6.1.
- ❌ **Import orchestration** (read → validate → write pipeline) — مَملوكة Services & Jobs (Manifest §4.17). Database يَملِك transaction/storage contracts فقط.
- ❌ **Notification dispatch decisions** — مَملوكة Business Logic + Services & Jobs. Database يَملِك `mark_notified_batch` storage فقط.
- ❌ **Path safety primitives** — Shared Foundation / File Safety (Manifest §4.6).
- ❌ **Engine consuming Configuration** (current anti-pattern `database → app_config` direct).
- ❌ **Engine consuming Repository** (current anti-pattern `database → settings_db`).
- ❌ **Schema mutation from outside Database** (current anti-pattern `column_meta_db.add_column → ALTER TABLE`).

### 4.2 Cross-layer touchpoints — Database يَستَهلِك أو يَتَلامَس مع، ولا يَملِك:

> **RCG-003 / F-013 reconciliation**: this section is rewritten to remove the previous wording that implied Database future reads ContextVars set by Communication. Database future does **NOT** read ContextVars as authority for any audit / scope / actor / IP value. The canonical input is the **explicit `AuditContext` parameter** on Repository writes (per §12.1.8); ContextVars are migration-only / Logging-correlation-only at boundaries owned by Communication and Logging, never read by Database.

- **`AuditContext`** (typed dataclass owned by Configuration & Identity per Manifest §4.12 — `actor`, `actor_kind`, `ip`, `scope`, `correlation_id`, `request_id`) is passed **explicitly** as a Repository write parameter (per §12.1.8). Database receives the values as data, fail-closes if missing for audit-bearing writes, and stores the snapshot in `history_log`. Database does NOT read or import any ContextVar.
- **`IdentityContext`** (typed dataclass owned by Configuration & Identity) is constructed by Communication at request boundary (or by Lifecycle for SYSTEM jobs); flows explicitly into Application Services; Application Services derive `AuditContext` from `IdentityContext` and pass it to Repository.
- **Configuration values** (timeouts, paths, WAL settings, pool sizing, retention) **تُحقَن** على initialize via `DatabaseConfig` explicit parameter. Database لا يَستورِد Configuration runtime.
- **Events** (`db.health_degraded`, `db.health_restored`, `audit_log.failure`, `change_log.invariant_violation`, `change_log.delivery_failed`, `change_log.persistence_failed`, `audit.write_failed`, `audit.write_succeeded`, `audit.cleanup_skipped`, `audit.cleanup_completed`) **تُنشَر** عبر Cross-Cutting Eventing primitive (per Manifest §4.11 + Cross-Cutting Architecture §6.1 + §6.6). Database publishes via injected `EventPublisher`; Logging consumes via injected `EventSubscriber`. Database does NOT call `event_bus.publish(...)` directly. Committed-state audit/health events fire via `publish_after_commit(...)` using the canonical `register_post_commit_hook(callback)` of §12.1.2.

---

## 5. Required Behavioral Guarantees

> **كل entry**: current behavior → future requirement → owner / consumer.
> **القاعِدَة**: السُلوك يَنتَقِل، التَنفيذ مَفتوح. لا entry يَفرِض implementation حالي.

| Guarantee | Current Behavior | Future Requirement | Owner / Consumer |
|-----------|------------------|---------------------|-------------------|
| **Soft delete + Undo window** | `deleted_at IS NOT NULL` tombstone + 30-day retention purge (`29 §1.1`، `5.5`). | الحَذف قابِل للرَجعَة داخل window مُحَدَّد. tombstones مَرئية للـ audit، غير-مَرئية للـ standard reads. retention configurable. | Database (storage). Consumers: Business Logic (decision) + UI (display + Undo flow). |
| **Tombstone-aware reads / writes / search** | كل query user-facing يَحقِن `deleted_at IS NULL` (line 22، 25، `29 §1.2`). partial unique index `WHERE deleted_at IS NULL` (`29 §1.3`). FTS AU trigger conditional `WHERE new.deleted_at IS NULL` (`29 §1.4`). | tombstones invisible في كل user-facing reads. uniqueness re-allowable بَعد soft-delete. search لا يُرجِع tombstones. | Database (storage + index policy). Consumers: كل readers. |
| **Audit survives hard delete** | `history_log.case_id_snapshot` denormalised، **never NULLed على FK cascade** (`29 §1.5`). | audit row قابِل للاستِرجاع بـ case_id حَتى بَعد purge النِهائي للـ case. | Database (storage). Consumer: Logging & Diagnostics (forensics semantics). |
| **Atomic import** | `import_writer` يَستَخدِم single BEGIN IMMEDIATE wrapping all batches (CR-01، `29 §1.8`). | لا partial write. all-or-nothing per import session. | Database (transaction contract). Consumer: Services & Jobs (orchestration). |
| **Pre-import safety net** | Mandatory backup قَبل any import (F-38). primary BACKUPS_DIR + %TEMP% fallback (`29 §3.4`). | Backup أو snapshot أو rollback mechanism مَكافِئ قَبل any high-stakes import. failure → abort قَبل any write. | Owner: Services & Jobs (Manifest §4.17). Consumer: Database (provides backup primitive). |
| **Transaction boundaries** | `atomic_ddl_transaction` (DDL) + BEGIN IMMEDIATE (writes) + read-only PRAGMA queries (reads). isolation_level controlled (`29 §6.1`). | every write yet operation runs inside explicit transaction with documented isolation. لا "implicit commit" للـ DDL. لا cross-transaction visibility. | Database (transaction primitive). Consumers: كل writers. |
| **OCC / no silent overwrite** | `version` field — كل UPDATE يَفحَص + يَزيد. lost updates مُستَحيلَة (`29 §1.7`، `23 §5.2`). | كل UPDATE على row قابِل للتَغيير من multiple actors يَفحَص version pre-write + raises على mismatch. UI يَحمل version مع row، يُمَرِّرها. | Database (storage + check). Consumer: Application Services / UI. |
| **Scope isolation (per-workspace)** | column_meta rows مُسْتَقِلَّة per scope. essential role assignments per scope. delete column في scope-A لا يُؤَثِّر على scope-B. physical column مُشتَرَكَة، logical separation كامِلَة (`29 §4.1`، `26`). | per-scope independence. queries with `scope='*'` + scope-specific column filters → fail-closed (`29 §4.2`). | Database (storage + index policy). Consumer: Business Logic + UI. |
| **Dynamic columns / metadata mapping** | `column_meta` table = single source of truth. `add_column` يَفعَل ALTER TABLE + rebuild indexes + FTS triggers (`29 §9.4`، `21 §2.3`). | user-defined fields قابِلَة للإضافَة + إِزالَة بدون downtime + بدون schema_version bump. metadata authoritative، not physical schema. | **يحتاج تأكيد عند كتابة future/** — direction في §7.4. Owner مُقتَرَح: Database (storage primitive) + Configuration (schema/defaults/meaning للأَدوار). |
| **Generation guard / metadata snapshot** | `(mapping, generation)` يُلتَقَط atomically تحت `_cache_lock` واحد. import_writer يَتَحَقَّق pre-write. mismatch = abort loud (F-017، `29 §2.5`). | atomic snapshot للـ metadata قابِل للتَحَقُّق pre-write. لا silent stale write. | Database (generation counter exposure) + Services & Jobs (snapshot consumer). |
| **Status / reference integrity** | FK constraints على `cases.status_id → status_meta.id`. status name validation (`29 §5.2`، length cap 100، NULL bytes rejected، Arabic/English/digits/hyphens). case-insensitive matching (`COLLATE NOCASE`). | referential integrity مَفروضَة على storage level. status name validation رَبَّت في contract. | Database (FK + storage constraints). Consumer: Application Services. |
| **Search behavior** | FTS5 + trigram tokenizer + LIKE fallback لو FTS غير-مُتاح (`23 §8`). substring match + Arabic + English. tombstone-aware. | substring search + multi-language (Arabic + English) + tombstone-aware + per-column filters. **اختيار technology للـ search مُحَدَّد في §9**. | Database (search storage + index). Consumer: UI (filter UI). |
| **Backup / recovery expectations** | F-005 4-layer atomic restore (validate → tmp → atomic commit → rollback). pre-migration backup mandatory. recovery dialog لو DB فارغ + backup موجود (`29 §3`). | exit state = entry state على failure. exit state = validated backup على success. no external connections during execution. recovery detection قَبل initialize. | Database (recovery mechanism). Consumer: Lifecycle (boot orchestration triggers). |
| **Migration safety** | forward-only، linear، defensive try/except per block. R6-11 ordering check. atomic_ddl_transaction. pre-migration backup (`23 §4`). | migration runs atomically per block. failure rolls back to pre-migration state. version advances atomically with DDL. | Database (migration contract). |
| **Cleanup / purge safety** | `purge_old_deletions` BEGIN IMMEDIATE wraps SELECT + DELETE + re-assert. negative retention rejected. DB-10 scope filter optional (`29 §5.5`). | purge atomic per scope batch. negative retention rejected. tombstone-aware boundaries. | Database (storage operation). Consumer: Services & Jobs (cleanup scheduler). |
| **Notification mark-notified correctness** | `mark_notified_batch`: rowcount mismatch لأي chunk → rollback whole batch. F-011 invariant. SCH-01 idempotent guard (`29 §1.8`، `5.4`). | all-or-nothing semantics للـ batch mark. idempotent on retry. tombstone-excluded. | Database (storage + atomicity). Consumer: Services & Jobs (notification cycle). |
| **History / audit behavior** | DB-03 transactional mode: audit row في same tx as business operation. failure في audit = rollback whole. ContextVars propagate user/ip. لا silent skip (`29 §1.6`). | audit row commits atomically with business operation. audit failure = whole rollback. user/ip/scope/actor required as **explicit `AuditContext` parameter** (per §12.1.8); fail-close if missing — no default fallback. ContextVars are NOT a future input source for Database. | Database (storage + atomicity + AuditContext-as-data + threshold-mechanism BUG-06 atomic-latch + canonical `audit_log.failure` event publication via injected `EventPublisher`). Consumer: Logging & Diagnostics (owns event **contract** + forensics semantics + alert subscriber + DB_HEALTH_DEGRADED escalation per Manifest §4.1 + Cross-Cutting Architecture §6.1 + §6.6). |

---

## 6. Technology Decision

### 6.1 Comparison

#### Option A — **SQLite optimized**

**Pros (مَبني على evidence)**:
- Continuity مع current — لا migration cost أَوَّلي.
- known patterns (atomic_ddl_transaction, F-005 recovery) تَنتَقِل بدون إعادَة-تَأهيل.
- single-file deployment + zero-config.
- 50+ test files مُسْتَقِرَّة (`29 §13.1`).

**Cons (مَبني على evidence)**:
- **single-writer model = forced serialization** غَير قابِل للحَل. write_lock في current ليس workaround قابِل للإِلغاء — هو **مَفروض من SQLite engine**. لو نَبقى على SQLite، write_lock يَبقى bottleneck.
- **WAL على SMB قاسٍ** — مُؤَكَّد في `29 §9.2`، `21 §2.1`. الـ mitigations الحالية (autocheckpoint=200, F-005) كُلّها workarounds. الـ root cause لا يُحَل بدون نَقل DB من SMB share.
- **dynamic columns ALTER TABLE على large table = lock ثقيل** (`21 §2.3`).
- **client mode يَتَطَلَّب RPC server proxy** (current = `_RemoteModule` sys.modules monkey-patch). لا way لـ SQLite يُقَدِّم client/server natively.
- **FTS5 trigram availability platform-dependent** (current يَحتاج fallback to LIKE).

**يَحُلّ**: continuity مع current implementation.
**لا يَحُلّ**: write concurrency، SMB safety، dynamic schema scaling، client/server natively.

---

#### Option B — **PostgreSQL**

**Pros (مَبني على evidence)**:
- **MVCC = concurrent writers بدون global write_lock**. يَحُل `29 §9.1` + `24 §2` + `21 §2.2` كاملاً. write_lock في current = workaround لـ SQLite single-writer — PostgreSQL يَجعَله غير-ضَروري بدون فُقدان atomicity (transactions handle that).
- **Native client/server** — يَحُل `_RemoteModule` sys.modules monkey-patch (`21 §2.4`). لا "proxy install timing" issue. clients يَتَّصِلوا عبر `psycopg2`/`asyncpg` بدون runtime mutation.
- **Server-side storage** — يَحُل SMB-on-SQLite (`29 §9.2`). DB لا تَعيش على SMB share — تَعيش على server-local disk، clients يَتَّصِلوا عبر network protocol مُحَدَّد.
- **JSONB native** — يَفتَح بَديل للـ ALTER TABLE per dynamic column. user-defined fields يُمكِن تَخزينها في JSONB column مَع GIN index، بدون schema migration per add (يحل `21 §2.3`).
- **Native FTS** (`pg_trgm` + GIN) — لا platform-dependent fallback (`23 §8.1`). substring search + multi-language مَدعومَين.
- **Streaming replication + PITR** — backup/recovery أَكثر robust من file copy. F-005 4-layer state machine يَنتَقِل كـ guarantee، الـ implementation يَستَخدِم native PostgreSQL backup tools.
- **Audit table partitioning native** — `history_log` يَنمو بسُرعَة، PostgreSQL declarative partitioning يَدعَم retention + cleanup بدون application-level loops.
- **Schema migration tooling mature** (Alembic إذا اختير ORM، أَو native `pg_dump --schema-only` للـ diff). لا خَيار implementation محسوم لكن الـ ecosystem أَنضَج.

**Cons (مَبني على evidence)**:
- **Migration cost حَقيقي** — 24 schema versions + 70+ markers + 50+ tests + 9,500 سطر. لا "drop-in replacement" حتى لو SQL syntax مُتَوافِق.
- **Operational complexity أَكثر** — server runtime، connection pooling، vacuum tuning، replication setup. Windows desktop app مع PostgreSQL embedded يَتَطَلَّب deployment story.
- **dynamic columns strategy يَحتاج re-design** — JSONB ≠ ALTER TABLE. column_meta paradigm يَحتاج تَكييف.
- **FTS5 → pg_trgm transition** — semantics مُختَلِفَة قَليلاً (trigram-based vs SQLite trigram tokenizer). search behavior يَجِب اختِبارها.

**يَحُلّ**: write concurrency، SMB safety، client/server natively، dynamic columns scaling، FTS platform-independence، backup robustness.
**لا يَحُلّ وَحده**: anti-patterns على application level (fat repository، logic→cases_db، UI→Repo). هذه تَحتاج contract-based redesign بَغَضّ النَظَر عن DB engine.

---

#### Option C — **Hybrid transitional**

**Pros**:
- Migration tested على staging ضِد production-like data.
- Rollback to SQLite ممكن لو PostgreSQL يَكشِف issue.
- يُتيح **offline snapshot-based verification** قَبل cutover (compare counts / checksums / sample rows from SQLite snapshot vs post-import PostgreSQL — per Batch 6.5 / §10 canonical wording). **Forbidden under future**: live dual-write between SQLite and PostgreSQL، live parallel serving من both engines، أَو reading-from-both-while-writing-to-one. Verification = offline / snapshot / pre-cutover only.

**Cons (مَبني على evidence)**:
- **dual-maintenance burden** — كل schema change يَجِب يُكتَب مَرَّتَين. كل test يَجِب يُجرى على engines مُختَلِفَة. زيادَة complexity على team صَغير.
- **dual-engine reasoning** — locking semantics + transaction isolation + FTS behavior كُلّها مُختَلِفَة. developer cognitive load عالي.
- **لا يَحُل أيّ root cause** — كِلا الـ engines يَعمَلان معاً مَع مَجموع pain points المُجَمَّعَة.
- **transition period طَويل بدون benefit واضِح** — لو الـ target = PostgreSQL، الـ Hybrid يُؤَخِّر الـ benefit.

**متى يُستَحَقّ Hybrid؟** فقط لو الـ team يَعمَل في multiple deployment scenarios (one-user desktop vs multi-user server). لا evidence في `current/` يَدعَم هذا — `00_INITIAL_LAYER_MAP.md` يَذكُر 3 modes (standalone/server/client) لكن single deployment per machine.

**يَحُلّ**: rollback safety أثناء migration.
**لا يَحُلّ**: أيّ root cause بدون commitment لـ PostgreSQL في النِهايَة.

---

### 6.2 Recommended Decision

**Recommended: PostgreSQL.**

#### Reasons (each tied to current/ evidence):

1. **MVCC يُلغي الحاجَة إلى الـ `write_lock` الـ global الحالي كآلية serialization عامَّة**. Current `write_lock` documented في `29 §9.1` + `24 §2` كـ trade-off "correctness vs throughput" مَفروض من SQLite single-writer. Manifest §9.1 explicitly mentions PostgreSQL as alternative. PostgreSQL preserves atomicity guarantee (via transactions) بدون global process-wide lock. Atomic import + audit-with-operation + OCC تَنتَقِل عبر transaction semantics. **مَلاحظَة مُهِمَّة**: PostgreSQL لا يُلغي **كل** locking — operation-specific locks (row locks، advisory locks للـ migration / metadata generation guard، transaction isolation، retry-on-serialization-failure) قَد تَبقى مَطلوبَة عند الحاجَة لـ correctness. ما يَنتَهي = الـ **global single write_lock** كـ default serialization mechanism.

2. **Server-side DB deployment removes the SQLite-as-shared-file constraint that motivated `_RemoteModule`**. Current `21 §2.4` documents: "proxy install timing fragile + watchdog every 30s + fatal dialog if proxy vanishes". PostgreSQL supports a real server-side database deployment via standard driver — لا "DB-on-shared-file" pattern. **مَلاحظَة مُهِمَّة**: إِزالَة `_RemoteModule` فعلياً تَأتي من اعتِماد client/server boundary حَقيقي عبر **Communication / Application Services** (الطبقات المُعتَمَدَة من Manifest)، **ليست** من السَماح للـ desktop UI clients بالاتِّصال المُباشِر بـ PostgreSQL. Database access في future يَعيش خَلف Communication/Application Service contracts (per Architecture Rules §3 forbidden direct calls). PostgreSQL يُلغي الـ root cause الـ engine-side؛ الـ boundary clean يَأتي من contract redesign. Manifest §6 + Architecture Rules §7 forbids `sys.modules monkey-patching` كـ anti-pattern.

3. **Server-local storage eliminates SMB-on-SQLite operational risk**. Current `29 §9.2` + `21 §2.1` document: "WAL على SMB قاسٍ + file lock contention + Stop-Process يُلَوِّث WAL". F-005 4-layer recovery است مrepository ~400 سطر state machine للـ WAL corruption mitigation. PostgreSQL على server-local disk eliminates the file-on-SMB-share class of failures. F-005 invariant (4-layer atomicity) يَنتَقِل، الـ implementation يَستَخدِم native tools (pg_basebackup + WAL archiving + PITR).

#### What it solves:

- write concurrency (MVCC).
- SMB safety (server-local DB).
- client/server natively (no monkey-patch).
- dynamic columns scaling (JSONB option).
- FTS platform-independence (native pg_trgm).
- audit table growth (declarative partitioning).
- backup/recovery robustness (streaming replication + PITR).

#### What it does NOT solve alone:

- **Application-level anti-patterns** (fat repository، logic→cases_db، UI→Repo، import_writer bypass) — هذه contract-based design issues. تَحتاج redesign على Application Services / Repository contracts بَغَضّ النَظَر عن DB engine. مُعالَجَة في §11.
- **Dynamic columns strategy redesign** — JSONB يَفتَح bdb بَديل. **Decision-state (Batch 6.5 / RCG resolution)**: **JSONB Direction A APPROVED** as the first-implementation direction (per §7.4 + Blueprint §10 — "JSONB Discipline"). column_meta semantics preserved + per-field validation chain explicit + structural CHECK constraints + generated-column promotion path documented. The earlier "JSONB-only vs sparse columns vs hybrid يَحتاج تأكيد" wording is **closed** by Batch 6.5; sparse-columns / hybrid alternatives remain available only as evidence-driven future amendments (e.g., promotion of a heavily-filtered field to a typed/generated column), NOT as competing first-implementation directions.
- **FTS semantics tuning** — pg_trgm trigram-based قَريب من SQLite FTS5 trigram tokenizer لكن **الـ ranking قد يَختَلِف**. Acceptance criteria في §13.
- **Migration tooling choice** — **Decision-state (Batch 6.5)**: **Alembic APPROVED** as the canonical migration tooling for first implementation (per Blueprint §5). The earlier "Alembic vs native vs custom — تُحسَم عند migration planning" wording is **closed** by Batch 6.5. The data-migration sub-tool (pgloader vs custom Python) remains an implementation detail of the migration playbook (§10.2 / §14.4), but the version-tracking authority and DDL migration framework are decided.

#### Risks:

1. **Migration cost**: 24 schema versions + 70+ markers + 50+ tests. mitigation في §10.
2. **Operational learning curve**: connection pooling، vacuum، replication. mitigation: explicit ops documentation + smoke tests (§13).
3. **dynamic columns re-design**: column_meta paradigm needs adaptation. **Resolved (Batch 6.5)**: JSONB Direction A approved as first-implementation direction — direction في §7.4 + Blueprint §10 (JSONB Discipline). column_meta semantics preserved (metadata table holds field meaning + validation rules; physical storage = `cases.user_fields JSONB`). The earlier "الشَكل النِهائي مَفتوح" wording is closed.
4. **embedded vs networked deployment**: لو future deployment model يَتَطَلَّب "single-binary desktop app"، PostgreSQL embedded variants (e.g. PostgreSQL portable) يَجِب تَقييمها. **يحتاج تأكيد**.

#### Acceptance conditions:

- §13 acceptance criteria كاملَة مَحفوظَة.
- §10 migration strategy مُعتَمَدَة.
- §7.4 dynamic columns direction مَحسومَة قَبل أَوَّل migration.
- §9 search strategy مُحَدَّدَة قَبل cutover.

---

## 7. Data Model Strategy

> **Direction، ليس schema كامِلَ.**

### 7.1 cases (core business entity)

- **typed columns** للحُقول الـ stable (id، scope، status_id، deadline، created_at، updated_at، deleted_at، version، notified_today، last_notification_date).
- **dynamic user-defined fields** — direction في §7.4.
- **soft delete via `deleted_at TIMESTAMPTZ`** (PostgreSQL native timezone-aware). tombstones مَرئية للـ audit، invisible في user-facing queries.
- **OCC version field** — `version BIGINT NOT NULL DEFAULT 1`، increments على كل UPDATE.
- **scope partitioning option** — لو evidence يَكشِف high contention بين scopes (workspaces)، PostgreSQL declarative partitioning by scope ممكن. **يحتاج تأكيد** بناءً على load profile.

### 7.2 statuses (status_meta)

- typed table، لا dynamic schema. status name + color + sort_order + scope.
- FK from cases.status_id.
- validation (length cap، character set) **مَنقولَة إلى Business Logic** — Database يَفرِض length + NOT NULL، Business Logic يَفرِض allowed chars.

### 7.3 settings storage boundary (per Manifest §4.5)

- **Configuration & Identity يَملِك schema + DEFAULTS + meaning**.
- **Database يَملِك storage adapter** — table `app_settings` مع `(key, value, generation)` columns.
- generation counter في DB (auto-increment على write) — exposed عبر contract لـ stale-detection consumers.
- **post-write hook** — Database يَستَدعي injection function (registered by caller) post-commit، قَبل return. يَسد window للـ stale cache reads.

### 7.4 column metadata + dynamic fields (canonical decision — RESOLVED by Batch 6.5)

> **Decision-state**: **JSONB Direction A APPROVED** as the canonical first-implementation direction. The earlier "مُقتَرَح مَبدئي / يحتاج تأكيد عند كتابة future/" wording is **closed** by Batch 6.5 — the Blueprint already implements this direction in §10 ("Dynamic Fields Blueprint — JSONB Discipline"). column_meta semantics preserved as metadata table; physical storage = `cases.user_fields JSONB`; validation chain + structural constraints + promotion path documented in §10. Direction B (sparse typed columns) remains available only as a per-field evidence-driven amendment (e.g., promotion of a heavily-filtered field to a typed/generated column per §10.7), NOT as a competing first-implementation direction.

#### Direction A (recommended): JSONB column for user-defined fields
- `cases.user_fields JSONB DEFAULT '{}'`.
- `column_meta` table يَحوي **معنى** الحُقول (display name، type، scope، sort order)، لا physical column references.
- GIN index على jsonb_path_ops لـ search على user fields.
- **مَزايا**: لا ALTER TABLE per add/remove. user-defined fields scale بحُرية. schema_version stable.
- **عُيوب**: type enforcement يَعيش خارج الـ DB engine (JSONB لا يَفرِض types قَوياً بمَفرده). queries على user fields أَبطأ من typed columns لو لا index.

> **JSONB ≠ untyped chaos** (تَوضيح حَرج لمَنع مَنحدر comment-only contracts).
>
> **type enforcement responsibility**:
> - **Business Logic** يَملِك validation rules (allowed types، ranges، formats، required vs optional).
> - **Configuration / column_meta metadata** يَملِك schema definition (per-field type + constraints declared).
> - **Database** يُقَدِّم structural constraints حَيث ممكن:
>   - CHECK constraints على JSONB structure (مثلاً `CHECK (jsonb_typeof(user_fields) = 'object')`).
>   - generated columns لـ critical frequently-filtered fields (`GENERATED ALWAYS AS ((user_fields->>'app_no')) STORED` + index).
>   - partial indexes على specific keys.
>   - **promotion path**: لو evidence يَكشِف أن field مَرشَّح للـ heavy filtering / sort / FK، يُرَقَّى إلى **typed/generated/indexed column** بدون تَرك JSONB.
> - **tests** يَحفظون validation invariants (لا comment-only enforcement).
>
> الـ JSONB direction = "لا ALTER TABLE per user field"، **ليست** "any-shape data accepted". الـ discipline = metadata-driven validation + Database structural constraints + generated columns عند الحاجة.

#### Direction B: Sparse typed columns (current pattern adapted)
- `column_meta` يَحوي physical column references.
- ALTER TABLE per add/remove — لكن PostgreSQL يَدعَم ADD COLUMN بدون lock على modern versions.
- **مَزايا**: type enforcement على DB level. queries faster على typed columns.
- **عُيوب**: schema mutation outside formal migrations يَبقى anti-pattern (Manifest §6). ALTER TABLE على large table يَحتاج care.

**القَرار (canonical — RESOLVED by Batch 6.5)**: **Direction A APPROVED** as first-implementation direction بناءً على:
- يَحُل anti-pattern "Repository يُغَيِّر physical schema" (Manifest §6 + `20 §3.5`).
- migration version (`alembic_version`) stable — formal Alembic revisions تَبقى للـ structural changes فقط.
- per-scope independence مَحفوظَة (column_meta scope-aware).

**Promotion path** (NOT a fallback to Direction B): per §7.4 blockquote + Blueprint §10.7, an individual field showing evidence of heavy filtering / sort / FK pressure may be **promoted** to a typed/generated/indexed column without abandoning JSONB for the rest. This promotion is per-field and per-Alembic-revision; it is NOT a switch back to Direction B as the global model.

### 7.5 audit / history

- `history_log` table مع typed columns (case_id، case_id_snapshot، changed_by، field_name، old_value، new_value، change_type، changed_at، ip_address).
- **declarative partitioning by changed_at month** — يَدعَم retention + cleanup بدون application-level DELETE loops.
- `case_id_snapshot` denormalised — لا FK، يَنجو من cascade.
- **storage + threshold-mechanism (BUG-06 atomic latch) + canonical `audit_log.failure` event publication via injected EventPublisher = Database**. **Event contract + audit/forensics semantics + alert subscriber action = Logging & Diagnostics** (Manifest §4.1 + Cross-Cutting §6.1). Legacy macro `AUDIT_LOG_FAILURE` is current-code wording only.

### 7.6 search indexes

- `pg_trgm` extension + GIN index على searchable fields.
- per-scope partial indexes إن لَزِم (`WHERE scope = 'X' AND deleted_at IS NULL`).
- **tombstone-aware via partial index** (مُعادِل لـ FTS AU trigger conditional في current).

### 7.7 attachments (only as DB metadata)

- Database يَخزِّن **path references** (text columns) أو UUIDs.
- file system operations مَملوكة Services & Jobs (file_manager).
- لا BLOB storage في Database (current pattern preserved).

### 7.8 migration version tracking (canonical — RESOLVED by Batch 6.5)

> **Decision-state**: **Alembic is the migration version authority** + **`alembic_version` is the canonical Alembic-managed version table**. Custom `schema_versions (version INT PRIMARY KEY، applied_at TIMESTAMPTZ، checksum TEXT، notes TEXT)` is **NOT** part of first implementation.

- **`alembic_version`** is the single canonical migration version table. It is created and maintained by Alembic itself; it holds the current revision identifier (hash-based, deterministic) of the most-recently-applied Alembic revision. The Database layer does NOT define this table — Alembic owns the schema.
- **Migration runner = Alembic**. Pending revisions are applied via `alembic upgrade head`. Each revision is wrapped in a PostgreSQL transaction (DDL transactional); failure → automatic rollback; `alembic_version` row is updated atomically as part of the same transaction.
- **No custom `schema_versions` table is part of first implementation.** Any pre-existing references in this file or in the Blueprint to a custom `schema_versions` (with `version INT PRIMARY KEY` + `checksum TEXT` columns) are historical / pre-Batch-6.5 wording and are superseded by this section.
- **Optional future amendment — schema-audit metadata** (NOT first-impl): if a separate schema-audit / observability concern later requires capturing `applied_at` / `checksum` / `notes` for governance reporting beyond what `alembic_version` records, that is documented as an *optional schema-audit metadata table* with a different name (e.g., `migration_audit_log`) — explicitly separate from the migration version authority. It is NOT a competing version table; it does NOT control which revisions are applied; Alembic remains the migration authority. Adding this table is gated on documented evidence (governance / audit requirement) and a future Architecture amendment.
- **Startup behaviour** (per §10 + Blueprint §5 + §13): startup performs a **validation-only check** comparing the DB's `alembic_version` row against the expected head revision shipped with the application binary. Mismatch → fail-loud at boot (Lifecycle aborts). **Startup does NOT auto-run migrations** unless that behaviour is explicitly approved by Lifecycle policy; for first implementation the rule is "validate-only, operator runs `alembic upgrade head` explicitly during a planned maintenance window".

---

## 8. Transaction Strategy

### 8.1 Atomic import (preservation)

- **single transaction wraps validate-write-audit cycle** per import session.
- **Isolation strategy للـ import transaction يَجِب أن تَكون كافية لِحفظ**:
  - atomic import (لا partial write).
  - F-017 generation guard (لا stale metadata writes).
  - OCC (لا lost updates).
  - audit-with-operation atomicity.
- **`SERIALIZABLE` candidate لـ high-risk import flows**، **لكنه ليس قَرار نِهائي**. الـ isolation level النِهائي يَجِب أن يُثبَت بـ:
  - retry behavior على serialization failures (PostgreSQL يَرفَع `40001` على conflict).
  - load tests على production-like data.
  - performance vs correctness trade-off موَثَّق.
  - بَدائل مَفتوحَة: `READ COMMITTED` + explicit checks + retries، أَو `REPEATABLE READ` + advisory locks، أَو `SERIALIZABLE` للـ critical paths فقط.
- failure → ROLLBACK → audit log records the abort attempt (separate small transaction).
- **F-017 generation guard preserved** — pre-write SELECT `column_meta_version` تحت same transaction، COMMIT raises لو version changed.

### 8.2 Audit-with-operation (preservation BUG-02 / BUG-03)

- audit row INSERT في same transaction as business operation.
- audit failure (constraint violation، disk full) → ROLLBACK whole.
- Database يُقَدِّم `with_audit(operation_callable, audit_payload)` contract — caller passes both، Repository ensures atomic boundary.

### 8.3 OCC version (preservation)

- `UPDATE ... WHERE id = ? AND version = ? RETURNING version`.
- 0 rows updated → raise `OptimisticLockError` (current behavior).
- caller (UI / Application Service) handles retry / refresh.

### 8.4 Generation guard (F-017)

- `column_meta` exposes `version` column (auto-incremented على ALTER).
- pre-write callers SELECT version → carry through transaction → re-check before COMMIT.
- mismatch → ROLLBACK + raise.

### 8.5 Rollback semantics

- automatic ROLLBACK on uncaught exception (PostgreSQL native — لا need لـ atomic_ddl_transaction state machine في current).
- **DDL automatically transactional في PostgreSQL** — `current §6.1 atomic_ddl_transaction` workaround غير-ضَروري (PostgreSQL يُقَدِّمه مَجاناً).
- explicit SAVEPOINT support للـ nested transactions (لو future patterns تَتَطَلَّب — لا current evidence).

### 8.6 Transaction boundary ownership

- **Database يَملِك**: transaction primitives (BEGIN/COMMIT/ROLLBACK + isolation level).
- **Application Services / Repository contracts يَملِك**: when to start/commit + how to compose.
- **NO transaction crossing layers بدون explicit contract**.

---

## 9. Search Strategy

### 9.1 Behavioral preservation

- substring match.
- multi-language (Arabic + English).
- per-column filters.
- tombstone-aware (لا results من deleted rows).
- per-scope filtering.

### 9.2 Implementation direction (PostgreSQL)

- `pg_trgm` extension + GIN index على searchable fields.
- substring search عبر `LIKE '%query%'` على trigram-indexed columns (PostgreSQL يُحَوِّلها index scan).
- multi-language support — pg_trgm Unicode-aware.
- partial index `WHERE deleted_at IS NULL` — tombstone exclusion at index level.
- per-scope filter via WHERE clause (no per-scope partial index needed unless scale-driven).

### 9.3 What is NOT decided

- **search ranking/relevance**: pg_trgm يُقَدِّم similarity score. الـ current SQLite FTS5 يُقَدِّم BM25-ish ranking. **هل ranking مُهِم في UI؟ يحتاج تأكيد** بناءً على UX evidence (current `current/` لا يُحَدِّد ranking كـ load-bearing behavior).
- **fuzzy search**: pg_trgm يَدعَم similarity queries. هل user يَحتاج "did you mean...?"? **يحتاج تأكيد** — لا current evidence.
- **external search engine** (Meilisearch، Typesense، Elasticsearch): rejected for current scope — يُضيف operational complexity بدون evidence مَطلوبَة. لو future load-test يَكشِف pg_trgm bottleneck، خَيار يُعاد فَتحه.

### 9.4 Acceptance condition

- substring match works for Arabic + English combined.
- tombstones excluded.
- per-column + per-scope filters compose correctly.
- query latency < current SQLite FTS5 لـ نَفس dataset (acceptance test).

---

## 10. Migration Strategy

> **هذا direction، ليس migration playbook كامل.**

### 10.1 Phases (ownership perspective)

1. **Phase 0 — Pre-migration safety**:
   - acceptance criteria §13 محفوظة في tests on current SQLite.
   - 50+ test files يَجرون على PostgreSQL test instance.
   - data export tooling مُختَبَر على staging.

2. **Phase 1 — Schema translation**:
   - 24 SQLite migrations يُعاد translation كـ PostgreSQL schema (single canonical version، لا historical replay).
   - new migration framework = **Alembic** (per §6.2 + §7.8 + Blueprint §5). Alembic baseline established at revision 1 (canonical PostgreSQL schema).
   - `alembic_version` table is created automatically by Alembic on the first `upgrade` and tracks the head revision. **No custom `schema_versions` table is created** (per §7.8 — superseded by Alembic).

3. **Phase 2 — Data migration (offline migration verification window — canonical wording per Batch 6.5)**:
   - take **SQLite snapshot / export** (read-only copy of the source database; the live SQLite is left untouched until cutover).
   - run **offline migration** into a separate PostgreSQL instance (staging or production-staging — NOT the live SQLite).
   - **verification (offline only — comparing the SQLite snapshot vs the post-import PostgreSQL)**: row counts per table; checksums per table; sample-row equivalence (incl. dynamic-field JSONB equivalence); index / constraint / uniqueness verification; history / audit completeness; search behaviour parity (per §9 + Blueprint §11.8 + §13.5).
   - **Forbidden under future**: live dual-write to both SQLite and PostgreSQL; live parallel serving (reading from both engines simultaneously); reading-from-both-while-writing-to-one; any "verification window" that involves the live SQLite continuing to accept writes while PostgreSQL is also written. Verification is **offline / snapshot-based / pre-cutover only**. The phrase "parallel verification window" — historically used in earlier drafts of this section — is **superseded** by "offline migration verification window" per Batch 6.5; the historical phrasing must NOT be re-introduced.

4. **Phase 3 — Cutover (explicit downtime window)**:
   - **explicit downtime window** scheduled in advance (acceptable for desktop deployment); during cutover both endpoints are unavailable to users.
   - operator workflow: (a) stop application + close all DB connections → (b) take final SQLite delta export covering changes since Phase 2 snapshot → (c) apply delta into PostgreSQL → (d) verify final checksums match → (e) flip application configuration to PostgreSQL → (f) restart application against PostgreSQL.
   - SQLite → archive، PostgreSQL → live. SQLite backup retained for a documented retention window post-cutover (Blueprint §13.6).
   - **No automated bidirectional sync**. Rollback policy = forward-fix only by default; if a critical issue surfaces post-cutover, operator may manually flip configuration back to the retained SQLite snapshot (NOT a live-sync rollback).
   - F-005 equivalent recovery procedure on PostgreSQL via pg_basebackup.

5. **Phase 4 — Anti-pattern removal**:
   - sys.modules monkey-patch removed (PostgreSQL native client).
   - logic→cases_db boundary cleaned (Domain → Repository contract).
   - UI → Application Services boundary cleaned.
   - import_writer → Repository contract.

### 10.2 What is decided vs what remains open (RESOLVED items folded in by Batch 6.5)

**Resolved by Batch 6.5** (no longer open questions):
- **Migration version authority** = **Alembic**. **Canonical version table** = **`alembic_version`** (Alembic-managed, single-row). No first-implementation custom `schema_versions` table. (Per §7.8 + Blueprint §5.)
- **Dynamic-field migration** = **JSONB Direction A** (per §7.4 + Blueprint §10). column_meta translation = current physical dynamic columns → `cases.user_fields` JSONB serialisation per row (Blueprint §13.3 + §13.11). Straight-copy of typed columns is preserved.
- **Migration verification mode** = **offline migration verification** (compare SQLite snapshot vs post-import PostgreSQL). **No live dual-write. No live parallel serving.** (Per §10.1 Phase 2 + Blueprint §13.6.)
- **Rollback plan** = **forward-fix only by default** + retained SQLite backup for documented retention window (Blueprint §13.6). NOT automated bidirectional sync.

**Still open** (deferred to migration playbook — NOT first-implementation blockers):
- **Data migration sub-tool** (pgloader vs custom Python script): both viable; choice depends on team familiarity + transform complexity. Resolved by spike during migration playbook step (Blueprint §13.4 + §19 open-questions table). The migration *framework* (Alembic) is decided; the *bulk-data import* sub-tool is a sub-decision.
- **history_log partitioning at migration time vs post-migration**: ordering decision deferred to migration playbook. Either ordering preserves the §13.x acceptance gates.
- **Operator runbook details** (pre-cutover communication, downtime window length, post-cutover monitoring) — operations-level concern, gated on Lifecycle / Operations review.

### 10.3 Behaviors that MUST survive migration (acceptance gates)

- soft delete + tombstones intact.
- audit history complete (no rows lost).
- OCC version values preserved.
- per-scope independence preserved.
- column_meta semantics preserved (regardless of physical representation).
- search behavior equivalent or better (latency + accuracy).

---

## 11. Anti-patterns Avoided

> **لكل anti-pattern من Manifest §6 + current/ §8: كيف future/ يَتَجَنَّبه.**

### 11.1 Fat repository
**Avoidance**: cases_db في future = pure Repository (CRUD primitives + transaction boundary). validation + computed fields (`days_remaining`, `deadline_status`) **مَنقولَة إلى Business Logic**. caller composes Repository + Domain via Application Service contract.

### 11.2 Domain logic inside repositories
**Avoidance**: `_validate_case_fields` + `_normalize_deadline_fields` + `_build_enriched_cases` خارج Repository. Business Logic owns these — Repository لا يَستَوردها أو يُنَفِّذها. Repository contract يَستَقبِل validated/normalized data.

### 11.3 UI importing repositories
**Avoidance**: UI ↔ Application Services / Commands. Repository contracts غير-مُعرَّضة لـ UI. Architecture Rules §3 forbids.

### 11.4 Direct SQL from Services outside the contract
**Avoidance**: `import_writer` يَستَخدِم Repository contract بَدَلاً من `conn.execute()` directly. Repository contract يَدعَم batch + transaction-aware operations عبر explicit API. Engine بِأَيّ شَكل غير-مُعَرَّض لـ Services.

### 11.5 Engine importing repositories
**Avoidance**: `database._resolve_connection_timeout` لا يَستَورِد `settings_db`. Configuration values **تُحقَن** في Engine عند initialize via dependency injection (passed by caller، not pulled by Engine). Architecture Rules §3 forbids `Engine → Repository`.

### 11.6 Engine importing `app_config` directly
**Avoidance**: WAL settings + connection timeouts + paths كُلّها تُحقَن عند Engine initialize. Engine لا يَستَورِد Configuration runtime. Configuration & Identity يُمَرِّر القِيَم via initialization contract.

### 11.7 Hidden globals
**Avoidance**: لا module-level state authoritative. لا `_cycle_lock`, `_cache_lock`, `_warned_invalid_deadline` كـ globals. State ownership via context object passed to Repository instances. Acceptance: every state mutation has a documented owner + lifecycle.

### 11.8 Comment-only invariants
**Avoidance**: F-NNN markers في current = good audit trail لكن لا protection mechanism. invariants في future:
- مُعرَّفَة في Repository contract.
- مَحمِيّة بـ test (assert + integration).
- مُوَثَّقَة في acceptance criteria.
- لا "DO NOT loosen this lock" comment-only enforcement.

### 11.9 SQLite implementation details treated as future requirements
**Avoidance**: `atomic_ddl_transaction` + `wal_autocheckpoint=200` + `check_recovery_needed` كُلّها workarounds لـ SQLite quirks. **الضَمانات تَنتَقِل** (DDL atomicity, WAL safety, recovery detection)، **الـ implementation لا**. PostgreSQL يُقَدِّم atomicity natively، WAL مُدارَة من server، recovery via pg_basebackup.

### 11.10 `write_lock` treated as a sacred solution
**Avoidance**: `write_lock` global = workaround لـ SQLite single-writer (`29 §9.1`). PostgreSQL MVCC يُلغي الحاجَة إلى **global process-wide write_lock كآلية serialization عامَّة**. **الـ behavior المَطلوب** = "concurrent writers لا تُسَبِّب lost updates" — هذا يَتَحَقَّق عبر transaction isolation + OCC، ليس global lock. لا code في future يَستَوردِ `write_lock` from utils كـ default mechanism. **مَلاحظَة**: transaction-level / row-level / operation-specific locks (مثل advisory locks للـ migrations، أَو explicit row locks لـ specific invariants) قَد تَبقى مُسْتَخدَمَة عند الحاجَة — الـ anti-pattern هو "global lock as default"، ليس كل أَنواع الـ locking.

### 11.11 FTS / trigram / search implementation as binding decision
**Avoidance**: FTS5 + trigram tokenizer = SQLite-specific. الـ behavior المَطلوب = "substring + multi-language + tombstone-aware". `pg_trgm` يُقَدِّم equivalent — `pg_trgm` نَفسه قابِل للاستِبدال لو evidence يَكشِف issue.

### 11.12 Migration defensive hacks treated as permanent design
**Avoidance**: try/except per migration block + R6-11 ordering check + pre-migration backup كُلّها defensive layers في current. PostgreSQL migration framework (chosen later) سيُقَدِّم native transactional migrations + rollback. الـ "defensive layers" تُحَوَّل من workaround إلى native feature.

### 11.13 Uncontrolled dynamic schema mutation
**Avoidance**: `column_meta_db.add_column → ALTER TABLE` = current anti-pattern (`20 §3.5`). future direction (§7.4 Direction A): JSONB-based — لا ALTER TABLE per add/remove. لو Direction B chosen، schema migration framework controls all DDL، Repository لا يَفعَل ALTER directly.

---

## 12. Contracts

### 12.1 Database EXPOSES (contract يُقَدِّمه لـ consumers)

#### 12.1.1 Repository contract (per entity type)
- `insert(entity) -> id`.
- `update(id, version, fields) -> new_version` (raises `OptimisticLockError` على version mismatch).
- `delete_soft(id, version) -> tombstone_at` (raises لو case غير-موجود أو version mismatch).
- `restore(id) -> ok` (within retention window).
- `get(id) -> entity | None` (tombstone-aware).
- `find(filter) -> list[entity]` (tombstone-aware، scope-aware).
- `batch_update(ids, fields) -> rowcount` (all-or-nothing).

#### 12.1.2 Transaction contract (canonical post-commit hook owner)

> **RCG-003 / F-012 reconciliation**: this contract is the **canonical** post-commit hook surface across the project. Cross-Cutting Eventing's `publish_after_commit(event, commit_hook)` (per Cross-Cutting Blueprint §11.3) consumes this contract; Cross-Cutting does NOT own transaction mechanics. The earlier `register_post_write_hook(callable)` term is the **same contract** with renamed wording and is unified here under the canonical name `register_post_commit_hook`.

- `transaction(isolation_level) -> TransactionContext` — explicit BEGIN/COMMIT/ROLLBACK boundary; entered via `with database.transaction() as tx: ...`.
- `with_audit(operation, audit_ctx, audit_payload) -> result` — atomic business-write + audit-row boundary; consumes explicit `AuditContext` (per §12.1.8).
- **`TransactionContext.register_post_commit_hook(callback: Callable[[], None]) -> None`** — register a zero-arg callback that fires **after** the transaction commits and **before** `__exit__` returns. On rollback the callback does NOT fire. Failures inside the callback are logged via Logging primitive but do NOT roll back the already-committed business state (per Cross-Cutting Architecture §7.5 + §7.10). Used by Cross-Cutting Eventing for committed-state event publication and by Settings/ColumnMeta repositories for synchronous cache invalidation.
- **`TransactionContext.commit_hook` (property)** — returns the same registration token as the method form, exposed as an attribute for use as a positional/keyword argument: `event_publisher.publish_after_commit(event_name=..., payload=..., commit_hook=tx.commit_hook)`. Resolves to the same underlying mechanism as `register_post_commit_hook`; provided so consumers may call the publisher API without an inline lambda.
- Hook ownership rules:
  - **Database owns** transaction lifecycle + the hook registration mechanism + invocation timing (post-commit, pre-`__exit__`).
  - **Cross-Cutting Eventing consumes** the hook to fire `publish_after_commit` events.
  - **Application Services register** event publication during the transaction via `event_publisher.publish_after_commit(...)`.
  - **Database does NOT** own event semantics, payload schema, or which events require post-commit publication.

#### 12.1.2.1 Legacy term mapping (post-write vs post-commit)

- The legacy term **"post-write hook"** (used in earlier drafts of this Architecture and in some Repository contracts below) is canonically **"post-commit hook"** in the future model. "Post-write" historically meant "after the storage `set()` call returns"; the future contract guarantees "after the surrounding transaction commits".
- **"Post-persist"** and **"post-transaction"** are NOT used. Only **"post-commit"** is canonical.
- Where Repository sub-contracts below (§12.1.6 Settings storage, §12.2 column metadata writers, etc.) call out a hook, they all use the same canonical `register_post_commit_hook(callback)` exposed by the surrounding `TransactionContext`.

#### 12.1.3 Generation counter contract
- `get_metadata_version(scope) -> int`.
- `verify_metadata_version(scope, expected) -> bool` (raises لو mismatch).

#### 12.1.4 Recovery contract
- `is_recovery_needed() -> bool`.
- `restore_from_backup(path) -> ok` (atomic 4-layer guarantee).
- `verify_integrity() -> ok`.

#### 12.1.5 Search contract
- `search(query, filters, scope) -> list[entity]` (tombstone-aware، per-scope).

#### 12.1.6 Settings storage contract (per Manifest §4.5)
- `set(key, value)` — atomic with generation increment; called inside a `TransactionContext`. Configuration owns key namespace.
- `get(key) -> value | default` — reads committed state. Default from Configuration.
- `get_generation() -> int` — stale-read detection.
- **Hook**: settings-cache invalidation is registered through the surrounding `TransactionContext.register_post_commit_hook(callback)` (per §12.1.2 canonical contract). The earlier draft term `register_post_write_hook(callable)` is renamed to `register_post_commit_hook(callback)` (RCG-003 / F-012 reconciliation). Hook fires synchronously after commit, before `set()` returns.

#### 12.1.8 AuditContext input contract (canonical per Manifest §4.12 + RCG-003 / F-013)

> **RCG-003 / F-013 reconciliation**: this contract is the **canonical** input model for audit-bearing Repository writes. Database receives `AuditContext` as an **explicit parameter** on every write that requires audit ownership; Database does NOT read ContextVars as authority for user / scope / IP / actor. Earlier passages that read "Database consumes ContextVars set by Communication" describe **current code**, not the future contract.

- `AuditContext` is a frozen typed dataclass (typed contract owned by Configuration & Identity per Manifest §4.12; see Configuration future for the type definition):
  - `actor` (typed identity reference — never raw username string).
  - `actor_kind` (e.g., `USER`, `SYSTEM`, `SCHEDULER`, `IMPORT_WORKER`).
  - `ip` (string or None — None allowed for SYSTEM/SCHEDULER actors).
  - `scope` (workspace / per-scope context).
  - `correlation_id` (Cross-Cutting CorrelationContext field; propagated for log enrichment).
  - `request_id` (Cross-Cutting CorrelationContext field; per-request boundary value).
- Every audit-bearing Repository write (e.g., `CaseRepository.update`, `delete_soft`, `restore`, `batch_update`, `mark_notified_batch`) receives `audit_ctx: AuditContext` as an **explicit parameter**.
- Database **fail-closes**: if a write requires audit and `audit_ctx` is missing or has empty `actor`, Repository raises `MissingAuditContextError`. There is no silent default fallback; production builds reject "best-effort" audit.
- The `actor`, `ip`, `scope` fields land verbatim in the `history_log` row — Database stores the values as data, not as authority.
- Database **does NOT** read or import any `ContextVar` as an audit-context source (RCG-003 / F-013 forbidden).

#### 12.1.7 Audit storage contract (per Manifest §4.1)
- `append(payload) -> id` (atomic with transaction passed by caller).
- `find_by_case(case_id) -> list[audit_row]`.
- `purge_old(retention_days) -> rowcount` (atomic).

### 12.2 Database REQUIRES (من other layers)

#### 12.2.1 From Configuration & Identity
- `connection_config` (host، port، database، user، password) injected at initialize.
- `timeouts` (connection، statement) injected.
- `paths` (backup dir، tmp dir) injected.
- **Database لا يَستَورِد `app_config`** — يَستَقبِل قِيَم عبر contract.

#### 12.2.2 From Lifecycle
- `initialize()` called once on boot.
- `close_all()` called on shutdown.
- `recovery_check_callback` called قَبل initialize.

#### 12.2.3 From Eventing (per Manifest §4.11)
- `publish(event_type, payload)` — Database publishes the canonical events (`db.health_degraded`, `db.health_restored`, `audit_log.failure`, `audit.write_failed`, `audit.write_succeeded`, `audit.cleanup_skipped`, `audit.cleanup_completed`, `change_log.invariant_violation`, `change_log.delivery_failed`, `change_log.persistence_failed`, `backup.fallback_used`) via the injected EventPublisher per Manifest §4.11 + Cross-Cutting §6.1 + §6.6. The audit-failure-threshold alert event canonical name is **`audit_log.failure`** (lowercase per Cross-Cutting §6.1); legacy macro `AUDIT_LOG_FAILURE` from current code is NOT a future event name. Logging owns the event contract (schema + alert semantics + subscriber action) per Manifest §4.1.

#### 12.2.4 From Communication / Application Services (canonical: explicit AuditContext parameter)

> **RCG-003 / F-013 reconciliation**: the previous wording "per current ContextVar pattern" described **current code**, not the future contract. Restated below for the canonical model.

- Communication constructs `IdentityContext` at request boundary from auth/session/request metadata (per Communication future + Configuration future). It **passes IdentityContext explicitly** to Application Services as a method parameter — Database never receives it.
- Application Services **derive `AuditContext`** from the explicit `IdentityContext` (and from Lifecycle's SYSTEM identity for scheduler / boot jobs) and pass it as an **explicit `audit_ctx` parameter** to Repository writes (per §12.1.8 canonical contract).
- Database **receives `AuditContext` as data via Repository contract**; Database does NOT import Communication middleware, does NOT read any `ContextVar`, and does NOT infer actor / scope / IP from globals.
- ContextVars at the Communication boundary are limited to: (1) request-boundary middleware writes for transitional compatibility with current `history_db.current_user` / `current_ip` shims during migration, and (2) Logging correlation propagation (per Logging future + Cross-Cutting Architecture §22.11 supporting `CorrelationContext` adjunct). Database future does NOT read either of these as authoritative input.

#### 12.2.5 From Logging & Diagnostics
- Database publishes structured logs via central logger (consumed by Logging).
- Database publishes the canonical `audit_log.failure` event via the injected EventPublisher when the BUG-06 atomic-latch counter trips. **Logging subscribes** to `audit_log.failure` (canonical per Cross-Cutting §6.1) + the fine-grained `audit.write_failed` / `audit.write_succeeded` / `audit.cleanup_skipped` / `audit.cleanup_completed` (Cross-Cutting §6.6). Logging owns the **event contract** (schema، alert semantics، threshold meaning، subscriber action، DB_HEALTH_DEGRADED escalation، tray balloon) per Manifest §4.1. Legacy macro `AUDIT_LOG_FAILURE` is current-code wording only.

### 12.3 Database does NOT expose
- raw connection objects.
- raw SQL execution interface.
- transaction state across function boundaries (transactions bounded by contract methods).
- schema mutation API to non-migration consumers.

---

## 13. Acceptance Criteria

> **Testable checklist لأَيّ implementation يَدَّعي تَحقيق هذه future architecture.**

### 13.1 Behavioral preservation

- [ ] Soft delete: case marked deleted invisible in standard reads. tombstone visible in audit queries.
- [ ] Undo within retention window restores case to live state with same id + new version.
- [ ] Hard purge after retention removes case row + leaves audit row intact (case_id_snapshot survives).
- [ ] Atomic import: 1000-row import with 1 invalid row → rollback all 1000.
- [ ] Pre-import safety net: backup failure → import abort قَبل any write.
- [ ] OCC: 2 concurrent UPDATEs على same row with same version → 1 wins، other raises OptimisticLockError.
- [ ] Per-scope independence: column added to scope-A invisible في scope-B.
- [ ] Generation guard: column_meta change between snapshot + write → import aborts loud.
- [ ] FK integrity: invalid status_id INSERT raises FK violation.
- [ ] Search: substring match works for Arabic + English combined. tombstones excluded. per-scope filter works.
- [ ] Backup atomicity: failure during restore leaves DB at entry state. success leaves DB at validated backup state.
- [ ] Migration safety: failure در any migration block rolls back to pre-migration state. version stays at pre-migration.
- [ ] Cleanup: purge with negative retention raises. tombstones older than retention removed atomically.
- [ ] mark_notified_batch: rowcount mismatch in any chunk → rollback whole batch.
- [ ] Audit atomicity: audit failure during business operation → whole transaction rollback.

### 13.2 Anti-pattern absence

- [ ] No `from utils.write_lock import write_lock` في any future module.
- [ ] No `sys.modules` mutation للـ client/server proxy.
- [ ] No `from utils import app_config` في Engine.
- [ ] No `from modules import settings_db` في Engine.
- [ ] No SQL execution outside Repository implementation.
- [ ] No direct UI → Repository imports.
- [ ] No `logic.py` import of Repository modules.
- [ ] No `import_writer` direct conn.execute.
- [ ] No ALTER TABLE من Repository code.
- [ ] No module-level locks as authoritative state.

### 13.3 Cross-layer contracts

- [ ] Settings: Configuration sets keys + DEFAULTS، Database stores، caller reads via contract.
- [ ] Audit: Database stores rows + owns BUG-06 atomic-latch threshold mechanism + publishes canonical `audit_log.failure` event (lowercase per Cross-Cutting §6.1) via injected EventPublisher; Logging owns event contract + alert semantics + subscriber action per Manifest §4.1.
- [ ] Import: Services orchestrates، Database provides transaction + storage contracts.
- [ ] Notification: Database provides mark_notified_batch atomicity contract، Services owns dispatch.
- [ ] Recovery: Database provides recovery primitives، Lifecycle orchestrates trigger.

### 13.4 Performance + operations

- [ ] Concurrent writers: 10 simultaneous import sessions complete without forced serialization (no global write_lock).
- [ ] Connection pooling: 50 concurrent client connections sustainable.
- [ ] Search latency: pg_trgm-based substring search ≤ 2× current SQLite FTS5 latency on equivalent dataset (acceptance test).
- [ ] Backup: full backup of 1GB DB completes in < N seconds (TBD baseline).
- [ ] Recovery: PITR restore to 5-min-ago state completes in < N seconds (TBD baseline).

### 13.5 Migration acceptance

- [ ] All 24 current schema features represented in PostgreSQL canonical schema.
- [ ] All 50+ test files pass on PostgreSQL test instance.
- [ ] No data loss between SQLite export → PostgreSQL import.
- [ ] Audit trail row count preserved.
- [ ] OCC version values preserved.
- [ ] All historical case_id_snapshot values intact.

### 13.6 Documentation acceptance

- [ ] Repository contract documented per entity.
- [ ] Transaction boundary rules documented.
- [ ] Recovery runbook documented.
- [ ] Migration playbook documented separately (not in this file).
- [ ] All anti-patterns from §11 documented as forbidden in code review.

---

## 14. Open Questions

> **هذه الـ items فعلاً غير-قابِلَة للحَسم الآن بدون evidence إضافية. كل واحدَة تَذكُر السَبَب + ما يَحُلّها.**

### 14.1 dynamic columns strategy: JSONB vs sparse columns vs hybrid (§7.4) — **RESOLVED by Batch 6.5**

- **Decision-state**: **JSONB Direction A APPROVED** as first-implementation direction. Per §7.4 (canonical) + Blueprint §10 (Dynamic Fields Blueprint — JSONB Discipline). column_meta semantics preserved as metadata table; physical storage = `cases.user_fields JSONB`; validation chain + structural CHECK constraints + per-field promotion path documented in §10.
- **Status of "sparse columns vs hybrid" alternatives**: NOT competing first-implementation directions. Per-field **promotion** (e.g., field showing heavy-filter / sort / FK pressure → typed/generated/indexed column) is the documented evolution path (§7.4 blockquote + Blueprint §10.7). It is per-field, per-Alembic-revision, and does NOT require switching the global model.
- **Why this is no longer open**: Blueprint §10 defines a complete JSONB discipline (validation, structural constraints, promotion path, per-scope independence, generation guard, acceptance tests). No load-profile evidence is required to *start* coding under this direction; load-profile evidence is required only to decide *which fields to promote* — and that is an evidence-driven amendment, not a re-opening of the global decision.

### 14.2 search ranking/relevance (§9.3)
- **لماذا غير-مَحسومَة**: current `current/` لا يُحَدِّد ranking كـ load-bearing behavior. UI evidence على هل user يَتَوَقَّع "best match first" غَير-مَجموع.
- **ما يَحُلّها**: UI/UX review للـ current search results — هل users complain عن ordering؟
- **حالياً**: pg_trgm similarity score available لو needed، لا commitment.

### 14.3 Embedded PostgreSQL vs networked deployment
- **لماذا غير-مَحسومَة**: current = SQLite single-file embedded. PostgreSQL traditionally server-process. لو future deployment model يَتَطَلَّب "single-binary desktop app" (مثل installer .exe + لا server prerequisite)، embedded PostgreSQL variants تَحتاج تَقييم.
- **ما يَحُلّها**: deployment story decision من Lifecycle/Operations layer (out of Database scope).
- **حالياً**: assumed networked deployment (server-mode) بناءً على Layer Map evidence.

### 14.4 Migration tooling choice (§10.2) — **RESOLVED by Batch 6.5**

- **Decision-state**: **Alembic APPROVED** as the canonical migration framework + version-tracking authority for first implementation. `alembic_version` is the canonical migration version table (per §7.8). Per Blueprint §5 (which already names Alembic as the chosen tool with full justification: schema versioning, transactional DDL, pre-migration backup hook, migration checksums via revision IDs, migration testing).
- **Why Architecture Rules §8.2 is satisfied**: the behavioural necessity for *some* migration framework is documented (24 SQLite migrations + transactional DDL invariants + pre-migration backup contract + linear chain ordering). The *specific* framework choice (Alembic) is justified in Blueprint §5 against custom-runner / raw-SQL / hybrid alternatives — those alternatives reinvent Alembic without benefit and were explicitly rejected with evidence.
- **Sub-decision still open** (NOT first-impl blocker): the **bulk-data migration sub-tool** (pgloader vs custom Python script) for the SQLite → PostgreSQL data copy step remains a migration-playbook detail (Blueprint §13.4 + §19). The schema-migration framework (Alembic) is decided independently of the bulk-data sub-tool.

### 14.5 Audit retention period (§5)
- **لماذا غير-مَحسومَة**: current = 30-day Undo + indefinite audit. لو audit grows unbounded، partitioning + retention policy needs decision. Manifest §13.4 يَتَرُكها مَفتوحَة.
- **ما يَحُلّها**: legal compliance review (how long must audit survive?).
- **حالياً**: indefinite retention assumed (audit never purged).

### 14.6 Connection pooling sizing
- **لماذا غير-مَحسومَة**: depends على concurrent client count. current architecture = up to 10 clients per Layer Map. PostgreSQL pool sizing (min/max connections) needs production-like load-test data.
- **ما يَحُلّها**: load testing بعد staging deployment.

### 14.7 Replication / HA strategy
- **لماذا غير-مَحسومَة**: current = single-server SQLite. PostgreSQL يَدعَم streaming replication + standby + failover. هل future يَحتاج HA؟ depends على business continuity requirement.
- **ما يَحُلّها**: business continuity requirement من Operations layer.
- **حالياً**: single-server assumed، PITR للـ recovery.

---

## 15. Closure

### 15.1 ما تَم في هذا الملف

- ✅ تَوصيف Database/future responsibilities + out-of-scope (§3 + §4).
- ✅ 17 behavioral guarantee موَثَّق مع owner/consumer (§5).
- ✅ Technology decision: **PostgreSQL** بـ 3 reasons + acceptance conditions + risks (§6).
- ✅ Data model direction (JSONB-favored لـ dynamic columns) (§7).
- ✅ Transaction strategy (preservation of current invariants عبر MVCC) (§8).
- ✅ Search strategy (pg_trgm + GIN) (§9).
- ✅ Migration phases + behaviors المَطلوب نَجاتها (§10).
- ✅ 13 anti-pattern مع كَيف يُتَجَنَّب كل واحد (§11).
- ✅ Repository contracts + Database requirements + non-exposed boundaries (§12).
- ✅ 30+ acceptance criteria قابِل للاختِبار (§13).
- ✅ 7 open questions originally listed; **§14.1 (JSONB direction) and §14.4 (migration tooling) RESOLVED by Batch 6.5** — see those sections + Blueprint Resolution Notes. Remaining open items (§14.2 search ranking / §14.3 deployment / §14.5 retention / §14.6 pool / §14.7 HA) are out-of-scope for Batch 6.5 and remain documented for future evidence-driven resolution.

### 15.2 ما لم يَتَم (intentionally out of scope)

- ❌ SQL schema تَفصيلي.
- ❌ Migration playbook خطوة-بخطوة.
- ❌ Repository implementation framework choice (SQLAlchemy / asyncpg / psycopg / custom).
- ❌ Connection pool sizing (acceptance test يَحُسِم).
- ❌ ORM vs SQL Core decision (Architecture Rules §8.2 يَمنَع tooling choices بدون ضَرورَة).
- ❌ Embedded vs networked PostgreSQL (out of Database scope — Lifecycle/Operations decision).

### 15.3 هل هذا الملف جاهز للاعتِماد؟

**نَعَم، مَبدئياً.** الـ technology decision مَدعومَة بـ evidence. الـ guarantees مَوَثَّقَة. الـ anti-patterns مُحَدَّدَة. الـ acceptance criteria قابِلَة للاختِبار.

**يَنتَظِر من المُستَخدِم**:
- مُراجَعَة §6 (Technology Decision) — هل PostgreSQL مَقبولة كـ direction؟
- مُراجَعَة §7.4 (dynamic columns Direction A vs B) — هل JSONB-favored direction مَقبول؟
- مُراجَعَة §14 (open questions) — هل الـ 7 questions تَستَحِق resolution قَبل الانتِقال؟

### 15.4 الخُطوَة التالِيَة

بَعد اعتِماد هذا الملف:
1. اختياري: **`02_database/future/01_decisions_log.md`** يُسَجِّل القَرارات + التَواريخ.
2. التَالي حَسَب Manifest §9: إِما **`02_database/future/02_xxx.md`** للـ next Database concern (لو needed)، أو الانتِقال لـ **`06_configuration_and_identity/future/`** (لأن settings boundary مَع Database تَحتاج Configuration future قَبل Repository implementation).

**لا migration code يُكتَب قَبل**:
- Configuration & Identity future (settings boundary).
- Architecture Rules approved as binding.
- §13 acceptance criteria mapped to test plan.

### 15.5 الخاتمَة

> **`02_database/future/00_database_future_architecture.md`** = future ownership + behavioral guarantees + technology direction. **ليس** implementation spec. **ليس** migration playbook.
>
> الـ behaviors تَنتَقِل. الـ implementations مَفتوحَة. الـ technology = PostgreSQL، مَدعومَة بـ evidence.

---

> **`02_database/future/`** يَفتَح بهذا الملف فقط. أَيّ ملف إِضافي يَنتَظِر اعتِماد المُستَخدِم.

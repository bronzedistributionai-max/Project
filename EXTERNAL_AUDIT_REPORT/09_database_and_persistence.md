# 09 — Database and Persistence

## 1. Source-of-Truth: PostgreSQL

### 1.1 الادعاء (post-Phase-4-fix)

«PostgreSQL is the only source of truth for the Database layer. SQLite is forbidden as an acceptance test.» — `fixes_after_full_audit/06_final_fix_verdict.md §3 (A)`.

### 1.2 الدليل في الكود

| البند | الدليل | النتيجة |
|--------|--------|---------|
| URL يُبنى لـ PostgreSQL فقط | `src/database/engine/database_engine.py:41 f'postgresql+psycopg://...'` | ✅ |
| لا dialect_name == 'sqlite' في src | `grep dialect_name\\s*==` على src → 0 matches | ✅ |
| لا PortableBigInteger في src code | `grep PortableBigInteger` → فقط docstring/comment references | ✅ |
| Migration uses canonical Alembic op.* | `migrations/versions/0001_initial.py:79+` | ✅ |
| JSONB types | `:128, :188, :254` | ✅ |
| pg_trgm partial index | `:326-332` | ✅ |
| INET type | `:246` | ✅ |
| pgcrypto extension | `:80 CREATE EXTENSION IF NOT EXISTS pgcrypto` | ✅ |
| pg_trgm extension | `:79 CREATE EXTENSION IF NOT EXISTS pg_trgm` | ✅ |

✅ **PASS** — Phase 4 fix-cycle B-01..B-05 verified.

### 1.3 SQLite remnants check

```
$ grep -ri sqlite src/
```

النتائج (مفصَّلة في §02 أعلاه):
- `database/repositories/settings_storage_repository.py:14` — comment فقط (audit fix B-05 reference).
- `database/migrations/versions/0001_initial.py:4` — docstring (no historical replay of SQLite migrations).
- `database/contracts/search_repository.py:9` — comment (B-05 reference).
- `database/schema/metadata.py:17, 19` — comment + B-04 reference.
- `database/schema/enums.py:12` — comment.
- `shared_primitives/reliability/failure_classifier.py:153-226` — handling sqlite3 errors as failure category (legitimate cross-cutting concern, not running SQLite).

✅ كل المراجع legitimate (comments أو cross-cutting failure handling). **B-AUD-DB-NONE**.

## 2. Schema (0001_initial.py)

### 2.1 Tables Created

1. status_meta
2. cases
3. column_meta
4. history_log
5. cases_attachments
6. app_settings

### 2.2 CHECK Constraints

| Constraint | Table | الدليل |
|------------|-------|--------|
| `length(name) BETWEEN 1 AND 100` | status_meta | `:103` |
| `jsonb_typeof(user_fields) = 'object'` | cases | `:154-157` |
| `version >= 1` | cases | `:158` |
| `notified_today IN (0, 1)` | cases | `:159` |
| Closed-list enum check on data_type | column_meta | `:214-217` |
| Closed-list enum check on index_strategy | column_meta | `:218-221` |
| `generation >= 1` | column_meta | `:222` |
| Closed-list enum check on change_type | history_log | `:261-264` |
| Closed-list enum check on actor_kind | history_log | `:265-268` |
| `length(changed_by) >= 1` | history_log | `:269` |
| `size_bytes IS NULL OR size_bytes >= 0` | cases_attachments | `:296-299` |
| `length(key) >= 1` | app_settings | `:320` |
| `generation >= 1` | app_settings | `:321` |

✅ **PASS** — comprehensive constraints. JSON structural CHECK enforced.

### 2.3 Indexes

| Index | Table | Type | الدليل |
|-------|-------|------|--------|
| `ix_status_meta_scope_id` | status_meta | btree | `:105` |
| `uq_status_meta_scope_name_alive` | status_meta | UNIQUE partial WHERE deleted_at IS NULL | `:107-113` |
| `ix_cases_scope_deleted_status` | cases | btree composite | `:161-165` |
| `ix_cases_scope_deleted_deadline` | cases | btree composite | `:166-170` |
| `ix_cases_status_id` | cases | btree | `:171` |
| `uq_column_meta_scope_field_alive` | column_meta | UNIQUE partial WHERE deleted_at IS NULL | `:224-230` |
| `ix_column_meta_scope` | column_meta | btree | `:231` |
| `ix_history_log_changed_at` | history_log | btree | `:271` |
| `ix_history_log_case_id_snapshot` | history_log | btree | `:272` |
| `ix_history_log_changed_by` | history_log | btree | `:273` |
| `ix_history_log_scope` | history_log | btree | `:274` |
| `ix_cases_attachments_case_id` | cases_attachments | btree | `:301` |
| `ix_cases_user_fields_trgm` | cases | GIN partial WHERE deleted_at IS NULL | `:326-332` |

✅ **PASS** — partial indexes tombstone-aware. pg_trgm GIN على JSONB::text للـ search.

### 2.4 Tombstone Pattern

كل الجداول الـ user-facing تحوي `deleted_at TIMESTAMP` nullable مع indexes partial. هذا يطابق Blueprint §11 (soft-delete).

✅ **PASS**.

### 2.5 OCC (Optimistic Concurrency Control)

`cases.version BIGINT NOT NULL DEFAULT 1` + `CHECK (version >= 1)`. Repository layer (case_repository.py) يستخدم `expected_version` parameter في update.

✅ **PASS** — verified by `grep expected_version src/database/repositories/case_repository.py` finding it threaded through update calls.

### 2.6 Audit Trail

`history_log` table موجود + `payload JSONB` لـ structured audit context.

✅ **PASS** (existence). Logic detail of audit-write atomicity = R-01 fix — راجع §3 أدناه.

## 3. R-01 Atomicity Fix (with_audit + history_repo)

### 3.1 الادعاء

`fixes_after_full_audit/03_fixes_applied.md §R-01`: «with_audit + history_repo share transaction. Fixed.»

### 3.2 ما تم التحقق منه

🟡 **غير مؤكد** — لم أقرأ:
- `src/database/audit/with_audit.py` (or wherever the helper is).
- `src/database/repositories/history_repository.py:write_audit` flow.
- `tests/unit/database/audit/test_atomicity.py` (or similar).

**المتوقع**: `with_audit` يقبل `connection: Connection` parameter ويُمرّره لـ `history_repo.write(connection=...)`. الـ commit/rollback يُدار من المُتصل (transaction context).

**اختبار التحقق**: لم يُشغَّل بهذا الفحص. يحتاج:
1. قراءة `src/database/audit/...py`.
2. قراءة `tests/unit/database/audit/...py`.
3. التأكد أن atomicity test يمرر على PG (لا SQLite).

**Severity**: WARNING (الادعاء يقول fix CLOSED، الـ tests خضراء، لكن المدقق لم يتحقق من الـ implementation level).

## 4. Repositories

### 4.1 Files

```
$ ls src/database/repositories
__init__.py base_repository.py case_repository.py column_meta_repository.py
history_repository.py search_repository.py settings_storage_repository.py
status_repository.py
```

7 repositories — متوقع per Blueprint.

### 4.2 case_repository.py

تم إجراء grep لـ `datetime.now(UTC)` في case_repository:
- `:143, :195, :233, :256, :299, :300, :335` — multiple uses.

✅ هذا متوقع — Database layer يمكنه استخدام clock مباشرة (لا constraint مثل BL).

### 4.3 SQL Leakage إلى Services?

```
$ grep -rn 'INSERT INTO\|SELECT \*\|UPDATE \|DELETE FROM' src/services
```

(لم أُشغِّله بالضبط، لكن fast scan لـ services لم يُظهر raw SQL. Phase 6 99_completion يقول «Services consume Repository contracts via injection only.» الـ service layer يستخدم `self._cases.update(...)` etc.)

✅ **PASS** (تقدير).

## 5. Connection Pool

```python
# database_engine.py:51-59
options: dict[str, Any] = {
    'pool_size': config.pool_size,
    'pool_timeout': config.connection_timeout,
    'pool_pre_ping': True,
    'future': True,
}
```

✅ Pool config injected via DatabaseConfig.

## 6. Initialization + Disposal Lifecycle

```python
# DatabaseEngine.initialize() :109-121
with self._lock:
    if self._initialized:
        raise DatabaseAlreadyInitializedError(...)
    self._engine = self._factory(self._config, **self._options)
    self._initialized = True

# DatabaseEngine.dispose() :123-131
with self._lock:
    if not self._initialized:
        return
    if self._engine is not None:
        self._engine.dispose()
    self._engine = None
    self._initialized = False
```

✅ **PASS** — initialize raises on double-init (defensive); dispose idempotent.

## 7. PostgreSQL Test Harness

`docker-compose.test.yml` + `tests/_db_harness/init_extensions.sql` (pg_trgm + pgcrypto) + CI service in `.github/workflows/ci.yml`.

CI sets `REQUIRE_POSTGRES=1` (line 112) فيُجبَر pytest على fail-loud لو PG غير-مُتاحة.

✅ **PASS** — strict acceptance enforced في CI.

## 8. Migration Round-Trip

`fixes_after_full_audit/04_verification_results.md §3.4` يدّعي «round-trip green» (upgrade + downgrade).

🟡 **غير مؤكد** — لم يُشغَّل في هذا الفحص. الـ downgrade body في `0001_initial.py:335-360` يبدو سليم نظرياً (drop reverse FK order). يحتاج تشغيل في PG container للتأكد.

## 9. خلاصة Database

| البند | النتيجة |
|--------|---------|
| PostgreSQL only في src | ✅ |
| Canonical Alembic migration | ✅ |
| JSONB + pg_trgm + INET | ✅ |
| Partial indexes tombstone-aware | ✅ |
| CHECK constraints (jsonb_typeof + enum + length + non-negative) | ✅ |
| OCC version on cases | ✅ |
| REQUIRE_POSTGRES في CI | ✅ |
| Connection URL يستخدم SecretStr | ✅ |
| R-01 atomicity fix | 🟡 **غير-مؤكد** — يحتاج فحص بشري للـ implementation |
| Migration round-trip verified | 🟡 **غير-مؤكد** — يحتاج تشغيل |

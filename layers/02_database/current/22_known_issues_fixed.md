# 22 — Known Issues — Fixed (تم إصلاحها تاريخياً)

> **النطاق**: bugs أُصلِحت تاريخياً، موثقة بـ markers في الكود.
> **المصدر**: F-NNN، DB-NN، MAIN-NN، Issue NNN، BUG-NN، Batch NN، Snake markers.
> **العدد**: 37+ مرجع marker في `database.py` فقط، عشرات إضافية في الـ Repos الأخرى.

---

## 1. الـ Marker Taxonomy

| Prefix | المعنى |
|--------|--------|
| `F-NNN` | Fix marker (general) |
| `DB-NN` | Database-specific fix |
| `MAIN-NN` | main.py-related fix |
| `SRV-NN` | server-related fix |
| `R-N` / `R3-7` | Review marker |
| `Issue NNN` | Issue tracker reference |
| `BUG-NN` | Bug fix marker |
| `Batch NN` / `Snake.md X.Y` | Batched cleanup references |
| `CF-NN` | Centralization fix |
| `HI-N` | Hot improvements |

---

## 2. أهم الـ Fixes في `database.py`

### 2.1 F-001 — Re-entrancy guard (`_resolve_connection_timeout`)
- **المشكلة**: أول `get_connection()` لأي thread يُسَرّب ~1000 connection بسبب recursion في `_resolve_connection_timeout → settings_db.get_int → get_connection`.
- **الحل**: thread-local flag `_local.resolving_timeout`.
- **أين**: `database.py:122-129, 202-217`.

### 2.2 F-003 — Stale OperationalError handling
- **المشكلة**: transient `OperationalError` (locked، disk hiccup) يُمَرَّر uncaught، يَثبت connection على dead handle.
- **الحل**: التعامل مع OperationalError مثل ProgrammingError في الـ health check.
- **أين**: `database.py:517-544`.

### 2.3 F-005 — Atomic restore_from_backup
- **المشكلة**: 2 سيناريوهات تَسبَّبت في silent corruption (stale WAL on restored DB، original stranded).
- **الحل**: 4-layer state machine + directory isolation + sidecars-first ordering.
- **أين**: `database.py:1071-1566`.

### 2.4 F-08 — quick_check None handling
- **المشكلة**: `PRAGMA quick_check` يُمكنه إرجاع None على ملفات شديدة التآكل، الـ `[0]` يَرفع TypeError.
- **الحل**: فحص `result is None` أولاً.
- **أين**: `database.py:1622-1633`.

### 2.5 F-12 — `reopen()` after rollback
- **المشكلة**: بعد فشل `restore_from_backup`، `_is_shutting_down=True` يَبقى، get_connection يَرفض للأبد.
- **الحل**: `reopen()` يُلغي flag + يَزيد generation.
- **أين**: `database.py:833-859`.

### 2.6 F-16 — Atomic DDL transactions
- **المشكلة**: Python sqlite3 يُصدر COMMIT ضمنياً قبل DDL، migrations table-rebuild ليست atomic.
- **الحل**: `atomic_ddl_transaction(isolation_level=None + BEGIN IMMEDIATE)`.
- **أين**: `database.py:276-373`.

### 2.7 DB-01 — FTS rebuild يَتجاهل tombstones
- **المشكلة**: rebuild_fts_index كان يُعيد إدراج deleted rows، search يَرجِع false positives.
- **الحل**: `WHERE deleted_at IS NULL` clause.
- **أين**: `database.py:3423-3438`.

### 2.8 DB-02 — Settings cache + generation
- **المشكلة**: `get()` يَضرب DB في كل استدعاء، callers يَخَزِّنون نتائج stale.
- **الحل**: in-process cache + generation counter، invalidation تحت write_lock.
- **أين**: `settings_db.py:74-150`.

### 2.9 DB-03 — Audit log transactional
- **المشكلة**: history_db.log كان يَفتح transaction منفصل، audit row sibling commit بدلاً من atomic companion.
- **الحل**: `conn` و `in_transaction=True` parameters.
- **أين**: `history_db.py:66-100`.

### 2.10 DB-09 — `check_same_thread=False`
- **المشكلة**: `close_all` من main thread لا يُمكنه إغلاق connections owned by worker threads → WAL never truncated.
- **الحل**: `check_same_thread=False` + write_lock يَضمن safety.
- **أين**: `database.py:604-621`.

### 2.11 DB-13 — WAL checkpoint busy detection
- **المشكلة**: post-checkpoint comparison بحجم الملف noisy، triggers spurious CRITICAL.
- **الحل**: قراءة `(busy, pages_log, pages_ckpt)` من PRAGMA result.
- **أين**: `database.py:730-783`.

### 2.12 DB-17 — NULL-id row warning latch
- **المشكلة**: لو DB تالف فيه NULL ids، الـ UI refresh يُكَرِّر الـ warning في كل تيك.
- **الحل**: `_warned_null_id_once` once-per-session flag.
- **أين**: `cases_db.py:33-36`.

### 2.13 BUG-01 — `conn = None` قبل try
- **المشكلة**: `rebuild_fts_index` لو `get_connection()` فشل، الـ except handler يَرفع UnboundLocalError بدلاً من propagate الأصلي.
- **الحل**: `conn = None` قبل try block.
- **أين**: `database.py:3414-3447`.

### 2.14 BUG-05 — Atomic FTS triggers swap
- **المشكلة**: DROP+CREATE الـ triggers في autocommit mode، فشل CREATE يَترك DB بدون triggers.
- **الحل**: لفّ في `atomic_ddl_transaction`.
- **أين**: `database.py:3478-3520`.

### 2.15 Issue 004 — PRAGMA foreign_keys taint
- **المشكلة**: لو `atomic_ddl_transaction` فشل في استعادة `PRAGMA foreign_keys=ON`، الاتصال يَبقى مع FK=OFF صامتاً.
- **الحل**: `_tainted` flag على wrapper، `get_connection` يَستبدله.
- **أين**: `database.py:80-83, 360-371, 477-498`.

### 2.16 Issue 006 — write_lock precondition assertion
- **المشكلة**: `_invalidate_cache` كان يَعتمد على docstring contract — "MUST be called while holding write_lock".
- **الحل**: debug-mode assertion في `is_debug_locks_enabled`.
- **أين**: `settings_db.py:97-131`.

### 2.17 R6-11 — Migration blocks ordering check
- **المشكلة**: مطور قد يُضيف migration block خارج الترتيب التصاعدي، يَكسر fresh installs.
- **الحل**: `_assert_migration_blocks_ascending()` warning في initialize.
- **أين**: `database.py:229-265`.

### 2.18 MAIN-15 — URL-encode في recovery paths
- **المشكلة**: Windows username يَحوي `%` يَكسر SQLite URI parsing → `_count_backup_cases` يُرجِع 0 → recovery prompt خاطئ.
- **الحل**: `urllib.parse.quote(...)` على المسارات.
- **أين**: `database.py:902-920, 952-967`.

### 2.19 F-007 — UI degradation event publishing
- **المشكلة**: FTS rebuild يَحدُث صامتاً، UI لا يَعرف.
- **الحل**: `event_bus.publish(DB_HEALTH_DEGRADED)` بعد rebuild.
- **أين**: `database.py:3362-3373`.

### 2.20 F-002 — Atomic unique index swap
- **المشكلة**: DROP+CREATE الـ unique index كان مفصول، crash بينهما = DB بدون unique protection.
- **الحل**: `atomic_ddl_transaction` + temp index swap.
- **أين**: `database.py:3554-3618`.

---

## 3. أهم الـ Fixes في الـ Repositories

### 3.1 F-21 — write_lock في data layer (cases_db._execute_update)
standalone mode يَأخذ نفس serialization كَ server mode.

### 3.2 F-15 — RLock للـ write_lock
server callers قد يَأخذ write_lock مرتين (في `_dispatch_sync` ثم في `cases_db.insert_case`).

### 3.3 F-04 — scope في validation
`_validate_case_fields` يَأخذ `scope` parameter لـ cross-workspace edits.

### 3.4 Batch 01 / Snake.md 2.1 — UPDATE + tombstone
`UPDATE ... AND deleted_at IS NULL` يَمنع save على tombstone.

### 3.5 Batch 02 / Snake.md 2.4-2.11 — tombstones في unique index و FTS
- Partial unique index `WHERE deleted_at IS NULL`.
- FTS trigger `cases_fts_au` يَحذف tombstones من FTS.

### 3.6 Batch 04 / Snake.md 2.5 — write_lock في كل writer (status_db، mapping_db، إلخ)
consistency: كل writer يَأخذ write_lock.

### 3.7 F-014 — rollback في status_db.add
على non-IntegrityError exceptions أيضاً.

### 3.8 Patch 1 #20 — Split count في status_db.delete
live vs tombstone counts.

### 3.9 F-19 — Lock-safe iteration للـ post-write hooks
snapshot under lock، iterate without lock.

### 3.10 HI-2 — Synchronous post-write hooks
بدلاً من async event_bus، hooks تَفعَل sync لمنع stale cache reads.

### 3.11 R7-1 — current_user / current_ip ContextVars
identity propagated عبر FastAPI middleware.

### 3.12 M-7 — SQL reserved words check
column_meta_db يَرفض reserved words.

### 3.13 F-07 — cleanup skip tracking
history_db tracks consecutive cleanup skips, alerts after 3.

### 3.14 R3-7 — uvicorn worker thread compatibility
موثَّق + tested.

---

## 4. أهم الـ Fixes في `write_lock.py`

### 4.1 F-9 — single shared write_lock
foundation للـ one-process architecture.

### 4.2 F-10 — Acquire داخل try
KeyboardInterrupt آمن.

### 4.3 F-11 — `WriteLockTimeout` exception
يَرفع بدلاً من silent False.

### 4.4 F-6 — Lock ordering contract
canonical chain documented.

### 4.5 hardening Phase 3 — Lock tracker
debug-mode validator.

---

## 5. ملخص

| الـ Module | عدد الـ markers الموثَّقة |
|-----------|------------------------|
| `database.py` | 37+ |
| `cases_db.py` | 10+ |
| `history_db.py` | 5+ |
| `settings_db.py` | 5+ |
| `column_meta_db.py` | 3+ |
| `status_db.py` | 3+ |
| `mapping_db.py` | 0 (لا markers — أبسط module) |
| `write_lock.py` | 5+ |

**إجمالي**: ~70+ marker موثَّق عبر الطبقة.

---

## 6. الخلاصة

- الـ Database layer مَرَّت بـ ~70+ إصلاح موثَّق.
- معظم الـ markers تأتي بـ comment تشرح المشكلة + الحل.
- بعض الـ fixes (F-005، F-001) معقَّدة جداً وتَدلّ على مشاكل عميقة في الـ design.
- الـ markers تَكون "audit trail" تاريخي ممتاز للـ codebase.
- pattern: عَلِّم كل fix بـ marker + اِشرَح في comment لتسهيل الـ archaeology لاحقاً.
- كثرة الـ markers في `database.py` تَدلّ على أنه أكثر ملف قَلَقاً + تَعديلاً.

# 05 — Schema Versions و Migrations

> **النطاق**: كيف يتطوّر الـ schema عبر الإصدارات؟ كيف تُطبَّق الـ migrations؟ ما الـ checklist لإضافة حقل جديد؟
> **الملف**: `modules/database.py`.
> **الدوال**: `initialize`, `_create_all_tables`, `_assert_migration_blocks_ascending`.

---

## 1. النموذج: PRAGMA user_version

`SQLite` يُتيح حفظ عدد صحيح يُسمَّى `user_version` داخل الـ DB header. التطبيق يستخدمه لمعرفة "أي إصدار schema هذا الـ DB؟":

```python
version: int = conn.execute('PRAGMA user_version').fetchone()[0]
```

**القيم**:
- `version = 0` → DB جديد، لم تُنشَأ الجداول بعد → ينفذ `_create_all_tables`.
- `version < CURRENT_SCHEMA_VERSION` → DB قديم → يطبّق migrations تصاعدية.
- `version == CURRENT_SCHEMA_VERSION` → DB حديث → لا شيء.
- `version > CURRENT_SCHEMA_VERSION` → DB من إصدار مستقبلي → يَرفع `RuntimeError` ويوقف الـ startup.

```python
# database.py:1646-1654
if version > CURRENT_SCHEMA_VERSION:
    raise RuntimeError(
        f'Database schema version {version} is newer than this application '
        f'supports (max: {CURRENT_SCHEMA_VERSION}). '
        f'Please update the application.'
    )
```

---

## 2. `CURRENT_SCHEMA_VERSION = 24` (database.py:226)

الإصدار الحالي للـ schema. أي تغيير يجب يَرفع هذا الرقم.

---

## 3. تسلسل `initialize()` (database.py:1569-...)

### 3.1 Reset shutdown flag
```python
_is_shutting_down = False  # في حال أن close_all() أُستُدعِيَ سابقاً (في tests)
```

### 3.2 Set `_db_path`
```python
_db_path = db_path if db_path is not None else DB_PATH
```

### 3.3 Split-brain Guard (2026-04-18)

```python
if (
    str(_db_path) != ':memory:'
    and _resolved.name == 'app.db'
    and _resolved.parent.name == 'data'
    and _resolved.parent.parent.name == 'Trademark'
):
    raise RuntimeError('Refusing to initialize DB at legacy project-folder path: ...')
```

**السبب**: قبل 2026-04-18، الـ dev mode كان يَفتح DB في `Trademark/data/app.db` (داخل project folder). هذا أدّى لـ "surgery on one DB while app reads another" (chaos). بعد التوحيد، `helpers.get_base_dir()` دائماً يُعيد LOCALAPPDATA. هذا الـ guard يَلتقط أي محاولة لـ bypass.

### 3.4 `_assert_migration_blocks_ascending()` — R6-11

```python
_assert_migration_blocks_ascending()
```

يفحص أن الـ `if version < N:` blocks في `initialize` **مرتَّبة تصاعدياً**. لو طوّر مطور أضاف v20 block قبل v18، الـ DB يطبّق v20 ثم v18 — احتمال كسر.

**الفحص يكون warning فقط، ليس هجوم**: لأن `if` (لا `elif`) يضمن fresh install يعمل بشكل صحيح بغضّ النظر عن الترتيب. لكن الترتيب الخاطئ في DBs قائمة **قد** ينتج عواقب غير مقصودة.

### 3.5 Integrity Check (database.py:1614-1644) — F-08

```python
integrity_result = conn.execute('PRAGMA quick_check').fetchone()
if integrity_result is None or integrity_result[0] != 'ok':
    raise RuntimeError(...)
```

- `PRAGMA quick_check` أسرع من `integrity_check` (يَتجاوز فحص الـ index consistency).
- يَكفي لرصد page-level corruption من power loss أو disk errors.
- F-08 fix: `quick_check` قد يُعيد `None` على ملفات شديدة التآكل — التعامل به كاستدعاء `[0]` كان يَرفع `TypeError` ويُمَرَّر صامتاً.
- الفشل = exit + رسالة "restore from backup".

### 3.6 Auto-backup قبل الـ Migration (database.py:1656-1674)

```python
if 0 < version < CURRENT_SCHEMA_VERSION:
    _backup_path = _db_path.parent / f'{_db_path.stem}_pre_migration_v{version}{_db_path.suffix}'
    _bak_raw = sqlite3.connect(str(_backup_path))
    conn.backup(_bak_raw)
```

قبل أي migration block، نأخذ نسخة احتياطية. لو الـ migration فشل، يُمكن recover من الـ pre-migration backup.

**الفشل في أخذ الـ backup = إيقاف التشغيل**: لا migration بدون backup.

### 3.7 الـ Migration Blocks (database.py:1676-...)

سلسلة `if version < N:` blocks تصاعدية، كل واحدة تُنفّذ التغييرات للـ schema بين الإصدارات.

---

## 4. سجل الـ Migrations الـ 24

| الإصدار | السطر | الموجز | تفاصيل |
|---------|------|--------|---------|
| **v1** | 1676 | First run | `_create_all_tables(conn)` |
| **v2** | 1680 | Status name fix | `UPDATE status_types SET name='Ongoing' WHERE LOWER(name)='ongoing'` |
| **v3** | 1726 | History retention setting | `INSERT INTO app_settings ('history_retention_days', '365', ...)` |
| **v4** | 1742 | Unique index على cases | `CREATE UNIQUE INDEX idx_cases_unique ON cases(LOWER(TRIM(mark_text)), COALESCE(LOWER(TRIM(app_no)),''), COALESCE(LOWER(TRIM(country)),''))` (legacy COALESCE form) |
| **v5** | 1771 | History changed_at index | `CREATE INDEX idx_history_changed_at ON history_log(changed_at)` |
| **v6** | 1778 | FTS5 trigram + triggers | `CREATE VIRTUAL TABLE cases_fts USING fts5(mark_text, app_no, owner_name, tokenize='trigram')` + 3 triggers (ai/ad/au). DB-01 FIX: gate على وجود `owner_name`. |
| **v7** | 1830 | Fix FTS5 triggers for content-bearing | DROP + recreate triggers `cases_fts_ad`, `cases_fts_au` |
| **v8** | 1851 | (skipped — superseded by v9) | logger.info فقط |
| **v9** | 1855 | **Cases redesign** | atomic_ddl_transaction. DROP FTS, ALTER TABLE RENAME, CREATE new schema with 24 columns + CHECK exp_date, INSERT shared cols. |
| **v10** | 1993 | column_meta table | `CREATE TABLE column_meta (column_name PK, display_name, column_type, essential_role, sort_order, is_visible)`. Seeded with 5 canonical columns (mark_text, exp_date, app_no, country, logo). |
| **v11** | 2044 | Remove NOT NULL/CHECK | atomic_ddl_transaction(foreign_keys_off=True). Rebuild cases without `NOT NULL` on mark_text and `CHECK exp_date`. |
| **v12** | 2152 | Performance indexes | `idx_notification_case`, `idx_history_type_date`, `idx_history_changed_at`, `idx_column_meta_role` (UNIQUE partial). |
| **v13** | 2187 | Smarter indexes | DROP `idx_exp_date_na` → CREATE `idx_cases_na_only ON cases(id) WHERE exp_date_is_na = 1` (partial). + `idx_cases_status_deadline ON cases(status_id, exp_date)`. |
| **v14a** | 2211 | status_types COLLATE NOCASE | atomic_ddl_transaction(foreign_keys_off=True). Rebuild status_types with `name TEXT UNIQUE NOT NULL COLLATE NOCASE`. |
| **v14b** | 2244 | history_log composite | DROP `idx_history_case` → CREATE `idx_history_case_date ON history_log(case_id, changed_at DESC)` |
| **v15** | 2257 | notify pending partial index | `CREATE INDEX idx_cases_notify_pending ON cases(exp_date) WHERE notified_today = 0`. F-002 fix: نُقل من بعد v18 لاستعادة ascending order. |
| **v16** | 2278 | scope column | `ALTER TABLE cases ADD COLUMN scope TEXT NOT NULL DEFAULT 'trademarks'`. + `idx_cases_scope`. Backfill defensive. |
| **v17** | 2311 | column_meta scope-aware | atomic_ddl_transaction. Rebuild column_meta with `id PK + scope + UNIQUE(scope, column_name)`. Tag existing rows scope='trademarks'. Seed law scope by cloning trademarks. |
| **v18** | 2442 | (large block — قراءة لاحقة) | — |
| **v19** | 2541 | (قراءة لاحقة) | — |
| **v20** | 2556 | (قراءة لاحقة) | — |
| **v21** | 2581 | Soft-delete: deleted_at | `idx_cases_deleted_at` partial index على `WHERE deleted_at IS NULL`. تُحوّل `idx_cases_unique` إلى partial form يَتجاهل tombstones. |
| **v22** | 2669 | (قراءة لاحقة) | — |
| **v23** | 2705 | (قراءة لاحقة) | — |
| **v24** | 2724 | Cleanup column_meta canonical reduction | يُنظّف 12 column من column_meta (continent, registration_office, classes, ...) لتقتصر على 5 canonical. |

> **ملاحظة**: التقارير 18-22 تحتاج قراءة إضافية للكود لكتابتها بدقة. سأُحَدّث هذا الجدول عند قراءتها.

---

## 5. الجداول المُنشَأة في `_create_all_tables` (database.py:3112-)

| الجدول | الغرض | الإصدار الذي أُنشئ فيه |
|--------|------|-------------------------|
| `status_types` | Statuses (Ongoing, Expired, Abandoned, ...) | v1 |
| `cases` | القضايا — جدول رئيسي | v1 (مُعاد بناؤه v9, v11) |
| `app_settings` | Key-value config app-wide | v1 |
| `notification_log` | سجل الإشعارات المُرسَلة | v1 |
| `history_log` | تغييرات على القضايا (audit trail) | v1 |
| `column_mappings` | Excel column → cases column mapping | v1 |
| `notification_dead_letter` | Dead letter queue للإشعارات الفاشلة | v22? |
| `column_meta` | Dynamic column metadata (per scope) | v10 (مُعاد بناؤه v17) |
| `cases_fts` | FTS5 virtual table | v6 (مُعاد بناؤه v9, v11) |

### 5.1 الفهارس المُنشَأة في `_create_all_tables`

```sql
CREATE INDEX idx_exp_date          ON cases(exp_date);
CREATE INDEX idx_status_id         ON cases(status_id);
CREATE INDEX idx_cases_na_only     ON cases(id) WHERE exp_date_is_na = 1;        -- partial
CREATE INDEX idx_cases_status_deadline ON cases(status_id, exp_date);            -- composite
CREATE INDEX idx_notification_date ON notification_log(sent_at);
CREATE INDEX idx_notification_case ON notification_log(case_id);
CREATE INDEX idx_history_case_date ON history_log(case_id, changed_at DESC);     -- composite
CREATE INDEX idx_history_changed_at ON history_log(changed_at);
CREATE INDEX idx_history_type_date ON history_log(change_type, changed_at DESC); -- composite
CREATE INDEX idx_history_case_snapshot ...                                        -- (line 3270)
CREATE INDEX idx_cases_notify_pending ON cases(exp_date) WHERE notified_today=0; -- partial
CREATE INDEX idx_cases_scope       ON cases(scope);
CREATE INDEX idx_cases_deleted_at  ...                                            -- partial
CREATE INDEX idx_dead_letter_added_at ...
```

> **استراتيجية الـ indexing**:
> - **Composite** للـ queries التي تَجمَع بين عمودين (status + deadline).
> - **Partial** للحالات الشائعة فقط (notified_today=0, deleted_at IS NULL).
> - **Functional** للـ unique على `LOWER(TRIM(...))`.

---

## 6. الـ Migration Checklist (مذكور في الكود — database.py:1685-1724)

عند إضافة حقل جديد لـ cases:

### Step 1 — `database.py`
- a) `if version < N: ALTER TABLE cases ADD COLUMN ...`
- b) `CURRENT_SCHEMA_VERSION = N`
- c) `logger.info('Schema migrated to version N')`

### Step 2 — `cases_db.py`
- a) أضف اسم الحقل إلى `_ALLOWED_CASE_FIELDS` frozenset.
- b) `import_writer.py` يَرِث تلقائياً.

### Step 3 — `import_validator.py`
- a) لو text بسيط: أضف إلى `_SIMPLE_TEXT_FIELDS`.
- b) لو date: أضف معالجة في `_process_date_field()`.
- c) لو خاص: أضف قسم في Stage 2 row-processing loop.

### Step 4 — `record_form.py`
- a) أضف widget للمدخل.
- b) تأكَّد من `_collect_fields()` يجمعه.

### Step 5 — UI (اختياري)
- table_widget يَبني الأعمدة ديناميكياً من `column_meta_db.get_all()`.
- main_window: لا حاجة عادةً.
- ⚠️ الـ legacy `ui/main_window.py` مُحذوف (F-007). **لا تَعِد إنشاءه**.

> **تحذير**: حقل ليس في `_ALLOWED_CASE_FIELDS` يُسقَط صامتاً بـ `_prepare_insert_fields()` في `import_writer.py` — لا خطأ، لا warning.

---

## 7. أنماط الـ Migrations المُلاحَظة

### 7.1 ALTER TABLE ADD COLUMN (المُفَضَّل)
- v3, v16: ALTER TABLE ADD COLUMN.
- آمن، عكسي، لا يَفقد بيانات.

### 7.2 CREATE INDEX IF NOT EXISTS
- v4, v5, v12, v13, v15: إنشاء فهارس.
- آمن جداً، لا يَلمس بيانات.

### 7.3 Table Rebuild (rename → create → copy → drop)
- v9, v11, v14a, v17: إعادة بناء جدول.
- يَستخدم `atomic_ddl_transaction(foreign_keys_off=True)`.
- يَتطلَّب: حفظ rows → إنشاء جدول جديد → INSERT SELECT → drop القديم → rename → recreate indexes/triggers.

### 7.4 Conditional Migrations
- v6: لو `owner_name` لا يوجد → استخدم `''` بدلاً.
- v9: لو `row_count == 0` → DROP وأعد إنشاء، وإلا rename.

### 7.5 Idempotent Migrations (`IF NOT EXISTS`)
- معظم CREATE TABLE/INDEX لها `IF NOT EXISTS` → آمن لإعادة التشغيل.

### 7.6 Defensive Migrations
- v6, v9, v11, v14a, v14b: مغلَّفة في try/except — حتى لو فشلت، startup يكمل بـ warning.
- v6, v9 خصوصاً للـ FTS: لو SQLite لا يدعم trigram، الـ migration يَفشل بـ warning ويعمل LIKE fallback.

---

## 8. ما يَحدُث بعد كل الـ migrations (database.py:_post_migrations)

> الكود يَفحَص بعد كل الـ migration blocks، يستدعي helpers مثل `rebuild_unique_index`, `rebuild_fts_index`, `rebuild_dynamic_indexes`. هذه تُفصَّل في تقرير 09.

---

## 9. ملاحظات على التصميم

### 9.1 Forward-only migrations
لا توجد downgrade migrations. لو user يَرغَب بـ downgrade، يَجب يَستعيد من backup.

### 9.2 الـ versioning خطّي 1 → 24
لا branches. لا multiple parallel migrations. كل DB يَمرّ بنفس السلسلة.

### 9.3 الـ `if` (لا `elif`)
كل block `if version < N:` مستقل — fresh install يطبّق كل blocks بترتيب. هذا يَجعَل ترتيب الكتابة أقل خطورة.

### 9.4 Pre-migration backup إجباري
قبل أي migration block، نسخة احتياطية. نقطة قوة كبيرة.

### 9.5 R6-11 warning
`_assert_migration_blocks_ascending` يَرصُد out-of-order blocks — يطبع warning، لا يكسر.

### 9.6 حجم `initialize()` ضخم (~1500 سطر)
كل الـ migrations في دالة واحدة. يَجعَل القراءة صعبة، لكن يُسهّل التتبع التاريخي.

---

## 10. الخلاصة

- النموذج: `PRAGMA user_version` + `if version < N:` blocks.
- 24 إصدار حتى الآن.
- 4 جداول رئيسية + cases_fts + column_meta + notification_dead_letter + ...
- Pre-migration backup إجباري.
- 4 patterns: ALTER ADD COLUMN، CREATE INDEX، TABLE REBUILD، CONDITIONAL.
- atomic_ddl_transaction للـ rebuilds (تُفصَّل في 06).
- forward-only، linear، defensive.
- Migration Checklist موثَّق داخل الكود.
- تحتاج تقرير منفصل للـ migrations 18-22 بقراءة عميقة للكود.

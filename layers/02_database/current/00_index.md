# 00 — فهرس تقارير طبقة Database (الوضع الحالي)

> **حالة هذا المجلد**: توثيق طبقة Database كما هي مكتوبة الآن في المشروع.
> **المصدر الأول**: الكود الحالي (`Trademark/modules/database.py` + `*_db.py` + `utils/write_lock.py`).
> **المنهج**: لكل ادعاء دليل من الكود — رقم سطر، اسم دالة، أو نص حرفي.
> **القاعدة**: لا تخمين، لا افتراضات، لا تسرّع.

---

## 1. نطاق الدراسة (Scope)

ما يدخل في هذه الطبقة (محتوى التقارير):

| الملف | الأسطر | الدور |
|------|--------|------|
| `modules/database.py` | 3,760 | Engine: connection management + schema + migrations + recovery + FTS + rebuilds |
| `modules/cases_db.py` | 2,404 | Repository: قضايا (insert/update/delete/query) |
| `modules/settings_db.py` | 684 | Repository: app_settings + colors |
| `modules/status_db.py` | 306 | Repository: status_meta |
| `modules/history_db.py` | 766 | Repository: case_history + activity_log |
| `modules/column_meta_db.py` | 1,155 | Repository: column_meta (الأعمدة الديناميكية) |
| `modules/mapping_db.py` | 102 | Repository: mapping persistence |
| `utils/write_lock.py` | 384 | Concurrency primitive (process-wide writer serialization) |

**الإجمالي**: ~9,561 سطر كود ضمن الطبقة.

ما يخرج عن هذه الطبقة لكنه يستهلكها (يُغطّى في تقارير "Consumers"):
- `main.py` — يستدعي `initialize`, `close_all`, `check_recovery_needed`, `restore_from_backup`.
- `server/rpc_app.py` — يستهلك Repos + write_lock.
- `modules/import_writer.py`, `modules/import_validator.py`, `modules/logic.py`, `modules/case_service.py`, `modules/scheduler.py`, `modules/notifier.py`.
- `ui/redesign/main_window.py` و عدة ملفات UI أخرى — تستهلك Repos مباشرة (كسر حدود).
- `tests/test_*` — تختبر السلوك.

---

## 2. خريطة التقارير

التقارير منظَّمة على شكل **بناء تصاعدي**: من المحرك (Engine) إلى Repositories إلى Consumers إلى Issues.

### القسم أ — المحرك (Engine)

| التقرير | المحتوى |
|---------|---------|
| [01_overview.md](01_overview.md) | نظرة كلية + الهيكل + لماذا هذه الطبقة |
| [02_engine_connection_management.md](02_engine_connection_management.md) | `_ConnectionWrapper`, `get_connection`, `close_all`, `reopen` |
| [03_engine_threading_model.md](03_engine_threading_model.md) | thread-local + WeakSet + `_cleanup_dead_connections` |
| [04_engine_timeouts.md](04_engine_timeouts.md) | `_resolve_connection_timeout` + clamping |

### القسم ب — Schema و Migrations

| التقرير | المحتوى |
|---------|---------|
| [05_schema_versions_and_migrations.md](05_schema_versions_and_migrations.md) | `CURRENT_SCHEMA_VERSION = 24` + سلسلة الـ migrations |
| [06_atomic_ddl_transactions.md](06_atomic_ddl_transactions.md) | `atomic_ddl_transaction` context manager |
| [07_pragmas_and_journal_mode.md](07_pragmas_and_journal_mode.md) | PRAGMAs + WAL + foreign_keys + busy_timeout |

### القسم ج — البحث + الفهارس + التحسين

| التقرير | المحتوى |
|---------|---------|
| [08_full_text_search_fts.md](08_full_text_search_fts.md) | FTS5 + `is_fts_available` + `is_fts_error` + `fts_retry` |
| [09_rebuild_operations.md](09_rebuild_operations.md) | `rebuild_fts_index`, `rebuild_unique_index`, `optimize_database` |

### القسم د — الاستعادة وحماية البيانات

| التقرير | المحتوى |
|---------|---------|
| [10_crash_recovery_and_restore.md](10_crash_recovery_and_restore.md) | `check_recovery_needed`, `restore_from_backup`, `_do_restore_from_backup`, `.broken_*` |

### القسم هـ — Repositories

| التقرير | المحتوى |
|---------|---------|
| [11_repository_cases_db.md](11_repository_cases_db.md) | cases_db.py: insert/update/delete/query/batch + `_execute_update` + caching |
| [12_repository_settings_db.md](12_repository_settings_db.md) | settings_db.py: app_settings + get/set/get_int/get_color |
| [13_repository_status_db.md](13_repository_status_db.md) | status_db.py: status_meta + insert_defaults |
| [14_repository_history_db.md](14_repository_history_db.md) | history_db.py: case_history + activity_log |
| [15_repository_column_meta_db.md](15_repository_column_meta_db.md) | column_meta_db.py: الأعمدة الديناميكية لكل scope |
| [16_repository_mapping_db.md](16_repository_mapping_db.md) | mapping_db.py: persistence للـ mapping من Excel |

### القسم و — Concurrency

| التقرير | المحتوى |
|---------|---------|
| [17_concurrency_write_lock.md](17_concurrency_write_lock.md) | `write_lock` global RLock + lock ordering + `try_acquire` + `WriteLockTimeout` |

### القسم ز — Consumers

| التقرير | المحتوى |
|---------|---------|
| [18_consumers_inside_modules.md](18_consumers_inside_modules.md) | من يستخدم DB من `modules/`: scheduler, notifier, case_service, import_*, logic |
| [19_consumers_outside_server_ui.md](19_consumers_outside_server_ui.md) | من يستخدم DB من `server/` و `ui/` (الـ UI يكسر الحدود) |

### القسم ح — Issues و Health

| التقرير | المحتوى |
|---------|---------|
| [20_boundary_violations.md](20_boundary_violations.md) | أين تتجاوز الـ DB حدودها / أين تتجاوزها غيرها |
| [21_known_issues_active.md](21_known_issues_active.md) | مشاكل حالية معروفة (لم تُحلّ بعد) |
| [22_known_issues_fixed.md](22_known_issues_fixed.md) | bugs أُصلحت تاريخياً (markers F-NNN, R-N, MAIN-NN, SRV-NN, ...) |
| [23_strengths.md](23_strengths.md) | نقاط القوة في الطبقة الحالية |
| [24_weaknesses.md](24_weaknesses.md) | نقاط الضعف الجوهرية |

### القسم ط — Behavioral Deep-Dives (مستوى السلوك، لا الكود)

| التقرير | المحتوى |
|---------|---------|
| [25_cases_db_behaviors.md](25_cases_db_behaviors.md) | السلوكيات المتقدمة لـ cases_db: filter system، enrichment، notifications، soft-delete lifecycle، batch ops |
| [26_column_meta_dynamic_behaviors.md](26_column_meta_dynamic_behaviors.md) | السلوكيات الديناميكية لـ column_meta: add/delete/role، scope behavior، F-017 atomic snapshot، DB-07 compensating rollback |
| [27_import_pipeline_db_view.md](27_import_pipeline_db_view.md) | import_writer + import_validator من زاوية DB: CR-01 atomicity، duplicate rules، F-017 generation guard، تَجاوز Repos |
| [28_migrations_v18_to_v24.md](28_migrations_v18_to_v24.md) | migrations المتأخرة: v18 column_meta repair، v19 IP audit، v20 soft delete، v21 Snake.md fixes، v22 dead letter، v23 superseded، v24 canonical reset |

### القسم ي — Preservation Summary (الـ Master Reference)

| التقرير | المحتوى |
|---------|---------|
| [29_database_current_preservation_summary.md](29_database_current_preservation_summary.md) | **الخلاصة المركَّزة**: ما الذي يجب ألاّ يضيع من Database عند كتابة `future/` — invariants، concurrency contracts، recovery، business rules، patterns، anti-patterns، bugs تاريخية |

---

## 3. ترتيب القراءة المقترح

### للقارئ الذي يريد فهماً كاملاً
اقرأ بالترتيب الرقمي 01 → 28.

### للقارئ الذي يبحث عن مشكلة محددة
- **"لماذا الـ DB بطيء على الشبكة؟"** → 07 (PRAGMAs/WAL) + 17 (write_lock) + 24 (weaknesses).
- **"كيف تعمل الـ migrations؟"** → 05 + 06 + 28.
- **"أين كسور الحدود؟"** → 20.
- **"كيف يحدث الـ recovery من crash؟"** → 10.
- **"ما الـ bugs التي حُلّت سابقاً؟"** → 22.
- **"كيف يعمل soft delete + Undo؟"** → 25 §3 + 28 §3 (v20-v21).
- **"ما السلوكيات الـ load-bearing في notifications؟"** → 25 §4.
- **"كيف يَعمل dynamic schema (column_meta)؟"** → 15 + 26.
- **"كيف يَعمل import وما ضماناته؟"** → 27.

### للقارئ الذي يريد كتابة طبقة DB جديدة (في `future/`)
**ابدأ بـ 29** — الـ Preservation Summary المركَّزة.
ثم: 01 (نظرة عامة) → 23 (strengths) → 24 (weaknesses) → 20 (boundary violations) → 25-28 (behavioral deep-dives).
كمراجع تفصيلية: 02-19، 21-22 حسب الحاجة.

---

## 4. اصطلاحات التوثيق

داخل كل تقرير، نلتزم بـ:

- **روابط للكود**: نشير إلى الملف والسطر بصيغة `database.py:426` (يمكن النقر عليها).
- **الأسماء الحرفية**: أسماء الدوال/الكلاسات/المتغيرات بـ `code style`.
- **الأدلة**: لا ادعاء بدون اقتباس مباشر، رقم سطر، أو إشارة لـ marker موثَّق في الكود.
- **Markers الموجودة في الكود**:
  - `F-NNN` — fix marker (مثلاً F-001, F-005, F-016).
  - `R-N` / `R3-7` — review marker.
  - `MAIN-NN` — main.py-related fix.
  - `SRV-NN` — server-related fix.
  - `D-NN` — design decision.
- **التنويه**: أي ادعاء غير مدعوم بدليل يُسمَّى صراحةً "ملاحظة بدون تأكيد".

---

## 5. حالة التقارير

| التقرير | الحالة |
|---------|--------|
| 00_index | ✅ مكتمل |
| 01_overview | ✅ مكتمل |
| 02_engine_connection_management | ✅ مكتمل |
| 03_engine_threading_model | ✅ مكتمل |
| 04_engine_timeouts | ✅ مكتمل |
| 05_schema_versions_and_migrations | ✅ مكتمل |
| 06_atomic_ddl_transactions | ✅ مكتمل |
| 07_pragmas_and_journal_mode | ✅ مكتمل |
| 08_full_text_search_fts | ✅ مكتمل |
| 09_rebuild_operations | ✅ مكتمل |
| 10_crash_recovery_and_restore | ✅ مكتمل |
| 11_repository_cases_db | ✅ مكتمل |
| 12_repository_settings_db | ✅ مكتمل |
| 13_repository_status_db | ✅ مكتمل |
| 14_repository_history_db | ✅ مكتمل |
| 15_repository_column_meta_db | ✅ مكتمل |
| 16_repository_mapping_db | ✅ مكتمل |
| 17_concurrency_write_lock | ✅ مكتمل |
| 18_consumers_inside_modules | ✅ مكتمل |
| 19_consumers_outside_server_ui | ✅ مكتمل |
| 20_boundary_violations | ✅ مكتمل |
| 21_known_issues_active | ✅ مكتمل |
| 22_known_issues_fixed | ✅ مكتمل |
| 23_strengths | ✅ مكتمل |
| 24_weaknesses | ✅ مكتمل |
| 25_cases_db_behaviors | ✅ مكتمل |
| 26_column_meta_dynamic_behaviors | ✅ مكتمل |
| 27_import_pipeline_db_view | ✅ مكتمل |
| 28_migrations_v18_to_v24 | ✅ مكتمل |
| 29_database_current_preservation_summary | ✅ مكتمل |

**كل التقارير الـ 30 مكتملة (00-29).**

> **ملاحظة**: التقارير 25-28 تَستكمل الفجوات السلوكية في 11/15 ولا تُلغيها — اقرأ 11 ثم 25، 15 ثم 26.
> التقرير 29 = الـ master preservation reference، يُلَخِّص كل ما لا يَجوز ضياعه عند كتابة `future/`.

---

## 6. ما لا يدخل في هذا المجلد

- **future/**: التصميم المستقبلي للطبقة — مكانه `02_database/future/`، يأتي بعد إنجاز `current/` كاملاً.
- **قرارات تنفيذية لطبقات أخرى**: تذهب لمجلداتها.
- **قرارات تقنية مستقبلية** (PostgreSQL، gRPC، إلخ): لا تدخل هنا — `current/` يصف ما هو موجود فقط.

---

> هذا الفهرس قابل للتحديث عند ظهور تقارير فرعية مفيدة لم نتوقعها.

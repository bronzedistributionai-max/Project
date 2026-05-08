# 25 — cases_db: السلوكيات والقواعد التي يجب أن تنتقل للمستقبل

> **الغرض**: استكمال 11 — هذا التقرير يَركّز على **السلوك**، القواعد، الضمانات، الحالات الخاصة، والكسور الحدودية، لا على شرح الكود.
> **النطاق**: الـ filter system، الـ enrichment، notifications، soft-delete lifecycle، batch ops.

---

## 1. الـ Filter System (`get_filtered`)

### 1.1 الفلاتر المدعومة (مفهومياً)

| الفلتر | السلوك |
|--------|--------|
| `status_id` / `status_ids` (int / list) | match مباشر على status_id |
| `status_name` / `status_names` | **STRICT**: JOIN على status_types — يَستثني `status_id IS NULL` تلقائياً |
| `no_status` | يَخلط مع status_name؟ لا — مستقلّ، يَطلب unassigned فقط |
| `country` / `search_country` | exact match أو LIKE |
| `search` | FTS5 trigram لو متاح + ≥3 حرف، وإلا LIKE fallback |
| `exp_date_is_na` | 0 لاستثناء، 1 لإظهار N/A فقط |
| `exp_date_from` / `exp_date_to` | date range على الـ deadline column |
| `column_values` (dict[col, list]) | per-column IN، `None` في القائمة = NULL OR empty |
| `column_date_ranges` (dict[col, (from, to, include_blank)]) | date BETWEEN لكل عمود |

### 1.2 ضمانات يجب الحفاظ عليها

#### (أ) **Soft-delete invisibility** — `cases.deleted_at IS NULL` يُحقَن دائماً كأول شرط.
- **سبب**: tombstones يَجب ألاّ تَظهر في أي قراءة user-facing.
- **اختبار**: إزالته يَكشف tombstones في كل filter — regression خطير.

#### (ب) **STRICT status_name semantics**
- لو `status_name='Active'`، الـ NULL status_ids مُسْتَثْناة.
- للحصول على unassigned، استخدم `no_status=True` (متبادل).

#### (ج) **column_values: `None` = "(Blank)" bucket**
- `{'country': ['US', None]}` يَعني "US OR (NULL OR empty)".
- مَعنى مزدوج للـ NULL: يُعتبَر مساوياً لـ empty string في قراءات المستخدم.

#### (د) **Cross-scope fail-closed (F-018)**
- لو `scope='*'` مع `column_values` أو `column_date_ranges` → `DatabaseError` فوري.
- **السبب**: نفس الـ role قد يَكون مَعَيَّناً لـ physical column مختلف عبر workspaces.
- لا fallback، لا silent broaden — fail loud.

#### (هـ) **Cross-scope search expansion (F-010)**
- في `scope='*'`، الـ search يَجمَع كل الـ trademark/app columns عبر VALID_SCOPES → OR clause موسَّع.
- **السبب**: search هو الأداة الرئيسية للمستخدم — fail-broaden أفضل من fail-closed.

#### (و) **FTS5 minimum length = 3**
- trigram tokenizer يَكسر النص إلى trigrams. أقل من 3 = صفر matches.
- الـ search يَنزل تلقائياً إلى LIKE لو `< 3` أو FTS غير متاح.

#### (ز) **printable filter للـ FTS query**
- `''.join(c for c in filters['search'] if c.isprintable())` — يَمنع NULL bytes / control chars من كسر FTS.

### 1.3 الكسور الحدودية في `get_filtered`

- `column_values` و `column_date_ranges` تُتَحقَّق ضد `column_meta_db.get_allowed_fields(target_scope)` — لو column خارج القائمة → DatabaseError. هذا حماية ضد SQL injection حتى داخل API الـ trusted.
- `status_name` ك virtual column في `column_values` — يُتَرجَم إلى `status_types.name IN (...)` + `OR status_id IS NULL` لـ blanks.
- في single-scope، الـ SQL fast path (julianday) يَعمل على الـ deadline column. في cross-scope، fast path مُعَطَّل + ORDER BY `cases.id`.

---

## 2. Enrichment (`_build_enriched_cases`) — L-1 Fix

### 2.1 الحالة قبل L-1
كان يَستخدم **active scope's deadline column** لكل rows. النتيجة:
- rows من scope غير-active كانت تُصَنَّف N/A بصمت (لأن الـ column لا يوجد فيها).
- notification scheduler كان يَفقد نصف cases.

### 2.2 السلوك بعد L-1
1. يَجمَع كل scopes الموجودة في الـ row set.
2. يَبني `{scope: deadline_column}` map من `column_meta_db.get_essential_mapping(scope)` لكل scope.
3. لكل row، يَستخدم الـ column من scope الـ row نفسه.
4. SQL fast path (`_sql_days_remaining` من julianday) يُسْتَعْمَل **فقط** عندما:
   - `single_scope` مُعَيَّن من الـ caller (يَضمن أن SQL استَخدَم column واحد)، **و**
   - `row_scope == single_scope` (الـ row من نفس الـ scope).
5. وإلا — يَنزل إلى Python: `to_date(clean_deadline(...))` ثم `days_remaining(...)`.

### 2.3 Computed fields المُعَزَّزة لكل row

- `days_remaining`: `int` أو `None` (لو N/A أو بدون deadline أو parsing فشل).
- `deadline_status`: من `utils.deadline_status.classify` بـ thresholds من `logic.py`.
- `exp_date_invalid`: `True` لو parsing الـ deadline فشل.
- `status_name`, `status_color`, `is_monitored`: من JOIN.

### 2.4 ضمانات

- **fallback إلى active scope's deadline column** للـ rows التي scope-ها NULL (legacy data).
- thresholds من `logic._get_thresholds()` — له fallback إلى defaults لو DB غير متاح، لا يَرفع أبداً.
- `_warned_invalid_deadline` set مَحدود بـ 10,000 لـ memory bound.
- DB-17: NULL-id row warning latch مرة في الـ session.

### 2.5 ME-10
لا تَخزّن `None` في dedup set — يُلَوّث lookups لأي row بدون id.

---

## 3. Soft-Delete Lifecycle

### 3.1 المراحل

```
INSERT → live (deleted_at IS NULL)
  ↓ delete_case
soft-deleted (deleted_at = timestamp)
  ↓ undelete_case (within retention window)        [path A]
  ↓ purge_old_deletions (after retention_days)     [path B]
live again                                          hard delete
```

### 3.2 ضمانات الـ delete_case

- **Snapshot for Undo**: يَرجع dict كامل قبل الـ tombstone — caller يَعرض Undo toast بـ replay.
- **Idempotent**: delete على row مُسَوْف-deleted = no-op، يَرجع `None` (caller لا يَعرض Undo).
- **ME-8**: delete على row مفقود = `DatabaseError`.
- **DB-16**: SELECT + UPDATE في `BEGIN IMMEDIATE` — snapshot يُطابق exactly الـ row المُسَوْف-deleted.
- **DB-05**: audit row في نفس الـ tx — كل path (UI/RPC/script) يُنتج history entry.
- **BUG-02**: لو audit fails، الـ delete يُلْفَظ معه — legal-compliance gap closed.
- **PU-9**: drop case_id من `_warned_invalid_deadline` — لو SQLite recycles الـ rowid.

### 3.3 ضمانات الـ undelete_case

- يَعود `False` لو الـ id غير معروف أو ليس soft-deleted (لا exception).
- **DB-06**: audit row في نفس الـ tx (`__restored__`).
- **BUG-03**: audit failure → rollback الـ undelete.

### 3.4 ضمانات الـ purge_old_deletions

- **Default retention 30 days** — ضمن الـ Undo window.
- **Negative retention rejected** (SQLite يَقلب signs بصمت في `datetime('now', '--5 days')`).
- **BEGIN IMMEDIATE wrapping SELECT + DELETE** (Batch 01/2.3) — يَمنع race مع undelete out-of-process.
- **Belt-and-braces**: re-assert `deleted_at IS NOT NULL` في DELETE — لو undelete سَلِّمَت من SELECT، الـ DELETE لا يَأخذها.
- **DB-10 scope filter**: optional. الـ scheduler يَمَرّ `scope=None` (purge all)، الـ UI button يَمرّ `scope=active` لتقييد.
- **Returns ids**: caller (scheduler) يَستخدمها لـ cleanup attachment folders.

### 3.5 `get_all_ids_including_tombstoned` — F-014 الحرج

- **DO NOT** add `deleted_at IS NULL`. تُستَخدَم في `file_manager.cleanup_orphaned_folders` لـ reconciliation.
- لو الـ filter ضَافَ، orphan-cleanup يَحذف folders لـ tombstones داخل Undo window → فقدان مرفقات user.
- **invariant load-bearing**: اسم الدالة نفسه يُذَكِّر بأن tombstones included.

### 3.6 delete_cases_batch (Batch 02 / 2.8)

- audit INSERTs في نفس `BEGIN IMMEDIATE` كَ UPDATE — atomic.
- audit failure → rollback (deliberate contract change من "audit best-effort").
- rows already soft-deleted تُتَجاوز — `rowcount` = newly soft-deleted فقط.

---

## 4. Notifications System

### 4.1 الـ Lifecycle اليومي

```
00:00:00 → atomic_reset_notified  (notified_today = 0 لكل live cases)
… طوال اليوم → check cycles → mark_notified_batch (notified_today = 1)
                            → user يرى الإشعارات
00:00:00 next day → reset مرة أخرى
```

### 4.2 ضمانات `mark_notified_batch` — CRITICAL INVARIANT F-011

- **WHERE-clause MUST include `AND deleted_at IS NULL`**.
- **All-or-nothing**: لو rowcount != len(batch) لأي chunk → rollback كامل + DatabaseError.
- **PU-10 early break**: لو chunk فشل، الـ loop يَخرج فوراً — لا I/O زائد.
- **chunked**: 900 لكل batch (تحت SQLite 999-variable limit).
- **DB-02**: write_lock قبل BEGIN IMMEDIATE — يَحفظ الـ canonical lock chain.
- **التداعيات لو الـ filter يَضيع**: tombstones يُعَدّون كَ matches → rowcount = len(batch) → الـ rollback path لا يَفجَر → الـ scheduler يَرسل notifications لـ deleted cases.

### 4.3 ضمانات `mark_notified` (single)

- ME-7: rowcount=0 → DatabaseError (deleted أو missing).
- F-011: نفس deleted_at filter.
- DB-02: write_lock.

### 4.4 ضمانات `unmark_notified_batch` (C-1 rollback)

- يُسْتَخدَم لو queue full بعد mark.
- **F-005**: لا تَلمس `last_notified` — قيمة "اليوم" مقبولة (cumulative history لا يُمَسَح).
- لا rowcount check (best-effort rollback).

### 4.5 ضمانات `atomic_reset_notified`

- **F-12 / Batch 07**: يُمكن نداؤها من non-main thread (write_lock self-acquired).
- **SCH-01 idempotent guard**: SELECT LAST_RESET_DATE INSIDE BEGIN IMMEDIATE — لو already reset لهذا اليوم → skip.
- **Batch 01 / 2.9**: tombstones untouched — `WHERE deleted_at IS NULL` على UPDATE.
- **DB-14 UPSERT**: `ON CONFLICT(key) DO UPDATE SET value = excluded.value` — لو insert_defaults فشل، الـ row موجود.
- **Lock chain**: write_lock → _cycle_lock → BEGIN IMMEDIATE.
- **H-1**: clear `_dead_letter` و `_warned_invalid_deadline` **بعد** commit (rollback لو cleared قبل commit يُفقد dead letters صامتاً).

### 4.6 الـ notification queue concurrency

- `_cycle_lock` (RLock في `cases_db`) يُسلسَل بين midnight reset والـ check cycle.
- **بدون cycle_lock**: cycle يَبدأ قبل midnight ويَنتهي بعدها → marks تُطَبَّق على اليوم الجديد (مفقودة من اليوم الحالي) أو تَضيع.

---

## 5. Batch Update Field

### 5.1 ضمانات

- **Whitelist enforced**: field يَجب أن يَكون في `_get_allowed_fields(scope)`. غير ذلك → DatabaseError.
- **Safe column name**: `_SAFE_COL_NAME` regex ضد SQL injection.
- **Single BEGIN IMMEDIATE** يَلفّ كل الـ chunks — atomic.
- **deleted_at IS NULL** (Batch 01 / 2.2): tombstones تُتَجاوز — rowcount يَعكس live فقط.
- **Version increment** لكل row — يُحَفِّز OCC للـ next read/update.
- **fts_retry**: rebuild + retry لو FTS trigger فشل.
- **CASE_UPDATED event** بعد commit — server-side broadcast لـ client UIs.
- **chunk_size = SQLITE_BATCH_CHUNK** (LO-1 shared constant).

### 5.2 السلوكيات الضائعة المحتملة

- لو caller assert `count == len(case_ids)`: قد يَفشل لو tombstone race. caller يَجب يَتحمَّل.
- الـ event بَعد commit، ليس قبل — UI لا يَرى partial state.

---

## 6. Lock Acquisition Pattern (موَحَّد)

كل writer في cases_db يَتبع:

```
with write_lock:
    conn = get_connection()
    [optional: with _cycle_lock for notification path]
    try:
        conn.execute('BEGIN IMMEDIATE')
        ... operation ...
        ... fts_retry(...) ...
        conn.commit()
    except:
        conn.rollback()
        raise
```

> **هذا الـ pattern يَجب أن يُحفَظ في future** — حتى لو الـ DB engine تَغَيَّر، الـ structure (lock → tx → operation → commit/rollback) لها حقّ معماري.

---

## 7. السلوكيات التي يجب أن تَنتقل للـ future

### 7.1 لا تتنازل عنها أبداً

1. **Soft-delete + Undo window** — user expectation راسخ.
2. **Optimistic Concurrency Control** عبر `version` field — يَمنع lost updates.
3. **All-or-nothing semantics** للـ batch operations.
4. **Tombstone exclusion** في كل user-facing read.
5. **Audit row in same transaction** — legal compliance.
6. **Cycle lock** بين reset والـ check cycle.
7. **Cross-scope fail-closed** للفلاتر التي تَعتمد على physical columns.
8. **deleted_at filter في كل UPDATE** — يَحفظ honest rowcount.

### 7.2 يُمكن إعادة تصميمها

- **chunked batches** (السبب: SQLite 999-variable limit) — قد لا تحتاج في DB engines أخرى.
- **fts_retry** (السبب: FTS trigger drift) — قد يَختفي مع full-text search مختلف.
- **L-1 per-scope deadline column** — قد يُحَلّ بـ schema موحَّد للـ deadline.
- **`_warned_invalid_deadline` cap** — قد يَختفي مع clean data invariants.

### 7.3 Bugs تاريخية مهمة لتَجنّبها

- **Pre-F-011**: لو نَسي filter في WHERE، tombstones تُعَدّ كـ matches.
- **Pre-DB-05/06**: audit مفصول عن المهمة — تَفاوت في الـ history entries بين paths.
- **Pre-BUG-02/03**: audit failure بصمت — legal gap.
- **Pre-DB-16**: snapshot من قبل المهمة، تَغيَّر بين SELECT والـ UPDATE — الـ Undo replay يُعطي بيانات خاطئة.
- **Pre-Batch 01 / 2.1**: UPDATE على tombstones — edits تَختفي ثم تَعود عند undelete.

---

## 8. الكسور الحدودية في cases_db

(من تقرير 20، مَلْخَص هنا للـ behavioral lens):

1. **`logic.py` يَستورد cases_db** — Domain يَعرف عن Repository.
2. **`_build_enriched_cases` تَحسب `deadline_status`** — business logic داخل repository.
3. **`_validate_case_fields` يَستورد column_meta_db** — Repository يَعرف عن Repository.
4. **`atomic_reset_notified` يَكتب على app_settings** — repository يَتجاوز إلى آخر للـ atomicity.
5. **import_writer يَتجاوز insert_case** — duplication للـ validation.
6. **UI يَستورد cases_db مباشرة** — UI يَعرف عن schema.

---

## 9. الخلاصة

- cases_db = الـ behavioral hub للـ domain (cases entity).
- 7+ ضمانات load-bearing يَجب أن تَنتقل للـ future.
- 5+ bugs تاريخية موثقة تَكشف عن invariants خفية.
- الـ filter system مَعقَّد لكنه consistent — كل filter له rationale موثَّق.
- Notification + soft-delete lifecycles مَعقَّدتان مع atomicity حرج.
- الـ Lock pattern موَحَّد — يَجب الحفاظ على الـ structure.

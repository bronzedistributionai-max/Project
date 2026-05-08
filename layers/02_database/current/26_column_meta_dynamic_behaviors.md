# 26 — column_meta_db: السلوكيات الديناميكية والضمانات

> **الغرض**: استكمال 15 — تركيز على السلوك، القواعد، الـ invariants، الكسور الحدودية.
> **النطاق**: add_column، set_essential_role، delete_column، scope behavior، cache + generation.

---

## 1. الـ Mental Model

`column_meta` ليس مجرد metadata — هو **schema as data**:
- يُحَدِّد ما الأعمدة المرئية في كل workspace.
- يَربط user-friendly labels بـ physical column names.
- يُسْنِد essential roles لـ system features (notification deadline، duplicate detection، FTS search).
- يُغَيِّر **physical schema** الـ cases table عبر ALTER TABLE.

> **التداعيات**: تَغيير `column_meta` row = potentially تَغيير schema + indexes + FTS triggers.

---

## 2. Per-Scope Independence (v17 contract)

### 2.1 المبدأ
كل workspace (`trademarks`، `law`) يَملك:
- مجموعة column_meta rows مستقلة.
- assignments للـ essential roles مستقلة.
- sort_order مستقل.
- visibility مستقلة.

### 2.2 Physical sharing مع logical separation

- الـ `cases` table **مشتركة** بين الـ workspaces (column ALTER TABLE واحد).
- لكن **column_meta rows مستقلة** — تَستطيع كل scope عرض نفس الـ physical column بـ display_name مختلف.

### 2.3 الـ implications للسلوك

#### (أ) **Auto-suffix على cross-scope collision**
- لو scope-A أَضاف column `notes` بدون role، ثم scope-B أَضاف column بنفس الاسم بدون role → scope-B يَحصل على `notes_law` (مثلاً) لـ تَجنّب data leak.
- **الـ exception**: essential-role columns (mark_text، country، etc.) **مَقصود** أن تَكون مشتركة — تَتجاوز الـ auto-suffix.

#### (ب) **Drop physical only on last reference**
- delete_column في scope-A يَحذف row من column_meta (للـ scope).
- يَدرس: هل scope آخر يُشير لنفس الـ physical column؟
- لو نعم: لا DROP COLUMN — schema تَبقى لـ scope الآخر.
- لو لا: DROP COLUMN + rebuild FTS triggers.

#### (ج) **invalidate_cache scope-aware**
- write على scope-A يُلغي scope-A's cache فقط.
- write يُغَيِّر physical schema → invalidate كل caches.

---

## 3. add_column — السلوك المحوري

### 3.1 المراحل (F-015 split)

```
1. Validate inputs (display_name، column_type، column_name pattern)
2. Reject SYSTEM_COLUMNS (id، scope، deleted_at، إلخ)
3. Reject SQL_RESERVED_WORDS (M-7)
4. Reject unknown essential_role
5. Resolve scope (active أو explicit)
6. with write_lock:
     6a. _add_column_locked → INSERT row + ALTER TABLE (لو physical missing)
         + role intentionally NULL
     6b. لو essential_role مَطْلوب: set_essential_role(...)
         يَفعَل compensating-rollback chain لو الـ rebuild يَفشل.
```

### 3.2 لماذا split الـ role assignment إلى step منفصل (F-015)

**قبل الـ split**: إذا role مَعَيَّن عند add_column، الـ row يُنشَأ مع role، **لكن لا rebuild** للـ unique/FTS/deadline indexes.
- النتيجة: column_meta يُشير للـ column الجديد، الـ indexes ما زالت تُشير للـ القديم.
- silent index drift = wrong query plans.

**بعد الـ split**: الـ role يُعَيَّن عبر `set_essential_role` الذي **يَملك** الـ rebuild + compensating-rollback pipeline.
- لو rebuild فشل، الـ role يُتَراجَع، الـ indexes تُعاد بناءها بـ القديم.
- الـ column نفسه يَبقى موجوداً (degraded state) — user-recoverable عبر set_essential_role retry.

### 3.3 ضمانات

- **atomic_ddl_transaction** يَلفّ ALTER TABLE + INSERT row.
- لو INSERT فشل بعد ALTER ناجح → rollback كامل، لا orphan physical column.
- **Case-insensitive collision check** scoped (M-8): `LOWER(column_name)` ضمن نفس الـ scope.
- **sort_order = MAX + 1** لـ active scope — column جديد في النهاية.

### 3.4 SYSTEM_COLUMNS المحظورة

```
id، version، notified_today، last_notified، exp_date_is_na،
created_at، status_id، scope
```

**deleted_at** غير في القائمة في الـ snapshot — يَحتاج تحقّق (قد يَكون فجوة).

### 3.5 Column types valid

```
text، date، integer، boolean
```

ALTER TABLE يَستخدم: `TEXT`، `DATE`، `INTEGER`، `INTEGER DEFAULT 0` على التوالي.

---

## 4. set_essential_role — السلوك الأكثر تعقيداً

### 4.1 المنطق العام

```
Pre-conditions:
  - Validate role (مَعروف أو None)
  - Resolve scope
  - Verify column exists في scope

Snapshot for rollback (DB-07):
  - _prev_self_role = الـ role الحالي للـ column
  - _prev_owner = الـ column الأخرى في نفس scope التي تَملك الـ role (لو موجودة)

Within write_lock:
  BEGIN IMMEDIATE
  لو role غير None:
    UPDATE column_meta SET essential_role=NULL WHERE scope=? AND essential_role=?
    (يُلغي owner السابق فقط في نفس scope)
  UPDATE column_meta SET essential_role=? WHERE scope=? AND column_name=?
  COMMIT

Post-write:
  لو role في {trademark_name, app_no, country, deadline}:
    rebuild_dynamic_indexes()  ← يَفعل unique + FTS + deadline indexes
    لو فشل:
      Compensating rollback:
        BEGIN IMMEDIATE
        UPDATE column_meta SET essential_role=NULL WHERE scope=? AND column_name=?
        لو _prev_owner موجود: UPDATE column_meta SET essential_role=role WHERE column_name=_prev_owner
        لو _prev_self_role موجود: UPDATE column_meta SET essential_role=_prev_self_role WHERE column_name=column
        COMMIT
        Retry rebuild_dynamic_indexes
        لو الـ retry فشل أيضاً: CRITICAL log + manual recovery instructions
      Re-raise الـ original exception
```

### 4.2 لماذا compensating rollback (DB-07)

**Pre-fix**: rebuild كان OUTSIDE الـ transaction. لو فشل:
- column_meta يُشير للـ NEW column.
- indexes ما زالت keyed على الـ OLD.
- queries تَختار wrong plan.
- الـ log يَطلب "Restart required" — لكن restart **لا يُحَلّ شيء**.

**Post-fix**: snapshot قبل الـ تَغيير، أعِدْه عند فشل الـ rebuild + إعادة rebuild بالـ state القديم.
- column_meta + indexes يَبقيان in lock-step.
- caller يَرى الـ exception الأصلية — يَعرف أن الـ change فشلت.
- لو الـ compensating rebuild أيضاً فشل: CRITICAL log مع تعليمات restore from backup.

### 4.3 الـ INDEX_ROLES المحفّزة للـ rebuild

```
{trademark_name، app_no، country، deadline}
```

DB-07 أضاف `deadline` — قبله، تَغيير deadline role لم يُحَفِّز rebuild → `idx_exp_date`، `idx_cases_status_deadline`، `idx_cases_notify_pending` تُشير للـ column الـ القديمة → query plan collapse عند نمو الجدول.

### 4.4 الأثر الجانبي L-7

عند تَغيير deadline role:
- `cases_db._clear_deadline_warnings()` يُسْتَدْعَى.
- يَمسح `_warned_invalid_deadline` set.
- **السبب**: الـ set كان keyed على case_id، والـ warnings كانت ضد الـ OLD column. لو لم تُمسَح، نفس case_id (الآن يُشير لـ column مختلفة) لن يَولَّد warning جديد حتى لو الـ data الجديدة سيئة → silent diagnostics gap.

---

## 5. delete_column — السلوك المحلي والعالمي

### 5.1 المراحل

```
Pre-conditions:
  - Validate column_name pattern
  - Resolve scope
  - Verify column exists في scope
  - Verify NOT essential (within this scope) — رفض الـ delete

Within write_lock + atomic_ddl_transaction:
  DELETE FROM column_meta WHERE scope=? AND column_name=?
  Check: SELECT 1 FROM column_meta WHERE column_name=? — أي scope آخر يستخدمه؟
  لو لا أحد:
    ALTER TABLE cases DROP COLUMN ...  (SQLite >= 3.35)
    لو فشل (SQLite قديم): warning، metadata removed لكن physical يَبقى hidden
  Commit

Post-write:
  invalidate_cache(scope)
  لو physical dropped:
    rebuild_fts_triggers()  (الـ triggers قد تُشير للـ column المَحذوفة)
```

### 5.2 ضمانات

- **Essential cannot delete في scope** — exception واضح.
- **Drop physical فقط لو last reference**:
  - يَحفظ data للـ scopes الأخرى.
  - يَتطلَّب SELECT آخر بعد DELETE (atomicity within tx).
- **SQLite < 3.35 fallback**: metadata removed، physical يَبقى hidden — لا فقدان data، فقط schema bloat.
- **FTS rebuild conditional**: فقط لو physical column dropped.

### 5.3 الكسر الحدودي المحتمل

- لو SQLite قديم، column يَبقى physically — schema يَتسرَّب من user expectation.
- لا migration version يَتغيَّر — `CURRENT_SCHEMA_VERSION` لا يَعكس هذه التَغييرات.

---

## 6. delete_non_essential_columns (Bulk)

### 6.1 الـ Use case
"Wipe table" — user يَريد البدء من جديد بدون فقدان scope structure.

### 6.2 السلوك

```
For each non-essential column في scope:
  - DELETE column_meta row
  - لو last reference physically: DROP COLUMN
Atomic عبر atomic_ddl_transaction.
لو أي physical drop happened: rebuild_fts_triggers مرة واحدة.
```

### 6.3 ضمانات

- Essential columns لا تُمَس.
- لا rebuild_dynamic_indexes (الـ indexes تُعَيَّد بناءها فقط لو essential role تَغيَّر).
- Scope الآخر بأعمدته الأخرى لا يُمَس.

---

## 7. Cache + Generation Counter

### 7.1 The Snapshot Atomicity Problem (F-017)

**قبل F-017**: import_validator كان يَجمَع `essential_mapping` عبر 4 calls منفصلة لـ `_get_essential_col`، ثم يَقرأ `_cache_generation` بعدها.
- بين الـ 4 calls و الـ generation read، concurrent invalidation قد يَحدُث.
- النتيجة: mapping mixed-generation + generation = post-invalidation → import يَكتب في wrong columns صامتاً.

**بعد F-017**: `get_essential_mapping_with_generation` يَلتقط (mapping، generation) **atomically** تحت `_cache_lock`:

```
loop max_retries:
  with _cache_lock:
    لو cached: return (mapping_copy, generation)  ← fast path، atomic guarantee
    gen_before = generation
  
  DB read (outside lock — parallel-friendly)
  
  with _cache_lock:
    لو generation == gen_before:
      cache it; return (result_copy, gen_before)
    وإلا: invalidation landed، loop and retry
```

### 7.2 الـ Invariant

> الـ (mapping، generation) **يَجب** أن يَكون atomic snapshot.
> import_writer يَتحقَّق `current_generation == capture_generation` قبل الـ write.
> mismatch = abort with clear error, لا silent stale write.

### 7.3 max_retries = 8

- لو 8 invalidations متتالية → `RuntimeError`.
- يَكشف لـ operator أن metadata mutation continuous — لا spinning silent.
- Default 8 hugely above realistic (invalidations driven by user UI clicks, not automatic).

---

## 8. _invalidate_cache — Scope-Aware

### 8.1 السلوك

- `scope=None`: يَمسح كل scopes' caches.
- `scope='trademarks'`: يَمسح هذا فقط.
- يَزيد `_cache_generation` دائماً.

### 8.2 متى يُسْتَدْعَى

- بعد add_column، delete_column، set_essential_role، rename_column، update_column_type، set_visibility، reorder_columns، ensure_column_exists.
- بعد bulk operations (delete_non_essential_columns).
- لكن **ليس** بعد simple read.

### 8.3 ضمان atomic مع DB write

`_invalidate_cache` يُسْتَدْعَى **داخل** `with write_lock:` block — متَزامن مع DB commit. لا window للـ stale read.

---

## 9. reorder_columns — F-25

### 9.1 السلوك

- Verify كل ordered_names ينتمي للـ scope.
- لو مجهول: `ValueError` — يَكشف stale UI.
- UPDATE sort_order لكل name في tx.

### 9.2 لماذا verify

**Pre-F-25**: stale UI (لـ scope مختلف) ربما يَرسل ordered_names لا تَنتمي لـ scope الحالي → silent no-op.
**Post-F-25**: fail loud → user يُجبَر على تَحديث UI.

---

## 10. ensure_column_exists

idempotent helper:
- لو column في scope: return True.
- وإلا: add_column.
- على failure: warning، return False (لا exception).

استخدام: import_writer يَستدعيها لـ ensure custom columns موجودة قبل INSERT.

---

## 11. الكسور الحدودية في column_meta_db

1. **يُغَيِّر physical schema** (ALTER TABLE) — Repository يَتجاوز إلى DDL.
2. **يَستدعي rebuild_dynamic_indexes** من Engine — Repository → Engine.
3. **يَستدعي cases_db._clear_deadline_warnings** — Repository → Repository.
4. **يَستخدم app_state.get_active_scope** — Repository → Cross-cutting.
5. **يُسْتَخدَم من UI مباشرة** (settings_window) — UI → Repository.

---

## 12. السلوكيات التي يجب أن تَنتقل للـ future

### 12.1 لا تتنازل عنها

1. **Per-scope independence** للـ workspaces.
2. **Atomic snapshot للـ essential mapping** (F-017 invariant).
3. **Compensating rollback** عند rebuild failure (DB-07).
4. **Auto-suffix على cross-scope name collision** بدون role.
5. **Drop physical فقط على last reference**.
6. **SQL reserved words check** (M-7).
7. **Essential cannot delete في scope**.
8. **L-7 clear deadline warnings** عند role change.
9. **Cache + generation counter** invalidated under write_lock.
10. **F-015 split**: column creation منفصل عن role assignment.

### 12.2 يُمكن إعادة تصميمها

- **`schema-as-data` model** قد يَختفي مع DB engine يَدعم dynamic columns native.
- **scope auto-suffix** قد يَختفي مع per-tenant tables.
- **F-015 split** قد يَختفي مع transactional schema migrations كاملة.

---

## 13. Bugs تاريخية مهمة

- **Pre-F-017**: import يَكتب في wrong columns تحت concurrent metadata mutation.
- **Pre-DB-07**: column_meta + indexes diverge silently — wrong query plans.
- **Pre-F-015**: role-at-creation لا يُحَفِّز index rebuild → silent drift.
- **Pre-Snake.md**: physical column shared بين scopes بدون suffix → data leak.
- **Pre-M-7**: SQL reserved words in column names → confusing errors في user queries.
- **Pre-Issue 010 (v22)**: dead-letter migration بدون atomic_ddl_transaction → partially-landed migration silently advances version.

---

## 14. الخلاصة

- column_meta_db = **dynamic schema management** — أعقد repository بعد cases_db.
- 10 ضمانات load-bearing.
- compensating rollback في set_essential_role = نموذج للـ resilience.
- F-017 atomic snapshot = critical invariant ضد concurrent metadata churn.
- per-scope behavior = foundation للـ multi-workspace.
- 6+ bugs تاريخية موثقة.

# 28 — Migrations v18 → v24: السلوكيات والقواعد

> **الغرض**: استكمال 5 (Schema Versions) — تفصيل migrations التي مُرّ عليها بإشارة فقط.
> **النطاق**: v18 column_meta repair، v19 ip_address، v20 soft delete، v21 Snake.md fixes، v22 dead letter، v23 superseded، v24 canonical reset.
> **التركيز**: السلوك + الـ invariants + ما يَجب أن يَنتقل للـ future.

---

## 1. v18 — Column Meta Repair

### 1.1 الـ Backstory

V17 الأصلية seeded الـ `law` scope بـ rows hardcoded (`mark_text`، `exp_date`). لكن users الذين خَصَّصوا الـ trademarks scope عبر import (مثلاً `trademark_name` بدلاً من `mark_text`) ينتهي بهم الأمر مع law scope يُشير لأعمدة **غير موجودة** في الـ cases physical schema.

### 1.2 الـ Symptom

```
OperationalError: table cases has no column named mark_text
```

أي insert في law workspace يَفشل.

### 1.3 ما يَفعَل v18

1. يَجمَع الـ physical columns من `PRAGMA table_info(cases)`.
2. يَجمَع كل column_meta rows.
3. يَفلتر rows التي column_name **ليست** موجودة physically.
4. لكل row مكسور:
   - لو له essential_role: ابحث في نفس scope عن row مع column_name من trademarks scope تَملك نفس role.
   - لو موجود + role-less: انقل الـ role إلى الـ surviving row (clear الـ broken first ليَحفظ idx_column_meta_role UNIQUE).
   - DELETE الـ broken row.
5. log كل step.

### 1.4 ضمانات

- **Idempotent**: re-running على DB سليم = no-op.
- **atomic_ddl_transaction** يَلفّ كل الـ repairs.
- **Defensive**: لو `survivor.essential_role` مَعَيَّن، الـ transfer لا يَحدث (يَتجنّب overwrite).
- على failure → log + version لا يَتقدَّم.

### 1.5 ما يَجب أن يَنتقل للـ future

> **القاعدة**: schema metadata + physical schema يَجب أن يَكون لهما **single source of truth**.
> v18 يُصلح drift بين الاثنين — لو الـ future منع الـ drift من الأساس، لا حاجة لـ v18.

---

## 2. v19 — history_log.ip_address (R4-8)

### 2.1 السلوك

```
ALTER TABLE history_log ADD COLUMN ip_address TEXT
```

(لو عمود غير موجود).

### 2.2 الغرض

- audit trail لكل تَغيير على case.
- IP address من client الـ RPC — يُمَرَّر عبر FastAPI middleware → ContextVar `current_ip` → history_db.log.
- nullable → server-mode local edits + existing rows تَبقى valid.

### 2.3 ما يَجب أن يَنتقل

- **invariant**: audit trail يَجب أن يُسَجِّل من فعل التَغيير + من أين.
- nullable للـ trust model — لكن production-ready future قد يَتطلَّبه إجباري.

---

## 3. v20 — Soft Delete (Patch 1, #20)

### 3.1 السلوك

```
ALTER TABLE cases ADD COLUMN deleted_at TIMESTAMP  (لو غير موجود)
CREATE INDEX IF NOT EXISTS idx_cases_deleted_at
  ON cases(deleted_at) WHERE deleted_at IS NOT NULL
```

partial index — يُغطِّي tombstones فقط (small even في tables كبيرة).

### 3.2 الـ Implications

كل user-facing read path في cases_db تَحتاج WHERE `deleted_at IS NULL` — تَحديث من 30+ query.

### 3.3 ضمانات الـ migration

- nullable → existing rows = live (deleted_at NULL).
- index conditional → cheap.
- defensive try/except → لا يَكسر startup.

### 3.4 ما يَجب أن يَنتقل

> **invariant**: Soft delete + Undo window = user expectation راسخ.
> الـ retention period (30 يوم) قابل للنقاش، لكن الـ pattern لا.

---

## 4. v21 — Snake.md Batch 02 Fixes

ثلاث sub-migrations مستقلة:

### 4.1 (A) — `history_log.case_id_snapshot`

```
ALTER TABLE history_log ADD COLUMN case_id_snapshot INTEGER
UPDATE history_log SET case_id_snapshot = case_id WHERE case_id IS NOT NULL
CREATE INDEX idx_history_case_snapshot ON history_log(case_id_snapshot, changed_at DESC)
```

#### الـ Problem
- `history_log.case_id` له FK على `cases(id)` مع `ON DELETE SET NULL`.
- عند `purge_old_deletions` (hard delete)، الـ FK cascade يَجعَل audit row's case_id = NULL.
- audit trail يُفقد ربطه بالـ case الأصلي.

#### الـ Solution
- denormalised copy `case_id_snapshot` — **never NULLed** على FK cascade.
- audit trails تَنجو من الـ purge.

### 4.2 (B) — Partial Unique Index Excluding Tombstones

```
DROP idx_cases_unique
CREATE UNIQUE INDEX idx_cases_unique
ON cases(scope, NULLIF(LOWER(TRIM(...)), ''), ..., ...)
WHERE deleted_at IS NULL
```

(عبر `rebuild_unique_index` المُحَدَّث).

#### الـ Problem
- Pre-v21: trademark X مَوْجود + tombstone X كانوا "duplicates" في الـ unique constraint.
- user يَحذف case X، يُحاول إعادة إنشائه → IntegrityError.

#### الـ Solution
- partial index → tombstones invisible للـ uniqueness.
- user يَستطيع إعادة إنشاء mark بَعد soft-delete.

#### الـ Migration logging

- يَعدّ tombstone/live identity pairs لـ surveillance.
- لا auto-merge — admin يَقرر.

### 4.3 (C) — FTS AU Trigger

`rebuild_fts_triggers` يُنشئ:

```
CREATE TRIGGER cases_fts_au AFTER UPDATE ON cases BEGIN
    DELETE FROM cases_fts WHERE rowid = old.id;
    INSERT INTO cases_fts(...) SELECT new.id, ... 
        WHERE new.deleted_at IS NULL;
END
```

#### الـ Problem
- Pre-fix: soft-delete (UPDATE deleted_at = timestamp) كان يُحَفِّز AU trigger يُعيد إدراج الـ row في FTS.
- search كان يَرجع false-positive rowids → JOIN يَفلترهم → user يَرى رسالة "showing N of M" wrong.
- FTS bloat على scale.

#### الـ Solution
- AU trigger conditional `WHERE new.deleted_at IS NULL`.
- soft-deleted rows تَخرج من FTS.
- على undelete (UPDATE deleted_at = NULL) → row يُعاد إدراجه.

### 4.4 ضمانات v21

- كل sub-migration مستقلة (independent try/except).
- على فشل واحدة، الأخريات تَستمر.
- A + B + C كلها idempotent.

### 4.5 ما يَجب أن يَنتقل

> **invariant 1**: audit trail must survive hard delete (case_id_snapshot pattern).
> **invariant 2**: uniqueness must respect tombstones (partial index).
> **invariant 3**: search index must stay consistent with visibility (FTS AU trigger conditional).

---

## 5. v22 — Notification Dead Letter

### 5.1 السلوك

```
CREATE TABLE notification_dead_letter (
    case_id   INTEGER PRIMARY KEY,
    added_at  DATETIME DEFAULT CURRENT_TIMESTAMP
)
CREATE INDEX idx_dead_letter_added_at ON notification_dead_letter(added_at)
```

### 5.2 الـ Backstory (Snake.md 6.6)

`logic._dead_letter` كان in-memory set:
- لو queue full في mark_notified_batch → cases تُضاف إلى dead-letter.
- لو user يُغلق + يَفتح التطبيق عبر midnight → set يَختفي → cases silent دروب.

### 5.3 الـ Solution

- table صغير (one row per case في retry).
- read on startup + write على add/remove.
- atomic_reset_notified يَمسح الـ table بعد commit (H-1 ordering).

### 5.4 Issue 010 — atomic_ddl_transaction wrap

#### الـ Problem
- v22 الأصلي لم يَكن في atomic_ddl_transaction.
- لو CREATE TABLE نَجح + CREATE INDEX فشل → state intermediate.
- الـ outer try/except (logger.warning) كان يَبتلَع الـ failure → version يَتقدَّم → next launch لا يُعيد المحاولة.

#### الـ Fix (Issue 010)
- wrap في atomic_ddl_transaction.
- على failure: rollback + exception propagate → version stays at 21 → retry على next launch.

### 5.5 ما يَجب أن يَنتقل

> **invariant**: مهام persistent (مثل dead-letter) **يَجب** أن تَكون persistent — in-memory state لا يَنجو من crashes / restarts.

---

## 6. v23 — Superseded (No-op)

### 6.1 الـ Backstory

v23 الأصلية كانت تُضيف 15 law-native physical column + seed law metadata بقيم منفصلة. تم تَجاوُزها لأن الـ Option A model decided أن workspaces share **same physical schema** (canonical 5).

### 6.2 السلوك الحالي

```
لا شيء — logger.info فقط.
```

الـ version gate يَتقدَّم إلى 23 ليَحفظ الـ chain.

### 6.3 ما يَجب أن يَنتقل

- **lesson learned**: بعض الـ migrations تَتقاعَد. نموذج الـ "migration as sequence of immutable steps" قد لا يَكون مرناً كفاية.
- لو migration نَزل على بعض users قبل الـ supersede، الـ supersede يَجب أن يَكون idempotent + يَصحّح الـ damage.

---

## 7. v24 — Option A Canonical Reset

### 7.1 الـ Model

> **Both scopes share the SAME 5 canonical physical column_names. They differ ONLY in display_name.**

### 7.2 الـ Canonical 5

| column_name | trademarks display_name | law display_name | role |
|-------------|-------------------------|-------------------|------|
| mark_text | Mark text | Client / Brand Owner | trademark_name |
| exp_date | Exp. date | Hearing date | deadline |
| app_no | App. no. | Case number | app_no |
| country | COUNTRIES OF REGISTRARY | Country | country |
| logo | Logo | Logo | (none) |

### 7.3 الـ System physical columns (preserved)

```
id، version، notified_today، last_notified، exp_date_is_na،
status_id، created_at، scope، deleted_at
```

### 7.4 ما يَفعَل v24

1. حساب column_meta counts قبل (للـ logging).
2. atomic_ddl_transaction:
   - **Step 0a**: DROP الـ FTS triggers (تُشير لأعمدة تَختفي).
   - **Step 0b** (F-014): DROP role-driven indexes التي تُشير لأعمدة non-canonical.
   - **Step 1**: DELETE column_meta rows non-canonical (أي scope).
   - **Step 2**: DELETE column_meta rows canonical (سَأُعِيد إنشاءها مع display_names الصحيحة).
   - **Step 3**: ALTER TABLE DROP COLUMN لكل column non-canonical غير system.
   - **Step 4**: INSERT canonical column_meta rows لكل scope (مع display_names).
   - **Step 5**: rebuild FTS triggers + indexes.
3. Commit.

### 7.5 ضمانات

- **Hard delete**: data في الأعمدة المُسْقَطة **مفقود permanently** — user-approved.
- **Idempotent**: re-running على already-canonical = no-op (no rows match the delete predicates).
- **Atomicity**: كل DDL في atomic_ddl_transaction.
- **يَتطلَّب SQLite >= 3.35** (DROP COLUMN). على إصدارات أقدم: warning + columns تَبقى hidden physically.

### 7.6 ما يَجب أن يَنتقل

> **invariant 1**: workspaces مَوْحَدة الـ schema = أبسط للـ reasoning + indexing.
> **invariant 2**: differentiation عبر display_name = sufficient لـ user-facing variation.
> **invariant 3**: cleanup migrations تَحتاج user approval قبل hard delete.

---

## 8. Patterns عبر الـ Migrations

### 8.1 Pattern A — Defensive ALTER

```
لو column not in PRAGMA table_info:
    ALTER TABLE ... ADD COLUMN ...
```

idempotent على re-run. v19, v20, v21(A).

### 8.2 Pattern B — Conditional Rebuild

```
rebuild_unique_index()
rebuild_fts_triggers()
```

يَستفيد من helpers الموجودة في الـ Engine. v21(B), v21(C), v24.

### 8.3 Pattern C — Bulk Repair

```
SELECT broken state
FOR each broken row:
    fix
```

v18 column_meta repair.

### 8.4 Pattern D — atomic_ddl_transaction wrap

```
with atomic_ddl_transaction(conn):
    multiple DDL operations
```

v9, v11, v14, v17, v18, v22 (after Issue 010 fix), v24.

### 8.5 Pattern E — Independent sub-migrations

```
try:
    sub-migration A
except:
    log warning, continue
try:
    sub-migration B
...
```

v14 (A + B), v21 (A + B + C).

---

## 9. الكسور الحدودية في الـ Migrations

1. **migrations تَستدعي `rebuild_unique_index`، `rebuild_fts_triggers`** — Engine helpers.
2. **migrations تَكتب على `column_meta`** — Engine يَكتب على Repository's table.
3. **migrations تَفترض specific essential roles موجودة** — implicit dependency.
4. **migrations لا تَتعامل مع write_lock** — تَفترض startup serial.
5. **migrations forward-only** — لا rollback، لو فشلت user يَستعيد من backup.

---

## 10. الـ Schema Trajectory (لمحة تاريخية)

```
v1-v8:   foundational (cases، statuses، history، settings، notifications)
v9-v11:  cases redesign (NOT NULL على mark_text removed، CHECK exp_date removed)
v12-v15: indexes للأداء
v16:     scope partition (workspaces)
v17:     scope-aware column_meta
v18:     repair drift
v19:     audit IP
v20-v21: soft delete + Undo + tombstone-aware indexes/FTS
v22:     persistent dead letter
v23:     (superseded)
v24:     canonical reset (Option A)
```

### 10.1 ملاحظة على الـ trajectory
- early versions: structural foundation.
- mid versions: scope partitioning + dynamic columns.
- late versions: behavioral correctness (soft delete، dead letter، canonical reset).

> الـ trajectory تَكشف عن learning عن domain الـ user — schema تَتطوَّر مع الـ understanding.

---

## 11. ما يَجب أن يَنتقل للـ future

### 11.1 الـ invariants الأساسية

1. **Soft delete + Undo + tombstone-aware uniqueness/FTS** (v20-v21).
2. **Audit trail must survive hard delete** (v21 case_id_snapshot).
3. **Persistent dead letter** (v22) لـ jobs queue.
4. **Mono-physical schema، multi-display** (v24 Option A).
5. **Versioned schema migrations** مع pre-migration backup.
6. **atomic_ddl_transaction wrap لكل migration**.
7. **idempotent migrations** — re-runnable.
8. **Defensive sub-migrations** — كل واحدة مستقلة.

### 11.2 الأنماط القابلة لإعادة التَصميم

- **forward-only** قد يَختفي مع DB engine يَدعم branching schema.
- **schema-as-data via column_meta** قد يَختفي مع typed schema migrations.
- **migration-driven repair** قد يَختفي لو الـ Source of Truth لا يَختلف من البداية.

---

## 12. Bugs التاريخية المهمة

- **Pre-v18 (post v17 wrong seed)**: law workspace insert فَشل بسبب column_meta drift.
- **Pre-v19**: لا audit IP — disputes صعبة الحلّ.
- **Pre-v20**: hard delete فقط — لا Undo window.
- **Pre-v21(A)**: audit trails تُفقد ربطها بالـ case بعد purge.
- **Pre-v21(B)**: trademark recreation بعد soft-delete = IntegrityError.
- **Pre-v21(C)**: FTS bloat من tombstones + false-positive rowids في search.
- **Pre-v22**: dead-letter في memory → silent loss عبر midnight restart.
- **Pre-v22 Issue 010**: migration partially-landed → version advance بصمت → next launch لا يُكمل.
- **Pre-v24**: workspace divergence في physical schema → maintenance overhead.

---

## 13. الخلاصة

- 7 migrations (v18-v24) تَكشف عن **schema maturity over time**.
- v18 = repair لـ drift سابق.
- v19 = audit hardening.
- v20-v21 = soft delete contract + tombstone-aware infrastructure.
- v22 = persistent dead letter (with Issue 010 atomicity fix).
- v23 = superseded — lesson في الـ migration mutability.
- v24 = canonical reset — workspace simplification.
- 8 invariants load-bearing تَنتقل للـ future.
- 9+ bugs تاريخية موثقة في الـ migrations.
- الأنماط (defensive ALTER، conditional rebuild، atomic_ddl wrap، independent sub-migrations) تَستحق أن تَنتقل كـ best practices.

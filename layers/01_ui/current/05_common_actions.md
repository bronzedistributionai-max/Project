# 05 — Common Actions (UI shared callbacks)

## 1. الغرض

`ui/common_actions.py` (305 سطر) — actions مَشتركة بين windows: `confirm_and_delete` (single) + `confirm_and_delete_many` (bulk).

## 2. الفكرة الأساسية

عدة windows (main_window، detail_window، history_window، إلخ) تُتيح "Delete case". لو نَسَخت الـ logic 4 مرات:
- duplicates للـ confirmation message.
- duplicates للـ history audit.
- duplicates للـ Undo toast.
- duplicates للـ event publish.

`common_actions` = **single source of truth** للـ delete UX، شامل: confirmation + soft delete + audit + Undo toast + event publish.

## 3. السلوكيات الموجودة

### 3.1 `confirm_and_delete(case, parent)` flow

```
1. resolve trademark column من case's OWN scope (F-008)
   → name من column أو fallback إلى mark_text أو "#<id>"
2. Modal confirmation (Yes | No، default=No لـ Snake.md 5.5)
3. Acquire _delete_lock (timeout=0.5s, F-36 patch)
4. cases_db.delete_case(case_id) → snapshot أو None
5. لو snapshot:
   - history_db.log(DELETE)
   - event_bus.publish(CASE_DELETED)
   - UndoToast على top-level window مع callback يَستدعي undelete + log + publish CASE_RESTORED
6. لو snapshot None (already deleted): "Already Deleted" info dialog
7. release _delete_lock في finally
```

### 3.2 `confirm_and_delete_many(cases, parent)` flow

```
1. Acquire _delete_lock (blocking=False)
2. Filter valid_cases (must have id)
3. Modal confirmation مع count
4. cases_db.delete_cases_batch(case_ids) → atomic
5. (Auto-cleanup) لو remaining cases == 0 على كل scopes:
   column_meta_db.delete_non_essential_columns()
6. Return deleted count
```

### 3.3 The Undo Callback

```python
def _undo():
    if cases_db.undelete_case(case_id):
        history_db.log(UPDATE, old_value=None, new_value=...)
        event_bus.publish(Events.CASE_RESTORED, {'id': case_id})
```

> **error.md #27**: ينشر `CASE_RESTORED` (لا `CASE_ADDED`). الفرق:
> - `CASE_ADDED` = row جديد → other clients يُدخلون في cache.
> - `CASE_RESTORED` = row موجود سابقاً، عاد للـ live.
> - استخدام CASE_ADDED سَبَّب duplicate-row UI glitches.

## 4. القواعد والضمانات

### 4.1 F-36 — lock guards CRITICAL SECTION فقط (لا الـ confirmation modal)

**Pre-fix**: lock يُحجَز قبل الـ modal.
- user-A يَفتح confirm dialog، يَفكر دقيقة.
- user-B في window آخر يَضغط delete → silent return False (lock مَحجوز).
- "phantom-dead button" UX.

**Post-fix**:
- modal بدون lock.
- lock يُحجَز فقط حول `delete_case + log + publish`.
- two confirmations في وقت واحد مَسموح.
- DB-level write_lock + DatabaseError handling يَتعامَل مع real race.

### 4.2 F-36 patch — timeout=0.5s instead of blocking=False

**Pre-patch**: `blocking=False`.
- write يَأخذ ~10ms، لكن لو user-B يَضغط delete أثناء write لـ case آخر → False فوراً → user يَجرب يدوياً.

**Post-patch**: `0.5s timeout`.
- يَستوعب typical write window.
- "just works" في معظم الحالات.
- لو فعلاً stuck → "Delete In Progress" info dialog.

### 4.3 F-22 — try/finally يَلفّ كل شيء بعد lock acquire

أي exception في pre-modal setup أو في الـ logic لا يَترك `_delete_lock` مَحجوزاً → silent permanent disable.

### 4.4 PU-2 — DELETE first, log second

```
1. cases_db.delete_case → snapshot
2. history_db.log(DELETE)
```

لو log فشل بعد delete نَجح: logger.warning، لا rollback (delete في DB-level transaction له audit row محلياً عبر DB-05).

> **ملاحظة**: history_db.log الـ external call هنا = audit redundant بعد DB-05 fix. الـ comment Issue 005 يُشير إلى أن الـ call مَكافئ لـ `history_db.log(conn=conn, in_transaction=True)` لكن الـ external call مَحفوظ "to avoid churning audited code".

### 4.5 Patch 1 (#20) — DO NOT delete attachment folder

في الـ delete path:
- `delete_case` = soft delete فقط.
- attachment folder يَبقى (للـ Undo restore).
- scheduler purge يَحذف الـ folder بعد الـ retention window.

### 4.6 Auto-cleanup non-essential columns

`confirm_and_delete_many` بعد success يَفحص: `cases_db.count_cases(scope='*') == 0`؟ → drop non-essential columns.
- يَمنع stale schema من previous imports.
- يَستخدم `cases_db.count_cases` (يَمر بـ proxy في client mode) بدلاً من direct SQLite (الذي قد لا يُوجَد client-side).

### 4.7 Snake.md 5.5 — Yes | No، default=No

**Pre-fix**: confirmation default = Yes.
- Enter/Space على dialog غير مُرَكَّز عليها → delete!

**Post-fix**: explicit Yes | No، default = No.
- Enter/Space → No → safe.

## 5. الحالات الخاصة والـ edge cases

### 5.1 case dict بدون id
`return False` فوراً.

### 5.2 "Already Deleted" path
لو `delete_case` يَرفع `DatabaseError` (case missing): info dialog، return False.
لو `delete_case` يُعيد `None` (case already soft-deleted): info dialog، return False.

### 5.3 toast فشل
toast wrapped في try/except. logger.debug، لكن delete نَجح فعلاً.

### 5.4 PU-12 — bulk delete: لا "X of Y" partial
`delete_cases_batch` atomic (rolls back على failure). لا "deleted 3 of 7" — إما 7 أو 0. الـ error dialog يَقول الواقع.

### 5.5 client mode + `cases_db.count_cases(scope='*')`
في client mode، call يَمر بـ RPC. لو server unreachable → exception → `try/except` → "Auto-cleanup failed" log.

## 6. المشاكل أو التعقيدات

### 6.1 الـ external history_db.log redundant
بعد DB-05 (audit row INSIDE delete transaction)، الـ external call هنا duplicates. لكن مَحفوظ "to avoid churning audited code".

### 6.2 _delete_lock = process-level threading.Lock
يُسلسل deletes داخل process واحدة. في server mode مع multiple clients، الـ DB-level write_lock + IntegrityError handling هي الحماية الفعلية.

### 6.3 F-12 reentrancy guard implicit
`_delete_lock` يَخدم double role: serialization + reentrancy guard. comments تُشير إلى ذلك.

## 7. الكسور الحدودية

- يَستورد `from modules import cases_db, history_db, column_meta_db` — **UI ← Repository مباشرة**.
- يَستورد `from utils import event_bus` — acceptable (cross-cutting).
- يَستورد `from ui.undo_toast import UndoToast` — UI internal.

> **ملاحظة**: `common_actions` يُمَثِّل **service layer مَفقودة**. في architecture أنظف، هذا الكود يَعيش في Application Services (case_service)، يَتعامل مع orchestration. UI تَستدعي service ينقل event الـ Undo إلى UI.

## 8. الدليل المختصر

- الملف: `ui/common_actions.py` (305 سطر).
- Functions: `confirm_and_delete`، `confirm_and_delete_many`.
- Internal: `_delete_lock` (threading.Lock).
- Markers: F-008، F-12، F-22، F-36 (+ patch)، PU-2، PU-12، Patch 1 (#20)، Snake.md 5.5، error.md #27، Issue 005.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Single-point-of-control لـ destructive UX**: confirmation + audit + Undo + event = bundle.
- **Modal بدون lock**: lock فقط حول critical section (DB write + audit + publish).
- **Timeout retry بدلاً من blocking=False** للـ better UX.
- **Default=No في destructive confirmations**.
- **Soft delete + Undo toast** (UX consistent).
- **CASE_RESTORED ≠ CASE_ADDED** event distinction.
- **Atomic bulk delete** (لا partial).
- **Auto-cleanup schema** بعد full wipe.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- `_delete_lock` كـ module-level threading.Lock — قد يَكون orchestration على service layer.
- External `history_db.log` بعد delete — redundant مع DB-level audit.
- UI ↔ Repository direct coupling — يَجب أن يَكون UI ↔ Service.

### 9.3 الـ open questions
- هل الـ Undo callback يَجب أن يَكون منشور في event_bus بدلاً من closure داخل `confirm_and_delete`؟
- هل الـ "Auto-cleanup non-essential columns" يَنتمي لهذا الموقع، أم scheduled task؟
- هل هناك حاجة لـ Redo بعد Undo؟

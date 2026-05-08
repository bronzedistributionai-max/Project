# 10 — Crash Recovery و Restore

> **النطاق**: كيف يَكتشف النظام DB متآكل/فارغ بعد crash، ويَعرض restore، ويُنفّذه atomically؟
> **الملف**: `modules/database.py`.
> **الدوال**: `_count_backup_cases`, `check_recovery_needed`, `_validate_sqlite_db_readable`, `restore_from_backup`, `_do_restore_from_backup`, `_restore_in_progress` flag.
> **Markers**: F-005, F-09, MAIN-15.

---

## 1. المشكلة التي تُحلّ

التعليق في `database.py:866-893`:

> "SQLite uses WAL (Write-Ahead Logging). If the exe is force-killed (BSOD, power loss, Stop-Process -Force, Task Manager 'End task') mid-checkpoint, the WAL can become inconsistent with the main DB. SQLite's recovery protocol errs on the side of caution: it discards the suspect WAL and presents the caller with whatever state the main DB had at its last clean checkpoint. In extreme cases that's a page-0 empty file — a 'new database' appears with zero cases, and the user sees a blank app they spent months populating."

السيناريو الكارثي:
1. user يَملأ DB بـ آلاف القضايا.
2. force-kill أثناء كتابة كبيرة → WAL inconsistent.
3. SQLite عند الإقلاع التالي يَتجاوز WAL → يُعيد إلى آخر checkpoint.
4. لو آخر checkpoint كان قديماً جداً (أو الملف بالكامل تالف) → DB فارغة.
5. التطبيق يَفتح "DB جديدة" → user يَرى 0 cases.

---

## 2. الحل: 4-Layer Recovery System

### Layer 1: Detection — `check_recovery_needed`
**قبل** `initialize()`، نَفحص: هل الـ DB فارغة لكن backup فيه cases؟

### Layer 2: User Decision — main.py
يُعرَض dialog "Restore from backup?" — user يقرر.

### Layer 3: Atomic Restore — `restore_from_backup`
لو user قال نعم، نَستبدل الـ DB atomically مع 4-layer F-005 protection.

### Layer 4: Validation — `_validate_sqlite_db_readable`
قبل وبعد الـ restore، نُؤكّد أن الـ DB صالحة.

---

## 3. `_count_backup_cases(backup_path)` (database.py:895-920)

يَفتح backup read-only ويَعدّ الـ cases:

```python
from urllib.parse import quote as _url_quote
_uri = 'file:' + _url_quote(str(backup_path), safe='/\\:')
conn = sqlite3.connect(_uri + '?mode=ro', uri=True)
row = conn.execute('SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL').fetchone()
return int(row[0]) if row else 0
```

### 3.1 MAIN-15 FIX: URL-encode path

التعليق `database.py:902-907`:
> "percent-encode path components so a Windows username containing '%'/'#'/'?' does not cause SQLite's URI parser to mis-interpret the path"

بدون الـ encode، user اسمه يَحوي `%` (نادر لكن ممكن) → URI parsing يَخلط → سؤال يَرجع 0 → يُحَفّز recovery خاطئ → user يُمكنه أن يَستبدِل DB صحيح بـ backup أقدم.

### 3.2 read-only mode

`?mode=ro` في الـ URI:
- يَمنع SQLite من إنشاء hot journal بجانب الملف.
- يَمنع أي تعديل احتمالي على الـ backup.

### 3.3 Returns 0 on any error

لو الـ backup مكسور أو غير قابل للقراءة → 0. الـ caller يَتعامل مع 0 كـ "skip this backup".

---

## 4. `check_recovery_needed(...)` (database.py:923-1020)

الـ entry point للـ detection.

### 4.1 المنطق

```python
def check_recovery_needed(db_path=None, backups_dir=None, max_backups_to_scan=30):
    target_db = ...
    target_backups = ...
    
    # Step 1: هل الـ DB فيها cases?
    current_size = target_db.stat().st_size if target_db.exists() else 0
    current_cases = ... (read via mode=ro URI)
    if current_cases > 0:
        return None  # كل شيء بخير
    
    # Step 2: هل توجد backups?
    if not target_backups.exists():
        return None
    backups = sorted(target_backups.glob('*.db'), key=lambda p: p.stat().st_mtime, reverse=True)
    if not backups:
        return None
    
    # Step 3: ابحث أحدث backup بـ cases > 0
    latest_valid = None
    for candidate in backups[:max_backups_to_scan]:
        cases = _count_backup_cases(candidate)
        if cases > 0:
            latest_valid = candidate
            break
    
    if latest_valid is None:
        return None  # كل الـ backups فارغة → first run شرعي
    
    # Step 4: ارجع info
    return {
        'needs_recovery': True,
        'reason': f'... {reason_shape} ... but backup ... contains {latest_cases} cases ...',
        'latest_backup': latest_valid,
        'latest_backup_cases': latest_cases,
        'latest_backup_age_hours': age_hours,
        'current_db_size': current_size,
    }
```

### 4.2 الحالات الـ 3 لـ `reason_shape`

```python
if not target_db.exists():
    reason_shape = 'DB file is missing'
elif current_size <= 4096:
    reason_shape = f'DB file is a page-zero empty shell ({current_size} bytes)'
else:
    reason_shape = f'DB file exists ({current_size} bytes) but has 0 live cases'
```

أصغر SQLite file صالح = 1 page = 4096 bytes. أصغر من ذلك = غير صالح.

### 4.3 أهمية: قبل `initialize()`

التعليق `database.py:929-933`:
> "Must be called BEFORE :func:`initialize` and BEFORE :func:`get_connection` — those would trigger `_create_all_tables` on an apparently empty file and permanently erase the recovery signal."

لو فاتت هذه الخطوة، `initialize` سيَنشئ tables فارغة → الـ recovery signal يَختفي للأبد.

---

## 5. `_validate_sqlite_db_readable(db_path)` (database.py:1023-1058)

```python
def _validate_sqlite_db_readable(db_path: Path) -> None:
    uri = f'file:{db_path}?mode=ro'
    conn = _sqlite3.connect(uri, uri=True, timeout=5)
    try:
        row = conn.execute('PRAGMA integrity_check').fetchone()
        if not row or row[0] != 'ok':
            raise RuntimeError(f'integrity_check failed for {db_path}: {row!r}')
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='cases'"
        ).fetchone()
        if not row:
            raise RuntimeError(f'{db_path} ... has no "cases" table — not a TrademarkMonitor database')
    finally:
        conn.close()
```

### 5.1 فحصان

1. **`PRAGMA integrity_check`**: أعمق من `quick_check` — يَفحص index consistency أيضاً.
2. **`cases` table موجود**: يَتأكد أن الملف فعلاً TrademarkMonitor DB، ليس DB من تطبيق آخر.

### 5.2 الاستخدام

- قبل `restore_from_backup`: تَأكد الـ source صالح.
- بعد copy إلى tmp: تَأكد الـ copy لم يَتلف.
- بعد replace: تَأكد الـ replaced file قابل للقراءة.

### 5.3 read-only + 5s timeout

- `mode=ro` يَمنع side-effects.
- 5s timeout: لا انتظار طويل لو شيء عَلِق.

---

## 6. `restore_from_backup(backup_path, db_path)` (database.py:1061-1156)

الـ public entry point. يُغَلّف `_do_restore_from_backup` بحماية `_restore_in_progress`.

### 6.1 الحماية

```python
global _restore_in_progress
if _restore_in_progress:
    raise RuntimeError('another restore is already in progress')
_restore_in_progress = True
try:
    _do_restore_from_backup(source, target_db, _time.strftime('.broken_%Y%m%d_%H%M%S'))
finally:
    _restore_in_progress = False
```

- الـ flag يَمنع `get_connection` من فتح اتصال أثناء الـ restore.
- الـ `finally` يَضمن مسح الـ flag حتى عند exception.

### 6.2 quarantine_suffix

`.broken_YYYYMMDD_HHMMSS` — timestamp suffix لـ quarantining الملفات القديمة. user يَرى الملف القديم بالاسم `app.db.broken_20260430_120000`.

---

## 7. `_do_restore_from_backup(source, target_db, quarantine_suffix)` (database.py:1161-1566)

الـ state machine الفعلي. ~400 سطر، الأكثر تعقيداً في الـ codebase.

### 7.1 4 Invariants (ذكرها التعليق)

1. **EXIT STATE = ENTRY STATE on failure**: لو فشل، الـ DB في حالتها الأصلية.
2. **EXIT STATE = VALIDATED BACKUP on success**: لو نَجح، الـ DB = backup (مُتحقَّق منه).
3. **NO EXTERNAL CONNECTIONS during execution**: محمي بـ `_restore_in_progress` flag.
4. **CANONICAL PATH IS UNREACHABLE during commit (best-effort)**: عبر directory isolation.

### 7.2 Phase 1: Validate source

```python
_validate_sqlite_db_readable(source)
```
لو الـ backup نفسه تالف → reject فوراً.

### 7.3 Phase 2: Copy → tmp

```python
tmp_path = target_db.with_suffix(target_db.suffix + f'.restore_{secrets.token_hex(4)}.tmp')
shutil.copy2(source, tmp_path)
```

- `.tmp` بـ random suffix لتجنّب collisions.
- `shutil.copy2` يَحفظ metadata.
- نفس volume → الـ replace لاحقاً atomic.

### 7.4 Phase 3: Validate tmp

```python
_validate_sqlite_db_readable(tmp_path)
```
لو الـ copy تَلف أثناء التحويل → reject الـ tmp قبل أي state mutation.

### 7.5 Phase 4 (Best-effort): Directory Isolation

```python
data_dir = target_db.parent
isolated_dir = data_dir.parent / (data_dir.name + '.__restore_in_progress__')
data_dir.rename(isolated_dir)  # قد يَفشل
```

#### الفكرة
بعد الـ rename، الـ directory الأصلي **غير موجود**. أي محاولة `sqlite3.connect(target_db)` تَفشل بـ `FileNotFoundError`. حتى:
- AV scanner.
- Windows Search indexer.
- External processes.
- Future refactor uses `sqlite3.connect` directly.

#### Fallback
لو الـ rename فشل (ERROR_SHARING_VIOLATION من AV scan)، نُسجِّل warning ونَستمر بـ 3 layers فقط:
- sidecars-first.
- runtime guard.
- post-validation.

التعليق `database.py:1378-1399` يُبَرّر هذا: AV scans على ملفات داخل data dir شائعة جداً، جعل الـ rename mandatory = فشل restore متكرر.

### 7.6 Phase 5: Commit (داخل الـ isolated dir)

```python
try:
    # 4a: quarantine sidecars FIRST
    for ext in ('-wal', '-shm'):
        sidecar = Path(str(isolated_target) + ext)
        if sidecar.exists():
            q_sidecar = Path(str(sidecar) + quarantine_suffix)
            sidecar.rename(q_sidecar)
            sidecars_quarantined.append((q_sidecar, sidecar))
    
    # 4b: quarantine original app.db
    if isolated_target.exists():
        q_original = Path(str(isolated_target) + quarantine_suffix)
        isolated_target.rename(q_original)
        original_quarantined = q_original
    
    # 4c: atomic replace — THE commit point
    isolated_tmp.replace(isolated_target)
    isolated_tmp = None
    
    # 4d: post-restore validation
    _validate_sqlite_db_readable(isolated_target)

except Exception as commit_exc:
    # Rollback in REVERSE order
    if original_quarantined is not None:
        original_quarantined.replace(isolated_target)
    for q_sidecar, original_sidecar in reversed(sidecars_quarantined):
        q_sidecar.rename(original_sidecar)
    if isolated_tmp is not None:
        isolated_tmp.unlink(missing_ok=True)
    raise RuntimeError(...)
```

#### Sidecars-first ordering (load-bearing)

التعليق `database.py:1330-1340`:
> "Why sidecars FIRST: If the swap ran before the sidecar quarantine, there would be a window — however brief — where the NEW app.db coexists with the OLD `-wal` / `-shm`. Any observer that opens the DB during that window ... triggers SQLite's WAL replay of the stale `-wal` AGAINST the restored DB — partially undoing the restore before the user ever sees it."

هذا الترتيب **حرج** — قلبه يُعيد F-005 bug.

### 7.7 Phase 6: Un-isolate

```python
finally:
    if isolation_applied:
        try:
            isolated_dir.rename(data_dir)
        except Exception as back_exc:
            logger.critical('could NOT rename isolation directory back ...')
            raise RuntimeError(...)
```

ALWAYS rename back. لو فشل، الـ DB stranded في `.__restore_in_progress__` directory — التطبيق التالي لن يَجدها.

---

## 8. الـ ROLLBACK contract

كل خطوة في الـ commit phase تَفعَل تغيير قابل للـ undo:
- 4a: rename sidecars → undo بـ rename back.
- 4b: rename original → undo بـ rename back.
- 4c: replace tmp → undo بـ replace original back.
- 4d: validation: لا state mutation.

الـ rollback في reverse order. لو rollback نفسه فشل، CRITICAL log.

---

## 9. الـ DON'Ts (مذكورة في التعليق)

التعليق `database.py:1342-1364`:

```
✗ Reorder swap before sidecar quarantine.
✗ Drop post-restore validation.
✗ Log-and-continue on sidecar rename failure (old Branch A).
✗ Copy directly to target_db (old Branch B).
```

كل واحدة منها كانت bug تاريخي.

---

## 10. الـ Tests التي تَحفظ هذا

التعليق `database.py:1366-1374`:

```
tests/test_auto_recovery.py :: TestRestoreFromBackupAtomicCommit
  * test_F005_scenario_A_sidecar_failure_aborts_before_swap
  * test_F005_scenario_B_copy_failure_rolls_back_original
  * test_F005_corrupt_backup_is_rejected_before_any_rename
  * test_F005_post_restore_validation_catches_corrupt_copy
  * test_F005_state_preserved_on_every_failure_injection_point
```

---

## 11. التكامل مع `main.py`

```python
# main.py:_setup_database (تقريبي)
recovery_info = check_recovery_needed()
if recovery_info and recovery_info['needs_recovery']:
    # عرض dialog مع reason + backup_age + cases_count
    if user_clicked_yes:
        try:
            restore_from_backup(recovery_info['latest_backup'])
            # Success → message: "Restored N cases"
        except RuntimeError as exc:
            # Failure → message: "Restore failed, original preserved"
            
initialize()  # ← دائماً، بعد الـ recovery flow
```

---

## 12. الخلاصة

- 4-layer recovery system: detection → user decision → atomic restore → validation.
- `check_recovery_needed` يَكشف "DB فارغ + backup فيه cases".
- `_validate_sqlite_db_readable` يَستخدم integrity_check + cases table check.
- `restore_from_backup` = atomic state machine بـ 4 invariants:
  1. Exit = entry on failure.
  2. Exit = validated backup on success.
  3. No external connections (runtime guard).
  4. OS-level isolation (best-effort).
- 5 phases: validate source → copy tmp → validate tmp → commit (sidecars-first) → un-isolate.
- Rollback في reverse order.
- F-005 fix جذري — ~400 سطر من state machine.
- 5 tests تَحفظ الـ contract.
- Sidecars-first ordering = load-bearing — قلبه يَستعيد الـ bug.
- MAIN-15 fix: URL-encode في paths لـ usernames غير قياسية.

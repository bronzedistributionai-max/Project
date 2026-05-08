# 11 — File Manager (`file_manager.py`)

## 1. الغرض

`modules/file_manager.py` (758 سطر) = copy files إلى per-case folders، open folders، cleanup على case deletion. **لا DB writes**. **لا UI imports**.

## 2. الفكرة الأساسية

- Folder structure: `CASE_FILES_DIR / {case_id} / {filename}`.
- case_id never reused (AUTOINCREMENT).
- Atomic writes: tmp + os.replace.
- SMB retry built-in (3 attempts × exponential backoff).
- Filename sanitization (Windows reserved، traversal، NTFS ADS).

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
copy_files(case_id, file_paths) → (success_count, error_messages)
delete_case_folder(case_id) → bool
open_case_folder(case_id) → bool
copy_logo(case_id, src_path) → filename | None
copy_attachment(case_id, subfolder, src_path) → filename | None
get_case_folder(case_id) → Path  # creates folder
cleanup_orphaned_folders(valid_case_ids) → (removed, failed)
get_file_count() → int
get_folder_size() → int
check_folder_size_warning() → bool
```

### 3.2 FM-01 folder cache (lines 69-80)

```python
_folder_cache: dict[(root, case_id), Path] = {}
_folder_cache_lock = threading.Lock()

def get_case_folder(case_id):
    key = (str(get_files_root()), case_id)
    with _folder_cache_lock:
        cached = _folder_cache.get(key)
        if cached and cached.exists():
            return cached
        folder = get_files_root() / str(case_id)
        folder.mkdir(parents=True, exist_ok=True)
        _folder_cache[key] = folder
        return folder
```

avoid redundant mkdir SMB round-trips (serialization bottleneck).

### 3.3 Issue 011 case-insensitive cache key (lines 153-162)

```python
key = (os.path.normcase(root), case_id)  # Windows case-insensitive FS
```

### 3.4 FB-002 cache invalidation على delete (line 349)

```python
def delete_case_folder(case_id):
    folder = get_case_folder(case_id)
    shutil.rmtree(folder, onerror=_handle_smb_oplock)
    
    # Batch 08 / Snake.md 7.11: verify folder gone (oplock can leave on disk)
    if not folder.exists():
        # FB-002: invalidate cache على success
        with _folder_cache_lock:
            _folder_cache.pop((str(get_files_root()), case_id), None)
        return True
    return False
```

### 3.5 Issue 016 SMB retry (lines 83-126)

```python
def _unlink_with_smb_retry(path):
    for attempt in range(3):
        try:
            path.unlink()
            return
        except PermissionError:
            if attempt < 2:
                time.sleep([0.2, 0.4, 0.8][attempt])
                continue
            raise  # log WARNING + continue (not fatal)
```

windows oplock window (~100-300ms) covered by 3 retries × exponential backoff.

### 3.6 CLI-12 logo atomic copy (lines 426-441)

```python
def copy_logo(case_id, src_path):
    folder = get_case_folder(case_id)
    safe_name = sanitize_user_filename(src_path.name)
    
    # Remove old logo first (data-loss prevention)
    for existing in folder.glob('logo.*'):
        _unlink_with_smb_retry(existing)
    
    # Atomic: tmp + replace
    tmp_path = folder / f"{safe_name}.tmp"
    shutil.copy2(src_path, tmp_path)
    final = folder / safe_name
    os.replace(tmp_path, final)
    return safe_name
```

### 3.7 BUG-07 attachment atomic copy (lines 538-575)

same pattern as CLI-12 but для attachments.

### 3.8 FM-02 retry os.replace (lines 547-563)

```python
for attempt in range(3):
    try:
        os.replace(tmp_path, final)
        return
    except PermissionError:
        if attempt < 2:
            time.sleep([0.2, 0.4, 0.8][attempt])
            continue
        raise
```

Explorer / AV transient locks during replace.

### 3.9 Filename sanitization (Batch 08 / Snake.md 7.1+7.2)

`sanitize_user_filename` (called from path_safety):
- reject: CON، PRN، AUX، NUL، COM1-9، LPT1-9 (Windows reserved).
- strip: trailing dots/spaces.
- reject: NUL bytes.
- reject: path separators (/ \).
- reject: NTFS ADS colons (`file.txt:hidden`).

### 3.10 Batch 08 / Snake.md 7.21 bounded probe (lines 269-284)

```python
# foo_1, foo_2, ..., foo_5 sequential
for i in range(1, _MAX_RENAME_ATTEMPTS):
    candidate = base_name + f"_{i}" + ext
    if not (folder / candidate).exists():
        return candidate

# Then fall back to uuid4 hex suffix
suffix = uuid.uuid4().hex[:8]
return base_name + f"_{suffix}" + ext
```

O(1) instead of 999-step probe.

### 3.11 F-14 file count limit (lines 202-212)

```python
_MAX_FILES_PER_CASE = 50

current_count = len(list(folder.iterdir()))
if current_count + len(remaining_files) > _MAX_FILES_PER_CASE:
    # Skip remaining files, report count
    return success_count, errors
```

returns `(success, errors)` — caller sees how many were skipped.

### 3.12 F-028 5-min age guard (lines 710-735 + Batch 08 / Snake.md 7.22)

```python
def cleanup_orphaned_folders(valid_case_ids):
    for folder in CASE_FILES_DIR.iterdir():
        try:
            cid = int(folder.name)
        except ValueError:
            continue
        if cid in valid_case_ids:
            continue
        
        # F-028: skip folders < 5 min old (race-condition guard)
        ctime = folder.stat().st_ctime  # Batch 08 / Snake.md 7.22: prefer ctime over mtime
        age = time.time() - ctime
        if age < 300:
            continue
        
        try:
            shutil.rmtree(folder)
            removed += 1
        except OSError as e:
            failed.append(folder)
    
    return (removed, failed)
```

ctime (creation time، immutable على Windows) preferred over mtime (bumped على every file change in folder).

### 3.13 Configuration thresholds

- `_MAX_FILES_PER_CASE = 50` (line 174).
- `_MAX_FILE_SIZE_BYTES = 50 MB` (line 175).
- `_MAX_FOLDER_SIZE_BYTES = 100 MB` (line 630).
- `_MAX_RENAME_ATTEMPTS = 5` (line 267).
- `_MAX_PATH_LEN = 240` chars (Windows headroom، line 268).
- Orphan age guard = 300s (5 min، line 728).

## 4. القواعد والضمانات

### 4.1 Atomicity (CLI-12 / BUG-07 / FM-02)
**الضمان**: mid-copy failure لا يُحَطِّم existing file.

### 4.2 SMB retry (Issue 016 / FM-02)
**الضمان**: AV oplock / transient locks absorbed.

### 4.3 FM-01 folder cache
**الضمان**: SMB serialization bottleneck removed.

### 4.4 FB-002 cache invalidation
**الضمان**: delete + re-create case_id (rare but possible) → consistent cache.

### 4.5 Filename sanitization (Batch 08 / Snake.md 7.1+7.2)
**الضمان**: Windows reserved + traversal + ADS attacks blocked.

### 4.6 Bounded probe (Batch 08 / Snake.md 7.21)
**الضمان**: O(1) duplicate handling instead of O(N).

### 4.7 F-14 file count limit
**الضمان**: per-case storage bounded.

### 4.8 F-028 5-min age guard
**الضمان**: cleanup_orphaned_folders لا يُحَطِّم concurrent insert.

### 4.9 Batch 08 / Snake.md 7.22 ctime preference
**الضمان**: file changes داخل folder لا يُؤَخِّر cleanup.

### 4.10 case_id never reused
**الضمان**: assumption (AUTOINCREMENT). future schema change قد يَنتهك.

## 5. الـ Edge cases المُعالَجة

- File not found → error، continue loop.
- Symlinks → rejected (security).
- File > 50 MB → rejected.
- Per-case at 50-file limit → skip remaining، report count.
- Path > 240 chars → rejected.
- Logo / attachment exists → remove old before copy.
- SMB oplock → 3-attempt retry.
- Orphaned folders < 5 min old → skip.
- Windows reserved name → rejected.
- Path traversal → rejected.
- NTFS ADS → rejected.
- Cleanup fails على some folders → return (removed, failed).
- delete_case_folder + oplock leaves dir → verify gone (Batch 08 / Snake.md 7.11).
- Concurrent insert during cleanup → F-028 guard.

## 6. التَعقيدات

- 758 سطر.
- TOCTOU (symlink check + copy) — accepted لـ single-user desktop. unsafe على network storage.
- Folder-size check O(N) walk via rglob (لا cache).
- case_id reuse assumption (AUTOINCREMENT) — FB-002 comment notes future schema risk.

## 7. كسور الحدود

### 7.1 file_manager → utils.files_root
- get() لـ SMB/UNC path routing.

### 7.2 file_manager → utils.path_safety
- sanitize_user_filename، assert_inside، is_safe_subfolder_name.

### 7.3 file_manager → no DB
- pure file ops. role model.

### 7.4 Called by case_service + scheduler + UI common_actions
- consumers acceptable.

## 8. الدليل المختصر

**File**: `modules/file_manager.py` (758 سطر).
**Public**: copy_files، delete_case_folder، open_case_folder، copy_logo، copy_attachment، get_case_folder، cleanup_orphaned_folders، get_file_count، get_folder_size، check_folder_size_warning.
**Helpers**: _unlink_with_smb_retry، _resolve_target_filename.
**Markers**: FM-01، FM-02، FB-002، CLI-12、BUG-07، Issue 011، Issue 016، F-14، F-028، Batch 08 / Snake.md 7.1+7.2+7.11+7.21+7.22.
**Constants**: documented في §3.13.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Per-case folder structure.
- Atomic copy (tmp + replace + retry).
- SMB retry pattern (3 × exponential).
- Folder cache + invalidation.
- Filename sanitization.
- Bounded duplicate handling.
- File count limit per case.
- 5-min age guard على orphan cleanup.
- ctime preference over mtime.
- case_id never reused (assumption).
- delete_case_folder verifies gone.

### 9.2 ما لا يَنتقل بشكله الحالي
- 758-line single file.
- Module-level cache + lock.
- TOCTOU في symlink check (accepted).
- Hardcoded thresholds.

### 9.3 ما هو غير مَحسوم
- شَكل الـ file storage (per-case folder vs object storage).
- شَكل الـ atomic guarantee (tmp+replace vs transaction-like).
- شَكل الـ SMB retry mechanism.
- هل streaming uploads / chunked transfers؟
- هل folder-level versioning؟

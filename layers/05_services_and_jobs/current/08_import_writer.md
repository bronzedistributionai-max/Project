# 08 — Import Writer (`import_writer.py`)

## 1. الغرض

`modules/import_writer.py` (1,214 سطر) = **Stage 3** من import pipeline. atomic write + backup + transaction. receives ImportReport → produces WriteResult.

## 2. الفكرة الأساسية

### 2.1 Single transaction (CR-01)
**Entire import atomic**: single `BEGIN IMMEDIATE … COMMIT` wraps ALL batches.
- per-batch loop = للـ progress + memory only، NOT atomicity boundary.
- failure anywhere = ROLLBACK + nothing written.

### 2.2 Backup BEFORE transaction
- F-38 fix: two-layer fallback (primary BACKUPS_DIR + %TEMP%).
- BackupRequiredError لو both fail.

### 2.3 Generation guard (F-017 / IMP-02)
verify `column_meta_db generation == report.cache_generation_at_capture`. mismatch → abort.

### 2.4 Cancel = ROLLBACK
عبر cancel_event (set من server import session). entire transaction rolled back، return (0, 0, 0, 0).

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
@dataclass
class WriteResult:
    inserted: int
    updated: int
    skipped: int
    statuses_added: int
    backup_path: str

class ImportFailedError(Exception):
    # wraps (message, backup_path, __cause__)
    ...

class BackupRequiredError(Exception):
    # F-38: primary_error + fallback_error
    ...

def write(report, on_duplicate='skip', progress_callback=None, cancel_event=None,
          deferred_date_cols=None, scope=None) → WriteResult
```

### 3.2 Pre-transaction guards

```python
# Empty report → return early
if not report.new and not report.duplicate:
    return WriteResult(0, 0, 0, 0, '')

# F-020: refuse import with fixable items
if report.fixable_items:
    raise ImportFailedError("fix unparseable dates first")

# Backup (F-38: two-layer)
backup_path = _create_backup_with_fallback()
```

### 3.3 CR-01 atomic transaction (lines 1052، 1161-1166)

```python
conn.execute("BEGIN IMMEDIATE")
try:
    # F-017 / IMP-02: generation check
    current_gen = column_meta_db.get_cache_generation(scope)
    if current_gen != report.cache_generation_at_capture:
        raise ImportFailedError("metadata changed between analyze and write")
    
    # Batch loop (progress + memory)
    for batch in chunked(report.new + report.duplicate, batch_size):
        if cancel_event and cancel_event.is_set():
            raise CancelledError()  # ROLLBACK
        
        for row in batch:
            if row in report.new:
                _insert_row(conn, row)
                inserted += 1
            else:
                _update_row(conn, row)  # F-018: AND deleted_at IS NULL
                updated += 1
        
        progress_callback(...)
    
    conn.execute("COMMIT")
except Exception:
    conn.execute("ROLLBACK")
    raise
```

### 3.4 F-018 hardening (lines 771-789، 797-815)

```sql
UPDATE cases
SET ...
WHERE id = ?
  AND version = ?
  AND deleted_at IS NULL  -- F-018: tombstone race blocked
```

version conflict + soft-delete both resolve to skip.

### 3.5 F-013 freeze dict iteration order (lines 653-662، 769-794)

```python
columns = list(values.keys())  # frozen
ordered_values = [values[c] for c in columns]
sql = f"INSERT INTO cases ({','.join(columns)}) VALUES ({','.join(['?']*len(columns))})"
```

prevents column/value lists drifting between builds.

### 3.6 F-005 scope-aware (lines 906-930، 1013-1035، 1182-1185)

scope passed explicitly to:
- `cases_db._ALLOWED_CASE_FIELDS` callable.
- `column_meta_db.get_essential_mapping_with_generation`.
- `column_meta_db.get_column_for_role_safe`.
- write targets non-active workspace correctly.

### 3.7 F-15 status name validation (lines 79-82، 423-433)

reject control chars في status names (NULL bytes that SQLite truncate silently). dropped names → log WARNING + mark `_dropped_status_name`.

### 3.8 F-20 fixable items guard (lines 879-904)

```python
if report.fixable_items:
    raise ImportFailedError(
        "fix unparseable dates before write",
        fixable=report.fixable_items
    )
```

surface dropped status names as warnings.

### 3.9 F-38 two-layer backup (lines 279-387، 949-961)

```python
def _create_backup_with_fallback():
    try:
        # Primary: BACKUPS_DIR
        return _create_backup(BACKUPS_DIR / f"pre_import_{utc_stamp}.db")
    except OSError as e1:
        # Fallback: %TEMP%
        try:
            backup_path = _create_backup(Path(tempfile.gettempdir()) / f"pre_import_{utc_stamp}.db")
            event_bus.publish(Events.BACKUP_FALLBACK_USED, {...})  # non-blocking
            return backup_path
        except OSError as e2:
            raise BackupRequiredError(e1, e2)
```

BackupRequiredError → translate إلى ImportFailedError downstream.

### 3.10 ME-4 re-SELECT after INSERT OR IGNORE (lines 459-474)

```python
conn.execute("INSERT OR IGNORE INTO status_types ...")
status_id = conn.execute("SELECT id FROM status_types WHERE ...").fetchone()
```

rather than relying on lastrowid (version-dependent semantics).

### 3.11 H-6 deferred column_meta updates (lines 963-1196)

column type updates applied **AFTER** transaction commits، not before:
- prevents stale metadata على failed/cancelled import.
- IW-01: apply deferred date types EVEN على zero-row commit (cancel أو all duplicates) so column_meta changes persist.

### 3.12 FTS5 trigger error retry (lines 1125-1148)

```python
try:
    _commit_batch(conn, ...)
except sqlite3.OperationalError as e:
    if database.is_fts_error(e):
        database.rebuild_fts_index(conn)
        _commit_batch(conn, ...)  # retry once
    else:
        raise
```

### 3.13 Configuration thresholds

- `IMPORT_BATCH_SIZE` (default 1000، min 1، max 10000، from settings_db).
- `IMPORT_MAX_ROWS` (default 200,000).
- `IMPORT_PEAK_MEMORY_MB_BUDGET` = 500 MB.
- `MAX_BACKUPS` (from settings_db).
- `_DEFAULT_STATUS_COLOR` = '#AAAAAA'.

### 3.14 KNOWN LIMITATION (lines 1209-1212)

`Events.IMPORT_COMPLETED` NOT published here — QThread event loop not active.
Caller (`_ImportWriteWorker._on_done` على main thread) responsible for publish.

## 4. القواعد والضمانات

### 4.1 CR-01 atomic transaction
**الضمان**: import succeeds entirely or rolls back entirely.
**لو ضاع**: partial state corruption.

### 4.2 Backup BEFORE transaction (F-38)
**الضمان**: rollback safety net.
**لو ضاع**: no recovery path.

### 4.3 F-017 generation guard
**الضمان**: metadata churn detected.
**لو ضاع**: stale metadata → wrong column writes.

### 4.4 F-018 tombstone race
**الضمان**: soft-deleted rows لا تَأخذ updates.

### 4.5 F-013 frozen column order
**الضمان**: column/value lists لا تَدْرِف.

### 4.6 F-005 scope-aware
**الضمان**: cross-workspace import correct.

### 4.7 F-15 control char rejection
**الضمان**: SQLite silent truncation blocked.

### 4.8 F-20 fixable items guard
**الضمان**: لا silent date drops.

### 4.9 ME-4 re-SELECT
**الضمان**: status_id correct regardless of lastrowid behavior.

### 4.10 H-6 / IW-01 deferred column_meta
**الضمان**: stale metadata blocked على failed import. successful zero-row import persists meta changes.

### 4.11 Cancel = ROLLBACK
**الضمان**: cancelled import doesn't leave partial data.

### 4.12 FTS5 retry
**الضمان**: trigger errors auto-rebuild + retry.

## 5. الـ Edge cases المُعالَجة

- Empty report (no new + no duplicate) → return early (0,0,0,0).
- Fixable items present → reject (F-020).
- Generation mismatch → abort.
- Backup primary fails → %TEMP% fallback (F-38).
- Both backups fail → BackupRequiredError → ImportFailedError.
- FTS5 trigger error → rebuild + retry.
- Version conflict على UPDATE → skip (F-018).
- Soft-deleted row → skip (F-018).
- Status name validation failure → log + drop + mark.
- Formula cells scrubbed from importer → surface count to UI.
- Cancel mid-batch → ROLLBACK + return (0,0,0,0).
- Cancel + zero rows → IW-01 deferred meta still persists.
- INSERT OR IGNORE with status → re-SELECT (ME-4).

## 6. التَعقيدات

- 1,214 سطر.
- Multi-batch transaction.
- Two-layer backup fallback.
- Deferred meta updates (post-commit timing).
- FTS5 retry path.
- Scope plumbing.
- Generation guard interaction with validator.

## 7. كسور الحدود

### 7.1 import_writer → cases_db، column_meta_db، settings_db (Repository)
- direct calls. acceptable لأنه orchestration of writes.

### 7.2 import_writer → database (Engine)
- get_connection()، rebuild_fts_index()، is_fts_error.
- direct Engine access for transaction management.

### 7.3 import_writer → utils.helpers
- BACKUPS_DIR، cleanup_backups.

### 7.4 import_writer → event_bus
- BACKUP_FALLBACK_USED publish.

### 7.5 import_writer → utils.date_utils
- utc_filename_stamp، normalize_deadline_field.

### 7.6 KNOWN: caller publishes IMPORT_COMPLETED
- import_writer doesn't publish (no event loop).
- Cross-layer guarantee: caller responsible.

## 8. الدليل المختصر

**File**: `modules/import_writer.py` (1,214 سطر).
**Public**: write، WriteResult، ImportFailedError، BackupRequiredError.
**Markers**: CR-01، F-005، F-013، F-015، F-017، F-018، F-020، F-37، F-38، ME-4، H-6، IW-01، IMP-01، IMP-02.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- CR-01 single transaction.
- Backup BEFORE transaction (with fallback).
- Generation guard (F-017).
- Tombstone race protection (F-018).
- Frozen column order (F-013).
- Scope plumbing (F-005).
- Control char validation (F-15).
- Fixable items guard (F-20).
- Re-SELECT pattern (ME-4).
- Deferred meta updates (H-6 + IW-01).
- Cancel = ROLLBACK.
- FTS5 retry once.
- Caller publishes IMPORT_COMPLETED (cross-layer).

### 9.2 ما لا يَنتقل بشكله الحالي
- 1,214-line single file.
- Direct Engine coupling (database.get_connection).
- Multi-layer backup fallback hardcoded.
- KNOWN LIMITATION: Events.IMPORT_COMPLETED NOT published here.

### 9.3 ما هو غير مَحسوم
- شَكل الـ atomicity (single transaction vs saga vs CRDT).
- شَكل الـ backup (file copy vs WAL vs cloud snapshot).
- شَكل الـ generation guard (counter vs hash vs version).
- شَكل الـ progress reporting.
- شَكل الـ deferred meta updates (post-commit vs separate queue).
- هل streaming write يَنفع (لا batch loop)؟

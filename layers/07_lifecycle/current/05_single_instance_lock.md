# 05 — Single-Instance Lock (main.py)

## 1. الغرض

main.py يَضمن أن instance واحد فقط يَعمل على PC. لو second instance يُحاول، يُحَرِّك الـ existing window عبر show-signal coordination.

> **ملاحظة**: launcher.py له PID lock مُسْتَقِل لـ server-mode (F-06 — راجع `07_server_launcher.md`). هذا التقرير = main.py-side single-instance.

## 2. الفكرة الأساسية

### 2.1 Windows .lock file مع PID + msvcrt.locking
- File location: `%TEMP%/TrademarkMonitor.lock` (مع MAIN-01 fallback).
- Content: PID of holder.
- Lock: `msvcrt.locking(fd, LK_NBLCK, 1)` — non-blocking exclusive byte lock.

### 2.2 Show-signal coordination
- Existing instance polls a "show signal" file.
- Second instance writes show-signal + exits (no error).
- Existing instance brings window to front + deletes signal.

### 2.3 atexit safety net (MAIN-13)
Lock release fires على EVERY sys.exit() path.

### 2.4 MAIN-07 force-remove
After release، unlink lock file (best-effort).

## 3. السلوكيات الفعلية

### 3.1 _acquire_single_instance_lock (line 671)

```python
def _acquire_single_instance_lock() → bool:
    """Returns True لو acquired، False لو another instance running."""
    
    lock_path = _get_lock_path()
    
    try:
        # MAIN-03: open + write PID
        # Open file BEFORE write (no empty-file race)
        fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT)
        
        # MAIN-14: catch ANY exception
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)  # non-blocking
        except OSError:
            # Lock held by another process
            os.close(fd)
            return False
        
        # We have the lock. Read existing PID before truncate
        existing_pid = _read_pid_from_lock(fd)
        
        # MAIN-04: stale lock detection
        if existing_pid and not _is_process_alive(existing_pid):
            logger.warning(f'Stale lock from PID {existing_pid} — taking over')
        
        # MAIN-03: truncate + write our PID
        os.lseek(fd, 0, 0)
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        os.fsync(fd)
        
        # Stash handle on _app
        _app._lock_handle = os.fdopen(fd, 'r+b')
        _app._lock_path = lock_path
        return True
    
    except Exception:
        # MAIN-14: catch ANY exception (e.g. permission denied)
        return False
```

### 3.2 _release_single_instance_lock (atexit، line 2334)

```python
@atexit.register
def _release_single_instance_lock():
    """MAIN-13: fires on EVERY sys.exit() path."""
    try:
        if _app._lock_handle:
            msvcrt.locking(_app._lock_handle.fileno(), msvcrt.LK_UNLCK, 1)
            _app._lock_handle.close()
        if _app._lock_path:
            try:
                os.remove(_app._lock_path)  # MAIN-07: force-remove
            except OSError:
                pass  # best-effort
    except Exception:
        pass  # never raise from atexit
```

### 3.3 _get_lock_path (MAIN-01، line 723)

```python
def _get_lock_path() → Path:
    """MAIN-01: locks في BASE_DIR، fallback to %TEMP% on permission denied."""
    candidates = [
        helpers.BASE_DIR / 'TrademarkMonitor.lock',
        Path(tempfile.gettempdir()) / 'TrademarkMonitor.lock',
    ]
    
    for path in candidates:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            return path
        except OSError:
            continue
    
    # All failed → use first as fallback (will fail acquire later)
    return candidates[-1]
```

### 3.4 Show-signal coordination (lines 2329-2331، 2906)

```python
# In main():
if not _acquire_single_instance_lock():
    # Another instance running. Write show-signal.
    _write_show_signal()
    return  # exit silently، no error
```

### 3.5 Show-signal polling (existing instance، lines 2906-2920)

```python
def check_queue():
    # MAIN-05: delete stale show-signal على startup
    # (handled في boot)
    
    # MAIN-14: check show-signal (no throttle)
    if _show_signal_exists():
        _delete_show_signal()
        _bring_window_to_front()
```

### 3.6 _write_show_signal (line 788)

```python
def _write_show_signal():
    """Write empty file لـ trigger existing instance show."""
    signal_path = helpers.BASE_DIR / 'show.signal'
    try:
        signal_path.touch()
    except OSError:
        pass  # best-effort
```

### 3.7 _bring_window_to_front

```python
def _bring_window_to_front():
    if _app.root:
        _app.root.show()
        _app.root.raise_()
        _app.root.activateWindow()
```

### 3.8 MAIN-08 separate sentinels

For other state (e.g. daily reset)، use distinct sentinels for "gave up" vs "succeeded". Mentioned here as pattern: `_daily_reset_gave_up_date` separate from success state.

### 3.9 PID write before truncate (MAIN-03)

Pre-fix race: truncate file → empty file briefly visible → another reader sees empty → wrong decision.
Post-fix: write new PID over old، then truncate any extra bytes.

### 3.10 MAIN-04 return True/False on stale-lock break

```python
# MAIN-04: explicit return on stale-lock detection
if existing_pid and not _is_process_alive(existing_pid):
    return True  # took over stale lock
```

## 4. القواعد والضمانات

### 4.1 MAIN-13 atexit + every exit path
**الضمان**: lock released على crash، signal، sys.exit، normal quit.
**Tripwire**: لو future code calls os._exit() → atexit DOES NOT fire (intentional لـ restart).

### 4.2 MAIN-01 BASE_DIR + %TEMP% fallback
**الضمان**: lock file location workable على read-only LOCALAPPDATA.

### 4.3 MAIN-03 PID write before truncate
**الضمان**: لا empty-file race.

### 4.4 MAIN-04 return on stale-lock break
**الضمان**: explicit handling لـ stale.

### 4.5 MAIN-05 delete stale show-signal على startup
**الضمان**: stale signal لا يُحَرِّك window unnecessarily.

### 4.6 MAIN-07 force-remove lock file
**الضمان**: stale lock file cleaned up.

### 4.7 MAIN-14 catch ANY exception
**الضمان**: lock acquisition failure → return False (لا crash).

### 4.8 Show-signal silent exit
**الضمان**: second instance لا يُظهر error to user.

### 4.9 _is_process_alive check
**الضمان**: stale lock detection (process dead but file remains).

### 4.10 atexit best-effort
**الضمان**: never raise من atexit.

## 5. الـ Edge cases المُعالَجة

- BASE_DIR read-only → MAIN-01 fallback to %TEMP%.
- Permission denied على lock file → MAIN-14 return False.
- Existing instance crashed (file remains، no lock held) → MAIN-04 stale takeover.
- Existing instance alive → MAIN-04 return False + show-signal.
- Empty lock file → MAIN-03 detection + take over.
- Stale show-signal على boot → MAIN-05 delete.
- Lock file cannot be removed (file in use، permission) → suppressed + log.
- Process exits via os._exit() (restart) → atexit DOES NOT fire (intentional).
- Process killed via Task Manager → lock NOT released (file remains، next start = stale takeover).
- BASE_DIR doesn't exist → MAIN-01 mkdir parents.

## 6. التَعقيدات

- Windows-only (msvcrt.locking).
- Cross-platform fcntl.flock not used (Windows is target).
- atexit + signal handler interaction (signal → flag → check_queue → quit → atexit).
- Show-signal polling adds overhead (~1s tick).
- Stale lock detection requires _is_process_alive (PID-based).
- File-based IPC fragile (filesystem corruption، permissions، NFS).

## 7. كسور الحدود

### 7.1 main.py uses msvcrt + os low-level
- Windows-specific.
- acceptable في Windows-only deployment.

### 7.2 main.py writes إلى BASE_DIR / %TEMP%
- Configuration & Identity (helpers.BASE_DIR).
- acceptable cross-cutting.

### 7.3 main.py uses atexit
- standard library.
- acceptable.

### 7.4 Show-signal polling في check_queue
- main loop tick.

### 7.5 No cross-platform abstraction
- linux/macOS would use fcntl.flock + signal-based IPC.
- لا code path للـ that.

## 8. الدليل المختصر

**Functions**:
- `_acquire_single_instance_lock` — line 671.
- `_release_single_instance_lock` — atexit، line 2334.
- `_get_lock_path` — line 723.
- `_write_show_signal` — line 788.
- `_bring_window_to_front`.
- `_is_process_alive`.

**State**:
- `_app._lock_handle` (file handle).
- `_app._lock_path` (Path).

**Files**:
- `BASE_DIR / 'TrademarkMonitor.lock'` (or `%TEMP%/...` fallback).
- `BASE_DIR / 'show.signal'`.

**Markers**: MAIN-01، MAIN-03، MAIN-04، MAIN-05، MAIN-07، MAIN-13، MAIN-14.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Single-instance enforcement (one instance per machine).
- Show-signal coordination (existing instance window-front).
- atexit safety net.
- Stale-lock detection (PID-based + dead-process check).
- Force-remove lock file على release.
- BASE_DIR + %TEMP% fallback.
- Catch-any-exception على acquire.
- Silent exit على second instance (no error to user).

### 9.2 ما لا يَنتقل بشكله الحالي
- Windows-specific msvcrt.locking.
- File-based show-signal IPC.
- Module-level `_app._lock_*` state.
- Hardcoded lock filename.

### 9.3 ما هو غير مَحسوم
- شَكل الـ single-instance enforcement (file lock vs IPC vs DBus vs cross-platform abstraction).
- شَكل الـ show-signal coordination (file polling vs IPC message vs DBus signal).
- شَكل الـ stale-lock detection (PID-based vs heartbeat vs lock service).
- هل multi-user على same machine يُدعَم (per-user locks)؟
- هل cross-platform support يُضاف؟
- هل service mode يُضاف (single instance per OS service)؟

# 08 — Startup Manager (`startup_manager.py`)

## 1. الغرض

`utils/startup_manager.py` (212 سطر) = Windows Registry management لـ auto-startup. يَحفظ entry في `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` لتشغيل التَطبيق على Windows login.

**Identity decision**: هل التَطبيق يَنطلق مع OS؟

## 2. الفكرة الأساسية

### 2.1 User-scoped Registry
- HKCU = current user.
- لا administrator privileges مَطلوبة.

### 2.2 Frozen-only
- Skip Registry ops في dev mode.
- Reason: register Python interpreter لا يَنفع.

### 2.3 MAIN-11 always-quote path
Pre-fix: heuristic "quote إذا space" → broke على paths مع `&`، `^`، `%`.
Post-fix: ALWAYS quote (handles all metacharacters).

### 2.4 Path mismatch detection
`os.path.normcase()` لـ Windows case-insensitive FS. Detects relocation/reinstall.

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
def enable() → None:
    """Add/update Registry startup entry."""

def disable() → None:
    """Remove Registry entry. No-op لو missing."""

def is_enabled() → bool:
    """True iff entry exists AND points to current executable."""
```

### 3.2 enable() flow

```python
def enable():
    if not _is_frozen():
        logger.debug("dev mode: skipping Registry op")
        return
    
    exe_path = sys.executable
    quoted = f'"{exe_path}"'  # MAIN-11: ALWAYS quote
    
    key = winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        0,
        winreg.KEY_SET_VALUE
    )
    winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, quoted)
    winreg.CloseKey(key)
```

### 3.3 disable() flow

```python
def disable():
    if not _is_frozen():
        return
    
    try:
        key = winreg.OpenKey(..., winreg.KEY_SET_VALUE)
        winreg.DeleteValue(key, APP_NAME)
    except FileNotFoundError:
        pass  # already removed (no-op)
```

### 3.4 is_enabled() flow

```python
def is_enabled() → bool:
    if not _is_frozen():
        return False
    
    try:
        key = winreg.OpenKey(..., winreg.KEY_READ)
        value, _ = winreg.QueryValueEx(key, APP_NAME)
    except FileNotFoundError:
        return False
    except OSError as e:
        logger.warning(f"Registry read failed: {e}")
        return False
    
    # Strip quotes for comparison
    stripped = value.strip('"')
    
    # MAIN-11: case-insensitive comparison (Windows FS)
    return os.path.normcase(stripped) == os.path.normcase(sys.executable)
```

### 3.5 _is_frozen check (lines 44-51)

```python
def _is_frozen() → bool:
    return getattr(sys, 'frozen', False)
```

PyInstaller sets `sys.frozen = True` على bundle.

### 3.6 Dev-mode silent skip

```python
if not _is_frozen():
    logger.debug("dev mode: skipping startup_manager op")
    return  # or return False for is_enabled
```

## 4. القواعد والضمانات

### 4.1 MAIN-11 always-quote
**الضمان**: paths مع metacharacters لا تَكسر boot.
**لو ضاع**: silent boot-time parse failure على special chars.

### 4.2 Frozen-only execution
**الضمان**: dev environment لا يَكتب Registry بـ Python interpreter.
**لو ضاع**: Registry pollution + auto-launch broken Python على boot.

### 4.3 disable() idempotent
**الضمان**: لا error لو entry missing.

### 4.4 is_enabled() case-insensitive
**الضمان**: Windows FS conventions respected.

### 4.5 OSError graceful
**الضمان**: Registry access errors logged + return False.
**لو ضاع**: app crashes على Registry permission issues.

### 4.6 No admin required
**الضمان**: HKCU scope = user-level.

## 5. الـ Edge cases المُعالَجة

- Path with trailing backslash → `os.path.normcase()` normalizes.
- Quoted vs unquoted في Registry → strip quotes قبل comparison.
- FileNotFoundError على read/disable → return False / no-op.
- OSError (permission) → log warning + return False.
- Dev mode → all ops silent skip.
- Path metacharacters (`&`، `^`، `%`) → MAIN-11 always quote.
- App relocated (different path) → is_enabled() returns False (مَعنوي: stale entry).
- App reinstalled to new path → enable() overwrites.

## 6. التَعقيدات

- 212 سطر — small.
- Windows-only (no macOS/Linux support).
- Trust `sys.executable` accuracy (guaranteed in frozen mode).
- Caller must handle OSError display (UI layer).
- Stale entry على relocation = silent (is_enabled False).

## 7. كسور الحدود

### 7.1 startup_manager → utils.helpers (APP_NAME)
- canonical app name.

### 7.2 No DB / event_bus / UI imports
- pure Registry I/O.
- **Role model** للـ standalone primitives.

### 7.3 Consumed by:
- settings_window.py (UI for toggling).
- main.py (لو RUN_ON_STARTUP setting changed).

### 7.4 Cross-cutting with local_settings.py
- START_ON_BOOT key reflects state.
- Sync logic likely في settings_window.

## 8. الدليل المختصر

**File**: `utils/startup_manager.py` (212 سطر).

**Public surface**: enable, disable, is_enabled.

**Helper**: _is_frozen.

**Markers**: MAIN-11.

**Registry key**: `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`.
**Value name**: `APP_NAME` (TrademarkMonitor).
**Value data**: `"<quoted-exe-path>"` (MAIN-11).

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- HKCU scope (no admin).
- Always-quote path (MAIN-11).
- Frozen-only execution (skip dev).
- Path mismatch detection (case-insensitive).
- Disable idempotent.
- OSError graceful.
- No dependencies على project modules (role model).

### 9.2 ما لا يَنتقل بشكله الحالي
- Windows-only (winreg).
- 212-line single file.
- Trust sys.executable accuracy.

### 9.3 ما هو غير مَحسوم
- شَكل الـ auto-startup mechanism (Registry vs LaunchAgent vs systemd vs Task Scheduler).
- شَكل الـ cross-platform support (macOS launchd، Linux systemd user units).
- شَكل الـ identity (per-user HKCU vs system-wide HKLM).
- هل service mode (Windows service installation) يُضاف؟
- هل startup arguments يُضافون (e.g. --minimized، --silent)?

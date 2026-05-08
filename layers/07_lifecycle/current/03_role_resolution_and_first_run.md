# 03 — Role Resolution & First-Run Wizard

## 1. الغرض

كيف يُحَدِّد main.py الدور (standalone / server / client) ومتى يُشَغِّل first-run wizard.

## 2. الفكرة الأساسية

### 2.1 Two-phase role detection

| Phase | Function | When |
|-------|----------|------|
| **Module-load** | `_install_rpc_proxies_if_client` (line 83) | At import time of main.py module |
| **Main-level** | `_resolve_role()` (line 339) | Inside `main()` function |

### 2.2 Why two-phase?

Client mode requires `api_client` proxies installed في `sys.modules` BEFORE any UI module imports `cases_db` (else they bind to real local module). Module-load phase = early defensive install.

### 2.3 Late-wizard restart (MAIN-11)

If first-run wizard saves role=client AFTER module-load installed proxies as standalone، the local-name bindings already point to real modules. **Restart process** with TRADEM_LATE_WIZARD_RESTART_ENV env var (loop guard).

### 2.4 R4-13 Component C
3-role schema documented في `00_INITIAL_LAYER_MAP.md`.

## 3. السلوكيات الفعلية

### 3.1 Module-load phase (`_install_rpc_proxies_if_client`، lines 83-258)

```python
def _install_rpc_proxies_if_client():
    # Skip during pytest (line 144)
    if os.environ.get('PYTEST_CURRENT_TEST'):
        return
    
    # Skip if no config file exists (line 161-167)
    if not app_config.exists():
        return
    
    try:
        cfg = app_config.load()
        role = cfg.get('role', 'standalone')
        
        if role == 'client':
            # Install RPC proxies into sys.modules
            api_client.configure(
                base_url='http://placeholder',  # real config later
                token=cfg['token'],
                ...
            )
            api_client.install_into_sys_modules()
    
    except Exception as e:
        # MAIN-02: set _EARLY_CLIENT_CONFIG_BROKEN if config exists
        if app_config.exists():
            global _EARLY_CLIENT_CONFIG_BROKEN
            _EARLY_CLIENT_CONFIG_BROKEN = True
        # Fall back to standalone (line 188)
```

### 3.2 Main-level phase (`_resolve_role`، lines 339-546)

```python
def _resolve_role() → str:
    """Returns 'standalone' | 'server' | 'client'."""
    
    # No config → first-run wizard
    if not app_config.exists():
        # R3-4 + MAIN-12
        accepted = _show_first_run_wizard()
        if not accepted:
            # User cancelled → fall back to standalone
            return 'standalone'
        # Wizard wrote app_config.json
        app_config.invalidate_cache()  # F-009: re-read after wizard
    
    # Load config
    try:
        cfg = app_config.load()
        role = cfg.get('role', 'standalone')
    except ConfigError as e:
        # MAIN-02: critical + sys.exit(1)
        _show_critical_dialog('Configuration error', str(e))
        sys.exit(1)
    
    # R9-4: fail loud on invalid role
    if role not in ('standalone', 'server', 'client'):
        _show_critical_dialog('Invalid role', f'Unknown role: {role}')
        sys.exit(1)
    
    # MAIN-11: late-wizard restart for client mode
    if role == 'client' and not _EARLY_PROXIES_INSTALLED:
        # Wizard saved role=client AFTER module-load
        # Real modules already bound → must restart
        _trigger_restart_with_env('TRADEM_LATE_WIZARD_RESTART_ENV')
        # If restart succeeds → os._exit(0)
        # If restart fails → MAIN-11 dialog + fall through to standalone
    
    # Sentry post-role re-init (lines 2628-2630)
    _maybe_initialize_sentry()
    
    # Client-mode setup
    if role == 'client':
        # Resolve real endpoint
        api_client.resolve_endpoint()
        api_client.configure(real_base_url, token, fingerprint, ...)
        
        # Health probe (5s timeout، version check)
        try:
            health = api_client.health(timeout=5.0)
            if health['version'] != APP_VERSION:
                _show_critical_dialog('Version mismatch', ...)
                sys.exit(1)
        except Exception as e:
            _show_critical_dialog('Server unreachable', ...)
            sys.exit(1)
        
        # Second install (defensive)
        api_client.install_into_sys_modules()
        
        # Defensive post-check (MAIN-02 / MAIN-16)
        if not isinstance(cases_db, _RemoteModule):
            _show_critical_dialog('Proxies not installed', ...)
            sys.exit(1)
    
    return role
```

### 3.3 First-run wizard (`_show_first_run_wizard`، lines 282-300)

```python
def _show_first_run_wizard() → bool:
    """Show modal first-run wizard. Returns True if Accepted."""
    # Create QApplication if needed (line 293)
    qt_app = QApplication.instance() or QApplication(sys.argv)
    
    dialog = FirstRunDialog()
    result = dialog.exec()
    
    return result == QDialog.DialogCode.Accepted
```

### 3.4 Welcome wizard re-open (`_show_welcome_wizard`، lines 1318-1401)

```python
def _show_welcome_wizard():
    """Reopen first-run wizard from tray menu (Patch 1 #19)."""
    old_role = app_config.get('role', 'standalone')
    
    dialog = FirstRunDialog()
    result = dialog.exec()
    
    if result != QDialog.DialogCode.Accepted:
        return
    
    # MAIN-16: Detect role change
    new_role = app_config.get('role')
    if new_role != old_role:
        if _ask_confirmation('Role changed. Restart?'):
            _trigger_restart_with_env('TRADEM_LATE_WIZARD_RESTART_ENV')
```

### 3.5 Restart logic (lines 397-544)

```python
def _trigger_restart_with_env(env_var_name):
    """Restart process with env override."""
    
    # Loop guard (line 326-328)
    if os.environ.get(env_var_name):
        # Already restarted, prevent infinite loop
        _show_critical_dialog('Restart loop detected', ...)
        sys.exit(1)
    
    new_env = {**os.environ, env_var_name: '1'}
    
    try:
        # Try QProcess.startDetached first
        success = QProcess.startDetached(sys.executable, sys.argv, env=new_env)
        if success:
            os._exit(0)
        
        # Fallback to subprocess.Popen
        subprocess.Popen([sys.executable, *sys.argv], env=new_env)
        os._exit(0)
    
    except Exception as e:
        # F-001 audit: never strand user on failed respawn
        _show_critical_dialog('Restart failed', str(e))
        # Fall through to standalone (line 437-444)
```

## 4. القواعد والضمانات

### 4.1 R3-4 first-run wizard flow
**الضمان**: missing config → modal wizard → user explicit choice.

### 4.2 MAIN-12 honor wizard return value
**الضمان**: cancelled wizard → standalone fallback (لا silent client default).

### 4.3 R9-4 fail loud on invalid role
**الضمان**: unknown role → critical + exit (لا silent fallback).

### 4.4 MAIN-02 fail-closed على config corrupt
**الضمان**: config exists but unreadable → critical + sys.exit(1) (prevent silent client→standalone demotion).

### 4.5 F-009 re-read config after wizard
**الضمان**: invalidate_cache() pattern.

### 4.6 MAIN-11 late-wizard restart
**الضمان**: role change AFTER module-load → process restart.
**Loop guard**: TRADEM_LATE_WIZARD_RESTART_ENV.

### 4.7 MAIN-16 role change detection (welcome wizard)
**الضمان**: re-opened wizard + role change → prompt restart.

### 4.8 Module-load PYTEST_CURRENT_TEST skip
**الضمان**: tests don't trigger proxy install.

### 4.9 Module-load skip لو no config
**الضمان**: first-run بدون config → no early install.

### 4.10 Defensive post-check (proxies installed)
**الضمان**: cases_db is _RemoteModule في client mode.

### 4.11 Health probe + version check
**الضمان**: client-server version mismatch caught at boot.

### 4.12 F-001 audit: never strand user
**الضمان**: failed respawn → fall through to standalone (لا hung process).

### 4.13 Loop guard via env var
**الضمان**: restart loop detection.

## 5. الـ Edge cases المُعالَجة

- No config + wizard cancelled → standalone fallback (MAIN-12).
- No config + wizard accepted but writes invalid → MAIN-02 dialog + sys.exit(1).
- Config exists but corrupt → MAIN-02 + sys.exit(1).
- Role unknown → R9-4 fail loud.
- Late-wizard role=client → MAIN-11 restart.
- Restart loop → env var detection + critical dialog.
- Restart failed (QProcess + subprocess fail) → fall through to standalone (F-001).
- Welcome wizard role change → MAIN-16 prompt + restart.
- Welcome wizard role same → no restart.
- Pytest active → skip module-load proxy install.
- Health probe timeout → critical + exit.
- Version mismatch → critical + exit.
- Proxies not installed (client) → critical + exit.

## 6. التَعقيدات

- Two-phase detection (module-load + main-level).
- Late-wizard restart workaround.
- Loop guard via env var.
- Defensive post-checks (proxies installed، health، version).
- Sentry post-role re-init.
- Module-load partial config handling (_EARLY_CLIENT_CONFIG_BROKEN sentinel).

## 7. كسور الحدود

### 7.1 main.py imports api_client, app_config, FirstRunDialog
- acceptable orchestration.

### 7.2 Module-load phase imports app_config + api_client
- happens at import time.
- side effect-free لو no config (skip path).

### 7.3 _trigger_restart_with_env uses QProcess + subprocess
- Qt + Python integration.

### 7.4 Welcome wizard from tray menu
- tray.py (UI) → main._show_welcome_wizard.
- callback pattern.

## 8. الدليل المختصر

**Functions**:
- `_install_rpc_proxies_if_client` — line 83.
- `_resolve_role` — line 339.
- `_show_first_run_wizard` — line 282.
- `_show_welcome_wizard` — line 1318.
- `_trigger_restart_with_env` — line 397.

**Globals**:
- `_EARLY_INSTALL_OUTCOME`.
- `_EARLY_CLIENT_CONFIG_BROKEN`.
- `_EARLY_PROXIES_INSTALLED`.

**Markers**: MAIN-02، MAIN-11، MAIN-12، MAIN-16، R3-4، R4-13، R9-4، F-009، F-001 audit، Patch 1 #19.

**Env vars**:
- `PYTEST_CURRENT_TEST` (skip module-load).
- `TRADEM_LATE_WIZARD_RESTART_ENV` (loop guard).

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- 3-role schema (standalone / server / client).
- Two-phase detection (module-load + main-level).
- First-run wizard modal flow.
- MAIN-12 honor cancelled wizard.
- R9-4 fail loud on invalid role.
- MAIN-02 fail-closed config corrupt.
- F-009 re-read after wizard.
- MAIN-11 late-wizard restart with loop guard.
- MAIN-16 role change detection.
- Defensive post-checks (proxies، health، version).
- F-001 audit fail-safe (never strand user).

### 9.2 ما لا يَنتقل بشكله الحالي
- Module-load proxy install pattern (sys.modules monkey-patch).
- Restart workaround (env var + QProcess).
- Module-level `_EARLY_*` globals.

### 9.3 ما هو غير مَحسوم
- شَكل الـ role resolution (config + wizard vs CLI flag vs env var).
- شَكل الـ proxy install (sys.modules vs explicit injection vs DI).
- شَكل الـ restart mechanism (process restart vs hot reload).
- شَكل الـ first-run wizard (modal dialog vs cloud onboarding vs workflow).
- هل multi-step wizard للـ server setup يُضاف؟

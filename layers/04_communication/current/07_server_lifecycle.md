# 07 — Server Lifecycle (`launcher.py` + `cutover_verify.py`)

## 1. الغرض

`server/launcher.py` (869 سطر) = bootstrap للـ uvicorn server thread + PID lock + TLS resolution + graceful shutdown.
`server/cutover_verify.py` (122 سطر) = post-merge audit tool لـ verify كل attachment-row في DB يُطابِق ملف على disk.

## 2. الفكرة الأساسية

### 2.1 Single source of truth = OS file lock (F-06)
- PID file content = advisory only.
- `msvcrt.locking` (Windows) / `fcntl.flock` (POSIX) = authoritative.
- Stale PID detection via decision matrix (lines 123-147).

### 2.2 Server thread lifecycle
```
launcher.start_rpc_server()
  ├── acquire PID lock (or fail fast)
  ├── load app_config
  ├── resolve TLS paths (auto-gen self-signed إن لزم)
  ├── rpc_app.configure(token، additional_tokens)
  ├── set rpc_app initial state (init-error if DB broken)
  ├── subscribe change_log handlers (F-004 strong refs)
  ├── start uvicorn daemon thread
  ├── wait 5s for server.started flag (F-002)
  ├── start LAN discovery responder (لو enabled)
  └── return control
```

### 2.3 Graceful shutdown (R5-6)
```
launcher.shutdown(timeout)
  ├── unsubscribe change_log handlers (SRV-08)
  ├── unfreeze active scope (SRV-08)
  ├── write_lock drain probe (best-effort)
  ├── uvicorn.Server.should_exit = True (graceful)
  ├── wait timeout
  ├── force_exit = True if needed
  ├── wait + thread join
  └── PID lock release
```

### 2.4 cutover_verify
- Audit tool — read-only.
- Walks every attachment-row في DB.
- Verifies ملف موجود في case folder.
- Writes orphans report إلى CSV.
- Exit codes: 0=clean، 2=orphans found، 1=error.
- Idempotent.

## 3. السلوكيات الموجودة — launcher.py

### 3.1 PID lock (F-06)

```python
# Decision matrix (lines 123-147):
#
# | PID file exists | OS lock acquirable | Action |
# |-----------------|---------------------|--------|
# | No              | n/a                 | Acquire |
# | Yes (empty)     | Yes (stale)         | Acquire (F-06: stale lock) |
# | Yes (PID alive) | No (held)           | Refuse — server running |
# | Yes (PID dead)  | Yes (stale)         | Acquire (F-06: stale lock) |
# | Yes             | Cannot determine    | Refuse (conservative) |
```

**OS lock = source of truth**. PID file content = advisory.

**TOCTOU fix** (F-06): the lock acquire is atomic with PID file write.

### 3.2 TLS resolution (`_resolve_tls_paths`)
```python
def _resolve_tls_paths(actual_bind_host, app_config) → tuple[cert_path, key_path] | (None, None)
```

**Decisions**:
- HTTPS configured + paths valid → use them.
- HTTPS configured + no paths → call `tls_cert.ensure_self_signed_cert(advertise_host)`.
- HTTP only → return (None, None).
- F-26: refuse plaintext HTTP على non-loopback bind host بدون explicit `tls_required=false`.

**SRV-TLS-RACE**: `actual_bind_host` (الـ bound socket) passed إلى `_resolve_tls_paths` — لا inferred من config (timing race).

**SRV-TLS-RACE FIX** (lines 571-597): self-heal fallback لو `_resolve_tls_paths` returns (None, None) للـ HTTPS case.

### 3.3 R6-13 DB init error handling
لو `database.initialize()` يَفشل:
- `rpc_app.set_init_error(reason)` — sets module-level error flag.
- /health returns 503 ServiceUnavailable مع structured error.
- /rpc returns 503.
- Server يَستمر يَعمل لـ /metrics + diagnostic.

### 3.4 F-002 server startup wait
```python
# After spawning uvicorn thread، wait for server.started flag:
for _ in range(50):  # 5 seconds
    if rpc_app.app.state.server_started:
        break
    time.sleep(0.1)
else:
    # Refuse to register + start LAN discovery
    raise StartupTimeout(...)
```

Ensures socket actually bound قبل advertising server existence.

### 3.5 F-004 change-log subscription
```python
# Strong-ref handler stored in module dict
_change_log_handlers['ChangeLogSubscriber'] = ChangeLogSubscriber()
event_bus.subscribe(Events.CASE_ADDED, _change_log_handlers['ChangeLogSubscriber'].handle)
# ... 9 events total
```

Pre-fix: weakref على closure → subscription dies على closure exit → silent dropped events.

### 3.6 R5-6 graceful shutdown drain

```python
def shutdown(timeout=10.0):
    # SRV-08: unsubscribe BEFORE pid-lock release
    _unsubscribe_change_log()
    
    # SRV-08: unfreeze scope
    app_state.unfreeze_active_scope()
    
    # Best-effort write_lock drain
    if write_lock.acquire(timeout=timeout):
        write_lock.release()
    # else: log warning، proceed
    
    # uvicorn graceful
    server.should_exit = True
    
    # Wait for handler completion
    server.shutdown_event.wait(timeout)
    
    # Force exit if needed
    server.force_exit = True
    
    # Thread join (LCH-02 FIX: timeout check)
    thread.join(timeout=2.0)
    if thread.is_alive():
        logger.warning('uvicorn thread did not exit cleanly')
    
    # PID lock release
    _release_pid_lock()
```

### 3.7 SRV-08 cleanup ordering
**Required ordering**:
1. Unsubscribe change_log handlers.
2. Unfreeze active scope.
3. Write_lock drain.
4. uvicorn shutdown.
5. Thread join.
6. PID lock release (LAST).

Pre-fix: PID lock released before unsubscribe → next startup race could find stale subscriber + fresh PID.

### 3.8 LCH-02 thread join check
```python
thread.join(timeout=2.0)
if thread.is_alive():
    logger.warning('uvicorn thread did not exit cleanly within timeout')
```

Surfaces zombie threads.

### 3.9 initialize_database_safely
```python
def initialize_database_safely():
    try:
        database.initialize()
    except Exception as e:
        rpc_app.set_init_error(str(e))
        logger.exception('DB init failed — server will return 503 on /health')
```

Captures init failure so server can advertise it via /health.

## 4. السلوكيات الموجودة — cutover_verify.py

### 4.1 find_orphans
```python
def find_orphans(db_path, files_root) → list[dict]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    
    orphans = []
    for row in cases_with_attachments(conn):
        case_id = row['case_id']
        case_dir = files_root / str(case_id)
        
        for attachment_col in attachment_columns(row):
            filename = row[attachment_col]
            possible_paths = [
                case_dir / filename,
                case_dir / 'attachments' / filename,
                # ... type-specific subfolders
            ]
            
            if not any(p.exists() for p in possible_paths):
                orphans.append({
                    'case_id': case_id,
                    'column': attachment_col,
                    'filename': filename,
                })
    
    return orphans
```

### 4.2 write_report
```python
def write_report(orphans, out_csv):
    with open(out_csv, 'w') as f:
        writer = csv.DictWriter(f, fieldnames=['case_id', 'column', 'filename'])
        writer.writeheader()
        for orphan in orphans:
            writer.writerow(orphan)
```

### 4.3 main + exit codes
- 0 → all attachments verified.
- 2 → orphans found (CSV written).
- 1 → error (DB missing، disk error).

### 4.4 R7-3 reference
Module docstring (line 3): "post-merge verification" — references DEPLOY phases.

## 5. القواعد والضمانات

### 5.1 launcher.py

#### 5.1.1 F-06 OS lock authoritative
**الضمان**: 2 simultaneous server processes مَحظورة على single PC.
**لو ضاع**: 2 servers → race conditions على DB، duplicate change_log entries.

#### 5.1.2 F-002 server startup wait
**الضمان**: لا LAN advertising قبل socket binding.
**لو ضاع**: clients يُحاولون connect إلى unbound port.

#### 5.1.3 R6-13 DB init error visibility
**الضمان**: server up + DB broken = 503 على /health.
**لو ضاع**: clients see 200 OK، fail على /rpc بـ confused errors.

#### 5.1.4 R5-6 graceful drain
**الضمان**: in-flight requests يَنتهون قبل force exit.
**لو ضاع**: half-completed transactions، mid-write corruption.

#### 5.1.5 SRV-08 cleanup ordering
**الضمان**: لا stale subscribers بعد PID release.
**لو ضاع**: next startup detects PID free لكن stale handler ما زال wired.

#### 5.1.6 F-004 strong-ref change-log handlers
**الضمان**: handlers لا يَموتون.
**لو ضاع**: silent dropped change_log entries — clients يَفقدون contact.

#### 5.1.7 F-26 plaintext HTTP refuse
**الضمان**: token لا يُرسَل clear-text على LAN.
**لو ضاع**: trivial token sniffing.

#### 5.1.8 SRV-TLS-RACE actual_bind_host
**الضمان**: TLS auto-gen يُقَيِّم bind host correctly.
**لو ضاع**: cert generated for wrong hostname → all connections fail pin check.

#### 5.1.9 LCH-02 thread join check
**الضمان**: zombie uvicorn threads مَكتشفة.
**لو ضاع**: silent resource leaks.

### 5.2 cutover_verify.py

#### 5.2.1 Idempotent
**الضمان**: multiple runs identical results.
**لو ضاع**: results depend على execution count.

#### 5.2.2 Read-only
**الضمان**: لا side effects على DB أو filesystem.
**لو ضاع**: audit tool corrupts data.

## 6. الـ Edge cases المُعالَجة

### 6.1 Crashed server بدون PID file cleanup
- F-06 stale lock detection.
- Decision matrix يَعرف لـ acquire.

### 6.2 Empty PID file (corrupted write)
- Treated as stale (line 180-187).

### 6.3 Port already in use
- uvicorn raises.
- Caught قبل LAN discovery start.

### 6.4 Process signals after shutdown
- Daemon thread auto-cleaned على process exit.

### 6.5 DB init race مع server startup
- initialize_database_safely captures + sets error flag.
- Server starts (returns 503) instead of crashing.

### 6.6 TLS auto-gen race (timing)
- SRV-TLS-RACE: actual_bind_host passed explicitly.

### 6.7 cutover_verify على missing case dir
- Attachment treated as orphan.

### 6.8 cutover_verify على non-existent DB
- FileNotFoundError → exit code 1.

### 6.9 launcher concurrent startup attempts
- F-06 lock acquire fails → second instance refuses startup.

### 6.10 Multi-interface server
- detect_local_ipv4 (server_setup) + LAN discovery handles.

## 7. المشاكل أو التعقيدات

### 7.1 launcher.py الحجم
869 سطر — moderate. Mixes:
- PID lock acquire/release.
- Config loading.
- TLS path resolution.
- rpc_app initialization.
- Server thread spawn.
- Graceful shutdown.
- LAN discovery integration.

### 7.2 Module-level state
- `_server`، `_thread`، `_pid_lock_handle` globals.
- Guard via PID lock file (OS-level)، not Python mutex.

### 7.3 Hidden contracts
- F-06 OS-lock = source of truth (vs PID-content).
- R5-6 best-effort drain (may not fully drain على network partitions).
- SRV-08 cleanup ordering.
- F-004 strong-ref pattern للـ subscribers.

### 7.4 Coupling مع uvicorn
- لو ASGI server يَتَغَيَّر → wholesale rewrite.

### 7.5 cutover_verify الحجم صغير لكن
- Hardcoded files_root pattern (`C:\TrademarkFiles\case_files\<case_id>\`).
- Multiple type-specific subfolders للـ attachment lookups.
- لو schema يَتَغَيَّر → tool needs update.

## 8. الكسور الحدودية

### 8.1 launcher → rpc_app + database
- Direct imports for orchestration. acceptable.

### 8.2 launcher → app_config + tls_cert + lan_discovery
- Cross-cutting infrastructure. acceptable.

### 8.3 launcher → write_lock
- imports for drain probe. acceptable cross-cutting.

### 8.4 cutover_verify → sqlite3 directly
- bypasses Repository layer. acceptable لأنه audit tool.

### 8.5 cutover_verify hardcodes file structure
- knows about `case_files/<id>/attachments/` folder structure.
- coupling مع filesystem layout.

## 9. الدليل المختصر

**Files**:
- `server/launcher.py` (869 سطر).
- `server/cutover_verify.py` (122 سطر).

**launcher public surface**:
- `start_rpc_server(host, port, token, log_level)` → uvicorn.Server.
- `shutdown(timeout_seconds)`.
- `is_running()` → bool.
- `initialize_database_safely()`.

**launcher internal**:
- `_acquire_pid_lock()` — F-06.
- `_release_pid_lock()`.
- `_resolve_tls_paths(actual_bind_host, app_config)` — TLS resolution.

**cutover_verify public surface**:
- `find_orphans(db_path, files_root)` → list[dict].
- `write_report(orphans, out_csv)`.
- `main(argv)` → int.

**Markers**:
- launcher: F-002، F-004، F-06 (lines 27-277)، F-26، R5-6 (lines 762-865)، R6-13، SRV-08، SRV-TLS-RACE، LCH-02، Issue 001/008، Batch 06 / Snake.md 3.16.
- cutover_verify: R7-3.

## 10. ملاحظات للمستقبل

### 10.1 ما يَنتقل سلوكياً

**launcher**:
- OS file lock = source of truth (F-06).
- Decision matrix لـ stale PID handling.
- Server startup wait (F-002).
- DB init error visibility (R6-13).
- Graceful drain (R5-6).
- Cleanup ordering (SRV-08).
- Strong-ref change_log handlers (F-004).
- F-26 plaintext refuse on non-loopback.
- TLS race-free resolution (SRV-TLS-RACE).
- Thread join with timeout warning (LCH-02).

**cutover_verify**:
- Read-only audit pattern.
- Exit codes for CI integration.
- Idempotency.
- Multiple-path filename lookup (flat + type-specific).

### 10.2 ما لا يَنتقل بشكله الحالي

**launcher**:
- Module-level globals.
- Direct uvicorn coupling.
- Hardcoded 5s startup wait + 10s shutdown timeout.
- Mixed concerns (PID + TLS + spawn + drain + LAN).

**cutover_verify**:
- Hardcoded `C:\TrademarkFiles\case_files\<id>\` path layout.
- Hardcoded type-specific subfolder list.
- 122 سطر — minimal فعلياً، لكن schema-coupled.

### 10.3 ما هو غير مَحسوم في current

- شَكل الـ server framework (uvicorn vs other ASGI vs sync).
- شَكل الـ instance locking (file lock vs DB row vs distributed lock).
- شَكل الـ TLS resolution (auto-gen vs Let's Encrypt vs static).
- شَكل الـ graceful drain (write_lock probe vs request count vs other).
- هل HA setup يَدْعَم multiple servers (PID lock يُمنَع)؟
- هل cutover_verify يَتَوسَّع كـ standalone tool أم يُدمَج في server endpoints؟

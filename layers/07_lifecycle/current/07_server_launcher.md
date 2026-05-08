# 07 — Server Launcher (`launcher.py`) — Touched-by

> **ملاحظة الملكية**: `server/launcher.py` (869 سطر) = **مَلكية مُشْتَرَكة** بين Lifecycle (server-process boot/shutdown) و Communication (server bootstrap mechanics). حُلِّل أيضاً في `04_communication/current/07_server_lifecycle.md`. هنا تَحليل من زاوية Lifecycle.

## 1. الغرض

server/launcher.py = bridge بين main.py orchestration و uvicorn server thread lifecycle. **Sole owner of server-process lifecycle**.

## 2. الفكرة الأساسية

### 2.1 In-process uvicorn thread
لا separate process — uvicorn يَعمل كـ daemon thread داخل main.py process.

### 2.2 PID lock authoritative (F-06)
OS file lock = source of truth. PID file content = advisory.

### 2.3 Boot ordering critical
PID lock → app_config → TLS → rpc_app.configure → change_log subscribe → uvicorn thread → F-002 startup wait → LAN discovery.

### 2.4 Shutdown ordering critical (R5-6 + SRV-08)
LAN discovery stop → graceful drain → write_lock probe → force_exit → thread join (LCH-02) → unsubscribe (F-046) → PID lock release.

### 2.5 Cross-platform single-instance
- Windows: msvcrt.locking.
- Unix: fcntl.flock.
- `_pid_lock_handle` module-level reference = lock lifetime.

## 3. السلوكيات الفعلية — Boot Sequence

### 3.1 PID lock acquire (line 510)

```python
def start_rpc_server():
    _acquire_pid_lock()  # F-06
    # raises لو another server holds lock
```

### 3.2 App config + token loading (lines 516-549)

```python
cfg = app_config.load()
rpc_app.configure(
    token=cfg['token'],
    additional_tokens=cfg.get('tokens', []),
)
```

### 3.3 Change-log subscription (line 555)

```python
rpc_app.subscribe_change_log()  # F-004 audit fix
# Deque populated only after subscribe
```

### 3.4 TLS resolution (lines 569، 579-597)

```python
cert_path, key_path = _resolve_tls_paths(actual_bind_host=bind_host)
# SRV-TLS-RACE: actual_bind_host passed explicitly
# Self-heal fallback if (None, None) returned
```

### 3.5 F-26 plaintext refusal (lines 599-644)

```python
# Refuse non-loopback HTTP unless tls_required: false
if not cert_path and bind_host not in LOOPBACK_HOSTS:
    if cfg.get('tls_required', True):  # F-26 default True
        raise ConfigError('Plaintext HTTP refused on non-loopback')
```

### 3.6 Uvicorn thread spawn (lines 687-703)

```python
config = uvicorn.Config(
    app=rpc_app.app,
    host=bind_host,
    port=bind_port,
    ssl_certfile=str(cert_path) if cert_path else None,
    ssl_keyfile=str(key_path) if key_path else None,
    ...
)
server = uvicorn.Server(config)

def _run():
    try:
        asyncio.run(server.serve())
    except Exception as e:
        _worker_exc['exc'] = e

thread = threading.Thread(target=_run, daemon=True)
thread.start()
```

### 3.7 F-002 startup validation (lines 705-749)

```python
# Wait ≤ 5s for server.started flag
deadline = time.monotonic() + 5.0
while time.monotonic() < deadline:
    if 'exc' in _worker_exc:
        # Worker died with exception
        raise _worker_exc['exc']
    if not thread.is_alive():
        # Thread died silently
        raise RuntimeError('Server thread exited without setting started flag')
    if server.started:
        return  # success
    time.sleep(0.1)

# Timeout
raise RuntimeError('Server failed to start within 5s')
```

### 3.8 LAN discovery responder (line 758)

```python
_maybe_start_lan_discovery()  # best-effort بعد confirmed startup
```

## 4. السلوكيات الفعلية — Shutdown Sequence

### 4.1 LAN discovery stop (lines 778-782)

```python
def shutdown(timeout=5.0):
    lan_discovery.stop_responder()  # avoid stray probes during shutdown
```

### 4.2 Graceful drain (lines 784-795)

```python
server.should_exit = True  # signal uvicorn graceful shutdown
# Monitor TCP connection count until zero or timeout
deadline = time.monotonic() + timeout
while time.monotonic() < deadline:
    if server.connections_count == 0:
        break
    time.sleep(0.1)
```

### 4.3 Write-lock drain probe (lines 802-819)

```python
# Batch 06 fix
try:
    if write_lock.acquire(timeout=grace_period):
        write_lock.release()  # OK to proceed
except Exception:
    logger.warning('write_lock probe failed')  # R5-6 best-effort
```

### 4.4 Force exit (line 821)

```python
server.force_exit = True  # yank uvicorn event loop
```

### 4.5 Thread join with check (LCH-02، lines 830-841)

```python
thread.join(timeout=2.0)
if thread.is_alive():
    logger.warning('Uvicorn thread still alive after timeout — orphaning')
    # daemon=True → killed على process exit
```

### 4.6 Change-log unsubscribe (F-046، lines 856-858)

```python
rpc_app.unsubscribe_change_log()
# Before pid-lock release so next start_rpc_server() has clean slate
```

### 4.7 PID lock release (SRV-08، line 864)

```python
_release_pid_lock()
# AFTER unsubscribe so second start cannot race in
```

## 5. PID Lock Decision Matrix (F-06، lines 123-147)

| OS lock | PID content | Decision | Lines |
|---------|-------------|----------|-------|
| acquired | empty/dead | proceed | 229-243 |
| acquired | alive PID | refuse (legacy) | 217-227 |
| denied | (irrelevant) | refuse | 201-209 |

### 5.1 Stale PID handling (lines 229-243)

```python
if existing_pid and not _is_alive(existing_pid):
    logger.warning(f'pid-lock mismatch — treating as stale (previous owner crashed)')
    # Take over: overwrite with our PID
```

### 5.2 Cross-process TOCTOU fix (lines 149-170)

Pre-2026-04-19: read content، check alive، write own PID — no OS lock — race.
Post-fix:
1. mkdir parent.
2. Read content before open.
3. Open + OS lock (fail = refuse).
4. Recheck pre-read content.
5. Truncate + write + fsync.
6. Stash handle في module-level `_pid_lock_handle` (line 264).

### 5.3 LCH-03 release failure log promotion (lines 302-311)

Pre-fix: unlink failure logged at DEBUG.
Post-fix: WARNING — operator sees filesystem/permission issues.

## 6. القواعد والضمانات (Lifecycle perspective)

### 6.1 F-06 OS lock authoritative
**الضمان**: 2 simultaneous server processes مَحظورة.

### 6.2 F-002 startup validation
**الضمان**: لا LAN advertising قبل socket bind.

### 6.3 R6-13 DB init error visibility
**الضمان**: server up + DB broken = 503 على /health.

### 6.4 R5-6 graceful drain
**الضمان**: in-flight requests complete قبل force_exit.

### 6.5 SRV-08 cleanup ordering
**الضمان**: لا stale subscribers بعد PID release.

### 6.6 LCH-02 thread join check
**الضمان**: zombie threads detected.

### 6.7 LCH-03 release failure visible
**الضمان**: filesystem issues surfaced.

### 6.8 F-26 plaintext refuse
**الضمان**: token لا يُرسَل clear-text.

### 6.9 SRV-TLS-RACE actual_bind_host
**الضمان**: TLS auto-gen correct hostname.

### 6.10 F-046 unsubscribe before release
**الضمان**: clean slate للـ next start.

### 6.11 In-process model
**الضمان**: write_lock effective (cross-thread، not cross-process).

## 7. الـ Edge cases المُعالَجة (Lifecycle perspective)

- Crashed previous server → F-06 stale lock takeover.
- Empty PID file → MAIN-03-equivalent + take over.
- Port already in use → uvicorn raises + caught قبل LAN discovery.
- DB init failure → R6-13 init-error flag + 503 على /health.
- TLS auto-gen race → SRV-TLS-RACE actual_bind_host.
- Process killed without unlock → file remains، next start = stale takeover.
- Worker thread dies silently → F-002 detects via thread.is_alive().
- Worker thread raises exception → F-002 captures في `_worker_exc` dict.
- Concurrent start_rpc_server() → second call refused by F-06.
- shutdown() called twice → idempotent (best-effort).
- shutdown() before start() → no-op.

## 8. التَعقيدات (Lifecycle perspective)

- 869 سطر — moderate.
- Cross-platform PID lock (msvcrt + fcntl).
- Module-level `_server`، `_thread`، `_pid_lock_handle` globals.
- F-002 + worker exception capture coordination.
- Graceful drain + write_lock probe + force_exit ordering.
- F-046 unsubscribe timing.
- SRV-08 cleanup ordering subtle.

## 9. كسور الحدود (Lifecycle perspective)

### 9.1 launcher.py owns server-process lifecycle
- launches uvicorn thread.
- manages PID lock.
- coordinates shutdown ordering.

### 9.2 launcher.py ↔ Communication (rpc_app)
- configure، subscribe_change_log، unsubscribe_change_log.
- shared with Communication.

### 9.3 launcher.py ↔ Configuration (app_config)
- reads bind_host، bind_port، token، paths، TLS config.

### 9.4 launcher.py ↔ Database (initialize_database_safely)
- R6-13 wrap.

### 9.5 launcher.py ↔ Communication (lan_discovery)
- start_responder + stop_responder.

### 9.6 launcher.py ↔ Configuration (tls_cert)
- ensure_self_signed_cert + validate.

### 9.7 launcher.py ↔ cross-cutting (write_lock)
- drain probe.

## 10. الدليل المختصر

**File**: `server/launcher.py` (869 سطر).

**Public surface**: `start_rpc_server()`، `shutdown()`، `is_running()`، `initialize_database_safely()`.

**Globals**: `_server`، `_thread`، `_pid_lock_handle`، `_worker_exc`.

**Markers (Lifecycle perspective)**:
- F-06 (PID lock authoritative).
- F-002 (startup validation).
- F-046 (unsubscribe before release).
- R5-6 (graceful drain).
- R6-13 (DB init error).
- SRV-08 (cleanup ordering).
- SRV-TLS-RACE (TLS bind host).
- LCH-02 (thread join check).
- LCH-03 (release failure logging).
- F-26 (plaintext refuse).

## 11. Tripwires (Lifecycle perspective)

- DO NOT spawn second server while pid-lock held → check `_pid_lock_handle is None`.
- DO NOT close `_pid_lock_handle` prematurely → closing releases OS lock.
- F-002: startup failure within 5s → worker exception + thread death short-circuit.
- F-26: refuse non-loopback plaintext.
- SRV-08: unsubscribe + unfreeze BEFORE pid-lock release.

## 12. ملاحظات للمستقبل (Lifecycle perspective)

### 12.1 ما يَنتقل سلوكياً
- F-06 OS lock authoritative.
- F-002 startup validation pattern.
- R5-6 graceful drain.
- LCH-02 thread join WARNING.
- F-046 unsubscribe before release.
- SRV-08 cleanup ordering.
- F-26 plaintext refuse.
- SRV-TLS-RACE actual_bind_host.
- In-process server model (with write_lock guarantee).

### 12.2 ما لا يَنتقل بشكله الحالي
- 869-line single file.
- Module-level globals.
- uvicorn coupling.
- Cross-platform PID lock conditionals.

### 12.3 Ownership Note
launcher.py مَلكية مُشْتَرَكة:
- **Lifecycle** (server-process lifecycle).
- **Communication** (server bootstrap mechanics).

في `future/`، single owner يَجِب أن يُحَدَّد. لو الـ split بين Lifecycle (orchestration) و Communication (transport-mechanics)، launcher قد يُقَسَّم أو يَنتقل بالكامل لأحد الطرفين.

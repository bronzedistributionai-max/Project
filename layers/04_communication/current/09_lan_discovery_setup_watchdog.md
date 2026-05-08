# 09 — LAN Discovery + Server Setup + Watchdog

## 1. الغرض

3 ملفات يَدعمون zero-config / first-run:
- **`lan_discovery.py`** (383 سطر) — UDP responder + client probe.
- **`server_setup.py`** (389 سطر) — Windows-only SMB share + firewall automation.
- **`server_watchdog.py`** (294 سطر) — client-side health-check poller.

## 2. الفكرة الأساسية

### 2.1 lan_discovery
- **Server-side**: bind UDP socket على port 8766، rsenpond إلى discovery probes.
- **Client-side**: broadcast UDP probe، collect replies within timeout.
- Reply contains host + port + version (لا token).

### 2.2 server_setup
- One-button operator wizard على server PC.
- UAC elevation عبر `ShellExecuteEx`.
- Creates: staging folder، SMB share، firewall rule.
- Idempotent (re-run yields same state).

### 2.3 server_watchdog
- Client-side daemon — polls server `/health` كل 30s.
- 2 consecutive failures → `SERVER_UNREACHABLE` event.
- Next success → `SERVER_RECONNECTED`.
- Detects version mismatch → toggle `dispatch_enabled(False)` (R9-2).

### 2.4 Discovery is unauthenticated by design
**KNOWN LIMITATION**: anyone على LAN learns server exists + version.
Bearer token = NEVER في discovery channel — lives في invite + secret_store only.

## 3. السلوكيات الموجودة — `lan_discovery.py`

### 3.1 Server-side responder

```python
def start_responder(advertise_host, rpc_port, version, listen_port=8766, minimal_reply=False):
    sock = socket.socket(AF_INET, SOCK_DGRAM)
    
    # SRV-13: SO_EXCLUSIVEADDRUSE on Windows (prevents dual responders)
    if platform == 'win32':
        sock.setsockopt(SOL_SOCKET, SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(SOL_SOCKET, SO_REUSEADDR, 1)
    
    sock.bind(('', listen_port))
    
    def loop():
        while not _responder_stop.is_set():
            data, addr = sock.recvfrom(...)
            
            # SRV-04: per-source rate limit (1 RPS sustained, 3 RPS burst)
            if not _rate_limit_check(addr):
                continue
            
            try:
                probe = json.loads(data)
                if probe.get('magic') != 'TM_DISCOVER_v1':
                    continue
            except (json.JSONDecodeError, KeyError):
                continue  # malformed
            
            reply = {
                'magic': 'TM_DISCOVER_v1_REPLY',
                'host': advertise_host,
                'port': rpc_port,
                'version': version,
            }
            sock.sendto(json.dumps(reply).encode(), addr)
    
    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    return True
```

### 3.2 SRV-04 per-source rate limit
```python
_probe_buckets: dict[str, _Bucket] = {}  # ip → bucket

class _Bucket:
    tokens: float
    last_refill: float

def _rate_limit_check(addr):
    ip = addr[0]
    now = time.monotonic()
    
    bucket = _probe_buckets.setdefault(ip, _Bucket(tokens=3.0, last_refill=now))
    
    # Refill at 1 token/sec, max 3
    elapsed = max(0.0, now - bucket.last_refill)  # analysis/004 clamp
    bucket.tokens = min(3.0, bucket.tokens + elapsed)
    bucket.last_refill = now
    
    if bucket.tokens < 1.0:
        return False  # rate limited
    
    bucket.tokens -= 1.0
    return True
```

**analysis/004**: backward time.monotonic() step → max() clamp.
**Eviction**: idle buckets older than 300s removed (filter on iteration).

### 3.3 Client-side discover

```python
def discover(timeout=2.0, listen_port=8766, on_found=None):
    # F-012: dedup key includes sender_ip
    seen = set()  # (host, port, sender_ip)
    
    sockets = _arm_sockets()  # one per interface IPv4
    
    for sock in sockets:
        sock.setsockopt(SOL_SOCKET, SO_BROADCAST, 1)
        probe = json.dumps({'magic': 'TM_DISCOVER_v1'}).encode()
        sock.sendto(probe, ('255.255.255.255', listen_port))
    
    end_time = time.monotonic() + timeout
    results = []
    
    while time.monotonic() < end_time:
        readable, _, _ = select(sockets, [], [], end_time - time.monotonic())
        for sock in readable:
            data, addr = sock.recvfrom(...)
            try:
                reply = json.loads(data)
                if reply.get('magic') != 'TM_DISCOVER_v1_REPLY':
                    continue
            except (json.JSONDecodeError, KeyError):
                continue
            
            key = (reply['host'], reply['port'], addr[0])  # F-012
            if key in seen:
                continue
            seen.add(key)
            
            results.append(reply)
            if on_found:
                on_found(reply)
    
    return results
```

### 3.4 _arm_sockets — multi-interface

```python
def _arm_sockets():
    try:
        hostname = socket.gethostname()
        _, _, ips = socket.gethostbyname_ex(hostname)
        sockets = [socket.socket(AF_INET, SOCK_DGRAM) for _ in ips]
        for sock, ip in zip(sockets, ips):
            sock.bind((ip, 0))  # ephemeral source port
        return sockets
    except Exception:
        # Fallback: single-socket 0.0.0.0
        sock = socket.socket(AF_INET, SOCK_DGRAM)
        sock.bind(('0.0.0.0', 0))
        return [sock]
```

Dual-homed clients → probe على every interface.

### 3.5 F-012 sender_ip dedup
```python
key = (host, port, sender_ip)
```

Pre-fix: `(host, port)` alone — spoofed reply claiming legitimate server's (host, port) hide real reply.
Post-fix: sender_ip included → forged replies surface as DUP entries.

### 3.6 stop_responder
```python
def stop_responder(timeout=2.0):
    _responder_stop.set()
    _responder_thread.join(timeout=timeout)
    _responder_socket.close()
```

## 4. السلوكيات الموجودة — `server_setup.py`

### 4.1 Public surface

```python
@dataclass
class SetupResult:
    ok: bool
    message: str
    details: dict[str, Any]

def is_supported() → bool:
    return platform == 'win32'

def configure_server_machine(files_root, staging_root, share_name, rpc_port) → SetupResult:
    ...

def detect_local_ipv4() → str:
    ...
```

### 4.2 Batch script generation
```batch
@echo off
if not exist "%FILES_ROOT%" mkdir "%FILES_ROOT%"
if not exist "%STAGING_ROOT%" mkdir "%STAGING_ROOT%"

net share %SHARE_NAME% >nul 2>&1
if errorlevel 1 (
    net share %SHARE_NAME%="%STAGING_ROOT%" /grant:Everyone,FULL
)

netsh advfirewall firewall add rule ^
    name="TrademarkMonitor_RPC_%RPC_PORT%" ^
    dir=in action=allow protocol=TCP localport=%RPC_PORT%

echo OK > "%STATUS_FILE%"
```

Single UAC prompt covers all 3 operations.

### 4.3 Elevated launch
```python
def _run_elevated(batch_path, status_file):
    import ctypes
    from ctypes import wintypes
    
    ShellExecuteExW = ctypes.windll.shell32.ShellExecuteExW
    
    info = SHELLEXECUTEINFO()
    info.cbSize = sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = 'runas'  # UAC elevation
    info.lpFile = 'cmd.exe'
    info.lpParameters = f'/C "{batch_path}"'
    info.nShow = SW_HIDE
    
    if not ShellExecuteExW(byref(info)):
        return SetupResult(ok=False, ...)
    
    # Wait for completion
    WaitForSingleObject(info.hProcess, INFINITE)
    
    # Check status file (lines 215-220)
    if not status_file.exists():
        return SetupResult(ok=False, ...)  # silent failure detection
    
    return SetupResult(ok=True, ...)
```

### 4.4 F-009 share-path verification (post-elevation)

```python
def _verify_share_path(share_name, expected_parent):
    # wmic primary
    try:
        result = subprocess.run(
            ['wmic', 'share', 'where', f'name="{share_name}"', 'get', 'path'],
            capture_output=True, ...
        )
        if result.returncode == 0:
            actual_path = _parse_wmic_output(result.stdout)
            if actual_path.lower() != expected_parent.lower():
                return SetupResult(ok=False, message=f'share path mismatch: {actual_path}')
            return SetupResult(ok=True, ...)
    except FileNotFoundError:
        pass  # Windows 11 24H2+ removed wmic
    
    # PowerShell fallback (KNOWN LIMITATION)
    result = subprocess.run(
        ['powershell', '-Command', f'(Get-SmbShare -Name {share_name}).Path'],
        ...
    )
    actual_path = result.stdout.strip()
    if actual_path.lower() != expected_parent.lower():
        return SetupResult(ok=False, ...)
    return SetupResult(ok=True, ...)
```

**F-009**: post-batch verify to catch silent failures (e.g., `net share` succeeded but pointed to wrong path).

### 4.5 detect_local_ipv4 (best-effort)

```python
def detect_local_ipv4() → str:
    # Trick: open UDP socket to "internet IP" (no actual send)
    s = socket.socket(AF_INET, SOCK_DGRAM)
    try:
        s.connect(('8.8.8.8', 80))
        return s.getsockname()[0]
    finally:
        s.close()
```

Returns LAN-routable IP. Used for invite host field.

## 5. السلوكيات الموجودة — `server_watchdog.py`

### 5.1 Public surface

```python
class ServerWatchdog:
    def __init__(self, api_client, failure_threshold=2, poll_interval_seconds=30, probe_timeout_seconds=5):
        ...
    
    def tick(self):
        ...  # one probe + emit events
    
    @property
    def is_unreachable(self) → bool: ...
    @property
    def is_version_mismatch(self) → bool: ...
    @property
    def poll_interval_seconds(self) → int: ...

# Module-level convenience
def start(api_client_module) → ServerWatchdog: ...
def stop(): ...
```

### 5.2 tick() flow
```python
def tick(self):
    try:
        result = self._api_client.health(timeout=self._probe_timeout_seconds)
    except Exception:
        with self._lock:
            self._consecutive_failures += 1
            if self._consecutive_failures >= self._failure_threshold:
                if not self._is_unreachable:
                    self._is_unreachable = True
                    event_bus.publish(Events.SERVER_UNREACHABLE)
        return
    
    # Slow response WARNING (>60% of timeout) — WDG-01
    elapsed_ms = result['probe_elapsed_ms']
    if elapsed_ms > self._probe_timeout_seconds * 1000 * 0.6:
        logger.warning('server slow: %d ms (threshold %d ms)', elapsed_ms, ...)
    
    # Reachability transition
    with self._lock:
        was_unreachable = self._is_unreachable
        self._is_unreachable = False
        self._consecutive_failures = 0
    
    if was_unreachable:
        event_bus.publish(Events.SERVER_RECONNECTED)
    
    # Version mismatch (F-11 / R9-2)
    server_version = result.get('version')
    if server_version and server_version != APP_VERSION:
        # Batch 06 / Snake.md 3.14: transition ordering
        # Flip dispatch flag BEFORE committing _is_version_mismatch
        try:
            self._api_client.set_dispatch_enabled(False)
        except Exception:
            return  # defer to next tick
        
        with self._lock:
            self._is_version_mismatch = True
        
        event_bus.publish(Events.RPC_DISABLED, {
            'reason': 'version_mismatch',
            'server_version': server_version,
            'client_version': APP_VERSION,
        })
    elif self._is_version_mismatch:
        # Recovery
        try:
            self._api_client.set_dispatch_enabled(True)
        except Exception:
            return
        
        with self._lock:
            self._is_version_mismatch = False
        
        event_bus.publish(Events.RPC_ENABLED)
```

### 5.3 WDG-01 slow-response warning
- Threshold: 60% of probe timeout.
- Not a unreachable trigger — informational.
- Helps detect server degradation قبل full failure.

### 5.4 F-05 QApplication precondition
```python
def start(api_client_module):
    if not QApplication.instance():
        # F-05: caller must create QApplication first
        raise RuntimeError('QApplication required before watchdog.start()')
    
    watchdog = ServerWatchdog(api_client_module)
    timer = QTimer()
    timer.timeout.connect(watchdog.tick)
    timer.start(watchdog.poll_interval_seconds * 1000)
    return watchdog
```

KNOWN LIMITATION: F-05 fallback creates unparented QTimer في headless tests; requires explicit stop().

### 5.5 Batch 06 / Snake.md 3.14 — transition ordering
**Required**:
1. Flip `dispatch_enabled` first (RPC stops).
2. Then commit `_is_version_mismatch = True` (state visible).
3. Publish event.

Pre-fix: subscribers could see `is_version_mismatch=True` لكن RPC ما زال يَدْفَع.

### 5.6 Defer-on-error
```python
try:
    self._api_client.set_dispatch_enabled(False)
except Exception:
    return  # defer to next tick — keep state consistent
```

لو `set_dispatch_enabled` يَفشل، لا تَلتمس event publish (avoid mismatched payloads).

## 6. القواعد والضمانات

### 6.1 lan_discovery

#### 6.1.1 SRV-04 per-source rate limit
**الضمان**: UDP amplification attack مَحظور.
**لو ضاع**: server runs out of CPU على flood.

#### 6.1.2 SRV-13 SO_EXCLUSIVEADDRUSE (Windows)
**الضمان**: dual responders على same port مَحظورة.
**لو ضاع**: silent shadowing — 2nd process never receives probes.

#### 6.1.3 F-012 sender_ip dedup
**الضمان**: forged replies surface as DUP entries.
**لو ضاع**: legitimate server hidden by spoofer.

#### 6.1.4 analysis/004 backward time clamp
**الضمان**: VM pause / non-invariant TSC handled.
**لو ضاع**: rate-limit math broken.

#### 6.1.5 Magic byte filter
**الضمان**: random UDP traffic لا يُسَبِّب false replies.
**لو ضاع**: reply spam.

### 6.2 server_setup

#### 6.2.1 Idempotent batch
**الضمان**: re-run = no error (net share exit 2 ok، mkdir wrapped).
**لو ضاع**: operator forced to manual cleanup.

#### 6.2.2 F-009 share-path verification
**الضمان**: silent failure detection.
**لو ضاع**: wizard advances despite broken share.

#### 6.2.3 Status file check
**الضمان**: silent batch failure caught (lines 215-220).
**لو ضاع**: false success despite errorlevel 0.

#### 6.2.4 wmic + PowerShell fallback
**الضمان**: Windows 11 24H2+ supported.
**Tripwire**: locale-dependent text parsing — fallback لو English-only output assumptions break.

### 6.3 server_watchdog

#### 6.3.1 WDG-01 slow-response warning
**الضمان**: degradation visibility قبل failure.
**لو ضاع**: silent degradation → user surprises.

#### 6.3.2 F-11 / R9-2 version mismatch dispatch flip
**الضمان**: incompatible client لا يُنادي broken endpoints.
**لو ضاع**: cryptic 4xx errors في UI.

#### 6.3.3 Batch 06 / Snake.md 3.14 transition ordering
**الضمان**: subscribers see consistent state.
**لو ضاع**: race between dispatch_enabled + state.

#### 6.3.4 F-05 QApplication precondition
**الضمان**: QTimer parent valid.
**لو ضاع**: silent timer dead-on-arrival.

#### 6.3.5 Defer-on-error
**الضمان**: partial state transitions avoided.
**لو ضاع**: published event lacks underlying state change.

#### 6.3.6 Failure threshold = 2
**الضمان**: single transient blip لا يُنتج SERVER_UNREACHABLE.
**لو ضاع**: notification spam.

## 7. الـ Edge cases المُعالَجة

### 7.1 Bind fails (port in use، permission)
- Responder doesn't start، best-effort return False.

### 7.2 Multi-interface dual-homed client
- _arm_socket per enumerated IPv4.

### 7.3 gethostbyname_ex fails
- Legacy single-socket 0.0.0.0.

### 7.4 Malformed UDP probe
- json.JSONDecodeError caught → discard.

### 7.5 Spoofed reply (host/port pretending to be server)
- F-012 sender_ip differentiates.

### 7.6 Discovery during server restart
- responder rebinds. clients receive eventual reply.

### 7.7 ShellExecuteEx fails (UAC denied)
- SetupResult(ok=False) with error code.

### 7.8 Status file missing despite exit code 0
- Treats as failure (lines 215-220).

### 7.9 Locale-dependent net share output
- Fallback to wmic / PowerShell.

### 7.10 Windows 11 24H2 missing wmic
- PowerShell Get-SmbShare fallback.

### 7.11 Network timeout in watchdog
- consecutive_failures++. ≥2 → SERVER_UNREACHABLE.

### 7.12 set_dispatch_enabled fails
- Defer to next tick (Batch 06 / Snake.md 3.14).

### 7.13 Missing version في /health payload
- Treated as `mismatch=False` (line 134).

### 7.14 QApplication missing على watchdog start
- F-05 fallback: unparented QTimer in tests.

## 8. المشاكل أو التعقيدات

### 8.1 lan_discovery
- 383 سطر — moderate.
- Rate limit bucket cleanup = ad-hoc filter.
- Magic strings hardcoded.
- لا encryption / authentication في protocol — KNOWN LIMITATION.

### 8.2 server_setup
- 389 سطر — moderate.
- Windows-only (Linux/Mac unsupported).
- Locale parsing fragility.
- wmic deprecation = ongoing migration.

### 8.3 server_watchdog
- 294 سطر — moderate.
- Module-level state for `start()` / `stop()` convenience.
- Coupling مع QTimer (Qt-specific).
- F-05 fallback = test-only path.

## 9. الكسور الحدودية

### 9.1 lan_discovery → no app modules (clean)
- Pure stdlib + json. Role model.

### 9.2 server_setup → ctypes + subprocess
- Windows-specific. Acceptable on Windows-only deploys.

### 9.3 server_watchdog → api_client + event_bus + APP_VERSION
- Cross-cutting integration.

### 9.4 server_watchdog uses QTimer
- Qt coupling.
- Test fallback creates unparented timer.

## 10. الدليل المختصر

**Files**:
- `utils/lan_discovery.py` (383 سطر).
- `utils/server_setup.py` (389 سطر).
- `utils/server_watchdog.py` (294 سطر).

**lan_discovery public surface**:
- `start_responder(advertise_host, rpc_port, version, listen_port, minimal_reply)` → bool.
- `stop_responder(timeout)`.
- `discover(timeout, listen_port, on_found)` → list[dict].

**server_setup public surface**:
- `is_supported()` → bool.
- `configure_server_machine(files_root, staging_root, share_name, rpc_port)` → SetupResult.
- `detect_local_ipv4()` → str.

**server_watchdog public surface**:
- `ServerWatchdog(api_client, failure_threshold, poll_interval_seconds, probe_timeout_seconds)`.
- `start(api_client_module)`، `stop()`.

**Markers**:
- lan_discovery: SRV-04، SRV-13، F-012، analysis/004.
- server_setup: F-009.
- server_watchdog: WDG-01، F-11، F-05، Batch 06 / Snake.md 3.14، R9-2.

**Constants**:
- lan_discovery: port 8766، magic 'TM_DISCOVER_v1'، rate 1/3 RPS، idle eviction 300s.
- server_setup: SHARE_NAME default، STATUS_FILE pattern.
- server_watchdog: failure_threshold=2، poll_interval=30s، probe_timeout=5s.

## 11. ملاحظات للمستقبل

### 11.1 ما يَنتقل سلوكياً

**lan_discovery**:
- UDP-based zero-config discovery.
- Per-source rate limit (SRV-04).
- Windows-specific exclusive port (SRV-13).
- sender_ip-aware dedup (F-012).
- Magic byte filter.
- Token NEVER في discovery channel.

**server_setup**:
- Idempotent batch + status file.
- F-009 post-batch verification.
- wmic + PowerShell fallback chain.
- Single UAC prompt = all 3 actions.

**server_watchdog**:
- Health poll + 2-failure threshold.
- WDG-01 slow-response WARNING.
- Version mismatch → dispatch flip + RPC_DISABLED.
- Batch 06 / Snake.md 3.14 transition ordering (flip dispatch BEFORE state).
- Defer-on-error (no partial transitions).

### 11.2 ما لا يَنتقل بشكله الحالي

**lan_discovery**:
- Module-level `_responder_stop`، `_responder_socket`، `_probe_buckets`.
- UDP-only (no IPv6 multicast).
- Hardcoded magic strings + port.
- Unauthenticated by design (acceptable لكن explicit).

**server_setup**:
- Windows-only.
- ctypes + ShellExecuteEx coupling.
- Hardcoded batch script template.
- Locale-dependent text parsing fallback.

**server_watchdog**:
- Module-level `_watchdog_instance`، `_timer`.
- QTimer-based scheduling.
- Hardcoded thresholds (2 failures، 30s، 5s، 60%).
- Direct event_bus + api_client coupling.

### 11.3 ما هو غير مَحسوم في current

- شَكل الـ discovery (UDP broadcast vs mDNS vs Bonjour vs HTTP probe).
- شَكل الـ pairing handshake (push notification vs cloud signaling vs LAN-only).
- شَكل الـ setup automation (batch script vs PowerShell module vs MSI installer).
- شَكل الـ health check (HTTP poll vs WebSocket vs heartbeat events).
- شَكل الـ version negotiation (mismatch hard-stop vs graceful degrade vs N-1 compat).
- هل cross-platform setup يُدعَم (Linux، macOS)؟
- هل authenticated discovery يُضاف (Beacon-encrypted advertisement)؟

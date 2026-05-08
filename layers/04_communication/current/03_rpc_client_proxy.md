# 03 — RPC Client Proxy (`api_client.py`)

## 1. الغرض

`modules/api_client.py` (2,312 سطر) هو الـ client-side RPC proxy. يُحاكي data-layer modules بحيث UI code يَستمر يُنادي `cases_db.get_filtered({})` بدون تَغيير.

## 2. الفكرة الأساسية

### 2.1 Monkey-patching sys.modules (في client mode)
`main.py` يَستبدل entries في `sys.modules`:
```
modules.cases_db  → _RemoteModule('cases_db')
modules.settings_db  → _RemoteModule('settings_db')
... (12 module proxy total)
```

UI code يَستورد `from modules import cases_db` ويَجِد proxy. Attribute access → synthesized callable يُحَوِّل إلى RPC call.

### 2.2 Proxy modules registered (12 total)
- `cases_db`، `history_db`، `column_meta_db`، `mapping_db`.
- `settings_db`، `status_db`.
- `import_writer`، `import_validator`، `excel_importer`.
- `case_service`.
- `logic` (R9-1).
- `excel_exporter` — KNOWN LIMITATION: NOT installed في sys.modules (لو server-side export needed، redesign).

### 2.3 Two-phase monkey-patch (Wizard-bug #3)
- Update `sys.modules['modules.cases_db']`.
- AND update `setattr(_modules_pkg, 'cases_db', proxy)`.
- يُغَطِّي كلا `from modules import cases_db` (eager) و `import modules.cases_db` (lazy).

### 2.4 Pre-bound dataclass cache (F-038)
كل proxy يَحتفظ بـ `_cache` dict يَحوي real dataclass classes:
- `import_validator`: `ImportReport`، `WarningItem`.
- `import_writer`: `WriteResult`.
- `case_service`: `FileSpec`، `SaveResult`.

السبب: `from modules.X import ClassName` يَجِب أن يُعيد class حقيقي قابل للـ `isinstance()`، ليس generic callable. بدون F-038 → `TypeError: isinstance() arg 2 must be a type`.

## 3. السلوكيات الموجودة

### 3.1 Configuration (`configure`)
```python
api_client.configure(
    base_url="https://server:8765",
    token="...",
    verify=True | False | "/path/to/ca.pem",
    tls_fingerprint="aa:bb:cc:..." | "",
)
```

**Steps**:
1. Normalize: strip trailing `/`، default `verify=True`.
2. Transport floor: لو already configured بـ HTTPS-non-loopback، لا allow HTTP downgrade.
3. Build session تحت `_lock` (atomic swap).
4. Close old session OUTSIDE lock (CLI-01).

**Headers set في session**:
- `Authorization: Bearer <token>`.
- `X-Caller-User: <urllib.quote(getpass.getuser())>` (R5-1).
- `Content-Type: application/json`.

### 3.2 TLS / Certificate Pinning (`_PinnedHTTPSAdapter`)
```python
class _PinnedHTTPSAdapter(HTTPAdapter):
    def init_poolmanager(self, ..., pool_kwargs):
        if self._pin:
            pool_kwargs['assert_fingerprint'] = self._pin
        ...
```

- urllib3's `assert_fingerprint` validates SHA-256 DER hash AT CONNECT TIME.
- Mismatch → `SSLError` raised، handshake aborted، body NEVER sent.
- **error.md #34 (C1)**: pinning supersedes CA validation. self-signed deployments الـ ideal use case.

### 3.3 Retry & Timeout (`_RETRY_BACKOFF`)
```python
_RETRY_BACKOFF = (0.5, 1.5, 4.5)
DEFAULT_TIMEOUT = 60s

LONG_TIMEOUTS = {
    'import_writer.write': 300,
    'excel_exporter.export_cases': 120,
    'import_validator.validate': 120,
    'import_validator.apply_corrections': 120,
    'excel_importer.read_file': 600,  # F-20: large SMB workbooks
}
```

**Idempotency-aware retry (F-007)**:
- `IDEMPOTENT_FUNCTIONS` frozenset: safe to retry على أي transport error.
- Non-idempotent writes: retry فقط على pre-send errors (connection refused، DNS، pre-write timeout).
- ReadTimeout أو bare ConnectionError على non-idempotent → propagate immediately (avoid duplicates).

**Retry-After honor (Batch 06 / Snake.md 3.12)**:
Server's `Retry-After` header overrides backoff upward (never downward).

**Stale keep-alive fast-path** (lines 1484-1499):
- Detects idempotent retry على attempt 0 مع `RemoteDisconnected` signature.
- Retries immediately على fresh connection بدون sleeping.
- KNOWN LIMITATION: heuristic، not transport guarantee. limited to attempt 0.

### 3.4 Headers per request

**Session-wide** (set في `_build_session`):
- `Authorization: Bearer <token>`.
- `X-Caller-User: <urlencoded user>`.
- `Content-Type: application/json`.

**Per-call** (via `headers=` kwarg في `_post_rpc`):
- `X-Caller-Scope: <scope>` (R7-1، fail-closed per F-003).
- `X-Idempotency-Key: <key>` للـ non-idempotent (CLI-06):
  - Derived deterministically من payload hash، stable across caller retries.
  - Override via `_idempotency_key` kwarg إلى `call()`.

### 3.5 SCOPE_AWARE_FUNCTIONS (F-2 / R7-1 fallback)

Whitelist (lines 955-987) lists functions accepting `scope` param:
- Value `None`: keyword-only scope → no positional collision possible.
- Value `int N`: position index of scope param → collision guard checks `len(args) > N`.

`_maybe_inject_scope()` auto-injects `app_state.get_active_scope()` لو missing. Defense-in-depth.

> **Primary path**: `X-Caller-Scope` header، server middleware reads it، sets ContextVar.
> SCOPE_AWARE_FUNCTIONS = belt-and-suspenders.

### 3.6 POST_RPC_EVENTS (currently empty — F-3 disabled per F-04)

Originally: local event_bus re-publish immediately after RPC success.
Disabled per **F-04 audit (2026-04-19)**:
- Pre-fix: dual-publish — local 0ms + remote ≤500ms via /changes — UI double-refresh.
- Post-fix: change_listener = sole publisher في client mode.

**F-04 R3 BEHAVIOR-CHANGE NOTICE** (lines 1005-1016): event arrives ONCE (0-500ms latency) instead of TWICE. E2E tests expecting "subscriber called within 50ms" must widen to ~600ms.

### 3.7 File staging interception (F-4 Strategy A)

Triggered على: `case_service.create_case`، `case_service.update_case` (single-call file-bearing).

**`_stage_file_specs`**:
- **Typed channel**: `file_specs: list[FileSpec]` — rewrites `src_path` in place إلى server-local staged path.
- **Non-typed channel** (F-023، 2026-04-24): `general_files: list[str]` — replaces by index.
- Both call `upload_staging.stage_for_upload()`.
- Skip already-staged paths (idempotency guard).

**Cleanup (F-024)**:
- Pre-send error → safe to delete staged file (server never saw it).
- Post-send error (ReadTimeout، socket RST، bare ConnectionError) → leave for server-side `cleanup_orphans` (1h TTL).
- Categorization via `_is_pre_send_error()` (CLI-02).

**Restore (`_restore_file_specs`)**:
After call returns، rewrite paths في kwargs back to originals → caller sees unchanged interface.

### 3.8 Limit injection (R3-3)

`PAGINATED_READS = {'cases_db.get_filtered', 'cases_db.get_all_with_status'}`.

`_maybe_inject_query_limit()`:
- Missing `limit` kwarg → inject `app_config.get('default_query_limit', 2000)`.
- Caps first-launch payload ~4 MB على Wi-Fi.
- Caller override respected (explicit `limit=` wins).

### 3.9 Error envelope handling (`_raise_from_error_envelope`)

Server returns `{"error": {...}, ...}` على failure.

| Server error.class | Client behavior |
|---------------------|-----------------|
| `ImportInProgress` (R6-15) | `RPCError` + `Events.IMPORT_IN_PROGRESS_START` published locally |
| `__type__ == "Exception"` | Decode + raise via `rpc_types.decode_exception` |
| Other | Raise `RPCError(f"Server error: {err}")` |

### 3.10 Status code mapping (`_post_rpc`)

| Status | Behavior |
|--------|----------|
| 200 | Parse JSON، return |
| 401 / 403 | `AuthenticationError` (Batch 06 / Snake.md 3.11) — permanent، no retry |
| 503 + "token not configured" | `RPCError` (not RequestException) — exit retry loop |
| 5xx + attempt < backoff | Retriable، honor Retry-After |
| 4xx ≥ 400 | `RPCError` with `detail` from response JSON |

### 3.11 Pre-send vs post-send error (F-007 + CLI-02)

```
Pre-send (safe to retry):
  - ConnectTimeout
  - NewConnectionError
  - NameResolutionError
  - explicit pre-send patterns (in _is_pre_send_error)

Post-send (do NOT retry non-idempotent):
  - ReadTimeout
  - socket RST after send
  - bare ConnectionError (default classification)
```

### 3.12 Atomic snapshot (F-18)

**Invariant**: every read of `_session` OR `_base_url` outside `configure()` MUST use `_snapshot()`.

```python
def _snapshot() -> tuple[Session, str, ...]:
    with _lock:
        return (_session, _base_url, _token, _verify, _pinned_fingerprint)
```

- Long-lived threads (import poller، change_listener، watchdog) capture snapshot ONCE at entry، reuse for lifetime.
- Tests pinned by `tests/test_api_client_F18_F19_F20.py`.

### 3.13 Self-healing transport floor

Lines 459-496: `_snapshot()` self-heals لو downgrade detected (HTTPS-non-loopback → HTTP). Restores to secure floor.

### 3.14 Session.headers thread-safety policy (Batch 06 / Snake.md 3.25)

```
requests.Session is thread-safe for sending (one request/thread, internal pool).
NOT thread-safe for mutating session.headers.
```

**Post-configure invariant**: `_session.headers` MUST NOT be mutated. Per-call headers go through `headers=` kwarg، merged at request-send time، never touch shared dict.

### 3.15 is_dispatch_enabled() flag (R9-2)

Version mismatch (server vs client) → `set_dispatch_enabled(False)`.
- All RPC calls return immediately with `RPCError("dispatch disabled — version mismatch")`.
- Watchdog detects version mismatch + flips flag.
- `change_listener` pauses on `Events.RPC_DISABLED`.

## 4. القواعد والضمانات

### 4.1 Cert fingerprint pinning (error.md #34 / C1)
**الضمان**: MITM مع self-signed forgery مَحظور. body never sent على pin mismatch.
**لو ضاع**: token theft على LAN.

### 4.2 Transport floor (no HTTPS → HTTP downgrade)
**الضمان**: traffic لا يَنزل من secure إلى insecure mid-session.
**لو ضاع**: silent downgrade attack possible.

### 4.3 Idempotency-aware retry (F-007)
**الضمان**: non-idempotent writes لا يُكَرَّرون عند ambiguous post-send errors.
**لو ضاع**: duplicate inserts / corrupted state.

### 4.4 Atomic snapshot (F-18)
**الضمان**: long-lived threads لا يَرَون mismatched (session, base_url) pair.
**لو ضاع**: half-configured requests fail unpredictably.

### 4.5 Session.headers immutable post-configure (Batch 06 / Snake.md 3.25)
**الضمان**: thread-safety preserved.
**لو ضاع**: race conditions على concurrent requests.

### 4.6 Pre-bound dataclass classes (F-038)
**الضمان**: `isinstance()` checks في UI code تَعمل.
**لو ضاع**: TypeError crashes في record_form/import_inspector.

### 4.7 Two-phase monkey-patch (Wizard-bug #3)
**الضمان**: كلا `from modules import X` و `import modules.X` يَجِدان proxy.
**لو ضاع**: import order bug — random module imports يَفشلون.

### 4.8 Stale-keep-alive fast-path (KNOWN LIMITATION)
**الضمان**: idempotent retries على attempt 0 لا يَنتظرون 0.5s backoff.
**Tripwire**: لو duplicates appear after stale-keep-alive retry، DO NOT widen heuristic. use explicit request IDs (lines 1229-1234).

### 4.9 Event re-publish ONCE (F-04)
**الضمان**: UI لا يُحَدَّث مرتين عند RPC + /changes.
**لو ضاع**: double-refresh + flicker + stale views.

### 4.10 File staging cleanup discipline (F-024)
**الضمان**: pre-send errors لا يَتركون orphans. post-send errors يُعالَجون عبر server sweep.
**لو ضاع**: storage leak أو premature deletion of in-flight uploads.

### 4.11 Default limit injection (R3-3)
**الضمان**: first-launch payload bounded.
**لو ضاع**: 50K cases dump → OOM client / Wi-Fi saturation.

## 5. الـ Edge cases المُعالَجة

### 5.1 401 / 403 mid-session (Batch 06 / Snake.md 3.11)
- AuthenticationError (permanent)، no retry.
- change_listener auth failure → stops loop (Batch 06 / Snake.md 3.13).

### 5.2 503 + "token not configured" race
- Lines 1419: returns RPCError (not RequestException). exit retry loop.

### 5.3 Server restart mid-call
- /import/start session lost → next /rpc returns ImportSessionMissing → client surfaces toast.
- /changes long-poll → epoch mismatch → full_resync=true.

### 5.4 RemoteDisconnected على attempt 0 idempotent (stale keep-alive)
- Fast retry بدون sleep (heuristic).

### 5.5 Pre-send vs post-send classification
- Detailed `_is_pre_send_error()` (CLI-02).
- Default unknown errors → "possibly post-send" (safe path).

### 5.6 Concurrent reconfigure() + in-flight requests
- Old session closed OUTSIDE lock (CLI-01) — in-flight pool sockets complete naturally.

### 5.7 Lambda subscription rejected
- `subscribe()` يَرفض lambdas. EVT-02 + F-004 documented في event_bus.

### 5.8 4xx response without JSON body
- F-13: detect 4xx قبل JSON parse. graceful error message.

### 5.9 /import/start malformed response
- BUG-10: validate response shape قبل indexing.
- CLI-04: log response text/CT على non-JSON.

### 5.10 Excel importer 600s timeout (F-20)
- Large SMB workbooks need extended timeout.

### 5.11 Cert rotation
- Server regenerates cert + advertises new fingerprint via /diagnostic.
- Client receives mismatch، logs error، operator must re-pair (no auto-trust).

### 5.12 General-files (string list) channel
- F-023: non-typed file channel. UI passes `general_files=['/path1', '/path2']`. proxy stages each.

## 6. المشاكل أو التعقيدات

### 6.1 الحجم
2,312 سطر — second-largest. mixes:
- Configuration + session management.
- TLS adapter.
- Retry + timeout.
- Header injection (scope، user، idem).
- File staging interception.
- Module proxies (12 modules).
- Error envelope handling.

### 6.2 Module-level globals
~12 globals (`_session`، `_base_url`، `_token`، إلخ). _lock for atomicity.

### 6.3 Hidden invariants
- F-18 atomic snapshot (every read).
- Batch 06 / Snake.md 3.25 (session.headers immutable).
- Wizard-bug #3 two-phase monkey-patch.
- F-038 pre-bound classes.

### 6.4 Marker density
~30 markers — heavy history.

### 6.5 12 proxy modules hardcoded
Adding new module = code change.

### 6.6 Stale keep-alive heuristic
Heuristic — not transport guarantee. tripwire documented.

### 6.7 sys.modules monkey-patching
Smart but brittle. import order matters. tests + Wizard-bug history shows it's bug-prone.

## 7. الكسور الحدودية

### 7.1 modules/api_client يَعرف عن domain layer
- imports `case_service.FileSpec`، `import_writer.WriteResult`، إلخ.
- pre-bound classes (F-038) require concrete domain types.

### 7.2 api_client يَعرف عن app_state
- `_maybe_inject_scope` reads `app_state.get_active_scope()`.

### 7.3 api_client يَعرف عن event_bus
- F-04 disabled local re-publish، لكن imports remain.

### 7.4 api_client → upload_staging
- `_stage_file_specs` calls `upload_staging.stage_for_upload`.
- transport-level integration with file-staging concern.

### 7.5 api_client → app_config
- reads `default_query_limit`.

## 8. الدليل المختصر

**الملف**: `modules/api_client.py` (2,312 سطر).

**الكلاسات/Functions الأساسية**:
- `_PinnedHTTPSAdapter` — line 59.
- `_build_session(token, verify, pinned_fingerprint)` — line 133.
- `configure(base_url, token, verify, tls_fingerprint)` — line 200.
- `_snapshot()` — line 415 (F-18).
- `call(module_name, function, *args, **kwargs)` — line ~1300.
- `_post_rpc(payload, headers, ...)` — line 1345.
- `_RemoteModule` — line 2101.
- `_stage_file_specs(...)` — line 1571.
- `_restore_file_specs(...)` — line 1823.

**Globals الأساسية**:
- `_session`، `_base_url`، `_token`، `_verify`، `_pinned_fingerprint`.
- `_lock` (Lock).
- `_dispatch_enabled` (bool).
- `_transport_floor_*` (sticky secure-floor state).

**Constants**:
- `_RETRY_BACKOFF = (0.5, 1.5, 4.5)` — line 1063.
- `DEFAULT_TIMEOUT = 60` — line 1059.
- `LONG_TIMEOUTS` dict — lines 1044-1057.
- `IDEMPOTENT_FUNCTIONS` frozenset — line 1065.
- `SCOPE_AWARE_FUNCTIONS` dict — lines 955-987.
- `PAGINATED_READS = {'cases_db.get_filtered', 'cases_db.get_all_with_status'}` — line 1037.
- `_LOOPBACK_HOSTS = frozenset({'127.0.0.1', 'localhost', '::1'})` — line 110.

**الـ proxy modules** (12):
cases_db، history_db، column_meta_db، mapping_db، settings_db، status_db، import_writer، case_service، import_validator، excel_importer، logic، (excel_exporter NOT proxied).

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Cert fingerprint pinning model.
- Transport floor (no downgrade).
- Idempotency-aware retry.
- Pre-send vs post-send classification.
- Atomic snapshot pattern.
- Session.headers immutability post-configure.
- Pre-bound dataclass cache pattern.
- Two-phase module proxy install.
- Default limit injection على paginated reads.
- File staging interception with cleanup categorization.
- Header-based scope propagation (X-Caller-Scope).
- AuthenticationError = permanent، no retry.
- Retry-After honored upward only.
- Idempotency key derivation deterministic + override.

### 9.2 ما لا يَنتقل بشكله الحالي
- 2,312-line monolithic api_client.py.
- Module-level globals.
- sys.modules monkey-patching pattern (smart لكنه brittle).
- Hardcoded 12-module proxy registration.
- Stale keep-alive heuristic (KNOWN LIMITATION، tripwire).
- POST_RPC_EVENTS dict (currently empty — sometimes-used API surface).
- Mixed concerns (transport + retry + staging + proxies + headers).

### 9.3 ما هو غير مَحسوم في current
- شَكل الـ proxy mechanism (sys.modules vs explicit injection vs DI).
- شَكل الـ retry policy (exponential vs other).
- شَكل الـ scope propagation (header vs implicit context).
- شَكل الـ cert pinning (fingerprint vs CA vs SPKI hash).
- شَكل الـ file staging integration (transport-level vs separate layer).
- هل client supports HA fallback (multiple servers)؟
- هل sync vs async transport؟

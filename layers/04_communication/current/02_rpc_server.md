# 02 — RPC Server (`rpc_app.py`)

## 1. الغرض

`server/rpc_app.py` (3,639 سطر) هو الـ in-process FastAPI server الذي يَستضيف الـ RPC endpoints. يَعمل كـ uvicorn daemon thread داخل `TrademarkMonitor.exe` في server mode.

## 2. الفكرة الأساسية

### 2.1 In-process، ليس process مُسْتَقِل
**Tripwire** (lines 5-9): الـ server يَجِب أن يَعمل في نفس عملية الـ TrademarkMonitor.exe. عملية مُنفصلة تَهْدِم الـ in-process write_lock guarantee.

### 2.2 Lock ordering binding contract (F-6)
```
write_lock 
  → cases_db._cycle_lock 
  → cases_db._cache_lock 
  → history_db._failure_lock 
  → app_state._lock 
  → database._lock
```
الـ inverse = deadlock.

### 2.3 Cross-thread safety (audit-fix F-01)
كل `event_bus.publish()` من server endpoint يُمَرَّر عبر `QMetaObject.invokeMethod` marshaller. Bypass = silent dropped callbacks (Qt undefined behavior).

### 2.4 QApplication precondition (R6-1)
`main.py` يَضمن `QApplication` قبل أول `event_bus.publish()`. اختراق = startup crash.

## 3. السلوكيات الموجودة

### 3.1 Endpoints

| Endpoint | Method | الغرض |
|----------|--------|-------|
| `/health` | GET | R6-13: uptime + init-error status (503 if DB broken) |
| `/diagnostic` | GET | R7-5: structured payload للـ Settings dialog (auth required) |
| `/metrics` | GET | Prometheus-style gauges (auth required) |
| `/rpc` | POST | Main dispatch — `{module, function, args, kwargs}` → `{result}` or `{error}` |
| `/changes` | GET | Long-poll: `since=seq` → events + seq + epoch |
| `/presence/edit` | POST | R3-2 heartbeat: case-edit hint من caller |
| `/presence/edit/{scope}/{case_id}` | GET | اقرأ مَن يُحَرِّر case |
| `/import/start` | POST | R2-3: allocate session + callbacks URL |
| `/import/progress/{sid}` | GET | poll progress |
| `/import/cancel/{sid}` | POST | cancel running import |

### 3.2 Authentication chain (لكل /rpc request)

ترتيب صارم (F-24 invariant ordering, lines 1682-1789):

1. **Per-IP rate limit** (F-045، pre-auth): 30 RPS، token bucket، 429 response.
2. **Body size cap** (Batch 05 / Snake.md 3.2): 64 MB. Content-Length أو wrapped chunked _receive (SRV-03).
3. **JSON pathology scan** (Issue 013): nested containers / large arrays قبل materialization.
4. **Bearer token check** (`_check_auth`، SRV-TIMING): `hmac.compare_digest` على full registry — no early-break.
5. **Per-token rate limit** (Batch 05 / Snake.md 3.4+3.8): post-auth، HMAC-prefixed key.
6. **Init-error short-circuit** (R6-13): 503 لو DB init failed.
7. **Payload shape validation** (F-035): module/function strs، args list، kwargs dict.
8. **Argument count bounds** (`_MAX_RPC_ARGS=1000` / `_MAX_RPC_KWARGS=500`).
9. **Module whitelist check**.
10. **X-Caller-User extraction** (R5-1، F-040): URL-decode، sanitize control chars، cap 256 bytes.
11. **Caller allowlist** (error.md #25): optional.
12. **Idempotency cache lookup** (SRV-02): namespace by (token_id, raw_key).
13. **X-Caller-Scope validation** (F-003 / R7-1): mandatory header، fail-closed لو غائب أو invalid.
14. **Function allowlist** (Batch 05 / Snake.md 3.19): explicit READ_FUNCTIONS + WRITE_FUNCTIONS per module.
15. **Private function deny** (F-005): `_*` rejected (except `_invalidate_cache`، `_refresh_thresholds_cache`).
16. **Excel staging boundary** (F-025): `read_file` path under staging only.
17. **Session ownership** (SRV-01): import sessions enforce caller match.
18. **Concurrent import slot reserve** (F-034 + R6-5): atomic claim، closes TOCTOU.
19. **Write-lock acquisition** (R6-15 / F-009 / SRV-16): 2s fast-fail + 3s fallback.
20. **Worker thread context propagation** (R2-9): re-set ContextVars (current_user، current_ip، scope).
21. **Dispatch + safe exception forwarding** (Batch 05 / Snake.md 3.5).

### 3.3 Per-client token registry (error.md #33 / H2)

```
_tokens = [
    ("legacy", token_str),  # backward compat للـ single-token configs
    ("alice", token_alice),
    ("bob", token_bob),
]
```

- **Revocation**: حَذف entry من config + restart. الـ revoked client يَفقد auth فوراً.
- **Audit logging**: استخدم `token_id`، لا يُسَجَّل الـ raw value.
- **Validation**: token length >= 32 (F-039). short token = WARNING (not block).

### 3.4 Constant-time auth (SRV-TIMING)
```
for tid, tval in _tokens:
    if hmac.compare_digest(provided, tval):
        return tid  # match — but iterate full list anyway (no early break)
```
N-1 extra `compare_digest` calls = nanoseconds. LAN RTT = milliseconds. timing attacks = blocked.

### 3.5 Token revocation cache invalidation (F-14)
`configure()` يُفَرِّغ idempotency cache بالكامل عند token registry change. الـ revoked client لا يَستطيع replay cached responses لمدة 1h TTL.

### 3.6 X-Caller-Scope mandatory (F-003 / R7-1)
- Pre-fix: omitted header silently inherited server PC's scope → cross-workspace read bypass.
- Post-fix: header absence → 400 fail-closed.
- Validated against `VALID_SCOPES` from `modules.database`.
- Set as ContextVar في worker thread قبل dispatch (R2-9 belt-and-suspenders).
- Tests pinned by `tests/test_rpc_F24_allowlist_before_idem.py`.

### 3.7 Idempotency cache (SRV-02 + F-14)
```
_idem_cache[(token_id, X-Idempotency-Key)] = {
    'response': ...,
    'expires_at': now + 1h,
}
```
- LRU bounded (`_IDEM_CACHE_MAX`).
- TTL 1 hour.
- Cleared على token registry change.
- Cache hit → short-circuit dispatch، return cached response.

### 3.8 Write-lock acquisition (R6-15 / F-009 / SRV-16)
- **Step 1**: 2-second timeout fast-fail. لو import active → `_ImportBusySignal` (structured error، client retries).
- **Step 2**: 3-second fallback. لو ما زال contended → 503 + Retry-After: 2s.
- **5-second total** = 99.9th-percentile healthy write time.
- Pre-fix 30s-timeout starved /rpc + /health + /changes.

### 3.9 Function allowlist per module
**Explicit lists** (lines 372-481):
- `READ_FUNCTIONS[module]` — safe reads (e.g., `cases_db.get_filtered`).
- `WRITE_FUNCTIONS[module]` — mutations (e.g., `cases_db.insert_case`، `mark_notified_batch`).
- Anything else → 403.
- لا `getattr(module, name)` على live module — re-exported callable vulnerability.

**F-005 deny-list**: `atomic_reset_notified` removed من allowlist (asserts `main_thread`).
**F-026**: `undelete_case`، `purge_old_deletions` moved to WRITE_FUNCTIONS (BEGIN IMMEDIATE + UPDATE/DELETE).
**R9-1**: `logic` module whitelisted (`reset_dead_letter`، `subscribe_cache_refresh`، `_refresh_thresholds_cache`).

### 3.10 Safe exception forwarding (Batch 05 / Snake.md 3.5)

Whitelist of exceptions safe to encode + forward:
- `DatabaseError`، `OptimisticLockError`، `RecordDeletedError`.
- `ImportValidationError`، `RPCError`، `PermissionError`.

Other exceptions:
- Substituted by generic `RuntimeError` + correlation ID.
- Full traceback logged keyed by correlation ID (server-side debugging).
- لا cached under idem key.

### 3.11 Change-log persistence (R4-5)

```
event_bus.publish(case_added, payload)
        │
        ▼
_ChangeLogSubscriber.handle (F-004 strong ref via _change_log_handlers dict)
        │
        ▼
record_change(kind, payload)
  ├── allocate seq
  ├── persist to SQLite (notification_dead_letter — strict INSERT no OR REPLACE — Batch 06 / Snake.md 3.15)
  └── append to _change_log (in-memory deque, F-007 maxlen)
        │
        ▼
_changes_cv.notify_all()  → wakes /changes long-poll readers
```

**Invariants**:
- F-001: `_persisted_seq` (not `_change_seq`) = cursor exposed إلى /changes. allocate→persist→append are atomic.
- F-013: `monotonic_ts` field mandatory في entries. synthesize -inf لو missing.
- F-022: `_append_change()` = sole blessed entry-producer. enforces monotonic_ts at gate. لا direct `_change_log.append`.
- error.md #23: persist-first atomicity. raise على persist failure.
- Retention: 30 days, cleanup on boot.

### 3.12 /changes long-poll (R3-1 + Batch 06 / Snake.md 3.10)
- `since=N` parameter — client cursor.
- Returns `{seq, changes, epoch, full_resync}`.
- **Epoch UUID per server boot**: لو client epoch mismatch → `full_resync=True`. covers seq reuse على restart.
- **Validation** (Batch 06 / Snake.md 3.9): explicit `since>=0`. pre-fix `since=-1` returned all entries.
- **Throttle**: configurable poll interval (default 0.5s). yields على change OR timeout.
- **Restart safety** (R5-4): server-restart with new epoch → client receives `full_resync=true`.

### 3.13 Presence beacons (R3-2)
- POST /presence/edit: heartbeat لـ (scope, case_id) editing.
- GET /presence/edit/{scope}/{case_id}: قراءة من يُحَرِّر case.
- `_sweep_presence` يَنظف stale entries من POST + GET paths (pre-fix only GET).

### 3.14 Import sessions (R2-3)

```
client                                           server
──────                                           ──────
POST /import/start
  → returns {session_id, callbacks_url}
                                          allocate session (in _import_sessions)
                                          
POST /rpc {function: import_writer.write,
           kwargs: {__session_id__: SID, ...}}
  →                                       intercept __session_id__
                                          manufacture progress_callback + cancel_event
                                          run import (timeout 300s)
                                          mark session done/errored

GET /import/progress/SID  → {done, error, percent}
POST /import/cancel/SID   → cancel cancel_event
```

- F-034 atomic global slot: `_global_import_reserve_lock` claims slot atomically. closes TOCTOU.
- Batch 06 / Snake.md 3.7: owner-gated flag clear — only release لو recorded owner == session_id.
- SRV-01: enforce session ownership قبل dispatch.

### 3.15 Per-IP + per-token rate limits

| Bucket | Lock | Pre/Post auth | Limit |
|--------|------|---------------|-------|
| `_rate_buckets` | `_rate_lock` | pre-auth | 30 RPS/IP (F-045) |
| `_token_rate_buckets` | `_token_rate_lock` | post-auth | configurable (Batch 05 / Snake.md 3.4+3.8) |
| `_idem_cache` | `_idem_lock` | post-auth | bounded LRU + 1h TTL |
| `_presence` | `_presence_lock` | post-auth | sweep-evicted |

### 3.16 Module-level locks
- `_token_lock` (RLock): protects `_token` + `_tokens` (Batch 04 / Snake.md 3.22).
- `_init_error_lock` (Lock): serializes `_init_error` reads (F-044).
- `_changes_lock` + `_changes_cv` (Condition): protects `_change_seq`، `_persisted_seq`، `_change_log`.
- `_persist_lock`: wraps allocate→persist→append pipeline.
- `_idem_lock`: protects idempotency cache + F-14 clear.
- `_import_sessions_lock`: protects sessions dict.
- `_global_import_reserve_lock`: atomic slot claim/release (F-034).

## 4. القواعد والضمانات

### 4.1 Lock ordering binding (F-6)
**الضمان**: لا deadlock مع `_daily_reset` chain.
**لو ضاع**: deadlock عشوائي تحت contention.

### 4.2 Token registry constant-time (SRV-TIMING)
**الضمان**: timing attacks مَحظورة.
**لو ضاع**: token-position enumeration على LAN.

### 4.3 Scope mandatory + ContextVar (F-003 / R7-1)
**الضمان**: cross-workspace bypass مَحظور.
**لو ضاع**: client يَقرأ scope آخر بمجرد omitting header.

### 4.4 Idem cache namespacing (SRV-02)
**الضمان**: Alice's cached response لا تُسَلَّم إلى Bob.
**لو ضاع**: cross-user data leak.

### 4.5 F-14 cache clear على token rotation
**الضمان**: revoked client لا يَستطيع replay cached responses.
**لو ضاع**: revocation effect مُؤَجَّل لمدة 1h.

### 4.6 Body size + JSON pathology cap
**الضمان**: server لا يَتَوَقَّف عند 10GB POST attempt.
**لو ضاع**: trivial DoS.

### 4.7 Persist-first change_log (error.md #23)
**الضمان**: server restart لا يَخسر changes.
**لو ضاع**: silent data corruption (seq reuse).

### 4.8 Strong refs لـ change-log handlers (F-004)
**الضمان**: handlers لا تَموت silently.
**لو ضاع**: changes تَتَوَقَّف على closure GC.

### 4.9 Atomic global import slot (F-034 + R6-5)
**الضمان**: 2 imports concurrent مَحظورة.
**لو ضاع**: duplicate cases / corruption.

### 4.10 Write-lock 5s budget (R6-15 + SRV-16)
**الضمان**: /health + /rpc غير مُتَأَثِّرين بـ import contention.
**لو ضاع**: cluster-wide stall على write contention.

### 4.11 Function allowlist explicit
**الضمان**: لا callable خارج المُحَدَّد يَنفَذ.
**لو ضاع**: getattr-based remote code execution.

### 4.12 Safe exception forwarding (Batch 05 / Snake.md 3.5)
**الضمان**: server traceback لا يُسَرَّب إلى client.
**لو ضاع**: information disclosure.

## 5. الـ Edge cases المُعالَجة

### 5.1 SIGKILL between mkdir + write (مُمْكِن لكنه external — حُلَّ في upload_staging)
N/A — server side.

### 5.2 Token revocation during in-flight request
- Idempotency cache → cleared (F-14).
- Active request → completes with old token (N-second window).

### 5.3 Concurrent /rpc + /import/start
- F-034 atomic reserve_lock.
- Batch 06 / Snake.md 3.7: owner-gated clear.

### 5.4 SIGKILL during change_log persist
- error.md #23: raise على persist failure → record_change rolls back seq.
- Strict INSERT (Batch 06 / Snake.md 3.15): IntegrityError surfaces immediately.

### 5.5 Server restart mid-/changes long-poll
- R5-4: epoch UUID per process. mismatch → full_resync=true.
- R3-1: client recovers cursor.

### 5.6 Concurrent record_change + /metrics read
- SRV-04: read seq + log_size تحت _persist_lock + _changes_lock.
- prevents transient seq > log_size.

### 5.7 X-Idempotency-Key collision across users
- SRV-02: namespace by (token_id, raw_key).

### 5.8 Excel import path bypass (KNOWN LIMITATION lines 459-468)
- TRIPWIRE: `excel_importer.read_file` does NOT validate path against staging — auth required + openpyxl-bounded but closeable.

### 5.9 X-Caller-User log injection
- Batch 05 / Snake.md 3.18+3.24: allowlist letters + digits + separators، control chars rejected.

### 5.10 Concurrent configure() + auth check
- _token_lock RLock (Batch 04 / Snake.md 3.22).

### 5.11 Pytest sentinel weaponization
- F-036 + Batch 05 / Snake.md 3.3: frozen builds reject auth bypass even if pytest sentinel present (PyInstaller has no shell entry to pytest).

### 5.12 Negative since= parameter
- Batch 06 / Snake.md 3.9: explicit `since>=0`.

## 6. المشاكل أو التعقيدات

### 6.1 الحجم
3,639 سطر — أكبر ملف في المشروع. يَخلط:
- Endpoints + middleware.
- Token registry + auth.
- Idempotency cache + rate limits.
- Change-log + persistence.
- Presence + import sessions.
- Metrics.

### 6.2 Module-level globals
~15 globals (`_token`، `_tokens`، `_idem_cache`، `_change_log`، إلخ). testing requires setup/teardown.

### 6.3 Hidden cross-layer contracts
- F-6 lock ordering documented في docstring.
- F-001 persisted_seq vs change_seq invariant.
- F-022 sole-blessed-producer pattern.
- F-024 ordering invariant (auth → rate-limit → init-error → payload → allowlist → idem).

### 6.4 Marker density
~50 markers (F-NNN، SRV-NN، R-N-N، Batch NN، error.md #N) — كل سطر تقريباً يَحوي history.

### 6.5 Hardcoded thresholds
- 64 MB body cap.
- 30 RPS per IP.
- 1h idem TTL.
- 5s write-lock budget.
- 30 days change_log retention.

### 6.6 Coupling بـ FastAPI + uvicorn + threading
لو الـ framework يَتَغَيَّر → wholesale rewrite.

## 7. الكسور الحدودية

### 7.1 BL → BL ← Repository (cross-cutting)
- `rpc_app` يَستهلك `cases_db`، `settings_db`، `database` (modules layer).
- acceptable لأنها dispatch layer.

### 7.2 Server → Domain
- `rpc_app` يَفهم scope (domain concept).
- F-003 X-Caller-Scope = domain layer concern surfaced في transport.

### 7.3 Schema awareness في server
- `notification_dead_letter` schema مَملوكة لـ DB layer.
- change_log schema مَملوكة لـ rpc_app — يَكتب SQL مباشرة.

### 7.4 UI ← server-only assumption
- `event_bus.publish` من server endpoint يُؤَثِّر على UI subscribers (في standalone). server-mode فقط = client UI لا تَرى مباشرة، تُسَلَّم عبر /changes.

## 8. الدليل المختصر

**الملف**: `server/rpc_app.py` (3,639 سطر).

**الكلاسات/Functions الأساسية**:
- `app: FastAPI` (line ~50).
- `configure(token, additional_tokens)` — line 87.
- `_check_auth(authorization)` — line ~1238.
- `_check_scope(scope)` — line ~1746.
- `_dispatch(module_name, function, args, kwargs)` — line ~1850.
- `record_change(kind, payload)` — line ~2300.
- `_append_change(entry)` — line ~2159.
- `subscribe_change_log(...)` — line ~2495.
- `_ChangeLogSubscriber` — class.

**الأحداث المَلموسة في change_log**:
- case_added، case_updated، case_deleted، case_restored.
- import_completed.
- columns_changed، statuses_changed.
- daily_reset_ok.
- history_cleaned، deletions_purged.

**الـ Headers المَفهومة**:
- `Authorization: Bearer ...`.
- `X-Caller-User: <urlencoded>`.
- `X-Caller-Scope: <scope_name>`.
- `X-Idempotency-Key: <key>`.

**الـ Status codes المُسْتَخدَمة**:
- 200 / 401 / 403 / 400 / 413 / 422 / 429 / 503.
- structured error envelope في 4xx + 5xx body.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً (الضمانات)
- Bearer + scope + user authentication chain.
- Constant-time auth.
- Idempotency cache namespacing.
- F-14 cache invalidation على token rotation.
- Lock ordering invariant.
- Body size + JSON pathology caps.
- Per-IP + per-token rate limits.
- Persist-first change_log atomicity.
- Function allowlist explicit (no getattr).
- Safe exception forwarding.
- Strong refs for change-log handlers.
- Atomic global import slot.
- 5s write-lock budget.
- Epoch UUID per server boot.
- /metrics observability.

### 9.2 ما لا يَنتقل بشكله الحالي
- 3,639-line monolith.
- Module-level globals.
- ~15 separate locks (manageable في current size، فوضى لو تَكبر الـ surface).
- Hardcoded thresholds (64MB، 30 RPS، 1h، 5s، 30 days).
- Mixed concerns (endpoints + auth + caching + persistence + sessions + metrics).
- FastAPI + uvicorn coupling.

### 9.3 ما هو غير مَحسوم في current
- شَكل الـ wire protocol (JSON vs binary).
- شَكل الـ session state (in-memory vs DB).
- شَكل الـ change_log persistence (SQLite vs other).
- شَكل الـ rate limit (token bucket vs sliding window).
- شَكل الـ idem cache (LRU vs TTL-only).
- شَكل الـ scope propagation (header vs other).
- شَكل الـ exception transport.
- هل HA setup يُدْعَم؟

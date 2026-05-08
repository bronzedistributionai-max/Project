# 01 — نظرة عامة على Communication

## 1. الغرض

طبقة الـ Communication هي مَجموعة الـ contracts والـ infrastructure التي تَنقل البيانات والأحداث:
- **بين العمليات** (server ↔ client عبر HTTP/RPC).
- **داخل العملية** (event_bus pub/sub).
- **بين الذاكرة والقرص** (upload_staging atomic file ops).
- **بين الـ scheduling والـ business logic** (scheduler + circuit_breaker).
- **بين الـ network والـ trust** (TLS، secret_store، invite، LAN discovery).

## 2. الـ Modes الثلاثة

التَطبيق يَعمل في 3 أنماط:

| Mode | الوصف | Communication المُسْتَخْدَمة |
|------|-------|------------------------------|
| **standalone** | client + server في نفس العملية | event_bus فقط (in-process) |
| **server** | server فقط (RPC + DB host) | rpc_app.py + event_bus + scheduler |
| **client** | client فقط (UI، يَتصل بـ remote server) | api_client + change_listener + watchdog |

في `client` mode، `main.py` يَقوم بـ monkey-patch في `sys.modules`:
- `modules.cases_db` → `_RemoteModule('cases_db')`.
- `modules.settings_db` → `_RemoteModule('settings_db')`.
- 12 module proxy total.

UI code يَستمر يُنادي `cases_db.get_filtered({})` بدون تَغيير.

## 3. المَكونات الأساسية

### 3.1 RPC Transport (Server ↔ Client)

```
┌──────────────────┐  HTTPS+pinned   ┌──────────────────┐
│ api_client.py    │ ◄─────────────► │ rpc_app.py        │
│ (_RemoteModule)  │   POST /rpc     │ (FastAPI server)  │
└──────────────────┘                 └──────────────────┘
        │                                    │
        │ event_bus                          │ event_bus
        ▼                                    ▼
┌──────────────────┐                 ┌──────────────────┐
│ change_listener  │ ◄── /changes ──│ change_log        │
│ (long-poll)      │   long-poll    │ (server SQLite)   │
└──────────────────┘                 └──────────────────┘
```

- **Auth**: Bearer token (per-client registry) + X-Caller-Scope + X-Caller-User.
- **Transport**: HTTPS + cert fingerprint pinning (no CA chain) أو HTTP loopback.
- **Retry**: 0.5s → 1.5s → 4.5s (R4-9) — pre-send only للـ non-idempotent.
- **Idempotency**: X-Idempotency-Key + namespace by token.

### 3.2 Pub/Sub (In-Process)

```
event_bus.publish(event, data)
        │
        ▼
QMetaObject.invokeMethod(marshaller, _dispatch, QueuedConnection)
        │
        ▼ (main thread)
_safe_dispatch(callback, data) for each WeakRef subscriber
```

- **Main-thread guarantee**: F-01 marshaller. Worker-thread publish يُحَوَّل إلى main thread.
- **Weak references**: مَنع memory leaks — windows مغلقة تَموت تلقائياً.
- **Lambda rejection**: `subscribe()` يَرفض lambdas (يَموتون فوراً).

### 3.3 Cross-Process Events (Server → Clients)

```
Database write
        │
        ▼
event_bus.publish(case_added, ...)  [server in-process]
        │
        ▼
_ChangeLogSubscriber.handle (F-004 strong ref)
        │
        ▼
record_change → _change_log + persistence (SQLite v22)
        │
        ▼ (long-poll)
GET /changes?since=N → all clients receive {seq, changes, epoch, full_resync?}
        │
        ▼ (client)
change_listener.publish_to_local_event_bus → UI refresh
```

- **Latency**: 0–500ms (long-poll interval).
- **Restart safety**: epoch UUID per server boot. Mismatch → client receives full_resync=true.
- **Persistence**: change_log persisted to SQLite, retention 30 days.
- **Heartbeat**: scheduler emits change-log entry every 5 min (R5-4) لـ keep cursor advancing.

### 3.4 Orchestration (Scheduler)

```
APScheduler BackgroundScheduler (daemon)
        │
        ├── check_cycle (every CHECK_INTERVAL min)  ← circuit_breaker protected
        ├── health_check (60 min)                    ← detect suspend/wake
        ├── auto_backup (6 h)                         ← WAL backup
        ├── staging_cleanup (24 h)                   ← orphan sweep
        ├── change_log_heartbeat (5 min)              ← R5-4
        ├── db_optimize (7 days)                      ← VACUUM
        ├── history_cleanup (24 h)                    ← retention
        ├── purge_deletions (24 h)                    ← soft-delete + folders
        ├── disk_usage_check (24 h)                   ← warn/critical thresholds
        └── midnight_reset (00:05 cron)               ← LAST_RESET_DATE
```

- **Circuit breaker**: 5 consecutive failures → OPEN (300s cooldown). HALF_OPEN على expiry.
- **Auth errors**: لا تُحْسَب كـ failures (Batch 10).
- **Suspend detection**: gap > 7260s في monotonic() → catch-up cycle.

### 3.5 File Transfer (Upload Staging)

```
client                                                server
──────                                                ──────
stage_for_upload(local_file)
  │
  ├── mkdir .inprogress_<uuid>/      (atomic via marker)
  ├── copy file
  ├── write <uuid>.lock              (heartbeat protected)
  └── rename .inprogress_<uuid> → <uuid>/
      │
      └── (returned: server-local path)
                                     │
                                     ▼
                           RPC call (path arg)
                                     │
                                     ▼
                           server reads from staging
                                     │
                                     ▼
                           cleanup_orphans (1h TTL)
```

- **Atomic**: quarantine → rename pattern مَحمي ضد SIGKILL.
- **Heartbeat**: lock marker mtime مُحَدَّث كل 60s (F-011) لـ مَنع cleanup_orphans race.
- **Retry**: SMB transient failures (3 attempts × 0.1/0.3s).
- **Probe classification**: ShareUnreachable / NotFound / SubfolderMissing / SubfolderProbeHang / UNCAuth.

### 3.6 Security + Pairing

```
Operator                    Server                       Client
──────────                  ──────                       ──────
configure server PC                                      
  │                                                      
  ▼                                                      
server_setup (UAC)                                       
  ├── mkdir staging                                      
  ├── net share                                          
  └── netsh firewall                                     
       │                                                 
       ▼                                                 
launcher.start_rpc_server                                
  ├── PID lock (OS-level)                                
  ├── tls_cert.ensure_self_signed                        
  ├── secret_store.encrypt(token)                        
  └── lan_discovery.start_responder                      
       │                                                 
       ▼                                                 
invite.encode → tradem://v1/...                          
       │                              clipboard                
       └─────────────────────────────────────────────────►
                                                         │
                                                         ▼
                                              invite.decode
                                                ├── CRC32 check
                                                ├── HMAC verify (F-25)
                                                ├── expiry check
                                                └── rate-limit (INV-01)
                                                         │
                                                         ▼
                                              api_client.configure(
                                                base, token,
                                                pinned_fingerprint
                                              )
                                                         │
                                                         ▼
                                              first /health probe
                                                + cert pin verification
                                              (urllib3 assert_fingerprint)
```

## 4. السلوكيات load-bearing الأساسية

### 4.1 Lock ordering (F-6 / F-001)
`write_lock → cases_db._cycle_lock → cases_db._cache_lock → history_db._failure_lock → app_state._lock → database._lock`

الـ inverse = deadlock مع `_daily_reset`.

### 4.2 Cross-thread event safety (F-01)
كل `event_bus.publish()` من thread خارج main يُحَوَّل عبر `QMetaObject.invokeMethod(QueuedConnection)` للـ marshaller.

### 4.3 Scope mandatory (F-003 / R7-1)
كل `/rpc` request يَجِب أن يَحوي `X-Caller-Scope` header. omission → 400 fail-closed.
الـ scope يُحَوَّل إلى ContextVar في worker thread قبل dispatch.

### 4.4 Token registry per-client (error.md #33 / H2)
`_tokens = [(token_id, token_value), ...]`. revocation = config edit + restart. legacy single-token = id="legacy".

### 4.5 Idempotency cache namespaced (SRV-02)
key = `(token_id, X-Idempotency-Key)` — Alice's cache cannot leak to Bob.
1h TTL. Cleared على token registry change (F-14).

### 4.6 Constant-time auth comparison (SRV-TIMING)
`hmac.compare_digest` over full registry (no early-break). N-1 extra calls negligible vs LAN RTT.

### 4.7 Write-lock timeout (R6-15 / SRV-16)
2s fast-fail (returns _ImportBusySignal لو import active) + 3s fallback (returns 503).
5s total = 99.9th-percentile healthy write time. Pre-fix 30s starved /rpc + /health + /changes.

### 4.8 Per-IP + per-token rate limit (F-045 / Batch 05)
- Per-IP: pre-auth، 30 RPS default.
- Per-token: post-auth، token HMAC-prefixed key (never logged).

### 4.9 Body size cap (Batch 05 / Snake.md 3.2)
64 MB max. JSON pathology scan (Issue 013) قبل materialization. SRV-03 chunked transfer wrapping.

### 4.10 Module + function allowlist (Batch 05 / Snake.md 3.19)
Explicit `READ_FUNCTIONS` + `WRITE_FUNCTIONS` per module. لا `getattr` على live module.

### 4.11 Strong refs for event handlers (F-004)
Long-lived handlers مُخَزَّنة في `_change_log_handlers` dict — weakref يَموت لو closure يَنتهي.

### 4.12 Atomic snapshot في api_client (F-18)
كل قراءة لـ `_session` و `_base_url` خارج `configure()` تَستخدم `_snapshot()` تحت `_lock`.

### 4.13 Cert fingerprint pin (error.md #34 / C1)
`urllib3.assert_fingerprint` — SHA-256 hash للـ DER cert. لا CA chain. handshake aborts قبل body transmission.

### 4.14 Transport floor (api_client)
لا downgrade من HTTPS-non-loopback إلى HTTP. self-heal على detect downgrade.

### 4.15 Generation token في change_listener (CL-5)
worker loop يُراقب token mismatch لـ detect stop/start race.

### 4.16 Circuit breaker dual-clock (Batch 07 / Snake.md 6.18)
`_opened_at_wall` (wall) + `_opened_at_monotonic` — VM suspend لا يُجَمِّد breaker.

### 4.17 Persist-first atomicity (error.md #23)
في change_log: in-memory append بدون disk persist = silent corruption على restart. raise على persist failure.

### 4.18 Heartbeat-protected staging (F-011)
lock marker mtime مُحَدَّث كل 60s. cleanup_orphans Category-2 (1h TTL) لا يَنتهك uploads نشطة.

### 4.19 Atomic staging quarantine (Phase 4)
`mkdir .inprogress_<uuid>/` → write marker → rename. لا window يَكون فيه final dir بدون marker.

### 4.20 Bounded retry/dedup
- api_client: 3 attempts، exponential backoff.
- listener_reschedule: 5 attempts، decay 1/hour.
- invite decode: 30 / 60s window.

## 5. الـ 3 modes — تَفصيل

### 5.1 standalone
- single process، كل الـ RPC غير مُسْتَخدَم.
- event_bus = transport محلي.
- scheduler = local.
- لا api_client، لا rpc_app، لا change_listener، لا watchdog.

### 5.2 server
- عملية host: rpc_app + DB + scheduler + event_bus.
- لا UI.
- يَنشُر changes عبر change_log → /changes.
- launcher يُحْكِم PID-lock + TLS + LAN discovery.

### 5.3 client
- عملية UI: api_client (proxy) + change_listener + watchdog.
- لا DB مَحلية (RPC فقط).
- لا scheduler (server scheduler يُحَدِّد).
- monkey-patch sys.modules → cases_db etc. = _RemoteModule.

## 6. ما يَنتقل سلوكياً (preview للـ Closure)

> التَفاصيل في 17. مُجَرَّد preview:

- 3-mode architecture (standalone/server/client).
- Bearer + scope + user authentication.
- Cert fingerprint pinning.
- Long-poll change log (epoch + seq + persisted).
- In-process event_bus + main-thread marshalling.
- Circuit breaker state machine.
- Atomic file staging + heartbeat protection.
- Per-token rate limiting + idempotency caching.
- Lock ordering invariant.
- ~30+ historical bugs encoded as markers (F-NNN، SRV-NN، CLI-NN، Batch NN، error.md #N).

## 7. ما لا يَنتقل بشكله الحالي (preview)

> التَفاصيل في 17:

- Monkey-patching sys.modules in main.py.
- 3,639-line rpc_app.py monolith.
- 2,312-line api_client.py monolith.
- Module-level globals across multiple files.
- Hardcoded `WHITELISTED_MODULES`، `READ_FUNCTIONS`، `WRITE_FUNCTIONS` lists.
- Multiple ad-hoc rate-limit buckets (per-IP، per-token، invite-decode، listener_reschedule).
- DPAPI Tier 3 plaintext fallback (security-WARNING but accepted).

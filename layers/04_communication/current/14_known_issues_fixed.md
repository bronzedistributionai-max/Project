# 14 — Known Issues — Fixed (Communication Historical)

## 1. الغرض

bugs تاريخية تم إصلاحها في Communication layer، موثقة بـ markers.

## 2. الـ Marker Taxonomy في Communication

| Prefix | المعنى |
|--------|--------|
| `F-NNN` | Fix marker (40+ markers) |
| `R-N-N` | Roadmap requirement marker (R2-3، R3-1، إلخ) |
| `SRV-NN` | Server-specific fix |
| `CLI-NN` | Client-specific fix |
| `WDG-NN` | Watchdog fix |
| `CB-NN` | Circuit-breaker fix |
| `INV-NN` | Invite fix |
| `LCH-NN` | Launcher fix |
| `TLS-NN` | TLS fix |
| `SS-NN` | Secret-store fix |
| `UPLD-NN` | Upload-staging fix |
| `EVT-NN` | Event-bus fix |
| `CL-N` | Change-listener fix |
| `Batch NN / Snake.md X.Y` | Batched cleanup |
| `error.md #N` | External error log |
| `Issue 0NN` | Issue tracker |
| `Patch 1 #N` | Patch series |
| `analysis/00N` | Analysis document |
| `audit-fix` | Audit-driven fix |

## 3. أهم الـ Fixes الموَثَّقة

### 3.1 F-01 — Cross-thread event_bus marshalling
**المشكلة**: worker thread `event_bus.publish()` calling `QTimer.singleShot` from non-owning thread = Qt undefined behavior. silently dropped callbacks.
**الحل**: `_MainThreadMarshaller` QObject parented to GUI thread + `QMetaObject.invokeMethod(QueuedConnection)`.
**أين**: `event_bus.py:36+`.

### 3.2 F-001 — _persisted_seq cursor (rpc_app)
**المشكلة**: `_change_seq` (allocated, not persisted) exposed to /changes → seq reuse على crash.
**الحل**: `_persisted_seq` separate cursor exposed only after persist.
**أين**: `rpc_app.py:2118-2137`.

### 3.3 F-002 — Test-mode auth bypass (rpc_app)
**المشكلة**: لا way to disable auth في tests.
**الحل**: `_auth_disabled` flag + `set_auth_disabled` function.
**أين**: `rpc_app.py:62, 188-220`.

### 3.4 F-002 — Server startup wait (launcher)
**المشكلة**: LAN discovery started قبل uvicorn socket bind.
**الحل**: 5-second wait for `server.started` flag.
**أين**: `launcher.py`.

### 3.5 F-002 — TLS validation 3-step (tls_cert)
**المشكلة**: silent acceptance of corrupted cert files.
**الحل**: file-exist + parse + key-match checks.
**أين**: `tls_cert.py:409-545`.

### 3.6 F-003 — X-Caller-Scope mandatory (rpc_app)
**المشكلة**: omitted scope header silently inherited server PC's scope → cross-workspace bypass.
**الحل**: 400 fail-closed لو missing/invalid. ContextVar set في worker thread.
**أين**: `rpc_app.py:1748-1781`.

### 3.7 F-003 — set_root invariant (event_bus)
**المشكلة**: لو `_root` set + `_marshaller is None` → silent dropped events via fallback.
**الحل**: assert + replace fallback بـ CRITICAL log + skip.
**أين**: `event_bus.py:103-108, 312-318`.

### 3.8 F-003 — backup connection close (scheduler)
**المشكلة**: `with` form لا يُغْلِق connection. file handle leak على Windows.
**الحل**: explicit try/finally close.
**أين**: `scheduler.py:333-337`.

### 3.9 F-004 — STRONG references for change-log handlers (rpc_app)
**المشكلة**: weakref على closure → subscription dies على closure exit.
**الحل**: store handlers في `_change_log_handlers` module dict.
**أين**: `rpc_app.py:2327-2352`.

### 3.10 F-004 — local-function WARNING (event_bus)
**المشكلة**: nested local functions die على scope exit → silent dropped subscribers.
**الحل**: WARN log on subscribe لو `<locals>` في qualname.
**أين**: `event_bus.py:147-168`.

### 3.11 F-004 — entropy lock invariant (secret_store)
**المشكلة**: 2 concurrent callers might generate different entropy → encrypted blobs undecryptable.
**الحل**: entire `_get_or_create_entropy` body under `_entropy_lock`.
**أين**: `secret_store.py:115-140, 238-294`.

### 3.12 F-004 — history cleanup background (scheduler)
**المشكلة**: history cleanup في `main._daily_reset` froze UI.
**الحل**: moved to background scheduler job.
**أين**: `scheduler.py:478-506`.

### 3.13 F-005 — atomic_reset_notified deny-list (rpc_app)
**المشكلة**: `atomic_reset_notified` asserts main_thread، called via RPC = wrong thread.
**الحل**: removed from allowlist + private deny-list.
**أين**: `rpc_app.py:286-292, 1929-1934`.

### 3.14 F-05 — QApplication precondition (server_watchdog)
**المشكلة**: QTimer parent valid required.
**الحل**: caller must create QApplication first. F-05 fallback في tests.
**أين**: `server_watchdog.py:211-232`.

### 3.15 F-06 — OS-level PID lock (launcher)
**المشكلة**: PID file content alone = stale PID confusion.
**الحل**: OS lock authoritative + decision matrix.
**أين**: `launcher.py:27-277, 123-147`.

### 3.16 F-007 — Idempotency-aware retry (api_client)
**المشكلة**: non-idempotent writes retried on ambiguous errors → duplicates.
**الحل**: distinguish pre-send (safe) vs post-send (unsafe). retry only pre-send.
**أين**: `api_client.py:1065-1084, 1466-1477`.

### 3.17 F-007 — deque maxlen (rpc_app)
**المشكلة**: list slice O(n) blocked `_changes_cv` waiters.
**الحل**: `_change_log: deque(maxlen=N)` — O(1) auto-discard.
**أين**: `rpc_app.py:2151-2152`.

### 3.18 F-007 — exception transport (rpc_types)
**المشكلة**: PermissionError, AuthenticationError, RPCError not registered.
**الحل**: added to exception_registry.
**أين**: `rpc_types.py:79-96`.

### 3.19 F-008 — shutdown event (api_client)
**المشكلة**: retry loop didn't exit promptly على shutdown.
**الحل**: shared shutdown event.
**أين**: `api_client.py:1125`.

### 3.20 F-009 — write_lock timeout (rpc_app)
**المشكلة**: TOCTOU في check→decide pattern للـ write_lock.
**الحل**: timeout-based acquire (2s + 3s fallback).
**أين**: `rpc_app.py:2068-2096`.

### 3.21 F-009 — share-path verification (server_setup)
**المشكلة**: silent batch failures (e.g., share pointed to wrong path).
**الحل**: post-batch verify via wmic / PowerShell.
**أين**: `server_setup.py:224-350`.

### 3.22 F-009 — staging timeout vs grace race (upload_staging)
**المشكلة**: rename succeeded after wall-clock timeout fired → unconditionally deleted promoted dir.
**الحل**: grace window + flag check (`_promotion_done` Event).
**أين**: `upload_staging.py:1252-1302`.

### 3.23 F-010 — bounded recovery probe (upload_staging)
**المشكلة**: post-timeout branch re-blocked 30-60s على same unreachable share.
**الحل**: 1s timeout على recovery probe.
**أين**: `upload_staging.py:909-920`.

### 3.24 F-011 — heartbeat-protected staging marker (upload_staging)
**المشكلة**: long copies (> 1h) caught by `cleanup_orphans` Category-2 (mtime-based).
**الحل**: heartbeat thread bumps marker mtime every 60s.
**أين**: `upload_staging.py:1525-1537, 1552-1708`.

### 3.25 F-012 — sender_ip dedup (lan_discovery)
**المشكلة**: spoofed reply claiming legitimate (host, port) hid real reply.
**الحل**: dedup key = (host, port, sender_ip).
**أين**: `lan_discovery.py:353-366`.

### 3.26 F-013 — monotonic_ts mandatory (rpc_app)
**المشكلة**: restored entries could collide with new entries (false dedup).
**الحل**: mandatory monotonic_ts، synthesize -inf لو missing.
**أين**: `rpc_app.py:2183-2191`.

### 3.27 F-013 — cleanup_staged timeout (upload_staging)
**المشكلة**: unreachable share → cleanup_staged blocked 30-60s OS default.
**الحل**: `_run_with_timeout` (5s default).
**أين**: `upload_staging.py:1881-1927`.

### 3.28 F-014 — cache clear على token rotation (rpc_app)
**المشكلة**: revoked client could replay cached responses for up to 1h TTL.
**الحل**: configure() clears idem cache على token registry change.
**أين**: `rpc_app.py:136-173`.

### 3.29 F-015 — backup connection timeout (scheduler)
**المشكلة**: 5s timeout على backup conn → "database is locked" على slow share.
**الحل**: 120s timeout.
**أين**: `scheduler.py:320-321`.

### 3.30 F-018 — Atomic snapshot (api_client)
**المشكلة**: long-lived threads could read mismatched (session, base_url).
**الحل**: every read outside configure() uses `_snapshot()` under `_lock`.
**أين**: `api_client.py:405-447`.

### 3.31 F-019 — minimum 300s misfire grace (scheduler)
**المشكلة**: slow cycles على large DBs triggered spurious EVENT_JOB_MISSED.
**الحل**: minimum 300s grace.
**أين**: `scheduler.py:955, 1187`.

### 3.32 F-022 — sole blessed entry-producer (rpc_app)
**المشكلة**: direct `_change_log.append` bypassed monotonic_ts validation.
**الحل**: `_append_change` = sole producer + gate.
**أين**: `rpc_app.py:2159-2181`.

### 3.33 F-024 — ordering invariant (rpc_app)
**المشكلة**: idem cache lookup before authz → cached response leaked.
**الحل**: required ordering: auth → rate-limit → init-error → payload → allowlist → idem.
**أين**: `rpc_app.py:1682-1712`.

### 3.34 F-025 — staging boundary (rpc_app)
**المشكلة**: excel_importer.read_file path validation.
**الحل**: `_require_excel_path_under_staging` AFTER allowlist، BEFORE func().
**أين**: `rpc_app.py:1960-1971`.

### 3.35 F-026 — undelete_case write classification (rpc_app)
**المشكلة**: undelete_case + purge_old_deletions misclassified as reads → skipped 2s fast-fail.
**الحل**: moved to WRITE_FUNCTIONS.
**أين**: `rpc_app.py:272-285, 405-411`.

### 3.36 F-029 — atomic config write (tls_cert)
**المشكلة**: race between concurrent config writers.
**الحل**: `app_config.update_atomic`.
**أين**: `tls_cert.py:359-387`.

### 3.37 F-031 — lock snapshot pattern (scheduler)
**المشكلة**: init() rebinds module global، old cycle's `release()` acted على different lock instance.
**الحل**: snapshot lock locally before acquire.
**أين**: `scheduler.py:199-210, 1114-1125`.

### 3.38 F-031b — refuse re-init while running (scheduler)
**المشكلة**: concurrent re-init re-bound globals underneath active worker.
**الحل**: refuse re-init while previous scheduler still running.
**أين**: `scheduler.py:1096-1112`.

### 3.39 F-034 — atomic global import slot (rpc_app)
**المشكلة**: TOCTOU في import slot reservation → 2 concurrent imports passed guard.
**الحل**: atomic claim via `_global_import_reserve_lock`.
**أين**: `rpc_app.py:1992-2067`.

### 3.40 F-035 — payload shape validation (rpc_app)
**المشكلة**: pre-fix string unpacked char-by-char as args.
**الحل**: validate module/function as str، args list، kwargs dict.
**أين**: `rpc_app.py:1648-1661`.

### 3.41 F-036 — pytest sentinel hard-reject (rpc_app)
**المشكلة**: frozen builds could weaponize pytest sentinel.
**الحل**: hard-reject auth bypass outside pytest. frozen binaries have no shell entry.
**أين**: `rpc_app.py:188-220`.

### 3.42 F-038 — pre-bound dataclasses (api_client)
**المشكلة**: `from modules.X import ClassName` returned generic callable → `isinstance()` crashed.
**الحل**: pre-bind real class objects في proxy `_cache`.
**أين**: `api_client.py:2223-2250`.

### 3.43 F-039 — minimum token length (rpc_app)
**المشكلة**: short tokens brute-forceable.
**الحل**: WARN لو length < 32 bytes.
**أين**: `rpc_app.py:65, 125-130`.

### 3.44 F-040 — X-Caller-User cap (rpc_app)
**المشكلة**: header flooding.
**الحل**: cap 256 bytes BEFORE URL-decode + sanitize after.
**أين**: `rpc_app.py:1289, 1325-1347`.

### 3.45 F-044 — _init_error_lock (rpc_app)
**المشكلة**: `_init_error` reads inconsistent in /health vs /rpc.
**الحل**: serialize via `_init_error_lock`.
**أين**: `rpc_app.py:58, 1582, 1625`.

### 3.46 F-045 — per-IP rate limit BEFORE auth (rpc_app)
**المشكلة**: flood saturated worker pool before auth checked.
**الحل**: rate-limit middleware first.
**أين**: `rpc_app.py:1215-1235`.

### 3.47 F-25 — HMAC deprecation window (invite)
**المشكلة**: v1 invites without HMAC accepted indefinitely.
**الحل**: deprecation date 2026-05-01 + WARN pre-deprecation + reject post.
**أين**: `invite.py:57-78, 368-403`.

### 3.48 F-27 — per-install entropy (secret_store)
**المشكلة**: same-machine attacker could decrypt DPAPI blobs.
**الحل**: per-install entropy file + cache-integrity check.
**أين**: `secret_store.py:79-97, 154-199, 201-417`.

### 3.49 F-26 — plaintext HTTP refuse (launcher)
**المشكلة**: token sent clear-text on non-loopback.
**الحل**: refuse plaintext HTTP without explicit `tls_required=false`.
**أين**: `launcher.py:599-644`.

### 3.50 F-022 / F-04 disable POST_RPC_EVENTS (api_client)
**المشكلة**: dual-publish (local 0ms + remote ≤500ms) → UI double-refresh.
**الحل**: empty POST_RPC_EVENTS dict. change_listener = sole publisher.
**أين**: `api_client.py:1005-1016, 1021`.

### 3.51 SRV-01 — session ownership enforcement (rpc_app)
**المشكلة**: import sessions could be hijacked by other users.
**الحل**: `_check_session_owner` at import progress + cancel paths.
**أين**: `rpc_app.py:2020-2029`.

### 3.52 SRV-02 — idem cache namespacing (rpc_app)
**المشكلة**: Alice's cached response could leak to Bob via colliding key.
**الحل**: namespace by (token_id, raw_key).
**أين**: `rpc_app.py:1728-1741`.

### 3.53 SRV-03 — chunked-transfer body cap (rpc_app)
**المشكلة**: chunked uploads bypassed Content-Length check.
**الحل**: wrap `request._receive` with `_limited_receive`.
**أين**: `rpc_app.py:1182-1211`.

### 3.54 SRV-04 — disk + UDP rate limits (multi)
**المشكلة**: UDP amplification + disk fill DoS.
**الحل**: per-source rate limit (lan_discovery) + disk thresholds (scheduler).
**أين**: `lan_discovery.py:158-195` + `scheduler.py:525-598`.

### 3.55 SRV-05 — exception extras (rpc_types)
**المشكلة**: structured exceptions lost attributes (e.g., `case_id`) on wire.
**الحل**: include JSON-safe extras in encode_exception.
**أين**: `rpc_types.py:283-298`.

### 3.56 SRV-06 — dedup window 0.1s (rpc_app)
**المشكلة**: 1.0s dedup window dropped legitimate close-back-to-back saves.
**الحل**: tighten to 0.1s.
**أين**: `rpc_app.py:2611-2617`.

### 3.57 SRV-08 — cleanup ordering (launcher)
**المشكلة**: PID lock released before unsubscribe → next startup race.
**الحل**: unsubscribe + scope-unfreeze BEFORE pid-lock release.
**أين**: `launcher.py:844-864`.

### 3.58 SRV-11 — generic 401 (rpc_app)
**المشكلة**: "server token not configured" leaked information.
**الحل**: require Bearer header first، generic 401 for both missing/no-tokens.
**أين**: `rpc_app.py:1260-1266`.

### 3.59 SRV-12 — IPAddress SAN (tls_cert)
**المشكلة**: IP-literal advertise_host failed pin check.
**الحل**: include x509.IPAddress SANs.
**أين**: `tls_cert.py:126-147`.

### 3.60 SRV-13 — SO_EXCLUSIVEADDRUSE (lan_discovery)
**المشكلة**: dual responders على same UDP port silently shadowed.
**الحل**: Windows SO_EXCLUSIVEADDRUSE.
**أين**: `lan_discovery.py:123-145`.

### 3.61 SRV-14 — explicit body validation (rpc_app)
**المشكلة**: malformed /presence/edit body crashed handler.
**الحل**: 422 for JSON decode + custom downstream validation.
**أين**: `rpc_app.py:3068-3069`.

### 3.62 SRV-14 — check_dns default False (invite)
**المشكلة**: paste exfiltrated clipboard hits to attacker domain.
**الحل**: default `check_dns=False`.
**أين**: `invite.py:281-288`.

### 3.63 SRV-16 — write-lock budget shrink (rpc_app)
**المشكلة**: 30s timeout starved /rpc + /health + /changes.
**الحل**: 2s + 3s = 5s total.
**أين**: `rpc_app.py:2081-2089`.

### 3.64 SRV-TIMING — constant-time auth (rpc_app)
**المشكلة**: early-break in auth loop = timing attack.
**الحل**: full registry loop (no early-break).
**أين**: `rpc_app.py:1246-1256, 1277-1283`.

### 3.65 SRV-TLS-RACE — actual_bind_host (launcher)
**المشكلة**: TLS auto-gen evaluated `non_loopback` before config loaded.
**الحل**: pass actual bound socket host.
**أين**: `launcher.py:571-597`.

### 3.66 CB-01 — invariant enforcement (circuit_breaker)
**المشكلة**: count + opened_at could desync under concurrent failure/reset.
**الحل**: `_assert_invariant_locked` re-asserts على every state mutation.
**أين**: `circuit_breaker.py:70-122, 156-193, 217-248`.

### 3.67 CL-5 — generation token (change_listener)
**المشكلة**: rapid stop/start race produced duplicate listeners.
**الحل**: `_listener_token` increments على every start، worker exits على mismatch.
**أين**: `change_listener.py:46-58`.

### 3.68 CL-6 — one-shot RPC subscription (change_listener)
**المشكلة**: re-start added unbounded subscribers.
**الحل**: `_rpc_events_wired` boolean guard.
**أين**: `change_listener.py:60-68`.

### 3.69 CLI-01 — close session outside lock (api_client)
**المشكلة**: in-flight pool sockets blocked على lock release.
**الحل**: close old session OUTSIDE lock.
**أين**: `api_client.py:260, 334`.

### 3.70 CLI-02 — narrow pre-send classification (api_client)
**المشكلة**: default unknown errors classified as pre-send → unsafe retry.
**الحل**: default to "possibly post-send" (safe path).
**أين**: `api_client.py:1137`.

### 3.71 CLI-04 — log non-JSON /import/start response (api_client)
**المشكلة**: malformed response = blank error.
**الحل**: log response text/CT.
**أين**: `api_client.py:1904`.

### 3.72 CLI-05 — DATE job for catch-up (scheduler)
**المشكلة**: inline catch-up ran on health-check thread، competing for executor slot.
**الحل**: schedule one-shot DATE job.
**أين**: `scheduler.py:883-900`.

### 3.73 CLI-06 — deterministic idem key (api_client)
**المشكلة**: caller-side retries had different idem keys.
**الحل**: derive from payload hash + explicit override.
**أين**: `api_client.py:1260-1298`.

### 3.74 CLI-15 — explicit localzone (scheduler)
**المشكلة**: APScheduler default pinned TZ at construction.
**الحل**: pass `localzone` to CronTrigger.
**أين**: `scheduler.py:1297-1306`.

### 3.75 CLI-16 — active mismatch only (change_listener)
**المشكلة**: missing epoch field caused false force_resync.
**الحل**: only act on ACTIVE mismatch.
**أين**: `change_listener.py:214-222`.

### 3.76 CLI-18 — replace lock on init (scheduler)
**المشكلة**: lingering hold from previous lifecycle starved new scheduler's first tick.
**الحل**: replace module-level lock on every init().
**أين**: `scheduler.py:1114-1125`.

### 3.77 EVT-02 — bound-method-of-local-class WARNING (event_bus)
**المشكلة**: bound methods of local classes had `<locals>` in qualname، passed `__self__` guard.
**الحل**: second WARNING specifically for this pattern.
**أين**: `event_bus.py:170-193`.

### 3.78 H-3 — atomic snapshot_and_try_reset (circuit_breaker + scheduler)
**المشكلة**: TOCTOU between was_open check + try_reset.
**الحل**: single lock acquisition (atomic).
**أين**: `circuit_breaker.py:217-247` + `scheduler.py:227-230`.

### 3.79 INV-01 — decode rate limit (invite)
**المشكلة**: clipboard hijacker DoS (1000 fake invites/sec).
**الحل**: 30 attempts / 60s window.
**أين**: `invite.py:231-273`.

### 3.80 LCH-02 — thread join check (launcher)
**المشكلة**: zombie uvicorn threads silent.
**الحل**: timeout check + WARNING.
**أين**: `launcher.py:822-841`.

### 3.81 R3-1 — long-poll change-log (rpc_app)
**المشكلة**: clients had to poll explicitly، missed events.
**الحل**: long-poll with seq cursor + epoch.
**أين**: `rpc_app.py:2306-2324`.

### 3.82 R3-2 — presence beacons (rpc_app)
**المشكلة**: stale presence entries.
**الحل**: sweep on POST + GET paths.
**أين**: `rpc_app.py:2285-2304`.

### 3.83 R3-3 — default limit injection (api_client)
**المشكلة**: first-launch payload could exceed 4 MB on Wi-Fi.
**الحل**: default `limit=2000` on PAGINATED_READS.
**أين**: `api_client.py:1037-1040, 1558-1568`.

### 3.84 R4-5 — change_log persistence (rpc_app)
**المشكلة**: in-memory only — lost على restart.
**الحل**: SQLite v22 schema + 30-day retention + boot cleanup.
**أين**: `rpc_app.py:2373-2455`.

### 3.85 R4-9 — exponential backoff (api_client)
**المشكلة**: tight retry caused cascading load.
**الحل**: 0.5/1.5/4.5s backoff + 60s default timeout.
**أين**: `api_client.py:1059, 1062`.

### 3.86 R4-14 — secondary backup (scheduler)
**المشكلة**: single backup location = single point of failure.
**الحل**: configurable secondary path + retention.
**أين**: `scheduler.py:374-428`.

### 3.87 R5-1 — X-Caller-User URL-encoded (api_client + rpc_app)
**المشكلة**: Unicode usernames broke header parsing.
**الحل**: URL-encode + URL-decode.
**أين**: `api_client.py:142` + `rpc_app.py:1324-1347`.

### 3.88 R5-4 — change_log heartbeat (scheduler + rpc_app)
**المشكلة**: long-idle servers left clients in timeout limbo.
**الحل**: 5-min heartbeat advances `_change_seq`.
**أين**: `scheduler.py:431-445` + `rpc_app.py`.

### 3.89 R5-6 — graceful drain (launcher)
**المشكلة**: force_exit cut in-flight requests mid-write.
**الحل**: write_lock drain probe + uvicorn graceful + force_exit fallback.
**أين**: `launcher.py:762-865`.

### 3.90 R5-8 — client-mode-only listener (change_listener)
**المشكلة**: server mode could spawn listener — infinite loop.
**الحل**: `_is_client_mode()` guards entry.
**أين**: `change_listener.py:13`.

### 3.91 R6-1 — QApplication precondition (rpc_app)
**المشكلة**: event_bus.publish before QApplication = undefined.
**الحل**: main.py guarantees QApplication first.
**أين**: `rpc_app.py:21-24`.

### 3.92 R6-13 — DB init error visibility (launcher + rpc_app)
**المشكلة**: server up + DB broken = mysterious 200 OK / 500 mix.
**الحل**: 503 ServiceUnavailable على /health + /rpc.
**أين**: `launcher.py:314-333` + `rpc_app.py:1625-1634`.

### 3.93 R6-15 — _ImportBusySignal structured response (rpc_app + api_client)
**المشكلة**: import contention returned generic 503.
**الحل**: structured _ImportBusySignal client surface as toast.
**أين**: `rpc_app.py:1816-1820, 2068-2096` + `api_client.py:1718`.

### 3.94 R7-1 — X-Caller-Scope + ContextVar (rpc_app + api_client)
**المشكلة**: scope inferred from server PC = wrong workspace.
**الحل**: mandatory header + ContextVar في worker thread.
**أين**: `rpc_app.py:1746-1789, 1913-1920` + `api_client.py:19, 1328`.

### 3.95 R9-1 — logic module proxy (rpc_app + api_client)
**المشكلة**: logic module not RPC-callable from client.
**الحل**: whitelisted (reset_dead_letter، subscribe_cache_refresh، _refresh_thresholds_cache).
**أين**: `rpc_app.py:258` + `api_client.py:2141`.

### 3.96 R9-2 — version mismatch dispatch flip (server_watchdog + api_client)
**المشكلة**: incompatible client called broken endpoints.
**الحل**: detect + `set_dispatch_enabled(False)` + RPC_DISABLED event.
**أين**: `server_watchdog.py:132-181` + `api_client.py:16, 505, 1315`.

### 3.97 SS-01 — DPAPI LOCAL_MACHINE justification (secret_store)
**المشكلة**: per-user scope blocked service contexts.
**Justification**: LOCALAPPDATA ACL = user-restricted; F-27 entropy raises bar.
**أين**: `secret_store.py:58-75`.

### 3.98 TLS-01 — round-trip verification (tls_cert)
**المشكلة**: broken cert+key returned to caller → mysterious handshake errors.
**الحل**: parse + key-match check before returning.
**أين**: `tls_cert.py:207-251`.

### 3.99 TLS-02 — lowercase SAN (tls_cert)
**المشكلة**: case-sensitivity mismatch with older TLS stacks.
**الحل**: lowercase DNS names in SAN.
**أين**: `tls_cert.py:104-116`.

### 3.100 UPLD-01 — configurable promote timeout (upload_staging)
**المشكلة**: 10s hard-coded, slow shares hit timeout.
**الحل**: configurable [1, 300]s via app_config.
**أين**: `upload_staging.py:546-560`.

### 3.101 UPLD-02 — pending orphans + grace + retry (upload_staging)
**المشكلة**: timeout + completed-rename race destroyed promoted dirs.
**الحل**: 3 phases: grace window (Step 1) + pending orphans registry (Step 2) + SMB retry (Step 3).
**أين**: `upload_staging.py:605-654, 622-654, 657-676, 827-856`.

### 3.102 WDG-01 — slow-response WARNING (server_watchdog)
**المشكلة**: degradation invisible until full failure.
**الحل**: WARN at >60% of probe timeout.
**أين**: `server_watchdog.py:30-109`.

### 3.103 Wizard-bug #3 — package-attr install (api_client)
**المشكلة**: only `sys.modules` updated → `from modules import X` (eager) returned real module.
**الحل**: also `setattr(_modules_pkg, name, proxy)`.
**أين**: `api_client.py:2144-2221`.

### 3.104 Bug-fix 2026-04-16 — enum support (rpc_types)
**المشكلة**: DeadlineStatus lost across wire.
**الحل**: ENUM_REGISTRY + tagged dict + fallback.
**أين**: `rpc_types.py:48-60, 145-164`.

### 3.105 Issue 012 — UTC backup filenames (scheduler)
**المشكلة**: DST fall-back caused filename collisions.
**الحل**: UTC stamp.
**أين**: `scheduler.py:310-313`.

### 3.106 Issue 013 — JSON pathology (rpc_app)
**المشكلة**: nested containers / large arrays inflated memory before validation.
**الحل**: `_scan_json_pathology` before materialization.
**أين**: `rpc_app.py:1101-1140`.

### 3.107 Patch 1 #20 — atomic purge (scheduler)
**المشكلة**: undelete during purge revived row pointing to deleted folder.
**الحل**: hold write_lock across DB purge AND folder delete.
**أين**: `scheduler.py:601-750`.

### 3.108 BUG-08 — path containment (upload_staging)
**المشكلة**: `startswith` allowed sibling `C:\staging_backup` claimed inside `C:\staging`.
**الحل**: `_is_under` checks directory boundary.
**أين**: `upload_staging.py:974-992`.

### 3.109 BUG-09 — sparse poll logging (api_client)
**المشكلة**: every poll failure logged → log spam.
**الحل**: track consecutive failures + log sparsely.
**أين**: `api_client.py:1957`.

### 3.110 BUG-10 — validate /import/start response (api_client)
**المشكلة**: malformed response indexed → IndexError.
**الحل**: validate shape before indexing.
**أين**: `api_client.py:1895`.

### 3.111 Batch 04 / Snake.md 3.22 — _token_lock (rpc_app)
**المشكلة**: formal memory model didn't guarantee happens-before for `_token` reads.
**الحل**: explicit RLock.
**أين**: `rpc_app.py:67-74`.

### 3.112 Batch 05 / Snake.md 3.1 — TLS CA control (api_client)
**المشكلة**: verify flag не differentiated True/False/path.
**الحل**: explicit handling.
**أين**: `api_client.py:98, 209`.

### 3.113 Batch 05 / Snake.md 3.2 — body size cap (rpc_app)
**المشكلة**: large bodies materialized before validation.
**الحل**: 64 MB cap before materialization. Excel imports stream via upload_staging.
**أين**: `rpc_app.py:1141-1212`.

### 3.114 Batch 05 / Snake.md 3.3 — frozen builds reject pytest sentinel (rpc_app)
**المشكلة**: pytest sentinel weaponizable.
**الحل**: frozen binaries have no shell entry to pytest.
**أين**: `rpc_app.py:199-214`.

### 3.115 Batch 05 / Snake.md 3.4+3.8 — per-token rate limit (rpc_app)
**المشكلة**: leaked token saturated worker pool.
**الحل**: post-auth per-token rate limit + HMAC-prefix.
**أين**: `rpc_app.py:1604-1623, 878-890`.

### 3.116 Batch 05 / Snake.md 3.5 — safe exception whitelist (rpc_app)
**المشكلة**: server traceback leaked إلى client على unknown exception.
**الحل**: whitelist allowed exceptions + correlation ID for others.
**أين**: `rpc_app.py:489-533, 1823-1872`.

### 3.117 Batch 05 / Snake.md 3.18+3.24 — X-Caller-User allowlist (rpc_app)
**المشكلة**: log injection via username.
**الحل**: letters + digits + separators only.
**أين**: `rpc_app.py:1291-1347`.

### 3.118 Batch 05 / Snake.md 3.19 — explicit READ allowlist (rpc_app)
**المشكلة**: getattr on live module = re-exported callable vulnerability.
**الحل**: explicit READ_FUNCTIONS + WRITE_FUNCTIONS per module.
**أين**: `rpc_app.py:372-481`.

### 3.119 Batch 06 / Snake.md 3.7 — owner-gated import flag clear (rpc_app)
**المشكلة**: race could clear flag belonging to different session.
**الحل**: only release لو recorded owner == session_id.
**أين**: `rpc_app.py:2056-2066`.

### 3.120 Batch 06 / Snake.md 3.9 — since>=0 validation (rpc_app)
**المشكلة**: `since=-1` returned every entry.
**الحل**: explicit validation.
**أين**: `rpc_app.py:2951-2968`.

### 3.121 Batch 06 / Snake.md 3.10 — epoch UUID (rpc_app + change_listener)
**المشكلة**: server restart silent — clients waited indefinitely.
**الحل**: per-process epoch UUID + force_resync.
**أين**: `rpc_app.py:2139-2149` + `change_listener.py:34-37`.

### 3.122 Batch 06 / Snake.md 3.11 — 401/403 → AuthenticationError (api_client)
**المشكلة**: 401 retried — wasteful + log spam.
**الحل**: AuthenticationError = permanent، no retry.
**أين**: `api_client.py:1405, 1419`.

### 3.123 Batch 06 / Snake.md 3.12 — Retry-After (api_client)
**المشكلة**: client ignored server's Retry-After.
**الحل**: honor + override backoff upward.
**أين**: `api_client.py:1435, 1481`.

### 3.124 Batch 06 / Snake.md 3.13 — escalating failure logs (change_listener)
**المشكلة**: every failure logged at WARN.
**الحل**: escalate after 3 consecutive failures + AuthenticationError stops loop.
**أين**: `change_listener.py:40-44, 251-262`.

### 3.125 Batch 06 / Snake.md 3.14 — transition ordering (server_watchdog)
**المشكلة**: subscribers saw `is_version_mismatch=True` while RPC still dispatching.
**الحل**: flip dispatch FIRST, then commit state.
**أين**: `server_watchdog.py:138-181`.

### 3.126 Batch 06 / Snake.md 3.15 — strict change_log INSERT (rpc_app)
**المشكلة**: OR REPLACE tolerance masked seq-duplicate bugs.
**الحل**: strict INSERT — IntegrityError surfaces immediately.
**أين**: `rpc_app.py:2479-2485`.

### 3.127 Batch 06 / Snake.md 3.16 — best-effort drain (launcher)
**المشكلة**: write_lock drain timeout treated as fatal.
**الحل**: best-effort + log warning + proceed.
**أين**: `launcher.py`.

### 3.128 Batch 06 / Snake.md 3.17 — /changes 5 MB cap (rpc_app)
**المشكلة**: catch-up over 5 MB OOM'd client.
**الحل**: refuse + return partial + `more: true` hint.
**أين**: `rpc_app.py` + `api_client.py:847`.

### 3.129 Batch 06 / Snake.md 3.25 — session.headers immutable (api_client)
**المشكلة**: post-configure header mutation = race.
**الحل**: documented invariant + per-call via headers= kwarg.
**أين**: `api_client.py:24, 28-31`.

### 3.130 Batch 07 / Snake.md 6.7-6.18 — multiple scheduler fixes
**المشكلة + الحل**:
- 6.7: Sentry forwarding (APScheduler local except swallowed traceback).
- 6.9: non-blocking lock (concurrent interval + startup-one-shot).
- 6.10: per-day NOTIFY_STARTUP dedup.
- 6.14: write_lock holds across folder deletion.
- 6.17: reschedule decay 1/hour.
- 6.18: dual-clock circuit breaker.
**أين**: `scheduler.py` + `circuit_breaker.py`.

### 3.131 Batch 08 / Snake.md 7.1+7.3+7.4 — staging sanitization (upload_staging)
**المشكلة**: malicious filenames + path containment escape.
**الحل**: sanitize_user_filename + uuid4-hex pattern check + direct-child verification.
**أين**: `upload_staging.py:1183-1193, 1819-1863`.

### 3.132 Batch 10 — AuthenticationError bypass breaker (scheduler)
**المشكلة**: revoked token tripped circuit breaker → manual recovery required.
**الحل**: AuthenticationError lا تُحْسَب كـ failure.
**أين**: `scheduler.py:264-272`.

### 3.133 analysis/004 — backward time clamp (multiple)
**المشكلة**: paused VM / non-invariant TSC produced negative elapsed.
**الحل**: `max(0.0, ...)` clamp.
**أين**: `lan_discovery.py` + `circuit_breaker.py:214` + `scheduler.py`.

### 3.134 error.md #23 — persist-first atomicity (rpc_app)
**المشكلة**: in-memory append بدون disk persist = silent corruption على restart.
**الحل**: raise on persist failure → record_change rolls back seq.
**أين**: `rpc_app.py:2620-2637`.

### 3.135 error.md #25 — caller allowlist (rpc_app)
**المشكلة**: optional X-Caller-User enforcement.
**الحل**: `_check_caller_allowlist` after sanitization، before scope.
**أين**: `rpc_app.py:1714-1718`.

### 3.136 error.md #26 — broadcast scheduler housekeeping (rpc_app)
**المشكلة**: clients didn't invalidate caches after history_cleaned/deletions_purged.
**الحل**: broadcast events.
**أين**: `rpc_app.py:2314-2318`.

### 3.137 error.md #28 — disk usage probe (scheduler)
**المشكلة**: silent disk fill.
**الحل**: 20%/5% thresholds + DB_HEALTH_DEGRADED.
**أين**: `scheduler.py:525-598`.

### 3.138 error.md #30 — host resolution warning (invite)
**المشكلة**: paste with unresolvable host = mysterious connection failure.
**الحل**: optional check_dns logs warning (informational).
**أين**: `invite.py:431-457`.

### 3.139 error.md #33 — per-client token registry (rpc_app)
**المشكلة**: single token = mass revocation.
**الحل**: per-client list + revocation = config edit + restart.
**أين**: `rpc_app.py:76-184`.

### 3.140 error.md #34 / C1 — cert fingerprint pinning (api_client + tls_cert + invite)
**المشكلة**: self-signed cert + verify=False = MITM exposure.
**الحل**: SHA-256 DER fingerprint pin via urllib3.assert_fingerprint.
**أين**: `api_client.py:62, 99, 216, 301` + `tls_cert.py` + `invite.py:205-213, 467-469`.

### 3.141 error.md #35 / C2 — sweep stale cached host (api_client)
**المشكلة**: cached unreachable host kept retrying.
**الحل**: sweep + revalidate.
**أين**: `api_client.py:669`.

### 3.142 R7-3 — post-merge cutover_verify (cutover_verify.py)
**المشكلة**: post-merge orphan detection manual.
**الحل**: CSV report + exit codes.
**أين**: `cutover_verify.py:3`.

### 3.143 R7-5 — /diagnostic structured payload (rpc_app)
**المشكلة**: Settings dialog needed structured diagnostic data.
**الحل**: dedicated /diagnostic endpoint.
**أين**: `rpc_app.py:1416-1418`.

### 3.144 error.md #31 — /metrics gauges (rpc_app)
**المشكلة**: ops visibility manual.
**الحل**: Prometheus-style gauges + cron + curl.
**أين**: `rpc_app.py:1423-1552`.

## 4. ملخّص

145+ marker موَثَّق في Communication. الأنماط الأهم:
- **Atomicity**: F-001، F-014، F-022، F-024، F-031، F-034، F-018.
- **Cross-thread safety**: F-01، F-003، F-004، F-05.
- **Auth & Security**: F-003، F-014، F-024، F-039، F-040، SRV-TIMING، SRV-11، error.md #33، error.md #34.
- **Persistence atomicity**: error.md #23، Batch 06 / Snake.md 3.15، F-001 cursor.
- **Race protection**: F-009، F-018، F-031، F-034، CB-01، H-3، CL-5، Wizard-bug #3.
- **Failure recovery**: F-007، F-009 (staging)، F-010، F-011، F-013، F-015، CL-6، CLI-02، CLI-05.
- **Resilience**: CR-05، Batch 10، analysis/004، F-019.
- **Validation**: F-035، F-040، Batch 06 / Snake.md 3.9، Batch 05 / Snake.md 3.18+3.24.
- **Time conventions**: Issue 012، CLI-15، CB-01 dual-clock.
- **Network safety**: error.md #34 (C1)، SRV-12، SRV-13، F-012، F-26.

## 5. ملاحظات للمستقبل

كل bug تاريخي = invariant خفي يَنتقل سلوكياً. الـ implementations تُحَسَّم في `future/`. لكن الـ guarantees:
- "DB-first ← Queue-second = no double notification".
- "All-or-nothing batch".
- "Lock ordering = no deadlock".
- "Constant-time auth".
- "Cert fingerprint pinning".
- "Idempotency cache namespacing".
- "F-014 cache invalidation على token rotation".
- "Atomic snapshot pattern".
- "Persist-first change_log".
- "Strong-ref handlers".
- "Heartbeat-protected staging".
- "Atomic quarantine staging".
- "Circuit breaker dual-clock".
- "Per-IP + per-token rate limits".
- "Body size + JSON pathology caps".
- "Function allowlist explicit".
- "Safe exception forwarding".
- "X-Caller-Scope mandatory + ContextVar".
- "Session.headers immutable".
- "Lambda + local-function rejection".
- "Cross-thread marshalling".

# 15 — Strengths (Communication)

## 1. الغرض

ما الذي يَعمل بشكل صحيح في Communication ويَستحق الحفاظ عليه كسلوك أو ضمان (لا كتنفيذ).

## 2. السلوكيات والضمانات Load-bearing

### 2.1 3-mode architecture (standalone/server/client)
- Single binary، 3 deployment modes.
- main.py orchestrates.
- monkey-patch pattern في client mode keeps UI code unchanged.

### 2.2 Cert fingerprint pinning (error.md #34 / C1)
- urllib3 `assert_fingerprint` validates AT CONNECT TIME.
- Body NEVER sent على pin mismatch.
- self-signed-friendly (no CA chain).
- handshake aborts قبل token exposure.

### 2.3 Constant-time auth (SRV-TIMING)
- `hmac.compare_digest` over full token registry.
- No early-break — N-1 extra calls.
- Timing-attack-resistant.
- Negligible overhead (nanoseconds vs LAN RTT milliseconds).

### 2.4 X-Caller-Scope mandatory + ContextVar (F-003 / R7-1)
- Header validation = fail-closed.
- ContextVar in worker thread (R2-9 belt-and-suspenders).
- Cross-workspace bypass impossible.
- Tests pinned (test_rpc_F24_allowlist_before_idem.py).

### 2.5 Per-client token registry (error.md #33 / H2)
- `(token_id, token_value)` list.
- Revocation = config edit + restart.
- Audit logs use token_id (raw value never logged).
- Legacy single-token compat (id="legacy").

### 2.6 F-14 cache invalidation على token rotation
- Idempotency cache cleared على every `configure()`.
- Revoked client cannot replay cached responses for 1h TTL.
- Brute-force clear acceptable: cache bounded، configure rare.

### 2.7 Idempotency cache namespacing (SRV-02)
- Key = `(token_id, X-Idempotency-Key)`.
- Alice's cached response cannot leak to Bob.
- LRU bounded + 1h TTL.

### 2.8 F-24 ordering invariant (rpc_app)
Strict ordering: auth → rate-limit → init-error → payload → allowlist → idem.
- Tests pinned by test_rpc_F24_allowlist_before_idem.py.
- لا cache lookup before authz.

### 2.9 Lock ordering binding (F-6 / F-001)
`write_lock → cycle_lock → cache_lock → failure_lock → app_state._lock → database._lock`.
- Inverse = deadlock مع `_daily_reset`.
- Documented في rpc_app docstring.

### 2.10 Cross-thread marshalling (F-01)
- `_MainThreadMarshaller` parented to GUI thread.
- `QMetaObject.invokeMethod(QueuedConnection)` = guaranteed main-thread execution.
- Worker-thread publishes safe.
- Tests cover thread affinity.

### 2.11 Strong refs for change-log handlers (F-004)
- Stored في `_change_log_handlers` module dict.
- Weakref death prevented.
- Long-lived handlers stable.

### 2.12 Persist-first change_log atomicity (error.md #23)
- `_persisted_seq` cursor exposed.
- Persist failure → raise → record_change rolls back seq.
- لا silent corruption على crash.

### 2.13 Strict INSERT للـ change_log (Batch 06 / Snake.md 3.15)
- لا `OR REPLACE`.
- IntegrityError surfaces seq duplicates immediately.

### 2.14 F-022 sole blessed entry-producer
- `_append_change` = sole gate.
- Validates monotonic_ts (F-013).
- Tripwire prevents bypass.

### 2.15 F-007 deque maxlen
- O(1) auto-discard.
- لا cv blocking under high load.

### 2.16 Epoch UUID per server boot (Batch 06 / Snake.md 3.10)
- Generated على every server start.
- Returned في every /changes response.
- Mismatch → `full_resync: true` على client.
- Covers seq reuse.

### 2.17 Atomic snapshot في api_client (F-18)
- `_snapshot()` reads `(_session, _base_url, ...)` تحت `_lock`.
- Long-lived threads capture once + reuse.
- Tests pinned.

### 2.18 Self-healing transport floor (api_client)
- لا HTTPS-non-loopback → HTTP downgrade.
- Sticky secure floor.
- Self-heal على detected downgrade.

### 2.19 Idempotency-aware retry (F-007)
- IDEMPOTENT_FUNCTIONS frozenset.
- Pre-send vs post-send classification.
- Non-idempotent + post-send = propagate.
- Pre-send = retry.
- Default unknown = "possibly post-send" (safe path).

### 2.20 Session.headers immutability (Batch 06 / Snake.md 3.25)
- Post-configure invariant documented.
- Per-call headers via `headers=` kwarg.
- requests.Session thread-safe for sending.

### 2.21 Pre-bound dataclass cache (F-038)
- `_cache` dict per proxy.
- `from modules.X import ClassName` returns real class.
- `isinstance()` works.

### 2.22 Two-phase monkey-patch (Wizard-bug #3)
- `sys.modules['modules.X']` = proxy.
- `setattr(_modules_pkg, 'X', proxy)`.
- Both `from modules import X` (eager) + `import modules.X` (lazy).

### 2.23 Long-poll change_log (R3-1 + R4-5)
- `since=N` cursor.
- 5-30s timeout.
- Persistent (SQLite v22).
- 30-day retention.
- Boot cleanup.

### 2.24 R5-4 heartbeat
- 5-min change_log entry.
- Confirms writer alive.
- Advances cursor.

### 2.25 Body size + JSON pathology caps
- 64 MB body cap (Batch 05 / Snake.md 3.2).
- JSON pathology scan قبل materialization (Issue 013).
- SRV-03 chunked-transfer wrapping.

### 2.26 Per-IP + per-token rate limits
- Per-IP pre-auth (F-045).
- Per-token post-auth (Batch 05 / Snake.md 3.4+3.8).
- HMAC-prefix bucket key (never logged).
- 429 with Retry-After.

### 2.27 Function allowlist explicit (Batch 05 / Snake.md 3.19)
- Explicit `READ_FUNCTIONS` + `WRITE_FUNCTIONS` per module.
- لا `getattr` على live module.
- Re-exported callable vulnerability blocked.

### 2.28 Safe exception forwarding (Batch 05 / Snake.md 3.5)
- Whitelist allowed exceptions.
- Unknown → generic RuntimeError + correlation ID.
- Server traceback لا يُسَرَّب.

### 2.29 SRV-05 exception extras
- Structured exceptions retain attributes (case_id, op_name).
- JSON-safe filtering.

### 2.30 Atomic global import slot (F-034 + R6-5)
- `_global_import_reserve_lock` claims atomically.
- Closes TOCTOU.
- Owner-gated clear (Batch 06 / Snake.md 3.7).

### 2.31 Write-lock 5s budget (R6-15 + SRV-16)
- 2s fast-fail (returns _ImportBusySignal لو import active).
- 3s fallback (returns 503).
- لا starvation للـ /rpc + /health + /changes.

### 2.32 Frozen-build pytest reject (F-036 + Batch 05 / Snake.md 3.3)
- Frozen builds refuse auth bypass.
- PyInstaller binaries have no shell entry to pytest.
- Weaponization mitigated.

### 2.33 Lambda + local-function rejection (event_bus)
- `subscribe()` rejects lambdas (ValueError).
- F-004 WARN لـ local functions.
- EVT-02 WARN لـ bound methods of local classes.

### 2.34 Destroyed-widget guard (_safe_dispatch)
- Try-except على QWidget destroyed.
- Silent skip dead widgets.

### 2.35 Identity-based cleanup (F-11)
- Dead refs identified by `is`، not `id()`.
- Recycled id slots not falsely matched.

### 2.36 Generation token (CL-5 change_listener)
- Worker observes token mismatch.
- Rapid stop/start race protected.

### 2.37 One-shot RPC subscription (CL-6 change_listener)
- `_rpc_events_wired` boolean guard.
- Re-start uses same subscription.
- لا unbounded subscriber growth.

### 2.38 Active-mismatch-only check (CLI-16 change_listener)
- Missing epoch field لا يُسَبِّب false force_resync.
- Only act على ACTIVE mismatch.

### 2.39 Auth failure stops loop (Batch 06 / Snake.md 3.13)
- AuthenticationError → stop change_listener loop.
- لا log spam from 401s.

### 2.40 Circuit breaker 3-state machine
- CLOSED ↔ OPEN ↔ HALF_OPEN.
- 5-failure threshold + 300s cooldown.
- CB-01 invariant: count >= max ⇔ opened_at is not None.

### 2.41 Dual-clock circuit breaker (Batch 07 / Snake.md 6.18)
- `_opened_at_wall` + `_opened_at_monotonic`.
- VM suspend لا يُجَمِّد breaker.

### 2.42 H-3 atomic snapshot_and_try_reset
- Single lock acquisition for was_open + try_reset.
- TOCTOU eliminated.

### 2.43 Callbacks outside lock (circuit_breaker)
- لا deadlock مع callback subsystems.
- on_open، on_half_open fire outside `_lock`.

### 2.44 AuthenticationError bypass (Batch 10)
- Permanent config error لا تُحْسَب كـ breaker failure.
- Next cycle retries فوراً.

### 2.45 Reschedule budget + decay (Batch 07 / Snake.md 6.17)
- 5 reschedules max.
- Decay 1/hour.
- Backward time-step clamp.

### 2.46 Per-day NOTIFY_STARTUP dedup (Batch 07 / Snake.md 6.10)
- Latches date NOW قبل firing.
- Restart-storm لا يُنتج multiple notifications.

### 2.47 Explicit localzone for cron (CLI-15)
- Midnight cron fires at local-wall-clock.
- TZ changes effective بعد restart only.

### 2.48 F-31 lock snapshot pattern (scheduler)
- Snapshot `_run_cycle_lock` locally before acquire.
- Re-init لا يُحَطِّم active worker.

### 2.49 F-31b refuse re-init while running (scheduler)
- Concurrent re-init blocked.

### 2.50 CLI-18 replace lock on init
- Lingering hold from previous lifecycle لا يَستارفي first tick.

### 2.51 F-015 backup connection 120s timeout
- Slow share لا يُسَبِّب "database is locked".
- WAL backup contract preserved.

### 2.52 R3-5 backup write_lock prohibition
- `Connection.backup()` لا يَتَطَلَّب write_lock.
- Tripwire documented.

### 2.53 Issue 012 UTC backup filenames
- DST fall-back لا يَخلق duplicate filenames.

### 2.54 R4-14 secondary backup
- Configurable path.
- USB / office PC share.
- Retention applies.

### 2.55 Patch 1 #20 atomic purge (Batch 07 / Snake.md 6.14)
- write_lock holds across DB purge AND folder delete.
- Concurrent undelete blocked.

### 2.56 Atomic quarantine staging (Phase 4)
- `mkdir .inprogress_<uuid>` → write marker → rename.
- لا window يَكون فيه final dir بدون marker.

### 2.57 Heartbeat-protected staging (F-011)
- 60s heartbeat bumps marker mtime.
- cleanup_orphans Category-2 لا يَنتهك uploads نشطة.
- Tripwire documented.

### 2.58 Wall-clock + grace + flag detection (F-009 staging)
- `_promotion_done` Event distinguishes "rename never happened" vs "rename succeeded after timeout".
- Pre-fix unconditional delete eliminated.

### 2.59 SMB transient retry (UPLD-02 Step 3)
- 3 attempts × (0.1, 0.3)s.
- AV oplock / sharing violations absorbed.

### 2.60 Pending orphans drain (UPLD-02 Step 2)
- Stuck orphans drained by next stage_for_upload.
- لا 1h server sweep wait.
- Age-gate (45s) avoids racing in-flight rename.

### 2.61 F-010 bounded recovery probe
- Post-timeout branch uses 1s budget.
- لا cascading hangs.

### 2.62 Stat-based existence (2026-04-23 A+D-lite)
- SMB auth errors classified correctly.

### 2.63 Two-phase probe + classified exceptions (upload_staging)
- `ShareUnreachableError`، `ShareNotFoundError`، `StagingSubfolderMissingError`، `StagingSubfolderProbeHangError`، `UNCAuthenticationError`.
- UI maps to specific remediation messages.

### 2.64 Filename sanitization (Batch 08 / Snake.md 7.1+7.3)
- Windows reserved names rejected.
- Trailing dots/spaces stripped.
- Path traversal blocked.

### 2.65 Path containment via _is_under (BUG-08)
- Directory boundary check (not startswith).
- Sibling `C:\staging_backup` rejected.

### 2.66 Async cleanup pool (F-013)
- GUI cleanup non-blocking.
- `_run_with_timeout` (5s default).
- لا OS default 30-60s timeout.

### 2.67 OS file lock authoritative (F-06 launcher)
- PID file content advisory only.
- Decision matrix لـ stale handling.
- TOCTOU fix.

### 2.68 F-002 server startup wait
- 5-second wait for `server.started` flag.
- لا LAN advertising قبل bind.

### 2.69 R6-13 DB init error visibility
- 503 على /health لو DB broken.
- Server stays up for /metrics + /diagnostic.

### 2.70 R5-6 graceful drain
- write_lock probe + uvicorn graceful + force_exit fallback.

### 2.71 SRV-08 cleanup ordering (launcher)
- Unsubscribe BEFORE PID release.
- لا stale subscribers across restart.

### 2.72 LCH-02 thread join WARNING
- Zombie uvicorn threads detected.

### 2.73 F-26 plaintext HTTP refuse (launcher)
- Refuse non-loopback HTTP without explicit `tls_required=false`.

### 2.74 SRV-TLS-RACE actual_bind_host
- TLS auto-gen evaluates correctly bound socket.

### 2.75 TLS-01 round-trip verification
- Cert + key parsed + matched قبل return.
- Broken pair never escapes ensure_self_signed_cert.

### 2.76 TLS-02 lowercase SAN
- Case-insensitive hostname matching.

### 2.77 SRV-12 IPAddress SAN
- IP-literal advertise_host supported.

### 2.78 F-002 3-step TLS validation
- File-exist + parse + key-match.
- Specific error messages.

### 2.79 F-29 atomic config write
- Race-free fingerprint persistence.

### 2.80 F-004 entropy lock invariant (secret_store)
- 2 concurrent callers receive identical bytes.
- Tripwires documented.

### 2.81 F-27 per-install entropy
- DPAPI raised against same-machine attacker.
- Cache-integrity check (F-027 patch).

### 2.82 SS-01 LOCAL_MACHINE acceptable
- LOCALAPPDATA ACL = user-restricted.
- Justified.

### 2.83 Self-describing prefixes (secret_store)
- `dpapi:`، `fernet:`، plaintext.
- Clean degradation.

### 2.84 Legacy DPAPI compat (secret_store)
- Pre-F-27 saved tokens decryptable.
- Two-attempt path.

### 2.85 4-layer invite protection
- CRC32 (truncation).
- HMAC (tampering).
- Expiry (TTL).
- Rate limit (DoS).

### 2.86 INV-01 decode rate limit
- 30 / 60s window.
- Atomic check-and-append.

### 2.87 SRV-14 check_dns default False
- Paste doesn't exfiltrate clipboard.

### 2.88 Distinct invite exception types
- `InviteError`، `InviteExpiredError`، `InviteRateLimitError`.
- UI distinguishes.

### 2.89 SRV-04 per-source rate limit (lan_discovery)
- 1 RPS sustained / 3 RPS burst.
- UDP amplification blocked.

### 2.90 SRV-13 SO_EXCLUSIVEADDRUSE
- Dual responders blocked على Windows.

### 2.91 F-012 sender_ip dedup
- Spoofed replies surface as DUP.

### 2.92 Multi-interface arming (lan_discovery)
- Probe على every IPv4 interface.

### 2.93 Magic byte filter
- Random UDP لا يُنتج false replies.

### 2.94 Idempotent server_setup batch
- Re-run = no error.
- F-009 share-path verification.

### 2.95 wmic + PowerShell fallback
- Windows 11 24H2+ supported.

### 2.96 Status file silent-failure detection
- Lines 215-220 server_setup.

### 2.97 WDG-01 slow-response WARNING
- Degradation visibility قبل full failure.

### 2.98 Batch 06 / Snake.md 3.14 transition ordering (watchdog)
- Flip dispatch BEFORE state.
- Subscribers see consistent state.

### 2.99 Defer-on-error (watchdog)
- Partial state transitions avoided.

### 2.100 Failure threshold = 2 (watchdog)
- Single transient blip لا يُنتج SERVER_UNREACHABLE.

### 2.101 Tagged dict format (rpc_types)
- `__type__` registry lookup.
- Class identity guaranteed.

### 2.102 Enum decoder fallback (rpc_types)
- Version skew → raw value.
- Loose compat.

### 2.103 SRV-05 extras transport
- Structured exceptions retain attributes.

### 2.104 `allow_nan=False` (rpc_types)
- NaN poisoning blocked على outgoing.

### 2.105 Unknown __type__ tripwire
- WARN + raw dict fallback.
- DO NOT silence — protocol drift visibility.

### 2.106 R5-1 X-Caller-User URL-encoded
- Unicode usernames + control char sanitization.
- 256-byte cap (F-040).

### 2.107 R4-8 X-Caller-IP ContextVar
- Audit logging includes client IP.

### 2.108 Logger discipline
- Sparse logging on retries (BUG-09).
- Non-JSON response logged with CT (CLI-04).
- Auth errors stop loop instead of spamming (Batch 06 / Snake.md 3.13).
- Slow response WARNING (WDG-01).
- AUDIT_LOG_FAILURE re-emits daily (no dedup, design choice).

### 2.109 R7-3 cutover_verify audit
- Read-only.
- Idempotent.
- Exit codes for CI.

### 2.110 R7-5 /diagnostic + error.md #31 /metrics
- Structured ops visibility.
- Prometheus-style gauges.
- No new locks، no new counters.

## 3. ملخّص نقاط القوة

110+ سلوك load-bearing. الأنماط الأقوى:
- **Authentication chain**: F-003 + R7-1 + SRV-TIMING + error.md #33 + F-14 + F-024.
- **TLS pinning**: error.md #34 + TLS-01 + TLS-02 + SRV-12 + F-29 + invite signature.
- **Atomicity**: F-001 + F-014 + F-022 + F-024 + F-031 + F-034 + Patch 1 #20 + UPLD-02.
- **Cross-thread safety**: F-01 + F-003 + F-004 + F-05 + audit-fix.
- **Persist-first**: error.md #23 + Batch 06 / Snake.md 3.15 + F-001 cursor.
- **Heartbeat-protected resources**: F-011 + F-013 + R5-4.
- **Atomic quarantine staging**: Phase 4 + F-009 + UPLD-02.
- **Idempotency-aware retry**: F-007 + CLI-02 + CLI-06.
- **Self-healing transport**: api_client floor + watchdog reachability.
- **Generation guards**: epoch UUID + CL-5 token + F-027 entropy hash.
- **Bounded resources**: deque maxlen، rate buckets، pending orphans cap، idem cache TTL، 5 MB /changes cap، 64 MB body cap.
- **Defense-in-depth**: SCOPE_AWARE_FUNCTIONS + X-Caller-Scope header + allowlist + scope ContextVar.
- **Tripwires + KNOWN LIMITATIONs documented**: 10+ explicit tripwire comments.
- **Tests pinned للـ critical invariants**: F-18، F-24، F-007، CB-01، CL-5، Wizard-bug.

الـ "stack" يَكشف عن **production-hardened communication infrastructure** — كل safety measure له marker تاريخي يَشرحه.

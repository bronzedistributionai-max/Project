# 17 — Communication / current — Preservation Summary + Closure Note

> **هذا الملف هو أهم ملف لكاتب `future/`.**
> ليس مجرد تجميع للتقارير 01–16 — هو **filter قرار**: ماذا يَنتقل سلوكياً، وماذا يُتْرَك للحسم في `future/`.

---

## 0. ملاحظة الملكية (Cross-Layer Guarantees)

بعض الضمانات في هذا التقرير **لا تَملكها Communication وحدها** — هي عُقود مُتَّقاسَمة:

| الضمان | المالك الفعلي | علاقة Communication |
|--------|----------------|----------------------|
| Lock ordering `write_lock → cycle_lock → ...` (F-6 / F-001) | Cross-cutting (write_lock + cases_db + history_db + database) | rpc_app + scheduler يَلتزمون |
| All-or-nothing `mark_notified_batch` (F-011) | Repository (cases_db) | rpc_app dispatch يَعتمد |
| Threshold cache shared (M-01) | Repository + Domain (cases_db ↔ logic) | rpc_app يُمَرِّرها كـ data |
| Persist-first change_log (error.md #23) | Engine + Communication (rpc_app writes) | rpc_app writes SQL مباشرة |
| Reset chain ordering (atomic_reset_notified → reset_dead_letter) | Repository + BL | scheduler publishes MIDNIGHT_RESET_REQUESTED |
| `notify_expired` toggle semantics | Settings + BL | rpc_app يَنقل as data |
| Cert fingerprint pinning | Communication + Security | tls_cert + invite + api_client cooperate |
| Token at rest encryption | Communication + Security | secret_store + app_config |
| Event ownership (case_added إلخ) | Repository + BL (publishers) | rpc_app subscribes + persists، change_listener consumes |
| Cycle protection circuit breaker | Communication + BL | scheduler wraps logic.run_check_cycle |
| MIDNIGHT_RESET_REQUESTED main-thread (F-12) | Cross-cutting | scheduler publishes، main thread executes |

**القاعدة في `future/`**: كل ضمان مُتَّقاسَم يَجِب أن يَكون مَملوكاً لطبقة واحدة و معبَّراً عنه كـ contract صريح، أو مَحفوظاً بترتيب وحيد عبر الطبقات.

---

> **ملاحظة قبل قراءة §1**: الـ invariants أدناه موَثَّقة هنا **من زاوية Communication** لأنها تَظهر عبر الـ transport / sync / discovery / security / file-transfer paths. **هذا لا يَعني أن `Communication/future` سَيَملك تنفيذها كلها** — قد تَنتقل ملكية بعضها إلى Services & Jobs، Lifecycle، Logging/Diagnostics، Security/Reliability، أو Setup. الواجب على `future/`:
> - الحفاظ على الضمان السلوكي **أو** استبداله بضمان مكافئ موَثَّق.
> - تَحديد المالك الجديد لكل invariant عبر مُقارَنة الطبقات.
> - الفصل بين السلوك (يَنتقل) والتنفيذ (مَفتوح).

---

## 1. الـ Invariants التي يَجِب أن تَنتقل سلوكياً

### 1.1 Authentication Chain (rpc_app + api_client)
- **Bearer token** (per-client registry، `(token_id, token_value)`).
- **Constant-time compare** (SRV-TIMING، no early-break).
- **Token length minimum 32** (F-039).
- **X-Caller-User** URL-encoded + sanitized + 256-byte cap (R5-1 + F-040).
- **X-Caller-Scope** mandatory + ContextVar (F-003 + R7-1).
- **Idempotency cache** namespaced by (token_id, key) (SRV-02).
- **F-14 cache clear** على token rotation.
- **F-24 ordering**: auth → rate-limit → init-error → payload → allowlist → idem.
- **Scope validation** against `VALID_SCOPES`.
- **Caller allowlist** optional (error.md #25).

### 1.2 Lock Ordering Invariant (F-6 / F-001)
```
write_lock 
  → cases_db._cycle_lock 
  → cases_db._cache_lock 
  → history_db._failure_lock 
  → app_state._lock 
  → database._lock
```
- Inverse = deadlock مع `_daily_reset`.
- 5s write-lock budget (R6-15 + SRV-16): 2s + 3s.

### 1.3 Cross-Thread Safety (F-01 + audit-fix)
- `_MainThreadMarshaller` parented to GUI thread.
- `QMetaObject.invokeMethod(QueuedConnection)` = guaranteed main-thread execution.
- Worker-thread publishes safe.
- F-003 set_root invariant: `_root` set ⇔ `_marshaller` set.
- F-004 strong-ref handlers (event_bus + rpc_app `_change_log_handlers`).
- _safe_dispatch destroyed-widget guard.
- F-11 identity-based cleanup.

### 1.4 Persist-First Change Log (error.md #23 + R4-5)
- Allocate seq → persist to SQLite → append to in-memory deque → notify_all.
- F-001 `_persisted_seq` cursor exposed to /changes.
- F-022 sole blessed entry-producer (`_append_change`).
- F-013 monotonic_ts mandatory.
- F-007 deque maxlen (O(1) auto-discard).
- Strict INSERT (Batch 06 / Snake.md 3.15).
- 30-day retention.

### 1.5 Long-Poll Change Log Protocol (R3-1 + Batch 06 / Snake.md 3.10)
- `since=N` cursor.
- 5-30s timeout.
- **Epoch UUID per server boot** — mismatch → `full_resync: true`.
- **5 MB payload cap** (Batch 06 / Snake.md 3.17) — partial + `more: true` hint.
- **R5-4 heartbeat** every 5 min.
- **Validation**: since>=0 (Batch 06 / Snake.md 3.9).

### 1.6 TLS + Pinning (error.md #34 / C1)
- urllib3 `assert_fingerprint` validates AT CONNECT TIME.
- Body NEVER sent على pin mismatch.
- Self-signed-friendly (no CA chain).
- TLS-01 round-trip verification (parse + key-match).
- TLS-02 lowercase SAN.
- SRV-12 IPAddress SAN لـ IP-literal.
- F-002 3-step validation (file + parse + match).
- F-29 atomic config write.

### 1.7 Secret Store 3-Tier (secret_store)
- Tier 1: DPAPI (Windows) + per-install entropy (F-27).
- Tier 2: Fernet (AES-128-CBC + HMAC-SHA256) + scrypt.
- Tier 3: plaintext + WARNING.
- Self-describing prefixes (`dpapi:`، `fernet:`).
- F-004 entropy lock invariant (DO NOT loosen).
- F-027 cache-integrity check.
- Legacy DPAPI envelope compat.

### 1.8 Pairing URI (invite)
- `tradem://v1/?h=...&p=...&t=...&f=...&u=...&s=...&l=...&v=...&e=...&g=...&c=...`.
- 4-layer protection: CRC32 + HMAC + Expiry + Rate limit.
- F-25 HMAC deprecation window (2026-05-01).
- INV-01 30 / 60s decode rate limit.
- SRV-14 check_dns default False.
- Distinct exception types (InviteError، InviteExpiredError، InviteRateLimitError).

### 1.9 LAN Discovery (lan_discovery)
- UDP port 8766.
- SRV-04 per-source rate limit (1 RPS / 3 RPS burst).
- SRV-13 SO_EXCLUSIVEADDRUSE on Windows.
- F-012 `(host, port, sender_ip)` dedup.
- Multi-interface arming.
- Magic byte filter.
- **Token NEVER في discovery channel**.

### 1.10 Server Lifecycle (launcher)
- F-06 OS file lock authoritative + decision matrix.
- F-002 startup wait 5s.
- R6-13 DB init error visibility (503 على /health).
- R5-6 graceful drain (write_lock probe + uvicorn graceful + force_exit fallback).
- SRV-08 cleanup ordering (unsubscribe BEFORE PID release).
- F-26 plaintext HTTP refuse على non-loopback.
- SRV-TLS-RACE actual_bind_host.
- LCH-02 thread join WARNING.

### 1.11 Circuit Breaker (circuit_breaker)
- 3-state machine (CLOSED ↔ OPEN ↔ HALF_OPEN).
- 5-failure threshold + 300s cooldown.
- CB-01 invariant: count >= max ⇔ opened_at is not None.
- Dual-clock (Batch 07 / Snake.md 6.18) — wall + monotonic.
- H-3 atomic snapshot_and_try_reset.
- Callbacks outside lock.
- analysis/004 backward time clamp.

### 1.12 Scheduler Orchestration (scheduler)
- 9 cron jobs topology.
- F-31 lock snapshot pattern (init() rebinding safe).
- F-31b refuse re-init while running.
- CLI-18 replace lock on init.
- AuthenticationError bypass breaker (Batch 10).
- Reschedule budget + decay (5 max، 1/hour).
- Per-day NOTIFY_STARTUP dedup (Batch 07 / Snake.md 6.10).
- Explicit localzone (CLI-15).
- Suspend detection (gap > 7260s monotonic).
- Catch-up via DATE job (CLI-05).
- Sentry forwarding (Batch 07 / Snake.md 6.7).
- F-015 backup 120s timeout.
- R3-5 backup write_lock prohibition.
- Issue 012 UTC backup filenames.
- R4-14 secondary backup.
- Patch 1 #20 + Batch 07 / Snake.md 6.14 atomic purge.
- error.md #28 disk thresholds (20%/5%).

### 1.13 Atomic File Staging (upload_staging)
- Atomic quarantine: `.inprogress_<uuid>` → write marker → rename (Phase 4).
- F-011 heartbeat-protected lock marker (60s mtime bump).
- F-009 wall-clock + grace + flag detection.
- UPLD-02 SMB transient retry (3 × backoff).
- UPLD-02 pending orphans drain + 45s age-gate.
- F-010 bounded recovery probe (1s).
- Stat-based existence (2026-04-23 A+D-lite).
- Two-phase probe + classified exceptions.
- Filename sanitization (Batch 08 / Snake.md 7.1+7.3+7.4).
- Path containment via `_is_under` (BUG-08).
- Async cleanup pool (F-013، 5s default).

### 1.14 Client-Side RPC Proxy (api_client)
- F-18 atomic snapshot pattern.
- F-007 idempotency-aware retry (pre-send vs post-send).
- R4-9 exponential backoff (0.5، 1.5، 4.5s).
- 60s default timeout + LONG_TIMEOUTS dict.
- Batch 06 / Snake.md 3.11 401/403 → AuthenticationError (no retry).
- Batch 06 / Snake.md 3.12 Retry-After honored upward.
- Batch 06 / Snake.md 3.25 session.headers immutable.
- F-038 pre-bound dataclasses.
- Wizard-bug #3 two-phase monkey-patch.
- F-022 / F-04 disabled POST_RPC_EVENTS.
- Transport floor (no HTTPS → HTTP downgrade).
- Self-healing على detected downgrade.
- CLI-01 close session outside lock.
- CLI-02 narrow pre-send classification.
- CLI-06 deterministic idem key + override.
- F-23 non-typed file channel (general_files).
- F-024 cleanup categorization.

### 1.15 Change Listener (change_listener)
- R5-8 client-mode-only.
- R9-2 pause/resume على RPC_DISABLED/ENABLED.
- CL-5 generation token.
- CL-6 one-shot RPC subscription.
- CLI-16 active-mismatch only.
- Batch 06 / Snake.md 3.13 escalating failure logs.
- AuthenticationError stops loop.
- Deferred publish (no subscriber-blocks-listener).

### 1.16 Server Watchdog (server_watchdog)
- 2-failure threshold + 30s poll + 5s probe.
- WDG-01 slow-response WARNING (>60% of timeout).
- F-11 + R9-2 version mismatch dispatch flip.
- Batch 06 / Snake.md 3.14 transition ordering (flip dispatch BEFORE state).
- F-05 QApplication precondition.
- Defer-on-error.

### 1.17 Wire Contract (rpc_types)
- Tagged dict format (`__type__` registry lookup).
- 4 registries (dataclass + enum + exception + builtins).
- ISO 8601 datetime، base64 bytes، Decimal-as-string.
- SRV-05 exception extras transport.
- Bug-fix 2026-04-16 enum support + fallback لـ raw value.
- Unknown __type__ WARN + raw dict fallback (DO NOT silence).
- `allow_nan=False` على outgoing (load-bearing).

### 1.18 Function Allowlist + Module Whitelist (rpc_app)
- 12 modules whitelisted.
- READ_FUNCTIONS + WRITE_FUNCTIONS per module explicit (Batch 05 / Snake.md 3.19).
- F-005 deny-list (atomic_reset_notified).
- F-026 undelete_case + purge_old_deletions = WRITE_FUNCTIONS.
- F-025 excel_importer staging boundary.
- SRV-01 session ownership.
- F-034 atomic global import slot.
- R6-5 reserve-lock TOCTOU close.

### 1.19 Body + Argument Validation (rpc_app)
- 64 MB body cap (Batch 05 / Snake.md 3.2).
- JSON pathology scan (Issue 013).
- SRV-03 chunked-transfer wrapping.
- F-035 payload shape validation.
- _MAX_RPC_ARGS=1000 / _MAX_RPC_KWARGS=500.

### 1.20 Rate Limiting (rpc_app + invite + lan_discovery + scheduler)
- F-045 per-IP RPS (pre-auth).
- Batch 05 / Snake.md 3.4+3.8 per-token (post-auth، HMAC-prefix).
- Idempotency cache LRU + TTL.
- INV-01 invite decode 30/60s.
- SRV-04 LAN discovery 1/3 RPS.
- Reschedule budget 5 + decay 1/hour.
- Presence sweep.

### 1.21 Safe Exception Forwarding (Batch 05 / Snake.md 3.5)
- Whitelist allowed (DatabaseError، OptimisticLockError، RecordDeletedError، ImportValidationError، RPCError، PermissionError، AuthenticationError).
- Unknown → generic RuntimeError + correlation ID.
- Server traceback لا يُسَرَّب.
- SRV-05 extras transport.

### 1.22 Frozen-Build Pytest Reject (F-036 + Batch 05 / Snake.md 3.3)
- Frozen builds refuse auth bypass even if pytest sentinel present.
- PyInstaller has no shell entry to pytest.

### 1.23 Lambda + Local-Function Rejection (event_bus)
- subscribe() rejects lambdas (ValueError).
- F-004 WARN لـ local functions.
- EVT-02 WARN لـ bound methods of local classes.

---

## 2. الـ Behaviors المَطلوب الحفاظ عليها (Observable Contract)

| السلوك | المصدر | التقرير |
|--------|--------|---------|
| 3-mode architecture (standalone/server/client) | main.py + api_client + launcher | 01 |
| RPC dispatch with auth chain | rpc_app | 02 |
| Client RPC proxy (transparent _RemoteModule) | api_client | 03 |
| In-process pub/sub on main thread | event_bus | 04 |
| Cross-process pub/sub via long-poll | rpc_app + change_listener | 02 + 04 |
| Check cycle protected by circuit breaker | scheduler + circuit_breaker | 05 |
| Atomic file staging with cleanup | upload_staging | 06 |
| Server bootstrap + drain shutdown | launcher | 07 |
| TLS auto-gen + pinning + secret encryption + invite codec | tls_cert + secret_store + invite | 08 |
| LAN discovery + setup wizard + watchdog | lan_discovery + server_setup + server_watchdog | 09 |
| Wire contract: tagged dict + class identity | rpc_types | 10 |
| Cutover audit (read-only) | cutover_verify | 07 |

---

## 3. أنماط لا تَنتقل بشكلها الحالي (Anti-Patterns To Refactor)

> هذه ليست قرارات للـ `future/` — لكنها **مرشحة للحسم**. الشكل التنفيذي مفتوح.

### 3.1 Communication ← Domain coupling
12 modules hardcoded في rpc_app + api_client.
- **مرشح للحسم**: عقد/وسيط واضح بين Communication وDomain. الشكل التنفيذي مَفتوح.
- **التَحدي**: F-038 pre-bound classes، F-005 deny-list، F-025 staging boundary، scope ContextVar.

### 3.2 4 monolithic files (~9,400 lines combined)
- rpc_app.py (3,639) + api_client.py (2,312) + upload_staging.py (2,095) + scheduler.py (1,405).
- **مرشح للحسم**: فَصل المسؤوليات. الشكل التنفيذي مَفتوح.
- **التَحدي**: shared state، lock-ordering invariants، test setup.

### 3.3 PyQt6 + QTimer coupling (event_bus + server_watchdog)
- F-01 marshaller = Qt-bound.
- watchdog uses QTimer.
- **مرشح للحسم**: framework-agnostic cross-thread marshalling.

### 3.4 sys.modules monkey-patching (api_client)
- Wizard-bug history.
- Brittle import order.
- **مرشح للحسم**: explicit injection / DI / different proxy mechanism.

### 3.5 Schema awareness في rpc_app (change_log SQL)
- BL-state schema embedded في rpc_app.
- **مرشح للحسم**: persistence ownership.

### 3.6 scheduler → tray UI direct call
- scheduler imports `tray.show_balloon`.
- **مرشح للحسم**: events vs direct call.

### 3.7 scheduler → rpc_app heartbeat coupling (R5-4)
- scheduler imports `record_change`.
- **مرشح للحسم**: concern allocation (heartbeat = scheduler vs server).

### 3.8 7 ad-hoc rate-limit buckets
- per-IP، per-token، idem cache، presence، invite، listener_reschedule، LAN discovery.
- **مرشح للحسم**: unified rate-limit primitive.

### 3.9 25+ locks across files
- Cross-file lock-ordering analysis required.
- **مرشح للحسم**: explicit lock hierarchy + tools.

### 3.10 Module-level globals (~80)
- Testing complexity.
- **مرشح للحسم**: scoped state، DI، context managers.

### 3.11 Hidden cross-layer contracts
- F-001، F-014، F-022، F-024، F-031، error.md #23، R3-5، R5-4.
- **مرشح للحسم**: explicit interfaces (Protocol، abstract base، typed contract).

### 3.12 No type-safety on wire
- tagged dicts runtime-checked.
- **مرشح للحسم**: schema validation (JSON Schema، Protobuf، Avro).

### 3.13 Hardcoded thresholds (15+)
- 64 MB body، 30 RPS، 1h idem، 5s write-lock، 30 days retention، إلخ.
- **مرشح للحسم**: configuration injection.

### 3.14 No multi-server coordination
- Single PID lock = single-process design.
- **مرشح للحسم**: distributed coordination (لو HA يُطلب).

### 3.15 Heartbeat-as-mitigation (F-011 staging)
- KNOWN LIMITATION، tripwire-protected.
- **مرشح للحسم**: heartbeat invariant or replace mechanism.

### 3.16 12-module proxy registration hardcoded
- Adding module = code change.
- **مرشح للحسم**: dynamic registration / introspection.

### 3.17 Function allowlist hardcoded
- READ + WRITE FUNCTIONS per module.
- **مرشح للحسم**: declarative.

### 3.18 main.py mode-switching logic hardcoded
- standalone / server / client selection.
- **مرشح للحسم**: mode resolution وَ orchestration mechanism.

### 3.19 Stale-keep-alive heuristic (api_client KNOWN LIMITATION)
- Heuristic-only، not transport guarantee.
- **مرشح للحسم**: explicit request IDs (tripwire documented).

### 3.20 Tier 3 plaintext fallback (secret_store)
- Security WARNING-only.
- **مرشح للحسم**: enforce minimum encryption tier (or explicit accept).

---

## 4. Trade-offs المَحسومة في current (لا تُعاد المُساوَمة)

### 4.1 Cert fingerprint pinning (no CA chain)
- **القرار**: self-signed + pin هو الـ trust model.
- **السبب**: زيادة complexity مع CA = زيادة operational pain. self-signed مُناسبة للـ LAN deployment.
- **الحفاظ**: المَنطق يَنتقل. شكل cert rotation مَفتوح.

### 4.2 X-Caller-Scope mandatory
- **القرار**: omitted scope = 400 fail-closed.
- **السبب**: F-003 — pre-fix cross-workspace bypass.
- **الحفاظ**: invariant ينتقل. شكل scope propagation مَفتوح.

### 4.3 In-process server (not separate process)
- **القرار**: uvicorn = daemon thread داخل TrademarkMonitor.exe.
- **السبب**: in-process write_lock guarantee.
- **الحفاظ**: طالما write_lock يُسْتَخدَم، server in-process يَنتقل. شكل HA setup مَفتوح.

### 4.4 30-day change_log retention
- **القرار**: bounded retention.
- **السبب**: SQLite size + practical client offline window.
- **الحفاظ**: bound يَنتقل. شكل retention (days vs entries vs size) مَفتوح.

### 4.5 5-min change_log heartbeat
- **القرار**: scheduler emits heartbeat.
- **السبب**: long-idle servers + cursor advance.
- **الحفاظ**: heartbeat concept يَنتقل. شكل (5 min vs adaptive vs event-driven) مَفتوح.

### 4.6 5 MB /changes payload cap
- **القرار**: refuse large catch-up.
- **السبب**: client OOM protection.
- **الحفاظ**: cap يَنتقل. شكل (5 MB vs chunked replay vs adaptive) مَفتوح.

### 4.7 64 MB request body cap
- **القرار**: hard cap.
- **السبب**: DoS protection.
- **الحفاظ**: cap يَنتقل. شكل (64 MB vs streaming-only) مَفتوح.

### 4.8 5s write-lock budget (R6-15 + SRV-16)
- **القرار**: 2s + 3s split.
- **السبب**: 99.9th percentile healthy write time.
- **الحفاظ**: budget يَنتقل. شكل (split vs single-timeout vs adaptive) مَفتوح.

### 4.9 Discovery unauthenticated (lan_discovery)
- **القرار**: anyone on LAN learns server exists + version.
- **السبب**: zero-config first-run.
- **الحفاظ**: trust model يَنتقل. شكل (UDP vs mDNS vs HTTP probe) مَفتوح.

### 4.10 Schedule-driven cycle (not event-driven)
- **القرار**: APScheduler interval.
- **السبب**: simpler than event-driven. acceptable for single-server.
- **الحفاظ**: المَنطق يَنتقل. مرشح للـ revisit لو HA setup يُطلب.

### 4.11 F-014 brute-force cache clear على token rotation
- **القرار**: configure() يُفَرِّغ idem cache بالكامل.
- **السبب**: bounded cache + rare configure + legitimate client regenerates.
- **الحفاظ**: مَنطق invalidation يَنتقل. شكل (clear-all vs scoped) مَفتوح.

### 4.12 SRV-TIMING constant-time auth
- **القرار**: full registry loop (no early-break).
- **السبب**: timing attack resistance.
- **الحفاظ**: invariant يَنتقل.

### 4.13 SS-01 DPAPI LOCAL_MACHINE
- **القرار**: machine-scoped (any local user).
- **السبب**: LOCALAPPDATA ACL + service contexts.
- **الحفاظ**: justification ينتقل. شكل secret store مَفتوح.

### 4.14 F-011 heartbeat-as-mitigation
- **القرار**: KNOWN LIMITATION + tripwire.
- **السبب**: race-mitigation worth it. invariant غير enforceable.
- **الحفاظ**: tripwire ينتقل. شكل (heartbeat vs lock service vs reference-counted) مَفتوح.

### 4.15 sys.modules monkey-patching (api_client)
- **القرار**: UI code unchanged عند client mode.
- **السبب**: minimize migration burden.
- **الحفاظ**: transparency يَنتقل. شكل proxy mechanism مَفتوح.

### 4.16 F-04 disabled POST_RPC_EVENTS dual-publish
- **القرار**: change_listener = sole publisher في client mode.
- **السبب**: pre-fix UI double-refresh.
- **الحفاظ**: invariant ينتقل.

### 4.17 F-25 HMAC enforcement window (invite)
- **القرار**: 2026-05-01 deadline.
- **السبب**: gradual deprecation.
- **الحفاظ**: deprecation pattern ينتقل. شكل enforcement (date vs version) مَفتوح.

---

## 5. الـ Bugs التاريخية (Hidden Invariants)

> 145+ marker موَثَّق. الأهم — كل bug يَكشف invariant خفي يَجِب الحفاظ عليه:

### 5.1 Atomicity Markers
| Marker | الـ Invariant |
|--------|---------------|
| F-001 | _persisted_seq cursor (allocate→persist→append atomic) |
| F-014 | Cache clear على token rotation |
| F-018 | Atomic snapshot في api_client |
| F-022 | Sole blessed entry-producer |
| F-024 | Endpoint check ordering |
| F-031 | Lock snapshot pattern |
| F-034 | Atomic global import slot |
| Patch 1 #20 | Atomic purge (DB + folder under write_lock) |

### 5.2 Cross-Thread Safety
| Marker | الـ Invariant |
|--------|---------------|
| F-01 | Cross-thread event_bus marshalling |
| F-003 | set_root invariant + scope mandatory |
| F-004 | Strong refs for handlers + entropy lock |
| F-05 | QApplication precondition |
| audit-fix F-01 | Do not bypass event_bus.publish |

### 5.3 Auth & Security
| Marker | الـ Invariant |
|--------|---------------|
| F-014 | Cache invalidation timing |
| F-024 | Ordering invariant |
| F-039 | Token length minimum 32 |
| F-040 | X-Caller-User cap + sanitize |
| SRV-TIMING | Constant-time auth |
| SRV-11 | Generic 401 (no info leak) |
| error.md #33 | Per-client token registry |
| error.md #34 / C1 | Cert fingerprint pinning |
| F-26 | Plaintext HTTP refuse |
| F-27 / F-027 | Per-install entropy + integrity |
| F-25 | HMAC deprecation window |
| INV-01 | Invite decode rate limit |
| SRV-14 | check_dns default False |

### 5.4 Persistence Atomicity
| Marker | الـ Invariant |
|--------|---------------|
| error.md #23 | Persist-first change_log |
| Batch 06 / Snake.md 3.15 | Strict INSERT |
| F-001 | _persisted_seq cursor |
| F-013 | monotonic_ts mandatory |

### 5.5 Race Protection
| Marker | الـ Invariant |
|--------|---------------|
| F-009 | Write-lock timeout + staging timeout |
| F-018 | Atomic snapshot |
| F-031 / F-31b | Lock snapshot pattern + refuse re-init |
| F-034 | Atomic import slot |
| CB-01 | Circuit breaker state invariant |
| H-3 | Atomic snapshot_and_try_reset |
| CL-5 | Generation token (change_listener) |
| Wizard-bug #3 | Two-phase monkey-patch |
| F-004 | Entropy lock invariant |

### 5.6 Failure Recovery
| Marker | الـ Invariant |
|--------|---------------|
| F-007 | Idempotency-aware retry + deque maxlen |
| F-009 | Write-lock + staging detection |
| F-010 | Bounded recovery probe |
| F-011 | Heartbeat-protected staging |
| F-013 | Cleanup_staged timeout |
| F-015 | Backup connection 120s |
| CL-6 | One-shot RPC subscription |
| CLI-02 | Narrow pre-send classification |
| CLI-05 | DATE job for catch-up |

### 5.7 Resilience
| Marker | الـ Invariant |
|--------|---------------|
| Batch 10 | AuthenticationError bypass breaker |
| analysis/004 | Backward time clamp |
| F-019 | Minimum 300s misfire grace |

### 5.8 Validation
| Marker | الـ Invariant |
|--------|---------------|
| F-035 | Payload shape validation |
| F-040 | X-Caller-User cap |
| Batch 06 / Snake.md 3.9 | since>=0 validation |
| Batch 05 / Snake.md 3.18+3.24 | X-Caller-User allowlist |
| Batch 05 / Snake.md 3.19 | Explicit READ allowlist |
| Issue 013 | JSON pathology scan |

### 5.9 Time Conventions
| Marker | الـ Invariant |
|--------|---------------|
| Issue 012 | UTC backup filenames |
| CLI-15 | Explicit localzone for cron |
| CB-01 | Dual-clock circuit breaker |

### 5.10 Network Safety
| Marker | الـ Invariant |
|--------|---------------|
| error.md #34 / C1 | Cert fingerprint pinning |
| SRV-12 | IPAddress SAN |
| SRV-13 | SO_EXCLUSIVEADDRUSE |
| F-012 | Sender_ip dedup |
| F-26 | Plaintext HTTP refuse |
| TLS-01 | Round-trip verification |
| TLS-02 | Lowercase SAN |

### 5.11 Concurrency Discipline
| Marker | الـ Invariant |
|--------|---------------|
| Batch 04 / Snake.md 3.22 | _token_lock |
| Batch 06 / Snake.md 3.7 | Owner-gated import flag |
| Batch 06 / Snake.md 3.25 | session.headers immutable |
| Batch 07 / Snake.md 6.9 | Non-blocking lock (scheduler) |
| Batch 07 / Snake.md 6.18 | Dual-clock circuit breaker |
| F-31 | Lock snapshot pattern |
| CLI-01 | Close session outside lock |
| CLI-18 | Replace lock on init |

### 5.12 Operations
| Marker | الـ Invariant |
|--------|---------------|
| R3-5 | Backup write_lock prohibition |
| R5-4 | Change_log heartbeat |
| R5-6 | Graceful drain |
| R6-13 | DB init error visibility |
| SRV-08 | Cleanup ordering |
| LCH-02 | Thread join WARNING |
| error.md #28 | Disk usage thresholds |
| error.md #31 | /metrics gauges |
| R7-5 | /diagnostic endpoint |

> كل marker = test case للـ `future/`. لو الـ refactor يَكسر marker → الـ refactor مَكسور.

---

## 6. Acid Test للـ `future/`

> أي تصميم في `future/` يَجِب أن يَجتاز هذه الأسئلة. لو فَشِل → التصميم لا يَحفظ السلوك.

### 6.1 Authentication
- [ ] هل Bearer + scope + user chain مَحفوظ؟
- [ ] هل constant-time auth (SRV-TIMING) مَحفوظ؟
- [ ] هل F-14 cache invalidation على token rotation مَحفوظ؟
- [ ] هل F-24 endpoint check ordering مَحفوظ؟
- [ ] هل token registry per-client مَحفوظ؟
- [ ] هل token length minimum 32 مَحفوظ؟
- [ ] هل X-Caller-User URL-encoded + cap مَحفوظ؟
- [ ] هل SRV-11 generic 401 (no info leak) مَحفوظ؟
- [ ] هل F-036 frozen-build pytest reject مَحفوظ؟

### 6.2 Lock Ordering
- [ ] هل write_lock → cycle_lock → ... مَحفوظ (F-6 + F-001)؟
- [ ] هل deadlock مع _daily_reset مُسْتَحيل؟
- [ ] هل 5s write-lock budget مَحفوظ (R6-15 + SRV-16)؟
- [ ] هل _ImportBusySignal structured response مَحفوظ؟
- [ ] هل SCH-01 idempotent guard للـ midnight reset مَحفوظ؟

### 6.3 Cross-Thread Safety
- [ ] هل F-01 main-thread marshaller مَحفوظ؟
- [ ] هل F-004 strong refs for handlers مَحفوظ؟
- [ ] هل _safe_dispatch destroyed-widget guard مَحفوظ؟
- [ ] هل lambda + local-function rejection (event_bus) مَحفوظ؟
- [ ] هل F-11 identity-based cleanup مَحفوظ؟
- [ ] هل F-05 QApplication precondition مَحفوظ؟

### 6.4 Persistence
- [ ] هل error.md #23 persist-first مَحفوظ؟
- [ ] هل F-001 _persisted_seq cursor مَحفوظ؟
- [ ] هل F-022 sole blessed producer مَحفوظ؟
- [ ] هل F-013 monotonic_ts mandatory مَحفوظ؟
- [ ] هل Batch 06 / Snake.md 3.15 strict INSERT مَحفوظ؟
- [ ] هل F-007 deque maxlen مَحفوظ؟

### 6.5 Long-Poll Protocol
- [ ] هل R3-1 since cursor + timeout مَحفوظ؟
- [ ] هل R5-4 heartbeat مَحفوظ؟
- [ ] هل Batch 06 / Snake.md 3.10 epoch UUID مَحفوظ؟
- [ ] هل Batch 06 / Snake.md 3.17 5 MB cap مَحفوظ؟
- [ ] هل Batch 06 / Snake.md 3.9 since>=0 validation مَحفوظ؟
- [ ] هل R4-5 30-day retention مَحفوظ؟

### 6.6 TLS + Pinning
- [ ] هل error.md #34 fingerprint pinning مَحفوظ؟
- [ ] هل TLS-01 round-trip verification مَحفوظ؟
- [ ] هل TLS-02 lowercase SAN مَحفوظ؟
- [ ] هل SRV-12 IPAddress SAN مَحفوظ؟
- [ ] هل F-002 3-step validation مَحفوظ؟
- [ ] هل F-29 atomic config write مَحفوظ؟
- [ ] هل transport floor (no downgrade) مَحفوظ؟

### 6.7 Secret Store
- [ ] هل 3-tier (DPAPI / Fernet / plaintext) مَحفوظ؟
- [ ] هل F-004 entropy lock invariant مَحفوظ؟
- [ ] هل F-27 per-install entropy مَحفوظ؟
- [ ] هل F-027 cache-integrity check مَحفوظ؟
- [ ] هل legacy DPAPI compat مَحفوظ؟
- [ ] هل Tier 3 plaintext WARNING visibility مَحفوظ؟

### 6.8 Pairing Invite
- [ ] هل CRC32 + HMAC + Expiry + Rate-limit 4-layer مَحفوظ؟
- [ ] هل F-25 deprecation window pattern مَحفوظ؟
- [ ] هل INV-01 30/60s rate limit مَحفوظ؟
- [ ] هل SRV-14 check_dns default False مَحفوظ؟
- [ ] هل distinct exception types مَحفوظون؟

### 6.9 LAN Discovery
- [ ] هل SRV-04 per-source rate limit مَحفوظ؟
- [ ] هل SRV-13 SO_EXCLUSIVEADDRUSE مَحفوظ؟
- [ ] هل F-012 sender_ip dedup مَحفوظ؟
- [ ] هل magic byte filter مَحفوظ؟
- [ ] هل token NEVER في discovery channel مَحفوظ؟

### 6.10 Server Lifecycle
- [ ] هل F-06 OS lock authoritative مَحفوظ؟
- [ ] هل F-002 startup wait مَحفوظ؟
- [ ] هل R6-13 DB init error visibility مَحفوظ؟
- [ ] هل R5-6 graceful drain مَحفوظ؟
- [ ] هل SRV-08 cleanup ordering مَحفوظ؟
- [ ] هل LCH-02 thread join WARNING مَحفوظ؟
- [ ] هل F-26 plaintext refuse مَحفوظ؟
- [ ] هل SRV-TLS-RACE actual_bind_host مَحفوظ؟

### 6.11 Circuit Breaker + Scheduler
- [ ] هل CB-01 invariant مَحفوظ؟
- [ ] هل dual-clock (Batch 07 / Snake.md 6.18) مَحفوظ؟
- [ ] هل H-3 atomic snapshot_and_try_reset مَحفوظ؟
- [ ] هل callbacks outside lock مَحفوظ؟
- [ ] هل Batch 10 AuthenticationError bypass مَحفوظ؟
- [ ] هل F-31 lock snapshot مَحفوظ؟
- [ ] هل F-31b refuse re-init مَحفوظ؟
- [ ] هل CLI-15 explicit localzone مَحفوظ؟
- [ ] هل reschedule budget + decay مَحفوظ؟
- [ ] هل R5-4 heartbeat مَحفوظ؟
- [ ] هل F-015 backup 120s مَحفوظ؟
- [ ] هل R3-5 backup write_lock prohibition مَحفوظ؟
- [ ] هل Issue 012 UTC filenames مَحفوظ؟
- [ ] هل R4-14 secondary backup مَحفوظ؟
- [ ] هل Patch 1 #20 atomic purge مَحفوظ؟
- [ ] هل error.md #28 disk thresholds مَحفوظ؟

### 6.12 File Staging
- [ ] هل atomic quarantine (Phase 4) مَحفوظ؟
- [ ] هل F-011 heartbeat-protected lock marker مَحفوظ؟
- [ ] هل F-009 wall-clock + grace + flag مَحفوظ؟
- [ ] هل UPLD-02 SMB retry + pending orphans مَحفوظ؟
- [ ] هل F-010 bounded recovery probe مَحفوظ؟
- [ ] هل two-phase probe + classified exceptions مَحفوظ؟
- [ ] هل filename sanitization (Batch 08 / Snake.md 7.x) مَحفوظ؟
- [ ] هل path containment (BUG-08) مَحفوظ؟
- [ ] هل F-013 _run_with_timeout مَحفوظ؟

### 6.13 RPC Client Proxy
- [ ] هل F-18 atomic snapshot pattern مَحفوظ؟
- [ ] هل F-007 idempotency-aware retry مَحفوظ؟
- [ ] هل R4-9 exponential backoff مَحفوظ؟
- [ ] هل Batch 06 / Snake.md 3.11 401/403 → AuthError مَحفوظ؟
- [ ] هل Batch 06 / Snake.md 3.12 Retry-After upward مَحفوظ؟
- [ ] هل Batch 06 / Snake.md 3.25 session.headers immutable مَحفوظ؟
- [ ] هل F-038 pre-bound dataclasses مَحفوظ؟
- [ ] هل Wizard-bug #3 two-phase monkey-patch مَحفوظ؟
- [ ] هل F-04 disabled POST_RPC_EVENTS مَحفوظ؟
- [ ] هل F-024 cleanup categorization مَحفوظ؟
- [ ] هل CLI-06 deterministic idem key مَحفوظ؟

### 6.14 Watchdog + Listener
- [ ] هل WDG-01 slow-response WARNING مَحفوظ؟
- [ ] هل F-11 / R9-2 version mismatch مَحفوظ؟
- [ ] هل Batch 06 / Snake.md 3.14 transition ordering مَحفوظ؟
- [ ] هل CL-5 generation token مَحفوظ؟
- [ ] هل CL-6 one-shot subscription مَحفوظ؟
- [ ] هل CLI-16 active-mismatch only مَحفوظ؟
- [ ] هل auth failure stops listener مَحفوظ؟
- [ ] هل defer-on-error مَحفوظ؟

### 6.15 Wire Contract
- [ ] هل tagged dict format مَحفوظ؟
- [ ] هل 4-registry pattern مَحفوظ؟
- [ ] هل SRV-05 extras transport مَحفوظ؟
- [ ] هل enum decoder fallback مَحفوظ؟
- [ ] هل allow_nan=False outgoing مَحفوظ؟
- [ ] هل unknown __type__ tripwire مَحفوظ؟

### 6.16 Validation + Rate Limiting
- [ ] هل 64 MB body cap مَحفوظ؟
- [ ] هل JSON pathology scan مَحفوظ؟
- [ ] هل F-035 payload shape مَحفوظ؟
- [ ] هل F-045 per-IP rate-limit pre-auth مَحفوظ؟
- [ ] هل Batch 05 / Snake.md 3.4+3.8 per-token مَحفوظ؟
- [ ] هل function allowlist explicit مَحفوظ؟
- [ ] هل safe exception forwarding مَحفوظ؟

---

## 7. Closure Note

### 7.1 ما تَم توثيقه بثقة

**Transport core**:
- RPC server (rpc_app.py — endpoints + auth + dispatch + idempotency + change-log) (02).
- RPC client proxy (api_client.py — _RemoteModule + retry + scope/limit/file injection) (03).
- 145+ historical fixes documented (14).

**Pub/Sub**:
- event_bus (in-process) + change_listener (cross-process) (04).
- F-01 marshaller pattern.
- WeakRef cleanup + lambda rejection.

**Orchestration**:
- scheduler (9 cron jobs) + circuit_breaker (3-state machine) (05).
- F-31 lock snapshot pattern.
- AuthenticationError bypass.

**File transfer**:
- upload_staging (atomic quarantine + heartbeat + pending orphans) (06).
- F-009 + F-010 + F-011 + UPLD-02.

**Lifecycle**:
- launcher (PID lock + TLS + drain) + cutover_verify (audit) (07).
- F-06 + R5-6 + SRV-08.

**Security + Pairing**:
- tls_cert + secret_store + invite (08).
- error.md #34 fingerprint pin + F-27 entropy + F-25 HMAC deprecation.

**Discovery + Setup**:
- lan_discovery + server_setup + server_watchdog (09).
- SRV-04 + SRV-13 + F-012.

**Wire Contract**:
- rpc_types (tagged dicts + 4 registries) + change-log protocol (10).
- R4-5 + Batch 06 / Snake.md 3.10 + 3.15 + 3.17.

**Cross-cutting**:
- Consumers (11).
- Boundary violations (12).

**Quality**:
- 30 active issues + 9 structural + 10 tripwires (13).
- 145+ historical fixes (14).
- 110+ strengths (15).
- 50+ weaknesses (16).

### 7.2 الـ Gaps المُتَبَقِّية

- **circuit_breaker.py interaction with scheduler**: documented سطحياً (full failure-injection coverage gap).
- **cutover_verify.py**: 122-line minimal tool — light coverage.
- **upload_staging heartbeat tripwire**: documented كـ KNOWN LIMITATION + invariant غير enforceable.
- **Multi-server HA pathway**: NOT supported — explicit gap.
- **IPv6 LAN discovery**: NOT supported.
- **Cross-platform server_setup**: Windows-only — explicit gap.
- **Localized error strings**: text-matching fallback English-only (upload_staging classification).
- **F-25 invite deprecation extension**: hardcoded date 2026-05-01.
- **Some markers reference external docs** (e.g., P4_DAY2_DESIGN_NOTE.md، GOOD.md).
- **F-001 _persisted_seq invariant**: documented في rpc_app comments only.
- **F-022 sole producer**: code review only.
- **R3-5 backup write_lock prohibition**: comment-only.
- **R5-4 heartbeat scheduler-only assumption**: implicit.

### 7.3 ترتيب القراءة لكاتب `future/`

> هذه التَوصية للقراءة الأولى — لكن كاتب `future/` حُرّ في إعادة الترتيب.

1. **17** (هذا الملف) — Filter القرار + Acid Test.
2. **16** — Weaknesses (ما يَجِب تَحسينه).
3. **15** — Strengths (ما يَجِب الحفاظ عليه).
4. **12** — Boundary Violations (ما يَجِب فَكّه).
5. **13** — Active Issues (tripwires + KNOWN LIMITATIONs).
6. **14** — Fixed Issues (historical invariants).
7. **02** — RPC server (the heart).
8. **03** — RPC client proxy.
9. **10** — Wire contract (tagged dicts + change-log protocol).
10. **04** — event_bus + change_listener (pub/sub).
11. **05** — scheduler + circuit_breaker (orchestration).
12. **06** — upload_staging (file transfer).
13. **07** — launcher + cutover_verify (lifecycle).
14. **08** — security + pairing.
15. **09** — discovery + setup + watchdog.
16. **11** — Consumers (refactor blast radius).
17. **01** — Overview (للسياق الكلي).

### 7.4 ما ليس قراراً مُسْبَقاً للـ `future/`

> الشكل التنفيذي **مَفتوح للنقاش**. كاتب `future/` يُقَرِّر:

- شَكل الـ wire format (JSON vs MessagePack vs Protobuf vs Avro).
- شَكل الـ class identity (tagged dict vs schema vs explicit type IDs).
- شَكل الـ event delivery (in-process pub/sub vs message broker vs reactive streams).
- شَكل الـ cross-process delivery (long-poll vs SSE vs WebSocket vs push).
- شَكل الـ change persistence (SQLite vs Kafka vs SQS vs Redis stream).
- شَكل الـ proxy mechanism (sys.modules vs explicit injection vs DI).
- شَكل الـ retry policy (exponential vs other).
- شَكل الـ scope propagation (header vs implicit context vs metadata).
- شَكل الـ cert pinning (fingerprint vs CA vs SPKI hash).
- شَكل الـ secret encryption (DPAPI/Fernet vs HSM vs cloud KMS).
- شَكل الـ pairing (URI invite vs QR code vs out-of-band vs cloud signaling).
- شَكل الـ discovery (UDP broadcast vs mDNS vs Bonjour vs HTTP probe).
- شَكل الـ setup automation (batch script vs PowerShell module vs MSI installer).
- شَكل الـ health check (HTTP poll vs WebSocket vs heartbeat events).
- شَكل الـ version negotiation (mismatch hard-stop vs graceful degrade vs N-1 compat).
- شَكل الـ circuit breaker integration (per-cycle vs per-resource vs per-tenant).
- شَكل الـ scheduler library (APScheduler vs other vs custom).
- شَكل الـ job topology (single class vs registry vs declarative config).
- شَكل الـ file staging (SMB share vs HTTP upload vs cloud).
- شَكل الـ atomic guarantee (quarantine-rename vs other).
- شَكل الـ heartbeat (file mtime vs DB row vs lock service).
- شَكل الـ server framework (uvicorn vs other ASGI vs sync).
- شَكل الـ instance locking (file lock vs DB row vs distributed lock).
- شَكل الـ TLS resolution (auto-gen vs Let's Encrypt vs static).
- شَكل الـ graceful drain (write_lock probe vs request count vs other).
- شَكل الـ orchestration (main.py vs container vs DI framework).
- شَكل الـ data layer access (proxy vs explicit client vs ORM-like abstraction).
- هل HA setup يُدعَم (multiple servers)؟
- هل multi-tenancy على single server يُدعَم؟
- هل cross-platform deployment (Linux، macOS) يُدعَم؟
- هل clients consume events (push) vs pull (long-poll only)؟
- هل authenticated discovery يُضاف (Beacon-encrypted advertisement)؟
- هل HSM / smartcard support يُضاف؟
- هل streaming upload (no temp file)؟
- هل compression للـ /changes payload (gzip vs brotli)؟
- هل offline replay يَستطيع advance through long history (chunked replay)؟

### 7.5 الضمانات التي يَجِب أن تَنتقل إلى `future/` أو تُسْتَبْدَل بضمان مكافئ

> **ملاحظة الملكية**: بعض هذه الضمانات لا تَملكها Communication وحدها (راجع §0). الـ `future/` يَجِب أن يُحَدِّد المالك الجديد لكل ضمان.

#### A. Behavioral Guarantees (Communication مَملوكة)

1. 3-mode architecture (standalone/server/client).
2. RPC dispatch with auth chain (Bearer + scope + user).
3. Constant-time auth.
4. F-14 cache invalidation على token rotation.
5. F-24 endpoint check ordering.
6. Per-client token registry + revocation.
7. Persist-first change_log atomicity.
8. Long-poll change_log protocol (since + epoch + heartbeat + 5 MB cap).
9. Cert fingerprint pinning model.
10. 3-tier secret store (with degraded WARNING visibility).
11. Pairing URI 4-layer protection (CRC + HMAC + expiry + rate-limit).
12. LAN discovery unauthenticated by design.
13. Server lifecycle (PID lock + TLS + drain shutdown).
14. Circuit breaker 3-state + dual-clock + invariant.
15. Scheduler topology (check + 8 housekeeping jobs).
16. AuthenticationError bypass breaker.
17. Atomic file staging + heartbeat protection.
18. RPC client proxy (transparent module access).
19. F-007 idempotency-aware retry.
20. F-18 atomic snapshot pattern.
21. F-04 disabled dual-publish.
22. Event bus main-thread guarantee + WeakRef + lambda rejection.
23. change_listener generation token + one-shot RPC subscription.
24. server_watchdog version mismatch dispatch flip.
25. Tagged dict wire format + class identity.
26. Module + function allowlist explicit.
27. Body + JSON pathology validation.
28. Per-IP + per-token rate limits.
29. Safe exception forwarding.
30. Frozen-build pytest reject.

#### B. Cross-Layer Contracts (مَملوكة عبر طبقات)

31. **Lock ordering write_lock → cycle_lock → ...** — owner: cross-cutting + Repository.
32. **All-or-nothing mark_notified_batch (F-011 BL)** — owner: Repository (cases_db).
33. **Reset chain ordering** — owner: Repository (cases_db.atomic_reset_notified) + scheduler consumer.
34. **Threshold cache shared (M-01)** — owner: cross-layer (Repository ↔ Domain).
35. **Persist-first change_log** — owner: Engine (schema) + Communication (writer).
36. **MIDNIGHT_RESET_REQUESTED main-thread (F-12)** — owner: cross-cutting + main thread executor.
37. **R5-4 heartbeat scheduler→rpc_app** — owner: cross-layer.
38. **R3-5 backup write_lock prohibition** — owner: scheduler + DB.
39. **F-014 cache invalidation timing** — owner: Communication (rpc_app + idem) + Settings.
40. **Event ownership (case_added إلخ)** — owner: Repository publishers + rpc_app subscribers.
41. **TLS fingerprint coordination** — owner: tls_cert + invite + api_client + secret_store.
42. **Cycle protection circuit breaker** — owner: scheduler + BL.

> كل ضمان في B يَجِب أن يُكْتَب صراحة في `future/` كـ contract بين الطبقات.

#### C. Anti-patterns مَطْلوب فَكّها (لكن السلوك يَنتقل)

43. Communication ← 12 Domain modules → استبدال بـ عقد/وسيط واضح أو DI.
44. 4 monolithic files (~9,400 lines) → فَصل المسؤوليات.
45. PyQt6 + QTimer coupling → framework-agnostic marshalling.
46. sys.modules monkey-patching → explicit injection / DI.
47. Schema awareness في rpc_app (change_log SQL) → BL يَملك queue intent، Engine يَملك schema.
48. scheduler → tray UI → events vs direct call.
49. scheduler → rpc_app heartbeat coupling → concern allocation.
50. 7 ad-hoc rate-limit buckets → unified primitive.
51. 25+ locks across files → explicit lock hierarchy.
52. Module-level globals (~80) → scoped state، DI.
53. Hidden cross-layer contracts → explicit Protocol/abstract base.
54. No type-safety on wire → schema validation.
55. Hardcoded thresholds (15+) → configuration injection.
56. No multi-server coordination → distributed coordination (لو HA يُطلب).
57. Heartbeat-as-mitigation tripwire (F-011) → invariant or replace mechanism.
58. 12-module proxy/whitelist hardcoded → declarative.
59. Function allowlist hardcoded → declarative.

> الأنماط في C تُفَكّ، لكن **السلوك المُغَطّى بـ A + B لا يَتَغَيَّر**.

### 7.6 قائمة الـ Readiness

- [x] جميع الـ 18 تقرير (00–17) مَكتوبة.
- [x] الـ 145+ markers تاريخية مَوَثَّقة (14).
- [x] الـ invariants مَفصولة عن الـ implementation.
- [x] الـ ownership notes للـ cross-layer guarantees مَكتوبة (§0).
- [x] الـ Acid Test مَوَثَّق (16 sections × 100+ check items) (§6).
- [x] الـ anti-patterns مَفصولة عن الـ behaviors التي تَنتقل (§7.5.A vs C).
- [x] الـ trade-offs المَحسومة موَثَّقة + مُمَيَّزة عن الـ open decisions (§4 vs §7.4).
- [x] الـ tripwires موَثَّقة (10+ من الكود + extras في 13).
- [x] الـ gaps المُتَبَقِّية مُعْتَرَف بها (§7.2).
- [x] ترتيب القراءة مُقْتَرَح (§7.3).
- [x] قائمة "ما ليس قراراً" مَكتوبة (§7.4) — كاتب `future/` حر.

### 7.7 البيان الرسمي للإغلاق

`communication/current/` **مَكتمل توصيفاً**.

السلوك المَطلوب الحفاظ عليه = §1 + §2 + §5 (145+ markers) + §7.5 (A + B + C).
الـ trade-offs المَحسومة = §4 (لا تُعاد المُساوَمة).
الـ Acid Test = §6 (شرط قبول لأي تصميم في `future/`).
الأنماط المَطلوب فَكّها = §3 + §7.5.C (لكن السلوك يَنتقل).

> `communication/future/` يُكْتَب بناءً على **هذا الملف** وليس بناءً على `rpc_app.py` الحالي أو الملفات الأخرى مباشرة.
> الـ implementation الحالي = implementation history. هذا الملف = behavioral contract.

**الـ Closure**: عند اعتماد المُسْتَخْدِم لهذا التقرير، يَنفتح المَجال لكتابة `communication/future/`.

# 16 — Weaknesses (Communication)

## 1. الغرض

ما يَجعَل الـ Communication layer الحالية صعبة أو هشّة. توصيف فقط، لا future design.

## 2. الـ Coupling Issues (الأخطر)

### 2.1 rpc_app ← 12 Domain modules (hardcoded)
- `WHITELISTED_MODULES` list في rpc_app.
- `READ_FUNCTIONS` + `WRITE_FUNCTIONS` per module hardcoded.
- Adding new module = code change في rpc_app + api_client + tests.

### 2.2 api_client ← 12 Domain modules (proxy + types)
- 12 modules registered في sys.modules monkey-patch.
- F-038 pre-bound classes import domain types directly.

### 2.3 event_bus ← PyQt6 directly
- imports `QObject`، `QMetaObject`، `Qt`، `Q_ARG`، `pyqtSlot`، `QWidget`.
- F-01 marshaller = Qt-bound.
- لو UI framework يَتَغَيَّر → wholesale rewrite.

### 2.4 server_watchdog ← QTimer
- Qt coupling.
- F-05 fallback creates unparented timer في tests.

### 2.5 scheduler ← rpc_app (R5-4 heartbeat)
- scheduler imports `rpc_app.record_change`.
- Tight coupling.
- Assumes server-mode فقط.

### 2.6 scheduler ← UI tray
- scheduler imports `tray.show_balloon`.
- Direct UI coupling.
- لو UI framework يَتَغَيَّر → scheduler يَنكسر.

### 2.7 rpc_types ← Domain types
- imports `case_service.FileSpec`، `import_writer.WriteResult`، إلخ.
- Communication codec يَستورد domain types.
- Required for class identity (R2-2).

### 2.8 غياب حدود واضحة بين أنواع الاتصال المُخْتَلِفَة
Communication = mix من:
- HTTP RPC (rpc_app + api_client).
- In-process pub/sub (event_bus).
- Cross-process pub/sub (change_listener via /changes long-poll).
- File staging (upload_staging).
- LAN UDP (lan_discovery).
- Pairing URI (invite).
- Scheduler (scheduler — مَلكيته الأساسية ليست Communication).

→ "fat layer" anti-pattern. الشكل التنفيذي للحَل (وحدة abstraction، فَصل طبقات، أو إعادة توزيع الملكية) **مَفتوح للحسم في `future/`**.

## 3. Code Structure Issues

### 3.1 rpc_app.py monolithic
3,639 سطر — أكبر ملف في المشروع. يَخلط 7+ مسؤوليات.

### 3.2 api_client.py monolithic
2,312 سطر. يَخلط transport + retry + staging + proxies + headers.

### 3.3 upload_staging.py monolithic
2,095 سطر. يَخلط atomic ops + heartbeat + pending orphans + probe + classify.

### 3.4 scheduler.py monolithic
1,405 سطر. يَخلط 9 cron jobs + circuit breaker + backup + cleanup + Sentry.

### 3.5 launcher.py moderate
869 سطر. يَخلط PID lock + TLS + spawn + drain + LAN.

### 3.6 Module-level globals across files
- rpc_app: ~15.
- api_client: ~12.
- scheduler: ~20.
- upload_staging: ~10.
- event_bus: 5.
- secret_store: 3.
- launcher: 3.
- lan_discovery: 3.
- change_listener: 5.
- server_watchdog: 3.

~80 globals total. testing requires extensive setup/teardown.

### 3.7 Hidden cross-layer contracts
- F-001 lock ordering documented في docstring.
- F-014 cache invalidation timing.
- F-024 ordering invariant.
- F-022 sole producer.
- F-011 heartbeat-as-mitigation.
- error.md #23 persist-first.
- R3-5 backup write_lock prohibition.
- R5-4 heartbeat scheduler dependency.
- Batch 06 / Snake.md 3.10 epoch UUID protocol.
- F-31 lock snapshot pattern.

documented في code comments. typo doesn't fail at runtime.

### 3.8 Multiple ad-hoc rate-limit buckets (7 separate state machines)
- Per-IP (rpc_app).
- Per-token (rpc_app).
- Idem cache (rpc_app).
- Presence sweep (rpc_app).
- Invite decode (invite).
- Listener reschedule (scheduler).
- LAN discovery probe (lan_discovery).

لو reused = simplify.

### 3.9 Multiple lock instances (~25 locks)
- rpc_app: ~10 locks.
- api_client: 1 lock.
- scheduler: ~5 locks.
- upload_staging: ~5 locks.
- secret_store: 2 locks.
- circuit_breaker: 1 lock.
- event_bus: 1 RLock.
- launcher: indirect via OS.

Lock-ordering analysis required cross-file.

### 3.10 No type-safety on wire
- rpc_types tagged dicts = runtime-checked.
- Schema drift = WARNING (not error).
- لا compile-time validation.

### 3.11 sys.modules monkey-patching
Smart but brittle:
- Import order matters.
- Wizard-bug history shows it's bug-prone.
- Tests + production paths must align.

### 3.12 Function allowlist hardcoded
- READ_FUNCTIONS + WRITE_FUNCTIONS hardcoded in rpc_app.
- Adding function = code change.

### 3.13 Schema awareness في rpc_app
- `change_log` schema embedded في rpc_app SQL.
- `notification_dead_letter` schema = engine-layer concern leaked.

## 4. Configuration Rigidity

### 4.1 Hardcoded thresholds (15+)
- 64 MB body cap، 30 RPS، 1h idem TTL، 5s write-lock، 30 days retention.
- 0.5/1.5/4.5s retry، 60s default timeout، 600s excel.
- 5/300s circuit breaker.
- 2/30/5s watchdog.
- 60s heartbeat (staging).
- 10/0.5s staging promote/grace.
- 100 pending orphans cap.
- 30/60s invite decode rate.
- 5 MB /changes cap.

Some configurable via app_config، most hardcoded.

### 4.2 12-module proxy registration hardcoded
Adding new domain module = code change في api_client + rpc_app + tests.

### 4.3 12-module WHITELISTED_MODULES hardcoded
Same as 4.2 — manual sync required.

### 4.4 RSA-2048 + 10-year cert validity hardcoded (tls_cert)
Not configurable. Cert rotation requires regenerate.

### 4.5 5-minute change_log heartbeat hardcoded (R5-4)
Not configurable. Long-idle workspace = clients see infrequent cursor advance.

### 4.6 30-day change_log retention hardcoded
Not configurable. Clients offline > 30 days require full_resync.

### 4.7 9-job scheduler topology hardcoded
Adding job = code change in scheduler.py + tests.

### 4.8 F-25 deprecation date hardcoded (invite)
`2026-05-01` embedded في invite.py. Operator stuck على old version requires grace extension code change.

### 4.9 Hardcoded SHARED_SECRET (invite)
HMAC key visible في binary.
Acceptable لـ paste-truncation/tampering detection (not confidentiality).

### 4.10 Hardcoded magic strings (lan_discovery)
`TM_DISCOVER_v1`، `TM_DISCOVER_v1_REPLY` embedded.
Versioning = code change.

### 4.11 Windows-only server_setup
- ctypes + ShellExecuteEx.
- Linux/macOS unsupported.

### 4.12 IPv4-only LAN discovery
- IPv6 multicast unsupported.

## 5. Robustness Concerns

### 5.1 Heartbeat as mitigation, not invariant (F-011)
- KNOWN LIMITATION explicit.
- Worst-case = pre-fix behavior.
- Tripwire-protected coupling — invariant غير قابل للاكتشاف بـ static analysis.

### 5.2 Stale-keep-alive heuristic (api_client)
- KNOWN LIMITATION + tripwire.
- لو duplicates appear → DO NOT widen heuristic.

### 5.3 Non-English Windows credential detection (upload_staging)
- KNOWN LIMITATION 2026-04-23.
- Text-matching fallback = English-only.

### 5.4 Programming errors in QThread (upload_staging)
- TypeError, ValueError, AttributeError absorbed.
- Prevents UI hang لكن hides real bugs.

### 5.5 No deduplication on AUDIT_LOG_FAILURE (scheduler + upload_staging)
- Stuck folders re-emit daily.
- Tripwire: 7+ consecutive cycles → revisit.

### 5.6 Tier 3 plaintext fallback (secret_store)
- Security WARNING-only.
- Acceptable لكن degraded posture.

### 5.7 Legacy DPAPI envelope compat (secret_store)
- Pre-F-27 saved tokens still supported.
- Two-attempt decrypt path.
- Deprecation pathway غير مَحسوم.

### 5.8 No multi-server coordination
- Single server PID lock = single-process design.
- HA setup → 2 servers → double notifications. NOT supported.

### 5.9 Schedule-driven cycle (scheduler)
- check_cycle = interval-based.
- لا event-driven.
- Mid-day case insertion → wait until next cycle.

### 5.10 Single notification queue
- لو UI thread stalled → queue grows.
- CR-03 bounded but loses notifications.

### 5.11 R3-5 backup write_lock prohibition = comment-only
- Tripwire، no compile-time guard.

### 5.12 F-22 sole-blessed-producer = comment-only
- DO NOT bypass `_append_change`.
- Code review only.

### 5.13 secret_store F-27 entropy = post-creation only
- Cache-integrity check detects mid-process tampering.
- لا protection لو operator deletes file pre-startup.

### 5.14 LCH-02 thread join WARNING = log only
- Zombie uvicorn threads detected لكن لا forced cleanup.
- Daemon thread killed على process exit.

### 5.15 R5-6 best-effort drain (launcher)
- لا guaranteed full drain على network partitions.

### 5.16 No automated full RPC failure-injection tests
- Pinned tests cover key fixes (F-18، F-24، F-007، CB-01).
- Full failure-injection coverage gap.

### 5.17 F-25 deprecation grace window
- Hardcoded date.
- Operator stuck on old version requires code change.

### 5.18 Unauthenticated discovery (lan_discovery)
- KNOWN LIMITATION.
- Acceptable لكن explicit.
- Pairing = separate invite handshake.

### 5.19 Unknown __type__ warning (rpc_types)
- Tripwire: DO NOT silence.
- لو silenced → protocol drift hidden.

### 5.20 NaN acceptance على incoming (rpc_types)
- KNOWN LIMITATION.
- Sender's responsibility during rolling upgrades.

## 6. Concurrency Issues

### 6.1 Lock chain depth across files
- write_lock → cycle_lock → cache_lock → failure_lock → app_state._lock → database._lock.
- Cross-file invariant (F-001 + F-6).
- documented في rpc_app docstring + cases_db.

### 6.2 Persist lock separate from cv lock (rpc_app)
- 2 locks coordinated.
- F-001 invariant (allocate→persist→append atomic).

### 6.3 Module-level globals coordination (scheduler)
- F-31: snapshot lock locally.
- CLI-18: replace lock on init.
- Subtle coordination required.

### 6.4 7 ad-hoc rate-limit state machines
- Each with own lock + bucket dict + cleanup logic.

### 6.5 SCH-01 single-process midnight reset
- 2 callers (Qt tick + APScheduler cron) compete safely.
- Multi-server HA setup → double-execution NOT supported.

### 6.6 Concurrent _refresh_thresholds_cache (BL ← shared)
- 2 threads call _get_thresholds simultaneously.
- both see drift، both call _refresh.
- لا harm but wasted work.

### 6.7 Heartbeat thread + main thread (upload_staging)
- 2 threads coordinate via Event + lock.
- لو heartbeat fails → silent degradation (mitigation, not invariant).

### 6.8 F-31 lock snapshot pattern
- Required في scheduler.
- Subtle: forget to snapshot → race.

### 6.9 RLock re-entrancy invisible (event_bus)
- `_lock = RLock`.
- Recursive acquire لا يُفَعِّل deadlock detection.

## 7. Validation/Quality

### 7.1 No type-safety on wire format
- rpc_types tagged dicts = runtime-checked.
- لا schema validation (e.g., JSON Schema).

### 7.2 Hidden contracts in code comments
- F-014، F-001، F-024، F-031، error.md #23.
- لا compile-time guards.
- Typo doesn't fail at runtime.

### 7.3 Hardcoded thresholds without justification documents
- 30-day retention، 5-min heartbeat، 5 MB cap = arbitrary values.
- لا centralized justification.

### 7.4 No metrics on Communication health
- /metrics endpoint exists, but limited gauges.
- لا p95/p99 latency tracking.
- لا error rate buckets per endpoint.

### 7.5 Scattered observability
- Multiple log levels (DEBUG، INFO، WARN، ERROR، CRITICAL).
- 5+ logger names.
- لا structured logging (e.g., JSON).

### 7.6 No deadline_status tier for transport
- Different thresholds for different concerns (auth = 5/300s، watchdog = 2/30s).
- لا centralized deadline policy.

## 8. Structural Limitations

### 8.1 Schedule-driven cycle (no event-driven)
- check_cycle = interval-based.
- لو user inserts case mid-day، notification waits until next cycle.

### 8.2 Single notification queue
- لو UI thread stalled، queue grows.
- CR-03 bounded but loses.

### 8.3 Cycle lock contention
- 1 cycle at a time.
- لو cycle takes 10 seconds (slow DB)، midnight reset delayed.

### 8.4 No multi-server coordination
- Single server PID lock.
- HA setup → 2 servers → both run cycle → double notifications. NOT supported.

### 8.5 No event sourcing
- State mutation via direct UPDATE.
- لا audit trail of "case-was-classified-X-on-day-Y".

### 8.6 Long-poll / changes payload size cap = arbitrary
- 5 MB hardcoded.
- لا chunked replay model.

### 8.7 30-day retention hardcoded
- Long client absences require full_resync.

### 8.8 Single notification channel
- لا push notifications (only long-poll + LAN UDP discovery).

### 8.9 Single-process server
- لا horizontal scaling.

### 8.10 Single binary، 3 modes
- Mode-switch hardcoded في main.py.

### 8.11 sys.modules monkey-patching brittleness
- Import order critical.
- Wizard-bug history.

## 9. Documentation Gaps

### 9.1 GOOD.md / external docs referenced
- Some markers reference external docs (e.g., P4_DAY2_DESIGN_NOTE.md, GOOD.md).

### 9.2 R5-4 heartbeat = scheduler-only assumption
- documented في scheduler docstring.
- لا cross-file enforcement.

### 9.3 F-001 _persisted_seq invariant
- documented في rpc_app comments.
- Easy to break on refactor.

### 9.4 F-22 sole producer
- documented في rpc_app comments.
- Code review only.

### 9.5 No automated tests for cycle integrity walkthrough
- Multi-stage cycle.
- Unit tests cover parts.
- Integration tests cover happy path.
- Failure-injection tests mostly missing.

### 9.6 F-31 lock snapshot pattern documented في scheduler comments
- Easy to forget on refactor.

## 10. ملخّص

~50 weakness في 9 فئات. الأكثر إيلاماً:

1. **Communication ← Domain coupling** (boundary violation × 12 modules).
2. **rpc_app + api_client + upload_staging + scheduler monolithic** (testing + maintenance).
3. **Hidden contracts** (F-001، F-014، F-022، F-024، F-031، error.md #23، R3-5، R5-4).
4. **Module-level globals × 80** (testing complexity).
5. **Configuration rigidity** (15+ hardcoded thresholds، 12 module list، 9 jobs).
6. **No type-safety on wire** (tagged dicts، schema drift = WARN).
7. **PyQt6 + QTimer coupling** (event_bus + server_watchdog).
8. **sys.modules monkey-patching** (smart but brittle).
9. **No multi-server / HA support**.
10. **Heartbeat-as-mitigation tripwire** (F-011 — invariant غير enforceable).
11. **7 ad-hoc rate-limit buckets** (could be unified).
12. **scheduler → tray UI direct call** (boundary violation).
13. **scheduler → rpc_app heartbeat coupling** (R5-4 server-mode assumption).
14. **Tier 3 plaintext fallback in secret_store** (security WARNING-only).
15. **Stale-keep-alive heuristic** (KNOWN LIMITATION + tripwire).

الـ trade-off: Communication handled growing complexity via patches، لكن **technical debt واضح**. 

الـ behaviors load-bearing (تقرير 15) تَستحق الحفاظ — الـ implementations تُحَسَّم في `future/`.

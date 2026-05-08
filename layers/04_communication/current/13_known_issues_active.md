# 13 — Known Issues — Active (Communication)

## 1. الغرض

مشاكل حالية مَعروفة في Communication layer. لم تُحلّ بعد. توصيف فقط.

## 2. KNOWN LIMITATIONs / TRIPWIREs / TODOs (من الكود)

### 2.1 `excel_importer.read_file` path bypass (rpc_app)
**KNOWN LIMITATION** (lines 459-468 في rpc_app.py):
- Authenticated RPC could read ANY openpyxl-parseable file على server filesystem.
- Auth required + openpyxl-bounded — limited surface.
**TRIPWIRE**: add path-prefix check restricting reads إلى `{staging_local}/*`.
> Tripwire الحالة: لو user reports "imports work for files outside staging" → close gap.

### 2.2 `upload_staging` heartbeat = mitigation, not invariant
**KNOWN LIMITATION** (lines 1701-1707 في upload_staging.py):
- Heartbeat thread is cleanup-race MITIGATION، NOT correctness invariant.
- لو heartbeat fails، worst-case = pre-fix behavior (1h reaping risk).
**INVARIANT** (documented): any future bypass (alternative streaming uploader، direct shutil.copy script) MUST inherit heartbeat.

### 2.3 Non-English Windows credential detection (upload_staging)
**KNOWN LIMITATION** (lines 436-452):
- Text-matching fallback covers English error strings only.
- non-English Windows (Arabic، Chinese، Spanish) → classification = UNKNOWN.
**TRIPWIRE**: لو reports of UNKNOWN failures from non-English locales → add localized strings or check `winerror` first.

### 2.4 Programming errors in QThread audit (upload_staging)
**KNOWN LIMITATION** (lines 318-342):
- TypeError, ValueError, AttributeError absorbed into UNKNOWN في `probe_share_access_classified`.
- Reason: prevent `QThread.run()` from hanging UI.
**TRIPWIRE**: لو `_TestWorker.run()` audited to add try/except، can re-raise programming errors.

### 2.5 No deduplication on AUDIT_LOG_FAILURE (scheduler + upload_staging)
**KNOWN LIMITATION** (lines 689-709 في scheduler.py + parallel في upload_staging):
- Stuck orphan folders → AUDIT_LOG_FAILURE re-emits daily.
- Reason: transient OS grip expected; permanent dedup re-opens failure-tracking-table question.
**TRIPWIRE**: لو 7+ consecutive daily cycles same folder → add persistent attempt counter or surface في settings UI.

### 2.6 Stale keep-alive fast-path heuristic (api_client)
**KNOWN LIMITATION** (lines 1489-1496):
- Heuristic — not transport guarantee.
- Limited to attempt 0.
**TRIPWIRE FOR FUTURE WORK** (lines 1229-1234): لو duplicates appear after stale-keep-alive retry → DO NOT widen heuristic. Use explicit request IDs instead.

### 2.7 excel_exporter NOT proxied (api_client)
**KNOWN LIMITATION** (lines 2186-2198):
- excel_exporter intentionally NOT installed في sys.modules.
- لو server-side export needed، redesign file ownership flow first.

### 2.8 5 MB /changes payload cap (rpc_app)
**KNOWN LIMITATION** (Batch 06 / Snake.md 3.17):
- 5 MB hard cap على /changes response.
- Catch-up over 5 MB returns partial + `more: true` hint.
- Client must advance + re-poll.

### 2.9 30-day change_log retention (rpc_app)
**KNOWN LIMITATION**:
- Hard-coded retention.
- Clients offline > 30 days → full_resync required.

### 2.10 5-minute heartbeat granularity (R5-4 + scheduler)
**KNOWN LIMITATION**:
- Long-idle servers + low-activity workspace → 5-min cursor advance.
- Acceptable لـ current SLA.

### 2.11 wmic deprecation (server_setup)
**KNOWN LIMITATION**:
- Windows 11 24H2+ removes wmic.
- PowerShell `Get-SmbShare` fallback.
- Locale-dependent text parsing remains fragile.

### 2.12 Discovery is unauthenticated (lan_discovery)
**KNOWN LIMITATION** (security note):
- Anyone on LAN learns server exists + version.
- Bearer token NEVER في discovery channel.
- TLS fingerprint NEVER في discovery channel.
- Pairing = separate handshake via invite.

### 2.13 F-25 HMAC enforcement window (invite)
**KNOWN LIMITATION**:
- Hardcoded enforcement date `2026-05-01`.
- Pre-deprecation: WARN.
- Post-deprecation: reject unsigned invites.
- TRIPWIRE: لو operators stuck على old version post-deprecation → grace period extension required.

### 2.14 Unknown __type__ warning (rpc_types)
**KNOWN LIMITATION + TRIPWIRE** (lines 179-212):
- Decoder logs WARNING + returns raw dict على unknown __type__.
- DO NOT silence the warning بدون updating contract.
- لو "unknown __type__" warnings appear → protocol drift.

### 2.15 NaN acceptance على incoming (rpc_types)
**KNOWN LIMITATION** (line 407):
- `loads()` accepts non-standard `Infinity`/`NaN` from peers.
- Enforcement = sender's responsibility during rolling upgrades.

### 2.16 Tier 3 plaintext fallback (secret_store)
**KNOWN LIMITATION** (lines 553-559):
- لو neither DPAPI nor Fernet available → plaintext + WARNING.
- Acceptable لكن security posture degraded.

### 2.17 Legacy DPAPI envelope compat (secret_store)
**KNOWN LIMITATION** (lines 589-620):
- Pre-F-27 saved tokens (no entropy) supported.
- Two-attempt decrypt (with + without entropy).
- TODO: deprecation path غير مَحسوم.

### 2.18 SCH-01 MIDNIGHT_RESET_REQUESTED single-process
**KNOWN LIMITATION**:
- midnight cron publishes event، main thread يَستجيب.
- Multi-server HA setup → 2 servers → 2 events. NOT supported.

### 2.19 Schedule-driven cycle (scheduler)
**KNOWN LIMITATION**:
- check_cycle = interval-based.
- لا event-driven (e.g., mid-day case insertion → wait until next cycle).

### 2.20 Single notification queue (scheduler + logic)
**KNOWN LIMITATION**:
- Single queue.
- لو UI thread stalled → queue grows.
- CR-03 bounded — لا lose notifications، لكن stall accumulates.

### 2.21 No multi-server coordination
**KNOWN LIMITATION**:
- Single server PID lock = single-process design.
- لو 2 servers (HA setup) → both run cycle → double notifications. NOT supported.

### 2.22 `lan_discovery` rate-limit bucket eviction = ad-hoc
**KNOWN**:
- Idle buckets older than 300s removed (filter-on-iteration).
- لا async cleanup. acceptable لكن memory grows لـ active senders.

### 2.23 watchdog headless test fallback (server_watchdog)
**KNOWN LIMITATION** (F-05):
- F-05 fallback creates unparented QTimer في headless tests.
- Requires explicit `stop()` call.
- لا auto-cleanup.

### 2.24 Multiple ad-hoc rate-limit implementations
**KNOWN**: 7 separate rate-limit state machines:
- Per-IP (rpc_app).
- Per-token (rpc_app).
- Idem cache (rpc_app).
- Presence sweep (rpc_app).
- Invite decode (invite).
- Listener reschedule (scheduler).
- LAN discovery probe (lan_discovery).

### 2.25 secret_store F-27 entropy file integrity = post-creation only
**KNOWN**:
- F-027 cache-integrity check detects mid-process tampering.
- No protection against operator deleting entropy file pre-startup → tokens become undecryptable.
- Recovery = re-pair (operator manual).

### 2.26 R3-5 backup write_lock prohibition = comment-only
**KNOWN**:
- Tripwire (lines 290-297 في scheduler): backup MUST NOT acquire write_lock.
- Enforcement = comment + R3-5 documentation.
- لا compile-time guard.

### 2.27 F-22 sole-blessed entry-producer = comment-only
**KNOWN**:
- Tripwire: DO NOT bypass _append_change.
- Enforcement = comment + code review.
- لا runtime guard (private `_change_log` accessible).

### 2.28 LCH-02 thread join WARNING (launcher)
**KNOWN LIMITATION**:
- لو uvicorn thread doesn't exit cleanly → log warning + proceed.
- daemon thread killed على process exit.
- لا forced cleanup.

### 2.29 Batch 06 / Snake.md 3.16 best-effort drain (launcher)
**KNOWN LIMITATION**:
- R5-6 write_lock drain probe = best-effort.
- May not fully drain على network partitions.

### 2.30 Hardcoded thresholds (15+)
**KNOWN**: thresholds embedded في code:
- 64 MB body cap، 30 RPS، 1h idem TTL، 5s write-lock، 30 days retention.
- 0.5/1.5/4.5s retry، 60s default timeout، 600s excel.
- 5/300s circuit breaker.
- 2/30/5s watchdog.
- 60s heartbeat.
- 10/0.5s staging promote/grace.
- 100 pending orphans cap.
- 30/60s invite decode rate.

Not all configurable.

## 3. مشاكل بنيوية

### 3.1 الحجم
- `rpc_app.py`: 3,639 سطر — largest في project.
- `api_client.py`: 2,312 سطر.
- `upload_staging.py`: 2,095 سطر.
- `scheduler.py`: 1,405 سطر.
Total ~14,609 سطر across 16 files.

### 3.2 غياب حدود واضحة بين أنواع الاتصال المُخْتَلِفَة
Communication = mix من:
- HTTP RPC (rpc_app + api_client).
- In-process pub/sub (event_bus).
- Cross-process pub/sub (change_listener via /changes).
- File staging (upload_staging).
- LAN UDP (lan_discovery).
- Pairing URI (invite).
- Scheduler (scheduler — مَلكيته الأساسية ليست Communication).

> الشكل التنفيذي للحَل مَفتوح في `future/`.

### 3.3 Domain coupling
- rpc_app يَعرف 12 domain modules.
- api_client يَعرف 12 domain modules + types (F-038).
- rpc_types يَعرف domain types.

### 3.4 UI framework coupling
- event_bus directly imports PyQt6.
- server_watchdog uses QTimer.

### 3.5 Module-level globals
~70 globals across files.

### 3.6 Hidden implicit contracts
- F-001 lock ordering documented في docstring.
- F-014 cache invalidation timing.
- F-024 ordering invariant.
- F-022 sole producer.
- F-011 heartbeat-as-mitigation.
- error.md #23 persist-first.
- R3-5 backup write_lock prohibition.
- R5-4 heartbeat scheduler dependency.
- Batch 06 / Snake.md 3.10 epoch UUID.
- F-31 lock snapshot pattern في scheduler.

Documented في code comments فقط.

### 3.7 No type-safety على wire
rpc_types tagged dicts = runtime-checked.
Schema drift = WARNING (not error).

### 3.8 No automated tests for full RPC failure-injection
Pinned tests cover key fixes (F-18، F-24، F-007، CB-01) لكن full failure-injection coverage غير مَوثَّقة.

### 3.9 sys.modules monkey-patching
Smart but brittle. import order matters. Wizard-bug history shows it's bug-prone.

## 4. Tripwires موَثَّقة

من الكود:
- "DO NOT bypass event_bus.publish from server endpoints" (F-01).
- "DO NOT loosen entropy lock" (F-004 invariant).
- "DO NOT silence unknown __type__ warning" (rpc_types).
- "DO NOT acquire write_lock in backup" (R3-5).
- "DO NOT bypass _append_change" (F-022).
- "DO NOT widen stale-keep-alive heuristic" (api_client lines 1229-1234).
- "DO NOT use (host, port) alone for dedup" (lan_discovery F-012).
- "DO NOT fall through to HTTP downgrade" (api_client).
- "DO NOT remove _assert_invariant_locked" (circuit_breaker CB-01).
- "INVARIANT: any future bypass of upload_staging MUST implement heartbeat" (F-011).

## 5. Gaps في التوثيق

- Tests integrity للـ full RPC failure-injection.
- Multi-server HA pathway (currently NOT supported).
- IPv6 LAN discovery (currently IPv4 only).
- Cross-platform server_setup (currently Windows-only).
- Localized error strings للـ classification (upload_staging).
- F-25 invite deprecation extension pathway.

## 6. Documentation gaps في الكود

- F-014 cache invalidation timing وَ TTL window relationship.
- F-001 _persisted_seq vs _change_seq invariant.
- R5-4 heartbeat = scheduler-only assumption.
- F-031 lock snapshot pattern requirement.
- F-22 sole producer enforcement = code review only.

## 7. الخلاصة

30 KNOWN LIMITATION + tripwire + active issue موَثَّقة + 9 مشاكل بنيوية + 10 tripwires.
معظم الـ active issues = config rigidity، missing observability، أو acceptable trade-offs.
الـ structural issues = monolithic + cross-layer coupling — تُعالَج في `future/`.

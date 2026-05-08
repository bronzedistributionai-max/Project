# 16 — Logging and Diagnostics Current Preservation Summary

> **هذا التَقرير = العَقد بين current/ و future/.**
> فلتر قَرار، ليس تَجميع. كل entry مُسَتَنَد إلى قراءة فعلية للكود.

## §0 — Ownership Note

> **بعض الضمانات أدناه لا تنفذها هذه الطبقة وحدها. دور هذه الطبقة في future/ هو احترام هذه الضمانات وعدم تجاوزها، أما ملكية التنفيذ النهائية فتُحسم في future/.**

### §0.1 ضَمانات تَملِكها الطبقة فعلاً (Logging-owned):

من قراءة فعلية لـ utils/logger.py + utils/sentry_setup.py + utils/diagnostic.py + scripts/audit_temporary_diagnostics.py:

1. **setup_logging idempotent + thread-safe** (LOG-INV-01، LOG-INV-02).
2. **Fail-loud startup** (LOG-INV-03 — F-002/F-003).
3. **At-least-one-observable invariant** (LOG-INV-04).
4. **RPC channel propagate=False** (LOG-INV-06 — R2-6).
5. **Rotation resilience** (LOG-INV-10 — Batch 08 / Snake.md 7.17 + LOG-01).
6. **LoggingSetupError NOT OSError** (LOG-INV-11).
7. **Sentry opt-in** (SENT-INV-01).
8. **Multi-layer PII scrub** (SENT-INV-02 — 6 layers).
9. **include_local_variables=False** (SENT-INV-03 — Batch 05 / Snake.md 7.14).
10. **Defensive scrubber wrapper** (SENT-INV-04 — Batch 05 / Snake.md 7.15).
11. **Per-install salt 256-bit** (SENT-INV-05 — F-008 audit).
12. **Skip set_user على salt failure** (SENT-INV-06 — F-008).
13. **capture_exception never crashes** (SENT-INV-07).
14. **Free-text regex bound 256 chars** (SENT-INV-09).
15. **Path redaction longest-first + idempotent + case-insensitive** (DIAG-INV-02).
16. **redact_text public for UI** (DIAG-INV-03 — F-008 2026-04-24).
17. **Recursive walking** (DIAG-INV-06).
18. **Non-string preservation** (DIAG-INV-07).
19. **No business data in payload** (DIAG-INV-05).
20. **Audit script process-level safety** (AUD-INV-01 — F-01 R3).
21. **Audit exit code semantics** (AUD-INV-02).
22. **Audit no escape hatch** (AUD-INV-03).

> **مَلاحظة عن DR drill**: ضَمانات DR drill (read-only on real backup، constant memory copy، WAL/SHM siblings، WAL checkpoint TRUNCATE) موَثَّقَة هنا من زاوية diagnostics/verification، لكن مَلكيَّتها النِهائية قَد تَكون **Lifecycle / Operations / Diagnostics**، وتُحسَم في future/. تَفصيلها الكامل في §0.3 + `06_dr_drill_script.md`.

### §0.2 ضَمانات cross-layer تَمُرّ عبر Logging لكنها ليست مَملوكَة بالكامل:

من قراءة فعلية:

| Guarantee | Logging Role | Primary Owner |
|-----------|--------------|---------------|
| Atomic init_error read (F-044 / correct.md #11) | يَستَهلِك في /health, /rpc | **Communication** (rpc_app.py) |
| Metrics lock-pair snapshot (SRV-04) | يُعَرِّض metrics surface | **Communication** (rpc_app.py) |
| /health auth (F-010) | observability surface | **Communication** |
| Version negotiation (F-11) | exposed via /health | **Communication** |
| Init error visibility (R6-13) | exposed via /health, /rpc | **Database / Communication** |
| atexit safety net (MAIN-13) | logger writes "exited" log | **Lifecycle** |
| Signal-bridge timer (F-018) | signal delivery | **Lifecycle** |
| ContextVars belt-and-suspenders (R2-9) | history_db audit forensics | **Communication** sets، **Database** stores |
| history_log.ip_address (R4-8) | audit forensics | **Database** |
| Audit log alert atomic latch (BUG-06 / F-15) | AUDIT_LOG_FAILURE event | **Database** (history_db.py) |
| Cleanup skip alert (F-07 follow-up) | DB_HEALTH_DEGRADED event | **Database** |
| Reset _alert_shown على success (H-06) | recovery signal | **Database** |
| F-13 monotonic_ts invariant | dedup window | **Communication** |
| F-001 _persisted_seq invariant | change_seq consistency | **Communication** (follow-up to SRV-04) |
| DIAG-HTTPS tracer (mirrored) | observability | **غير-مَحسوم** (Lifecycle / Communication / Logging) |

### §0.3 مَلكية غير-مَحسومة:

1. **/diagnostic + /metrics + /health endpoints**:
   - حالياً في rpc_app.py (Communication file).
   - structured payload + observability concerns = Logging-flavored.
   - يُحسَم في future/ planning.

2. **history_db audit data**:
   - Storage = Database.
   - Purpose (forensics + observability) = Logging-flavored.
   - Alert mechanism (AUDIT_LOG_FAILURE + DB_HEALTH_DEGRADED) = Logging-flavored.
   - يُحسَم في future/ planning.

3. **DIAG-HTTPS tracer**:
   - main.py (process-wide) + api_client.py (client-side) — duplicate.
   - يُحسَم بَعد rogue caller identified.

4. **scripts/dr_drill.py**:
   - DR concern = Lifecycle / Operations.
   - Diagnostics / verification flavor (5 smoke tests + WAL/SHM + checkpoint).
   - Logging via logging.basicConfig (يَتَجاوَز utils.logger — intentional standalone).
   - DR drill guarantees (DRD-INV-01..05) موَثَّقَة في current من زاوية diagnostics/verification، لكن مَلكيَّتها النِهائية قَد تَكون **Lifecycle / Operations / Diagnostics**، وتُحسَم في future/.

### §0.4 قاعدة Single-Owner

> **أي invariant مُشتَرَك بين Logging & Diagnostics وطبقة أخرى يَجِب أن يَكون له مالِك واحد مَحسوم في future/.**
>
> **الـ shared ownership في current هو تَوصيف للواقع الحالي، وليس design pattern مَطلوب نَقله.**

تَطبيقياً:
- كل entry في §0.2 (cross-layer guarantees) — مالِك واحد يُحسَم في future/.
- كل entry في §0.3 (ownership غير-مَحسومة) — مالِك واحد يُحسَم في future/.
- ضَمانات DR drill — مالِك واحد يُحسَم في future/.
- DIAG-HTTPS mirror — مالِك واحد يُحسَم بَعد cleanup.
- /diagnostic + /metrics + /health — مالِك واحد يُحسَم في future/.
- history_db audit storage vs observability — مالِك واحد يُحسَم في future/.

في current/ هذه الـ shared ownership = **توصيف**، ليس **توصيَة**. لو future/ نَسَخَ shared ownership كَنَمط معماري، يُكَرِّر نَفس boundary violations الموَصوفَة في `11_boundary_violations.md`.

## §1 — ما لا يَجوز أن يَضيع (Critical Invariants)

من قراءة فعلية، أَهم 20 invariant:

### §1.1 Logger Invariants (12)
1. setup_logging idempotent (LOG-INV-01 — MAIN-12 sentinel).
2. setup_logging thread-safe (LOG-INV-02 — Batch 08 / Snake.md 7.18).
3. Fail-loud startup (LOG-INV-03 — F-002/F-003).
4. At-least-one-observable invariant (LOG-INV-04).
5. Sentinel latched at END (LOG-INV-05).
6. RPC channel propagate=False (LOG-INV-06).
7. UTF-8 encoding (LOG-INV-07).
8. PIL silenced (LOG-INV-08).
9. Side-effect-free import (LOG-INV-09 — F-008).
10. Rotation resilience (LOG-INV-10 — Batch 08 / Snake.md 7.17 + LOG-01).
11. LoggingSetupError NOT OSError (LOG-INV-11).
12. propagate=False rpc logger pinned by test.

### §1.2 Sentry Invariants (10)
1. Opt-in (SENT-INV-01).
2. Multi-layer PII scrub (SENT-INV-02).
3. include_local_variables=False (SENT-INV-03).
4. Defensive scrubber wrapper (SENT-INV-04).
5. Per-install salt 256-bit (SENT-INV-05).
6. Skip set_user على salt failure (SENT-INV-06).
7. capture_exception never crashes (SENT-INV-07).
8. KeyboardInterrupt re-raised (SENT-INV-08).
9. Free-text regex bound 256 chars (SENT-INV-09).
10. KNOWN LIMITATION inline tripwire (SENT-INV-10).

### §1.3 Diagnostic Invariants (8)
1. Transport-agnostic payload (DIAG-INV-01).
2. Path redaction longest-first + case-insensitive + idempotent (DIAG-INV-02).
3. redact_text exposed for UI (DIAG-INV-03).
4. Best-effort enrichment (DIAG-INV-04).
5. No business data في payload (DIAG-INV-05).
6. Recursive walking (DIAG-INV-06).
7. Non-string preserved (DIAG-INV-07).
8. Idempotent redact (DIAG-INV-08).

### §1.4 Metrics + Health Invariants (8)
1. Lock-pair atomic snapshot (METR-INV-01 — SRV-04).
2. No new counters (METR-INV-02).
3. Best-effort enrichment (METR-INV-03).
4. OpenMetrics-compatible (METR-INV-04).
5. Auth-gated (METR-INV-05 + HEALTH-INV-03 — F-010).
6. Atomic init_error read (HEALTH-INV-01 — F-044).
7. Init error propagated to /rpc (HEALTH-INV-02 — R6-13).
8. Init error propagation atomic.

### §1.5 Excepthook Invariants (3)
1. Two-stage excepthook (HOOK-INV-01).
2. KeyboardInterrupt preservation (HOOK-INV-02).
3. Sentry forward never crashes app (HOOK-INV-03).

### §1.6 Audit Script + DR Drill Invariants (9)
1. Process-level safety net (AUD-INV-01).
2. Exit code semantics 0/1 (AUD-INV-02).
3. No escape hatch (AUD-INV-03).
4. main.py NOT exempt (AUD-INV-04).
5. DR drill read-only (DRD-INV-01).
6. DR drill constant memory copy (DRD-INV-02).
7. WAL/SHM siblings copied (DRD-INV-03).
8. WAL checkpoint TRUNCATE (DRD-INV-04).
9. Distinct DR drill exit codes (DRD-INV-05).

## §2 — ما يَجِب الحِفاظ عليه كـ سُلوك لا كـ تَنفيذ

### §2.1 الضمان المَطلوب vs طريقة التَنفيذ الحالية

| الضمان السلوكي | التَنفيذ الحالي | حُكم future |
|----------------|------------------|--------------|
| **Logger initialized once thread-safely** | Module-level `_logger_initialized` + `_setup_lock` | الضمان مَطلوب، الشكل التنفيذي مفتوح (class أم module global؟). |
| **Fail-loud startup** | `LoggingSetupError(RuntimeError)` + native MessageBoxW | الضمان مَطلوب. شَكل الخطأ + UI fallback مفتوح. |
| **RPC traffic separation** | `'rpc'` named logger + propagate=False + 50MB×10 backups | الضمان مَطلوب. اسم الـ logger + size policy + transport (file vs structured stream) مفتوح. |
| **Rotation resilience** | `_RetryRotatingFileHandler` Windows-specific subclass | الضمان مَطلوب. الـ Windows-specific subclass مَرَشَّح للحَسم. |
| **PII multi-layer scrub** | 6 layers في `_scrub_event_core` + frozenset _SENSITIVE_KEYS | الضمان مَطلوب. شَكل الـ scrub layers (declarative schema vs imperative) مفتوح. |
| **Per-install salt** | `secrets.token_hex(32)` في local_settings.json | الضمان مَطلوب. مَكان التَخزين + algorithm مفتوح. |
| **Sentry forward never crashes** | try/except حول كل sentry_sdk call | الضمان مَطلوب. abstraction مفتوح. |
| **Path redaction** | `_redact_value` recursive + case-insensitive splice loop | الضمان مَطلوب. implementation (regex، splice، library) مفتوح. |
| **redact_text exposed for UI** | public function في utils/diagnostic.py | الضمان مَطلوب. shape + location مفتوح. |
| **Diagnostic payload structure** | dict مع 13 fields | الضمان مَطلوب (no business data، structured fields). exact schema قَد يَتَطَوَّر. |
| **Metrics atomic snapshot** | `_persist_lock + _changes_lock` lock-pair | الضمان مَطلوب. الـ lock pair = current implementation، الشكل التنفيذي مفتوح. |
| **Init error visibility** | _init_error global + _init_error_lock | الضمان مَطلوب. shape مفتوح (state machine vs flag). |
| **Excepthook chain** | 2 hooks chained via `_previous_excepthook` / `_original_excepthook` | الضمان مَطلوب (early + late capture). chain mechanism مفتوح. |
| **DR drill read-only** | scratch copy + open scratch | الضمان مَطلوب. specific implementation مفتوح. |
| **Audit safety net** | substring + regex script + CI exit code | الضمان مَطلوب (process-level audit). tool shape مفتوح (script vs linter plugin). |
| **Sentry init opt-in** | DSN + flag في app_config | الضمان مَطلوب. config schema مفتوح. |
| **Audit log alert** | history_db emit AUDIT_LOG_FAILURE event | الضمان مَطلوب. ownership of emitter مفتوح. |

### §2.2 صياغة عامَّة:

> "هذه ليست أوامر بنسخ تنفيذ current/. الضمان السلوكي أَهَمّ من شَكل التَنفيذ. يَجوز تَغيير طريقة التَنفيذ في future/، لكن لا يَجوز حَذف الضمان دون بَديل واضح ومُوَثَّق."

## §3 — Anti-patterns التي لا يَجِب نقلها

من قراءة فعلية:

### §3.1 Module-level globals as authoritative state
**Source**: `_logger_initialized`، `_enabled`، `_release`، `_SENTRY_INIT_LAST_OUTCOME`.

**المبدأ المَطلوب**: state ownership خارج module-level. **الشكل التَنفيذي مفتوح** (class، DI، AppContext).

### §3.2 main.py monolithic مع Logging-flavored code
**Source**: main.py 3,015 سطر يَحوي excepthook + Sentry init + DIAG-HTTPS + SHOW-SPY + LoggingSetupError handler.

**المبدأ المَطلوب**: separation بين Lifecycle orchestration وLogging-flavored code. **مَرَشَّح للحَسم في future/**.

### §3.3 Diagnostic surfaces في Communication file
**Source**: `_build_diagnostic_payload`، `_build_metrics_text`، `/health`، `/diagnostic`، `/metrics` كُلّها في rpc_app.py.

**المبدأ المَطلوب**: observability concerns تَنفَصِل عن transport. **مَرَشَّح للحَسم في future/**.

### §3.4 Audit log alert mechanism في Database file
**Source**: history_db.py emits AUDIT_LOG_FAILURE + DB_HEALTH_DEGRADED.

**المبدأ المَطلوب**: audit storage vs audit observability — يُمكِن split. **مَرَشَّح للحَسم في future/**.

### §3.5 DIAG-HTTPS mirrored
**Source**: main.py + api_client.py — 2 separate installs.

**المبدأ المَطلوب**: shared abstraction. **الشكل التَنفيذي مفتوح**.

### §3.6 Direct path imports من UI/server
**Source**: `from utils.logger import LOG_PATH` في settings_window + rpc_app.

**المبدأ المَطلوب**: paths exposed via abstraction. **مَرَشَّح للحَسم في future/**.

### §3.7 utils → server/modules direct imports
**Source**: utils/diagnostic.py imports server.rpc_app + modules.api_client.

**المبدأ المَطلوب**: facade دون reverse layering. **الشكل التَنفيذي مفتوح**.

### §3.8 env-driven flags
**Source**: `RPC_LOG_LEVEL`، `TRADEM_SHOW_SPY`، `TRADEM_SENTRY_SALT`، `TRADEM_ENV`.

**المبدأ المَطلوب**: configuration single-source-of-truth. **الشكل التَنفيذي مفتوح** (env yes/no، config file، admin endpoint).

### §3.9 Manual `globals()['_logger_initialized'] = True`
**Source**: utils/logger.py:393.

**المبدأ المَطلوب**: state mutation idiomatic. [يحتاج تحقق إذا redundant مع line 391].

### §3.10 dr_drill يَستَخدِم logging.basicConfig
**Source**: scripts/dr_drill.py:44-47.

**المبدأ المَطلوب**: لو "central logging" desired، unified. لو standalone justified، document. **يُحسَم في future/**.

### §3.11 9 manual lock acquisitions في metrics builder
**Source**: rpc_app.py:1424-1552.

**المبدأ المَطلوب**: metrics surface less abstraction-leaking. **الشكل التَنفيذي مفتوح**.

### §3.12 Marker naming chaos
**Source**: F-NN, R-NN, MAIN-NN, LOG-NN, SRV-NN, BUG-NN, H-NN, Batch NN, Patch N #M, Issue NNN, error.md #N, correct.md #N, Snake.md X.Y.

**المبدأ المَطلوب**: convention unified. **مَرَشَّح للحَسم في future/**.

### §3.13 Duplicate report assembly
**Source**: rpc_app `_build_diagnostic_payload` + settings_window `_on_diagnostic_report`.

**المبدأ المَطلوب**: single source of truth. **مَرَشَّح للحَسم في future/**.

## §4 — Trade-offs الحالية

من قراءة فعلية، اخْتيارات pragmatic في current. **هذه ليست قَرارات future مسبقة**.

### §4.1 In-process Sentry SDK vs out-of-process daemon
**اختيار current**: in-process (sentry-sdk Python library).
**Pros**: simple، no extra service.
**Cons**: SDK partial-state KNOWN LIMITATION، capture_exception coupled to process state.
**في future**: مفتوح.

### §4.2 Manual ordering boot vs declarative DAG
**اختيار current**: manual في main.py boot.
**Pros**: explicit.
**Cons**: easy to break.
**في future**: مفتوح.

### §4.3 Atomic init_error global vs structured state machine
**اختيار current**: bool + lock (F-044).
**Pros**: simple، fast.
**Cons**: لو future requires multiple subsystem readiness، insufficient.
**في future**: مفتوح.

### §4.4 In-process diagnostic + HTTP transport selection
**اختيار current**: utils.diagnostic.fetch() facade (R7-5).
**Pros**: UI لا يَعرِف الـ transport.
**Cons**: utils → server/modules imports (boundary cross).
**في future**: مفتوح.

### §4.5 OpenMetrics text format hand-rolled
**اختيار current**: manual `# HELP / # TYPE` لines.
**Pros**: لا library dependency.
**Cons**: لو schema يَكبَر، error-prone.
**في future**: مفتوح.

### §4.6 Path redaction longest-first + case-insensitive + manual splice
**اختيار current**: manual splice loop بَدَلاً من re.sub.
**Pros**: tokens لا تَحتاج regex escape، idempotent.
**Cons**: O(n × prefixes × occurrences) — slow على large strings مع many env vars.
**في future**: مفتوح.

### §4.7 Single-call Sentry init pattern
**اختيار current**: 1 call في main() (line 2473) [قُرئ جزئياً].
**Pros**: simple flow.
**Cons**: deferred state requires retry mechanism لو wizard adds DSN later.
**في future**: مفتوح.

### §4.8 5 retries × 100ms × 10s cooldown × 3× emergency multiplier
**اختيار current**: tuned للـ Windows AV/Notepad/Search lock typical clear times.
**Pros**: measured against production observation.
**Cons**: hardcoded constants.
**في future**: مفتوح (configurable أم adaptive).

### §4.9 256-char regex bound في scrubber
**اختيار current**: bound يَمنَع catastrophic regex.
**Pros**: defensive.
**Cons**: longer adversarial input قد يَهرُب.
**في future**: مفتوح.

### §4.10 dr_drill standalone (logging.basicConfig)
**اختيار current**: bypass utils.logger للـ scheduler standalone.
**Pros**: simpler scheduling، لا need full app boot.
**Cons**: inconsistent مع central logging.
**في future**: مفتوح.

## §5 — Bugs تاريخية يَجِب تَذَكُّرها

من قراءة فعلية، bugs أَكثر خَطَراً (لو نُسيَت قد تَرجِع):

### §5.1 F-002/F-003 unification — silent process death
لو future logger يَفشَل في startup بدون LoggingSetupError + native MessageBox + fail loud → silent process death في frozen console=False يَعود.

### §5.2 F-008 — Sentry public-literal salt
لو future يُعيد public-literal default للـ user salt → dictionary recovery vulnerability.

### §5.3 F-008 — Diagnostic redaction bypass via UI manual reports
لو future يُعيد manual report assembly في UI بدون redact_text → Windows username يَتَسَرَّب.

### §5.4 MAIN-12 — Third-party basicConfig() silences our handlers
لو future يُعيد `if root_logger.handlers: return` check → external library يُسَكِّت our handlers.

### §5.5 LOG-01 — 60s cooldown → minutes of growth
لو future يُعيد 60s cooldown، AV brief lock يُسَكِّت rotation لـ minute بَعد brief lock.

### §5.6 Batch 08 / Snake.md 7.17 — Silent rotation halt
لو future لا يُتيح retry، Windows file lock يَمنَع rotation forever — log grows past maxBytes.

### §5.7 Batch 08 / Snake.md 7.18 — Concurrent setup duplicates handlers
لو future يَتجاهَل setup_lock، concurrent threads يُكَرِّروا handlers → every log line written twice.

### §5.8 Batch 05 / Snake.md 7.14 — frame locals leak
لو future لا يَستَخدِم `include_local_variables=False`، crash sites مع `row` dict يُرسلون full case data إلى Sentry.

### §5.9 Batch 05 / Snake.md 7.15 — Scrubber crash drops events
لو future لا يُستَخدِم defensive wrapper، scrubber bug يُسَبِّب فِقدان events بَدَلاً من minimal placeholder.

### §5.10 MAIN-13 (Sentry) — threads frames leak
لو future لا يَفحَص event['threads'] frames، legacy SDK thread dumps قد تَتَسَرَّب.

### §5.11 SRV-04 — Inconsistent metrics scrape
لو future يَقرأ change_seq + log_size بدون lock-pair، scraper يَرى seq > log_size → false alarms.

### §5.12 F-044 — /health status + reason inconsistent
لو future لا يَستَخدِم atomic init_error read، scraper يَرى status='ok' مع reason set OR vice versa.

### §5.13 Batch 08 / Snake.md 7.12 — DR drill على pre-WAL snapshot
لو future لا يَنسَخ -wal + -shm siblings، integrity check يَكذِب OK على corrupted dataset.

### §5.14 Batch 08 / Snake.md 7.13 — DR drill OOM
لو future يُعيد read_bytes/write_bytes، 2GB backup يَحتاج RAM ضِعفها.

### §5.15 BUG-06 / F-15 — Duplicate AUDIT_LOG_FAILURE alerts
لو future لا يَستَخدِم atomic latch، 2 concurrent failures يُسَبِّبان duplicate alerts.

### §5.16 H-06 — Alert flag silent swallow
لو future لا يُعيد reset _alert_shown على success، future failure بَعد recovery silently swallowed.

### §5.17 F-07 follow-up — Silent cleanup leak
لو future لا يَحسِب cleanup skip streak، long-held writer يَمنَع cleanup يوماً بَعد يوم بدون signal.

### §5.18 F-01 R3 — SHOW-SPY-style production noise
لو future لا يَفرِض env-gating + DEBUG-level + audit script، diagnostic markers تَتَسَرَّب إلى production.

## §6 — Acid Test لـ future

أسئلة تَحَقُّق لاختبار أي future design:

1. هل يُحافِظ على fail-loud startup invariant (LOG-INV-03)؟
2. هل يُحافِظ على at-least-one-observable invariant (LOG-INV-04)؟
3. هل يُحافِظ على RPC channel propagate=False (LOG-INV-06)؟
4. هل يُحافِظ على multi-layer PII scrub (SENT-INV-02) + include_local_variables=False (SENT-INV-03)؟
5. هل يُحافِظ على per-install salt 256-bit + skip set_user على failure (SENT-INV-05 + SENT-INV-06)؟
6. هل يُحافِظ على defensive scrubber wrapper (SENT-INV-04)؟
7. هل يُحافِظ على path redaction longest-first + idempotent + case-insensitive (DIAG-INV-02)؟
8. هل يُحافِظ على redact_text public لـ UI (DIAG-INV-03)؟
9. هل يُحافِظ على atomic init_error read (HEALTH-INV-01)؟
10. هل يُحافِظ على lock-pair atomic snapshot في metrics (METR-INV-01)؟
11. هل يُحافِظ على two-stage excepthook (HOOK-INV-01) + KeyboardInterrupt preservation (HOOK-INV-02)؟
12. هل يُحافِظ على Sentry forward never crashes app (HOOK-INV-03)؟
13. هل يُحافِظ على audit script process-level safety (AUD-INV-01)؟
14. هل يُحافِظ على DR drill read-only + WAL/SHM + checkpoint (DRD-INV-01 + DRD-INV-03 + DRD-INV-04)؟
15. هل يُحَلّ ownership نِهائية لـ /diagnostic + /metrics + /health؟
16. هل يُحَلّ ownership نِهائية لـ history_db audit؟
17. هل يَحذِف DIAG-HTTPS mirror (بَعد rogue caller identified)؟
18. هل يُحَلّ module-level globals (_logger_initialized، _enabled، _release، _SENTRY_INIT_LAST_OUTCOME)؟
19. هل يَعتَرِف بـ KNOWN LIMITATION (Sentry partial-state) ويُحَلّها أم يُبقِيها مَع tripwire؟
20. هل لا يُكَرِّر diagnostic report assembly (rpc_app + settings_window)؟
21. هل لا يَستورِد paths مُباشَرَة من UI (`from utils.logger import LOG_PATH`)؟
22. هل لا يَنسَخ env-driven flags (RPC_LOG_LEVEL، TRADEM_SHOW_SPY، TRADEM_SENTRY_SALT، TRADEM_ENV)؟
23. هل لا يَبني `_build_diagnostic_payload` في Communication file؟
24. هل لا يَكشِف database internals (`_db._db_path`) في metrics؟
25. هل audit trail (history_db) ownership boundaries واضحة؟
26. هل ownership map cross-layer concerns مَوَثَّق رَسمياً؟

## §7 — Closure Note

### §7.1 ما وُثِّق بثقة عالية

من قراءة فعلية للكود:

- **utils/logger.py** (441 سطر، قُرئ كاملاً) — كل invariants، edge cases، tests pinning.
- **utils/sentry_setup.py** (344 سطر، قُرئ كاملاً) — كل scrub layers، salt resolution، init flow.
- **utils/diagnostic.py** (141 سطر، قُرئ كاملاً) — facade + redaction map + redact_text.
- **scripts/audit_temporary_diagnostics.py** (272 سطر، قُرئ كاملاً) — 3 patterns + non-prod logic + multi-line lookahead.
- **scripts/dr_drill.py** (280 سطر، قُرئ كاملاً) — 5 smoke tests + WAL/SHM + checkpoint + stream copy.
- **server/rpc_app.py logging slices**:
  - Lines 50-60 (rpc_logger init).
  - Lines 57-58, 223-238 (init_error state + F-044).
  - Lines 1351-1420 (_build_diagnostic_payload + /diagnostic).
  - Lines 1424-1570 (_build_metrics_text + /metrics).
  - Lines 1574-1592 (/health).
  - Lines 1626-1635 (/rpc init_err propagation R6-13).
  - Lines 2680-2706 (F-13 invariant warning).
  - Lines 2778-2800 (F-001 current_change_seq).
- **main.py logging slices**:
  - Lines 547-568 (module-level _global_exception_handler).
  - Lines 2250-2322 (_maybe_initialize_sentry + _log_sentry_init_outcome).
  - Lines 2365-2400 (LoggingSetupError fatal handler).
  - Lines 2403-2430 (DIAG-HTTPS install).
  - Lines 2473-2474 (Sentry init call).
  - Lines 2570-2594 (SHOW-SPY install).
  - Lines 2973-2991 (main-level _global_excepthook).
- **modules/scheduler.py:_capture_scheduler_exception** (lines 86-103).
- **modules/history_db.py audit alert mechanism** (lines 1-235, 580-770).
- **ui/settings_window.py diagnostic** (lines 369-436, 840-984).
- **modules/api_client.py DIAG-HTTPS + get_diagnostic** (lines 348, 351-401, 834-844).
- **Tests**: test_logger_rpc_handler.py (224 سطر، قُرئ كاملاً)، test_sentry_setup.py (89 سطر، قُرئ كاملاً)، test_F008_sentry_salt_per_install.py (177 سطر، قُرئ كاملاً)، test_F008_diagnostic_redaction.py (188 سطر، قُرئ كاملاً)، test_history_ip_logging.py (63 سطر، قُرئ كاملاً).

### §7.2 ما ما زال غير مَحسوم

**ما لم يُقرأ**:
- `server/launcher.py` (R6-13 set_init_error caller، LCH-03 release failure WARNING).
- `modules/database.py` (logger usage).
- `modules/cases_db.py` + others (10 modules per grep count).
- `modules/api_client.py` كاملاً (DIAG-HTTPS install + get_diagnostic verified، rest غير-مَقروء).
- `ui/redesign/*` files (UI consumers).
- `tests/test_main_role_branching.py` (sentry init outcome) [قُرئ جزئياً].
- `tests/test_batch05_server_security.py` (broader scrub).
- `scripts/install_dr_drill_task.ps1` (DR drill scheduling).
- `scripts/diagnose_*.py` (6 ملف dev tools).
- main.py 3,015 سطر بالكامل (only slices read).
- rpc_app.py 3,639 سطر بالكامل (only logging-relevant slices).
- modules/scheduler.py بالكامل (only `_capture_scheduler_exception` slice + 2 callers).

**ما قُرئ جزئياً**:
- `_SENTRY_INIT_LAST_OUTCOME` initial value [يحتاج تحقق — لم أَرَ initial assignment، قد يَكون 'unknown'].
- Sentry init second call existence (هل يوجد call ثاني داخل `_handle_first_run`؟) [يحتاج تحقق].
- `main.py:551-2500` (only specific lines read).
- modules/scheduler.py beyond logging slices.
- ui/settings_window.py beyond `_build_log_info` + `_on_diagnostic_report`.
- launcher.py LCH-03 implementation.
- api_client.py overall structure.

**ما يَحتاج tests**:
- Integration tests لـ /diagnostic، /metrics، /health surfaces.
- DR drill integration tests.
- Audit script integration tests.
- Sentry partial-state failed→initialized verification tests.
- Multi-line audit script detection tests.
- Excepthook chain order tests.

**ما يَحتاج تحقق يدوي**:
- Tray subscribers لـ AUDIT_LOG_FAILURE + DB_HEALTH_DEGRADED events.
- Client mode rpc.log behavior (هل يَكتُب في client mode أصلاً؟).
- Sentry second init call existence.
- `globals()['_logger_initialized'] = True` redundancy.
- urllib3 rglob symlink follow behavior.

**ما يَحتاج قَرار future**:
- Ownership نِهائية لـ /diagnostic، /metrics، /health.
- Ownership نِهائية لـ history_db audit (storage vs observability).
- DIAG-HTTPS mirror cleanup.
- KNOWN LIMITATION (Sentry partial-state) resolution scope.
- Module-level globals approach.
- DR drill: utils.logger أم basicConfig.
- main.py refactor scope.

### §7.3 ترتيب قراءة التَقارير عند الانتقال إلى future/

1. **هذا التَقرير** (16) — Preservation Summary + Closure Note.
2. **15_weaknesses.md** — current state hardships.
3. **14_strengths.md** — load-bearing behaviors.
4. **11_boundary_violations.md** — boundary issues.
5. **10_invariants_and_contracts.md** — invariants + contracts.
6. **13_known_issues_fixed.md** — historical markers.
7. **12_known_issues_active.md** — active issues + tripwires.
8. **01_overview.md** — overview.
9. **02_logger.md** — logger details.
10. **03_sentry_setup.md** — Sentry details.
11. **04_diagnostic.md** — diagnostic + redaction.
12. **07_diagnostic_metrics_health_endpoints.md** — touched-by Communication.
13. **08_excepthook_and_sentry_init.md** — touched-by Lifecycle.
14. **09_consumers.md** — inverse map.
15. **05_audit_temporary_diagnostics_script.md** — audit gate.
16. **06_dr_drill_script.md** — DR drill.
17. **00_index.md** — file index + ownership.

### §7.4 ما لا يَجوز اعتباره قَرار future/

current/ لا يَحسِم:

- التَقنية المُستَقبَلية (Sentry نَفسه أم بَديل؟).
- pattern المعماري (logger factory، DI container، AppContext).
- طريقة الاتصال (HTTP REST، gRPC، structured streams).
- طريقة التَخزين (file-based logs، structured streams، database).
- شَكل العقود (REST، WebSocket، event-stream).
- هل تَكون خِدمَة مُستَقِلَّة أو module داخلي.
- هل نَستَخدِم نَفس المَكتبات (sentry-sdk، fastapi، uvicorn).
- هل نَحتَفِظ بنَفس الملفات (utils/logger.py، utils/sentry_setup.py، utils/diagnostic.py).
- هل نَحتَفِظ بنَفس global state (_logger_initialized، _enabled).
- هل نَحتَفِظ بنَفس workaround (DIAG-HTTPS، SHOW-SPY).
- هل cross-platform support يُدعَم (لو Windows-only يَبقى).
- هل service mode يُضاف (Windows service installation).

### §7.5 الضمانات التي يَجِب نَقلها أو استِبدالها بضَمان مُكافِئ

> **هذه ليست أوامر بنَسخ تَنفيذ current/، بل ضَمانات سُلوكية يَجِب الحِفاظ عليها. يَجوز تَغيير طريقة التَنفيذ في future/، لكن لا يَجوز حَذف الضَمان دون بَديل واضح ومُوَثَّق.**

من قراءة فعلية:

1. **Application logging Idempotent + thread-safe + fail-loud + at-least-one-observable** (LOG-INV-01 — LOG-INV-11).
2. **RPC channel separation** مع threadName + propagate=False (R2-6 + R6-14).
3. **Rotation resilience** Windows file lock (Batch 08 / Snake.md 7.17 + LOG-01).
4. **Sentry opt-in + multi-layer PII scrub + per-install salt + skip-on-failure + defensive wrapper + capture never crashes app + KeyboardInterrupt preserve** (SENT-INV-01 — SENT-INV-10).
5. **Path redaction longest-first + case-insensitive + idempotent + recursive + non-string preserved** (DIAG-INV-02 — DIAG-INV-08).
6. **redact_text exposed for UI** (DIAG-INV-03).
7. **Diagnostic transport-agnostic + best-effort enrichment + no business data** (DIAG-INV-01، DIAG-INV-04، DIAG-INV-05).
8. **Metrics atomic snapshot (lock-pair) + best-effort + auth-gated + OpenMetrics-compatible + no new counters** (METR-INV-01 — METR-INV-05).
9. **Health atomic init_error read + propagated to /rpc + auth-gated** (HEALTH-INV-01 — HEALTH-INV-03).
10. **Two-stage excepthook + KeyboardInterrupt preserved + Sentry forward never crashes app** (HOOK-INV-01 — HOOK-INV-03).
11. **Audit script process-level safety + exit code semantics + no escape hatch + main.py NOT exempt** (AUD-INV-01 — AUD-INV-04).
12. **DR drill read-only on real backup + constant memory copy + WAL/SHM siblings + WAL checkpoint TRUNCATE + distinct exit codes** (DRD-INV-01 — DRD-INV-05).

### §7.6 معايير الجاهزية للانتقال إلى future/

Checklist:

- [x] هل قُرئت Preservation Summary (هذا التَقرير)؟
- [x] هل فُهِم ما لا يَجوز اعتباره pre-decided؟
- [x] هل فُهِمت الضَمانات التي يَجِب الحِفاظ عليها؟
- [x] هل gaps مَعروفَة ومَقبولة لنطاق future الحالي؟
- [x] هل anti-patterns واضحة حَتى لا تُنسَخ؟
- [x] هل ownership boundaries واضحة (مع note عن "غير-مَحسوم")؟

**الحُكم**: current/ مُغلَق مَبدئيًا. **بَعض ownership boundaries (cross-layer concerns) غير-مَحسومة، لكنها مُوَثَّقَة صَراحَة كـ غير-مَحسومة، وليس كـ غامِضَة.**

### §7.7 الخاتمة الرَسمية

> **current/ هو تَوصيف للواقع، وليس وَصفَة للمُستَقبَل. future/ يَنطَلِق من هذا التَوصيف، لكنه لا يَلتَزِم به إلا في حُدود الضَمانات السُلوكية التي يَجِب الحِفاظ عليها أو استِبدالها بضَمان مُكافِئ.**

---

**هذا التَقرير = الـ Closure Note للـ Logging and Diagnostics layer current.**

# 15 — Weaknesses (Current State Hardships)

## 1. الغرض

تَوصيف نِقاط الضَعف في current — السُلوكيات التي تَعمَل لكن مع hardships، أو التي تَكشف debt تاريخي. كل entry مُسَتَنَد إلى قراءة فعلية.

استِخدام صيغ من البرومبت:
- "قد يشير إلى كسر حدود".
- "يحتاج حسم في future/".
- "الشكل التنفيذي مفتوح".
- "هذا توصيف current وليس قرار future".

## 2. Architectural Weaknesses

### 2.1 main.py 3,015 سطر يَحوي Logging-flavored code
**Hardship**: excepthook chain + Sentry init + DIAG-HTTPS + SHOW-SPY + LoggingSetupError fatal handler — كُلّها في ملف واحد ضَخم.

**Source**: main.py (3,015 lines total).

**Impact**: تَعديل أي logging-flavored code يَتَطَلَّب فهم 3,015 سطر.

**حالة current**: قَد يَكشِف كَسر حدود — Logging-flavored code يَجِب فَصله، الشكل التنفيذي مفتوح.

### 2.2 _build_diagnostic_payload + /metrics + /health في rpc_app.py
**Hardship**: 3 observability surfaces في Communication file (3,639 سطر).

**Source**: rpc_app.py:1351-1592.

**Impact**: ownership غير-مَحسوم، tight coupling مع server internals.

**حالة current**: يَحتاج حسم في future/ — هل الـ surfaces تَنتَقِل إلى Logging أم تَبقى في Communication؟

### 2.3 history_db audit alert mechanism
**Hardship**: `history_db` يُصدِر AUDIT_LOG_FAILURE + DB_HEALTH_DEGRADED — Logging-flavored alerts في Database file.

**Source**: history_db.py:220-235 + 643-663.

**Impact**: audit storage vs audit observability blur.

**حالة current**: يَحتاج حسم — split storage from observability؟

### 2.4 DIAG-HTTPS mirror
**Hardship**: 2 separate installs (main.py + api_client.py)، 2 sentinels، نَفس concept.

**Source**: main.py:2403-2430 + api_client.py:351-401.

**Impact**: duplicate logic، potential drift.

**حالة current**: intentional temporary diagnostic، يَنتَظِر removal بَعد rogue caller identified. الشكل التنفيذي بَعد cleanup مفتوح.

### 2.5 SHOW-SPY + DIAG-HTTPS في main.py
**Hardship**: development tracers في Lifecycle file.

**Source**: main.py:2403-2430 + 2570-2594.

**Impact**: observability concern crosses Lifecycle.

**حالة current**: قَد يَكشِف كَسر حدود — الشكل التنفيذي للـ tracers في future مفتوح.

### 2.6 dr_drill يَستَخدِم logging.basicConfig
**Hardship**: standalone script يَتَجاوَز utils.logger.

**Source**: scripts/dr_drill.py:44-48.

**Impact**: inconsistent مع "central logging" assumption.

**حالة current**: intentional لـ standalone scheduling — قد يَبقى كذلك أم يُوَحَّد، الشكل التنفيذي مفتوح.

## 3. Module-level State Globals

### 3.1 _logger_initialized + _setup_lock
**Hardship**: 2 module-level globals في utils/logger.py.

**Source**: utils/logger.py:53, 62.

**Impact**: testing requires reset (test_logger_rpc_handler.py:36).

**حالة current**: يحتاج حسم — هل state ownership ينتقل إلى class أم يبقى module-level؟

### 3.2 _enabled + _release في sentry_setup
**Hardship**: 2 module-level globals.

**Source**: utils/sentry_setup.py:25-26.

**Impact**: tests require `reset_sentry_state` fixture (test_sentry_setup.py:19-24).

**حالة current**: SENT-INV-10 KNOWN LIMITATION ya documented (failed→initialized SDK partial state).

### 3.3 _SENTRY_INIT_LAST_OUTCOME في main.py
**Hardship**: module-level global لـ outcome state machine.

**Source**: main.py:2306 (referenced)، initial value [قُرئ جزئياً].

**Impact**: state coupling مع `_log_sentry_init_outcome`.

### 3.4 _init_error في rpc_app.py
**Hardship**: module-level global، protected by `_init_error_lock`.

**Source**: rpc_app.py:57-58.

**Impact**: F-044 lock around bool read = subtle but correct.

### 3.5 _GLOBAL_HTTP_TRACE + _DIAG_HTTPS_TRACE_INSTALLED
**Hardship**: 2 attributes attached to `urllib3.connectionpool` module from different installs.

**Source**: main.py:2413, 2427 + api_client.py:376, 393.

**Impact**: 2 sentinels لنفس concept = both can install.

## 4. Workarounds & Tech Debt

### 4.1 globals()['_logger_initialized'] = True manual
**Hardship**: تَكرار `_logger_initialized = True` ثم `globals()['_logger_initialized'] = True` (utils/logger.py:391-394).

**Impact**: pattern غير-عادي. [يحتاج تحقق — هل ضَروري في nested function scope؟].

**حالة current**: قد يَكون redundant، الشكل التنفيذي مفتوح.

### 4.2 Best-effort try/pass blocks
**Hardship**: silent failure على enrichment paths.

**Sources**:
- rpc_app.py:1396-1401 (backup enrichment).
- rpc_app.py:1409-1412 (RPC log enrichment).
- rpc_app.py:1547-1548 (disk metric).

**Impact**: operator لا يَرى لماذا fields ناقصة.

**حالة current**: F-08 P4 Day 1 policy — justified per policy، الشكل التنفيذي للـ policy في future مفتوح.

### 4.3 Multiple defensive imports
**Hardship**: same `from utils import sentry_setup` في multiple call sites.

**Sources**:
- main.py:2265 (_maybe_initialize_sentry).
- main.py:2985 (_global_excepthook).
- scheduler.py:98 (_capture_scheduler_exception).

**Impact**: 3 separate try/except blocks لنَفس import.

**حالة current**: defensive — يَتَجَنَّب import-time crash.

### 4.4 Hardcoded magic numbers
**Hardship**: timer intervals + thresholds مَكتوبَة في الكود.

**Sources**:
- 5 retries × 100ms (logger.py:153-154).
- 10s cooldown (logger.py:168).
- 3× emergency multiplier (logger.py:174).
- 256-char regex bound (sentry_setup.py:51).
- 16-char hash truncation (sentry_setup.py:240).
- max_breadcrumbs=30 (sentry_setup.py:286).
- traces_sample_rate=0.1 (sentry_setup.py:283).
- 8-line audit lookahead (audit_temporary_diagnostics.py:104).
- _FAILURE_ALERT_THRESHOLD=3 (history_db.py:41).
- _CLEANUP_SKIP_ALERT_THRESHOLD=3 (history_db.py:53).
- 120s cleanup timeout (history_db.py:634).

**Impact**: tuning يَتَطَلَّب code change.

**حالة current**: الشكل التنفيذي للـ configuration في future مفتوح.

## 5. Boundary Violations (مَوصوفَة بـ تَفصيل في 11_boundary_violations.md)

### 5.1 Direct path imports من UI
**Hardship**: settings_window يَستورد LOG_PATH + DB_PATH + BACKUPS_DIR + BASE_DIR مُباشَرَة.

**Source**: settings_window.py:843-844.

**حالة current**: قد يشير إلى كسر حدود.

### 5.2 utils.diagnostic imports server.rpc_app + modules.api_client
**Hardship**: utility imports server + business modules.

**Sources**: utils/diagnostic.py:129, 138.

**حالة current**: defer-loaded داخل function bodies كـ workaround. الشكل التنفيذي للـ facade في future مفتوح.

### 5.3 server.rpc_app imports utils.logger.RPC_LOG_PATH
**Hardship**: Communication file imports Logging path constant.

**Source**: rpc_app.py:1403.

**حالة current**: enrichment field needs path. exposing via API لا يَستَحِق.

### 5.4 _build_metrics_text reads database internals
**Hardship**: `_db._db_path` direct access.

**Source**: rpc_app.py:1539.

**Impact**: abstraction leak.

**حالة current**: قد يشير إلى كسر حدود — `_db_path` private attribute exposed.

## 6. Testing Weaknesses

### 6.1 لا integration tests لـ /diagnostic + /metrics + /health endpoints
[يحتاج تحقق].

**Impact**: regression قد لا تُكتَشَف.

### 6.2 لا fuzz tests لـ scrubber
**Hardship**: SENT-INV-09 (256-char bound) — لا adversarial input fuzz tests مَوصوفَة.

**Impact**: edge cases قد تُهرَب.

### 6.3 لا integration test لـ DR drill
[يحتاج تحقق].

### 6.4 لا integration test لـ audit script
[يحتاج تحقق].

### 6.5 لا multi-line audit script test
**Hardship**: GAP في detection لـ multi-line logger calls.

### 6.6 لا test لـ excepthook chain order
**Hardship**: both module-level + main-level chain behavior غير-pinned.

### 6.7 لا test لـ KNOWN LIMITATION transition
**Hardship**: failed→initialized state machine قد يَكون pinned في test_main_role_branching [قُرئ جزئياً].

### 6.8 _logger_initialized sentinel tests require reset
**Hardship**: tests يَتَطَلَّبوا `app_logger._logger_initialized = False` (test_logger_rpc_handler.py:36).

**Impact**: testing isolation يَتَطَلَّب module-state manipulation.

## 7. Performance Weaknesses

### 7.1 9 manual lock acquisitions في _build_metrics_text
**Hardship**: scrape latency proportional to lock contention.

**Source**: rpc_app.py:1424-1552.

**Impact**: depending on traffic، scrape may serialize against business RPC.

**حالة current**: SRV-04 lock-pair = 1 of the 9 — `_persist_lock + _changes_lock`.

### 7.2 Recursive _redact_value walking
**Hardship**: deep nested structures = recursive overhead.

**Source**: utils/diagnostic.py:53-79.

**Impact**: typical payload صَغير، لكن future structured streams قد تَكون أَعمَق.

### 7.3 RetryRotatingFileHandler 5 retries × backoff
**Hardship**: blocking on rollover.

**Source**: utils/logger.py:217-228.

**Impact**: emit-thread blocked أثناء retries.

**حالة current**: LOG-01 cooldown reduces thrash.

### 7.4 Best-effort enrichment على diagnostic
**Hardship**: try/except blocks add latency.

**Source**: rpc_app.py:1351-1413.

**Impact**: per-call cost (~3 try/except blocks).

## 8. Observability Weaknesses

### 8.1 Best-effort silent skip
**Hardship**: enrichment failure invisible.

**Sources**: rpc_app.py:1378, 1396, 1408, 1547.

**Impact**: operator لا يَرى لماذا fields ناقصة.

### 8.2 Sentry init outcome state machine
**Hardship**: 10 outcome states + state-tracking via global.

**Source**: main.py:2250-2322.

**Impact**: complex flow.

### 8.3 KNOWN LIMITATION inline (Sentry partial-state)
**Hardship**: documented limitation NOT fixed.

**Source**: main.py:2304-2322 + sentry_setup.py:158-183.

**حالة current**: tripwire instructions inline، لكن لا verification.

### 8.4 SHOW-SPY + DIAG-HTTPS = production observability gates
**Hardship**: both intended temporary، still in code.

**Sources**: main.py:2403-2430 (DIAG-HTTPS) + 2570-2594 (SHOW-SPY).

**Quote**:
> "REMOVE this function and its call once the rogue caller is identified." (api_client.py:371)
> "Set TRADEM_SHOW_SPY=1 to enable when chasing 'widget flashed before root.show()' bugs." (main.py:2571)

**حالة current**: env-gated + DEBUG-level — production-safe لكن code-overhead.

### 8.5 لا metrics لـ logger health
**Hardship**: لا gauge لـ rotation failures، doRollover thrash، scrubber crashes.

**Impact**: operators لا يَعرفون if logger degraded.

## 9. Documentation Weaknesses

### 9.1 لا dependency diagram لـ Sentry init outcome state machine
documented in prose only.

### 9.2 لا state machine لـ excepthook chain
2-hook chain mechanics في prose.

### 9.3 _SENSITIVE_KEYS update procedure غير-مَوَثَّق
لو new payload field added، MUST be added — لكن لا documented procedure.

### 9.4 redaction map update procedure غير-مَوَثَّق
لو new env path-style var added، MUST be added — لكن لا documented procedure.

### 9.5 ownership boundaries غير-canonical
crosses-cutting concerns: /diagnostic، /metrics، /health، history_db audit، DIAG-HTTPS — كُلّها mentioned inline لكن لا canonical doc لـ ownership.

### 9.6 KNOWN LIMITATION resolution path غير-مَوَثَّق
**Source**: main.py:2317-2321.

**Quote**:
> "Tripwire: if failed→initialized transitions recur in bug reports, add explicit SDK-state verification or a guarded singleton init."

**Impact**: operator يَعرِف الـ tripwire، لكن لا scoped resolution path.

## 10. Security Weaknesses (Logging perspective)

### 10.1 PII scrub regex bound = 256 chars
**Hardship**: longer adversarial input قد يَهرُب.

**Source**: utils/sentry_setup.py:51.

**حالة current**: bounded for catastrophic regex defence — long messages قد لا تُحَطَّم.

### 10.2 _SENSITIVE_KEYS = closed list
**Hardship**: لو new payload field added with PII، silent leak حَتى update.

**Source**: utils/sentry_setup.py:31-37.

**حالة current**: container hints (`row`, `case`, `case_dict`, `payload`) catch some structured fields.

### 10.3 redaction map = closed list of env vars
**Hardship**: لو new path-style env var added، silent leak.

**Source**: utils/diagnostic.py:35-40.

**حالة current**: 4 vars covered (LOCALAPPDATA, APPDATA, USERPROFILE, HOME) + BASE_DIR.

### 10.4 Sentry init early — قَبل user consent verification
**Hardship**: init reads `error_reporting_enabled` flag، but flag set by wizard. لو wizard skipped في first-launch، DSN absent → no-op. لكن future config edits could enable mid-session [يحتاج تحقق — هل sentry يُعاد init بَعد config change؟].

### 10.5 Show-signal file world-writable
[خارج scope — Lifecycle concern].

### 10.6 audit script reads source tree
**Hardship**: `Path.rglob('*.py')` — لو tree contains symlinks إلى outside، script may follow [يحتاج تحقق — Python rglob default behavior].

## 11. Maintainability Weaknesses

### 11.1 Marker naming chaos
**Hardship**: F-NN, R-NN, MAIN-NN, LOG-NN, SRV-NN, BUG-NN, H-NN, Batch NN, Patch N #M, Issue NNN, error.md #N, correct.md #N, Snake.md X.Y.

**Source**: مُتَوَزِّع عبر comments في كل الملفات.

**Impact**: search difficulty، history archeology hard.

**حالة current**: قَد يَستَحِق unification في future.

### 11.2 Sentry init check across 3 sites
**Hardship**: defensive `from utils import sentry_setup` في multiple paths.

**Sources**: main.py:2265, 2985 + scheduler.py:98.

**Impact**: 3 try/except blocks identical structure.

### 11.3 dr_drill maintenance separate
**Hardship**: standalone script — لا shared utilities مع utils.logger.

**Source**: scripts/dr_drill.py.

**Impact**: تَكرار logging.basicConfig.

## 12. Cross-Layer Weaknesses

### 12.1 DIAG-HTTPS mirror
**Hardship**: cross-layer duplicate (main + api_client).

**حالة current**: temporary — يَنتَظِر cleanup.

### 12.2 history_db audit boundary
**Hardship**: audit storage vs observability blur.

**حالة current**: يحتاج حسم.

### 12.3 settings_window manual report assembly
**Hardship**: duplicate concern مع `_build_diagnostic_payload`.

**حالة current**: F-008 fix routes through redact_text، لكن assembly نَفسها لا تَزال separate.

## 13. Severity Summary

| Severity | Count | Examples |
|----------|-------|----------|
| HIGH | 5 | main.py monolithic، _build_diagnostic_payload في rpc_app، history_db audit boundary، DIAG-HTTPS mirror، module-level globals |
| MEDIUM | 8 | direct path imports، testing isolation، 9-lock metrics، magic numbers، Sentry init defensive imports duplicated |
| LOW | 12 | manual `globals()` write، marker naming chaos، doc gaps، fuzz test gaps |

## 14. Refactor Priorities (للـ future — مَرَشَّحات للحَسم، ليست قَرارات)

### 14.1 Priority 1 (HIGH severity):

1. main.py refactor — Logging-flavored code separation. الشكل التنفيذي مفتوح.
2. Ownership decision: /diagnostic، /metrics، /health (Logging أم Communication؟). يحتاج حسم.
3. Ownership decision: history_db audit (storage vs observability split). يحتاج حسم.
4. DIAG-HTTPS removal بَعد rogue caller identified. الشكل التنفيذي للـ cleanup مفتوح.
5. Module-level globals — هل state ownership ينتقل إلى class أم يبقى؟ يحتاج حسم.

### 14.2 Priority 2 (MEDIUM severity):

1. Direct path imports من UI/server. مَرَشَّح للحَسم.
2. Integration tests لـ endpoints + DR drill + audit script. يحتاج إضافة.
3. _build_metrics_text 9-lock structure. الشكل التنفيذي مفتوح.
4. Magic numbers configuration. مَرَشَّح للحَسم.
5. Defensive imports duplication. مَرَشَّح للحَسم.

### 14.3 Priority 3 (LOW severity):

1. Marker naming convention unification. مَرَشَّح للحَسم.
2. Documentation gaps (state machines، update procedures، canonical ownership). مَرَشَّح للإضافة.
3. KNOWN LIMITATION resolution path scoping. مَرَشَّح للحَسم.

## 15. ما لا يَنتَقِل بشَكله الحالي إلى future (Anti-Patterns Summary)

من قراءة فعلية:

1. main.py 3,015-line monolithic مع Logging-flavored code.
2. _build_diagnostic_payload + /metrics + /health في Communication file.
3. history_db audit alert mechanism في Database file.
4. DIAG-HTTPS mirrored بين main + api_client.
5. SHOW-SPY + DIAG-HTTPS داخل main.py (Lifecycle file).
6. dr_drill يَستَخدِم logging.basicConfig بَدَلاً من utils.logger.
7. Module-level globals (`_logger_initialized`, `_enabled`, `_release`, `_SENTRY_INIT_LAST_OUTCOME`).
8. Manual `globals()['_logger_initialized'] = True`.
9. 2-stage excepthook chain via `_previous_excepthook` / `_original_excepthook` references.
10. Direct path imports من UI/server (`from utils.logger import LOG_PATH`).
11. utils → server/modules direct imports.
12. env-driven flags (`RPC_LOG_LEVEL`, `TRADEM_SHOW_SPY`, `TRADEM_SENTRY_SALT`, `TRADEM_ENV`).
13. Best-effort try/pass = silent skip.
14. Marker naming chaos.
15. _SENTRY_INIT_LAST_OUTCOME global state machine.
16. 9 manual lock acquisitions في metrics builder.
17. Direct database internals access (`_db._db_path`).
18. Hand-rolled OpenMetrics format.
19. Self-exemption في audit script by filename string substring.

# فَهمي المُستقل للمشروع — Phase 1.C + Phase 2

> **هذا الملف**: synthesis مُستقلة بكلامي عن كل طبقة، بَعد قراءة current + الكود.
> **القاعدة**: لا اقتباس مُباشر من preservation summary. أُفكِّر بنفسي، أَكتب بنفسي.
> **شَرط الإنجاز لكل طبقة**: synthesis تَستَنِد لـ ≥ 2 مَصدر (current + code).

---

## Layer 06 — Configuration & Identity

### ما تَفعَله الطبقة فعلياً (من قراءتي للكود + current/)

الطبقة عبارة عن **مَجموعة foundation primitives** تَتَوزَّع على ~3,500 سطر، تَخدم 4 وظائف رئيسية:

1. **Process-wide configuration**: `app_config.py` يَملك ملف `app_config.json` الموحَّد (R7-4 — لا server_config.json منفصل). يَدعم 3 أدوار (standalone/server/client) لكل دور fields إلزامية. يُوفِّر atomic read/write عبر `_config_lock` RLock + tmp+os.replace + cache invalidation.
2. **Token at-rest encryption**: `secret_store.py` يَحمل 3-tier encryption (DPAPI → Fernet → plaintext+WARNING) مع per-install entropy file (32 bytes) + SHA-256 cache integrity check. الـ entropy lock = invariant حَرِج.
3. **Identity state**: `app_state.py` يَحمل ContextVars (per-request scope + active scope) + pause counter + import slot + cancellation protocol. هذا "identity material" يَتَّسع لما يَتَجاوز التَوقُّع البسيط (scope = workspace، pause = UI integration، import = cross-cutting concern).
4. **Path foundation**: `helpers.py` + `files_root.py` يُحَدِّدان BASE_DIR (LOCALAPPDATA موحَّد بَعد 2026-04-18) + paths (data/backups/case_files/staging) + role-based attachment routing.

بالإضافة لِـ:
- **Per-PC settings** (`local_settings.py`): theme + START_ON_BOOT + notifications opt-out.
- **Schema constants** (`setting_keys.py`): DEFAULTS + StrEnum keys + Events catalog.
- **Auto-startup** (`startup_manager.py`): Windows-only HKCU\Run.
- **Touched-by primitives**: `path_safety.py` (cross-cutting File Safety)، `messages.py` (UI catalog)، `settings_db.py` (Database-owned).

### ما تَفعَله بِشكل جيد (نقاط قوّة فعلية، من قراءتي)

1. **Atomic write patterns مُتَّسِقَة**: الـ pattern «tmp + os.replace + RLock + cache invalidate» مُكَرَّر في `app_config.update_atomic` (lines 496–569 من قراءتي) و `local_settings.set` و `secret_store.entropy file write`. هذا يَعكس انضباطاً معمارياً.
2. **Fail-closed validation شامل**: F-002 في app_config (refusing to overwrite malformed)، F-001 + F-005 في files_root (no silent swallow + empty path defence)، CFG-01 fail-hard على encryption failure. لاحظتُ في الكود (lines 512–536) أنه فعلاً يَحفظ الـ original على `ConfigError`.
3. **No mkdir at import (F-11)**: يَكسر import-side-effect → الـ import-side-effects `cleaning module` philosophically right.
4. **Single source of truth لِكل concern**:
   - APP_VERSION = `app_config.APP_VERSION`.
   - DEFAULTS + thresholds = `setting_keys.py` (ME-3).
   - BASE_DIR + paths = `helpers.py`.
5. **F-004 entropy lock + F-027 cache integrity**: من قراءتي للكود (lines 230–329)، الـ lock يَلتف فعلاً على body بأكمله، والـ test pinned. التَعليقات (DO NOT × 5) شاملة وكافية لِمَنع regression عبر code review.
6. **R7-1 ContextVar أنظف من freeze pattern السابق**: التَعليق في app_state lines 54–68 يُوثِّق *السَبب* الذي وَلَّد الـ refactor (visual freezing of server UI tabs)، وهذا يَعكس فهم عميق للـ UX impact.
7. **Self-describing exception types**: ConfigError, LocalSettingsError, DataDirectoryError, PathEscapeError, UnsafeFilenameError. كل error نَوع مُحَدَّد، يَسمح بِـ targeted recovery.

### الأخطاء والضعف الفعلي (لماذا تَستَحق إعادة الكتابة)

> هذا فَهمي بَعد القراءة، ليس نَقلاً.

#### 1. مَلكية cross-layer غير مَحسومة في 5 مواضع

أهم نَقاط الإرباك (مَوصوفة في current/ §0 لكن أَلتقطها بنفسي من الكود):

- **`secret_store.py`**: من جانب Identity = token at-rest، من جانب Communication = TLS pinning + invite signature. الكود الحالي لا يَقرأ هذا الفَرق — كلتا الدالَّتَين تَستخدمان نفس الـ DPAPI/Fernet primitive. لكن الـ contract لِكل caller مُختلف. النتيجة: لو future يَنفصل secret_store إلى Security primitive، يُحتاج contract مزدوج (token + cert/invite).
- **`app_state._current_scope_cv` ContextVar**: تَعريفه في Identity، كتابته من Communication middleware (`server/rpc_app.py`)، قراءَته من Database `cases_db._resolve_scope`. ثلاث طبقات تَلمس نفس الـ ContextVar بدون contract مُعلَن.
- **`startup_manager.py`**: Identity decision (هل auto-start؟) + Lifecycle execution (Windows Registry mutation). صعب أن يَكون لها مالك واحد طبيعياً، لكن في current/ ليس واضحاً.
- **`settings_db.py` + `setting_keys.py` ME-3 sync**: الـ schema (StrEnum) في Identity، storage في Database. الـ DEFAULTS dict في `insert_defaults()` (DB) لازم يَتَطابق مع `setting_keys.DEFAULTS`. في الكود (setting_keys line 28) فيه **comment** يَطلب من الـ writer أن يَنسَخ يدوياً. هذا brittle.
- **`ACTIVE_SCOPE`**: persistence flow عابر للطبقات (Identity defines key → DB stores → UI reads → app_state caches). أربع طبقات لـ ضمان واحد.

#### 2. Hidden cross-layer contracts (≥ 9)

من الكود لاحظت تَعليقات «contract يُتوقَّع من caller»:
- F-29 atomic update (TLS cert auto-gen يَتَوقَّع SRV-10 default).
- F-26 tls_required default (Communication layer يَستَهلك).
- MAIN-14 plaintext token validation (Communication يَتَوقَّع).
- SRV-10 token preservation (TLS cert update flow).
- ME-3 schema sync (DB layer يَتَوقَّع).
- M-01 generation guard (BL يَستهلك).
- HI-2 post-write hook (BL يَستهلك).
- Issue 009 cache invalidation (calling layer يَتَوقَّع consistent view).
- F-004 entropy lock (callers يَتَوقَّعون non-orphan entropy — لا فحص في caller).

**الوزن**: 9 contracts ضمنية موثَّقة في docstrings/comments. لو comment يَختفي في refactor → الـ contract يَنكسر صامتاً. لكن لاحظت أن F-004 + F-29 على الأقل **مَحميان بـ tests** (test_F004_concurrent_first_call_returns_identical_bytes_matching_disk، test_app_config_F29_update_atomic.py). فبَعض الـ contracts ليس comment-only تماماً.

#### 3. ~19 Module-level globals مُتَفَرِّقَة

من قراءتي، الـ globals مُتَفَرِّقَة عبر 5 ملفات:
- `app_config`: `_config`, `_config_lock`.
- `app_state`: `_lock`, `_pause_count`, `_import_active`, `_import_canceller`, `_active_scope`, `_current_scope_cv`.
- `secret_store`: `_entropy_cache`, `_entropy_cache_hash`, `_entropy_lock`.
- `local_settings`: `_lock`.
- `helpers`: 7 paths (BASE_DIR, DATA_DIR, DB_PATH, BACKUPS_DIR, CASE_FILES_DIR, STAGING_DIR, APP_NAME).

كلٌّ منها له owner واضح في الـ module نفسه — لكنها تَخلق test-isolation difficulty (كل test يَحتاج reset). الـ Manifest Anti-pattern «hidden globals بدون owner» لا يَنطَبق هنا (لها owner)، لكن **module-level state authoritative** patterns موجودة.

#### 4. ME-3 manual sync = brittle

من الكود (setting_keys line 28): «# IMPORTANT: مُلاءَمة DEFAULTS هذه مع ما يَكتبه `settings_db.insert_defaults()` — أي drift في القيم سيُسبِّب مَفاجَأة». الـ comment صادق، لكن الآلية manual. لا compile-time check، لا test يُلتقط الـ drift تلقائياً.

#### 5. Windows-only primitives

- DPAPI = Windows فقط. على Linux/Mac يَنزل لِـ Fernet (Tier 2) صامتاً.
- winreg = Windows فقط.
- LOCALAPPDATA env = Windows convention.

ليس عيباً في حدّ ذاته (المشروع Windows-targeted)، لكن الـ refactor المستقبلي يَحتاج abstraction layer للحالات الأخرى.

#### 6. Hardcoded thresholds (~10+)

من قراءتي للكود + current/:
- `_MIN_TOKEN_LENGTH = 32` (app_config line 56).
- 32-byte entropy file size.
- 200-char filename max_len.
- 30 ALERT_THRESHOLD_DAYS, 7 DANGER_THRESHOLD_DAYS.
- 500 SQLITE_BATCH_CHUNK, 5000 DEAD_LETTER_MAX.
- 5 _DEFAULT_MAX_BACKUPS.
- 64 MB WAL size limit.
- 200 default page autocheckpoint.
- 30s settings_restore_worker_wait_timeout.
- subdirs: 'data', 'backups', 'case_files', '_staging'.

بعضها مُبَرَّر سلوكياً (32 = security floor)، بعضها arbitrary (5 backups).

#### 7. Single-file JSON storage = limited extensibility

`app_config.json` لا يَحوي `schema_version`. تَعديل DEFAULTS = code change. إضافة role = تَعديل `_REQUIRED_BY_ROLE` + `_PATH_FIELDS_BY_ROLE` كَكود. لا migration tool.

#### 8. settings_window يُحَوِّل Identity state مُباشرة

من current/ §3.13: UI layer يَدعو `app_config.update_atomic` + `local_settings.set` + `startup_manager.enable`. هذا "boundary violation potential" — لكنه نَمَط UI Settings dialog مَقبول. الـ refactor يَجب أن يَختار: orchestrator pattern أم direct mutation؟

### التَحديات التي مَرّ بها المشروع (من known_issues_fixed)

50+ marker — لكن الأنماط التي أَفهمها مِن قراءتي:

1. **Race conditions حول config write** (CFG-01, F-29, F-008, STARTUP-01): دروس من Windows mid-write truncation + concurrent first-time loaders + lost-update race بين token rotation و TLS cert auto-gen. الـ pattern «single lock around read+merge+write+invalidate» وُلِد من هذه التَجارب.
2. **Fail-loud validation وُلِد من silent corruption** (F-002, F-005, F-006, MAIN-14): سلوك previous = swallow malformed config أو truncate إلى partial أو accept empty path → CWD silent route. كل F-NN حلَّ مَوقفاً سَبقاً قَبَلَ شيئاً «معقولاً» وأَدّى لخسائر.
3. **Token preservation across DPAPI identities (SRV-10)**: bug جوهري — process B (different Windows user) update_atomic re-encrypts → process A loses access. الـ fix: `skip_token_reencrypt=True` افتراضياً + `original_token` byte-for-byte preserved.
4. **F-004 entropy unrecoverable tokens**: هذا أَحسَّستُ بِخَطورته من قراءتي للكود. لو 2 thread يُولِّدان entropy في نفس الوَقت → كل واحد يُشَفِّر token بـ entropy مختلف → الـ winner يَكتب على disk → الـ loser orphan. الـ fix = single lock حول كل body. الـ test pinned.
5. **R6-6 → F-012 visual freezing**: محاولة freeze active scope كَنَا «جامد» حَرفياً (UI tabs frozen visually). الـ ContextVar replacement أَنظف. الـ Issue 001/002/008 cleanup أَزال الـ dead code تماماً.
6. **F-11 NO mkdir at import**: import-side-effect = permission errors على read-only mounts. الـ fix = `ensure_dirs()` from main only. درس: «modules should not have I/O side-effects on import».
7. **2026-04-18 path unification**: dev mode used project folder، frozen used LOCALAPPDATA → DB divergence (data في مكانَين مختلفَين). الـ fix = ALWAYS LOCALAPPDATA. مَفهوم لكن trade-off: dev mode pollutes user LOCALAPPDATA.
8. **Multi-window pause overflow (Batch 07)**: boolean → counter — درس بسيط لكنه يُذَكِّرني أن «multi-X» concerns تَطلَب counters لا booleans.

### الـ invariants التي يَجِب أن تَحيا (في `future/`)

من قراءتي، أَستخرج 18 invariant load-bearing (مع مَلاحظة الـ owner من Manifest §0 العَبر-طَبَقات):

1. **3-role schema** with explicit required fields (Configuration owns).
2. **Atomic config write** under SINGLE lock acquisition (Configuration).
3. **Atomic update_atomic** read-merge-write-invalidate (Configuration).
4. **Fail-closed على malformed/missing** (Configuration).
5. **Token at-rest encryption** with self-describing prefixes (shared with Communication/Security).
6. **F-004 entropy lock invariant** (CRITICAL — shared with Security).
7. **Per-install entropy + SHA-256 cache integrity** (shared with Security).
8. **Token preservation across DPAPI identities** (Configuration owns).
9. **Plaintext token validation post-decrypt** (≥ 32 chars).
10. **Per-request scope isolation** via ContextVar (R7-1, shared with Communication writer + DB reader).
11. **active_scope vs current_scope distinction** (Identity).
12. **Re-entrant lock for callbacks** (F-17).
13. **Pause counter** (multi-window).
14. **Import slot context manager + cancellation** (F-04, G-10).
15. **Atomic per-PC write** (F-008).
16. **Permissive read / strict write** (local_settings).
17. **Path foundation single source** (helpers).
18. **Path containment + filename sanitization** (cross-cutting File Safety).

### الـ boundaries التي تُكسَر اليوم (مع سَببها)

من قراءتي:

1. **`secret_store` = shared concern Identity ↔ Communication** (sec/identity blur).
2. **`settings_db` = shared concern Identity ↔ Database** (schema vs storage blur).
3. **`path_safety` = cross-cutting، not Identity-specific** (consumed by Services + Configuration).
4. **`messages` = UI/i18n، not Identity-specific** (used by exception → Arabic mapping).
5. **`startup_manager` = Identity decision + Lifecycle execution**.
6. **`app_state._current_scope_cv` ContextVar** = Identity defines, Communication writes, DB reads (3-layer touch).
7. **`settings_window` (UI) → directly mutates Configuration state** (UI → Repository semi-direct, mediated by app_config public API).
8. **`app_state.load_active_scope_from_settings` imports settings_db** (Identity → Database direct call).

### أسئلتي المُعلَّقَة عن Layer 06 (تَدخل Phase 3 + Phase 4)

1. لماذا Single-file JSON بَدَلاً من schema_version + multi-file؟ هل هو قَرار محسوم أم rotting؟ — يَدخل Phase 4.
2. هل `Tier 3 plaintext + WARNING` مَقبول في production فعلاً؟ أم يَجب hard-stop؟ — يَدخل Phase 3 (Manifest §7 unresolved).
3. الـ `legacy DPAPI envelope compat` — متى يُحذَف؟ هل deprecation pathway مَكتوب؟ — يَدخل Phase 3.
4. في `future/`، هل Configuration ستُقَسَّم لِ Identity + Process Config + Per-PC Config + Schema Constants + Path Foundation منفصلة؟ أم تَبقى موحَّدة؟ — يَدخل Phase 4.
5. هل `secret_store` ينتقل لِ Security layer مُستقل (Cross-Cutting)? أم يَبقى في Identity? Manifest §4.4 governance — يَدخل Phase 3 + 4.
6. الـ ContextVar pattern للـ scope — هل يَنتقل أم يُسْتَبْدَل بـ explicit param في contracts (REPLACE WITH explicit dependency injection)? — يَدخل Phase 4.
7. في `app_state`، هل `pause counter` + `import slot` + `cancellation protocol` تَخص Identity أم Lifecycle أم cross-cutting؟ هذه concerns مُتَنَوِّعَة تَحت سقف واحد — يَدخل Phase 4.

### تَناقُض داخل current/ لاحظتُه (يَسبق Phase 3)

- **Conflict-1**: `current/19_preservation_summary §3.7` و `current/18_weaknesses §3.3` يَدّعيان أن «hidden cross-layer contracts ... documented في code comments. typo doesn't fail at runtime». لكن في الكود، F-004 + F-29 على الأقل **مَحميان بـ tests** (test_F004_concurrent_first_call، test_app_config_F29_update_atomic). الـ "comment-only" ادّعاء غير دَقيق تماماً.
- **Conflict-2**: `current/13_boundary_violations §3.1` يَقول secret_store «boundary unclear» (متوسطة-عالية الخطورة)، لكن `current/18_weaknesses §2.1` يَصف نفس الشيء كـ «acceptable لأن single concern». هذا تَناقُض داخل current — هل secret_store boundary مُرتبَك أم acceptable؟

كِلاهما يَدخل findings_ledger في Phase 4.

---

> **Layer 06 synthesis مَكتوبة.**

---

## Layer 08 — Logging & Diagnostics

### ما تَفعَله الطبقة فعلياً (من قراءَتي)

طبقة أُفُقية تَخدم 5 surfaces مُتَكامِلَة، مَوزَّعَة على 3 ملفات utils + 2 scripts:

1. **Application Logging** (`utils/logger.py` 396 سطر تقريباً):
   - `setup_logging()` يُستدعى مَرَّة من main step 1.
   - `RotatingFileHandler` لـ `app.log` (5MB × 4 backups).
   - StreamHandler لـ stderr.
   - separate `rpc.log` channel (50MB × 10 backups) مع `propagate=False` و threadName في format.
   - Module-level sentinel `_logger_initialized` (MAIN-12) authoritative.
   - `_setup_lock` thread-safe init (Batch 08 / Snake.md 7.18).
   - Custom `_RetryRotatingFileHandler` Windows-specific (LOG-01 cooldown 10s + emergency 3× override).
   - `LoggingSetupError` ≠ OSError (LOG-INV-11) — fail-loud distinct.

2. **Sentry Error Reporting** (`utils/sentry_setup.py` ~300+ سطر):
   - Opt-in (DSN في app_config + flag `error_reporting_enabled`).
   - **6 layers PII scrub** (تَأكَّدتُ من قراءَة الكود lines 64-117):
     - layer 1: drop `request.data` + `request.query_string`.
     - layer 2: redact `extra` keys في `_SENSITIVE_KEYS`.
     - layer 3: redact `breadcrumbs.data` keys في `_SENSITIVE_KEYS`.
     - layer 4: scrub breadcrumb `message` free-text via `_scrub_free_text` regex.
     - layer 5: scrub `exception.value` + `exception.stacktrace.frames[].vars` + `threads.values[].stacktrace.frames[].vars` (MAIN-13).
     - layer 6: scrub `logentry.message` free-text.
   - **Defensive wrapper** (`_scrub_event` lines 120-146) — لو scrubber crash → minimal placeholder event مع tag `scrubber_failed:true`، لا يَفقد الـ report.
   - **Per-install salt** 256-bit (`secrets.token_hex(32)`) في `local_settings.json` (F-008). Pre-fix كان literal `'trademarkmonitor-v1'` → dictionary attack.
   - `include_local_variables=False` (Batch 05 / Snake.md 7.14).
   - `KeyboardInterrupt` re-raised (SENT-INV-08).
   - Module-level globals: `_enabled`, `_release`.

3. **Diagnostic Surface** (`utils/diagnostic.py` 138+ سطر):
   - `fetch()` facade — يَختار transport (in-process أم HTTP حَسب role).
   - `_build_redaction_map()` — BASE_DIR + LOCALAPPDATA + APPDATA + USERPROFILE + HOME → token strings.
   - `_redact_value()` recursive walker.
   - `redact_text(text)` public للـ UI manual reports (F-008 2026-04-24).
   - longest-first sort + case-insensitive replace.
   - **Boundary violation**: imports `server.rpc_app` و `modules.api_client` (utils → server reverse).

4. **Process-level Audit Gate** (`scripts/audit_temporary_diagnostics.py`):
   - F-01 R3 follow-up.
   - 3 patterns مَحظورة: `_TEMP_MARKERS`, `_LOGGER_BAD_PATTERNS`, `_PRINT_PATTERN`.
   - Multi-line stderr lookahead.
   - 3 modes: human/json/quiet.
   - CI exit code 0/1.
   - **Self-exemption hardcoded by filename** = LIM-AUDIT-02.

5. **DR Backup Drill** (`scripts/dr_drill.py`):
   - 5 smoke tests: integrity, schema_version, cases_not_empty, fts_available, join_statuses.
   - WAL/SHM siblings copy (Batch 08 / Snake.md 7.12).
   - WAL checkpoint TRUNCATE قبل الاختبار.
   - **يَتَجاوز utils.logger** ويَستخدم `logging.basicConfig` (LIM-DR-01) — intentional لـ standalone Task Scheduler.

**Boundary-violating dependencies in main.py + rpc_app.py + settings_window.py**:
- `_global_exception_handler` (main.py:551-568) — module-level قبل `setup_logging()`.
- `_global_excepthook` (main.py:2976-2991) — main-level بَعد wiring.
- `DIAG-HTTPS` tracer مزدوج (main.py:2403-2430 process-wide + api_client.py:351-401 client-side).
- `SHOW-SPY` tracer (main.py:2570-2594).
- `_build_diagnostic_payload` (rpc_app.py:1351-1413) — payload concern في Communication file.
- `_build_metrics_text` (rpc_app.py:1424-1570) — metrics في Communication file مع 9 internal locks read.
- `/health` (rpc_app.py:1574-1592) — probe في Communication file.
- `settings_window.py:840-984` — duplicate diagnostic report assembly.

### ما تَفعَله بِشكل جيد (نقاط قوّة فعلية)

1. **PII scrub multi-layer دفاعي**: 6 طبقات scrub + defensive wrapper. لو scrubber crash → الـ event لا يَضيع. هذا أَنظَف من معظم الـ Sentry integrations التي رأَيتُها — `_scrub_frames` يَلتقط `threads.values[]` (ميِّزة كَشَفها MAIN-13 لـ legacy SDK behavior).
2. **Per-install salt مع fallback صحيح**: لو فَشِل `_resolve_user_salt()` → return None → caller يَتجاوز `set_user` بَدلاً من emit weak pseudonym. هذا fail-safe، لا fail-default.
3. **RPC channel separation محكمة**: `propagate=False` + `_setup_lock` + tested by `test_rpc_logger_does_not_propagate`.
4. **Path redaction longest-first**: لو الـ paths nested (e.g. `LOCALAPPDATA` يَحوي `APPDATA`)، longest-first يَمنع double-substitution. case-insensitive replace يُغَطِّي Windows path comparison.
5. **`_RetryRotatingFileHandler` cooldown design**: 5 retries × 100ms ثم 10s cooldown. emergency 3× override حِين الملف يَنمو خلال cooldown. هذا قَرار مَدْروس — pre-fix كَان 60s، LOG-01 خَفَّضه إلى 10s «matches typical clear time of every-day lock holders we've observed in production (Defender, Explorer preview)».
6. **Fail-loud startup distinct**: `LoggingSetupError` ≠ OSError. main يَلتقط هذا الـ type بِشكل مُحَدَّد ويُظهر MessageBoxW قبل sys.exit(1). يَمنع silent boot بدون logger.
7. **Audit script في CI**: process-level safety net. تَطبيق pattern enforcement على مستوى الـ codebase، لا على module-by-module.

### الأخطاء والضعف الفعلي

#### 1. مَلكية cross-layer غير مَحسومة في 5 مواضع حَرجة

من قراءتي:
- **`/diagnostic` + `/metrics` + `/health`**: HTTP transport = Communication، لكن payload structure + observability concerns = Logging. الكود يَعيش في `rpc_app.py`. ownership غَير-مَحسوم.
- **`history_db` audit storage vs observability**: rows = Database، purpose = Logging (forensics + alert). Alert events (`AUDIT_LOG_FAILURE`, `DB_HEALTH_DEGRADED`) تُنشَر من `history_db.py:220-235, 644-663`. الـ Manifest §4.1 يَحلّ هذا (3-way split: DB storage + Logging semantics + caller writes via contract) — لكن في current غير مُنَفَّذ.
- **`DIAG-HTTPS` mirrored** في main.py + api_client.py مع sentinels مختلفة. labelled "REMOVE this function ... once rogue caller identified". intentional لكن temporary.
- **`SHOW-SPY` tracer** + audit script enforcement كَآلية وحيدة — لو CI لا يَعمل audit، الـ pattern قد يَتَكَرَّر.
- **`scripts/dr_drill.py` ownership**: DR concern = Lifecycle/Operations، diagnostics flavor = هنا. تَجَاوُز `utils.logger` intentional لكن inconsistent.

#### 2. Module-level globals كـ authoritative state — anti-pattern مُتَكَرِّر

من الكود:
- `_logger_initialized` (logger.py).
- `_enabled` (sentry_setup.py:25).
- `_release` (sentry_setup.py).
- `_SENTRY_INIT_LAST_OUTCOME` (main.py).
- `_GLOBAL_HTTP_TRACE` (main.py).
- `_DIAG_HTTPS_TRACE_INSTALLED` (api_client.py).

هذا violates Manifest principle "hidden globals بدون owner = forbidden". لكل واحدة وَلكٍ owner module، لكن «authoritative state» على module-level فعلاً anti-pattern في `RULES §7.1`.

#### 3. Multiple sources of truth للـ logger init

من قراءتي:
- `_logger_initialized` (sentinel، MAIN-12).
- `root_logger.handlers` list (used in "at-least-one-observable" check).
- `_setup_lock` (synchronization).

ثلاث sources. MAIN-12 chose `_logger_initialized` كـ authoritative. لكن `root_logger.handlers` ما زال مُسْتَخْدَم في invariant check. هذا يَفتح futures: لو 3rd-party يُضيف handler، الـ check يَنجح لكن `_logger_initialized` لا يَزال False.

#### 4. Excepthook chain مزدوج (2 hooks)

- `_global_exception_handler` module-level (main.py:551-568) — مُثَبَّت في import time.
- `_global_excepthook` main-level (main.py:2976-2991) — مُثَبَّت بَعد wiring.

السبب الـ pragmatic: module-level يَلتقط exceptions before main(). main-level يُضيف Sentry forwarding بَعد wiring. لكن:
- نفس exception logged ERROR (main) + CRITICAL (module-level).
- Module-level `_global_exception_handler` writes to logger الذي قد لا يَملك handlers بَعد (قبل setup_logging step 1).
- chain mechanism via `_previous_excepthook` / `_original_excepthook` references — fragile.

#### 5. utils → server/modules direct imports (boundary violation)

`utils/diagnostic.py:129, 138`:
```python
from modules import api_client     # client transport
from server import rpc_app          # in-process payload
```
Defer-loaded (داخل function body) لكن لا يُلغي الـ direction violation. RULES §3 entry FORBID-08.

#### 6. `_build_diagnostic_payload` + `_build_metrics_text` + `/health` في Communication file

- `_build_metrics_text` يقرأ 9 internal locks مُباشَرَة (`_persist_lock`, `_changes_lock`, `_idem_lock`, `_import_sessions_lock`, `_presence_lock`, `_rate_lock`, `_token_rate_lock`، إلخ).
- لو internal lock structure يَتَغَيَّر → metrics endpoint يَنكسِر.
- abstraction-leak: metrics surface يَكشِف internals.

#### 7. duplicate diagnostic report assembly

- `_build_diagnostic_payload` (rpc_app.py:1351-1413) — structured JSON.
- `_on_diagnostic_report` (settings_window.py:840-984) — text report.

نفس الحقول (version، DB schema، backups، log path) جُمِعَت في 2 أَماكن. legitimate split (JSON vs text) لكن content overlap كبير.

#### 8. env-driven flags

- `RPC_LOG_LEVEL`
- `TRADEM_SHOW_SPY`
- `TRADEM_SENTRY_SALT`
- `TRADEM_ENV`

OS env vars كـ authoritative configuration. لا single source of truth. operator يَحتاج معرفة كل واحد.

#### 9. Marker chaos

من قراءَتي: F-NN, R-NN, MAIN-NN, LOG-NN, SRV-NN, BUG-NN, H-NN, Batch NN, Patch N #M, Issue NNN, error.md #N, correct.md #N, Snake.md X.Y, DIAG-HTTPS-2026-04-20.

13+ prefix mixed. لا Manifest §8 enforcement. صعب التَتَبُّع.

#### 10. KNOWN LIMITATIONs مَتوارَثة

- LIM-SENT-01: Sentry SDK partial-state verification غير مُتَحَقَّق منها (failed→initialized transition).
- LIM-DIAG-HTTPS-01: tracer mirroring intentional.
- LIM-SHOW-SPY-01: CI-dependent enforcement.
- LIM-AUDIT-02: self-exemption hardcoded.
- LIM-DR-01: dr_drill يَتَجاوز utils.logger.

كلها documented inline، لكن tripwires يَعتمدون على CI + manual review.

### التَحديات التي مَرّ بها المشروع

1. **PII leakage عبر Sentry** — الـ 6 طبقات scrub تَكَشَّفت تدريجياً. SENT-INV-09 (256-char regex bound) يَكشف سَببه (adversarial inputs لا تَنفجر regex). MAIN-13 الـ threads branch كان ناقصاً → leaked frame locals (row dicts) لـ legacy SDK. الـ Batch 05 / Snake.md 7.14 + 7.15 جاءت كـ batch هاردنينج.

2. **Public-literal salt** — `'trademarkmonitor-v1'` كان hardcoded → كل install نفس الـ salt → user.id deterministic dictionary recoverable. F-008 audit fix غَيَّره إلى per-install 256-bit salt في `local_settings.json`. درس عميق: «defaults أحياناً = vulnerabilities».

3. **Logger init thread-race** — pre-fix Batch 08/7.18 كان `_setup_lock` غير موجود → 2 threads concurrent → handlers مكرَّرة → كل log line written twice. الدرس: «idempotent init غير كافٍ، يَحتاج lock حول كامل init body».

4. **Rotation thrash** — pre-fix LOG-01، PermissionError on every emit → 5 retries × 100ms = ~500ms × emits/second = CPU burn. cooldown 10s armed بَعد exhausted retries.

5. **`MAIN-12 sentinel` لِتَجاوُز third-party basicConfig** — pre-fix `root_logger.handlers` check كَان كافياً → لو 3rd-party استَدعى `logging.basicConfig()` قَبل `setup_logging()` → handlers list غير-فارغة → setup يَسكت. MAIN-12 chose own sentinel `_logger_initialized` كـ authoritative.

6. **Diagnostic leak Windows username** — pre-F-008 (2026-04-24)، settings_window manual report assembly bypass redaction. الـ fix: expose `redact_text` للـ UI + AST guard test يَتَأَكَّد من استدعائه.

7. **Atomic init_error read (F-044)** — pre-fix، scraper يَقرأ `init_err` mid-clear → /health status + reason inconsistent. الـ fix: read under `_init_error_lock`.

### الـ invariants التي يَجِب أن تَحيا

من preservation §1 + قراءتي:

**Logger** (12):
1. `setup_logging` idempotent + thread-safe.
2. Fail-loud startup (`LoggingSetupError`).
3. At-least-one-observable handler.
4. Sentinel latched at end (لا `True` ثم try).
5. RPC channel `propagate=False`.
6. UTF-8 encoding.
7. PIL silenced.
8. Side-effect-free import (no mkdir).
9. Rotation resilience (cooldown + emergency override).
10. `LoggingSetupError` ≠ OSError.
11. propagate=False rpc logger pinned by test.
12. threadName في rpc format (R6-14).

**Sentry** (10):
13. Opt-in (DSN + flag).
14. 6-layer PII scrub.
15. `include_local_variables=False`.
16. Defensive scrubber wrapper.
17. Per-install 256-bit salt.
18. Skip `set_user` على salt failure.
19. `capture_exception` never crashes.
20. `KeyboardInterrupt` re-raised.
21. Free-text regex bound 256 chars.
22. Failed→initialized transition tripwire (KNOWN LIMITATION).

**Diagnostic** (8):
23. Transport-agnostic payload.
24. Path redaction longest-first + case-insensitive + idempotent.
25. `redact_text` public for UI.
26. Best-effort enrichment (silent skip).
27. No business data في payload.
28. Recursive walking.
29. Non-string preserved.
30. Idempotent redact.

**Metrics + Health** (8):
31. Lock-pair atomic snapshot (SRV-04).
32. No new counters (METR-INV-02).
33. Auth-gated.
34. Atomic init_error read (F-044).
35. Init error propagated to /rpc.
36. OpenMetrics-compatible.
37. Best-effort enrichment.
38. Init error propagation atomic.

**Excepthook** (3):
39. Two-stage chain (early + late capture).
40. `KeyboardInterrupt` preservation.
41. Sentry forward never crashes app.

**Audit + DR** (9):
42-50. Process-level safety + exit code 0/1 + no escape hatch + main.py NOT exempt + DR drill read-only + constant memory copy + WAL/SHM siblings + WAL checkpoint TRUNCATE + distinct DR exit codes.

**Total**: 50 invariants load-bearing — أكبر من Layer 06.

### الـ boundaries التي تُكسَر اليوم

من قراءتي:
1. **utils → server/modules** (FORBID-08) — `utils/diagnostic.py` imports `server.rpc_app` + `modules.api_client`.
2. **UI → utils.logger.LOG_PATH** (FORBID-10) — `settings_window.py:843-844` + `rpc_app.py:1403`.
3. **Communication file holds Logging concerns** — `_build_diagnostic_payload` + `_build_metrics_text` + `/health` في rpc_app.py.
4. **Database file emits Logging events** — `history_db.py` emits `AUDIT_LOG_FAILURE` + `DB_HEALTH_DEGRADED`.
5. **2-hook excepthook chain** — module-level + main-level.
6. **Logging consumes Configuration** — sentry_setup imports `local_settings`.
7. **dr_drill bypasses utils.logger** — intentional لكن inconsistent.
8. **DIAG-HTTPS mirror** — same concept, 2 places.

### أسئلتي المُعلَّقَة عن Layer 08

1. **هل `/diagnostic` + `/metrics` + `/health` تَنتقل لـ Logging-owned namespace في `future/`?** أم تَبقى في Communication transport-side؟ Manifest §4 entry حَول هذا — يَدخل Phase 3.
2. **`history_db.py` AUDIT_LOG_FAILURE ownership** — Manifest §4.1 (Governance، confirmed Batch 1+11) — يَدخل Phase 3 + Triangulation T1.
3. **DIAG-HTTPS removal pathway** — متى rogue caller يُحَدَّد؟ هل يَبقى open-ended forever؟ — يَدخل Phase 4.
4. **Sentry partial-state KNOWN LIMITATION** — هل يَدخل scope future أم يُؤجَّل؟ — يَدخل Phase 4.
5. **dr_drill standalone justified؟** هل ينتقل لـ utils.logger أم يَبقى مع basicConfig؟ — يَدخل Phase 4.
6. **Marker naming convention** — `Manifest §8` يَحدد. هل future سيُوَحِّد؟ — يَدخل Phase 4.
7. **Module-level globals → DI أم AppContext أم class؟** الـ "principle required" مَكتوب لكن الشكل التنفيذي مفتوح — يَدخل Phase 4.

### تَناقضات داخل current/ لاحظتُها

- **Conflict-3**: `12_known_issues_active.md §2.6` يَدّعي "single call في main.py" لكن يَقول "[يحتاج تحقق إضافي — قد يَكون call ثاني داخل _handle_first_run]". الـ self-doubt في تقرير current/ مَنطقي لكنه gap.
- **Conflict-4**: `01_overview.md §6` يقول "Standalone: rpc.log [يحتاج تحقق]" — gaps في توثيق current/ نفسه. يُدخل Phase 3 audit.

---

> **Layer 08 synthesis مَكتوبة.**

---

## Layer 02 — Database

### ما تَفعَله الطبقة فعلياً (من قراءَتي)

طبقة الـ persistence الأكبر في المشروع: **9,561 سطر** مُوَزَّعَة على 7 ملفات + 1 concurrency primitive:

**Engine** (`modules/database.py` — 3,760 سطر) يُغَطّي 8 مَسؤوليات في ملف واحد:
1. **Connection lifecycle**: `_ConnectionWrapper` مع `__getattr__` delegation للـ sqlite3 connection. `get_connection()` per-thread via `threading.local()`. `_all_connections` set لـ tracking + `_cleanup_dead_connections` كل 60s.
2. **Threading model**: per-thread connection (`check_same_thread=False`) + process-wide write lock. dead threads تَترك connections — تُنَظَّف دورياً.
3. **Timeouts**: `_resolve_connection_timeout` يَقرأ `DB_MAIN_THREAD_TIMEOUT` / `DB_BACKGROUND_TIMEOUT` من settings_db مع F-001 re-entrancy guard. تَأكَّدتُ من الكود (lines 201-217): الـ guard يَستخدم `_local.resolving_timeout` flag + lazy import لـ `settings_db`.
4. **Schema versioning**: `CURRENT_SCHEMA_VERSION = 24`. `initialize()` يَقرأ `PRAGMA user_version` ويُطَبِّق migrations تصاعدياً عبر `if version < N:` blocks. `_assert_migration_blocks_ascending` (R6-11) يَفحص الترتيب inspect.getsource — defensive عبر inspect.
5. **Atomic DDL**: `atomic_ddl_transaction` context manager — يُحَوِّل isolation_level=None ثم BEGIN IMMEDIATE صَريح. يَدعم `foreign_keys_off` للـ table renames. يَلتقط `BaseException` (حتى Ctrl+C).
6. **PRAGMAs/WAL**: `journal_mode=WAL`, `synchronous=NORMAL`, `foreign_keys=ON`, `wal_autocheckpoint=200` (aggressive من default 1000) + `db_wal_size_limit_bytes=64MB`.
7. **Full-text search**: `is_fts_available`, `fts_retry`, `rebuild_fts_index`. Fallback للـ LIKE لو FTS5 غير متوفر.
8. **Crash recovery**: `check_recovery_needed` يُسْتَدْعى **قبل** `initialize` (وإلا create_tables يَكتب على ملف فارغ ويَختم recovery signal). 4-layer F-005 atomic restore + sidecars-first ordering.

**Repositories** (5,417 LOC إجمالي):
- `cases_db.py` (2,404) — أكبر ملف، "fat repository": CRUD + Validation + Computed Fields + OCC + FTS retry orchestration. الكسر الأبرز.
- `column_meta_db.py` (1,155) — dynamic schema، يُغَيِّر physical schema (ALTER TABLE) من Repository.
- `history_db.py` (766) — audit + activity log + AUDIT_LOG_FAILURE event publisher.
- `settings_db.py` (684) — app_settings + colors + post-write hooks (HI-2).
- `status_db.py` (306) — status_meta.
- `mapping_db.py` (102) — mapping persistence.

**Concurrency primitive** (`utils/write_lock.py` — 384 سطر):
- RLock + `acquire(timeout=)` raises + `try_acquire(timeout)` returns bool + legacy path returns bool. **3 acquisition paths** = footgun.
- Lock chain صريح: `write_lock → cases_db._cycle_lock → cases_db._cache_lock → history_db._failure_lock → app_state._lock → database._lock`.
- `_TrackedLock` debug tracker opt-in via env var.

### ما تَفعَله بِشكل جيد (نقاط قوّة فعلية)

1. **4-layer atomic recovery (F-005)**: 4 invariants موثَّقة (entry-state on failure / validated-backup on success / no-external-connections / canonical-path-unreachable). sidecars-first ordering يَمنع stale WAL replay على restored DB. هذا engineering عميق — ليس «restore» بسيط بل state machine حقيقية.

2. **Soft-delete ecosystem كامل ومُتَّسِق**: tombstones `deleted_at IS NOT NULL` تَظهر بشكل موحَّد عبر:
   - كل query user-facing يَحقن `deleted_at IS NULL`.
   - partial unique index `WHERE deleted_at IS NULL`.
   - FTS AU trigger conditional `WHERE new.deleted_at IS NULL`.
   - 30-day Undo window.
   - audit `case_id_snapshot` يَنجو من hard delete.

3. **Optimistic concurrency control عبر version**: كل UPDATE يَفحص + يَزيد. lost updates مستحيلة. UI يَحمل version ويُمَرِّرها.

4. **All-or-nothing batch semantics**: `mark_notified_batch` rowcount mismatch → rollback كامل الـ batch. `import_writer` single BEGIN IMMEDIATE wrapping all batches (CR-01). audit failure → business operation rollback.

5. **Atomic DDL pattern (F-16)**: حلٌّ موَثَّق لـ Python sqlite3 default behavior (implicit COMMIT قبل DDL). isolation_level=None + BEGIN IMMEDIATE explicit. يَلتقط BaseException.

6. **fts_retry pattern (CF-01)**: rollback → rebuild → retry once + DB_HEALTH_DEGRADED event. centralized، يَتَجَنَّب duplication. شَكل clean من error recovery.

7. **F-017 atomic mapping snapshot**: `(mapping, generation)` يُلتَقط atomically تحت `_cache_lock` واحد. import_writer يَفحص `current_generation == capture_generation` قبل write. mismatch = abort loud. يَمنع silent stale writes.

8. **DB-07 compensating rollback**: لو `set_essential_role` فَشِل بَعد role change → snapshot يَستعيد role state للـ column + previous owner + retry rebuild بـ state القديم. column_meta + indexes يَبقيان in lock-step.

9. **Forward-only migrations مع R6-11 ordering check**: الـ 24 migrations مُتَتالية بدون rollback. `inspect.getsource()` يَفحص الترتيب defensively — يُحَذِّر لو developer أَضَافَ v20 بعد v18. هذا مَنع footgun "fresh-install-breaking".

10. **Tainted connection flag (Issue 004)**: لو PRAGMA حرج فَشِل في الاستعادة → connection mark `_tainted` → next `get_connection` يَستبدله. Self-healing pattern.

### الأخطاء والضعف الفعلي (لماذا تَستحق إعادة الكتابة)

#### 1. الـ Engine يَستهلك Repository (boundary violation عميق)

من قراءَتي للكود (lines 201-217): `_resolve_connection_timeout` يُستورد `settings_db.get_int` lazy. دائرة استيراد محتملة. تُحَلّ بـ:
- lazy import داخل الدالة.
- re-entrancy guard `_local.resolving_timeout` (F-001).

**هذا violates RULES §3 entry FORBID-05**: Engine → Repository (database.py → settings_db). الـ guard يَمنع infinite recursion، لكنه لا يُلغي الـ violation المعمارية. Manifest يَطلب: Configuration injects values into Engine عند initialize.

#### 2. الـ Engine يَقرأ Configuration عند كل اتصال

من الكود (lines 631-637): `database.get_connection` يَستورد `app_config.get` لـ WAL settings (`db_wal_size_limit_bytes`, `db_wal_autocheckpoint_pages`).

**violates FORBID-06**: Engine → app_config مباشرة. + I/O overhead في كل اتصال.

#### 3. Domain يَستورد Repository (logic.py → cases_db)

`modules/logic.py:42` يَستورد cases_db, settings_db. **violates DEP chain** (Business Logic → Database لكن مع import ضمني للـ implementation، لا للـ contract). يَجعَل testing logic بمعزل عن DB مستحيلاً.

#### 4. UI تَصِل إلى Repos مباشرة (7+ ملفات)

- `ui/redesign/main_window.py:42` → cases_db, history_db, file_manager, column_meta_db.
- `ui/redesign/import_window.py` → cases_db, column_meta_db, mapping_db.
- `ui/redesign/import_issue_inspector.py` → cases_db, column_meta_db.
- `ui/redesign/table_widget.py` → cases_db, column_meta_db.
- `ui/common_actions.py` → cases_db, history_db.
- `ui/settings_window.py` → settings_db, status_db, column_meta_db.

**violates FORBID-01 صَريحاً**: UI → cases_db / history_db / column_meta_db. هذا الكسر هو الذي **يَحتاج الـ `_RemoteModule` proxy + sys.modules monkey-patch لـ client mode**. لو الـ UI كانت تَستهلك Application Services فقط، client mode سيَعمل بدون monkey-patch.

#### 5. cases_db = "fat repository"

من preservation §8.7: يَخلط:
- CRUD (insert/update/delete).
- Validation (`_validate_case_fields`، `_normalize_deadline_fields`).
- Computed fields (`_build_enriched_cases` مع days_remaining + deadline_status).
- OCC (version checks).
- FTS retry orchestration.

5 مَسؤوليات في 2,404 سطر. Manifest يَطلب split إلى Repository + Domain Logic + Application Service.

#### 6. import_writer يَتجاوز cases_db.insert_case

`modules/import_writer.py` يَكتب مباشرة على `cases` عبر `get_connection()`. **violates FORBID-07**: import_writer → conn.execute(SQL مباشرة). يُكَرِّر validation + audit + fts_retry orchestration logic. لو cases_db.insert_case تَتَغَيَّر → import_writer يَفوت.

#### 7. Repository يُغَيِّر physical schema

`column_meta_db.add_column` يَفعَل `ALTER TABLE cases ADD COLUMN`. الـ formal migrations في `database.initialize` لا تَعرف. `CURRENT_SCHEMA_VERSION` لا يَزيد. Unique index + FTS triggers يَحتاجون rebuild.

في رأيي: schema-as-data approach مرونة عالية، لكن الكسر هنا عميق — الـ schema الفعلي للـ DB لا يُمكِن استنتاجه من initialize() وحدها. column_meta هو single source of truth بشكل مُسْتَقِل.

#### 8. ContextVars المُعَيَّنَة من Communication

`history_db.py:25` يُعرِّف `current_user: ContextVar`. `server/rpc_app.py middleware` يُعَيِّنها. **violates layering**: Repository يَعتمد على Communication لتَعيين context. لو يُستَدْعى history_db.log من غير-RPC path → default 'User' بصمت.

#### 9. Single global write_lock = bottleneck

كل write يَنتظر. لا concurrent writes حتى على tables مختلفة. `_quit_app` ينتظر حتى 30s.

correctness vs throughput trade-off مَقصود — لكن في future سيُحْتاج evaluate (DB engine يَدعم concurrent writes؟).

#### 10. SQLite + WAL على SMB = أداء ضعيف + corruption risk

WAL يَنمو ببطء على SMB. file lock contention. `wal_autocheckpoint=200` aggressive لكن مكلف على SMB. F-005 4-layer recovery يُعالج corruption بَعد crashes — but المشكلة الجذرية (file-on-share) لا تَحَلّ.

#### 11. Tests يَستخدمون :memory: — لا تَكشف SMB issues

production يَتعرَّض لـ scenarios لا يَشهدها أي test.

#### 12. 3 acquisition paths لـ write_lock

- `acquire(timeout=)` raises WriteLockTimeout.
- `try_acquire(timeout)` returns bool.
- legacy `write_lock.acquire(timeout=)` returns bool.

footgun موثَّق. F-11 documentation حاول، 4 callers ما زالوا legacy.

#### 13. _RemoteModule proxy = هش

`api_client._RemoteModule` يَحلّ محل sys.modules. proxy watchdog كل 30s. لو proxy "vanishes" → fatal dialog. **violates FORBID-09**: sys.modules monkey-patch.

#### 14. Lock chain يَمتد عبر طبقات

write_lock في utils، Repos في modules، database._lock في Engine. الـ ordering مُعتَمَد عبر طبقات. من preservation §2.2 + §7.4.

### التَحديات التي مَرّ بها المشروع (≥ 70 marker تاريخي)

أَستخرج أهم الأنماط من قراءَتي + preservation §10:

1. **WAL على force-kill → DB يَظهر فارغاً**: F-005 4-layer recovery.
2. **Recursion في initialize → ~1000 connections مَسرَّبة**: F-001 re-entrancy guard.
3. **OperationalError uncaught → thread يَعلق**: F-003.
4. **close_all لا يُغلق worker connections → WAL never truncated → corruption**: DB-09 (`check_same_thread=False`).
5. **DDL خارج transaction → implicit COMMIT يَكسر atomicity**: F-16 atomic_ddl_transaction.
6. **FTS rebuild يَشمل tombstones → search false positives**: DB-01.
7. **Audit row في tx منفصل → partial audit trail (legal compliance gap)**: DB-03/05/06 — audit في نفس tx، failure → rollback business operation.
8. **Validation snapshot غير atomic → import يَكتب في wrong columns**: F-017 atomic snapshot.
9. **role change بدون index rebuild → wrong query plans**: DB-07 + compensating rollback.
10. **DROP+CREATE FTS triggers بدون atomic → DB بدون triggers على failure**: BUG-05.
11. **mark_notified_batch بدون deleted_at filter → notifications لـ deleted cases**: F-011.
12. **rowcount حساب على مستوى batch فقط → partial mark on missing rows**: All-or-nothing rowcount check.
13. **Post-write hook يُؤجَّل عبر event_bus → scheduler يَقرأ stale cache**: HI-2 synchronous hooks.
14. **close_all قبل reopen → "Database is shutting down" forever**: F-12 reopen.
15. **`_TrackedLock` lock chain غير مُفَرَّض → ordering bugs غير مُكتَشَفة**: F-6 + debug tracker.
16. **Migration partially-landed → version advances بصمت**: Issue 010 atomic_ddl wrap.

كل bug = درس عميق. الـ pattern الـ load-bearing: «test pinned» + «marker comment in code» + «documented why».

### الـ invariants التي يَجِب أن تَحيا

من preservation §1-§7 + قراءَتي، أَستخرج 30 invariant load-bearing:

**Data integrity** (8):
1. Soft delete + 30-day Undo window.
2. Tombstones invisible في كل user-facing read.
3. Tombstones excluded من unique index.
4. Tombstones excluded من FTS.
5. Audit must survive hard delete (`case_id_snapshot`).
6. Audit row في نفس tx الـ business operation.
7. OCC عبر `version`.
8. All-or-nothing batch operations.

**Concurrency** (5):
9. Single shared write_lock (process-wide).
10. Canonical Lock Ordering Chain.
11. Cycle lock بين midnight reset والـ check cycle.
12. Cache invalidation under write_lock.
13. F-017 atomic mapping snapshot.

**Recovery** (7):
14. Crash detection قبل initialize.
15. Atomic restore (4-layer F-005).
16. Pre-migration auto-backup إجباري.
17. Pre-import backup إجباري (F-38).
18. WAL checkpoint TRUNCATE في close_all مع verification.
19. Integrity check قبل initialize.
20. DB-07 compensating rollback.

**Cross-cutting** (6):
21. Per-scope independence.
22. Cross-scope fail-closed.
23. STRICT status_name semantics.
24. SQL injection defenses (multiple layers).
25. Generation counters لـ stale-detection.
26. Failure tolerance في audit + cleanup.

**Business rules embedded** (4):
27. Duplicate detection 3-tuple per-scope.
28. Status validation rules.
29. Deadline normalization (shared).
30. Notification daily reset atomicity.

### الـ boundaries التي تُكسَر اليوم

من قراءَتي:
1. **Engine → Configuration** (FORBID-06).
2. **Engine → Repository (settings_db)** (FORBID-05).
3. **Domain → Repository** (logic.py → cases_db).
4. **UI → Repository مُباشَرَة** (FORBID-01).
5. **Repository → schema mutation** (column_meta_db ALTER TABLE).
6. **Repository يَخلط 5 مَسؤوليات** (cases_db).
7. **import_writer يَتجاوز cases_db** (FORBID-07).
8. **Repository → ContextVar مَعَيَّن من Communication**.
9. **Lock chain يَمتد عبر طبقات** (write_lock في utils, Repos في modules, _lock في Engine).
10. **Engine → event_bus** (مَقبول cross-cutting).

### أسئلتي المُعلَّقَة عن Layer 02

1. **هل cases_db سيُقَسَّم إلى Repository + Domain + Application Service في future؟** كيف سيَتَوَزَّع الـ 2,404 سطر؟ — Phase 4.
2. **Schema-as-data (column_meta) مقابل typed columns**: future يَحتفظ بالنَمط أم يُغَيِّر؟ Manifest §13.4 يَقول مفتوح. — Phase 4.
3. **هل الـ DB engine سيَبقى SQLite؟** هل الـ design يَفترض ذلك أم يَقبل abstraction؟ — Phase 4.
4. **Lock chain سيَنتقل كَما هو؟** أم يُسْتَبْدَل بـ async/coordinator pattern؟ — Phase 4.
5. **import_writer ownership**: Application Service يَدعم external transactions، أم يَبقى خارج Repository؟ Manifest §4 — Phase 3.
6. **history_db audit ownership** = Manifest §4.1 Governance (3-way split). كيف سيَتَوَزَّع في DB future + Logging future + caller layers؟ — Phase 4 + T1.
7. **Engine config injection**: Configuration سيُمَرِّر القيم عند initialize؟ كيف تَقتطع F-001 re-entrancy guard في future؟ — Phase 4 + T4.

### تَناقضات داخل current/ لاحظتُها

- **Conflict-5**: `21_known_issues_active §1.1` يَذكر settings_db.py:656 KNOWN LIMITATION لكنه يَقول "(يَحتاج قراءة لاحقة للسياق الكامل)". الـ tracker يُسَجِّل issue بدون قراءته كاملاً. هذا gap في current/.
- **Conflict-6**: `01_overview §4.5` يقول "Forward-only schema migrations ... لا توجد migrations نزولية". `21_known_issues_active §3.3` يَذكر "Forward-only migrations - لا rollback. backup هو الـ 'downgrade strategy'". متوافقان لكن ليس صَريحاً أن الـ rollback strategy = backup. هذا «implicit contract».

---

> **Layer 02 synthesis مَكتوبة.**

---

## Layer 03 — Business Logic

### ما تَفعَله الطبقة فعلياً (من قراءَتي)

طبقة قواعد الأعمال + المُنَسِّق الزمني للإشعارات. مُوَزَّعَة على 5 ملفات (~2,300 سطر تقريباً):

1. **`utils/deadline_status.py`** (139 سطر) — الـ purest module:
   - `DeadlineStatus` enum 5-state (`NA / EXPIRED / DANGER / WARNING / SAFE`).
   - `classify(days, is_na, danger_threshold, alert_threshold)` — pure function.
   - 0 dependencies (stdlib only).
   - clamp invariants: alert >= 0, danger >= 0, danger < alert (مع collapse to `danger=0` لو `alert==0`).
   - inconsistency detection (CLI-07): `is_na=True + days != None` → WARN log + dedup.

2. **`utils/date_utils.py`** (811 سطر) — defensive parsing module:
   - `to_date(value) → date | None` — never raises على garbage.
   - 12+ formats: ISO, European numeric, two-digit year, named months (English + Arabic), ordinals, Excel serial numbers, pandas Timestamp/NaT.
   - Arabic-Indic / Persian digits + NBSP + prefixed strings.
   - DD/MM/YYYY policy explicit (no MM/DD).
   - F-039 Excel serial: median heuristic.
   - 3-tier time conventions: UTC events, local "today", julianday retention.
   - Issue 012: DST-safe filenames (`utc_filename_stamp`).

3. **`utils/colors.py`** (194 سطر) — DI pattern keeper:
   - `_DEFAULTS`: per-status hex strings.
   - Double-Check Locking cache.
   - `set_settings_reader(fn)` — DI keeps utils/ framework-independent.
   - subscribes `SETTINGS_CHANGED`.
   - `get_row_color(status)` never returns None (DEFAULTS fallback).

4. **`modules/logic.py`** (1,029 سطر) — الـ monolith، يَخلط 4 مَسؤوليات:
   - **Pure rule**: `_should_notify(status, thresholds)` → bool.
   - **Threshold caching**: `_cached_thresholds` + generation guard + 3-attempt retry + 30s back-off + DB fallback.
   - **Dead-letter management**: in-memory `_dead_letter: set[int]` + `notification_dead_letter` table (v22) + persist lock + delivery confirmation pattern.
   - **Cycle orchestration**: `run_check_cycle(queue)` → `get_cases_to_notify(queue)` → `_run_cycle_locked` (acquire write_lock → cycle_lock → fetch → classify → mark → put_nowait → handle queue.Full → midnight reset).

5. **`utils/setting_keys.py`** يَحوي business constants (`DEFAULT_ALERT_THRESHOLD_DAYS=30`, `DEFAULT_DANGER_THRESHOLD_DAYS=7`, `DEAD_LETTER_MAX=10000`) — توضيع غير معماري للـ business constants في cross-cutting module.

### ما تَفعَله بِشكل جيد (نقاط قوّة فعلية)

1. **3 ملفات pure ليست لها dependencies على المشروع**: `deadline_status.py` (stdlib only)، `date_utils.py` (stdlib + optional pandas)، `colors.py` (stdlib + DI). هذه role models لـ "Closed by Default" + "no project imports" pattern.

2. **DB-first ordering في cycle = no double notification invariant**: `mark_notified_batch (DB first) → queue.put_nowait (Queue second)`. الـ logic القَوي وَراء هذا: worst case = "delayed by one cycle" (acceptable). الـ inverse (Queue first then DB) = "double notification" (unacceptable). هذا واحد من أَنظف design decisions في المشروع.

3. **Lock ordering: write_lock → cycle_lock (F-001)**: الـ inverse مَكسور (deadlock مع `_daily_reset` / `atomic_reset_notified`). الـ ordering معبَّر عنه في الكود + اختبارات.

4. **EXPIRED unlimited by design (audit 2026-04-19)**: قرار مُتَعَمَّد + موَثَّق في docstring. user-facing contract = "nag every day until I act". 3 ways to silence (turn off `notify_expired`, disable monitoring, delete case). "Grace window" REJECTED + reasoning. هذا حسم clear للـ ambiguity.

5. **Dead-letter 3-tier persistence**:
   - in-memory set (immediate retry).
   - DB table v22 (cross-process restart).
   - separate persist lock (LGC-01).
   - delivery confirmation pattern (CLI-06): drain in-memory → process → `_dead_letter_persist_remove(confirmed)` AFTER commit.
   - Reset post-commit (H-1): لو commit raises → ids retained.

6. **Threshold cache مع 5 طبقات حماية**:
   - cache check.
   - generation guard (compare with `settings_db.get_generation()`).
   - 3-attempt retry لو unstable mid-read.
   - DB fallback للـ defaults لو DB فَشِل.
   - 30s back-off لو retry يَفشل تكرارياً.

7. **Midnight crossing detection (F-03)**: `cycle_date` snapshot + post-fetch comparison → discard stale candidates. يُعالج edge case "cycle بَدأ قبل midnight، انتهى بَعدها".

8. **Defensive date parsing**: 12+ formats supported، never raises على garbage، Arabic + English months، Excel serial. `to_date` يَحفظ caller من crash مهما كانت input quality.

### الأخطاء والضعف الفعلي (لماذا تَستحق إعادة الكتابة)

#### 1. logic.py monolithic مع 4 مَسؤوليات مَخلوطَة

1,029 سطر يَخلط:
- Pure rules (`_should_notify`).
- Threshold caching (DB-aware).
- Dead-letter (DB-persisted).
- Cycle orchestration (write_lock، cycle_lock).

في rewrite أنقى: rules مُنفصلة عن orchestration. `_should_notify` فقط = pure rule.

#### 2. Domain ← Repository (ثلاث violations مُتَكامِلَة)

من قراءَتي:
- `logic.py:42`: `from modules import cases_db, settings_db` — Domain ← Repository.
- `logic.py:133, 153, 182`: `from modules import database` — Domain ← Engine (أعمق من Repository).
- `logic.acquire_cycle_lock()`: Domain يَعرف عن Repository internal lock.

هذا violates dependency direction (RULES §2.1): Domain يَجب يَكون pure. لو يَستهلك persistence، يَستهلك عبر contract، لا via direct imports.

#### 3. Circular dependency cases_db ↔ logic

`cases_db._build_enriched_cases:1194` يُستورد `logic._get_thresholds` lazy. `logic._run_cycle_locked` يَستورد `cases_db.get_all_with_status, mark_notified_batch, acquire_cycle_lock` direct. الـ M-01 cache مُشتَرَك.

testing complexity: لو تُريد mock cases_db في logic test، لازم تَتَعامل مع lazy import → import order subtle.

#### 4. BL يَكتب SQL مباشرة (Schema awareness)

`logic.py` يَكتب `INSERT OR IGNORE INTO notification_dead_letter` + `DELETE FROM notification_dead_letter`. هذا violates FORBID-07 (وإن كان للـ persistence لـ BL state، لا للـ business data).

#### 5. Domain rules مُمَزَّقَة عبر الطبقات

Validation rules + computed fields لـ cases:
- `cases_db._validate_case_fields` (Repository، lines 150-189).
- `cases_db._normalize_deadline_fields` (Repository).
- `cases_db._build_enriched_cases` (Repository، days_remaining + deadline_status computed).
- `import_validator` (Services، input rules).
- `record_form._validate_fields` (UI level).
- `database` (CHECK constraints).
- `logic.classify` (BL).

نفس الـ rules تَتَكَرَّر أو تَتَكامل بشكل ضمني. **مالك واحد للـ rule** غائب.

#### 6. Module-level globals

من preservation §3.4:
- `_cached_thresholds` (logic).
- `_dead_letter` (logic).
- `_INCONSISTENCY_SEEN` (logic).
- `_settings_reader` (colors — DI factory).

testing يَحتاج setup/teardown. violates principle of "scoped state".

#### 7. Hidden cross-layer contracts

من preservation §3.5:
- F-011 mark_notified_batch raises (silent contract).
- Lock ordering write_lock → cycle_lock.
- Reset chain: atomic_reset_notified → reset_dead_letter ordering.
- M-01 generation guard contract.
- HI-2 post-write hook (settings_db → logic).

كلها comments في الكود + tests pinned. لكن لا Protocol typed.

#### 8. Threshold cache في BL لكنه infrastructure concern

caching = infrastructure. لكنه في `logic.py` لأنه قريب من classify rules. الكسر هنا concept: cache lifecycle لا يَجب أن يَكون مَملوك من Domain.

#### 9. notification_dead_letter table ownership

من preservation §3.7:
- schema لـ BL state في DB.
- BL يَكتب SQL مباشرة.
- لكن مَن يَملك الـ persistence concern؟ Domain أم Engine?

#### 10. No type-safety

من preservation §3.8:
- Time conventions documented في docstring فقط (UTC events، local dates، julianday — كلها text).
- `classify` accepts `int | None`, `bool` دون wrapper types.
- Threshold dict 4 keys hardcoded.
- 5-status enum hardcoded.

الـ NewType، Literal، typed dataclasses غير مُسْتَخدَمَة.

#### 11. Hardcoded configurations

- Arabic month names (نيسان، أبريل، إلخ) في date_utils.
- Two-digit year cutoff (1970/2069).
- 5-status enum.
- 4-key threshold snapshot.
- prefix patterns في clean_deadline ("Due:"، "NEW DEADLINE:").

#### 12. Coarse cycle granularity

- Schedule-driven only (no event-driven).
- Single notification queue (CR-03 bounded).
- Cycle lock contention (1 cycle at a time).
- No multi-server coordination.

### التَحديات التي مَرّ بها المشروع

1. **Double notification race**: pre-fix كان queue→DB. حَلّ DB→queue + dead-letter + all-or-nothing batch + added_ids set. الدرس: «order matters حين فَشِل partial، لا حين نَجاح».

2. **Deadlock بين cycle و daily reset**: pre-fix lock order كان inverse. F-001 fixed: write_lock outer → cycle_lock inner.

3. **Cycle straddling midnight**: pre-fix، cycle بَدأ قبل midnight يَكتب marks بعد midnight → wrong day. F-03 cycle_date snapshot + post-fetch comparison.

4. **Threshold cache stale**: pre-fix cache infinite. M-01 generation guard. لكن DB-first hook (HI-2) أَهم — synchronous بدلاً من event_bus async — لِسد window.

5. **EXPIRED grace window proposal**: REJECTED مع reasoning كامل. user-facing contract preserved.

6. **DD/MM ambiguity**: explicit policy. silent (no warning للـ user). tripwire: لو reports unexpected → DO NOT switch silently.

7. **Excel serial number heuristic (F-039)**: pre-fix كان يُحَدِّد by guess. median heuristic added.

8. **Inconsistency detection bound (CLI-07)**: pre-fix INCONSISTENCY_SEEN unbounded. dedup added.

### الـ invariants التي يَجِب أن تَحيا

من preservation §1 + قراءَتي:

**Pure classify** (3):
1. Same inputs → same output.
2. Threshold clamp invariants.
3. Inconsistency detection (CLI-07) bounded.

**Cycle invariants** (7):
4. No double notification (DB-first + all-or-nothing + dead-letter).
5. Lock ordering write_lock → cycle_lock.
6. Skip cycle on recoverable error (don't trip breaker).
7. Cycle straddling midnight (F-03).
8. Reset chain idempotency.
9. SCH-01 idempotent guard (LAST_RESET_DATE inside BEGIN IMMEDIATE).
10. Tombstones excluded from reset.

**Dead-letter** (8):
11. In-memory + persisted hybrid.
12. Survives process restart.
13. Bounded set (DEAD_LETTER_MAX).
14. Partial fill on near-capacity (HI-3).
15. Separate persist lock (LGC-01).
16. Delivery confirmation pattern (CLI-06).
17. Reset post-commit (H-1).
18. Re-add only qualifying ids on no-candidates path (F-006).

**Threshold cache** (6):
19. Generation guard.
20. Atomic snapshot 3-attempt retry.
21. Self-heal on drift.
22. 30-second back-off on failures (L-4).
23. Extreme fallback to defaults.
24. Synchronous post-write hook (HI-2) primary path.

**EXPIRED unlimited** (1):
25. Explicit user-facing contract (3 ways to silence).

**Date conventions** (4):
26. DD/MM/YYYY policy explicit + silent.
27. UTC events / local "today" / julianday retention.
28. DST-safe filenames.
29. Defensive date parsing never raises.

**Color cache** (3):
30. Hot render path no generation probe (cosmetic).
31. Never returns None.
32. DI keeps utils/ framework-independent.

**Total**: 32 invariants load-bearing.

### الـ boundaries التي تُكسَر اليوم

من قراءَتي:
1. **logic ← cases_db** (FORBID-equivalent: Domain → Repository).
2. **logic ← settings_db** (Domain → Repository).
3. **logic ← database** (Domain → Engine).
4. **logic ← cases_db._cycle_lock** (Domain → Repository internal).
5. **cases_db ← logic._get_thresholds** (circular).
6. **cases_db._validate_case_fields** = validation rules في Repository (يَجب في BL).
7. **Business constants في `utils/setting_keys`** (misplaced).

### أسئلتي المُعلَّقَة عن Layer 03

1. **هل `_should_notify` فقط (pure rule) سيَنفصل في Domain layer pure**، والـ orchestration + caching + dead-letter سَتَخرج لـ Application Service (Services & Jobs)؟ — Phase 4.
2. **mark_notified_batch contract: F-011 يَنتقل كَ Protocol صَريح؟** أم يَبقى comment + test? — Phase 4.
3. **Threshold cache ownership**: BL أم Configuration أم Cross-Cutting (caching primitive)? — Phase 4.
4. **Dead-letter persistence**: BL يَملك intent، Engine يَملك schema. كيف يَتَوَزَّع في future? — Phase 4.
5. **EXPIRED policy** هل يَنتقل بشَكله الحالي بدون استثناء؟ Manifest §6 يَذكر anti-patterns لكن EXPIRED policy ليس واحداً منها — Phase 3.
6. **DD/MM/YYYY** silent policy — هل يَنتقل بدون warning للـ user؟ أم future سيُضيف UI hint? — Phase 4.
7. **Cross-layer contracts (F-011, F-001, M-01, HI-2)** — هل يَنتقلون كـ explicit Protocol/typed contracts? أم comment-only? — Phase 4 + Q10 (testability).

### تَناقضات داخل current/ لاحظتُها

- **Conflict-7**: `01_overview §6` يَذكر `cycle_lock` كـ "acceptable cross-cutting" لكن `10_boundary_violations §3.3` يَقول "Domain يَعرف عن Repository internal lock — coupling tight". متناقضان في تَقييم الـ severity.
- **Conflict-8**: `15_preservation §0` يَذكر threshold cache كـ "circular bidirectional — مُلكية مُشتَرَكة". لكن § 3.6 يَقول "مرشح للحسم — shared cache قد يَنتقل لطبقة مُسْتَقِلَّة". الـ shared ownership = توصيف، لا توصية. متَّفق مع IDEA.md philosophy.

---

> **Layer 03 synthesis مَكتوبة.**

---

## Layer 05 — Services & Jobs

### ما تَفعَله الطبقة فعلياً (من قراءَتي)

طبقة الـ "doing layer" — أكبر طبقة وظيفياً، تَحوي 9 services + 9 background jobs + 1 cron + 1 startup. **~5,400 سطر** في 4 ملفات monolithic + ~1,500 سطر في 7 ملفات أصغر = ~7,000 سطر إجمالي.

**Background Jobs (9 + cron + startup)** عبر `APScheduler BackgroundScheduler`:
1. `check_cycle` — `run_protected_cycle → CircuitBreaker → logic.run_check_cycle`.
2. `health_check` — suspend detection (7260s) + threshold log.
3. `auto_backup` — WAL backup + UTC stamp + secondary copy (R4-14).
4. `staging_cleanup` — `upload_staging.cleanup_orphans`.
5. `change_log_heartbeat` — `rpc_app.record_change('heartbeat')` (R5-4، 5-min).
6. `db_optimize` — `database.optimize_database` (PRAGMA optimize، not VACUUM).
7. `history_cleanup` — `history_db.cleanup_old_records`.
8. `purge_deletions` — `cases_db.purge_old_deletions` + folder delete + reconciliation (Patch 1 #20).
9. `disk_usage_check` — 20%/5% WARN/CRITICAL thresholds.
+ `midnight_reset` cron (00:05 local).
+ `NOTIFY_STARTUP` one-shot (per-day dedup).

**Services** (composite operations):

1. **`modules/scheduler.py`** (1,405 سطر) — orchestrator + breaker integration:
   - `run_protected_cycle()` → check breaker → acquire write_lock + cycle_lock → `logic.run_check_cycle` → update breaker.
   - F-31 lock snapshot: `_run_cycle_lock` snapshot locally per cycle (concurrent stop()/init() rebinding آمن).
   - reschedule budget + decay (5 + 1/hour).
   - Batch 10 AuthenticationError bypass (لا تُحْسَب failure للـ breaker).
   - CLI-15 explicit localzone للـ midnight cron.
   - CLI-05 catch-up DATE job (suspend-detect → one-shot).

2. **`modules/notifier.py`** — modal notification dispatch:
   - Singleton guard (F-001 + NTF-02 + CLI-13 sentinel pattern).
   - QDialog creation MUST be main thread (G-7 invariant).
   - F-006 per-row column resolution (cross-workspace cases).
   - Per-PC opt-out (R3-6).
   - F-033 topmost flag relax (5s after show، wrap setWindowFlags في RuntimeError guard).

3. **`modules/case_service.py`** — multi-step Save:
   - DB row authoritative — file failure does NOT roll back row.
   - F-21: batch all file column writes في single update_case.
   - F-22: read real version من inserted row.
   - CR-3 file-spec chain version threading.
   - CLI-14 / CAS-01 compensating delete على DB update failure.
   - CLI-07 auto-clear deadline لو exp_date_is_na=True.

4. **`modules/excel_importer.py`** — Stage 1 (read):
   - `_count_rows_lightweight` reject xlsx-bomb (CLI-10).
   - Memory budget 500 MB (F-37 / CLI-10).
   - F-37 formula scrubbing.
   - F-09 / CLI-09 file handle pattern.
   - **ZERO project imports** — pandas + openpyxl only. Role model.

5. **`modules/import_validator.py`** (853 سطر) — Stage 2 (validate):
   - F-017 atomic snapshot: `(mapping, generation)` تحت cache_lock.
   - F-30 origin namespace ('existing' vs 'incoming').
   - F-21 _row_num pre-stamp.
   - CLI-21 placeholder surface ('TBD'، 'pending'، 'N/A').
   - F-005 scope-aware (essential roles + duplicate keys + metadata read from TARGET workspace).
   - **No DB writes** — pure validation. Role model.

6. **`modules/import_writer.py`** (1,214 سطر) — Stage 3 (atomic write):
   - **CR-01**: single BEGIN IMMEDIATE wraps ALL batches.
   - F-038 backup two-layer (BACKUPS_DIR primary + %TEMP% fallback، fail-fast on both).
   - F-017 / IMP-02 verify generation == report.cache_generation.
   - F-018 hardening (AND deleted_at IS NULL على UPDATE).
   - F-013 freeze dict iteration order.
   - H-6 + IW-01 deferred column_meta updates (AFTER commit).
   - **KNOWN LIMITATION**: caller publishes Events.IMPORT_COMPLETED، not import_writer.

7. **`modules/excel_exporter.py`** — Excel export:
   - Atomic: tmp + os.replace + retry (PermissionError 0.1/0.2/0.4s).
   - Batch 08 / Snake.md 7.24 + ASC-01 + F-014: formula-injection defense (invisible Unicode prefixes mapped to None).
   - EXP-01 sort by display_order.
   - F-015 columns from column_meta.

8. **`modules/ical_exporter.py`** — RFC 5545 .ics:
   - VEVENT per future deadline (CLI-08 local-today).
   - VALARM trigger -P1D.
   - UID = scope + content hash (Batch 08 / Snake.md 7.8 + ICAL-01).
   - UTF-8 byte-fold (Batch 08 / Snake.md 7.7 + CLI-20).
   - Atomic write.

9. **`modules/file_manager.py`** — per-case folders:
   - FM-01 folder cache (avoid SMB round-trips) + lock + FB-002 invalidation.
   - copy_files: sanitize + size check (50MB) + path length (240 chars) + duplicate handling (foo_1..foo_5 then uuid، Batch 08 / Snake.md 7.21).
   - BUG-07 / CLI-12 / FM-02 atomic copy (.tmp + os.replace + retry).
   - Issue 016 SMB retry (3 attempts × 0.2/0.4/0.8s).
   - F-028 5-min age guard على cleanup.

10. **`utils/upload_staging.py`** (2,095 سطر) — file-transfer service shared with Communication:
    - **Phase 4 atomic quarantine**: `.inprogress_<uuid>` → write marker → atomic rename to final.
    - **F-011 heartbeat-protected lock marker** (60s mtime bump). cleanup_orphans Category-2 لا يَنتهك uploads نشطة. **KNOWN LIMITATION**: heartbeat = MITIGATION، NOT correctness invariant. tripwire documented.
    - **F-009 wall-clock + grace + flag**: `_promotion_done` Event distinguishes "rename never happened" vs "rename succeeded after timeout".
    - cleanup_orphans 2 categories: `.inprogress_<uuid>` older than 60s + `<uuid>/` where marker mtime > 3600s.

11. **`utils/circuit_breaker.py`** — Reliability primitive (touched-by، not owned):
    - 3-state: CLOSED (5 failures) → OPEN (300s) → HALF_OPEN → CLOSED.
    - CB-01 invariant: `count >= max ⇔ opened_at is not None`.
    - Dual-clock (Batch 07 / Snake.md 6.18): wall + monotonic للـ NTP backward step protection.
    - H-3 atomic snapshot_and_try_reset.
    - callbacks outside lock.
    - **ZERO project imports** — pure threading + time + logging. Role model.

### ما تَفعَله بِشكل جيد (نقاط قوّة فعلية)

1. **5 ملفات role models بدون coupling**: `circuit_breaker` (pure)، `excel_importer` (zero project imports)، `import_validator` (no DB writes)، `ical_exporter` (clean utility)، `case_service` (no module-level globals — DI style). هذه تُظْهِر أن الكتابة النَظيفة ممكنة في هذا المشروع.

2. **Atomic import (CR-01) من أَقوى patterns في المشروع**: backup BEFORE transaction → BEGIN IMMEDIATE → all batches → COMMIT. لو cancel: ROLLBACK + return (0,0,0,0) — DB intact. لو فَشِل: ROLLBACK + backup احتياطي.

3. **Atomic file copy patterns مُتَّسِقَة**: tmp + os.replace + retry repeated في 5 services (excel_exporter, ical_exporter, file_manager, upload_staging, import_writer).

4. **Phase 4 atomic quarantine في upload_staging**: `.inprogress_<uuid>` كَ "buffer state" — لا dir final يَكون موجود بدون marker. atomic rename يَخدم "all-or-nothing visibility".

5. **F-009 promotion done flag**: distinguishes "rename never happened" vs "rename succeeded after timeout" — flag-based wall-clock + monotonic. حلٌّ ذكي لـ ambiguity في timeout-then-success scenarios.

6. **Compensating delete (CLI-14 / CAS-01)**: لو file copy succeeds + DB update fails → orphan files deleted + warnings surface. clean rollback semantics.

7. **F-21 batched file column writes**: file specs → single update_case، يَتَجَنَّب OCC retries على كل file. perform optimization مَعَ correctness preserve.

8. **Notification singleton sentinel (F-001 / NTF-02 / CLI-13)**: closes TOCTOU على `_active_window`. `finished.connect()` BEFORE assignment — صَريح بترتيب الـ ops.

9. **Circuit breaker dual-clock**: monotonic + wall-clock معاً لـ NTP backward step protection. CB-01 invariant مكتوب: `count >= max ⇔ opened_at is not None`.

10. **xlsx-bomb defense (CLI-10)**: lightweight row-count probe BEFORE pd.read_excel. memory budget 500MB. يَمنع DoS عبر Excel zip-bomb.

11. **9 jobs مع clear separation**: notification / maintenance / health / file. كل job له API واضح + tier explicit.

12. **Patch 1 #20 atomic purge**: write_lock يُعقد عبر **كلا** DB purge **و** folder delete. F-014 reconciliation post-lock للـ orphans. cross-layer atomicity.

### الأخطاء والضعف الفعلي (لماذا تَستحق إعادة الكتابة)

#### 1. Boundary violations جوهرية (3 من Manifest §3 مباشرة)

من قراءَتي:

- **`scheduler.py:131-142`**: `from modules import tray; tray.show_balloon(...)` — **violates FORBID-03**: Scheduler → tray.show_balloon. الـ Manifest §3 entry: «Scheduler emits trigger، Communication owns transport». الحل المتوقع: event_bus.publish → tray subscribes.
- **`scheduler.py:441-443`**: `from server import rpc_app; rpc_app.record_change('heartbeat', {...})` — **violates FORBID-04**: Scheduler → rpc_app.record_change(heartbeat) مباشرة. الحل: Scheduler emits trigger؛ Communication owns transport.
- **`notifier.py`**: `from PyQt6.QtWidgets import QDialog` — **violates FORBID-02**: Service → QDialog. الـ Manifest يَطلب: Service → event / UI adapter.
- **`import_writer.py`**: `from modules import database; conn.execute("BEGIN IMMEDIATE")` — **violates FORBID-07**: import_writer → conn.execute(SQL مباشرة). الحل: Repository contract / Application Service.
- **`import_writer.py`**: `from modules.cases_db import _ALLOWED_CASE_FIELDS` — leaky abstraction (private API consumption).

**هذه 5 forbidden direct calls حقيقية**. Manifest §3 يَنُص عليها صَريحاً. future لازم يُغلِقها كلها.

#### 2. 4 ملفات monolithic (~5,400 سطر total)

- `scheduler.py` (1,405).
- `upload_staging.py` (2,095).
- `import_writer.py` (1,214).
- `import_validator.py` (853).

الـ "fat layer" anti-pattern. كل ملف يَخلط 3+ concerns.

#### 3. ~15 locks موَزَّعَة عبر الطبقة

- scheduler: ~5 locks.
- upload_staging: ~5 locks.
- file_manager: 1 (folder cache).
- notifier: 1 (active_window).
- case_service: 0.
- import pipeline: minimal.

lock-ordering analysis cross-file مُتَطَلَّب. الـ canonical chain (Layer 02) لا يَشمل كلها.

#### 4. ~20 module-level globals في scheduler

testing requires extensive setup/teardown. globals authoritative state — anti-pattern مُتَكَرِّر.

#### 5. Hidden cross-layer contracts (≥ 11)

من boundary_violations §4.3:
- F-12 main-thread atomic_reset_notified.
- R3-5 backup write_lock prohibition (comment-only).
- R5-4 heartbeat scheduler→rpc_app.
- F-014 reconciliation post-purge.
- F-017 generation guard between validate + write.
- F-018 tombstone AND deleted_at IS NULL.
- F-021 batched file column writes.
- F-022 real version read.
- F-011 heartbeat-as-mitigation (KNOWN LIMITATION).
- IW-01 deferred meta on zero-row commit.
- KNOWN LIMITATION: caller publishes IMPORT_COMPLETED.

كلها comments أو docstrings. invariants غير enforceable بـ static analysis.

#### 6. F-011 heartbeat-as-mitigation tripwire

upload_staging.py:1701-1707:
> "Heartbeat is cleanup-race MITIGATION، NOT correctness invariant. Any future bypass MUST inherit heartbeat."

هذا KNOWN LIMITATION صَريح. الـ heartbeat يُخَفِّف race بين upload running و cleanup_orphans، لكنه ليس correctness guarantee. لو future يُغَيِّر heartbeat بدون بديل صحيح → race يَعود.

#### 7. Multiple ad-hoc retry/backoff (لا shared primitive)

- scheduler: reschedule budget + decay (5 + 1/hour).
- file_manager: SMB retry (3 × 0.2/0.4/0.8).
- upload_staging: SMB retry (3 × 0.1/0.3).
- excel_exporter: replace retry (3 × 0.1/0.2/0.4).
- ical_exporter: replace retry (3 × 0.1/0.2/0.3).
- import_writer: FTS5 trigger retry (1).

6 ad-hoc retry implementations. Manifest §4.2 (Reliability primitives) قد يُوَحِّدها.

#### 8. Hardcoded thresholds (15+)

- 5 failures / 300s breaker.
- 7260s suspend detect.
- 20%/5% disk thresholds.
- 30 days retention.
- 50 files per case.
- 50 MB file size.
- 100 MB folder size.
- 240 chars path length.
- 5 sequential probes + uuid.
- 300s orphan age guard.
- 75 octets RFC 5545 line fold.
- 500 MB import memory budget.
- 1000 default batch size.
- 200,000 max rows.
- 500ms promotion grace.
- 60s heartbeat interval.
- 100 pending orphans cap.
- 45s drain min age.

كثير منها configurable عبر app_config، البعض hardcoded. لا centralized policy.

#### 9. AUDIT_LOG_FAILURE no dedup

من preservation §7. event يُنشَر بدون atomic latch — يُمكِن emit مَتَكَرَّر.

#### 10. F-37b cached formula values silently accepted

من preservation §7. xlsx مَع cached formula values قَد يُسَلَّم كَ data بدون warning. KNOWN LIMITATION.

#### 11. Scheduler-tray UI direct call

`scheduler.py:131-142` يُكَرِّر #1 لكنه أيضاً anti-pattern معماري: Service يَعرف عن UI implementation. لو UI = QtTray = `from modules import tray`، لو UI = web → كل scheduler refactor.

#### 12. KNOWN: assumed proxy install (excel_exporter)

`excel_exporter.py:283-288` يَفترض cases_db و column_meta_db proxy installation complete BEFORE export invoked. cross-layer assumption (api_client monkey-patch timing).

#### 13. import_writer caller publishes IMPORT_COMPLETED

KNOWN LIMITATION: import_writer لا يَنشُر `Events.IMPORT_COMPLETED`. الـ caller responsible. hidden contract.

### التَحديات التي مَرّ بها المشروع (~80 marker)

أنماط من قراءَتي:

1. **Atomic import discovered through partial-write disasters**: pre-fix كان batch-by-batch commit. CR-01 single BEGIN IMMEDIATE وَلَّد من partial-import scenarios.
2. **Generation check (F-017)**: pre-fix، validator يَلتقط mapping، writer يَستخدمها بَعد metadata change → wrong column writes. F-017 atomic snapshot في validator + verify في writer = race blocked.
3. **F-022 real version**: pre-fix كان يُحَدَّد version=1 (hardcoded). لو insert مع OCC retry → wrong starting version. F-22 read from inserted row.
4. **F-21 batched file writes**: pre-fix كان each file → individual update_case → OCC retry per file → cumulative latency. F-21 single batch.
5. **CLI-14 compensating delete**: pre-fix، file copy succeed + DB update fail → orphan files (disk usage growth). CLI-14 cleanup + warning surface.
6. **F-001 sentinel pattern**: pre-fix، 2 callers concurrent → both create QDialog → 2 dialogs visible. sentinel + connect-before-assign closes TOCTOU.
7. **G-7 main-thread invariant**: PyQt6 QDialog لا يَعمل من غير-main thread. enforce في notifier.
8. **F-009 wall-clock + grace + flag**: pre-fix، rename timeout → caller assumes failure → cleanup deletes. لكن rename succeeded just slow → file gone. flag-based distinguishes "succeeded slow" vs "failed".
9. **F-011 heartbeat**: pre-fix، long upload (10 min) → cleanup_orphans يَحذف marker (older than 60s). heartbeat bumps mtime every 60s → marker stays fresh. مَخفَّف لكن KNOWN LIMITATION.
10. **xlsx-bomb (CLI-10)**: pre-fix، pd.read_excel على zip-bomb → 8GB memory. lightweight probe rejects.
11. **CB-01 dual-clock**: pre-fix، single wall clock → NTP step backward → breaker thinks cooldown expired. dual-clock (wall + monotonic) → both must agree.
12. **Patch 1 #20 atomic purge**: pre-fix، DB purge committed → folder delete fail → orphan folders. write_lock spans both ops + reconciliation.
13. **CLI-15 explicit localzone**: pre-fix، midnight cron uses UTC → fires at wrong time after TZ change. explicit local zone.
14. **CLI-05 catch-up**: pre-fix، suspend detected inline → executor slot competition. one-shot DATE job avoids.
15. **Batch 10 AuthenticationError bypass**: pre-fix، auth fail → counted as breaker failure → breaker opens. but auth = config error، not transient. bypass.

### الـ invariants التي يَجِب أن تَحيا (≥ 35)

من قراءَتي + preservation. أَختار الـ load-bearing:

**Scheduler** (8):
1. F-31 lock snapshot per cycle.
2. R3-5 backup write_lock prohibition.
3. R5-4 heartbeat 5-min interval.
4. CLI-15 explicit localzone للـ midnight cron.
5. CLI-05 catch-up DATE job (not inline).
6. Batch 10 AuthenticationError bypass.
7. Patch 1 #20 atomic purge (write_lock spans both DB + folder).
8. Disk thresholds 20%/5% (CRITICAL re-emits every tick).

**Notifier** (4):
9. F-001 / NTF-02 / CLI-13 sentinel singleton.
10. G-7 main-thread invariant.
11. F-006 per-row column resolution.
12. R3-6 per-PC opt-out.

**Case Service** (5):
13. DB row authoritative (file failure no rollback).
14. F-21 batched file column writes.
15. F-22 real version read.
16. CR-3 file-spec chain version threading.
17. CLI-14 / CAS-01 compensating delete.

**Import Pipeline** (8):
18. CR-01 atomic import (single BEGIN IMMEDIATE).
19. F-017 atomic snapshot في validator.
20. IMP-02 generation verify في writer.
21. F-018 AND deleted_at IS NULL.
22. F-021 _row_num pre-stamp.
23. F-038 backup two-layer.
24. H-6 / IW-01 deferred column_meta.
25. F-005 scope-aware (target workspace).

**Exports** (4):
26. ASC-01 + F-014 formula-injection defense (Excel).
27. EXP-01 display_order respect.
28. ICAL-01 UID = scope + content hash.
29. CLI-08 local-today comparison.

**File Manager** (4):
30. FM-01 folder cache + invalidation.
31. BUG-07 / CLI-12 / FM-02 atomic copy.
32. Issue 016 SMB retry.
33. F-028 5-min age guard.

**Upload Staging** (3):
34. Phase 4 atomic quarantine.
35. F-009 wall-clock + grace + flag.
36. F-011 heartbeat (KNOWN LIMITATION).

**Circuit Breaker** (3):
37. CB-01 invariant.
38. Dual-clock NTP protection.
39. H-3 atomic snapshot_and_try_reset.

### الـ boundaries التي تُكسَر اليوم

من قراءَتي (الأخطر):
1. **scheduler → tray.show_balloon** (FORBID-03).
2. **scheduler → rpc_app.record_change** (FORBID-04).
3. **notifier → PyQt6 QDialog** (FORBID-02).
4. **import_writer → conn.execute SQL** (FORBID-07).
5. **import_writer → cases_db._ALLOWED_CASE_FIELDS private**.
6. **case_service → multiple Repos**.
7. **scheduler → BL (logic.run_check_cycle)** — acceptable orchestration.
8. **upload_staging shared with Communication**.
9. **excel_exporter assumed proxy install timing**.

### أسئلتي المُعلَّقَة عن Layer 05

1. **scheduler → tray** سيُحَلّ عبر event_bus حين Manifest يَقول. لكن ما الـ event signature؟ — Phase 4 + T2/T3.
2. **scheduler → rpc_app heartbeat ownership**: Manifest §4.3 يُعالج هذا. — Phase 3 + T3.
3. **circuit_breaker = Reliability primitive (Manifest §4.2 Governance)**: scheduler يَستهلك عبر injection لا re-implementation. كيف يُنَفَّذ في future? — Phase 4 + T2.
4. **upload_staging shared with Communication**: ownership single-owner. Manifest §4 entry — Phase 3.
5. **import_writer atomic transaction**: هل يَنفصل لـ Repository contract أم يَبقى Service يَكتب SQL؟ — Phase 4.
6. **F-011 heartbeat-as-mitigation**: future سيَختار الـ replacement (lock service / reference-counted cleanup / different mechanism)? — Phase 4.
7. **AUDIT_LOG_FAILURE dedup**: Manifest §4.1 (Governance) يَحدد 3-way split. كيف dedup يُنَفَّذ في DB future + Logging future? — Phase 4 + T1.
8. **9 services + 9 jobs split في future**: هل يَبقون في طبقة واحدة أم يَنفصلون (Application Services vs Background Jobs)? — Phase 4.

### تَناقضات داخل current/ لاحظتُها

- **Conflict-9**: `01_overview §3.7 Phase 4 atomic quarantine` يَدّعي "لا window يَكون فيه final dir بدون marker". لكن `KNOWN LIMITATION` في heartbeat يَقول "Heartbeat is cleanup-race MITIGATION، NOT correctness invariant". هذا تَناقُض ضمني — الـ atomic quarantine + heartbeat معاً لا يُشكِّلان correctness invariant، فمتى الـ quarantine atomic فعلاً؟
- **Conflict-10**: `14_boundary_violations §6.2` يَقول excel_importer = "ZERO project imports — pandas + openpyxl only. role model". لكن `01_overview §3.4 Stage 1` يَقول "_clean_value (NaN→None، formula→None، numpy→Python primitives)" — يَستخدم numpy. هل numpy = stdlib؟ لا. تَوصيف الـ "ZERO project imports" يَجب يَكون "ZERO imports من المشروع" (utils، modules، server). هذا dispersionz في وَصف "no project imports" يَستحق توضيح في Phase 4.

---

> **Layer 05 synthesis مَكتوبة.**

---

## Layer 04 — Communication

### ما تَفعَله الطبقة فعلياً (من قراءَتي)

طبقة الـ transport — **أكبر طبقة كوداً (~9,400 سطر في 4 ملفات monolithic)** + ملفات أصغر للـ security/discovery/lifecycle:

**4 ملفات monolithic** (الكسر الأكبر):
1. `server/rpc_app.py` (3,639 سطر) — FastAPI server.
2. `modules/api_client.py` (2,312 سطر) — client-side RPC proxy.
3. `utils/upload_staging.py` (2,095 سطر) — file transfer.
4. `modules/scheduler.py` (1,405 سطر) — orchestration.

**Communication primitives**:
- `utils/event_bus.py` — pub/sub داخل العملية.
- `utils/change_listener.py` — long-poll client.
- `utils/server_watchdog.py` — health probe (Qt-coupled).
- `utils/lan_discovery.py` — UDP responder (clean).
- `utils/server_setup.py` — wizard.
- `utils/tls_cert.py` — TLS auto-gen.
- `utils/invite.py` — pairing URI codec (clean).
- `utils/rpc_types.py` — wire contract.
- `utils/secret_store.py` — token encryption (shared with Configuration).
- `server/launcher.py` — server bootstrap.
- `server/cutover_verify.py` — read-only audit.

**3 Modes** (كل واحد يَستخدم subset):
- **standalone**: event_bus فقط (in-process).
- **server**: rpc_app + event_bus + scheduler.
- **client**: api_client + change_listener + watchdog. **monkey-patch sys.modules** للـ 12 modules → `_RemoteModule(name)`.

**RPC Transport**:
- HTTPS + cert fingerprint pinning (urllib3 `assert_fingerprint`، no CA chain) أو HTTP loopback.
- Bearer token + X-Caller-Scope + X-Caller-User headers.
- F-24 ordering: auth → rate-limit → init-error → payload → allowlist → idem.
- Retry: 0.5s → 1.5s → 4.5s (R4-9) — pre-send only للـ non-idempotent.
- Idempotency: `(token_id, X-Idempotency-Key)` namespaced.
- 12 modules whitelisted في `WHITELISTED_MODULES`.
- READ_FUNCTIONS + WRITE_FUNCTIONS per module explicit (Batch 05 / Snake.md 3.19) — لا `getattr` على live module.
- F-005 deny-list (`atomic_reset_notified`).
- 64 MB body cap + JSON pathology scan (Issue 013) قبل materialization.

**Pub/Sub (in-process)**:
- `event_bus.publish(event, data)` → `_MainThreadMarshaller` → `QMetaObject.invokeMethod(QueuedConnection)` → `_safe_dispatch(callback, data)` for each WeakRef subscriber.
- F-01 main-thread guarantee.
- F-004 strong refs لـ long-lived handlers (avoid weakref death).
- subscribe() rejects lambdas (lambdas die immediately).

**Cross-Process Events**:
- DB write → event_bus.publish (server in-process) → `_ChangeLogSubscriber.handle` → `record_change → _change_log + persistence` (SQLite v22).
- Long-poll: `GET /changes?since=N` returns `{seq, changes, epoch, full_resync?}`.
- Latency 0–500ms.
- Epoch UUID per server boot. Mismatch → client receives `full_resync=true`.
- Persistence: change_log SQLite, retention 30 days.
- F-001 `_persisted_seq` cursor exposed to /changes.
- F-022 sole blessed entry-producer (`_append_change`).
- F-013 `monotonic_ts` mandatory.
- 5 MB payload cap + `more: true` hint (Batch 06 / Snake.md 3.17).
- Heartbeat (R5-4) — scheduler emits change-log entry every 5 min.

**Security**:
- TLS pinning (urllib3 `assert_fingerprint`) — body NEVER sent على pin mismatch.
- Self-signed-friendly (no CA chain).
- TLS-01 round-trip verification + TLS-02 lowercase SAN + SRV-12 IPAddress SAN.
- F-29 atomic config write للـ TLS rotation.
- secret_store 3-tier (DPAPI/Fernet/plaintext) — shared with Configuration.
- Invite URI: `tradem://v1/?h=...&p=...&t=...&f=...&u=...&s=...&l=...&v=...&e=...&g=...&c=...`.
  - 4-layer protection: CRC32 + HMAC + Expiry + Rate limit.
  - F-25 HMAC deprecation window (2026-05-01).
  - INV-01 30/60s decode rate limit.
  - Distinct exception types.

**LAN Discovery**:
- UDP port 8766.
- SRV-04 per-source rate limit (1 RPS / 3 RPS burst).
- SRV-13 SO_EXCLUSIVEADDRUSE on Windows.
- F-012 `(host, port, sender_ip)` dedup.
- Magic byte filter.
- **Token NEVER في discovery channel**.

**Server Lifecycle (launcher)**:
- F-06 OS file lock authoritative + decision matrix.
- F-002 startup wait 5s.
- R6-13 DB init error visibility (503 على /health).
- R5-6 graceful drain (write_lock probe + uvicorn graceful + force_exit fallback).
- SRV-08 cleanup ordering (unsubscribe BEFORE PID release).
- F-26 plaintext HTTP refuse على non-loopback.
- SRV-TLS-RACE actual_bind_host.

### ما تَفعَله بِشكل جيد (نقاط قوّة فعلية)

1. **3 ملفات role models نَظيفة**:
   - `lan_discovery.py` — pure stdlib + json.
   - `circuit_breaker.py` — pure threading + time.
   - `invite.py` — pure utility + hashlib + hmac + json (no app module imports).

2. **Cert fingerprint pinning مَوْجود**: SHA-256 hash للـ DER cert. لا CA chain. handshake aborts قبل body transmission. هذا منع MITM فعَّال — الـ pinning ينعكس في urllib3 level.

3. **Persist-first change_log (error.md #23)**: allocate seq → persist to SQLite → append to in-memory deque → notify_all. لا silent corruption على restart. raise على persist failure.

4. **F-022 sole blessed entry-producer**: `_append_change` فقط يَنشُر change_log entries. يَمنع inconsistent state من callers مُتَفَرِّقين.

5. **F-013 monotonic_ts mandatory**: dedup window يَعتمد عليها. WARN لو missing.

6. **Auth chain ordering (F-24)**: auth → rate-limit → init-error → payload → allowlist → idem. هذا الترتيب مَدْروس — auth قبل أيّ payload processing، rate-limit قبل init-error (لا rate-limited تُعَرِّض init state).

7. **Idempotency cache namespaced (SRV-02)**: `(token_id, X-Idempotency-Key)` — Alice's cache cannot leak to Bob.

8. **Constant-time auth comparison (SRV-TIMING)**: `hmac.compare_digest` over full registry (no early-break). N-1 extra calls negligible vs LAN RTT.

9. **F-001 sentinel pattern في api_client**: `_session` و `_base_url` snapshot atomically تحت `_lock`. لا torn reads أثناء configure().

10. **Long-poll مع epoch UUID**: clean restart safety. mismatch → `full_resync` تلقائي. الـ client لا يَنتظر cursor قديمة بَعد server restart.

11. **F-018 hardening في cleanup_orphans**: `AND deleted_at IS NULL` على UPDATE. tombstone race blocked.

12. **Multi-layer security في invite URI**: CRC32 (corruption) + HMAC (tampering) + Expiry (replay) + Rate limit (DoS). كل layer يُغَطِّي vector مُختلف.

13. **F-014 reconciliation post-purge**: لو DB purge فَشِل بَعد folder delete → reconciliation. atomic across DB + filesystem.

### الأخطاء والضعف الفعلي (لماذا تَستحق إعادة الكتابة)

#### 1. **`sys.modules monkey-patch` في client mode = FORBID-09 جسيم**

من overview §2: `main.py` يَقوم بـ monkey-patch لـ 12 module في sys.modules. الـ UI لا يَتَغَيَّر — لكن الـ engineering هش:
- `_RemoteModule(name)` proxy.
- watchdog كل 30s `_verify_client_proxies_still_installed`.
- Wizard-bug #3 two-phase monkey-patch.
- لو proxy "vanishes" → fatal dialog.

**هذا الكسر هو السَبَب الجَذري** للـ FORBID-01 (UI → Repository) في Layer 01. لو UI تَستهلك Application Services → client mode يَعمل بدون monkey-patch.

#### 2. **rpc_app.py monolithic (3,639 سطر)** — أكبر ملف في المشروع

يَخلط:
- FastAPI app + middleware.
- Auth chain.
- Rate limiting (per-IP، per-token).
- Idempotency cache.
- WHITELISTED_MODULES + READ/WRITE_FUNCTIONS.
- change_log writer + long-poll handler.
- Diagnostic + metrics + health endpoints.
- WAL backup endpoints.
- Body validation + JSON pathology scan.
- 12 manual lock acquisitions.
- Sentry integration.

#### 3. **api_client.py monolithic (2,312 سطر)**

يَخلط:
- HTTP client (sessions، retry، backoff).
- _RemoteModule proxy.
- F-038 pre-bound dataclasses.
- DIAG-HTTPS tracer.
- 12 PROXY_MODULES list.
- Idempotency keys.
- Wire codec integration.

#### 4. **Communication ← Domain coupling جسيم**

من boundary §3.1 + §3.2:
- `rpc_app.py` يَستورد 12 domain modules (lazy).
- `api_client.py` PROXY_MODULES list صَريح.
- `rpc_types.py` يَستورد domain types: `from modules.case_service import FileSpec, SaveResult`، `from modules.import_writer import WriteResult`، إلخ.
- Adding domain module = code change في 3 places (rpc_app + api_client + rpc_types).

**violates dependency direction (RULES §2.1)**: Communication يَجب يَكون شفاف للـ Domain، لا يَعرف عنه.

#### 5. **`event_bus.py` ← PyQt6 directly**

من boundary §3.7: `from PyQt6.QtCore import QObject, QMetaObject, Qt, Q_ARG, pyqtSlot` + `from PyQt6.QtWidgets import QWidget`.

- F-01 marshaller = Qt-bound.
- testing requires QApplication.
- لو UI framework يَتَغَيَّر → wholesale rewrite للـ event_bus.

**violates DEP-05** (Horizontal foundations لا تَستورد من vertical layers — UI vertical):
- event_bus = horizontal eventing primitive.
- UI = vertical.
- event_bus → UI framework = wrong direction.

#### 6. **server_watchdog.py ← QTimer**

نفس المشكلة — Qt coupling. test fallback creates unparented timer.

#### 7. **rpc_app يَكتب SQL مباشرة (change_log)**

`server/rpc_app.py:~2479`:
```python
conn.execute('INSERT INTO change_log (seq, kind, monotonic_ts, payload) VALUES (?, ?, ?, ?)', ...)
```

violates FORBID-07 (إن كان للـ Communication state، لا business data).

#### 8. **scheduler ← rpc_app (R5-4 heartbeat)**

من Layer 05 synthesis (نفس الـ violation): scheduler imports rpc_app for heartbeat. **violates FORBID-04**.

#### 9. **scheduler ← UI tray.show_balloon**

نفس الـ violation: **violates FORBID-03**.

#### 10. **Multiple ad-hoc rate-limit buckets**

- per-IP (rpc_app).
- per-token (rpc_app).
- invite-decode (invite).
- listener_reschedule (change_listener).
- LAN discovery (lan_discovery).

5 implementations مُختَلِفَة. لا shared primitive.

#### 11. **WHITELISTED_MODULES + READ/WRITE_FUNCTIONS hardcoded**

من boundary §3.1: 12 modules + functions per module — كل واحد hardcoded. لا runtime registry.

#### 12. **DPAPI Tier 3 plaintext fallback**

KNOWN LIMITATION (Layer 06 + Layer 04 يَتَّفِقَان). security WARNING-only، لا hard-stop.

#### 13. **Module-level globals عبر ملفات**

- rpc_app: `_started_at`, `_init_error`, `_init_error_lock`, `_persist_lock`, `_changes_lock`, `_changes_cv`, `_idem_lock`, `_import_sessions_lock`, `_presence_lock`, `_rate_lock`, `_token_rate_lock`, `_change_seq`, `_persisted_seq`, `_change_log`, `_change_log_handlers`, `_GLOBAL_HTTP_TRACE`, `_DIAG_HTTPS_TRACE_INSTALLED`، إلخ.
- api_client: `_session`, `_base_url`, `_lock`, `PROXY_MODULES`، إلخ.
- event_bus: `_root`, `_marshaller`, `_subscribers`، إلخ.

testing requires extensive setup/teardown.

### التَحديات التي مَرّ بها المشروع

من قراءَتي + preservation §1:

1. **error.md #23 persist-first**: pre-fix، append in-memory ثم persist في background → process kill = entries lost. الـ fix: persist BEFORE in-memory append. raise على persist failure.

2. **F-001 _persisted_seq cursor**: pre-fix، `/changes` يُعَرِّض in-memory seq → client يَطلَب seq لم تُكتَب على disk → refresh، seq غير موجود. الـ fix: `_persisted_seq` cursor distinct.

3. **F-022 sole producer**: pre-fix، multiple callers يَكتبون change_log → race conditions on seq. الـ fix: `_append_change` فقط.

4. **F-013 monotonic_ts**: pre-fix، dedup window يَستخدم wall-clock → NTP backward step → window غير-monotonic. الـ fix: monotonic_ts mandatory.

5. **F-007 deque maxlen**: pre-fix، deque unbounded → memory growth. الـ fix: maxlen O(1) auto-discard.

6. **F-014 cache clear على token rotation**: pre-fix، token rotation → old idem keys still cached. الـ fix: clear على rotation.

7. **Body size + JSON pathology (Issue 013)**: pre-fix، unbounded JSON deserialization → DoS. الـ fix: 64MB cap + pathology scan (deep nesting, billion-laughs).

8. **R6-15 + SRV-16 write-lock timeout**: pre-fix، 30s lock starved /rpc + /health + /changes. الـ fix: 5s budget (2s + 3s).

9. **F-038 pre-bound dataclasses**: pre-fix، api_client يُنشِئ classes lazy على import → race في wizard install. الـ fix: pre-bound at module import.

10. **Wizard-bug #3 two-phase monkey-patch**: pre-fix، single-phase install → race on partial state. الـ fix: two-phase atomic.

11. **F-26 plaintext HTTP refuse non-loopback**: pre-fix، silent HTTP downgrade على non-loopback. الـ fix: refuse + log critical.

12. **SRV-04 metrics lock-pair atomic snapshot**: pre-fix، scraper observes `seq > log_size` momentarily. الـ fix: lock-pair (`_persist_lock + _changes_lock`).

13. **F-044 atomic init_error read**: pre-fix، scraper reads init_err mid-clear → /health status + reason inconsistent. الـ fix: read under `_init_error_lock`.

14. **F-25 HMAC deprecation**: pre-fix، static HMAC key → forgery if leaked. الـ fix: rotation window 2026-05-01.

15. **TLS-02 lowercase SAN**: pre-fix، uppercase host → cert SAN mismatch. الـ fix: lowercase normalize.

### الـ invariants التي يَجِب أن تَحيا (≥ 50)

من preservation §1 — أَختار الأهم:

**Auth + Wire** (12):
1. Bearer token per-client registry.
2. Constant-time compare.
3. Token length min 32.
4. X-Caller-User URL-encoded + sanitized + 256-byte cap.
5. X-Caller-Scope mandatory + ContextVar.
6. Idempotency cache namespaced.
7. F-14 cache clear on token rotation.
8. F-24 ordering.
9. Tagged dict format (`__type__`).
10. ISO 8601 datetime، base64 bytes، Decimal-as-string.
11. allow_nan=False outgoing.
12. Unknown __type__ WARN + raw dict (DO NOT silence).

**Change Log** (8):
13. Persist-first (allocate seq → SQLite → in-memory).
14. F-001 `_persisted_seq` cursor.
15. F-022 sole blessed producer.
16. F-013 monotonic_ts mandatory.
17. F-007 deque maxlen.
18. Long-poll: epoch UUID → full_resync on mismatch.
19. 5 MB payload cap + more hint.
20. R5-4 heartbeat 5-min.

**Cross-Thread Safety** (6):
21. F-01 main-thread marshaller.
22. F-003 set_root invariant.
23. F-004 strong refs for handlers.
24. _safe_dispatch destroyed-widget guard.
25. F-11 identity-based cleanup.
26. EVT-02 WARN لـ bound methods of local classes.

**TLS + Security** (8):
27. urllib3 assert_fingerprint at connect time.
28. Body NEVER sent على pin mismatch.
29. TLS-01 round-trip verification.
30. TLS-02 lowercase SAN.
31. SRV-12 IPAddress SAN.
32. Token NEVER في discovery.
33. F-25 HMAC deprecation window.
34. INV-01 30/60s rate limit.

**Server Lifecycle** (6):
35. F-06 OS file lock authoritative.
36. F-002 startup wait 5s.
37. R6-13 init error visibility (503).
38. R5-6 graceful drain.
39. SRV-08 unsubscribe BEFORE PID release.
40. F-26 refuse plaintext HTTP non-loopback.

**Body + Args + Rate Limiting** (5):
41. 64 MB body cap.
42. JSON pathology scan.
43. _MAX_RPC_ARGS=1000 / _MAX_RPC_KWARGS=500.
44. F-045 per-IP rate limit pre-auth.
45. Per-token rate limit post-auth (HMAC-prefix).

**Function/Module Allowlist** (4):
46. 12 modules whitelisted.
47. READ_FUNCTIONS + WRITE_FUNCTIONS explicit.
48. F-005 deny-list.
49. F-026 undelete + purge = WRITE_FUNCTIONS.

**Frozen-Build Safety** (1):
50. F-036 + Batch 05 / Snake.md 3.3 — auth bypass refused في frozen builds.

### الـ boundaries التي تُكسَر اليوم

من قراءَتي:
1. **sys.modules monkey-patch** (FORBID-09).
2. **rpc_app ← 12 domain modules**.
3. **api_client ← 12 PROXY_MODULES**.
4. **rpc_types ← domain types** (FileSpec, SaveResult, WriteResult, إلخ).
5. **rpc_app يَكتب SQL مباشرة** (change_log).
6. **scheduler ← rpc_app heartbeat** (FORBID-04).
7. **scheduler ← UI tray** (FORBID-03).
8. **event_bus ← PyQt6** (eventing horizontal → UI vertical).
9. **server_watchdog ← QTimer**.
10. **api_client ← app_state ContextVar** (defense-in-depth).
11. **secret_store shared with Configuration**.
12. **upload_staging shared with Services**.

### أسئلتي المُعلَّقَة عن Layer 04

1. **client mode بدون monkey-patch**: هل future سيَستبدله بـ proper Application Services + RPC client classes? — Phase 4.
2. **rpc_app monolithic (3,639 سطر)**: هل سيَنفصل إلى FastAPI app + middleware + endpoints + persistence + observability? — Phase 4.
3. **event_bus de-Qt-coupling**: Cross-Cutting registry (Phase 3.5) سيَعرض MainThreadDispatcher abstraction. event_bus سيَستهلكها بدلاً من PyQt6 import مباشر. — Phase 4 + T9.
4. **change_log ownership**: Manifest §4.1 (Governance) — Database storage + Communication writer. كيف يَنفصل الـ ownership? — Phase 3 + T1.
5. **circuit_breaker = Reliability primitive (Manifest §4.2 Governance)**: Communication يَستهلك عبر injection. — Phase 4 + T2.
6. **WHITELISTED_MODULES → registry pattern**: future سيَستخدم runtime registry بَدلاً من hardcoded list? — Phase 4.
7. **rpc_types ownership**: Communication-owned أم Shared Foundation أم Domain? Manifest §3.2 Cross-Cutting — Phase 3.5 + T9.
8. **Long-poll → SSE/WebSocket**: future سيُغَيِّر transport (يُسْتَبْدَل بـ Server-Sent Events أو WebSocket)? trade-off غير مَحسوم — Phase 4.

### تَناقضات داخل current/ لاحظتُها

- **Conflict-11**: `01_overview §3.4` يَذكر scheduler.heartbeat (R5-4) كـ Communication-owned (لأنه orchestrate transport state). لكن `12_boundary_violations §3.5` يُسَمِّي نفس الشيء كـ kasr (scheduler ← rpc_app). متضاربان في تَوصيف الـ ownership الحالي.
- **Conflict-12**: `17_preservation §0` يَذكر `secret_store` كـ "Communication + Security" shared. لكن Layer 06 (`19_preservation §0`) يَذكر `secret_store` كـ "Identity + Communication" shared. لا واحد من الطرفين يَذكر "Security" كَ third owner. هذا يَكشف ambiguity في الـ ownership categories — هل Security primitive يُعتَبَر "تَوصيف Identity" أم "Communication" أم "Cross-Cutting category مُسْتَقِلَّة"?

---

> **Layer 04 synthesis مَكتوبة.**

---

## Layer 01 — UI

### ما تَفعَله الطبقة فعلياً (من قراءَتي)

**أكبر طبقة بِالـ count** — 32 ملف current + كل ملفات `Code/ui/*.py` و `Code/main.py` UI parts و `Code/modules/tray.py`. الإجمالي **~16,870 سطر**. مَوزَّع على:

**Base classes** (~4 ملفات):
- `BaseWindow` (`ui/base_window.py`): subscribe/pause/cleanup automatic.
- `dialog_service` (`ui/dialog_service.py`): error/success/confirmation dialogs، single root reference.
- `theme.py` (`ui/theme.py`): per-machine theme، QSS load.
- `undo_toast.py` (`ui/undo_toast.py`): toast widget.

**Top-level windows** (~7 ملفات):
- `main_window.py` (2,891 سطر) — الأكبر — main app window.
- `import_window.py` (2,537 سطر) — Excel import workflow.
- `table_widget.py` (1,879 سطر) — dynamic table مع cell rendering.
- `record_form.py` — case CRUD form.
- `settings_window.py` — settings + statuses + columns + theme.
- `history_window.py` — audit log + sent notifications.
- `import_issue_inspector.py` — import validation issues.

**Dialogs/Components** (~9 ملفات):
- `first_run_dialog.py` — initial wizard.
- `detail_window.py` — case detail.
- `sidebar.py` — navigation drawer.
- `filter_popup.py` — column filters.
- `status_manager.py` — status type CRUD.
- `styles.py` — CSS templates.
- `common_actions.py` — shared callbacks (delete، undelete، edit).

**System tray**:
- `modules/tray.py` — system tray icon (موقع تاريخي خارج `ui/`، cosmetic).

**نَموذج البناء**: NetWindow Per Feature — كل feature أساسية لها window مُسْتَقِل.

**The 8 Behavioral Pillars** (من قراءَتي):

1. **BaseWindow contract**: كل window يَرِث ⇒ يَحصُل على:
   - automatic event subscribe/unsubscribe على open/close.
   - pause/resume notifications via app_state counter.
   - deterministic cleanup: unsubscribe → resume → close.
   - WA_DeleteOnClose (ME-2) لـ deterministic teardown.

2. **Thread-safety pattern**: كل dialog/UI mutation من thread خارج main يَمر بـ `QTimer.singleShot(0, ...)` للـ marshalling. الاستثناء: caller على GUI thread → call مباشر (Batch 09 / Snake.md 5.16).

3. **Liveness guards**: `sip.isdeleted` للـ guard ضد C++ deletion (M-10). race-failure absorbed عبر defensive try/except.

4. **Per-machine theme**: `local_settings.json` أولاً، `app_settings` كـ fallback. **لا يَنتشر عبر shared DB**.

5. **Scope-aware everything**: `app_state.get_active_scope()` يُلتَقط في كل query/write/render. Scope swap → كل tabs تُعيد build.

6. **Dynamic columns**: `column_meta_db.get_all(scope)` — لا columns ثابتة في الكود. table headers + filter_popup + record_form + import_window كلها تُعَيَّد بناءها عند `STATUSES_CHANGED`، `CASE_ADDED`، `CASE_UPDATED`، `CASE_DELETED`، `FORCE_RESYNC`.

7. **Single global root**: `dialog_service.set_root()` يُسَجَّل مرة في main.py. كل dialog يَستخدم هذا الـ root كـ parent.

8. **Notification pause**: counter-based — يَدْعَم windows متَعَدِّدَة. boolean overflow في pre-Batch 07 fixed.

### ما تَفعَله بِشكل جيد (نقاط قوّة فعلية)

1. **BaseWindow template pattern**: قَرار engineering مُعَلَّن — كل window يَرِث ويَحصُل على event lifecycle بدون duplication. counter-based pause يَحُل multi-window عَدّ. WA_DeleteOnClose يَضمن C++ teardown.

2. **Thread marshalling مُتَّسِق**: `QTimer.singleShot(0, lambda: ...)` كَ pattern موحَّد. الاستثناء (caller على GUI thread → call مباشر) موَثَّق في Batch 09 / Snake.md 5.16. الـ deterministic ordering مَحفوظ.

3. **Per-machine theme decision**: theme لا يَنتشر عبر shared DB. هذا قَرار engineering واضح + موَثَّق. فهم: theme = UX preference، لا business state.

4. **Dynamic columns architecture**: UI يُعَيَّد البناء على schema changes. event-driven refresh pattern (CASE_ADDED، STATUSES_CHANGED، إلخ). لا hard-coded column list.

5. **F-038 cross-mode dataclass imports**: dataclasses من `rpc_types` (لا من `modules.case_service`). يَتَجَنَّب client-mode proxy callable confusion. `FileSpec`، `SaveResult`، `ImportReport`، `WarningItem` كلها pre-bound في rpc_types.

6. **Liveness guards (sip.isdeleted)**: M-10 guard ضد C++ object deletion. background workers يَفحصون قبل cross-thread Qt access. race-failure absorbed.

7. **Atomic CRUD pattern**: edit مع OCC version check + audit في نفس tx (DB-05) → "Edited externally" message عند conflict. لا silent overwrite.

8. **Read-only mode under outage**: circuit breaker open → toolbar disabled، alert banner. user يَعرف الـ state.

9. **Per-changed-field audit**: 3 fields changed → 3 audit rows. forensic detail مَحفوظ.

10. **Bulk operations all-or-nothing**: atomic delete/update/import. لا "X of Y" partial. UI يَنعكس هذا في feedback messages.

11. **Pre-import safety net**: F-38 backup + UI feedback عند failure. user يَرى أن الـ import abort.

12. **Liveness across windows**: WA_DeleteOnClose + sip.isdeleted + setParent(None) + destroyed.connect(setattr). 4 mechanisms cooperate لـ Qt object lifetime.

13. **Clean modules** (3 role models):
    - `dialog_service` — لا يَعرف عن repos.
    - `BaseWindow` — clean.
    - `UndoToast` — clean.
    - `detail_window` — clean (caller يُمَرِّر data).

### الأخطاء والضعف الفعلي (لماذا تَستحق إعادة الكتابة)

#### 1. **UI → Repository مباشرة (FORBID-01) — أكبر كسر في المشروع**

7+ ملفات UI تَستورد:
- `cases_db`, `history_db`, `column_meta_db`, `settings_db`, `status_db`, `mapping_db`, `file_manager`.

**violates FORBID-01 صَريحاً**: UI → cases_db / history_db / column_meta_db. هذا الكسر هو السَبَب الجَذري لـ:
- monkey-patch sys.modules لـ client mode (FORBID-09).
- testing مستحيل بدون DB stub.
- استبدال UI = إعادة كتابة كل DB calls.

#### 2. **UI يُغَيِّر Schema (column_meta DDL)**

`ui/redesign/import_window.py`، `ui/settings_window.py`:
- `column_meta_db.add_column(...)` ← ALTER TABLE!
- `column_meta_db.set_essential_role(...)`.
- `column_meta_db.delete_column(...)`.

UI يَملك صلاحيات DDL. لا layer يَفلتر. permission gate غائب.

#### 3. **UI يَستدعي Engine lifecycle**

`ui/settings_window.py`:
- `database.close_all()` (قبل restore).
- `database.restore_from_backup(path)`.
- `database.reopen()` (بعد rollback).

UI يَلمس Engine lifecycle. لو restore فَشِل، UI يَتَوَلَّى recovery. هذا يَتَجاوز Application Service abstraction.

#### 4. **UI يَكتب history_log مباشرة**

`ui/common_actions.py`، `ui/redesign/record_form.py`:
- `history_db.log(...)` بَعد كل CRUD.

بَعد DB-05 fix (audit row في نفس tx)، الـ external log redundant. لكن "kept to avoid churning". duplicate audit يَزيد storage بدون قيمة forensic إضافية.

#### 5. **monkey-patch sys.modules timing dependency**

`main.py:_install_rpc_proxies_if_client` يُثَبِّت قبل أي UI import. UI implicit dependency على هذا الترتيب. لو module-load قبل proxy install → real module → DB calls فَشِل في client mode.

`from modules import cases_db` في top-level UI = fragile.

#### 6. **UI يَتَجاوز case_service**

`ui/redesign/record_form.py`:
- يَستورد كلاً من `case_service` و `cases_db`.
- inline edits → cases_db مباشرة (تَجاوز service).
- attachments → file_manager (تَجاوز service).

duplication. case_service partial — لا يُغَطِّي كل use cases.

#### 7. **UI publishes events التي data layer يَجب أن تَنشرها**

من boundary §3.10:
- 2026-04-23: `cases_db.batch_update_field` و `delete_cases_batch` تَنشُر events من data layer.
- لكن `record_form` و `common_actions` ما زالت تَنشُر في بعض paths.

inconsistent ownership. duplicate events absorbed visually (UI لا يُلاحظ).

#### 8. **`main_window.py` 2,891 سطر = window monolithic**

أكبر window في المشروع. يَخلط:
- Layout assembly.
- Event subscriptions.
- Sub-widget orchestration.
- Action handlers (delete، edit، import، settings).
- Filter management.
- Scope switching.
- Notification queue draining.
- Circuit breaker awareness.

هل هذا blocker للـ rewrite أم acceptable للـ continuity؟ سؤال مفتوح.

#### 9. **`import_window.py` 2,537 سطر = workflow monolithic**

كل الـ Excel import workflow في window واحد:
- File picker.
- Column mapping.
- Validation issue inspector.
- Preview.
- Confirmation.
- Progress.

#### 10. **`table_widget.py` 1,879 سطر = dynamic table monolithic**

cell rendering + filter integration + edit-in-place + scope-aware columns + status badges.

#### 11. **Lazy imports as workaround**

كثير من UI imports lazy داخل function bodies لـ:
- تَجَنُّب circular imports.
- توافُق مع client mode (`_RemoteModule` proxy install).

هذا "workaround" pattern — لو الـ ownership designed صحيحاً، lazy لا يَحتاج.

#### 12. **Qt lifetime quirks**

- `WA_DeleteOnClose` (ME-2).
- `sip.isdeleted` (M-10).
- `setParent(None)`.
- `destroyed.connect(lambda: setattr(_app, '_xxx', None))`.

4 mechanisms مُتَكامِلَة لكن fragile. الـ refactor يَجب يَختار آلية واحدة.

#### 13. **Worker drain bounded، no force-kill**

write_lock + import-slot قد تَكون held. terminate = leaked locks. daemon thread leakage acceptable لكنه risk.

#### 14. **PyQt6 framework lock-in**

- `QSystemTrayIcon` لـ tray.
- `QMessageBox` لـ modal.
- `QPropertyAnimation` لـ slide drawer.
- `paintEvent + QRadialGradient` لـ cards background.
- `QSS templates` inline string format.
- `QTimer.singleShot` لـ marshalling.

كل عنصر UI = Qt-specific. لو future يُغَيِّر framework → wholesale rewrite.

### التَحديات التي مَرّ بها المشروع

من قراءَتي:

1. **Multi-window pause overflow (Batch 07 / Snake.md 6.13)**: pre-fix kان boolean → multi-window overflow. counter-based.
2. **F-038 cross-mode dataclass imports**: pre-fix UI imports من `modules.case_service` → client mode، الـ `_RemoteModule` يَستبدله بـ proxy → callable مع argument signature غامض → bugs. الـ fix: dataclass من rpc_types.
3. **F-039 user-confirmed date detection**: pre-fix، median_year < 1970 silently used → wrong dates. الـ fix: user approval قبل use.
4. **F-017 atomic snapshot في import**: نفس الـ fix من Layer 05 — UI feedback يَنعكس.
5. **DB-05 audit في نفس tx**: pre-fix، UI يَكتب audit بَعد DB → partial trail لو DB rollback. الـ fix: audit في نفس tx. الـ external history_db.log redundant بَعد ذلك.
6. **CASE_RESTORED ≠ CASE_ADDED (error.md #27)**: pre-fix، undelete used CASE_ADDED → UI thinks case is new → duplicate row. الـ fix: separate CASE_RESTORED event.
7. **F-012 SMB security in wizard**: pre-fix، UI accepts UNC paths من discovery hostname → MITM. الـ fix: validated host فقط.
8. **F-036 frozen-build pytest reject**: pre-fix، PyInstaller build still recognizes pytest auth bypass sentinel. الـ fix: refuse في frozen.
9. **Soft delete + Undo window**: pre-fix kان hard delete → user complaints. الـ fix: 30-day retention + Toast + Undo button.

### الـ invariants التي يَجِب أن تَحيا

من preservation §1 + §2 + قراءَتي:

**User-facing** (10):
1. Soft delete + Undo (30-day retention + Toast 10s + Attachment folders preserved).
2. Destructive confirmation (Yes|No explicit، default=No، Enter/Space safe).
3. OCC visible conflict ("Edited externally" message).
4. Read-only mode under outage.
5. Per-changed-field audit.
6. Bulk operations all-or-nothing (no partial).
7. Dynamic columns per scope.
8. Per-machine theme.
9. Pre-import backup إجباري.
10. First-run wizard re-openable.

**Technical** (13):
11. BaseWindow contract (auto subscribe/unsubscribe + counter pause + deterministic cleanup).
12. Thread-safety pattern (main-thread marshalling).
13. Liveness guards (sip.isdeleted before cross-thread Qt access).
14. Worker drain bounded (no force-kill).
15. Lock guards critical section فقط (modal بدون lock).
16. Audit failure → rollback.
17. Decoupling عبر event_bus.
18. Server-side event publishing بَعد commit.
19. CASE_RESTORED ≠ CASE_ADDED.
20. F-012 SMB security in wizard.
21. F-038 cross-mode dataclass imports.
22. F-039 user-confirmed date detection.
23. F-017 atomic snapshot في import.

### الـ boundaries التي تُكسَر اليوم

من قراءَتي (الأخطر):
1. **UI → cases_db, history_db, column_meta_db, settings_db, status_db, mapping_db, file_manager** (FORBID-01) — في 7+ ملفات.
2. **UI → Engine lifecycle** (database.close_all/restore/reopen) — settings_window.
3. **UI → Schema mutation** (column_meta_db.add_column) — DDL!
4. **UI → history_log direct** (duplicate audit بَعد DB-05).
5. **UI تَتَجاوز case_service** (record_form يَستهلك كلاً من service و repository).
6. **monkey-patch sys.modules timing dependency**.
7. **UI publishes data events** (record_form و common_actions ما زالت تنشر).
8. **tray في `modules/`** (موقع تاريخي).

### أسئلتي المُعلَّقَة عن Layer 01

1. **شكل الـ Application Service layer**: Manifest يَطلب UI ↔ Service، لكن ما الـ pattern؟ Command bus؟ Service classes؟ Hexagonal? — Phase 4.
2. **`main_window.py` 2,891 سطر — blocker للـ rewrite أم continuity؟** — Phase 4.
3. **client mode بدون monkey-patch**: api_client سيُولِّد proper SDK؟ أم manual classes؟ — Phase 4 + T7.
4. **Schema mutation permission gate**: من يَملك هذا؟ Configuration & Identity? Application Service? — Phase 4.
5. **PyQt6 lock-in**: future سيَفصل UI من framework أم يَبقى Qt-bound؟ — Phase 4.
6. **`tray.py` ownership**: UI أم cross-cutting؟ Manifest يُجاوِب؟ — Phase 3.
7. **F-038 dataclass imports**: rpc_types مَلكيته (Cross-Cutting Shared Foundation أم Communication)? — Phase 3.5 + T7.
8. **CASE_RESTORED ≠ CASE_ADDED ownership**: Database publishes أم Service publishes أم BL publishes? — Phase 4.

### تَناقضات داخل current/ لاحظتُها

- **Conflict-13**: `01_overview §3.2` يقول "UI لا تَكتب SQL مباشرة (نَظرياً)". لكن في boundary §3.4 + §3.3 يَذكر `column_meta_db.add_column` يَفعَل ALTER TABLE من UI. ALTER TABLE = DDL = SQL. الـ "نَظرياً" مَكسور عملياً في DDL operations.
- **Conflict-14**: `26_boundary_violations §3.4` يَقول "audit ownership = Repository (data side). DB-05 يُمَثِّل هذا في الـ delete path. UI/future **مرشح** ألاّ يُكَرِّر audit logging". لكن `current/` لا يَزال يُكَرِّر audit logging رغم DB-05 — "yet kept to avoid churning". هذا dissonance بين the rule (DB-05 → no UI audit) و the practice (UI ما زال يَكتب audit).

---

> **Layer 01 synthesis مَكتوبة.**

---

## Layer 07 — Lifecycle

### ما تَفعَله الطبقة فعلياً (من قراءَتي)

طبقة الـ orchestration entry point — تُنَسِّق boot/shutdown + process management + cross-layer transitions:

**الملف الرئيسي**: `Code/main.py` (3,014 سطر) — الأكبر في المشروع.

**Other files** (touched-by):
- `server/launcher.py` (869 سطر) — shared with Communication.
- `modules/tray.py` (524 سطر) — primary UI، Lifecycle integration secondary.
- `utils/startup_manager.py` (212 سطر) — primary Configuration & Identity.
- `server/cutover_verify.py` (122 سطر) — primary Communication.

**الـ 21-Step Boot Sequence** (من قراءَتي):
1. `_acquire_single_instance_lock()` (msvcrt.locking + show-signal IPC).
2. `atexit.register(_release_single_instance_lock)` (MAIN-13 safety net).
3. `setup_logging()` (F-002 / F-003 fail-loud).
4. DIAG-HTTPS tracer install (process-wide).
5. `_maybe_initialize_sentry()` early (R9-4).
6. `helpers.ensure_dirs()` (F-002 fail-loud).
7. `QApplication(sys.argv)`.
8. SHOW-SPY tracer (env-gated، optional).
9. Early config-broken check (MAIN-02 fail-closed).
10. `_resolve_role()` (MAIN-02 + MAIN-11 + MAIN-12 + MAIN-16).
11. Theme load (`load_theme_qss()`).
12. Recovery check (DB empty + backup exists).
13. `_setup_database()` (server/standalone only، R6-13).
14. `_RootWindow` creation (custom QMainWindow with closeEvent override).
15. `_setup_services()` (event_bus، notifier، dialog_service، colors).
16. `_setup_ui()` (MainWindow).
17. `_setup_background()` (tray، scheduler، watchdog، listener، RPC).
18. `_handle_first_run()`.
19. `_start_check_queue_timer()` (1000ms، MAIN-15 parented).
20. `_install_signal_handlers()` (SIGINT/SIGTERM/SIGBREAK + F-018 bridge).
21. `qt_app.exec()`.

**الـ 13-Step Shutdown Sequence** (`_quit_app`):
1. H-01 idempotency guard (`_shutting_down`).
2. User gate (import active confirmation).
3. `_shutting_down` latch (one-way، NEVER reset).
4. Client-mode pre-cleanup (`api_client.signal_shutdown`، `change_listener.stop`).
5. Timer cleanup (check_queue، proxy_watchdog، sigint).
6. Import worker finalization (G-10، 10s timeout).
7. Scheduler stop.
8. RPC server / write_lock drain (server: `launcher.shutdown`، client: `server_watchdog.stop`).
9. Backup worker wait (M-20، 5s).
10. Main window cleanup (G-10، MAIN-10 null ref).
11. Tray stop.
12. Database close (server/standalone only).
13. `QApplication.quit()`.

**Signal Handling Discipline**:
- SIGINT/SIGTERM/SIGBREAK → flag `_shutdown_requested`، NOT direct call.
- check_queue timer (1000ms) consumes flag → runs `_quit_app()` على main thread.
- F-018 Python signal bridge (no-op timer 500ms) لـ overcome Qt signal blocking على Windows.

**3-Mode Orchestration**:
- **standalone**: DB init + scheduler.start + UI.
- **server**: DB init + scheduler.start + launcher.start_rpc_server + LAN discovery.
- **client**: api_client.configure + health probe + change_listener.start + server_watchdog.start. **لا local DB**.

**Daily Reset Orchestration** (main.py:1077-1196):
- F-12 main-thread atomic_reset_notified.
- Dual paths: midnight cron + Qt timer fallback.
- Backoff index + give-up sentinel (MAIN-08).
- F-022 reset on new day.

### ما تَفعَله بِشكل جيد (نقاط قوّة فعلية)

1. **`_shutting_down` one-way latch (H-01)**: «Once True، forever True. NEVER reset». هذا invariant بسيط لكنه قَوي — يَمنع re-entry على signal handlers + Qt close events. أحَد الـ patterns الـ load-bearing.

2. **MAIN-13 atexit safety net**: كل `sys.exit()` path → atexit hook يُكمل cleanup. حتى مع abrupt exits، single-instance lock يُحَرَّر. هذا engineering defensive جيد.

3. **F-018 Python signal bridge**: على Windows، Qt event loop يَحجب Python signal delivery. الـ no-op timer 500ms كل tick = chance لـ Python processing signals. حلٌّ ذكي للـ Qt+Python integration.

4. **Recovery-before-initialize**: `database.check_recovery_needed()` يُسْتَدْعى **قبل** `database.initialize()`. لو ترك initialize يَفتح ملف فارغ، `_create_all_tables` سَيُنشِئ جداول فارغة → recovery signal يُمحى للأبد. هذا ordering مَدْروس.

5. **MAIN-02 fail-closed على config corrupt**: config exists لكن unreadable → critical dialog + sys.exit(1). يَمنع silent client→standalone demotion. fail-closed = correct posture.

6. **R5-6 graceful drain**: write_lock probe + uvicorn graceful + force_exit fallback. لا short-circuit. سلسلة 3-stage cleanup.

7. **SRV-08 cleanup ordering**: drain → unsubscribe → unfreeze → release. لا inverse. ordering مَدْروس + موَثَّق.

8. **G-10 import worker stop ordering**: `signal_import_cancel` + `wait_for_import_idle` → `close_all`. لا `close_all` قبل `wait`. يَمنع leaked locks.

9. **MAIN-08 daily reset give-up sentinel**: 15 failures → set sentinel → stop retrying. distinct from success state. F-022 reset على new day. boundary clear.

10. **MAIN-04 stale-lock takeover**: PID dead → next instance يَستحوذ. لا تَفترض lock holder alive. failure-tolerant.

11. **R3-4 first-run wizard flow**: missing config → wizard → restart-or-cancel paths. MAIN-12 cancel → clean exit. user يَتحكَّم.

12. **R4-13 3-role schema explicit**: enum solo/server/client. لا free-text. typed.

13. **F-002 server startup validation**: 5s wait + worker exception capture + thread alive check. لا LAN advertise قبل bind. ordering preserves correctness.

14. **CR-04 wrap each setup stage**: fail one → fail all (don't half-init). atomic boot.

### الأخطاء والضعف الفعلي (لماذا تَستحق إعادة الكتابة)

#### 1. **`main.py` 3,014 سطر = monolithic catastrophe**

أكبر ملف في المشروع. يَخلط:
- Boot orchestration (21-step).
- Shutdown orchestration (13-step).
- Signal handlers + atexit + bridge timer.
- check_queue main loop.
- _drain_queue notification handler.
- _daily_reset orchestrator.
- _resolve_role logic.
- _setup_database/_setup_services/_setup_ui/_setup_background.
- _handle_first_run.
- _trigger_restart_with_env (late-wizard restart workaround).
- _RootWindow custom QMainWindow class.
- DIAG-HTTPS process-wide tracer install.
- SHOW-SPY env-gated tracer install.
- Module-level `_global_exception_handler`.
- Main-level `_global_excepthook`.
- Sentry initialize coordinator.
- `_install_rpc_proxies_if_client` (client-mode monkey-patch).
- `_app` namespace globals.

15+ concerns مَخلوطة في ملف واحد. هذا debt هائل.

#### 2. **Module-level globals (`_app` + others)**

`_app` namespace + `_shutdown_requested` + `_shutting_down` + `_GLOBAL_HTTP_TRACE` + `_SENTRY_INIT_LAST_OUTCOME` + `_DAILY_RESET_BACKOFF_INDEX` + `_daily_reset_gave_up_date` + `_EARLY_INSTALL_OUTCOME` + `_global_exception_handler` + `_global_excepthook`، إلخ.

testing requires extensive setup/teardown.

#### 3. **Hardcoded boot sequence ordering (21-step brittleness)**

كل step عَدَدي بترتيب صَريح. لو developer جديد أَضافَ step → break. لا declarative DAG. لا dependency check.

#### 4. **Late-wizard restart workaround (MAIN-11)**

`_trigger_restart_with_env` (lines 397-544): process restart للـ sys.modules monkey-patch ordering. uses QProcess + subprocess.Popen. env var loop guard (`TRADEM_LATE_WIZARD_RESTART_ENV`).

**هذا workaround للـ Communication's monkey-patch design**. لو monkey-patch يُسْتَبْدَل بـ explicit DI، الـ restart workaround يَختفي.

#### 5. **Windows-specific single-instance lock**

`msvcrt.locking` لا يَعمل على macOS / Linux. الـ alternative `filelock` cross-platform لكن غير مُسْتَخدَم. الـ show-signal IPC أيضاً Windows-specific (file-based).

#### 6. **Manual atexit + signal handler wiring**

كل signal manually registered. كل atexit manually registered. لا framework-managed lifecycle. لو developer يُضيف cleanup ينسى register → leak.

#### 7. **Direct UI imports من Lifecycle**

main.py يَستورد:
- `MainWindow`, `_RootWindow`, `FirstRunDialog`, `SettingsWindow`, `DetailWindow`.
- `dialog_service`, `theme.load_theme_qss`, `tray`.

violates DEP-06: «Lifecycle لا يَحوي UI rendering». الـ separation محدود.

#### 8. **Direct service imports**

main.py يَستورد:
- `scheduler`, `notifier`, `tray`, `api_client`, `change_listener`, `server_watchdog`.
- `event_bus`, `colors`, `cases_db.atomic_reset_notified`.

كل service يَتَّصِل مباشرة بـ Lifecycle. لا abstraction layer.

#### 9. **DIAG-HTTPS process-wide tracer install**

main.py:2403-2430 يُثَبِّت tracer على `urllib3.connectionpool._GLOBAL_HTTP_TRACE`. **violates DEP-06**: Lifecycle لا يَحوي observability mechanics. هذا Logging-flavored.

#### 10. **SHOW-SPY env-gated tracer install**

نفس المشكلة #9. violates layer concern.

#### 11. **Module-level `_global_exception_handler`**

main.py:551-568. مُثَبَّت في import time قبل `setup_logging`. لو يَكتب لـ logger، الـ logger قد لا يَملك handlers. **layering inversion في import order**.

#### 12. **Two-stage excepthook chain**

- module-level (main.py:551-568).
- main-level (main.py:2976-2991).

نفس exception logged ERROR (main) + CRITICAL (module-level). chain via `_previous_excepthook` / `_original_excepthook` references — fragile.

#### 13. **`_RootWindow` custom QMainWindow في entry point file**

main.py يَحتوي subclass of QMainWindow. closeEvent override (Batch 09 minimize-to-tray policy). cross-cutting مع tray availability flag.

UI logic mixed مع orchestration. UI policy (minimize-to-tray) يَجب أن يَكون في UI layer.

#### 14. **launcher.py shared ownership**

`server/launcher.py`:
- Lifecycle-owned (server-process boot/shutdown).
- Communication-owned (server bootstrap mechanics، rpc_app integration، tls_cert).

shared ownership غير محسوم. Manifest يَحتاج single owner.

#### 15. **F-12 main-thread invariant requires main.py knowledge**

`main.py:_daily_reset` يَعرف:
- DB schema (cases_db.atomic_reset_notified).
- BL concept (notification_queue).
- event_bus events (DAILY_RESET_OK، DAILY_RESET_FAILED).

cross-layer invariant، Lifecycle يُمَثِّله. enforcement comment-only.

#### 16. **_RemoteModule timing dependency**

`_install_rpc_proxies_if_client` يَجب يَعمل قبل أي UI import. order-sensitive. لو wrong order → real module loaded.

### التَحديات التي مَرّ بها المشروع (50+ marker)

من قراءَتي + preservation §1.5:

1. **MAIN-01 single-instance lock**: pre-fix لا lock → 2 instances → race على files/DB.
2. **MAIN-02 config corrupt fail-closed**: pre-fix silent demotion (config corrupt → fall back to standalone). الـ fix: critical dialog + exit(1).
3. **MAIN-04 stale-lock takeover**: pre-fix لو lock holder dead → infinite block.
4. **MAIN-08 daily reset give-up sentinel**: pre-fix infinite retry. الـ fix: 15 failures + sentinel + reset on new day.
5. **MAIN-11 late-wizard restart**: pre-fix wizard saved client config → next launch monkey-patch fails. الـ fix: process restart with env var.
6. **MAIN-12 cancel = clean exit**: pre-fix cancel left dangling state.
7. **MAIN-13 atexit safety net**: pre-fix abrupt exit leaked lock.
8. **MAIN-15 QTimer parent**: pre-fix QTimers unparented → leaked.
9. **F-12 main-thread atomic_reset**: pre-fix scheduler thread called atomic_reset → Qt threading issues.
10. **F-018 Python signal bridge**: pre-fix Qt blocked signals → no graceful shutdown على Windows.
11. **F-022 backoff reset on new day**: pre-fix backoff state persisted across days → infinite skip.
12. **R5-6 graceful drain**: pre-fix uvicorn force_exit → connections dropped mid-request.
13. **R6-13 DB init error visibility**: pre-fix init failure → silent boot continued → user sees broken UI.
14. **R9-4 fail loud invalid role**: pre-fix unknown role → fall back silently.
15. **G-10 import worker stop ordering**: pre-fix close_all قبل wait → worker accessing closed connection.
16. **TRY-01 tray cleanup pre-hide**: pre-fix tray ghost على taskbar after exit.
17. **HI-6 callback contract**: pre-fix tray callbacks broken silently. الـ fix: TypedDict validate at setup.
18. **F-046 change_log unsubscribe**: pre-fix shutdown left subscribers → callback after server gone.
19. **Patch 1 #19 welcome_wizard callback**: enable re-open first-run from tray.
20. **Issue 012 UTC backup filename**: pre-fix DST shift → duplicate filenames.

### الـ invariants التي يَجِب أن تَحيا (≥ 50)

من preservation §2 + قراءَتي:

**Single-instance + signal** (5):
1. H-01 _shutting_down one-way latch.
2. MAIN-13 atexit safety net.
3. MAIN-04 stale-lock takeover.
4. F-018 Python signal bridge.
5. MAIN-15 QTimer parent.

**Boot ordering** (8):
6. Recovery before initialize.
7. Sentry early init (R9-4).
8. R6-13 DB init error visibility.
9. R3-4 first-run wizard flow.
10. R4-13 3-role schema.
11. F-002 server startup validation.
12. F-26 plaintext refuse non-loopback.
13. SRV-TLS-RACE actual_bind_host.

**Shutdown ordering** (7):
14. R5-6 graceful drain (write_lock + uvicorn + force_exit).
15. SRV-08 cleanup ordering (drain → unsubscribe → unfreeze → release).
16. G-10 import worker stop ordering.
17. F-046 change_log unsubscribe.
18. LCH-02 thread join check (timeout 2.0s + WARNING).
19. LCH-03 release failure WARNING.
20. M-20 backup worker wait (5s).

**Daily reset** (5):
21. F-12 main-thread atomic_reset.
22. F-022 backoff reset on new day.
23. MAIN-08 give-up sentinel.
24. Dual paths (cron + Qt timer fallback).
25. F-009 re-read config after wizard (invalidate_cache).

**Signal handling** (3):
26. SIGINT/SIGTERM/SIGBREAK → flag، NOT direct call.
27. check_queue consumes flag.
28. Batch 04 SIGTERM handler.

**Process management** (4):
29. MAIN-02 fail-closed config corrupt.
30. MAIN-11 late-wizard restart with env loop guard.
31. F-001 audit: never strand user on failed respawn.
32. CR-04 wrap each setup stage.

**Tray** (3):
33. TRY-01 tray cleanup pre-hide.
34. HI-6 TypedDict callback contract.
35. F-07 R3 DB_HEALTH_DEGRADED throttled (1/300s).

**Performance** (3):
36. PERF-01 _MAX_DRAIN_BATCH = 50.
37. CR-03 bounded queue 1000 max.
38. F-015 limit drain batch (UI freeze prevention).

**Misc** (12):
39. F-021 backup worker capture (TOCTOU).
40. F-016 declare window refs (catch typos).
41. R5-5 server clock sanity check.
42. R9-4 fail loud invalid role.
43. F-006 drain write_lock pre-shutdown.
44. F-008 api_client signal shutdown.
45. CF-1 change_listener cooperative stop (2s).
46. Batch 03 MIDNIGHT_RESET_REQUESTED handler.
47. Batch 09 _RootWindow.closeEvent.
48. F-013 explicit close (not context manager).
49. F-012 atomic backup .tmp + os.replace.
50. P2 F-11 try_acquire(timeout) instead of acquire().

### الـ boundaries التي تُكسَر اليوم

من قراءَتي:
1. **main.py imports من ALL layers** (acceptable لـ orchestration role، لكن coupling عالي).
2. **main.py manages UI directly** (DEP-06 violation: Lifecycle لا يَحوي UI rendering).
3. **`_RootWindow` custom QMainWindow** في entry point file.
4. **Late-wizard restart workaround** (workaround للـ Communication's monkey-patch).
5. **main.py owns single-instance lock** (Windows-specific msvcrt).
6. **launcher.py shared with Communication**.
7. **DIAG-HTTPS process-wide tracer** (Logging concern in Lifecycle).
8. **SHOW-SPY tracer** (Logging concern in Lifecycle).
9. **Two-stage excepthook chain** (Logging concern in Lifecycle).
10. **F-12 daily_reset orchestration** (cross-layer invariant in main.py).
11. **`_install_rpc_proxies_if_client`** (Communication's monkey-patch invoked from Lifecycle).

### أسئلتي المُعلَّقَة عن Layer 07

1. **`main.py` 3,014 سطر** — كيف يَنفصل في future؟ entry point + 5 specialized files؟ — Phase 4.
2. **launcher ownership**: Lifecycle vs Communication. Manifest §4 — Phase 3 + T6.
3. **Cross-platform single-instance**: msvcrt → filelock. هل future يَعتمد cross-platform مَبدئياً؟ — Phase 4.
4. **DIAG-HTTPS + SHOW-SPY**: Logging-owned في future (Phase 6 verdict)? — Phase 4 + T10.
5. **Excepthook chain**: 2-hook → single hook with framework-managed timing? — Phase 4.
6. **Late-wizard restart**: لو monkey-patch يَختفي، الـ restart يَختفي. ربط مع Communication future. — Phase 4 + T7.
7. **F-12 daily reset**: Lifecycle ownership أم Services/Scheduler ownership؟ — Phase 4 + T6.
8. **`_RootWindow` minimize-to-tray policy**: Lifecycle أم UI؟ — Phase 4.
9. **Boot sequence**: 21-step manual → declarative DAG؟ Manifest §3.2 (Operations category)? — Phase 4.
10. **Tray cleanup**: TRY-01 7-step ownership (UI primary، Lifecycle integration)? — Phase 4.

### تَناقضات داخل current/ لاحظتُها

- **Conflict-15**: `01_overview §3.2` يَقول launcher.py 869 سطر. لكن في `08_tray_lifecycle.md` (لم أقرأه كاملاً) قد يَذكر line numbers مختلفة. هذا minor، لكن يَكشف أن line counts يَتَغَيَّروا بَعد commits — الـ documentation قد تَتَخَلَّف.
- **Conflict-16**: `10_boundary_violations §3.7` يَقول tray.py "ownership shared with UI". لكن `16_preservation §0.1` يَقول tray.py "primary UI (Lifecycle integration secondary)". متَّفقان ضمنياً، لكن الـ phrasing مختلف. الـ "primary/secondary" أَوضح.

---

> **Layer 07 synthesis مَكتوبة.**

---

# Phase 2 — synthesis عابرة للطبقات

## ما هو المشروع فعلياً (بكلامي)

**Trademark Monitor** = تَطبيق سَطح مكتب لِمراقبة قضايا/علامات تجارية مع تَنبيهات deadline-based:
- يَدير قضايا (cases) في scopes متَعَدِّدة (workspaces — trademarks، law).
- يُصَنِّف كل case حَسَب deadline → status (NA/EXPIRED/DANGER/WARNING/SAFE).
- يُرسل notifications للمستخدم بَعد thresholds مُحَدَّدَة.
- يَدعم import من Excel + export إلى Excel/iCal.
- 3 modes: standalone (single PC) / server (host on LAN) / client (UI connects to server).
- مَبني على PyQt6 + SQLite + FastAPI + APScheduler.
- ~50,000 سطر كود (الإجمالي عبر كل الطبقات).

---

## لماذا تَقَرَّر إعادة كتابته (5 أسباب جوهرية بأدلّتي)

### 1. **Boundary violations مُتَكَرِّرَة وَ مُتَعَمِّقَة**

من قراءَتي عبر كل layer، الـ violations الجوهرية:
- **UI → Repository مُباشَرَة** (FORBID-01) في 7+ ملفات UI. هذا الكسر = السَبَب الجَذري لـ monkey-patch sys.modules.
- **Engine → Repository** (FORBID-05): `database._resolve_connection_timeout` يَقرأ من `settings_db`. circular.
- **Engine → Configuration** (FORBID-06): `database.get_connection` يَقرأ `app_config`.
- **Service → UI** (FORBID-03 + FORBID-02): `scheduler.tray.show_balloon` + `notifier → QDialog`.
- **Service → Communication** (FORBID-04): `scheduler.rpc_app.record_change`.
- **Service → SQL مُباشَرَة** (FORBID-07): `import_writer → conn.execute`.
- **Domain → Repository**: `logic.py → cases_db, settings_db, database`.
- **Domain → ContextVar من Communication**: `history_db.current_user` set من rpc_app middleware.
- **utils → server/modules**: `utils/diagnostic.py imports server.rpc_app + modules.api_client`.
- **sys.modules monkey-patch** (FORBID-09) في client mode.

**عَدَد الـ violations الفعلية**: ≥ 25 violation حقيقي عَبر الطبقات. كل واحد له `_RemoteModule` workaround أو re-entrancy guard أو comment-only contract لِمَنع الـ damage.

**الدرس**: الـ codebase الحالي لا يَملك حدود مَعمارية واضحة. كل refactor صَغير يَكشف coupling خفي.

### 2. **Monolithic files مُتَعَدِّدَة (5 ملفات > 2,000 سطر)**

من قراءَتي:
- `Code/main.py`: 3,014 سطر (Lifecycle).
- `Code/server/rpc_app.py`: 3,639 سطر (Communication).
- `Code/ui/redesign/main_window.py`: 2,891 سطر (UI).
- `Code/ui/redesign/import_window.py`: 2,537 سطر (UI).
- `Code/modules/api_client.py`: 2,312 سطر (Communication).
- `Code/utils/upload_staging.py`: 2,095 سطر (Communication/Services).
- `Code/ui/redesign/table_widget.py`: 1,879 سطر (UI).
- `Code/modules/scheduler.py`: 1,405 سطر (Services).
- `Code/modules/import_writer.py`: 1,214 سطر (Services).
- `Code/modules/cases_db.py`: 2,404 سطر (Database — fat repository).
- `Code/modules/database.py`: 3,760 سطر (Database — Engine).
- `Code/modules/column_meta_db.py`: 1,155 سطر (Database).

**12 ملف > 1,000 سطر**. كل ملف يَخلط 4-8 مَسؤوليات. testing مستحيل بدون extensive setup. understanding يَتَطَلَّب hours per file.

**الدرس**: الـ architecture grew through patches، لا through design. الـ separation of concerns ضاعت في الـ growth.

### 3. **Cross-Layer invariants مُتَعَدِّدَة بِـ comment-only enforcement**

من قراءَتي، أَلتقطت ≥ 50 cross-layer contract comment-only:
- F-29 atomic update (TLS cert يَتَوقَّع SRV-10).
- F-26 tls_required default (Communication).
- MAIN-14 plaintext token validation.
- SRV-10 token preservation.
- ME-3 schema sync (DEFAULTS ↔ insert_defaults manual).
- M-01 generation guard (cases_db ↔ logic shared cache).
- HI-2 post-write hook (settings_db → logic synchronous).
- F-001 lock ordering write_lock → cycle_lock.
- F-011 mark_notified_batch raises (silent contract).
- F-012 main-thread atomic_reset.
- F-017 atomic mapping snapshot.
- F-018 deleted_at IS NULL.
- F-038 dataclass imports من rpc_types.
- KNOWN LIMITATION: caller publishes IMPORT_COMPLETED.
- F-011 heartbeat-as-mitigation tripwire.
- ... وأكثر.

كل contract = comment + (أحياناً) test pinned. **لا Protocol typed**. لا compile-time check.

**الدرس**: invariants implicit عبر الطبقات هي debt مَعماري ضخم. كل refactor قد يَكسرها بدون detect.

### 4. **مَلكية مُشتَرَكة (Shared ownership) في 13+ مكان**

من قراءَتي + Manifest §4:
- `secret_store` — Identity + Communication + (potential Security primitive).
- `settings_db` — Identity + Database.
- `path_safety` — cross-cutting File Safety (consumed by Services + Configuration).
- `messages` — UI / Error Reporting + cross-cutting.
- `startup_manager` — Identity + Lifecycle.
- `app_state._current_scope_cv` — Identity + Communication writes + Database reads.
- `ACTIVE_SCOPE` persistence — Identity + Database.
- `history_db` audit — Database storage + Logging semantics + caller writes.
- `circuit_breaker` — Reliability primitive (cross-cutting).
- `scheduler heartbeat` (R5-4) — Services + Communication.
- `change_log` — Communication + Engine.
- `/diagnostic + /metrics + /health` — Logging + Communication.
- `tray` — UI + Lifecycle.
- `launcher.py` — Lifecycle + Communication.
- `upload_staging` — Services + Communication.
- `dr_drill` — Diagnostics + Operations + Lifecycle.
- `MIDNIGHT_RESET_REQUESTED` — Cross-cutting.
- `DIAG-HTTPS` tracer — Lifecycle + Communication + Logging.

**كل واحد = توصيف للواقع، ليس design pattern**. هذا shared ownership ينتج عن غياب canonical layer لكل concern.

**الدرس**: الـ refactor المستقبلي يَحتاج Manifest واضح يَحسم مَلكية كل واحد منها (و الـ Manifest الفعلي حَسَم 15 من الـ 18 entries).

### 5. **Hidden globals + module-level state**

من قراءَتي:
- Configuration: `_config`, `_config_lock`, `_pause_count`, `_active_scope`, `_current_scope_cv`, `_import_active`, `_import_canceller`, `_entropy_cache`, `_entropy_lock`، إلخ.
- Logging: `_logger_initialized`, `_enabled`, `_release`, `_SENTRY_INIT_LAST_OUTCOME`, `_GLOBAL_HTTP_TRACE`, `_DIAG_HTTPS_TRACE_INSTALLED`.
- Database: `_local` (per-thread), `_all_connections`, `_fts_available`, `_migration_order_checked`.
- Business Logic: `_cached_thresholds`, `_dead_letter`, `_INCONSISTENCY_SEEN`, `_settings_reader`.
- Services: ~20 globals في scheduler، ~10 في upload_staging، ~5 في file_manager، notifier، ...
- Communication: 15+ globals في rpc_app، ~7 في api_client، _root + _marshaller + _subscribers في event_bus.
- UI: per-window statics + dialog_service._root + theme caches.
- Lifecycle: `_app` namespace + `_shutdown_requested` + `_shutting_down` + ~8 daily_reset globals + ...

**~100+ module-level globals عَبر الـ codebase**. كل واحد = pain point للـ testing + state isolation. Manifest §6 anti-pattern: «hidden globals بدون owner».

**الدرس**: الـ codebase grew with global state كَ default. الـ scoped state / DI patterns غائبة.

### 5+. **أسباب إضافية ثانوية**

- **PyQt6 framework lock-in عميق** (event_bus, server_watchdog, kل UI, tray, dialog_service).
- **Windows-only primitives** (DPAPI, winreg, msvcrt.locking, LOCALAPPDATA).
- **Hardcoded thresholds (50+)** عبر الـ codebase.
- **Type-safety غائبة** (raw dicts, stringly-typed keys, no NewType/Literal).
- **Marker chaos** (13+ prefixes mixed بدون unified taxonomy).
- **Ad-hoc retry/backoff implementations** (6+ different retry impls).
- **No automated full-flow integration tests** (per-layer fragmented).
- **No metrics on internal health** (write_lock contention، RPC latency، queue depth).

---

## التَحديات الرئيسية التي مَرّ بها المشروع (8 أنماط)

من قراءَتي، الـ ~250 marker تاريخي عَبر الطبقات تَكشف 8 أنماط متَكَرِّرَة:

### Pattern 1: Race conditions تَحت WAL/SMB
- **Examples**: WAL force-kill (F-005), close_all worker connections (DB-09), atomic restore (F-005), midnight cycle straddling (F-03), generation drift (F-017), cache-then-write (M-01), threshold cache (HI-2 vs event_bus async).
- **الدرس**: الـ pattern الـ الناجح: «single lock acquisition spans read+merge+write+invalidate».

### Pattern 2: Lost-update / partial state
- **Examples**: F-29 atomic update (TLS cert vs token rotation), F-008 atomic local_settings, F-011 mark_notified_batch all-or-nothing, CR-01 atomic import, F-21 batched file column writes.
- **الدرس**: «atomic ALL OR NOTHING» tied to single commit + rollback semantics.

### Pattern 3: Boundary violation symptoms (sys.modules monkey-patch)
- **Examples**: `_RemoteModule` proxy، 12 PROXY_MODULES list, MAIN-11 late-wizard restart، F-038 dataclass imports من rpc_types.
- **الدرس**: الـ root cause = UI ↔ Repository direct. الـ workaround هَش (proxy watchdog، timing-sensitive).

### Pattern 4: Comment-only contracts decay
- **Examples**: F-001 lock ordering, F-011 silent raise, F-12 main-thread, F-017 generation guard, F-26 tls_required default, MAIN-14 plaintext validation, ME-3 schema sync.
- **الدرس**: invariants documented في docstring لا تَنجح بدون test pinned أو type system enforcement.

### Pattern 5: Dual-clock + monotonic for time
- **Examples**: F-013 monotonic_ts, CB-01 dual-clock (wall + monotonic), Issue 012 UTC backup filename, CLI-15 explicit localzone, F-03 cycle_date snapshot.
- **الدرس**: «monotonic for ordering، wall for display، UTC for storage» = canonical conventions.

### Pattern 6: Fail-loud > fail-closed > fail-silent
- **Examples**: F-002 (config malformed), F-005 (empty paths), F-006 (explicit ConfigError), MAIN-02 (config corrupt → exit), MAIN-14 (post-decrypt token validation), F-001 files_root (no silent swallow), CFG-01 fail-hard على encryption.
- **الدرس**: «explicit error type + clear message + abort > silent default + WARN log».

### Pattern 7: Defensive wrappers + best-effort enrichment
- **Examples**: defensive sentry scrubber wrapper, F-08 P4 best-effort enrichment policy, F-039 user-confirmed date detection, F-37 formula scrubbing + None + log, capture_exception never crashes.
- **الدرس**: «defensive layer absorbs failures from layer below + reports + still produces output».

### Pattern 8: Test-pinned invariants
- **Examples**: test_F004_concurrent_first_call, test_app_config_F29_update_atomic, test_F008_sentry_salt_per_install, test_F008_diagnostic_redaction, test_settings_window_diagnostic_report_invokes_redact_text (AST guard), test_rpc_logger_does_not_propagate, test_F011_mark_notified_tombstone.
- **الدرس**: invariants حَرجة → pinned by test، خَصوصاً الـ tripwire-protected ones.

---

## الأخطاء النَمطية المُتَكَرِّرَة (8 anti-patterns حقيقية)

من قراءَتي عَبر الطبقات:

### A1: Module-level globals كـ authoritative state
~100+ globals. testing setup/teardown مَكلف. لا scope isolation. Manifest §6 anti-pattern.

### A2: Comment-only invariants
≥ 50 cross-layer contract documented في docstring فقط. RULES §7.2 anti-pattern.

### A3: Hidden Cross-layer contracts
F-29، F-001، F-011، F-12، F-017، F-018، MAIN-14، SRV-10، ME-3، M-01، HI-2، KNOWN: caller publishes — كلها cross-layer invariants غير explicit Protocol/typed.

### A4: sys.modules monkey-patch
RULES §3 FORBID-09. الـ root cause لـ كل client-mode timing fragility.

### A5: Fat repository / monolithic file
12 ملف > 1,000 سطر. cases_db (5 concerns)، rpc_app (8 concerns)، main_window (8 concerns).

### A6: Marker chaos
13+ prefixes mixed (F-NN، R-NN، MAIN-NN، LOG-NN، SRV-NN، BUG-NN، Batch NN، إلخ). Manifest §8 يَطلب unified taxonomy.

### A7: Hardcoded thresholds + paths + constants
50+ hardcoded. لا centralized policy. configuration injection غير مُسْتَخدَم.

### A8: Layer concern leakage
- DIAG-HTTPS + SHOW-SPY + Sentry init في main.py (Lifecycle).
- /diagnostic + /metrics + /health في rpc_app (Communication).
- AUDIT_LOG_FAILURE في history_db (Database).
- Threshold cache في logic.py (BL).
- 9 manual lock acquisitions في metrics builder.

كل layer تَملك أشياء لا تَخصها.

---

## المخاطر التي يَجب أن يَحلّها future (الـ benchmark لـ Phase 4)

> هذه قائمة المَخاطر التي سأَختبر بها كل layer future. لو future لم يُحَلّ مَخاطرة هنا → finding.

### Risk-Block 1: Boundary violations
- R1.1: UI → Repository direct (FORBID-01) — يَجب closure عبر Application Services.
- R1.2: Engine → Repository (FORBID-05) — Configuration injects values into Engine.
- R1.3: Engine → Configuration (FORBID-06) — Configuration passes config إلى Engine.
- R1.4: Service → UI (FORBID-03 + FORBID-02) — events/contracts.
- R1.5: Service → Communication direct (FORBID-04) — scheduler emits trigger، Communication owns transport.
- R1.6: Service → SQL مباشرة (FORBID-07) — Repository contract.
- R1.7: Domain → Repository (logic → cases_db) — DI / contract.
- R1.8: utils → server/modules (FORBID-08).
- R1.9: sys.modules monkey-patch (FORBID-09) — explicit DI / SDK / proxy classes.
- R1.10: UI → Engine lifecycle — maintenance contract.
- R1.11: UI → Schema mutation — permission-gated API.
- R1.12: UI → history_log direct — audit ownership clarified (DB-05).
- R1.13: utils.logger.LOG_PATH → UI/server (FORBID-10) — path exposed via Logging contract.

### Risk-Block 2: Monolithic files
- R2.1: main.py 3,014 سطر — entry point + 5 specialized files؟
- R2.2: rpc_app.py 3,639 سطر — FastAPI app + middleware + endpoints + persistence + observability.
- R2.3: api_client.py 2,312 سطر — HTTP client + remoting + idempotency.
- R2.4: cases_db 2,404 سطر — Repository + Domain Logic + Application Service.
- R2.5: database.py 3,760 سطر — Connection + Migrations + Recovery + WAL + FTS.
- R2.6: main_window 2,891 + import_window 2,537 + table_widget 1,879 — UI re-architecture.

### Risk-Block 3: Cross-layer invariants
- R3.1: ≥ 50 comment-only contracts → Protocol typed أو test-pinned.
- R3.2: F-001 lock ordering (write_lock chain) — explicit ordering primitive.
- R3.3: F-011 mark_notified_batch raises — explicit interface.
- R3.4: F-12 main-thread atomic_reset — Cross-Cutting MainThreadDispatcher.
- R3.5: F-017 generation guard — explicit interface.
- R3.6: F-29 atomic update — Configuration owns invariant.
- R3.7: ME-3 schema sync — automated mechanism (not manual comment).
- R3.8: HI-2 post-write hook — synchronous hook contract.

### Risk-Block 4: Shared ownership (13+ items)
- R4.1: secret_store ownership — Identity vs Communication vs Security primitive.
- R4.2: settings_db schema sync — automated mechanism.
- R4.3: history_db audit storage vs observability — Manifest §4.1 (Governance، 3-way split).
- R4.4: ACTIVE_SCOPE ownership — Identity vs Database.
- R4.5: circuit_breaker — Reliability primitive (Manifest §4.2 Governance).
- R4.6: scheduler heartbeat (R5-4) — Manifest §4.3.
- R4.7: change_log — Communication writer + Engine schema.
- R4.8: /diagnostic + /metrics + /health — Logging vs Communication.
- R4.9: tray ownership — UI primary، Lifecycle integration secondary.
- R4.10: launcher.py — Lifecycle vs Communication.
- R4.11: upload_staging — Services vs Communication.
- R4.12: path_safety + messages — cross-cutting.
- R4.13: MIDNIGHT_RESET_REQUESTED ownership.

### Risk-Block 5: Globals
- R5.1: ~100+ module-level globals → DI / scoped state / AppContext.
- R5.2: `_app` namespace في main.py.
- R5.3: per-module globals في scheduler، rpc_app، api_client، event_bus، logger، sentry_setup.

### Risk-Block 6: Technology/Framework lock-in
- R6.1: PyQt6 (event_bus، server_watchdog، dialog_service، theme، windows، tray).
- R6.2: Windows-only primitives (DPAPI، winreg، msvcrt.locking، LOCALAPPDATA).
- R6.3: SQLite + WAL + SMB.
- R6.4: APScheduler.
- R6.5: pandas + openpyxl.
- R6.6: sentry-sdk.

### Risk-Block 7: Anti-pattern propagation
- R7.1: Module-level globals (A1).
- R7.2: Comment-only invariants (A2).
- R7.3: Hidden contracts (A3).
- R7.4: sys.modules monkey-patch (A4).
- R7.5: Fat files (A5).
- R7.6: Marker chaos (A6).
- R7.7: Hardcoded thresholds (A7).
- R7.8: Layer concern leakage (A8).

### Risk-Block 8: Behavioral preservation
- R8.1: ≥ 250 historical fixes preserved in future (per layer summary).
- R8.2: Soft delete + 30-day Undo window.
- R8.3: All-or-nothing batch semantics.
- R8.4: Atomic recovery from crash (4-layer F-005).
- R8.5: Audit trail survives hard delete.
- R8.6: Lock-step metadata + indexes.
- R8.7: Validate-then-write atomic snapshot.
- R8.8: Pre-import safety net.
- R8.9: Tombstone-aware uniqueness + search.
- R8.10: Per-scope independence.
- R8.11: Failure tolerance في audit + cleanup.

---

> **Phase 2 synthesis مَكتوبة.**
> **Phase 3 — Manifest classification + claims audit.**

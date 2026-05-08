# 13 — Boundary Violations (Configuration & Identity)

## 1. الغرض

تَجميع كل كسور الحدود التي تَخص Configuration & Identity.

## 2. الفكرة الأساسية

`IDEA.md` + `00_INITIAL_LAYER_MAP.md` يُحَدِّدان Configuration & Identity كـ:
> "تحفظ إعدادات التطبيق، تدير الأسرار، وتحدد الدور (standalone/server/client)."
> "ما لا تفعله: تخزين بيانات الأعمال، عرض، أو تطبيق قواعد العمل."

الواقع الحالي **نظيف بدرجة كبيرة** — معظم الكسور هي **shared ownership** أكثر من boundary violations حقيقية.

## 3. الكسور المُكتَشَفة

### 3.1 secret_store ← shared with Communication (boundary unclear)

**الموقع**: `utils/secret_store.py` (662 سطر).

**الكسر**: مَلكية مُشْتَرَكة بين Configuration & Identity (token at-rest = identity material) و Communication (security primitive للـ pairing/auth).

**الأثر**:
- token at-rest = Identity concern.
- TLS fingerprint pinning + invite signature = Communication concern.
- secret_store يَخدم كليهما.

**الحالة في future**: مرشح للحسم في `future/`. single owner مَطلوب. الشكل التنفيذي مَفتوح (Identity-owned vs Communication-owned vs cross-cutting Security primitive).

### 3.2 settings_db ← shared with Database

**الموقع**: `modules/settings_db.py` (684 سطر).

**الكسر**: مَلكية أساسية = Database. Configuration & Identity تَستهلكه.

**الأثر**:
- DB-backed settings = Database storage.
- Schema (StrEnum keys + DEFAULTS) = Configuration & Identity.
- ME-3 sync = manual cross-layer responsibility.

**الحالة في future**: مرشح للحسم. شكل sync (manual vs migration tool vs single source) مَفتوح.

### 3.3 path_safety ← cross-cutting File Safety primitive

**الموقع**: `utils/path_safety.py` (194 سطر).

**الكسر**: ليس Configuration-specific. مَلكيته cross-cutting (File Safety).

**الأثر**:
- consumed by file_manager، upload_staging، import pipeline (Services & Jobs).
- consumed by Configuration consumers (paths في app_config).
- لا layer-specific ownership.

**الحالة في future**: مرشح. standalone primitive (cross-cutting).

### 3.4 messages ← UI / Error Reporting

**الموقع**: `utils/messages.py` (95 سطر).

**الكسر**: ليس Configuration-specific. مَلكيته UI / Error Reporting.

**الأثر**:
- maps ConfigError → Arabic.
- maps RPCError + AuthenticationError → Arabic.
- مَكان عَيش الـ catalog مُسْتَقِل.

**الحالة في future**: مرشح. UI layer ownership أو i18n service.

### 3.5 startup_manager ← Lifecycle / Deployment

**الموقع**: `utils/startup_manager.py` (212 سطر).

**الكسر**: auto-startup = lifecycle decision. مَلكية مُشْتَرَكة مع Lifecycle layer.

**الأثر**:
- Windows Registry mutation = system-level operation.
- Identity decision (هل التَطبيق يَنطلق مع OS؟).

**الحالة في future**: مرشح. Lifecycle vs Identity ownership مَفتوح.

### 3.6 app_state ContextVar ← consumed by middleware

**الموقع**: `utils/app_state.py:40` (`_current_scope_cv`).

**الكسر**: ContextVar set من Communication middleware (rpc_app).

**الأثر**:
- Identity defines ContextVar.
- Communication writes (per-request).
- DB Layer reads (cases_db._resolve_scope).
- Cross-layer contract.

**الحالة في future**: acceptable cross-cutting. ContextVar pattern مَفهوم.

### 3.7 setting_keys + settings_db ME-3 sync

**الموقع**: `utils/setting_keys.py:28` comment.

**الكسر**: DEFAULTS في setting_keys MUST sync مع settings_db.insert_defaults() manually.

**الأثر**:
- drift risk على schema change.
- documented في comment فقط.

**الحالة في future**: مرشح. شكل sync (manual vs tool vs single source) مَفتوح.

### 3.8 app_config ← secret_store (tight coupling)

**الموقع**: `utils/app_config.py:287-290، 364-382، 553-567`.

**الكسر**: app_config encrypt/decrypt token عبر secret_store.

**الأثر**:
- لو secret_store API يَتَغَيَّر → app_config breaks.
- token encryption coupled مع config persistence.

**الحالة في future**: acceptable لأن tight coupling = single concern (token at-rest). لكن boundary غير واضح.

### 3.9 helpers ← consumed by ALL layers

**الموقع**: `utils/helpers.py`.

**الكسر**: BASE_DIR + DB_PATH + CASE_FILES_DIR + STAGING_DIR consumed everywhere.

**الأثر**: acceptable cross-cutting foundation. Role model.

### 3.10 app_config role-based path routing (files_root)

**الموقع**: `utils/files_root.py`.

**الكسر**: files_root reads role + paths من app_config.

**الأثر**: acceptable (Configuration owns role + paths، files_root translates to runtime Path).

### 3.11 startup_manager ← uses APP_NAME from helpers

**الموقع**: `utils/startup_manager.py`.

**الكسر**: cross-cutting consumption.

**الأثر**: acceptable.

### 3.12 app_state ← settings_db indirect via load_active_scope_from_settings

**الموقع**: `utils/app_state.py:263`.

**الكسر**: app_state imports settings_db (Repository).

**الأثر**:
- on-boot ACTIVE_SCOPE persistence.
- acceptable cross-cutting.

**الحالة في future**: مرشح. مَن يَملك ACTIVE_SCOPE persistence (Identity vs Database)?

### 3.13 settings_window ← startup_manager + local_settings + settings_db + app_config

**الموقع**: `ui/settings_window.py` (UI layer).

**الكسر**: UI directly mutates Configuration & Identity state.

**الأثر**:
- acceptable UI pattern (Settings dialog).
- لكن Configuration & Identity exposed publicly.

**الحالة في future**: acceptable.

### 3.14 secret_store → utils.helpers.BASE_DIR

**الموقع**: `utils/secret_store.py:150`.

**الكسر**: Identity primitive consumes Identity foundation. acceptable.

### 3.15 No DB writes from Configuration & Identity (except settings_db touched-by)

**الموقع**: app_config + local_settings = file-based.

**الأثر**: clean separation. acceptable.

## 4. كسور هيكلية إضافية

### 4.1 11 ملفات صغيرة + متوسطة
أحجام مَعقولة:
- app_config 645، secret_store 662، settings_db 684 (touched-by).
- app_state 364، helpers 187، setting_keys 206، startup_manager 212، path_safety 194.
- local_settings 134، files_root 96، messages 95.

**No "fat layer" anti-pattern**.

### 4.2 Module-level globals
- app_config: `_config`، `_config_lock`.
- app_state: `_lock`، `_pause_count`، `_active_scope`، `_current_scope_cv`، `_import_active`، `_import_canceller`.
- secret_store: `_entropy_cache`، `_entropy_cache_hash`، `_entropy_lock`.
- local_settings: `_lock`.
- helpers: BASE_DIR + paths.

~12 globals total. acceptable.

### 4.3 Hidden cross-layer contracts
- ME-3 sync (setting_keys ↔ settings_db).
- M-01 generation guard (settings_db + logic + cases_db).
- HI-2 post-write hook (settings_db + logic).
- ACTIVE_SCOPE flow (app_state + setting_keys + settings_db + UI).
- F-004 entropy lock invariant (secret_store).
- F-29 atomic update (app_config).
- F-26 tls_required default (app_config + Communication).
- MAIN-14 plaintext token (app_config + Communication).
- SRV-10 token preservation (app_config).

### 4.4 Multiple DPAPI / Fernet / plaintext tiers
- secret_store has 3 tiers.
- legacy DPAPI envelope compat.
- Tier 3 plaintext = WARNING only.

### 4.5 Hardcoded values
- 32-byte entropy file size.
- 200-char filename max_len.
- 30 ALERT_THRESHOLD_DAYS، 7 DANGER_THRESHOLD_DAYS.
- 500 SQLITE_BATCH_CHUNK، 5000 DEAD_LETTER_MAX.
- 5 _DEFAULT_MAX_BACKUPS.
- 10 staging_promote_timeout default.

### 4.6 Windows-only primitives
- DPAPI (secret_store Tier 1).
- winreg (startup_manager).
- LOCALAPPDATA env var (helpers).

## 5. ملخّص الجدول

| الكسر | الاتجاه | الخطورة | تقرير | الحالة في future |
|-------|---------|---------|------|---------------------|
| secret_store shared with Communication | shared ownership | متوسطة-عالية | 04 | مرشح — single owner |
| settings_db shared with Database | shared ownership | متوسطة | 11 | مرشح — sync mechanism |
| path_safety = cross-cutting primitive | not Identity-owned | منخفضة | 09 | مرشح — standalone |
| messages = UI / Error Reporting | not Identity-owned | منخفضة | 10 | مرشح — UI ownership |
| startup_manager shared with Lifecycle | shared ownership | منخفضة | 08 | مرشح |
| app_state ContextVar consumed by middleware | acceptable cross-cutting | منخفضة | 03 | acceptable |
| ME-3 sync manual | brittle | متوسطة | 06 + 11 | مرشح — auto sync |
| app_config ↔ secret_store tight | acceptable | منخفضة | 02 + 04 | acceptable (single concern) |
| helpers consumed by ALL | role model | — | 07 | acceptable foundation |
| app_config → files_root role-based | acceptable | منخفضة | 02 + 07 | acceptable |
| startup_manager ← APP_NAME | acceptable | منخفضة | 08 | acceptable |
| app_state ← settings_db (ACTIVE_SCOPE) | shared ownership | منخفضة | 03 + 11 | مرشح — owner of ACTIVE_SCOPE |
| settings_window → all Identity | UI mutation | منخفضة | — | acceptable |
| Multiple secret tiers | trade-off | منخفضة | 04 | acceptable trade-off |
| Hardcoded values | rigid | منخفضة | various | مرشح — configurable |
| Windows-only primitives | platform | متوسطة | 04 + 08 | مرشح — cross-platform |

## 6. ما يَعمل بشكل صحيح

### 6.1 Most files = clean primitives
- helpers، setting_keys، messages، app_state = no project imports.
- path_safety = pure stdlib.
- startup_manager = no DB / event_bus.
- local_settings = no project imports.

### 6.2 No "fat layer"
File sizes balanced. Largest = secret_store 662 (shared with Communication anyway).

### 6.3 No DB writes from core Identity
app_config + local_settings = file-based.
settings_db = Database-owned (touched-by).

### 6.4 Atomic write patterns
- app_config: tmp + os.replace + lock.
- local_settings: tmp + os.replace + lock.
- secret_store entropy file: write + verify + bind cache.

### 6.5 Fail-closed validation
- ConfigError raised على missing fields.
- LocalSettingsError raised on strict-mode malformed.
- DataDirectoryError raised on mkdir failure.
- F-001 files_root no silent fallback.
- F-005 reject empty paths.

### 6.6 Tripwire-protected invariants
- F-004 entropy lock (CRITICAL).
- F-29 atomic update.
- MAIN-11 always-quote.
- F-26 tls_required default True.
- 2026-04-18 path unification.
- F-11 NO mkdir at import.

### 6.7 Tests pinned
- F-004 critical invariant.
- F-29 atomic update.
- F-005 reject empty paths.
- F-008 local_settings atomic.

## 7. ملاحظات للمستقبل

### 7.1 الـ Closure (للـ future)
الـ configuration_and_identity/future مَفتوح. الـ candidates للـ refactor (لا قرارات):
1. حسم secret_store ownership (Identity vs Communication vs Security primitive).
2. حسم settings_db schema sync mechanism (manual vs tool).
3. تَوضيح ACTIVE_SCOPE ownership.
4. فَك Windows-only primitives (DPAPI، winreg).
5. نَقل path_safety + messages إلى cross-cutting layers.
6. تَنظيم 3-tier settings (file، per-PC، DB) بشكل أوضح.
7. الحفاظ على atomic write patterns + fail-closed validation.

> الشكل التنفيذي **مَفتوح للنقاش**. كاتب `future/` يُقَرِّر.

### 7.2 ما يَنتقل سلوكياً
documented في 19 (Preservation Summary).

### 7.3 ما لا يَنتقل بشكله الحالي
documented في 19 (Preservation Summary).

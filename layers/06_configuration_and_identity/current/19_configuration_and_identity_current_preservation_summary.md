# 19 — Configuration & Identity / current — Preservation Summary + Closure Note

> **هذا الملف هو أهم ملف لكاتب `future/`.**
> ليس مجرد تجميع للتقارير 01–18 — هو **filter قرار**: ماذا يَنتقل سلوكياً، وماذا يُتْرَك للحسم في `future/`.

---

## §0. Ownership Note

**بعض الضمانات أدناه لا تُنَفِّذها هذه الطبقة وحدها. دور هذه الطبقة في `future/` هو احترام هذه الضمانات وعدم تجاوزها، أما ملكية التنفيذ النهائية فتُحسم في `future/`.**

| الضمان | المالك الفعلي | علاقة Configuration & Identity |
|--------|----------------|---------------------------------|
| Token at-rest 3-tier encryption (F-004 + F-27 + F-027 + SS-01) | secret_store | **مَلكية مُشْتَرَكة** مع Communication / Security |
| Self-describing prefixes (dpapi:، fernet:) | secret_store | **مَلكية مُشْتَرَكة** مع Communication |
| Legacy DPAPI envelope compat | secret_store | **مَلكية مُشْتَرَكة** |
| ME-3 schema sync | setting_keys (Identity) + settings_db (Database) | Identity defines DEFAULTS، Database stores |
| ACTIVE_SCOPE persistence flow | app_state (Identity) + setting_keys + settings_db (Database) + UI | **مَلكية مُشْتَرَكة** — ownership غير مَحسوم |
| M-01 generation guard | setting_keys + settings_db (Database) + logic (BL) | Identity defines key، Database exposes counter، BL consumes |
| HI-2 post-write hook | settings_db (Database) + logic (BL) | shared between Database + BL — Identity not owner |
| PATH-01 + M6 sanitization | path_safety (cross-cutting) | **مَلكية: cross-cutting File Safety** — Identity is consumer |
| Arabic message catalog | messages (UI / Error Reporting) | **مَلكية: UI / Error Reporting** — Identity is consumer |
| Auto-startup HKCU Registry | startup_manager | **مَلكية مُشْتَرَكة** مع Lifecycle |
| F-26 tls_required default True | app_config (Identity) | Communication consumes |
| MAIN-14 plaintext token validation | app_config (Identity) + secret_store | Communication consumes |
| SRV-10 token preservation across DPAPI | app_config (Identity) | TLS cert update flow consumes |
| F-29 atomic update | app_config (Identity) | TLS cert auto-gen + token rotation consume |
| BASE_DIR foundation | helpers (Identity) | all layers consume |
| F-11 NO mkdir at import | helpers (Identity) | all consumers |
| 2026-04-18 path unification | helpers (Identity) | DB layer + Services consume |
| R7-1 ContextVar per-request scope | app_state (Identity) | Communication middleware writes، DB enrichment reads |
| F-012 ContextVar replaces freeze/unfreeze | app_state (Identity) | server-mode isolation |
| Cycle protection breaker | circuit_breaker (Reliability primitive) + scheduler (Services) | **NOT Identity-owned** |
| Persist-first change_log (error.md #23) | rpc_app (Communication) + Engine | **NOT Identity-owned** |

> **قاعدة الـ single-owner لـ cross-layer invariants** (إلزامية في `future/`):
> أي invariant مُتَّقاسَم بين طبقتين أو أكثر يَجِب أن يَكون له **مالك واحد محسوم** في `future/`، وليس مُوَزَّعاً كما هو الآن في current. الـ "shared ownership" المَوصوفة أعلاه هي حالة **current** التي تَحتاج حسماً، **ليست design pattern مَطلوب نَقله**.

---

## §0.5. ملاحظة على نطاق الطبقة (Scope Clarification)

**الطبقة الحالية تَجمع عدة أنواع من configuration / identity tasks تحت سقف واحد**:

| النوع | الملفات | المسؤولية |
|-------|---------|------------|
| **Process-wide config** | app_config.py | role، token، paths، server endpoint، TLS، tuning |
| **Per-PC config** | local_settings.py | theme، START_ON_BOOT، notifications_enabled_on_this_pc |
| **DB-backed settings** | settings_db.py (touched-by) | thresholds، system flags، UI prefs، ACTIVE_SCOPE |
| **Schema constants** | setting_keys.py | StrEnum keys + Events + DEFAULTS + range constraints |
| **Secret/identity material** | secret_store.py (shared with Communication) | 3-tier token encryption |
| **Identity state** | app_state.py | ContextVars (active scope + per-request scope) + pause + import slot |
| **Path foundation** | helpers.py + files_root.py | BASE_DIR + DATA_DIR + role-based attachment root |
| **Auto-startup** | startup_manager.py (shared with Lifecycle) | Windows Registry HKCU\Run |
| **Path safety** | path_safety.py (cross-cutting) | sanitization + containment |
| **Error catalog** | messages.py (UI / Error Reporting) | Arabic message strings |

**التقسيم النهائي غير مَحسوم**:
- قد تَنفصل **Secret Store** كـ standalone Security layer.
- قد تَنتقل **path_safety + messages** إلى cross-cutting layers (File Safety + UI / i18n).
- قد تَنتقل **startup_manager** إلى Lifecycle.
- قد تَنفصل **DB-backed settings** كـ Database concern.
- قد تَنفصل **per-PC config** عن **process-wide config**.

> هذا التقسيم مَفتوح للحسم في `future/`. التحليل هنا يُعامل كل هذه الملفات كـ "طبقة Configuration & Identity" **لأغراض التَوصيف فقط**، وليس كقرار مَلكية نهائي.

---

## §1. ما لا يجوز أن يَضيع (Invariants & Guarantees)

> **ملاحظة قراءة §1**: الـ items أدناه = **سلوكيات وضمانات مَطلوبة**، وليست **تنفيذات مُلْزِمة**. حين تَجد مرجعاً تنفيذياً (مثل "DPAPI envelope"، "JSON file"، "RLock"، "tmp + os.replace"، "ContextVar")، اقرأه كـ:
> - **الضمان السلوكي** = ما يَجب الحفاظ عليه (token at-rest، atomic config write، per-request scope isolation، fail-closed validation).
> - **الشكل التنفيذي بين قوسين** = الحالة الحالية (current implementation history)، **مَفتوحة للحسم في `future/`**.

### 1.1 Process-wide Config (app_config)

- **3-role schema** (R4-13): standalone / server / client + explicit `_REQUIRED_BY_ROLE`.
- **APP_VERSION single source** (F-11 / R7-4).
- **CFG-01 atomic config write**: read + parse + validate + write + cache-invalidate تحت `_config_lock`.
- **F-29 atomic update_atomic**: read-merge-write under SINGLE lock acquisition.
- **F-002 fail-closed validation**: malformed target / missing fields / empty paths → ConfigError.
- **F-005 reject empty path strings** (prevent CWD resolution).
- **F-006 explicit ConfigError** (get_staging_paths).
- **F-26 tls_required default True** (no silent HTTP downgrade).
- **MAIN-14 plaintext token validation** post-decrypt (≥ 32 chars).
- **SRV-10 token preservation** across DPAPI identities.
- **CFG-01 fail-hard على encryption failure** (no plaintext fallback).
- **Issue 009 invalidate cache** على canonical save.
- **STARTUP-01 RLock double-check**.
- **Batch 05 / Snake.md 7.20**: DPAPI on-disk + plaintext in-memory.

### 1.2 Token at-rest (secret_store) — shared with Communication

- **3-tier encryption** (DPAPI / Fernet / plaintext + WARNING).
- **Self-describing prefixes** (dpapi:، fernet:).
- **F-004 entropy lock invariant** (CRITICAL — DO NOT loosen).
- **F-27 per-install entropy** (32-byte file).
- **F-027 cache-integrity check** (SHA-256 hash).
- **SS-01 LOCAL_MACHINE scope justified** (LOCALAPPDATA ACL + F-27 mitigation).
- **Legacy DPAPI envelope compat** (forward migration على save).
- **Post-write entropy verification** (AV interference detected).
- **Tier 3 plaintext WARNING visibility**.

### 1.3 Identity State (app_state)

- **R7-1 ContextVar per-request scope** (RPC isolation).
- **F-012 ContextVar replaces freeze/unfreeze** (R6-6 dead code removed).
- **F-17 RLock re-entrant** (callback-safe).
- **Active scope vs current scope distinction** (UI singleton vs RPC ContextVar).
- **load_active_scope_from_settings()** (boot flow).
- **Batch 07 / Snake.md 6.13 pause counter** (multi-window).
- **Mismatched resume WARN**.
- **F-04 import slot context manager**.
- **G-10 import cancellation protocol**.
- **F-18 Qt event loop pumping** (wait_for_import_idle).
- **No project imports** (foundation pattern).

### 1.4 Per-PC Config (local_settings)

- **F-008 atomic write** (lock + tmp + os.replace).
- **Permissive read / strict write** dual modes.
- **R3-6 notifications_enabled_on_this_pc** (per-PC opt-out).
- **No project imports** (foundation pattern).

### 1.5 Schema Constants (setting_keys)

- **ME-3 centralized thresholds** (DEFAULT_ALERT_THRESHOLD_DAYS = 30، DEFAULT_DANGER_THRESHOLD_DAYS = 7).
- **LO-1 bounded constants** (SQLITE_BATCH_CHUNK = 500، DEAD_LETTER_MAX = 5000).
- **No imports from project** (framework-independent).
- **StrEnum + DB CHECK alignment**.
- **Range constraints documented** (CHECK_INTERVAL >= 1، ALERT_THRESHOLD >= 1، DANGER >= 1، HISTORY_RETENTION >= 30 or 0).
- **Events typed enum** (15+ event types).

### 1.6 Path Foundation (helpers)

- **2026-04-18 path unification** (LOCALAPPDATA dev + frozen).
- **F-11 NO mkdir at import** (ensure_dirs from main only).
- **F-002 fail-loud per-path** (DataDirectoryError preserves __cause__ + .path).
- **R2-11 STAGING_DIR** (shared upload staging root).
- **cleanup_backups graceful** على unlink failure.
- **cleanup_backups max_n parameter** (no settings_db circular).
- **No project imports**.

### 1.7 Role-based Routing (files_root)

- **F-001 fail-closed** (no silent exception swallow).
- **F-005 defence-in-depth** (empty path check at routing time).
- **Standalone fallback** (first-run works without config).

### 1.8 Auto-startup (startup_manager) — shared with Lifecycle

- **MAIN-11 always-quote startup path** (metacharacter handling).
- **Frozen-only execution** (skip dev mode).
- **Path mismatch detection** (case-insensitive).
- **OSError graceful** (return False).
- **No admin required** (HKCU scope).

### 1.9 Path Safety (path_safety) — cross-cutting

- **PATH-01 collapse + UNC normalize**.
- **M6 NFC normalization** (decomposed-form collisions blocked).
- **Windows reserved name blocking**.
- **Trailing dots/spaces strip**.
- **NUL byte / control char rejection**.
- **NTFS ADS colon rejection**.
- **Length cap (200)**.
- **Documented non-defense (symlinked root + operator ACL)**.

### 1.10 Error Catalog (messages) — UI / Error Reporting

- **Graceful fallback** (missing key → returns key، format error → returns template).
- **No project imports**.
- **Self-describing exception types** (ConfigError، LocalSettingsError، DataDirectoryError، PathEscapeError، UnsafeFilenameError).

### 1.11 Cross-cutting Patterns

- **Atomic write** (tmp + os.replace + retry) — reused في app_config + local_settings + secret_store entropy.
- **Module-level lock** + **double-check pattern** — reused في app_config + secret_store.
- **Self-describing exception types** — reused.
- **No project imports** (most files = framework-independent foundation).

---

## §2. ما يجب الحفاظ عليه كسلوك لا كتنفيذ

> فرّق بين الضمان المطلوب وطريقة التنفيذ الحالية.

| الضمان المَطلوب (يَنتقل) | الشكل التنفيذي الحالي (لا يُلْزَم) |
|---------------------------|-----------------------------------|
| 3-role schema with explicit required fields | `_REQUIRED_BY_ROLE` dict في app_config |
| Atomic config write | tmp + os.replace + RLock + cache-invalidate |
| Atomic config update under single lock | `update_atomic()` في app_config |
| Token at-rest encrypted (3-tier) | DPAPI / Fernet / plaintext في secret_store |
| Self-describing encryption prefixes | `dpapi:` / `fernet:` strings |
| Per-install entropy | 32-byte file `.secret_entropy.bin` |
| Cache-integrity check | SHA-256 hash on every call |
| Token preservation across identities | skip_token_reencrypt=True default |
| Plaintext token validation post-decrypt | MAIN-14 ≥ 32 chars |
| Fail-closed على encryption failure | CFG-01 ConfigError raise |
| Per-request scope isolation | ContextVar (`_current_scope_cv`) |
| Active scope persistence | settings_db.ACTIVE_SCOPE row |
| Re-entrant lock for callbacks | F-17 RLock |
| Multi-window pause coordination | Batch 07 / Snake.md 6.13 counter |
| Import slot protection | F-04 context manager |
| Import cancellation cooperative | G-10 register_import_canceller |
| Per-PC settings (theme، startup، notifications) | local_settings.json file |
| Atomic per-PC write | F-008 lock + tmp + os.replace |
| Permissive read / strict write | dual-mode `_read(strict=)` |
| Centralized thresholds | ME-3 setting_keys constants |
| Bounded constants | LO-1 SQLITE_BATCH_CHUNK + DEAD_LETTER_MAX |
| Schema-DB alignment | StrEnum + DB CHECK |
| Range constraints documented | comments في setting_keys |
| Path foundation single source | helpers.py constants |
| 2026-04-18 path unification | LOCALAPPDATA dev + frozen |
| NO mkdir at import | ensure_dirs() from main |
| Fail-loud per-path | DataDirectoryError + .path |
| Role-based attachment routing | files_root.get() |
| Fail-closed على misconfig | ConfigError everywhere |
| Auto-startup HKCU Registry | winreg HKCU\Run entry |
| Always-quote startup path | MAIN-11 |
| Frozen-only Registry ops | _is_frozen check |
| Path containment | PATH-01 realpath + relative_to |
| Filename sanitization | sanitize_user_filename + Windows reserved |
| NFC normalization | M6 unicodedata.normalize |
| Documented non-defense (symlinked root) | docstring + operator ACL |
| Error catalog graceful fallback | msg() returns key on missing |

> **مثال**: لا تَقُل "يَجِب نقل DPAPI". قُل: "يَجِب الحفاظ على token at-rest encryption + per-install entropy + cache-integrity check + service-account-friendly scope، أما شكل الـ cipher فيُحَسَّم لاحقاً (HSM، cloud KMS، DPAPI، Fernet، إلخ)."

---

## §3. Anti-patterns التي لا يَجِب نقلها

> هذه ليست قرارات للـ `future/` — لكنها **مرشحة للحسم**. الشكل التنفيذي مفتوح.
>
> **مهم**: العَناصر أدناه (وخاصة 3.1 — 3.5) هي **shared ownerships / cross-layer concerns** — أي أنها ليست boundary violations حقيقية مثل scheduler ← UI، بل **علامات استفهام معمارية** يَجِب حسمها في `future/`.

### 3.1 secret_store ownership shared with Communication
- **مرشح للحسم في `future/`**: single owner (Identity vs Communication vs cross-cutting Security primitive).
- التَحدي: token at-rest = identity، TLS pinning + invite signature = Communication. الشكل التنفيذي مَفتوح.

### 3.2 settings_db schema sync (ME-3) manual
- **مرشح للحسم**: automated sync mechanism (vs manual sync as documented in setting_keys line 28).

### 3.3 path_safety + messages = cross-cutting (not Identity-owned)
- **مرشح للحسم**: nodes أنها cross-cutting primitives (File Safety + i18n / UI Error Reporting). مَكان عَيشها مَفتوح.

### 3.4 startup_manager shared with Lifecycle
- **مرشح للحسم**: Identity decision (هل auto-start؟) vs Lifecycle (system-level Registry op).

### 3.5 ACTIVE_SCOPE ownership shared (Identity + Database)
- **مرشح للحسم**: single owner.

### 3.6 secret_store ↔ app_config tight coupling
- acceptable لأن single concern (token at-rest).
- **مرشح للحسم**: separation possible if secret_store becomes standalone Security service.

### 3.7 Hidden cross-layer contracts
- F-29، F-26، MAIN-14، SRV-10، Issue 009، F-004، F-27، F-027، ME-3، M-01، HI-2.
- documented في comments / docstrings.
- **مرشح للحسم**: explicit Protocol / abstract base / typed contract.

### 3.8 Hardcoded thresholds (10+)
- documented في 18.
- **مرشح للحسم**: configuration injection.

### 3.9 Single-file JSON storage (app_config)
- adding optional fields = code change في DEFAULTS.
- **مرشح للحسم**: schema versioning + migration tool.

### 3.10 Hardcoded `_REQUIRED_BY_ROLE` + `_PATH_FIELDS_BY_ROLE`
- adding role = code change.
- **مرشح للحسم**: declarative role schema.

### 3.11 Hardcoded subdirectory names
- 'data'، 'backups'، 'case_files'، '_staging'.
- **مرشح للحسم**: config-driven layout.

### 3.12 Hardcoded Arabic in messages
- language switching = code change.
- **مرشح للحسم**: i18n framework.

### 3.13 messages stringly-typed keys
- لا IDE autocomplete.
- **مرشح للحسم**: enum / dataclass keys.

### 3.14 Windows-only primitives
- DPAPI (secret_store).
- winreg (startup_manager).
- LOCALAPPDATA env (helpers).
- **مرشح للحسم**: cross-platform abstractions.

### 3.15 No type-safety on config values
- raw dict access.
- **مرشح للحسم**: dataclass / pydantic validation.

### 3.16 No schema versioning
- only APP_VERSION (RPC negotiation).
- **مرشح للحسم**: schema_version + migration tool.

### 3.17 No automated full Configuration boot flow tests
- **مرشح للحسم**: integration test suite.

### 3.18 No metrics on Configuration health
- لا p95/p99، لا audit trail.
- **مرشح للحسم**: observability.

### 3.19 Module-level globals (~19)
- documented في 18.
- **مرشح للحسم**: scoped state، DI، context managers.

### 3.20 settings_window UI direct mutation
- acceptable UI pattern لكن coupling عالي.
- **مرشح للحسم**: orchestrator service vs direct mutation.

### 3.21 BASE_DIR computed at import (helpers)
- lifecycle assumption.
- **مرشح للحسم**: explicit injection / lazy.

---

## §4. Trade-offs المَحسومة في current

### 4.1 Single-file JSON storage (app_config)
- **القرار**: one merged schema (R7-4)، لا server_config.json منفصل.
- **السبب**: simpler reasoning، single source.
- **Trade-off**: schema versioning manual.
- **الحفاظ**: المَنطق يَنتقل. شكل storage مَفتوح.

### 4.2 In-memory plaintext token (Batch 05 / Snake.md 7.20)
- **القرار**: encrypted على disk، plaintext في memory after load.
- **السبب**: file-system attacker blocked.
- **Trade-off**: process memory dump exposes token.
- **الحفاظ**: المَنطق يَنتقل.

### 4.3 SS-01 LOCAL_MACHINE scope (secret_store)
- **القرار**: machine-scoped (any local user).
- **السبب**: service-account compatibility.
- **Trade-off**: same-machine attacker reads if reads app_config.json.
- **Mitigation**: F-27 entropy + LOCALAPPDATA ACL.
- **الحفاظ**: justification ينتقل. شكل secret store مَفتوح.

### 4.4 Tier 3 plaintext fallback (secret_store)
- **القرار**: WARNING-only، لا hard-stop.
- **السبب**: dev environment workable.
- **Trade-off**: degraded posture في production لو libraries missing.
- **الحفاظ**: WARNING visibility ينتقل. fallback policy مَفتوحة.

### 4.5 Legacy DPAPI envelope compat
- **القرار**: pre-F-27 envelopes still decryptable.
- **السبب**: backwards compat على upgrade.
- **Trade-off**: code complexity + deprecation pathway TBD.
- **الحفاظ**: المَنطق ينتقل.

### 4.6 ME-3 manual sync
- **القرار**: setting_keys.DEFAULTS ↔ settings_db.insert_defaults manual.
- **السبب**: avoid circular import.
- **Trade-off**: drift risk.
- **الحفاظ**: المَنطق يَنتقل. mechanism مَفتوح.

### 4.7 Permissive read / strict write (local_settings)
- **القرار**: dual-mode read.
- **السبب**: corrupted file على read = use defaults، على write = refuse overwrite.
- **Trade-off**: silent data loss on read corruption (user may not notice).
- **الحفاظ**: المَنطق ينتقل.

### 4.8 R7-1 ContextVar per-request scope (vs explicit param)
- **القرار**: middleware sets ContextVar.
- **السبب**: implicit propagation simpler than per-call param.
- **Trade-off**: ContextVar semantics subtle.
- **الحفاظ**: invariant ينتقل. شكل propagation مَفتوح.

### 4.9 F-012 ContextVar replaces freeze/unfreeze
- **القرار**: removed entirely (R6-6 dead code).
- **السبب**: ContextVar isolation sufficient + freeze caused visual freezing.
- **Trade-off**: لا.
- **الحفاظ**: invariant ينتقل.

### 4.10 R3-6 per-PC notifications opt-out (vs per-user)
- **القرار**: per-PC flag في local_settings.
- **السبب**: client PC may differ (server PC notifies).
- **Trade-off**: per-user across multiple PCs غير مَدعوم.
- **الحفاظ**: invariant ينتقل.

### 4.11 Windows-only DPAPI + winreg
- **القرار**: leverage Windows OS facilities.
- **السبب**: deployment target.
- **Trade-off**: cross-platform support limited.
- **الحفاظ**: المَنطق ينتقل. cross-platform شكل مَفتوح.

### 4.12 2026-04-18 path unification
- **القرار**: dev + frozen share LOCALAPPDATA.
- **السبب**: prevent DB divergence bugs.
- **Trade-off**: dev mode pollutes user LOCALAPPDATA.
- **الحفاظ**: invariant ينتقل.

### 4.13 F-11 NO mkdir at import
- **القرار**: ensure_dirs() from main only.
- **السبب**: import side-effect-free.
- **Trade-off**: caller must remember.
- **الحفاظ**: invariant ينتقل.

### 4.14 SRV-10 default skip_token_reencrypt=True
- **القرار**: byte-for-byte preservation default.
- **السبب**: cross-DPAPI-identity update لا يَكسر.
- **Trade-off**: caller must explicitly request re-encrypt.
- **الحفاظ**: invariant ينتقل.

### 4.15 path_safety operator-responsibility (symlinked root)
- **القرار**: documented non-defense.
- **السبب**: realpath limitations + ACL more reliable.
- **Trade-off**: TOCTOU vulnerability if operator misconfig.
- **الحفاظ**: tripwire ينتقل.

### 4.16 messages hardcoded Arabic
- **القرار**: simple، no i18n framework.
- **السبب**: target audience.
- **Trade-off**: language switching = code change.
- **الحفاظ**: catalog model ينتقل. i18n form مَفتوحة.

---

## §5. Bugs تاريخية يَجِب تذكرها

> 50+ marker موَثَّق. الأهم — كل bug يَكشف invariant خفي يَجِب الحفاظ عليه.

### 5.1 Atomicity Markers
| Marker | الـ Invariant |
|--------|---------------|
| CFG-01 | Atomic config read/write under RLock |
| F-29 | Atomic update_atomic single-lock |
| F-008 | Atomic local_settings set() |
| Issue 009 | Cache invalidation على canonical save |
| STARTUP-01 | RLock double-check pattern |

### 5.2 Validation Markers
| Marker | الـ Invariant |
|--------|---------------|
| F-002 | Fail-closed على malformed |
| F-005 | Reject empty path strings |
| F-006 | Explicit ConfigError messages |
| MAIN-14 | Plaintext token validation post-decrypt |
| F-001 | Files_root fail-closed (no silent swallow) |

### 5.3 Identity Markers
| Marker | الـ Invariant |
|--------|---------------|
| SS-01 | DPAPI LOCAL_MACHINE justified |
| F-27 | Per-install entropy |
| F-027 | Cache-integrity check (SHA-256) |
| F-004 | Entropy lock invariant (CRITICAL) |
| MAIN-11 | Always-quote startup path |
| SRV-10 | Token preservation across DPAPI identities |

### 5.4 Path Discipline Markers
| Marker | الـ Invariant |
|--------|---------------|
| F-11 | NO mkdir at module import |
| 2026-04-18 | Path unification (LOCALAPPDATA) |
| F-002 (helpers) | Fail-loud per-path |
| R2-11 | STAGING_DIR shared |
| PATH-01 | Path collapse + UNC normalize |
| M6 | NFC normalization |

### 5.5 Cross-cutting Centralization
| Marker | الـ Invariant |
|--------|---------------|
| ME-3 | Centralized thresholds |
| LO-1 | Bounded constants |
| F-11 / R7-4 | APP_VERSION single source |
| R4-13 | 3-role schema |

### 5.6 Identity State Markers
| Marker | الـ Invariant |
|--------|---------------|
| F-17 | RLock re-entrant |
| F-04 | Import slot context manager |
| F-012 | ContextVar replaces freeze/unfreeze (R6-6 cleanup) |
| F-18 | Qt event loop pumping |
| G-10 | Cancellation protocol |
| Batch 07 / Snake.md 6.13 | Pause counter |
| R7-1 | ContextVar per-request scope |
| Issues 001 / 002 / 008 | Dead-code cleanup |

### 5.7 Local Settings Markers
| Marker | الـ Invariant |
|--------|---------------|
| F-008 | Atomic set() |
| F-002-class | Permissive read / strict write |
| R3-6 | Per-PC notifications opt-out |

### 5.8 Configuration Tuning Markers
| Marker | الـ Invariant |
|--------|---------------|
| F-26 | tls_required default True |
| Batch 05 / Snake.md 7.20 | DPAPI on-disk + plaintext in-memory |
| UPLD-01 | staging_promote_timeout clamp |
| Issue 014 | settings_restore_worker timeout |
| M5 | WAL tuning configurable |
| M9 | Change-log tuning configurable |
| L4 | Watchdog tuning configurable |
| L6 | FTS rebuild retry budget |
| M2 / error.md #25 | Caller allowlist |
| H2 / error.md #34 | Per-client token registry |
| C1 / error.md #34 | TLS auto-generate tri-state |
| R4-14 | Secondary backup path |
| R7-2 | backup_retention_count |

### 5.9 Cross-platform Safety
| Marker | الـ Invariant |
|--------|---------------|
| PATH-01 | Realpath + relative_to |
| M6 | NFC normalization |
| Documented non-defense | Symlinked root + operator ACL |
| Windows reserved name list | CON/PRN/etc |

### 5.10 Events / Schema Sync
| Marker | الـ Invariant |
|--------|---------------|
| StrEnum + DB CHECK alignment | Setting key values |
| Batch 07 / Snake.md 6.10 | NOTIFY_STARTUP_LAST_FIRED key |
| error.md #26 | HISTORY_CLEANED + DELETIONS_PURGED events |
| error.md #27 | case_restored event |
| F-38 | BACKUP_FALLBACK_USED event |

> كل marker = test case للـ `future/`. لو الـ refactor يَكسر marker → الـ refactor مَكسور.

---

## §6. Acid Test للـ `future/`

> أي تصميم في `future/` يَجِب أن يَجتاز هذه الأسئلة. لو فَشِل → التصميم لا يَحفظ السلوك.

### 6.1 Process-wide Config (app_config)
- [ ] هل 3-role schema مَحفوظ (standalone / server / client + required fields)؟
- [ ] هل CFG-01 atomic config write مَحفوظ؟
- [ ] هل F-29 atomic update_atomic مَحفوظ؟
- [ ] هل F-002 fail-closed مَحفوظ؟
- [ ] هل F-005 reject empty paths مَحفوظ؟
- [ ] هل F-006 explicit ConfigError مَحفوظ؟
- [ ] هل F-26 tls_required default True مَحفوظ؟
- [ ] هل MAIN-14 plaintext token validation مَحفوظ؟
- [ ] هل SRV-10 token preservation مَحفوظ؟
- [ ] هل CFG-01 fail-hard على encryption مَحفوظ؟
- [ ] هل Issue 009 invalidate cache على save مَحفوظ؟
- [ ] هل Batch 05 / Snake.md 7.20 (DPAPI on-disk + plaintext in-memory) مَحفوظ؟
- [ ] هل STARTUP-01 RLock double-check مَحفوظ؟

### 6.2 Token at-rest (secret_store)
- [ ] هل 3-tier degradation مَحفوظ (DPAPI / Fernet / plaintext)؟
- [ ] هل self-describing prefixes مَحفوظ؟
- [ ] هل F-004 entropy lock invariant مَحفوظ (CRITICAL)؟
- [ ] هل F-27 per-install entropy مَحفوظ؟
- [ ] هل F-027 cache-integrity check مَحفوظ؟
- [ ] هل SS-01 LOCAL_MACHINE justification مَحفوظ؟
- [ ] هل legacy DPAPI envelope compat مَحفوظ؟
- [ ] هل forward migration على save مَحفوظ؟
- [ ] هل post-write entropy verification مَحفوظ؟
- [ ] هل Tier 3 plaintext WARNING visibility مَحفوظ؟

### 6.3 Identity State (app_state)
- [ ] هل R7-1 ContextVar per-request scope مَحفوظ؟
- [ ] هل F-012 ContextVar replaces freeze/unfreeze مَحفوظ؟
- [ ] هل F-17 RLock re-entrant مَحفوظ؟
- [ ] هل active scope vs current scope distinction مَحفوظ؟
- [ ] هل load_active_scope_from_settings boot flow مَحفوظ؟
- [ ] هل Batch 07 / Snake.md 6.13 pause counter مَحفوظ؟
- [ ] هل F-04 import slot context manager مَحفوظ؟
- [ ] هل G-10 cancellation protocol مَحفوظ؟
- [ ] هل F-18 Qt event loop pumping (or framework-agnostic equivalent) مَحفوظ؟

### 6.4 Per-PC Config (local_settings)
- [ ] هل F-008 atomic set() مَحفوظ؟
- [ ] هل permissive read / strict write مَحفوظ؟
- [ ] هل R3-6 per-PC opt-out مَحفوظ؟

### 6.5 Schema Constants (setting_keys)
- [ ] هل ME-3 centralized thresholds مَحفوظ؟
- [ ] هل LO-1 bounded constants مَحفوظ؟
- [ ] هل StrEnum + DB CHECK alignment مَحفوظ؟
- [ ] هل range constraints documented مَحفوظ؟
- [ ] هل no project imports مَحفوظ؟

### 6.6 Path Foundation (helpers)
- [ ] هل 2026-04-18 path unification مَحفوظ؟
- [ ] هل F-11 NO mkdir at import مَحفوظ؟
- [ ] هل F-002 fail-loud per-path مَحفوظ؟
- [ ] هل R2-11 STAGING_DIR مَحفوظ؟
- [ ] هل cleanup_backups graceful مَحفوظ؟
- [ ] هل no project imports مَحفوظ؟

### 6.7 Role-based Routing (files_root)
- [ ] هل F-001 fail-closed مَحفوظ؟
- [ ] هل F-005 defence-in-depth empty path مَحفوظ؟
- [ ] هل standalone fallback مَحفوظ؟

### 6.8 Auto-startup (startup_manager)
- [ ] هل MAIN-11 always-quote مَحفوظ؟
- [ ] هل frozen-only execution مَحفوظ؟
- [ ] هل path mismatch detection مَحفوظ؟
- [ ] هل OSError graceful مَحفوظ؟
- [ ] هل no admin required (HKCU scope) مَحفوظ؟

### 6.9 Path Safety (path_safety) — cross-cutting
- [ ] هل PATH-01 collapse + UNC normalize مَحفوظ؟
- [ ] هل M6 NFC normalization مَحفوظ؟
- [ ] هل Windows reserved name blocking مَحفوظ؟
- [ ] هل trailing dots/spaces strip مَحفوظ؟
- [ ] هل NUL / control char rejection مَحفوظ؟
- [ ] هل NTFS ADS colon rejection مَحفوظ؟
- [ ] هل length cap مَحفوظ؟
- [ ] هل documented non-defense (symlinked root) مَحفوظ؟

### 6.10 Error Catalog (messages) — UI / Error Reporting
- [ ] هل graceful fallback على missing key مَحفوظ؟
- [ ] هل no project imports مَحفوظ؟

### 6.11 Boundary respect (Ownership Note §0)
- [ ] هل secret_store ownership (Identity vs Communication) clarified؟
- [ ] هل settings_db schema sync mechanism clarified؟
- [ ] هل path_safety + messages cross-cutting ownership clarified؟
- [ ] هل startup_manager ownership (Identity vs Lifecycle) clarified؟
- [ ] هل ACTIVE_SCOPE ownership (Identity vs Database) clarified؟
- [ ] هل KNOWN LIMITATIONs explicitly documented (F-004 tripwire، Tier 3 fallback، legacy DPAPI، ME-3 manual sync، Windows-only primitives، symlinked root)?
- [ ] هل cross-layer contracts (M-01، HI-2، ME-3، F-29، F-26، MAIN-14، SRV-10، Issue 009) made explicit?

---

## §7. Closure Note

### 7.1 ما تَم توثيقه بثقة عالية

**Process-wide config**:
- app_config.py (02): 3-role schema + atomic write + validation + token integration.

**Identity state**:
- app_state.py (03): ContextVar + pause counter + import slot + cancellation.

**Token at-rest**:
- secret_store.py (04، shared): 3-tier + entropy + cache integrity.

**Per-PC config**:
- local_settings.py (05): atomic set + permissive read / strict write.

**Schema**:
- setting_keys.py (06): ME-3 + LO-1 + StrEnum + Events.

**Path foundation**:
- helpers.py + files_root.py (07): BASE_DIR + ensure_dirs + role-based routing.

**Auto-startup**:
- startup_manager.py (08): HKCU Registry + MAIN-11.

**Cross-cutting touched-by**:
- path_safety.py (09): sanitization (cross-cutting File Safety).
- messages.py (10): Arabic catalog (UI / Error Reporting).
- settings_db.py (11): DB-backed (Database).

**Cross-cutting**:
- Consumers (12).
- Boundary violations (13).
- Invariants & cross-layer contracts (14).

**Quality**:
- 30 active issues + 6 structural (15).
- 50+ historical fixes (16).
- 80+ strengths (17).
- 50 weaknesses (18).

### 7.2 الـ Gaps المُتَبَقِّية

- **secret_store ownership shared with Communication** — single owner needed.
- **settings_db schema sync (ME-3) manual** — automation needed or explicit responsibility documentation.
- **path_safety + messages = cross-cutting** — proper layer ownership decision needed.
- **startup_manager shared with Lifecycle** — single owner needed.
- **ACTIVE_SCOPE ownership (Identity + Database)** — single owner needed.
- **Tier 3 plaintext fallback** — KNOWN LIMITATION، deprecation pathway TBD.
- **Legacy DPAPI envelope compat** — KNOWN LIMITATION، deprecation pathway TBD.
- **Cross-platform DPAPI replacement** — gap.
- **Cross-platform startup_manager** — gap.
- **No automated full Configuration boot flow tests**.
- **No metrics on Configuration health**.
- **F-004 entropy lock = CRITICAL invariant** (tripwire-protected).
- **No schema versioning** في app_config.
- **Hardcoded Arabic** في messages.
- **Windows-only primitives** documented.
- **Manual MAIN-11 always-quote** = comment-only.

### 7.3 ترتيب القراءة لكاتب `future/`

1. **19** (هذا الملف) — Filter القرار + Acid Test.
2. **18** — Weaknesses.
3. **17** — Strengths.
4. **13** — Boundary Violations.
5. **14** — Invariants & Cross-Layer Contracts.
6. **15** — Active Issues.
7. **16** — Fixed Issues (historical invariants).
8. **02** — App Config (the heart).
9. **04** — Secret Store (shared with Communication).
10. **03** — App State (identity flow).
11. **06** — Setting Keys (constants + ME-3).
12. **07** — Helpers + Files Root (path foundation).
13. **05** — Local Settings (per-PC).
14. **08** — Startup Manager.
15. **09**، **10** — Path Safety + Messages (touched-by).
16. **11** — Settings DB Relation (touched-by).
17. **12** — Consumers (refactor blast radius).
18. **01** — Overview.

### 7.4 ما لا يَجوز اعتباره قرار `future/`

> الشكل التنفيذي **مَفتوح للنقاش**. كاتب `future/` يُقَرِّر:

- شَكل الـ persistence (single JSON vs multi-file vs DB-of-config vs cloud config).
- شَكل الـ secret store (DPAPI / Fernet vs HSM vs cloud KMS vs OS keychain).
- شَكل الـ identity (single token vs per-user vs OAuth vs SAML).
- شَكل الـ scope propagation (ContextVar vs explicit param vs metadata).
- شَكل الـ schema sync (manual vs migration tool vs single source).
- شَكل الـ paths (helpers constants vs config-driven vs convention-based).
- شَكل الـ DB-backed settings (SQLite table vs file vs DB-of-config).
- شَكل الـ per-PC storage (file vs registry vs DB).
- شَكل الـ schema validation (manual vs jsonschema vs pydantic vs dataclass).
- شَكل الـ token encryption (DPAPI / Fernet / HSM / cloud).
- شَكل الـ entropy distribution (per-install file vs hardware vs server-issued).
- شَكل الـ cross-platform secret store strategy.
- شَكل الـ auto-startup mechanism (Registry / launchd / systemd / Task Scheduler).
- شَكل الـ cross-platform support (Windows / macOS / Linux).
- شَكل الـ key encryption / rotation.
- شَكل الـ i18n framework (gettext / Babel / custom).
- شَكل الـ message keys (string vs Enum vs dataclass).
- شَكل الـ language switching (config vs runtime).
- شَكل الـ error catalog ownership.
- شَكل الـ identity model (single token vs per-user vs OAuth vs SAML).
- شَكل الـ multi-tenant config support.
- شَكل الـ schema versioning + migration tool.
- هل services standalone microservices أم modules؟
- هل HSM / smartcard support يُضاف؟
- هل cloud secret manager يُدعَم؟
- هل multi-tenant deployments؟

### 7.5 الضمانات التي يَجِب نقلها أو استبدالها بضمان مكافئ

> **هذه ليست أوامر بنسخ تنفيذ current/، بل ضمانات سلوكية يَجِب الحفاظ عليها. يَجوز تغيير طريقة التنفيذ في `future/`، لكن لا يَجوز حذف الضمان دون بديل واضح وموثق.**

**ملاحظة الملكية**: بعض هذه الضمانات لا تَملكها هذه الطبقة وحدها (راجع §0). الـ `future/` يَجِب أن يُحَدِّد المالك الجديد لكل ضمان.

#### A. Behavioral Guarantees (Configuration & Identity مَملوكة)

1. 3-role schema (standalone / server / client) with explicit required fields.
2. APP_VERSION single source.
3. Atomic config write (CFG-01).
4. Atomic update_atomic (F-29).
5. Fail-closed validation (F-002).
6. Reject empty path strings (F-005).
7. Explicit ConfigError messages (F-006).
8. tls_required default True (F-26).
9. Plaintext token validation post-decrypt (MAIN-14).
10. Token preservation across DPAPI identities (SRV-10).
11. Fail-hard على encryption failure (CFG-01).
12. Cache invalidation على canonical save (Issue 009).
13. DPAPI on-disk + plaintext in-memory (Batch 05 / Snake.md 7.20).
14. Atomic local_settings set (F-008).
15. Permissive read / strict write (local_settings).
16. Per-PC notifications opt-out (R3-6).
17. ME-3 centralized thresholds.
18. LO-1 bounded constants.
19. StrEnum + DB CHECK alignment.
20. Range constraints documented.
21. No project imports (foundation pattern).
22. 2026-04-18 path unification.
23. F-11 NO mkdir at import.
24. F-002 helpers fail-loud per-path.
25. R2-11 STAGING_DIR.
26. F-001 files_root fail-closed.
27. F-005 files_root defence-in-depth.
28. Standalone fallback (files_root).
29. MAIN-11 always-quote startup.
30. Frozen-only Registry ops.
31. Path mismatch detection.
32. R7-1 ContextVar per-request scope.
33. F-012 ContextVar replaces freeze/unfreeze.
34. F-17 RLock re-entrant.
35. Active scope vs current scope distinction.
36. load_active_scope_from_settings boot flow.
37. Pause counter (Batch 07 / Snake.md 6.13).
38. F-04 import slot context manager.
39. G-10 cancellation protocol.
40. F-18 Qt event loop pumping.
41. cleanup_backups graceful + max_n parameter.

#### B. Cross-Layer Contracts (مَملوكة عبر طبقات)

42. **Token at-rest 3-tier encryption** — owner: shared (Identity + Communication / Security primitive).
43. **F-004 entropy lock invariant** — owner: shared (CRITICAL، tripwire-protected).
44. **F-27 + F-027 entropy + integrity** — owner: shared.
45. **SS-01 LOCAL_MACHINE justification** — owner: shared.
46. **Self-describing prefixes (dpapi:، fernet:)** — owner: shared.
47. **Legacy DPAPI envelope compat** — owner: shared.
48. **ME-3 schema sync** — owner: setting_keys (Identity) + settings_db (Database).
49. **ACTIVE_SCOPE persistence flow** — owner: shared (Identity + Database) — single owner needed.
50. **M-01 generation guard** — owner: setting_keys + settings_db (Database) + logic (BL).
51. **HI-2 post-write hook** — owner: settings_db + logic (BL).
52. **PATH-01 + M6 sanitization** — owner: cross-cutting File Safety primitive.
53. **Arabic message catalog** — owner: UI / Error Reporting.
54. **Auto-startup HKCU Registry** — owner: shared (Identity + Lifecycle).

> كل ضمان في B يَجِب أن يُكْتَب صراحة في `future/` كـ contract بين الطبقات.

#### C. Anti-patterns مَطْلوب فَكّها (لكن السلوك يَنتقل)

55. secret_store ownership shared (Identity + Communication) → single owner.
56. settings_db schema sync (ME-3) manual → automated or documented responsibility.
57. path_safety + messages = cross-cutting → proper layer ownership.
58. startup_manager shared with Lifecycle → single owner.
59. ACTIVE_SCOPE ownership shared → single owner.
60. Hidden cross-layer contracts → explicit Protocol / abstract base.
61. Hardcoded thresholds (10+) → configuration injection.
62. Single-file JSON storage → schema versioning + migration.
63. Hardcoded `_REQUIRED_BY_ROLE` + `_PATH_FIELDS_BY_ROLE` → declarative.
64. Hardcoded subdirectory names → config-driven layout.
65. Hardcoded Arabic in messages → i18n framework.
66. Stringly-typed message keys → typed (Enum / dataclass).
67. Windows-only primitives → cross-platform abstractions.
68. No type-safety on config values → dataclass / pydantic.
69. No schema versioning → schema_version + migration.
70. No automated full boot flow tests → integration test suite.
71. No metrics on Configuration health → observability.
72. Module-level globals (~19) → scoped state، DI.
73. settings_window UI direct mutation → orchestrator service.
74. BASE_DIR computed at import → explicit injection / lazy.

> الأنماط في C تُفَكّ، لكن **السلوك المُغَطّى بـ A + B لا يَتَغَيَّر**.

### 7.6 معايير الجاهزية للانتقال إلى `future/`

- [x] جميع الـ 20 تقرير (00-19) مَكتوبة.
- [x] الـ 50+ markers تاريخية مَوَثَّقة (16).
- [x] الـ invariants مَفصولة عن الـ implementation.
- [x] الـ ownership notes للـ cross-layer guarantees مَكتوبة (§0).
- [x] الـ Acid Test مَوَثَّق (11 sections × 80+ check items) (§6).
- [x] الـ anti-patterns مَفصولة عن الـ behaviors التي تَنتقل (§7.5.A vs C).
- [x] الـ trade-offs المَحسومة موَثَّقة + مُمَيَّزة عن الـ open decisions (§4 vs §7.4).
- [x] الـ tripwires موَثَّقة (~10 من الكود + extras في 15).
- [x] الـ gaps المُتَبَقِّية مُعْتَرَف بها (§7.2).
- [x] ترتيب القراءة مُقْتَرَح (§7.3).
- [x] قائمة "ما ليس قراراً" مَكتوبة (§7.4).

### 7.7 الخاتمة الرسمية

**`configuration_and_identity/current/`** = توصيف للواقع، وليس وصفة للمستقبل.

**`configuration_and_identity/future/`** يَنطلق من هذا التوصيف، لكنه لا يَلتزم به إلا في حدود الضمانات السلوكية التي يَجِب الحفاظ عليها أو استبدالها بضمان مكافئ.

السلوك المَطلوب الحفاظ عليه = §1 + §2 + §5 (50+ markers) + §7.5 (A + B + C).
الـ trade-offs المَحسومة = §4 (لا تُعاد المُساوَمة).
الـ Acid Test = §6 (شرط قبول لأي تصميم في `future/`).
الأنماط المَطلوب فَكّها = §3 + §7.5.C (لكن السلوك يَنتقل).

> `configuration_and_identity/future/` يُكْتَب بناءً على **هذا الملف** وليس بناءً على app_config.py / secret_store.py / إلخ. الحالي مباشرة.
> الـ implementation الحالي = implementation history. هذا الملف = behavioral contract.

**الـ Closure**: عند اعتماد المُسْتَخْدِم لهذا التقرير، يَنفتح المَجال لكتابة `configuration_and_identity/future/`.

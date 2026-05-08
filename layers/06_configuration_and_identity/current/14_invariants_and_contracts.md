# 14 — Invariants & Cross-Layer Contracts

## 1. الغرض

تَوصيف الـ invariants التي تَمرّ عبر Configuration & Identity + cross-layer contracts (مَن يَملك ماذا).

## 2. Configuration & Identity owned Invariants

### 2.1 3-role schema (R4-13)
**Owner**: app_config.
**Behavior**: standalone / server / client. each role has explicit `_REQUIRED_BY_ROLE` fields.

### 2.2 APP_VERSION single source (F-11 / R7-4)
**Owner**: app_config (constant).
**Behavior**: لا scattered version constants.

### 2.3 CFG-01 atomic config write
**Owner**: app_config.
**Behavior**: read + parse + validate + write + cache-invalidate ALL تحت `_config_lock`.

### 2.4 F-29 atomic update_atomic
**Owner**: app_config.
**Behavior**: lost-update race مَحظور. concurrent updates serialized.

### 2.5 F-002 fail-closed validation
**Owner**: app_config.
**Behavior**: malformed target / missing required fields / empty paths → ConfigError.

### 2.6 F-005 reject empty path strings
**Owner**: app_config + files_root.
**Behavior**: prevent `Path("")` → CWD resolution.

### 2.7 F-006 explicit ConfigError (get_staging_paths)
**Owner**: app_config.
**Behavior**: caller distinguishes missing config من typo.

### 2.8 F-26 tls_required default True
**Owner**: app_config.
**Behavior**: prevent silent HTTP downgrade على non-loopback.
**Cross-layer**: Communication (rpc_app + launcher) consumes.

### 2.9 MAIN-14 plaintext token validation
**Owner**: app_config.
**Behavior**: ≥ 32 chars AFTER DPAPI decryption، NOT before.

### 2.10 SRV-10 token preservation across DPAPI identities
**Owner**: app_config.
**Behavior**: skip_token_reencrypt=True → byte-for-byte preservation.

### 2.11 CFG-01 fail-hard على encryption failure
**Owner**: app_config.
**Behavior**: encryption failure raises ConfigError. لا fall back to plaintext.

### 2.12 Issue 009 invalidate cache على canonical save
**Owner**: app_config.
**Behavior**: subsequent get() reads disk، not stale cache.

### 2.13 Batch 05 / Snake.md 7.20 DPAPI on-disk + plaintext in-memory
**Owner**: app_config + secret_store.
**Behavior**: file-system attacker لا يَحصل على token plaintext.

### 2.14 F-008 local_settings atomic write
**Owner**: local_settings.
**Behavior**: serialize concurrent set() calls. لا lost-update race.

### 2.15 Permissive read / strict write (local_settings)
**Owner**: local_settings.
**Behavior**: corrupted file لا يُحَطِّم على read، لا يُسْتَبْدَل على write.

### 2.16 R3-6 per-PC notifications opt-out
**Owner**: local_settings + notifier (consumer).
**Behavior**: notifications_enabled_on_this_pc=False mutes show().

### 2.17 ME-3 centralized thresholds
**Owner**: setting_keys (defines DEFAULTS).
**Cross-layer**: settings_db + logic + import_writer + scheduler consume.
**Trade-off**: manual sync مع settings_db.insert_defaults.

### 2.18 LO-1 bounded constants
**Owner**: setting_keys.
**Behavior**: SQLITE_BATCH_CHUNK + DEAD_LETTER_MAX = single source.

### 2.19 StrEnum + DB CHECK alignment
**Owner**: setting_keys + settings_db (Database).
**Behavior**: enum value mismatch → DB INSERT fails.
**Cross-layer**: shared.

### 2.20 No imports from project (setting_keys + helpers + app_state + path_safety + messages + local_settings + startup_manager)
**Owner**: each file.
**Behavior**: framework-independent.

### 2.21 R2-11 STAGING_DIR
**Owner**: helpers.
**Behavior**: shared upload staging root.

### 2.22 2026-04-18 path unification
**Owner**: helpers.
**Behavior**: frozen + dev share LOCALAPPDATA.

### 2.23 F-11 NO mkdir at import
**Owner**: helpers.
**Behavior**: import side-effect-free. ensure_dirs() from main only.

### 2.24 F-002 helpers fail-loud per-path
**Owner**: helpers.
**Behavior**: DataDirectoryError preserves __cause__ + .path attribute.

### 2.25 F-001 files_root fail-closed
**Owner**: files_root.
**Behavior**: لا silent exception swallow.

### 2.26 F-005 files_root defence-in-depth
**Owner**: files_root.
**Behavior**: empty server path detected at routing time.

### 2.27 MAIN-11 always-quote startup path
**Owner**: startup_manager.
**Behavior**: paths مع metacharacters لا تَكسر boot.

### 2.28 Frozen-only Registry ops
**Owner**: startup_manager.
**Behavior**: dev mode silent skip.

### 2.29 R7-1 ContextVar per-request scope
**Owner**: app_state.
**Cross-layer**: rpc_app middleware writes، DB enrichment reads.

### 2.30 F-012 freeze/unfreeze removed
**Owner**: app_state.
**Behavior**: ContextVar isolation sufficient (R6-6 dead code removed).

### 2.31 F-17 RLock re-entrant (app_state)
**Owner**: app_state.
**Behavior**: callbacks safe to re-acquire.

### 2.32 Batch 07 / Snake.md 6.13 pause counter
**Owner**: app_state.
**Behavior**: multiple windows coordinate without boolean.

### 2.33 F-04 import slot context manager
**Owner**: app_state.
**Behavior**: لا 2 concurrent imports.

### 2.34 G-10 import cancellation protocol
**Owner**: app_state.
**Behavior**: shutdown can cancel in-flight import.

### 2.35 F-18 Qt event loop pumping
**Owner**: app_state.
**Behavior**: GUI لا يَتَجَمَّد على wait_for_import_idle.

## 3. Cross-Layer Contracts

| Contract | Owners | Configuration & Identity Role |
|----------|--------|---------------------------------|
| **F-004 entropy lock invariant** | secret_store | ownership shared with Communication |
| **F-27 + F-027 entropy + cache integrity** | secret_store | ownership shared with Communication |
| **SS-01 LOCAL_MACHINE scope** | secret_store | ownership shared with Communication |
| **Token at-rest 3-tier encryption** | secret_store | ownership shared with Communication |
| **Self-describing prefixes (dpapi:، fernet:)** | secret_store | ownership shared with Communication |
| **Legacy DPAPI envelope compat** | secret_store | ownership shared with Communication |
| **ME-3 schema sync** | setting_keys (Identity) + settings_db (Database) | Identity defines DEFAULTS، Database stores |
| **ACTIVE_SCOPE persistence flow** | app_state (Identity) + setting_keys + settings_db (Database) + UI | Identity owns ContextVar + load on boot، Database stores |
| **M-01 generation guard** | setting_keys + settings_db (Database) + logic (BL) | Identity defines key، Database exposes counter، BL consumes |
| **HI-2 post-write hook** | settings_db (Database) + logic (BL) | shared between Database + BL |
| **PATH-01 + M6 sanitization** | path_safety (cross-cutting) | consumed by Identity + Services & Jobs |
| **Arabic message catalog** | messages (UI / Error Reporting) | consumed by Identity + Communication + UI |
| **Auto-startup HKCU Registry** | startup_manager | shared between Identity + Lifecycle |
| **Cycle protection breaker** | circuit_breaker (Reliability) + scheduler (Services) | not Identity-owned |
| **R5-4 heartbeat scheduler→rpc_app** | scheduler (Services) + rpc_app (Communication) | not Identity-owned |

## 4. Behavioral Flows (Multi-Layer)

### 4.1 Boot Flow (main.py)

```
main.py:
  │
  ├── helpers.ensure_dirs()  [F-002 fail-loud]
  │
  ├── app_config.exists()
  │     │
  │     ├── No → first-run wizard (UI)
  │     └── Yes → app_config.load()
  │           │
  │           ├── parse JSON
  │           ├── validate role + required fields  [R4-13]
  │           ├── secret_store.decrypt(token)  [F-004 entropy lock]
  │           ├── MAIN-14 validate plaintext token >= 32
  │           └── return cached config
  │
  ├── role = app_config.role()
  │
  ├── if role == server or standalone:
  │     ├── database.initialize(DB_PATH)  [helpers]
  │     ├── settings_db.insert_defaults()  [ME-3 sync]
  │     ├── app_state.load_active_scope_from_settings()
  │     └── scheduler.init() + start()
  │
  ├── if role == client:
  │     ├── api_client.configure(token, server_endpoint, fingerprint)
  │     ├── change_listener.start()
  │     └── server_watchdog.start()
  │
  ├── if role in (server، standalone):
  │     ├── launcher.start_rpc_server()  [F-26 tls_required check]
  │     └── lan_discovery.start_responder()
  │
  ├── theme = local_settings.get('theme')
  │
  ├── UI startup:
  │     ├── notifier.set_root(qmainwindow)
  │     ├── event_bus.set_root(qmainwindow)  [F-01 marshaller]
  │     └── settings_window etc.
  │
  └── if local_settings.get('START_ON_BOOT'):
        startup_manager.is_enabled() → display state
```

### 4.2 Token Rotation Flow

```
Settings UI / operator triggers token rotation:
  │
  ▼
new_token = secrets.token_urlsafe(32)
  │
  ▼
app_config.update_atomic({'token': new_token}, skip_token_reencrypt=False)
  ├── _config_lock acquire  [CFG-01]
  ├── read existing config  [F-002 fail-closed]
  ├── merge updates  [SRV-10: skip_token_reencrypt=False → re-encrypt]
  ├── secret_store.encrypt(new_token)  [F-004 entropy lock]
  ├── validate (MAIN-14 >= 32)
  ├── tmp + os.replace  [I1 atomicity]
  └── invalidate cache  [Issue 009]
  │
  ▼
event_bus.publish('settings_changed', {'token': True})
  │
  ▼
rpc_app.configure(new_token, additional_tokens)
  ├── update _tokens registry  [error.md #33]
  ├── F-14: clear idempotency cache (revocation)
  └── ...
  │
  ▼
api_client.configure(base_url, new_token, ...)
  ├── _build_session with new Authorization header
  └── ...
```

### 4.3 ACTIVE_SCOPE Persistence Flow

```
Boot:
  app_state.load_active_scope_from_settings()
    └── settings_db.get_string(SystemKeys.ACTIVE_SCOPE)
        └── DB read

Runtime UI scope change:
  Settings UI → app_state.set_active_scope(new_scope)
    └── settings_db.set_value(SystemKeys.ACTIVE_SCOPE, new_scope)
        └── DB write under write_lock

RPC scope (per-request):
  rpc_app middleware:
    app_state.set_current_scope(scope_from_X-Caller-Scope_header)
      └── _current_scope_cv.set(scope)  [R7-1]

DB enrichment:
  cases_db._resolve_scope():
    return app_state.get_active_scope()
      ├── _current_scope_cv.get() (per-request, RPC priority)
      └── _active_scope (singleton fallback, UI)
```

### 4.4 Token Encryption Flow (3-tier)

```
encrypt(plaintext):
  if pywin32 available (Windows):
    entropy = _get_or_create_entropy()  [F-004 lock + F-27 file + F-027 hash]
    blob = win32crypt.CryptProtectData(plaintext, entropy, LOCAL_MACHINE)
    return f"dpapi:{base64(blob)}"
  
  elif cryptography available:
    salt = secrets.token_bytes(16)
    key = scrypt(machine_fingerprint, salt, n=2^14)
    blob = Fernet(key).encrypt(plaintext)
    return f"fernet:{base64(salt+blob)}"
  
  else:
    log WARNING
    return plaintext  # Tier 3

decrypt(value):
  if value.startswith('dpapi:'):
    blob = base64decode(value[6:])
    try:
      return win32crypt.CryptUnprotectData(blob, entropy, ...)
    except:
      # Legacy fallback (pre-F-27 envelope)
      return win32crypt.CryptUnprotectData(blob, None, ...)
      # Will re-encrypt على next save
  
  elif value.startswith('fernet:'):
    salt + blob = base64decode(value[7:])
    key = scrypt(machine_fingerprint, salt, n=2^14)
    return Fernet(key).decrypt(blob)
  
  else:
    return value  # plaintext / legacy
```

## 5. Known Limitations (with Tripwires)

### 5.1 F-004 entropy lock invariant (CRITICAL)
- DO NOT loosen lock.
- DO NOT add fast-path outside lock.
- DO NOT split lock across check + write.
- Violation = orphan entropy → unrecoverable tokens.

### 5.2 SS-01 LOCAL_MACHINE trade-off
- Any local user reads token if reads app_config.json.
- Mitigated by F-27 entropy + LOCALAPPDATA ACL.
- Operator MUST maintain ACL discipline.

### 5.3 ME-3 manual sync
- setting_keys.DEFAULTS ↔ settings_db.insert_defaults must sync manually.
- Drift risk على schema change.
- TRIPWIRE: لو drift detected في tests → revisit.

### 5.4 path_safety symlinked root
- Documented non-defense.
- Operator MUST ACL parent.

### 5.5 Tier 3 plaintext fallback
- WARNING-only.
- Acceptable في dev، degraded في production.

### 5.6 Legacy DPAPI envelope compat
- Forward migration على save.
- Deprecation pathway TBD.

### 5.7 Manual MAIN-11 always-quote
- documented في comment.
- لو caller forgets → silent boot-time parse failure.

### 5.8 Windows-only DPAPI + winreg
- Cross-platform support limited.

### 5.9 F-37b cached formula values (cross-reference only)
**ليست مَملوكة لهذه الطبقة**. تَخص `excel_importer` في Services & Jobs.
موَثَّقة بالكامل في `05_services_and_jobs/current/16_known_issues_active.md` (§2.2).
لا تُسْتَخدَم كمدخل عند كتابة `configuration_and_identity/future`.

### 5.10 Settings drift detection غير مَوجود
- لا automated check.

## 6. ملاحظات للمستقبل

كل invariant + contract في هذا التقرير يَنتقل سلوكياً. الـ implementations تُحَسَّم في `future/`. لكن:

- المالك النهائي لكل cross-layer contract يَجِب أن يَكون مُحَدَّداً.
- الـ tripwires يَنتقلون كـ documented constraints.
- الـ KNOWN LIMITATIONs يَنتقلون كـ explicit gaps.
- الـ behavioral flows يَنتقلون كـ guarantees، لا كـ implementation recipes.
- secret_store ownership يَجِب أن يُحَدَّد (Identity vs Communication vs cross-cutting Security).
- ME-3 sync mechanism يَجِب أن يَكون automated (or documented as manual responsibility).
- ACTIVE_SCOPE ownership يَجِب أن يُحَدَّد (Identity vs Database).
- path_safety + messages locations يُحَسَمن (cross-cutting layers).

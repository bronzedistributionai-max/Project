# 17 — Strengths (Configuration & Identity)

## 1. الغرض

ما الذي يَعمل بشكل صحيح في Configuration & Identity ويَستحق الحفاظ عليه كسلوك أو ضمان (لا كتنفيذ).

## 2. السلوكيات والضمانات Load-bearing

### 2.1 3-role schema (R4-13)
standalone / server / client. each role has explicit `_REQUIRED_BY_ROLE` fields. fail-closed على missing.

### 2.2 APP_VERSION single source of truth (F-11 / R7-4)
لا scattered version constants.

### 2.3 CFG-01 atomic config write
read + parse + validate + write + cache-invalidate ALL تحت `_config_lock`.

### 2.4 F-29 atomic update_atomic
lost-update race مَحظور. concurrent updates serialized.

### 2.5 F-002 fail-closed validation
malformed target / missing required fields / empty paths → ConfigError.

### 2.6 F-005 reject empty path strings
prevent `Path("")` → CWD resolution.

### 2.7 F-006 explicit ConfigError (get_staging_paths)
caller distinguishes missing config من typo.

### 2.8 F-26 tls_required default True
prevent silent HTTP downgrade على non-loopback.

### 2.9 MAIN-14 plaintext token validation post-decrypt
≥ 32 chars AFTER DPAPI decryption، NOT before.

### 2.10 SRV-10 token preservation across DPAPI identities
skip_token_reencrypt=True → byte-for-byte.

### 2.11 CFG-01 fail-hard على encryption failure
لا fall back to plaintext.

### 2.12 Issue 009 invalidate cache على canonical save
subsequent get() reads disk، not stale cache.

### 2.13 Batch 05 / Snake.md 7.20 DPAPI on-disk + plaintext in-memory
file-system attacker لا يَحصل على token plaintext.

### 2.14 STARTUP-01 RLock double-check
concurrent first-time load() لا يُنتج 2 parses.

### 2.15 F-004 entropy lock invariant (CRITICAL)
2 concurrent first-time callers → identical bytes matching on-disk file.
Tripwires documented. tests pinned.

### 2.16 F-27 per-install entropy
SS-01 LOCAL_MACHINE scope mitigated.

### 2.17 F-027 cache-integrity check
SHA-256 hash on every call. tampering / restore detected.

### 2.18 SS-01 LOCAL_MACHINE justified
service account scenarios work. F-27 + LOCALAPPDATA ACL mitigation.

### 2.19 Self-describing prefixes (dpapi:، fernet:)
clean degradation. transparent dispatch on decrypt.

### 2.20 Legacy DPAPI envelope compat
pre-F-27 saved tokens decryptable. forward migration على save.

### 2.21 Post-write entropy verification
AV interference detected. cache bound to disk.

### 2.22 Tier 3 plaintext WARNING visibility
operator sees degraded posture. dev-acceptable.

### 2.23 F-008 local_settings atomic write
serialize concurrent set() calls.

### 2.24 Permissive read / strict write
corrupted file لا يُحَطِّم على read، لا يُسْتَبْدَل على write.

### 2.25 R3-6 per-PC notifications opt-out
client PC mutes locally.

### 2.26 ME-3 centralized thresholds
DEFAULT_ALERT_THRESHOLD_DAYS = 30، DEFAULT_DANGER_THRESHOLD_DAYS = 7 single source.

### 2.27 LO-1 bounded constants
SQLITE_BATCH_CHUNK = 500، DEAD_LETTER_MAX = 5000.

### 2.28 No project imports (setting_keys + helpers + app_state + path_safety + messages + local_settings + startup_manager)
framework-independent foundation. role models.

### 2.29 StrEnum + DB CHECK alignment
enum value mismatch caught early.

### 2.30 R2-11 STAGING_DIR
shared upload staging root.

### 2.31 2026-04-18 path unification
frozen + dev share LOCALAPPDATA. لا DB divergence.

### 2.32 F-11 NO mkdir at import
import side-effect-free. ensure_dirs() from main only.

### 2.33 F-002 helpers fail-loud per-path
DataDirectoryError preserves __cause__ + .path attribute.

### 2.34 cleanup_backups graceful على unlink failure
non-fatal، log + continue.

### 2.35 cleanup_backups max_n parameter (no settings_db circular)
caller-side responsibility.

### 2.36 F-001 files_root fail-closed
لا silent exception swallow.

### 2.37 F-005 files_root defence-in-depth
empty server path detected at routing.

### 2.38 Standalone fallback (files_root)
first-run / standalone works without config.

### 2.39 MAIN-11 always-quote startup path
metacharacters handled.

### 2.40 Frozen-only Registry ops
dev mode silent skip.

### 2.41 Path mismatch detection (case-insensitive)
Windows FS conventions respected.

### 2.42 OSError graceful (startup_manager)
Registry permission errors logged + return False.

### 2.43 No admin required (HKCU scope)
user-level.

### 2.44 R7-1 ContextVar per-request scope
RPC isolation without whitelist.

### 2.45 F-012 ContextVar replaces freeze/unfreeze
لا dead-code freeze. ContextVar isolation sufficient.

### 2.46 F-17 RLock re-entrant
callbacks safe to re-acquire.

### 2.47 Batch 07 / Snake.md 6.13 pause counter
multiple windows coordinate without boolean overflow.

### 2.48 Mismatched resume WARN
bugs visible في logs.

### 2.49 F-04 import slot context manager
لا 2 concurrent imports.

### 2.50 G-10 cancellation protocol
shutdown can cancel in-flight import.

### 2.51 F-18 Qt event loop pumping
GUI لا يَتَجَمَّد على wait_for_import_idle.

### 2.52 PATH-01 collapse + UNC normalize
`..` traversal blocked. UNC variants normalized.

### 2.53 M6 NFC normalization
decomposed-form collisions blocked على case-insensitive SMB.

### 2.54 Windows reserved name blocking
CON/PRN/etc لا يُنشَأن.

### 2.55 Trailing dots/spaces strip
Windows truncation behaviors blocked.

### 2.56 NUL byte / control char rejection
SQLite silent truncation + path display attacks blocked.

### 2.57 NTFS ADS colon rejection
hidden alternate data streams blocked.

### 2.58 Filename length cap (200)
eCryptfs / exFAT overflow blocked.

### 2.59 Documented non-defense (symlinked root)
operator ACL responsibility explicit.

### 2.60 messages graceful fallback
missing key → returns key. format error → returns template.

### 2.61 Stringly-typed messages keys
simple، no dependencies. dev visibility على typos.

### 2.62 No imports من project (messages)
standalone primitive.

### 2.63 Self-describing exception types
ConfigError، LocalSettingsError، DataDirectoryError، PathEscapeError، UnsafeFilenameError.

### 2.64 Tests pinned for critical invariants
- F-004 (concurrent entropy).
- F-29 (atomic update).
- F-005 (reject empty paths).
- F-008 (local_settings atomic).
- F-17 (RLock).
- R7-1 (ContextVar).
- CFG-01 (atomic write).
- MAIN-14 (plaintext token).

### 2.65 ME-3 + LO-1 centralized constants
no scattered magic numbers (ESCAPE drift on schema changes mitigated).

### 2.66 H2 + error.md #34 per-client token registry
Communication-side، defined here (additional_tokens config).

### 2.67 C1 + error.md #34 TLS auto-generate tri-state
None / True / False explicit.

### 2.68 M2 + error.md #25 caller allowlist
allowed_caller_users opt-in.

### 2.69 M5 WAL tuning configurable
db_wal_autocheckpoint_pages + db_wal_size_limit_bytes.

### 2.70 M9 change_log retention configurable
ring_capacity + retention_days.

### 2.71 L4 watchdog tuning configurable
probe_timeout + poll_interval.

### 2.72 L6 FTS rebuild retry budget configurable

### 2.73 Issue 014 settings restore worker timeout
30s default.

### 2.74 UPLD-01 staging_promote_timeout clamp
[1, 300]s.

### 2.75 R4-14 secondary_backup_path
disaster recovery configurable.

### 2.76 R7-2 backup_retention_count
configurable.

### 2.77 No DB writes from core Identity
app_config + local_settings = file-based. clean separation.

### 2.78 Atomic write patterns reusable
- app_config: tmp + os.replace + lock.
- local_settings: tmp + os.replace + lock.
- secret_store entropy file: write + verify + bind.

### 2.79 Tripwire-protected invariants
- F-004 entropy lock.
- F-29 atomic update.
- MAIN-11 always-quote.
- F-26 tls_required default.
- 2026-04-18 path unification.
- F-11 NO mkdir at import.
- ME-3 sync responsibility.

## 3. ملخّص نقاط القوة

80+ سلوك load-bearing. الأنماط الأقوى:

- **Atomicity**: CFG-01، F-29، F-008، Issue 009.
- **Validation**: F-002، F-005، F-006، MAIN-14.
- **Race protection**: STARTUP-01، F-004 (CRITICAL)، F-29، F-008، F-17.
- **Failure handling**: F-001، F-002 (helpers)، CFG-01 fail-hard.
- **Identity**: SS-01، F-27، F-027، MAIN-14، MAIN-11.
- **Path discipline**: F-11، F-005، 2026-04-18 unification، PATH-01، M6.
- **Cross-layer alignment**: ME-3، LO-1.
- **Cross-platform safety**: PATH-01، M6 + documented non-defenses.
- **Dead-code cleanup**: F-012، Issues 001/002/008.
- **Self-describing prefixes**: dpapi:، fernet:.
- **Token preservation**: SRV-10.
- **Backwards compat**: legacy DPAPI envelope + forward migration.
- **Fail-loud per-path**: F-002 helpers (DataDirectoryError).
- **Fail-closed**: F-001 files_root + ConfigError everywhere.
- **Tripwire-protected invariants**: ~10 explicit DO NOT comments.
- **Tests pinned للـ critical invariants**.
- **Role models** (clean files): setting_keys، helpers، app_state، path_safety، messages، local_settings، startup_manager — all framework-independent.

الـ "stack" يَكشف عن **production-hardened configuration & identity** — كل safety measure له marker تاريخي يَشرحه. هذه الطبقة هي **الأنظف معمارياً** في المشروع.

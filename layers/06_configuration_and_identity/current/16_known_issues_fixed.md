# 16 — Known Issues — Fixed (Configuration & Identity Historical)

## 1. الغرض

bugs تاريخية تم إصلاحها في Configuration & Identity، موثقة بـ markers.

## 2. الـ Marker Taxonomy

| Prefix | المعنى |
|--------|--------|
| `F-NN` | Fix marker |
| `CFG-NN` | Config-specific |
| `MAIN-NN` | Main entry / startup |
| `SS-NN` | Secret store |
| `STARTUP-NN` | Startup manager / boot |
| `PATH-NN` | Path safety |
| `R-N-N` | Roadmap requirement |
| `Issue 0NN` | Issue tracker |
| `Patch 1 #N` | Patch series |
| `M-N` / M2, M5, M6, M9 | Milestones |
| `L-N` / L4, L6 | Observability |
| `H2`, `C1` | error.md hardening |
| `Batch NN / Snake.md X.Y` | Batched cleanup |
| `error.md #N` | External error log |
| `2026-04-18` | Path unification date |

## 3. أهم الـ Fixes الموَثَّقة

### App Config (app_config.py)

#### CFG-01 — Atomic config read/write
**المشكلة**: check-then-cache race + Windows mid-write truncation.
**الحل**: serialize all reads/writes تحت `_config_lock` RLock + atomic tmp + os.replace.
**أين**: lines 35-41، 323-344، 384-390.

#### STARTUP-01 — Double-check pattern
**المشكلة**: concurrent first-time load() could re-parse.
**الحل**: RLock double-check pattern (`if _config is not None: return`).
**أين**: lines 35-41، 180-187.

#### F-005 — Reject empty path strings
**المشكلة**: empty string → `Path("")` → CWD resolution → silent misroute.
**الحل**: explicit non-empty validation per role.
**أين**: lines 215-256.

#### F-006 — Explicit ConfigError في get_staging_paths
**المشكلة**: `KeyError` raised — caller couldn't tell legitimate missing config.
**الحل**: raise ConfigError مع clear message.
**أين**: lines 616-623.

#### F-009 — Rename reset_for_tests → invalidate_cache
**المشكلة**: misleading name.
**الحل**: rename + clarify usage.
**أين**: line 632.

#### MAIN-14 — Plaintext token validation post-decrypt
**المشكلة**: pre-fix validated encrypted blob length (always > 32).
**الحل**: validate plaintext token length AFTER DPAPI decryption.
**أين**: lines 292-307.

#### Batch 05 / Snake.md 7.20 — DPAPI envelope on-disk + plaintext in-memory
**المشكلة**: token plaintext على disk = file-system attacker reads.
**الحل**: DPAPI envelope على disk، plaintext في memory only.
**أين**: lines 279-290، 315-321.

#### F-26 — Require TLS على non-loopback
**المشكلة**: HTTP downgrade silent على non-loopback bind.
**الحل**: tls_required default True. operator must opt out explicitly.
**أين**: lines 154-161.

#### Issue 009 — Invalidate cache على canonical-path save
**المشكلة**: cached value stale بعد save → reads ignored disk update.
**الحل**: clear `_config = None` AFTER `os.replace`.
**أين**: lines 346-358، 402-409.

#### UPLD-01 — staging_promote_timeout clamp
**المشكلة**: SMB overhead variable.
**الحل**: clamp [1, 300]s configurable.
**أين**: lines 96-109.

#### Issue 014 — settings_restore_worker_wait_timeout
**المشكلة**: drain race على settings restore.
**الحل**: 30s default timeout.
**أين**: lines 115-125.

#### F-29 — Atomic update_atomic
**المشكلة**: lost-update race (TLS cert update overwriting token update).
**الحل**: read + merge + write + invalidate تحت SINGLE lock acquisition.
**أين**: lines 412-425، 440-490.

#### SRV-10 — Token preservation across DPAPI identities
**المشكلة**: process B (different Windows user) update_atomic re-encrypts → process A loses access.
**الحل**: skip_token_reencrypt=True default. byte-for-byte preservation.
**أين**: lines 431، 471-477.

#### F-002 — Fail-closed على malformed target
**المشكلة**: update_atomic على malformed file → corrupted overwritten.
**الحل**: validate existing config، raise ConfigError + preserve original.
**أين**: lines 501-524.

#### CFG-01 fail-hard على encryption failure
**المشكلة**: silent fall back to plaintext.
**الحل**: log critical + raise ConfigError.
**أين**: lines 369-382.

#### F-11 / R7-4 — APP_VERSION single source of truth
**المشكلة**: scattered version constants.
**الحل**: single declaration في app_config.
**أين**: lines 5، 44.

#### R4-13 — 3 roles design
**المشكلة**: standalone vs server vs client logic scattered.
**الحل**: explicit role + required fields per role.
**أين**: lines 58-68.

### App State (app_state.py)

#### F-17 — RLock for re-entrant callbacks
**المشكلة**: regular Lock → deadlock في nested signal chain.
**الحل**: threading.RLock.
**أين**: line 20.

#### F-04 — Import slot context manager
**المشكلة**: ad-hoc try_acquire/release in callers.
**الحل**: context manager `import_slot()`.
**أين**: line 347.

#### F-012 — Freeze/unfreeze removed
**المشكلة**: R6-6 freeze attempt caused visual freezing of server UI tabs.
**الحل**: removed entirely. ContextVar isolation sufficient.
**أين**: lines 54-68، 214-225.

#### F-18 — Qt event loop pumping
**المشكلة**: wait_for_import_idle blocked GUI.
**الحل**: QApplication.processEvents() في loop.
**أين**: line 321.

#### G-10 — Import cancellation protocol
**المشكلة**: shutdown couldn't cancel in-flight import.
**الحل**: register_import_canceller + signal_import_cancel.
**أين**: lines 23-26، 283-310.

#### Batch 07 / Snake.md 6.13 — Pause counter
**المشكلة**: boolean overflowed على multi-window.
**الحل**: counter بدلاً من bool.
**أين**: line 109.

#### Issues 001 / 002 / 008 — Dead-code cleanup
**المشكلة**: R6-6 freeze attempt = dead code.
**الحل**: removed.
**أين**: line 54 (refactor target documented).

#### R7-1 — ContextVar per-request scope
**المشكلة**: server PC's UI scope poisoned RPC requests.
**الحل**: `_current_scope_cv` set by middleware.
**أين**: lines 32-38.

#### R6-6 — Server-mode ContextVar isolation
**المشكلة + الحل**: documented في R7-1 + F-012 lines.
**أين**: lines 54، 193.

### Secret Store (secret_store.py)

#### F-004 — Entropy lock invariant
**المشكلة**: 2 concurrent first-callers might generate different entropy → tokens unrecoverable.
**الحل**: entire `_get_or_create_entropy()` body تحت `_entropy_lock`.
**أين**: lines 115-140، 238-294.
**Test pinned**: `test_F004_concurrent_first_call_returns_identical_bytes_matching_disk`.

#### F-27 — Per-install entropy
**المشكلة**: SS-01 LOCAL_MACHINE scope = same-machine attacker decrypts.
**الحل**: 32-byte entropy file + DPAPI pOptionalEntropy.
**أين**: lines 79-97، 154-199.

#### F-027 — Cache-integrity check
**المشكلة**: tampering / restore mid-process undetected.
**الحل**: SHA-256 hash check on every call.
**أين**: lines 296-325.

#### SS-01 — DPAPI LOCAL_MACHINE scope justification
**المشكلة**: per-user scope blocked service contexts.
**الحل**: LOCAL_MACHINE flag (0x4) + F-27 entropy mitigation.
**أين**: lines 58-75.

#### F-027 — Permission audit
**المشكلة**: world-readable entropy file.
**الحل**: ACL check + log CRITICAL على startup.
**أين**: parts of F-027 implementation.

#### Legacy DPAPI envelope compat
**المشكلة**: pre-F-27 saved tokens unreadable.
**الحل**: two-attempt decrypt (with + without entropy).
**أين**: lines 589-620.

#### Post-write entropy verification
**المشكلة**: AV filter driver might modify entropy file على write.
**الحل**: read back + verify + bind cache to disk.
**أين**: F-27 implementation.

### Local Settings (local_settings.py)

#### F-008 — Atomic set()
**المشكلة**: concurrent set() race-loss.
**الحل**: serialize read-modify-write تحت `_lock`.
**أين**: lines 33، 124.

#### F-002-class — Permissive read / strict write
**المشكلة**: malformed file على write path → silent overwrite.
**الحل**: dual-mode read (permissive on read، strict on write).
**أين**: lines 41-45، 52-62.

#### R3-6 — Per-PC notifications opt-out
**المشكلة**: forced notifications على every PC.
**الحل**: `notifications_enabled_on_this_pc` flag.
**أين**: line 7.

### Setting Keys (setting_keys.py)

#### ME-3 — Centralized thresholds
**المشكلة**: scattered magic numbers (DEFAULT_ALERT_THRESHOLD = 30 duplicated في 3+ files).
**الحل**: single source في setting_keys.
**أين**: line 25.

#### LO-1 — Bounded constants
**المشكلة**: scattered SQLITE_BATCH_CHUNK + DEAD_LETTER_MAX.
**الحل**: single source.
**أين**: lines 33-36، 39-42.

#### Batch 07 / Snake.md 6.10 — NOTIFY_STARTUP_LAST_FIRED key
**المشكلة**: restart-storm produced multiple NOTIFY_STARTUP.
**الحل**: per-day dedup key.
**أين**: lines 100-105.

#### error.md #26 — HISTORY_CLEANED + DELETIONS_PURGED events
**المشكلة**: clients didn't invalidate caches بعد scheduler housekeeping.
**الحل**: broadcast events.
**أين**: lines 165-172.

#### error.md #27 — case_restored event
**المشكلة**: undelete used case_added → confusing.
**الحل**: separate case_restored event.
**أين**: line 178.

#### F-38 — BACKUP_FALLBACK_USED event
**المشكلة**: %TEMP% fallback silent.
**الحل**: non-blocking event.
**أين**: line 185.

### Helpers (helpers.py)

#### F-11 — NO mkdir at module import
**المشكلة**: import side-effect = permission errors على read-only mounts.
**الحل**: ensure_dirs() called from main() at startup only.
**أين**: line 39.

#### 2026-04-18 — Path unification
**المشكلة**: dev mode used project folder، frozen used LOCALAPPDATA → DB divergence.
**الحل**: get_base_dir() ALWAYS returns LOCALAPPDATA.
**أين**: line 28.

#### F-002 — Fail-loud per-path
**المشكلة**: generic "directory creation failed" — couldn't identify exact failing path.
**الحل**: per-path try/except + DataDirectoryError preserves __cause__ + .path attribute.
**أين**: lines 78-109.

#### R2-11 — STAGING_DIR
**المشكلة**: scattered staging path.
**الحل**: single STAGING_DIR constant.
**أين**: line 48.

### Files Root (files_root.py)

#### F-001 — Removed blanket exception swallow
**المشكلة**: silent fallback to local disk على misconfig.
**الحل**: raise ConfigError instead.
**أين**: lines 34-45.

#### F-005 — Defence-in-depth empty path check
**المشكلة**: server config + empty files_root_local → CWD resolution.
**الحل**: explicit empty check + ConfigError.
**أين**: lines 80-93.

### Startup Manager (startup_manager.py)

#### MAIN-11 — Always quote path
**المشكلة**: heuristic "quote إذا space" broke على `&`، `^`، `%`.
**الحل**: ALWAYS quote.
**أين**: lines 99-104.

#### Frozen-only execution
**المشكلة**: dev mode polluted Registry مع Python interpreter.
**الحل**: skip Registry ops في dev mode.
**أين**: lines 44-51، 80-85، 132-136.

### Path Safety (path_safety.py) — touched-by

#### PATH-01 — Hardened against non-existent components + UNC variants
**المشكلة**: traversal أو UNC variants escaped containment check.
**الحل**: `os.path.realpath()` + `Path.relative_to()` + UNC normalization.
**أين**: lines 29-32 (clarified 2026-04-18).

#### M6 — NFC normalization
**المشكلة**: decomposed-form collisions على case-insensitive SMB.
**الحل**: NFC normalize FIRST.
**أين**: lines 118-126.

#### Batch 08 / Snake.md 7.1+7.2+7.3+7.4 — Sanitize gate
**المشكلة + الحل**: shared gate between user input + copy_files / copy_logo / copy_attachment.
**أين**: lines 7-9، 103-109، 175-182.

### Cross-layer Tuning Markers

#### M5 — WAL tuning
**المشكلة + الحل**: db_wal_autocheckpoint_pages (200 ≈ 800 KB) + db_wal_size_limit_bytes (64 MB cap).
**أين**: app_config lines 78-85.

#### M9 — Change-log tuning
**المشكلة + الحل**: ring + retention_days configurable.
**أين**: app_config lines 86-91.

#### L4 — Watchdog tuning
**المشكلة + الحل**: probe_timeout (5s) + poll_interval (30s).
**أين**: app_config lines 92-95، 110-111.

#### L6 — FTS5 rebuild retry budget
**المشكلة + الحل**: 1 retry default.
**أين**: app_config lines 112-114.

#### M2 / error.md #25 — Caller allowlist
**المشكلة**: token leakage forgery.
**الحل**: allowed_caller_users opt-in.
**أين**: app_config lines 126-134.

#### H2 / error.md #34 — Per-client token registry
**المشكلة**: single token = mass revocation.
**الحل**: tokens list (additional_tokens).
**أين**: app_config lines 135-141.

#### C1 / error.md #34 — TLS auto-generate tri-state
**المشكلة**: ambiguous default.
**الحل**: None / True / False explicit.
**أين**: app_config lines 142-152.

#### R4-14 — Disaster-recovery backup path
**المشكلة + الحل**: secondary_backup_path configurable.
**أين**: app_config lines 74-76.

#### R7-2 — backup_retention_count
**المشكلة + الحل**: configurable from app_config.
**أين**: app_config line 75.

## 4. ملخّص

50+ marker موَثَّق في Configuration & Identity. الأنماط الأهم:

- **Atomicity**: CFG-01، F-29، F-008، Issue 009.
- **Validation**: F-002، F-005، F-006، MAIN-14.
- **Race protection**: STARTUP-01، F-004، F-29، F-008، F-17.
- **Failure handling**: F-001، F-002 (helpers + app_config)، CFG-01 fail-hard.
- **Identity**: SS-01، F-27، F-027، MAIN-14، MAIN-11.
- **Path discipline**: F-11، F-005، 2026-04-18 unification.
- **Time/locale**: Issue 012 (cross-layer)، CLI-15 (cross-layer).
- **Cross-platform safety**: PATH-01، M6.
- **Dead-code cleanup**: F-012، Issues 001/002/008.
- **Centralization**: ME-3، LO-1، F-11 / R7-4.
- **Token preservation**: SRV-10.
- **Backwards compat**: legacy DPAPI envelope.

## 5. ملاحظات للمستقبل

كل bug تاريخي = invariant خفي يَنتقل سلوكياً. الـ implementations تُحَسَّم في `future/`. لكن:

- "atomic config update under single lock" يَنتقل (F-29).
- "fail-closed على malformed/empty/short" يَنتقل (F-002، F-005، F-006، MAIN-14).
- "token preservation across identities" يَنتقل (SRV-10).
- "F-004 entropy lock invariant" يَنتقل (CRITICAL).
- "F-27 + F-027 entropy + cache integrity" يَنتقل.
- "SS-01 LOCAL_MACHINE justification" يَنتقل.
- "MAIN-11 always-quote" يَنتقل.
- "F-11 NO mkdir at import" يَنتقل.
- "2026-04-18 path unification" يَنتقل.
- "F-001 fail-closed (files_root)" يَنتقل.
- "ME-3 + LO-1 centralized constants" يَنتقل.
- "Per-row scope resolution (F-006 cross-layer)" يَنتقل.
- "F-17 RLock re-entrant" يَنتقل.
- "F-04 import slot context manager" يَنتقل.
- "G-10 import cancellation" يَنتقل.
- "Batch 07 / Snake.md 6.13 pause counter" يَنتقل.
- "R7-1 ContextVar per-request scope" يَنتقل.
- "F-012 ContextVar replaces freeze/unfreeze" يَنتقل.
- "F-008 atomic local_settings" يَنتقل.
- "F-002 helpers fail-loud" يَنتقل.
- "PATH-01 + M6 sanitization" يَنتقل (cross-cutting).
- "Tier 3 plaintext WARNING visibility" يَنتقل.
- "Legacy DPAPI envelope compat" يَنتقل.
- "Forward migration على save" يَنتقل.

# 19 — Weaknesses (Services & Jobs)

## 1. الغرض

ما يَجعَل الـ Services & Jobs layer الحالية صعبة أو هشّة. توصيف فقط، لا future design.

## 2. Coupling Issues

### 2.1 scheduler ← UI (tray.show_balloon)
- Service يَستهلك UI directly.
- لو UI framework يَتَغَيَّر → scheduler يَنكسر.

### 2.2 scheduler ← rpc_app (R5-4 heartbeat)
- Service يَستهلك Communication.
- tight coupling.
- assumes server-mode فقط.

### 2.3 notifier ← PyQt6 (QDialog)
- Service يُنشِئ UI components directly.
- مَلكية مُشْتَرَكة (Service dispatch + UI display).

### 2.4 import_writer ← database (Engine direct)
- Service يَكتب SQL مباشرة (bypasses Repository).
- schema awareness.

### 2.5 case_service ← multiple Repositories
- imports cases_db، history_db، column_meta_db، file_manager، upload_staging، event_bus.
- coupling عالي (orchestration).

### 2.6 import_writer ← cases_db._ALLOWED_CASE_FIELDS (private)
- leaky abstraction.

### 2.7 No clear "service" abstraction
- 9 services + upload_staging + circuit_breaker.
- لا common interface / lifecycle.

## 3. Code Structure Issues

### 3.1 Monolithic services
- scheduler.py: 1,405 سطر.
- import_writer.py: 1,214 سطر.
- import_validator.py: 853 سطر.
- upload_staging.py: 2,095 سطر (shared).
- 4 files > 700 سطر.

### 3.2 Module-level globals across files
- scheduler: ~20 globals.
- upload_staging: ~10 globals.
- file_manager: 2 (folder cache + lock).
- notifier: 4 (root، callback، active_window، lock).
- import pipeline: minimal.
- case_service: 0 (clean).
- circuit_breaker: 0 (clean).

### 3.3 Hidden cross-layer contracts
- F-12 main-thread atomic_reset_notified.
- R3-5 backup write_lock prohibition (comment-only).
- R5-4 heartbeat scheduler→rpc_app.
- F-014 reconciliation post-purge.
- F-017 generation guard between validate + write.
- F-018 tombstone AND deleted_at IS NULL.
- F-021 batched file column writes.
- F-022 real version read.
- F-011 heartbeat-as-mitigation (KNOWN LIMITATION).
- IW-01 deferred meta على zero-row commit.
- KNOWN: caller publishes IMPORT_COMPLETED.

documented في code comments. typo doesn't fail at runtime.

### 3.4 Multiple ad-hoc retry/backoff
- 6 separate retry implementations.
- could be unified primitive.

### 3.5 Multiple lock instances
- ~15 locks across Services.
- cross-file lock-ordering analysis required.

### 3.6 Hardcoded thresholds (15+)
- 5 failures / 300s breaker.
- 7260s suspend detect.
- 20%/5% disk warn/critical.
- 30 days soft-delete retention.
- 50 files per case.
- 50 MB file size.
- 100 MB folder size.
- 240 chars path length.
- 5 sequential probes + uuid.
- 300s orphan age guard.
- 75 octets RFC 5545 line fold.
- -P1D VALARM.
- 500 MB import memory budget.
- 1000 default batch size، 200,000 max rows.
- 500ms promotion grace.
- 60s heartbeat interval.
- 100 pending orphans cap.
- 45s drain min age.

Most configurable. some hardcoded.

### 3.7 No type-safety on file operations
- raw paths كـ strings.
- لا compile-time validation للـ FileSpec kind values.

### 3.8 Marker density
- 80+ markers across services.

### 3.9 Coupling مع APScheduler
- لو scheduler library يَتَغَيَّر → wholesale rewrite.

### 3.10 sys.modules monkey-patching (api_client side)
- Cross-layer (Communication owns).
- excel_exporter assumes proxy install قبل invoke (KNOWN LIMITATION).

## 4. Configuration Rigidity

### 4.1 9-job topology hardcoded
- Adding job = code change في scheduler + tests.

### 4.2 12-module proxy registration (api_client side, cross-layer)
- Communication owns. mentioned here لأن services consumed via proxy.

### 4.3 Hardcoded RFC 5545 line fold (75 octets)
- standard، لكن code-defined.

### 4.4 Hardcoded reminder duration (-P1D)
- not configurable.

### 4.5 Hardcoded backup paths (BACKUPS_DIR + %TEMP%)
- F-38 fallback hardcoded.

### 4.6 Hardcoded retention (30 days soft-delete)
- per app_config? mostly hardcoded.

### 4.7 Hardcoded disk thresholds (20%، 5%)
- error.md #28. configurable via app_config.

### 4.8 Hardcoded breaker (5 failures / 300s)
- defaults. constructor params.

### 4.9 Hardcoded file/folder sizes (50 MB / 100 MB / 50 files)
- per-case limits.

### 4.10 Hardcoded notifier window size (560×460)
- not configurable.

### 4.11 Hardcoded staging probe timeout layers
- multiple defaults.

### 4.12 IPv6 / cross-platform NOT supported
- Windows-specific (server_setup, file_manager SMB retry).

## 5. Robustness Concerns

### 5.1 F-011 heartbeat-as-mitigation
- KNOWN LIMITATION explicit.
- worst-case = pre-fix behavior.
- Tripwire-protected coupling — invariant غير قابل للاكتشاف بـ static analysis.

### 5.2 F-37b cached formula values silently accepted
- KNOWN LIMITATION + deferred fix.
- semantic corruption risk.

### 5.3 No deduplication on AUDIT_LOG_FAILURE
- KNOWN LIMITATION.
- re-emits daily.
- Tripwire: 7+ consecutive cycles → revisit.

### 5.4 Caller publishes IMPORT_COMPLETED
- KNOWN LIMITATION.
- cross-layer hidden contract.

### 5.5 Atomic snapshot fallback availability (validator)
- chooses AVAILABILITY over fail-fast.
- Tripwire documented.

### 5.6 date_fields excluded from atomic snapshot
- Tripwire documented.

### 5.7 Non-English Windows credential detection
- Text-matching English-only.
- Tripwire.

### 5.8 Programming errors absorbed in QThread
- TypeError / ValueError / AttributeError → UNKNOWN.
- prevents UI hang لكن hides real bugs.

### 5.9 case_id never reused assumption
- AUTOINCREMENT assumption.
- future schema change قد يَنتهك.

### 5.10 TOCTOU symlink check
- accepted لـ single-user desktop.
- unsafe على network storage.

### 5.11 Multi-server HA NOT supported
- Single PID lock.
- 2 schedulers → double notifications.

### 5.12 Schedule-driven cycle (NO event-driven)
- mid-day case insertion → wait until next cycle.

### 5.13 Single notification queue
- لو UI thread stalled → queue grows.

### 5.14 Cycle lock contention
- 1 cycle at a time.

### 5.15 No event sourcing
- direct UPDATE.
- لا audit trail of "case-was-classified-X-on-day-Y".

### 5.16 No automated full failure-injection tests
- Pinned tests cover key fixes.
- Full coverage gap.

### 5.17 No metrics on services health
- No p95/p99 latency.
- No error rate buckets.

### 5.18 R3-5 backup write_lock prohibition = comment-only
- لا compile-time guard.

### 5.19 R5-4 heartbeat = scheduler-only assumption
- documented في scheduler docstring.
- لا cross-file enforcement.

### 5.20 F-022 sole producer = code review only
- لا runtime guard.

### 5.21 Initial proxy install timing assumption (excel_exporter)
- KNOWN LIMITATION.
- delayed async proxy install would break client-mode export.

### 5.22 5 MB /changes payload cap (cross-layer Communication)
- mentioned هنا — services indirectly affected.

## 6. Concurrency Issues

### 6.1 Lock chain depth across files
- write_lock → cycle_lock → cache_lock → ... → database._lock.
- Cross-file invariant.

### 6.2 7 ad-hoc rate-limit state machines (cross-layer)
- mostly Communication-owned.

### 6.3 ~15 locks across Services
- cross-file lock-ordering analysis required.

### 6.4 SCH-01 single-process midnight reset
- 2 callers (Qt tick + APScheduler cron) compete safely.
- multi-server HA → double-execution NOT supported.

### 6.5 F-31 lock snapshot pattern
- subtle: forget to snapshot → race.

### 6.6 RLock re-entrancy invisible (event_bus, cross-layer)
- Communication-owned.

### 6.7 Heartbeat thread + main thread (upload_staging)
- 2 threads coordinate via Event + lock.
- لو heartbeat fails → silent degradation (mitigation).

### 6.8 Concurrent stage_for_upload
- coordinated via _pending_orphans_lock + uuid uniqueness.

### 6.9 file_manager folder cache + multiple writers
- _folder_cache_lock guards.

### 6.10 import_writer + concurrent reads/writes
- write_lock-guarded by RPC dispatcher.
- inside transaction = serialized.

## 7. Validation/Quality

### 7.1 No type-safety on wire (cross-layer Communication)
- mentioned هنا — services produce/consume wire types via rpc_types.

### 7.2 Hidden contracts in code comments
- documented في 3.3 above.

### 7.3 Hardcoded thresholds without justification documents
- 30-day retention، 5-min heartbeat، 5 MB cap = arbitrary.
- لا centralized justification.

### 7.4 No metrics on services health
- documented في 5.17 above.

### 7.5 Scattered observability
- Multiple log levels.
- 5+ logger names.
- لا structured logging.

### 7.6 No deadline_status tier for services
- different thresholds for different concerns.

## 8. Structural Limitations

### 8.1 Schedule-driven cycle (no event-driven)
documented في 5.12 above.

### 8.2 Single notification queue
documented في 5.13 above.

### 8.3 Cycle lock contention
documented في 5.14 above.

### 8.4 No multi-server coordination
documented في 5.11 above.

### 8.5 No event sourcing
documented في 5.15 above.

### 8.6 Single-process server
documented cross-layer.

### 8.7 Single binary، 3 modes
documented cross-layer.

### 8.8 sys.modules monkey-patching (Communication owns)
documented في 3.10 above.

### 8.9 Initial proxy install timing
documented في 5.21 above.

## 9. Documentation Gaps

### 9.1 GOOD.md / external docs referenced
- Some markers reference external docs.

### 9.2 R5-4 heartbeat = scheduler-only assumption
documented في scheduler docstring.

### 9.3 F-001 _persisted_seq invariant (cross-layer Communication)
documented في rpc_app comments.

### 9.4 F-22 sole producer (cross-layer Communication)
documented في rpc_app comments.

### 9.5 F-31 lock snapshot pattern documented في scheduler comments
- Easy to forget on refactor.

### 9.6 No automated tests for full failure-injection
documented في 5.16 above.

### 9.7 KNOWN LIMITATION: heartbeat-as-mitigation
documented في 5.1 above. tripwire غير enforceable.

## 10. ملخّص

~50 weakness في 9 فئات. الأكثر إيلاماً:

1. **Service ← UI direct calls** (notifier QDialog، scheduler tray).
2. **Service ← Communication coupling** (R5-4 heartbeat).
3. **4 monolithic services files** (~5,400 سطر combined).
4. **Hidden cross-layer contracts** (F-12، R3-5، R5-4، F-014، F-017، F-018، F-021، F-022، F-011، IW-01).
5. **Module-level globals** (~36 across files).
6. **Configuration rigidity** (15+ hardcoded thresholds).
7. **No "service" abstraction** (9 services + shared upload_staging + circuit_breaker).
8. **APScheduler coupling** (لو library يَتَغَيَّر = wholesale rewrite).
9. **F-011 heartbeat-as-mitigation tripwire** (invariant غير enforceable).
10. **F-37b cached formula values silently accepted**.
11. **No multi-server / HA support**.
12. **6 ad-hoc retry/backoff implementations**.
13. **15+ locks cross-file** (lock-ordering analysis required).
14. **import_writer Engine direct** (database.get_connection bypasses Repository).
15. **case_service multi-Repository coupling** (orchestration).

الـ trade-off: Services & Jobs handled growing complexity via patches، لكن **technical debt واضح**.

الـ behaviors load-bearing (تقرير 18) تَستحق الحفاظ — الـ implementations تُحَسَّم في `future/`.

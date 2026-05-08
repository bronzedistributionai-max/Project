# 29 — Preservation Summary: ما الذي يجب ألا يضيع من Database عند كتابة `future/`

> **الغرض**: خلاصة مركَّزة. ليست تكراراً للتقارير 01-28، بل **distilled invariants** يجب الحفاظ عليها مهما تَغَيَّرت التكنولوجيا التحتية.
> **القارئ**: من سيكتب `02_database/future/`.
> **القاعدة**: كل بند هنا له **سبب موثَّق في 01-28** — راجع الإشارات قبل أي قرار إلغاء.

---

## §1 الـ Data Integrity Guarantees (لا تتنازل)

### 1.1 Soft delete + 30-day Undo window
- DELETE المباشر **مرفوض** للـ user data.
- tombstone (`deleted_at IS NOT NULL`) يَبقى حتى الـ retention purge.
- user يَستطيع Undo داخل الـ window.
- **مرجع**: 25 §3، 28 §3.

### 1.2 Tombstones invisible في كل read user-facing
- `deleted_at IS NULL` يُحقَن كأول condition في كل query.
- يَشمل: get_filtered، get_all_with_status، get_case_by_id، count_cases.
- **اختبار**: إزالته يُسَرِّب tombstones — regression خطير.
- **مرجع**: 25 §1.2(أ)، 11 §7.

### 1.3 Tombstones excluded من unique index
- partial unique index `WHERE deleted_at IS NULL`.
- user يَستطيع إعادة إنشاء mark بَعد soft-delete.
- **مرجع**: 28 §4.2 (v21-B)، 09 §3.

### 1.4 Tombstones excluded من FTS
- AU trigger conditional `WHERE new.deleted_at IS NULL`.
- لا false-positive rowids في search.
- **مرجع**: 28 §4.3 (v21-C)، 08 §8.3.

### 1.5 Audit trail must survive hard delete
- `history_log.case_id_snapshot` denormalised، **never NULLed على FK cascade**.
- audit يَنجو من purge.
- **مرجع**: 28 §4.1 (v21-A)، 14.

### 1.6 Audit row في نفس tx الـ business operation
- لا "best-effort audit" — failure في audit = rollback في الـ business operation.
- legal-compliance gap closed (BUG-02، BUG-03).
- **مرجع**: 25 §3.2، 14 §4.

### 1.7 Optimistic Concurrency Control عبر `version` field
- كل UPDATE يَفحص الـ version + يَزيدها.
- lost updates مستحيلة.
- UI يَحمل version مع row، يُمَرِّرها في update.
- **مرجع**: 11 §5.2-5.3.

### 1.8 All-or-nothing batch operations
- `mark_notified_batch`: rowcount mismatch لأي chunk → rollback كل الـ batch.
- `delete_cases_batch`: audit failure → rollback.
- `import_writer`: single BEGIN IMMEDIATE wrapping all batches (CR-01).
- **مرجع**: 25 §4.2، 25 §3.6، 27 §4.

---

## §2 الـ Concurrency Contracts (load-bearing)

### 2.1 Single shared write_lock
- كل write يَمر بـ `utils.write_lock.write_lock` (RLock).
- foundation للـ one-process architecture.
- يَجعَل cross-process write trap مستحيلاً.
- **مرجع**: 17 §1، 22 §4.1.

### 2.2 Canonical Lock Ordering Chain
```
write_lock → cases_db._cycle_lock → cases_db._cache_lock
          → history_db._failure_lock → app_state._lock
          → database._lock
```
- لا code path يَجوز يَأخذ هذه الـ locks في ترتيب معكوس.
- debug-mode tracker يَفرض الـ contract في kل pytest run.
- **مرجع**: 17 §2، 17 §3.

### 2.3 Cycle lock بين midnight reset والـ check cycle
- يَمنع cycle يَبدأ قبل midnight ويَكتب marks بعدها (lost أو wrong day).
- `cases_db._cycle_lock` (RLock).
- **مرجع**: 25 §4.6، 11 §2.3.

### 2.4 Cache invalidation under write_lock
- settings_db `_invalidate_cache` يَتَطلَّب write_lock held (Issue 006).
- column_meta_db نفس النمط.
- لا window حيث reader يَرى new DB + old cache.
- **مرجع**: 12 §3، 26 §8.

### 2.5 F-017 atomic snapshot للـ essential mapping
- `(mapping، generation)` يُلتَقط atomically تحت `_cache_lock` واحد.
- import_writer يَتحقَّق `current_generation == capture_generation` قبل write.
- mismatch = abort loud، لا silent stale write.
- **مرجع**: 26 §7، 27 §10.

---

## §3 الـ Recovery + Safety Nets (لا تنازُل)

### 3.1 Detection of crash-corrupted DB قبل initialize
- `check_recovery_needed()` يَكشف "DB فارغ + backup فيه cases".
- يُسْتَدْعَى **قبل** `initialize()` — وإلا الـ recovery signal يُمحى للأبد.
- **مرجع**: 10 §4، 02 §3.

### 3.2 Atomic restore (4-layer F-005)
- 4 invariants:
  1. exit state = entry state على failure.
  2. exit state = validated backup على success.
  3. no external connections during execution (`_restore_in_progress` flag).
  4. canonical path unreachable at OS level during commit (best-effort directory isolation).
- sidecars-first ordering: quarantine WAL/SHM **قبل** الـ replace — يَمنع stale WAL replay على restored DB.
- rollback في reverse order.
- **مرجع**: 10 §6-§9.

### 3.3 Pre-migration auto-backup
- قبل أي migration block، نسخة احتياطية إجبارية.
- لو الـ backup فشل، الـ migration لا يَجري — لا migration بدون backup.
- **مرجع**: 05 §3.6، 28 §11.

### 3.4 Pre-import backup إجباري (F-38)
- BACKUPS_DIR primary، %TEMP% fallback.
- لو الاثنان فشلا: `BackupRequiredError` — abort قبل أي write.
- secondary safety beyond CR-01 atomicity.
- **مرجع**: 27 §5.

### 3.5 WAL checkpoint TRUNCATE في close_all مع verification
- DB-13: يَفحص الـ PRAGMA result الفعلي (busy، pages_log).
- على busy: CRITICAL log + `DB_HEALTH_DEGRADED` event.
- يَكشف "next launch will replay" scenario.
- **مرجع**: 02 §4.3.

### 3.6 Integrity check قبل initialize
- `PRAGMA quick_check` على startup.
- على failure: RuntimeError → user يَستعيد من backup.
- F-08: handles `None` result على ملفات شديدة التآكل.
- **مرجع**: 05 §3.5.

### 3.7 Compensating rollback في set_essential_role (DB-07)
- لو rebuild_dynamic_indexes يَفشل بعد role change:
  - snapshot يَستعيد role state للـ column + previous owner.
  - retry rebuild بالـ state القديم.
  - column_meta + indexes يَبقيان in lock-step.
- لو الـ compensating rebuild فشل أيضاً: CRITICAL log + manual recovery instructions.
- **مرجع**: 26 §4، 22 §3.

---

## §4 السلوكيات Cross-Cutting الحرجة

### 4.1 Per-scope independence (workspaces)
- column_meta rows مستقلة لكل scope.
- essential role assignments مستقلة.
- delete column في scope-A لا يُؤَثّر على scope-B.
- physical column مشتركة لكن logical separation كاملة.
- **مرجع**: 26 §2، 15 §3.

### 4.2 Cross-scope fail-closed
- get_filtered مع `scope='*'` + `column_values` / `column_date_ranges` → DatabaseError.
- لا silent broaden، لا fallback إلى active scope columns.
- **استثناء**: search expansion عبر كل scopes — fail-broaden مَقصود.
- **مرجع**: 25 §1.2(د-هـ).

### 4.3 STRICT status_name semantics
- `status_name='X'` يَستثني `status_id IS NULL` تلقائياً.
- للحصول على unassigned، استخدم `no_status=True` (متبادل).
- **مرجع**: 25 §1.2(ب).

### 4.4 SQL injection defenses (multiple layers)
- `_safe_col` regex على كل column name interpolation.
- whitelist عبر `column_meta_db.get_allowed_fields(scope)`.
- SQL reserved words check (M-7).
- VALID_ORDER_FIELDS whitelist في history_db.
- **مرجع**: 23 §6، 11 §3.

### 4.5 Generation counters للـ stale-detection
- settings_db و column_meta_db كلاهما expose `get_generation()`.
- callers يَستخدمونها لـ "did anything change since I computed?".
- pattern: capture gen → compute → check gen on use → recompute on mismatch.
- **مرجع**: 12 §3.3، 26 §7.3.

### 4.6 Failure tolerance في audit + cleanup
- `history_db.log` لا يَرفع — failure tolerance.
- `cleanup_old_records` `try_acquire(timeout=120)` — تَتَخَطَّى لو writer hung.
- consecutive failure tracking → alert بعد 3 skips.
- **مرجع**: 14 §3.

---

## §5 Business Rules المُتَجَذِّرة في الـ Database

### 5.1 Duplicate detection rules
- 3-tuple: `(LOWER(TRIM(trademark_name)), LOWER(TRIM(app_no)), LOWER(TRIM(country)))`.
- NULLIF semantics: empty essential → unique بنفسه.
- per-scope (workspace partition).
- **مرجع**: 27 §6، 09 §3.

### 5.2 Status validation
- name length cap 100.
- reject NULL bytes / control chars (F-15).
- letters، digits، spaces، hyphens، Arabic chars only.
- case-insensitive name matching (`COLLATE NOCASE`).
- **مرجع**: 27 §8، 13 §2.

### 5.3 Deadline normalization
- shared logic بين cases_db و import_writer (M-02، CF-02).
- `clean_deadline` + `to_date` + `days_remaining` from `utils.date_utils`.
- **مرجع**: 11 §4.4، 27 §7.

### 5.4 Notification daily reset
- midnight: `notified_today = 0` لكل live cases.
- atomic مع `LAST_RESET_DATE` setting (single tx).
- SCH-01 idempotent guard: لو already reset اليوم → skip.
- DB-14 UPSERT بدلاً من UPDATE.
- tombstones untouched (Batch 01 / 2.9).
- **مرجع**: 25 §4.5.

### 5.5 30-day Undo window
- default retention للـ purge_old_deletions.
- negative retention rejected.
- BEGIN IMMEDIATE wrapping SELECT + DELETE + belt-and-braces re-assert.
- DB-10 scope filter optional.
- **مرجع**: 25 §3.4.

### 5.6 Mono-physical schema، multi-display (Option A)
- Both scopes share canonical 5 columns (mark_text، exp_date، app_no، country، logo).
- Differ only in display_name.
- v24 enforces.
- **مرجع**: 28 §7.

---

## §6 الـ Patterns التي تَستحق النقل

### 6.1 atomic_ddl_transaction
- `isolation_level=None` + `BEGIN IMMEDIATE` يَدوي + COMMIT/ROLLBACK صريح.
- يَدعم اختياري FK off للـ table renames.
- يَلتقط `BaseException` (حتى Ctrl+C).
- **مرجع**: 06.

### 6.2 fts_retry pattern (CF-01)
- rollback → rebuild → retry once.
- centralized، يَتجنّب duplication.
- `event_bus.publish(DB_HEALTH_DEGRADED)` بعد rebuild.
- **مرجع**: 08 §5.

### 6.3 Tainted connection flag (Issue 004)
- لو PRAGMA حرج فشل في الاستعادة → mark connection `_tainted`.
- next `get_connection` يَستبدله.
- **مرجع**: 02 §3.3.

### 6.4 Re-entrancy guards
- F-001: `_local.resolving_timeout` ضد recursion.
- F-03: re-check `_local.conn` بعد internal recursion.
- **مرجع**: 04 §4، 02 §3.6.

### 6.5 Defensive sub-migrations
- كل sub-migration مستقلة في try/except.
- failure في واحدة لا تَكسر الأخريات.
- **مرجع**: 28 §8.5.

### 6.6 Dynamic index rebuild after role changes
- rebuild_unique_index، rebuild_fts_triggers، rebuild_deadline_index، rebuild_composite_status_deadline_index.
- centralized via rebuild_dynamic_indexes.
- يَتعامل مع column_meta drift.
- **مرجع**: 09.

### 6.7 Markers في الكود (F-NNN، DB-NN، MAIN-NN)
- audit trail تاريخي.
- كل marker له comment يَشرح المشكلة + الحل + الـ trade-off.
- archaeology سهل لاحقاً.
- **مرجع**: 22.

### 6.8 Tripwire pattern
- "if X happens، do Y" comments.
- يُوَجِّه future work بدون فرض machinery اقتراحية.
- **مرجع**: 21 §3.

---

## §7 Cross-Layer Touchpoints (يَجب الحفاظ على الـ semantics)

### 7.1 ContextVars للـ user identity
- `current_user`, `current_ip` في history_db.
- يُعَيَّن من Communication layer middleware.
- audit trail يَلتقط من فعل التَغيير + من أين.
- **مرجع**: 14 §3، 28 §2.

### 7.2 event_bus integration
- DB يُنشُر events: `DB_HEALTH_DEGRADED`، `CASE_UPDATED`، `STATUSES_CHANGED`، `IMPORT_COMPLETED`، `MIDNIGHT_RESET_REQUESTED`، `AUDIT_LOG_FAILURE`، `DAILY_RESET_OK/FAILED`.
- consumers (UI، scheduler) يَتَفاعلون.
- **مرجع**: 23 §7.

### 7.3 Post-write hooks (HI-2) في settings_db
- synchronous على writer thread.
- بعد commit، قبل return.
- يَسد window الـ stale cache reads بين الـ DB write والـ async event delivery.
- **مرجع**: 12 §4.

### 7.4 Lock chain يَمتد عبر طبقات
- write_lock في utils، Repos في modules، database._lock في Engine.
- contract موَحَّد عبر canonical chain.
- **مرجع**: 17 §2، 20 §5.

---

## §8 Anti-patterns لا يجب نقلها

### 8.1 Engine يَستهلك Repository
- `database._resolve_connection_timeout` يَستدعي `settings_db.get_int` — اعتماد عكسي.
- مَخفَّف بـ F-001 re-entrancy guard، لكنه باقٍ.
- **في الـ future**: timeouts من Configuration layer مباشرة، لا من Repository.

### 8.2 Engine يَقرأ من Configuration في كل اتصال جديد
- `database.get_connection` يَستورد `app_config.get` لـ WAL settings.
- اعتماد + I/O overhead.
- **في الـ future**: pass config إلى Engine عند initialize.

### 8.3 Domain يَستورد Repository
- `logic.py` يَستورد cases_db, settings_db.
- يَمنع testing logic بمعزل.
- **في الـ future**: Domain pure — Repos تُحقَن.

### 8.4 UI يَستورد Repository مباشرة
- 7+ ملفات UI تَستورد cases_db، column_meta_db، history_db مباشرة.
- يَجعَل client mode يَعتمد على monkey-patch (`_RemoteModule`).
- **في الـ future**: UI ↔ Application Services فقط.

### 8.5 import_writer يَتجاوز cases_db
- duplicates validation + audit + fts_retry orchestration.
- **في الـ future**: Application Services يَدعم external transactions، import_writer يَستخدمه.

### 8.6 Repository يُغَيِّر physical schema
- column_meta_db.add_column يَفعَل ALTER TABLE.
- migrations الـ formal لا تَعرف.
- **في الـ future**: schema migrations explicit، dynamic columns عبر mechanism مختلف (typed columns، flexible JSON, إلخ).

### 8.7 cases_db = "fat repository"
- يَخلط CRUD + Validation + Computed fields + OCC + FTS retry.
- **في الـ future**: split إلى:
  - Repository (CRUD pure).
  - Domain Logic (validation + computed fields).
  - Application Service (orchestration).

### 8.8 3 acquisition paths لـ write_lock
- `acquire(timeout)` raises، `try_acquire(timeout)` returns bool، `write_lock.acquire(timeout=)` legacy returns bool.
- footgun موثَّق.
- **في الـ future**: واحدة فقط (مع type-safe semantics).

---

## §9 الـ Trade-offs الواعية (قابلة للنقاش لكنها مقصودة)

### 9.1 Single global write_lock = bottleneck
- كل write على مستوى العملية يَنتظر.
- correctness vs throughput.
- **بديل في الـ future**: DB engine يَدعم concurrent writes (مثل PostgreSQL).

### 9.2 SQLite + WAL على SMB
- شبكة قاسية + file lock contention.
- مُخَفَّف بـ aggressive autocheckpoint (200 pages) + recovery dialog.
- **بديل في الـ future**: DB server حقيقي بدلاً من file-on-share.

### 9.3 Forward-only migrations
- لا rollback. backup هو الـ "downgrade strategy".
- **بديل**: schema versioning يَدعم branching (محدود الفائدة).

### 9.4 schema-as-data via column_meta
- مرونة عالية للـ user.
- ALTER TABLE من Repository code.
- **بديل**: schema fixed + flexible JSON columns لـ user-defined fields.

### 9.5 In-process change_log mechanism (SRV-04)
- _persist_lock + _changes_cv في rpc_app.
- subsystem-local locks (isolated من canonical chain).
- **بديل**: external pub/sub (Redis، إلخ).

---

## §10 Bugs تاريخية للتذكُّر — لا تَكرّرها

| Pattern | Bug | Fix |
|---------|-----|-----|
| WAL على force-kill | DB يَظهر فارغاً بعد crash | F-005 (4-layer recovery) |
| recursion في initialize | ~1000 connections مَسْرَّبة | F-001 re-entrancy guard |
| OperationalError uncaught | thread يَعلِق على dead handle | F-003 |
| close_all لا يُغلق worker connections | WAL never truncated → corruption | DB-09 (`check_same_thread=False`) |
| DDL خارج transaction | implicit COMMIT يَكسر atomicity | F-16 (atomic_ddl_transaction) |
| FTS rebuild يَشمل tombstones | search false positives | DB-01 |
| audit row في tx منفصل | partial audit trail | DB-03 / DB-05 / DB-06 |
| validation snapshot غير atomic | import يَكتب في wrong columns | F-017 |
| role change بدون index rebuild | wrong query plans | DB-07 + compensating rollback |
| DROP+CREATE FTS triggers بدون atomic | DB بدون triggers على failure | BUG-05 |
| mark_notified_batch بدون deleted_at filter | notifications لـ deleted cases | F-011 |
| rowcount حساب على مستوى batch فقط | partial mark on missing rows | All-or-nothing rowcount check |
| post-write hook يُؤجَّل عبر event_bus | scheduler يَقرأ stale cache | HI-2 (synchronous hooks) |
| close_all قبل reopen | "Database is shutting down" forever | F-12 (reopen) |
| `_TrackedLock` lock chain غير مُفَرَّض | ordering bugs غير مُكتَشَفة | F-6 + debug tracker |
| migration partially-landed | version advances بصمت | Issue 010 (atomic_ddl wrap) |

---

## §11 الـ Acid Test للـ Future

عند كتابة `02_database/future/`، اِسأل عن كل invariant هنا:

1. **هل الـ future يَحفظ هذا الضمان؟** لو لا → بدليل صريح + إشارة لـ ما يَستبدله.
2. **هل الـ future يَحلّ المشكلة الأصلية بطريقة أنظف؟** لو نعم، اشرح كيف.
3. **هل الـ future يُبَسِّط بدون أن يُضيع correctness؟** اختبر ضد الـ bugs التاريخية.
4. **هل الـ future يُتَيح testing بمعزل؟** كل invariant يَستحق test.

---

## §12 الخلاصة

29 تقريراً في `02_database/current/` يَصِفُ:
- ~9,500 سطر كود.
- 24 schema migration.
- 70+ markers تاريخي.
- 22 weakness identified.
- 10+ strength categories.
- 8 cross-layer touchpoints.

هذا الملف (29) يُلَخِّص ما لا يَجوز ضياعه. **اقرأه قبل أن تَكتب أي سطر في `future/`.**

---

## §13 Database/current Closure Note

> هذه الـ closure هي **العقد** بين `current/` و `future/`. إغلاق صريح للمرحلة قبل الانتقال.

### 13.1 ما أصبح موثَّقاً بثقة عالية

- **Engine internals**: connection lifecycle، threading model، timeouts، PRAGMAs، WAL، FTS.
- **Schema evolution**: كل الـ 24 migrations مع منطق وسبب كل واحدة.
- **Atomic DDL machinery**: atomic_ddl_transaction + foreign_keys_off + isolation_level=None.
- **Crash recovery**: F-005 4-layer state machine بكل invariants و orderings.
- **Concurrency contracts**: write_lock، canonical chain، debug tracker، 3 acquisition paths.
- **Repositories APIs**: cases_db، settings_db، status_db، history_db، column_meta_db، mapping_db (interfaces + الـ load-bearing behaviors).
- **Filter system**: STRICT semantics، cross-scope fail-closed، FTS vs LIKE fallback.
- **Notification atomicity**: F-011 invariant، SCH-01 idempotent guard، DB-14 UPSERT.
- **Soft-delete lifecycle**: 30-day Undo، tombstone-aware indexes/FTS.
- **Dynamic schema** (column_meta): per-scope independence، F-017 atomic snapshot، DB-07 compensating rollback.
- **Import pipeline**: CR-01 atomicity، pre-import backup، duplicate rules، WarningItems.
- **70+ markers تاريخية** مَفهرَسة في 22.

### 13.2 ما ما زال غير محسوم (Gaps موثَّقة)

> هذه ليست أخطاء، بل **حدود التَغطية** التي يجب أن تَدركها قبل البدء بـ `future/`.

1. **server/rpc_app.py (3,639 سطر)**: غُطّي مفهومياً في 19. الـ change_log mechanism (`_persist_lock`، `_changes_cv`، long-poll `/changes`) لم يُفَصَّل بالكامل. كل RPC endpoint بحدّ ذاته لم يُحَلَّل.
2. **50+ test file**: لم تُغَطَّ. tests تَحفظ contracts غير موثَّقة في الكود.
3. **بعض الدوال في الـ Repos**: `get_distinct_column_values`، `_get_case_including_deleted`، `update_column_type`، `set_visibility`، `set_sort_order`، `reorder_columns` تُذكر مفهومياً بدون تفصيل سلوكي.
4. **التَفاعل الكامل** بين history_db و `logic._dead_letter` (الذي صار persistent في v22) — pipeline الـ retry والـ delivery.
5. **Tripwires غير مُفَعَّلة**: عَدّاد متى تَنفجر (Sentry post-init، scheduler F-014، إلخ) — السلوك المُتَوَقَّع عند تَفعيلها لم يُختَبَر.
6. **Edge cases للـ FTS5**: ما يَحدُث على SQLite builds التي تَفتقر FTS كاملاً (ليس trigram فقط)؟ غير مُختَبَر صراحةً.
7. **Backup directory permissions**: ما السلوك لو BACKUPS_DIR موجود لكن read-only؟ FB001 fix يُذكر بدون تَفصيل.
8. **القياس الفعلي للأداء**: لا metrics على write_lock contention، RPC latency، queue depth — أرقام حقيقية مَفقودة.

### 13.3 ما يجب قراءته **أولاً** عند كتابة `database/future/`

ترتيب موصى به:

```
1. هذا الملف (29 §1-§13)         ← الـ master reference
2. 24_weaknesses                  ← المشاكل التي يجب على future حلّها
3. 23_strengths                   ← ما يستحق الحفاظ عليه
4. 20_boundary_violations         ← الكسور التي يجب أن تَختفي
5. 25_cases_db_behaviors          ← السلوكيات الـ load-bearing
6. 26_column_meta_dynamic_behaviors  ← invariants الـ dynamic schema
7. 27_import_pipeline_db_view     ← high-stakes write atomicity
8. 28_migrations_v18_to_v24       ← أحدث القرارات الـ schema-level
9. 10_crash_recovery_and_restore  ← الحماية الإلزامية
10. 22_known_issues_fixed         ← bugs لا تَكَرَّرها
```

**ليس مطلوباً قراءة 02-09، 11-19، 21 إلا عند الحاجة المرجعية**.

### 13.4 ما لا يَجوز اعتباره قرار `future/` (مُتَّخَذ في `current/`)

> الفصل بين "ما تم توثيقه" و "ما يحتاج قرار في future" حرج. الأشياء التالية **ليست** قرارات pre-decided — هي مفتوحة للنقاش في `future/`:

- **اختيار DB engine** (PostgreSQL، SQL Server، MariaDB، SQLite بسيرفر مخصّص، إلخ) — قرار مفتوح.
- **اختيار transport protocol** (gRPC، WebSocket، REST مع OpenAPI، message queue) — قرار مفتوح.
- **In-memory cache vs distributed** (Redis، Memcached، none) — قرار مفتوح.
- **Forward-only vs bidirectional migrations** — قرار مفتوح.
- **Schema-as-data (column_meta) vs typed columns** — قرار مفتوح.
- **Single-writer model vs multi-writer** — قرار مفتوح.
- **Soft delete retention period** (30 يوم حالياً، قابل للتعديل).
- **Sentry vs other observability** — قرار مفتوح.
- **Audit table separation** (history_log واحد vs مَوَزَّع) — قرار مفتوح.
- **partitioning أفقي / sharding / replication** — قرارات مفتوحة.

> القاعدة: **لو 29 §1-§5 لم يُلْزِمك بـ X، فـ X ليس قراراً مُسَبَقاً**.

### 13.5 الضمانات التي يجب أن تنتقل إلى `future/` أو تُستبدل بضمان مكافئ

> هذه ليست أوامر بنسخ تنفيذ `current/`، بل **ضمانات سلوكية** يجب الحفاظ عليها.
> يجوز تغيير طريقة التنفيذ في `future/`، لكن **لا يجوز حذف الضمان نفسه** دون بديل واضح وموثَّق.

1. **Soft delete + Undo window** أو آلية مكافئة تَمنع الحذف النهائي الفوري.
2. **All-or-nothing batch semantics** للعمليات الجماعية عالية الخطورة.
3. **Atomic recovery من crash** أو آلية استرداد مكافئة.
4. **Audit trail يَنجو من hard delete**.
5. **Lock-step بين metadata و indexes** أو بديل يَمنع drift بين تعريف الأعمدة والفهارس.
6. **Validate-then-write atomic snapshot** لمنع تَغيُّر metadata بين الفحص والكتابة.
7. **Pre-import safety net**: backup أو snapshot أو rollback/recovery mechanism مكافئ قبل أي import عالي الخطورة.
8. **Tombstone-aware uniqueness + search** أو بديل يَحفظ الـ semantics نفسها.
9. **Per-scope independence** إذا بَقي دعم multi-workspace.
10. **Failure tolerance في audit + cleanup** بحيث لا تَكسر الأعطال الثانوية العملية الأساسية.

### 13.6 معايير "Database/current جاهز للانتقال"

اِسأل نفسك قبل البدء بـ `future/`:

- [ ] قرأت 29 كاملاً؟
- [ ] فهمت §13.4 (ما لا يجب اعتباره pre-decided)؟
- [ ] فهمت §13.5 (ما يَنتقل تلقائياً)؟
- [ ] الـ gaps في §13.2 إما مَفهومة أو غير مُهِمَّة لـ scope الـ future الحالي؟
- [ ] لديك إجابة "نعم/لا" لكل سؤال في §11 Acid Test؟

لو كل الإجابات نعم → `Database/current` **مُغْلَق**. ابدأ `future/`.
لو لا → اِسد الـ gap أولاً.

### 13.7 الخاتمة الرسمية

> **Database/current** هو **توصيف للواقع**، ليس وصفة للمستقبل.
> **Database/future** سيَنطلق من هذا التوصيف لكن **لا يَلتزم به** إلا في حدود §13.5.
> الـ closure هذه هي العقد بين المرحلتين.

`Database/current` — ✅ مُغْلَق مبدئياً، في انتظار مراجعة المستخدم النهائية.

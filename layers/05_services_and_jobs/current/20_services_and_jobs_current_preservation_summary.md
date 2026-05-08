# 20 — Services & Jobs / current — Preservation Summary + Closure Note

> **هذا الملف هو أهم ملف لكاتب `future/`.**
> ليس مجرد تجميع للتقارير 01–19 — هو **filter قرار**: ماذا يَنتقل سلوكياً، وماذا يُتْرَك للحسم في `future/`.

---

## §0. Ownership Note

**بعض الضمانات أدناه لا تُنَفِّذها هذه الطبقة وحدها. دور هذه الطبقة في `future/` هو احترام هذه الضمانات وعدم تجاوزها، أما ملكية التنفيذ النهائية فتُحسم في `future/`.**

| الضمان | المالك الفعلي | علاقة Services & Jobs |
|--------|----------------|----------------------|
| Lock ordering `write_lock → cycle_lock → ...` (F-001 / F-6) | Cross-cutting (utils/write_lock + cases_db + history_db + database) | scheduler + import_writer يَلتزمون |
| All-or-nothing `mark_notified_batch` (F-011 BL) | Repository (cases_db) | scheduler يَعتمد |
| Threshold cache shared (M-01) | Repository + Domain (cases_db ↔ logic) | scheduler indirect via logic.run_check_cycle |
| Reset chain ordering (atomic_reset_notified → reset_dead_letter) | Repository + BL | scheduler publishes MIDNIGHT_RESET، main thread executes (F-12) |
| MIDNIGHT_RESET_REQUESTED main-thread (F-12) | Cross-cutting + main thread executor | scheduler publishes |
| Persist-first change_log (error.md #23) | Engine + Communication (rpc_app writes) | scheduler emits R5-4 heartbeat |
| R5-4 heartbeat scheduler→rpc_app | Cross-layer (Service + Communication) | shared ownership |
| R3-5 backup write_lock prohibition | scheduler + DB | scheduler tripwire |
| F-014 reconciliation phase | scheduler + file_manager + cases_db | cross-service coordination |
| Patch 1 #20 atomic purge | scheduler + cases_db + file_manager | cross-service coordination |
| F-017 generation guard | column_meta_db + import_validator + import_writer | cross-cutting |
| F-018 tombstone race | cases_db + import_writer | cross-layer |
| F-021 batched updates | case_service + cases_db | cross-layer |
| F-022 real version read | case_service + cases_db | cross-layer |
| CLI-14 / CAS-01 compensating delete | case_service + file_manager | cross-service |
| F-011 staging heartbeat | upload_staging + cleanup_orphans | cross-cutting tripwire (mitigation NOT invariant) |
| Cycle protection breaker | scheduler + circuit_breaker (Reliability primitive) + BL (logic) | cross-layer |
| Caller publishes IMPORT_COMPLETED | import_writer + caller | cross-layer (KNOWN LIMITATION) |
| F-006 per-row scope resolution | notifier + column_meta_db | cross-layer |
| Tray balloon dispatch | scheduler + tray (UI) | cross-layer (boundary violation) |
| Heartbeat-protected staging marker (F-011) | upload_staging | shared with Communication (api_client integration) |
| Circuit breaker state machine | circuit_breaker (Reliability primitive) | scheduler is consumer، NOT owner |
| Backup atomicity (F-38) | import_writer | shared with Configuration (paths) |
| TLS / Pairing / Discovery | Communication + Security | Services & Jobs لا تَملكها |

**القاعدة في `future/`**: كل ضمان مُتَّقاسَم يَجِب أن يَكون مَملوكاً لطبقة واحدة و معبَّراً عنه كـ contract صريح، أو مَحفوظاً بترتيب وحيد عبر الطبقات.

> **قاعدة الـ single-owner لـ cross-layer invariants** (إلزامية في `future/`):
> أي invariant مُتَّقاسَم بين طبقتين أو أكثر يَجِب أن يَكون له **مالك واحد محسوم** في `future/`، وليس مُوَزَّعاً كما هو الآن في current. الـ "shared ownership" المَوصوفة أعلاه هي حالة **current** التي تَحتاج حسماً، **ليست design pattern مَطلوب نَقله**.
>
> الطبقات الأخرى تَلتزم بالـ contract، لكن **التنفيذ الفعلي** للـ invariant يَجِب أن يَعيش في طبقة واحدة. الجدول أعلاه يَكشف الفوضى الحالية، لا يُبَرِّرها.

---

## §0.5. ملاحظة على نطاق الطبقة (Scope Clarification)

**الطبقة الحالية تَجمع عدة أنواع من services تحت سقف واحد**:

| النوع | الملفات | المسؤولية |
|-------|---------|------------|
| **Job orchestration** | scheduler.py | scheduling + cron + circuit breaker integration |
| **Background jobs** | scheduler jobs (backup، cleanup، purge، disk_check، history، optimize، heartbeat) | maintenance scheduled work |
| **Application services** | case_service.py، import pipeline (3 stages)، exporters | multi-step orchestration above Repository |
| **File services** | file_manager.py، upload_staging.py | per-case folders + atomic ops + staging |
| **Notification dispatch** | notifier.py | modal QDialog + tray balloon (via scheduler) |
| **Reliability primitive (touched)** | circuit_breaker.py | NOT owned — Reliability/Cross-cutting |

**التقسيم النهائي غير مَحسوم**:
- قد تَنفصل **Background Jobs** كطبقة مُسْتَقِلَّة (jobs runner / worker layer).
- قد تَنفصل **Application Services** (case_service، import، export) عن **File Services** (file_manager، upload_staging).
- قد تَنتقل **notifier** كاملة إلى UI أو notification dispatcher.
- قد تَنتقل **scheduler R5-4 heartbeat** إلى Communication.
- قد يَنتقل **circuit_breaker** إلى Reliability layer مُسْتَقِلَّة.

> هذا التقسيم مَفتوح للحسم في `future/`. التحليل هنا يُعامل كل هذه الملفات كـ "طبقة Services & Jobs" **لأغراض التَوصيف فقط**، وليس كقرار مَلكية نهائي.

---

## §1. ما لا يجوز أن يَضيع (Invariants & Guarantees)

> **ملاحظة قراءة §1**: الـ items أدناه = **سلوكيات وضمانات مَطلوبة**، وليست **تنفيذات مُلْزِمة**. حين تَجد مرجعاً تنفيذياً (مثل "single BEGIN IMMEDIATE"، "AND deleted_at IS NULL"، "scope + sha1 hash"، "tmp + os.replace"، "60s mtime bump")، اقرأه كـ:
> - **الضمان السلوكي** = ما يَجب الحفاظ عليه (atomic import، tombstone race protection، stable UID، atomic file write، heartbeat-protected mitigation).
> - **الشكل التنفيذي بين قوسين** = الحالة الحالية (current implementation history)، **مَفتوحة للحسم في `future/`**.
>
> راجع §2 لجدول مُقابِل صريح بين الضمان والتنفيذ. كل ما في §1 يَتبع نفس القاعدة، حتى لو لم يُذكر "الضمان المَطلوب" حرفياً.

### 1.1 Job Orchestration

- **9-job topology** (check_cycle، health_check، auto_backup، staging_cleanup، change_log_heartbeat، db_optimize، history_cleanup، purge_deletions، disk_usage_check) + cron midnight_reset + one-shot NOTIFY_STARTUP.
- **F-31 lock snapshot pattern**: snapshot lock locally per cycle. concurrent stop()/init() rebinding آمن.
- **F-31b refuse re-init while running**.
- **CLI-18 replace lock on init**.
- **H-3 atomic snapshot_and_try_reset** (breaker).
- **Batch 10 AuthenticationError bypass breaker**.
- **Reschedule budget + decay** (5 + 1/hour + backward time clamp).
- **NOTIFY_STARTUP per-day dedup** (latches date NOW قبل firing).
- **CLI-15 explicit localzone** (midnight cron).
- **Suspend detection + DATE catch-up** (gap > 7260s، NOT inline).
- **Sentry forwarding** (APScheduler local except → capture_exception).
- **daemon=True + max_instances=1 + non-blocking lock**.
- **Misfire grace alignment** (F-002 + F-019 minimum 300s).

### 1.2 Backup Discipline (scheduler)

- **R3-5 backup write_lock prohibition** (WAL Connection.backup() لا يَتَطَلَّب write_lock).
- **F-015 120s timeout** (slow share).
- **F-003 explicit close** (file handle released).
- **Issue 012 UTC backup filenames** (DST fall-back safe).
- **R4-14 secondary backup** (configurable + cascading retention).
- **R7-2 backup_retention_count** (configurable).

### 1.3 Maintenance Safety

- **Patch 1 #20 + Batch 07 / Snake.md 6.14 atomic purge** (write_lock holds across DB + folder delete).
- **F-014 reconciliation** (post-purge audit AUDIT_LOG_FAILURE).
- **error.md #28 disk thresholds** (20% WARN / 5% CRITICAL + state machine).
- **R5-4 change_log heartbeat** (5-min interval).
- **F-004 history cleanup background** (NOT main thread).

### 1.4 Circuit Breaker (Reliability primitive، NOT owned)

- **3-state machine** (CLOSED ↔ OPEN ↔ HALF_OPEN).
- **5-failure threshold + 300s cooldown** (defaults).
- **CB-01 invariant**: `count >= max ⇔ opened_at is not None`.
- **Dual-clock** (Batch 07 / Snake.md 6.18): wall + monotonic.
- **NTP backward step clamp** (analysis/004).
- **H-3 atomic snapshot_and_try_reset**.
- **Callbacks outside lock**.
- **F-31b distinct reset()** from record_success.

### 1.5 Notification Dispatch

- **Singleton sentinel** (F-001 + CLI-13 + NTF-02).
- **Main-thread QDialog** (G-7).
- **Per-PC opt-out** (R3-6).
- **Per-row scope resolution** (F-006).
- **F-008 column meta fallback**.
- **F-007 destroyed-widget guard**.
- **F-033 setWindowFlags re-entrancy**.
- **LO-7 view_details guard**.
- **BaseWindow inheritance forbidden** (tripwire documented).
- **Action logging قبل close** (history_db.log).

### 1.6 Case Service (Multi-step Save)

- **DB-row authoritative** (file failure لا يُلْغي work).
- **F-22 real version read**.
- **F-21 batched file column writes**.
- **CR-3 file-spec chain version threading**.
- **CLI-07 auto-clear deadline** (لو exp_date_is_na=True).
- **CLI-14 / CAS-01 compensating delete** (orphan files removed + surface failures).
- **History/event best-effort** (save لا يَفشل لو history/event fails).
- **F-008 column meta fallback**.

### 1.7 Import Pipeline (3 stages)

#### Stage 1 (excel_importer):
- **CLI-10 xlsx-bomb defense** (lightweight row-count probe BEFORE pd.read_excel).
- **500 MB memory budget**.
- **F-37 formula scrubbing** (unevaluated formulas → None).
- **F-09 / CLI-09 file handle release** (open with 'rb' context).
- **Numpy → Python primitives** (.item()).
- **ZERO project imports** (pandas + openpyxl only — role model).

#### Stage 2 (import_validator):
- **3-stage pipeline** (fetch → process → aggregate).
- **F-005 scope-aware** (target workspace).
- **F-017 atomic snapshot** (mapping + generation under ONE lock).
- **F-21 _row_num pre-stamp**.
- **F-30 origin namespace** ('existing' vs 'incoming').
- **G-4 tuple shape consistency**.
- **CLI-21 placeholder surface** (TBD، pending، N/A).
- **No DB writes** (pure validation — role model).

#### Stage 3 (import_writer):
- **CR-01 single transaction** (entire import atomic — BEGIN IMMEDIATE wraps ALL batches).
- **F-38 two-layer backup** (primary + %TEMP%).
- **F-017 / IMP-02 generation guard** (verify between validator + writer).
- **F-018 tombstone race** (AND deleted_at IS NULL).
- **F-013 frozen column order**.
- **F-005 scope-aware writes**.
- **F-15 control char rejection** (NULL bytes).
- **F-20 fixable items guard**.
- **ME-4 re-SELECT after INSERT OR IGNORE**.
- **H-6 / IW-01 deferred column_meta** (apply AFTER commit، even على zero-row).
- **Cancel = ROLLBACK**.
- **FTS5 trigger retry once**.

### 1.8 Excel Export

- **EXP-01 sort by display_order**.
- **F-015 column meta source** (column_meta_db، NOT hardcoded).
- **CLI-11 vectorized column widths**.
- **Atomic write** (tmp + os.replace + retry).
- **Batch 08 / Snake.md 7.24 + ASC-01 + F-014 formula injection defense** (invisible-prefix normalization + leading whitespace strip + escape).
- **Round-trip safe** (column headers match excel_importer).

### 1.9 iCal Export

- **RFC 5545 byte-fold** (Batch 08 / Snake.md 7.7 — UTF-8 boundary).
- **CLI-20 pathological fold fallback** (errors='replace').
- **ICAL-01 stable UID** (scope + content hash).
- **CLI-08 local-today comparison**.
- **Atomic write** (Batch 08 / Snake.md 7.6 — 3-attempt retry).
- **Pre-M6 fallback** (rows lacking created_at).
- **No PII beyond trademark + country** (privacy by design).
- **VALARM trigger -P1D**.

### 1.10 File Management

- **FM-01 folder cache + lock**.
- **FB-002 cache invalidation على delete**.
- **Issue 011 case-insensitive cache key**.
- **Issue 016 SMB retry** (3-attempt × 0.2/0.4/0.8s).
- **CLI-12 / BUG-07 / FM-02 atomic copy** (tmp + replace + retry).
- **BUG-08 path containment** (directory boundary، not startswith).
- **Batch 08 / Snake.md 7.1+7.2 filename sanitization**.
- **Batch 08 / Snake.md 7.21 bounded probe** (foo_1..foo_5 then uuid).
- **F-14 file count limit** (50 per case).
- **F-028 5-min age guard** (cleanup_orphaned_folders).
- **Batch 08 / Snake.md 7.22 ctime preference**.
- **Batch 08 / Snake.md 7.11 verify folder gone**.
- **case_id never reused assumption** (AUTOINCREMENT).
- **No DB writes** (role model).

### 1.11 Upload Staging (shared with Communication)

- **Phase 4 atomic quarantine** (.inprogress_<uuid> → write marker → rename).
- **F-011 heartbeat-protected lock marker** (60s mtime bump — MITIGATION، tripwire).
- **F-009 wall-clock + grace + flag detection**.
- **UPLD-02 SMB transient retry + pending orphans + age-gate**.
- **F-010 bounded recovery probe** (1s).
- **2026-04-23 stat-based existence**.
- **Two-phase probe + classified exceptions**.
- **Batch 08 / Snake.md 7.3+7.4 sanitization + path containment**.
- **F-013 _run_with_timeout** (cleanup_staged 5s).
- **Async cleanup pool**.
- **winerror-first classification + text fallback**.

### 1.12 Cross-cutting Patterns (reusable across services)

- **Atomic write pattern** (tmp + os.replace + retry) — reused across 5 services.
- **SMB retry pattern** (3-attempt × exponential backoff) — reused across 3 services.
- **Bounded probe** (sequential then uuid) — file_manager.
- **State machine** (disk usage، breaker، notifier sentinel، listener reschedule).
- **Generation guard pattern** (validator/writer + folder cache + entropy cache).

---

## §2. ما يجب الحفاظ عليه كسلوك لا كتنفيذ

> فرّق بين الضمان المطلوب وطريقة التنفيذ الحالية.

| الضمان المَطلوب (يَنتقل) | الشكل التنفيذي الحالي (لا يُلْزَم) |
|---------------------------|-----------------------------------|
| Atomic import (all-or-nothing) | single BEGIN IMMEDIATE في import_writer (CR-01) |
| Backup قبل atomic import | F-38 two-layer fallback (BACKUPS_DIR + %TEMP%) |
| Generation-guarded write | F-017 cache_generation counter integer |
| Tombstone race protection | AND deleted_at IS NULL في SQL |
| Atomic file staging | Phase 4 quarantine pattern |
| Heartbeat-protected staging (mitigation) | 60s mtime bump thread (F-011 tripwire) |
| Orphan cleanup with race guard | F-028 5-min age guard + ctime preference |
| Atomic file copy | tmp + os.replace + retry (CLI-12 / BUG-07 / FM-02) |
| SMB transient retry | 3-attempt × 0.2/0.4/0.8s (Issue 016) |
| Filename sanitization | path_safety.sanitize_user_filename + assert_inside |
| Modal singleton notification | F-001 sentinel + threading.Lock |
| Main-thread QDialog | G-7 QThread check + RuntimeError |
| Cross-workspace column resolution | F-006 per-row dynamic + F-008 fallback |
| Per-PC notification opt-out | R3-6 local_settings flag |
| Compensating delete على save failure | CLI-14 / CAS-01 file_manager.delete + warnings list |
| Real version read على insert | F-22 read from inserted row |
| Batched file column writes | F-21 single update_case |
| File-spec chain version threading | CR-3 thread version forward |
| Auto-clear deadline على is_na | CLI-07 column_meta_db.get_column_for_role_safe |
| Circuit breaker state machine | 3-state + 5/300s defaults |
| Dual-clock circuit breaker | wall + monotonic time tracking |
| NTP backward step clamp | max(0, ...) |
| Auth error bypass breaker | Batch 10 explicit catch |
| Suspend detection | monotonic gap > 2× interval + 60s |
| Catch-up via DATE job (NOT inline) | scheduler.add_job 'date' |
| RFC 5545 byte-fold | UTF-8 byte length + boundary walk-back |
| Stable iCal UID | scope + content hash (sha1) |
| Local-today comparison | CLI-08 date.today() (NOT UTC) |
| Formula injection defense | invisible-prefix normalization + escape with `'` |
| Display order preservation | EXP-01 sort by column_meta_db |
| Memory budget + xlsx-bomb defense | CLI-10 lightweight probe + 500 MB |
| Formula scrubbing | F-37 detect `=` prefix + None |
| File handle release | F-09 'rb' context manager |
| Backup WAL contract | R3-5 لا write_lock |
| 120s backup timeout | F-015 |
| UTC backup filenames | Issue 012 utc_filename_stamp |
| Per-day NOTIFY_STARTUP dedup | Batch 07 / Snake.md 6.10 settings_db latch |
| Atomic quarantine purge | Patch 1 #20 + Batch 07 / Snake.md 6.14 (write_lock + DB + folder) |
| F-014 reconciliation | post-purge cleanup_orphaned_folders + audit |
| Disk threshold state machine | error.md #28 20%/5% + state tracking |
| Change-log heartbeat | R5-4 5-min interval |
| F-31 lock snapshot pattern | snapshot lock locally before acquire |

> **مثال**: لا تَقُل "يَجِب نقل APScheduler". قُل: "يَجِب الحفاظ على scheduling + circuit-breaker-protected cycles + suspend detection + atomic purge، أما شكل الـ scheduler library فيُحَسَّم لاحقاً."

---

## §3. Anti-patterns التي لا يَجِب نقلها

> هذه ليست قرارات للـ `future/` — لكنها **مرشحة للحسم**. الشكل التنفيذي مفتوح.
>
> **مهم**: العَناصر أدناه (وخاصة 3.1، 3.2، 3.3) هي **boundary violations** — أي أنها كَسر للـ layered design المُعْلَن في `00_INITIAL_LAYER_MAP.md`. هي حالة current تاريخية، **ليست design مَقبول مُسْتَقبلاً**. الـ `future/` يَجِب أن يَفُكّ هذه الـ couplings (مع الحفاظ على الضمان السلوكي عبر آلية بديلة)، وليس أن يَنقلها كما هي.

### 3.1 Service ← UI direct calls (boundary violation)
- scheduler imports `tray.show_balloon`.
- notifier creates QDialog directly.
- **هذا كسر حدود واضح** (Service يَملك UI components / يَستدعي UI APIs).
- **مرشح للحسم في `future/`**: events vs direct call أو UI subscriber pattern. الشكل التنفيذي مَفتوح، لكن الكسر نفسه **يَجِب أن يُفَكّ**.

### 3.2 Service ← Communication coupling (R5-4 heartbeat) (boundary violation)
- scheduler imports `rpc_app.record_change`.
- **هذا كسر حدود واضح** (Service يَستهلك Communication transport).
- **مرشح للحسم**: concern allocation. الشكل التنفيذي مَفتوح، لكن الكسر نفسه **يَجِب أن يُفَكّ**.

### 3.3 4 Monolithic services files (~5,400 lines)
- scheduler.py (1,405)、import_writer.py (1,214)、import_validator.py (853)、+ upload_staging.py (2,095 shared).
- **مرشح للحسم**: فَصل المسؤوليات.

### 3.4 Module-level globals
- scheduler ~20، upload_staging ~10、file_manager 2، notifier 4.
- **مرشح للحسم**: scoped state، DI، context managers.

### 3.5 No "service" abstraction
- 9 services + shared upload_staging + touched circuit_breaker.
- لا common interface / lifecycle.
- **مرشح للحسم**: explicit service contract.

### 3.6 import_writer Engine direct
- `database.get_connection()` bypasses Repository.
- **مرشح للحسم**: transaction manager mechanism مَفتوح.

### 3.7 case_service multi-Repository coupling
- imports cases_db + history_db + column_meta_db + file_manager + upload_staging + event_bus.
- **مرشح للحسم**: DI / abstraction.

### 3.8 import_writer ← cases_db._ALLOWED_CASE_FIELDS (private)
- leaky abstraction.
- **مرشح للحسم**: validation API.

### 3.9 6 ad-hoc retry/backoff implementations
- across scheduler، file_manager، upload_staging، excel_exporter، ical_exporter، import_writer.
- **مرشح للحسم**: unified retry primitive.

### 3.10 ~15 locks across Services
- cross-file lock-ordering analysis required.
- **مرشح للحسم**: explicit lock hierarchy + tools.

### 3.11 Hidden cross-layer contracts
- F-12، R3-5، R5-4، F-014، F-017، F-018، F-021، F-022، F-011، IW-01.
- documented في comments.
- **مرشح للحسم**: explicit Protocol / abstract base / typed contract.

### 3.12 Hardcoded thresholds (15+)
- documented في 19.
- **مرشح للحسم**: configuration injection.

### 3.13 No multi-server coordination
- single PID lock = single-process design.
- **مرشح للحسم**: distributed coordination (لو HA يُطلب).

### 3.14 Heartbeat-as-mitigation tripwire (F-011)
- KNOWN LIMITATION.
- **مرشح للحسم**: heartbeat invariant or replace mechanism.

### 3.15 9-job topology hardcoded
- adding job = code change.
- **مرشح للحسم**: declarative.

### 3.16 APScheduler coupling
- لو library يَتَغَيَّر → wholesale rewrite.
- **مرشح للحسم**: scheduling abstraction.

### 3.17 Caller publishes IMPORT_COMPLETED
- KNOWN LIMITATION.
- **مرشح للحسم**: publish responsibility.

### 3.18 F-22 sole producer (cross-cutting)
- code review only.
- **مرشح للحسم**: runtime guard.

### 3.19 R3-5 backup write_lock prohibition
- comment-only.
- **مرشح للحسم**: enforcement.

### 3.20 Initial proxy install timing assumption
- KNOWN LIMITATION (excel_exporter).
- **مرشح للحسم**: dependency safety.

### 3.21 Direct PyQt6 dependency في notifier
- **مرشح للحسم**: framework-agnostic dispatch.

### 3.22 Cross-platform support gap
- Windows-specific (file_manager SMB، server_setup via Communication).
- **مرشح للحسم**: portable abstractions.

---

## §4. Trade-offs المَحسومة في current

### 4.1 DB-row authoritative (case_service)
- **القرار**: file copy failures لا تُلْغي DB row. file_warnings reported.
- **السبب**: user لا يَفقد work. partial success > total fail.
- **Trade-off**: warnings قد تُتْجاهَل من user.
- **الحفاظ**: المَنطق يَنتقل.

### 4.2 Single transaction import (CR-01)
- **القرار**: entire import atomic. per-batch transaction = anti-pattern.
- **السبب**: simpler reasoning، predictable rollback.
- **Trade-off**: large imports hold transaction longer.
- **الحفاظ**: atomicity invariant ينتقل.

### 4.3 30-day soft-delete retention
- **القرار**: hard-delete past 30 days.
- **السبب**: user undo window + storage bound.
- **Trade-off**: شعور بالنهائية لكن غير دائم.
- **الحفاظ**: bound concept ينتقل. duration مَفتوحة.

### 4.4 5-min change_log heartbeat
- documented في Communication preservation summary.

### 4.5 NOTIFY_STARTUP per-day (NOT per-restart)
- **القرار**: latch per calendar day.
- **السبب**: restart-storm prevention.
- **Trade-off**: user قد يَفقد startup notification عند restart بعد notification.
- **الحفاظ**: dedup pattern ينتقل.

### 4.6 Suspend detection 7260s threshold
- **القرار**: 2× 60min interval + 60s.
- **السبب**: laptop wake / VM resume detection.
- **Trade-off**: 2-hour gap detection latency.
- **الحفاظ**: detection concept ينتقل. threshold مَفتوح.

### 4.7 Heartbeat-as-mitigation (F-011)
- **القرار**: KNOWN LIMITATION + tripwire.
- **السبب**: race-mitigation worth it. invariant غير enforceable.
- **الحفاظ**: tripwire ينتقل. شكل (heartbeat vs lock service vs reference-counted) مَفتوح.

### 4.8 5-min orphan age guard (file_manager)
- **القرار**: skip folders < 5 min old.
- **السبب**: avoid race مع concurrent insert.
- **Trade-off**: stuck orphans wait 5 min.
- **الحفاظ**: race-guard concept ينتقل.

### 4.9 50 files / 50 MB / 100 MB limits (file_manager)
- **القرار**: per-case bounds.
- **السبب**: storage discipline.
- **Trade-off**: heavy users limited.
- **الحفاظ**: limits concept ينتقل. values مَفتوحة.

### 4.10 -P1D VALARM trigger (ical_exporter)
- **القرار**: 24h reminder.
- **السبب**: standard reminder window.
- **Trade-off**: not user-configurable.
- **الحفاظ**: VALARM concept ينتقل. duration مَفتوحة.

### 4.11 Privacy: ical_exporter no PII beyond trademark + country
- **القرار**: design choice.
- **الحفاظ**: privacy boundary ينتقل.

### 4.12 Cancel = ROLLBACK (import_writer)
- **القرار**: cancelled import returns (0,0,0,0).
- **السبب**: predictable cancel semantics.
- **Trade-off**: user loses progress.
- **الحفاظ**: cancel-as-rollback ينتقل.

### 4.13 schedule-driven cycle (NOT event-driven)
- **القرار**: APScheduler interval.
- **السبب**: simpler than event-driven.
- **Trade-off**: mid-day case insertion → wait until next cycle.
- **الحفاظ**: المَنطق ينتقل. مرشح للـ revisit لو HA setup يُطلب.

### 4.14 BaseWindow inheritance forbidden (notifier)
- **القرار**: tripwire documented.
- **السبب**: multi-notification flow protection.
- **الحفاظ**: tripwire ينتقل.

### 4.15 KNOWN: caller publishes IMPORT_COMPLETED
- **القرار**: writer doesn't publish (no event loop in QThread).
- **Trade-off**: cross-layer hidden contract.
- **الحفاظ**: split responsibility ينتقل بـ shape مَفتوح.

### 4.16 Best-effort history/event على save failures
- **القرار**: case_service catches + logs + continues.
- **السبب**: DB row is authoritative.
- **Trade-off**: audit trail قد يَضيع.
- **الحفاظ**: best-effort pattern ينتقل.

---

## §5. Bugs تاريخية يَجِب تذكرها

> 80+ marker موَثَّق. الأهم — كل bug يَكشف invariant خفي يَجِب الحفاظ عليه:

### 5.1 Atomicity Markers
| Marker | الـ Invariant |
|--------|---------------|
| CR-01 | Single transaction (entire import) |
| F-21 | Batched file column writes (case_service) |
| Patch 1 #20 + Batch 07 / Snake.md 6.14 | Atomic purge (DB + folder under write_lock) |
| Phase 4 | Atomic quarantine staging |
| CLI-12 / BUG-07 / FM-02 | Atomic file copy (tmp + replace + retry) |
| F-009 | Atomic rename + grace + flag |
| F-001 | Notifier sentinel atomic transition |

### 5.2 Race Protection
| Marker | الـ Invariant |
|--------|---------------|
| F-018 | Tombstone race (AND deleted_at IS NULL) |
| F-031 / F-031b / CLI-18 | Lock snapshot + refuse re-init + replace lock |
| F-009 | Staging timeout + grace + flag |
| F-028 | 5-min age guard (cleanup race) |
| CB-01 / H-3 | Breaker invariant + atomic snapshot |
| F-001 / CLI-13 / NTF-02 | Notifier sentinel + rollback + ordering |
| Issue 011 | Case-insensitive cache key |
| FB-002 | Folder cache invalidation |

### 5.3 Failure Recovery
| Marker | الـ Invariant |
|--------|---------------|
| F-38 | Two-layer backup (primary + %TEMP%) |
| CLI-14 / CAS-01 | Compensating delete + surface failures |
| Issue 016 | SMB retry (3 × exponential) |
| FM-02 | Replace retry on transient locks |
| F-37 | Formula scrubbing (lossy but logged) |
| F-014 | Reconciliation post-purge |
| CL-12 | Atomic logo copy preserves existing on failure |
| BUG-07 | Atomic attachment copy preserves existing on failure |

### 5.4 Scope-Awareness
| Marker | الـ Invariant |
|--------|---------------|
| F-005 | Scope-aware import + writes |
| F-006 | Per-row scope resolution (notifier) |
| F-008 | Column meta fallback |

### 5.5 Generation Guards
| Marker | الـ Invariant |
|--------|---------------|
| F-017 / IMP-02 | Atomic snapshot + writer verification |
| FB-002 | Folder cache invalidation |

### 5.6 Time Conventions
| Marker | الـ Invariant |
|--------|---------------|
| Issue 012 | UTC backup filenames (DST-safe) |
| CLI-08 | Local-today comparison (iCal) |
| CLI-15 | Explicit localzone (cron) |
| Batch 07 / Snake.md 6.18 | Dual-clock breaker |
| analysis/004 | Backward time clamp |

### 5.7 Defensive Parsing
| Marker | الـ Invariant |
|--------|---------------|
| F-37 | Formula scrubbing |
| CLI-10 | xlsx-bomb defense |
| F-09 / CLI-09 | File handle release |
| Batch 08 / Snake.md 7.7 | RFC 5545 byte-fold |
| CLI-20 | Pathological fold fallback |

### 5.8 Sanitization
| Marker | الـ Invariant |
|--------|---------------|
| Batch 08 / Snake.md 7.1+7.2 | Filename sanitization |
| Batch 08 / Snake.md 7.3 | Staging filename sanitization |
| Batch 08 / Snake.md 7.4 | Path containment |
| Batch 08 / Snake.md 7.24 + ASC-01 + F-014 | Formula injection defense |
| BUG-08 | Path containment _is_under |

### 5.9 Bounded Resources
| Marker | الـ Invariant |
|--------|---------------|
| F-14 | File count limit (50/case) |
| Batch 08 / Snake.md 7.21 | Bounded probe + uuid |
| 500 MB | Import memory budget |
| 64 MB | (RPC body cap — Communication) |

### 5.10 Defense-in-depth
| Marker | الـ Invariant |
|--------|---------------|
| NTF-02 + CLI-13 | Sentinel rollback |
| F-007 | Destroyed-widget guard |
| F-033 | setWindowFlags re-entrancy |
| LO-7 | view_details guard |
| F-008 | Column meta fallback |

### 5.11 Auth Resilience
| Marker | الـ Invariant |
|--------|---------------|
| Batch 10 | AuthenticationError bypass breaker |

### 5.12 Suspend/Resume
| Marker | الـ Invariant |
|--------|---------------|
| Batch 07 / Snake.md 6.8 | Suspend detection |
| CLI-05 | Catch-up DATE job (NOT inline) |

### 5.13 RFC Compliance
| Marker | الـ Invariant |
|--------|---------------|
| Batch 08 / Snake.md 7.7 | RFC 5545 byte-fold |
| Batch 08 / Snake.md 7.6 | iCal atomic write retry |
| ICAL-01 + Batch 08 / Snake.md 7.8 | Stable UID with content hash |

### 5.14 Backup Discipline
| Marker | الـ Invariant |
|--------|---------------|
| R3-5 | Backup write_lock prohibition |
| F-015 | 120s timeout |
| F-003 | Explicit close |
| Issue 012 | UTC filenames |
| R4-14 | Secondary backup |
| R7-2 | Retention configurable |
| F-38 | Two-layer fallback (importer-side) |

> كل marker = test case للـ `future/`. لو الـ refactor يَكسر marker → الـ refactor مَكسور.

---

## §6. Acid Test للـ `future/`

> أي تصميم في `future/` يَجِب أن يَجتاز هذه الأسئلة. لو فَشِل → التصميم لا يَحفظ السلوك.

### 6.1 Job Orchestration
- [ ] هل 9-job topology مَحفوظ (أو مُسْتَبْدَل بمكافئ موَثَّق)؟
- [ ] هل F-31 lock snapshot pattern مَحفوظ؟
- [ ] هل F-31b refuse re-init مَحفوظ؟
- [ ] هل CLI-18 replace lock on init مَحفوظ؟
- [ ] هل H-3 atomic snapshot_and_try_reset مَحفوظ؟
- [ ] هل Batch 10 AuthenticationError bypass مَحفوظ؟
- [ ] هل Reschedule budget + decay مَحفوظ؟
- [ ] هل NOTIFY_STARTUP per-day dedup مَحفوظ؟
- [ ] هل CLI-15 explicit localzone مَحفوظ؟
- [ ] هل Suspend detection + DATE catch-up (CLI-05) مَحفوظ؟
- [ ] هل Sentry forwarding مَحفوظ؟
- [ ] هل max_instances=1 + non-blocking lock مَحفوظ؟

### 6.2 Backup Discipline
- [ ] هل R3-5 backup write_lock prohibition مَحفوظ؟
- [ ] هل F-015 120s timeout مَحفوظ؟
- [ ] هل F-003 explicit close مَحفوظ؟
- [ ] هل Issue 012 UTC filenames مَحفوظ؟
- [ ] هل R4-14 secondary backup مَحفوظ؟
- [ ] هل F-38 two-layer fallback (importer) مَحفوظ؟
- [ ] هل cleanup_backups retention مَحفوظ؟

### 6.3 Maintenance Safety
- [ ] هل Patch 1 #20 atomic purge مَحفوظ (write_lock + DB + folder)؟
- [ ] هل F-014 reconciliation مَحفوظ (post-purge audit)؟
- [ ] هل error.md #28 disk thresholds مَحفوظ (state machine)؟
- [ ] هل R5-4 heartbeat مَحفوظ؟
- [ ] هل F-004 background history cleanup مَحفوظ؟

### 6.4 Circuit Breaker (Reliability primitive)
- [ ] هل CB-01 invariant مَحفوظ؟
- [ ] هل dual-clock (Batch 07 / Snake.md 6.18) مَحفوظ؟
- [ ] هل NTP backward step clamp مَحفوظ؟
- [ ] هل callbacks outside lock مَحفوظ؟
- [ ] هل F-31b distinct reset() مَحفوظ؟

### 6.5 Notification Dispatch
- [ ] هل F-001 sentinel singleton مَحفوظ؟
- [ ] هل NTF-02 finished.connect ordering مَحفوظ؟
- [ ] هل CLI-13 sentinel rollback مَحفوظ؟
- [ ] هل G-7 main-thread QDialog مَحفوظ؟
- [ ] هل R3-6 per-PC opt-out مَحفوظ؟
- [ ] هل F-006 per-row scope resolution مَحفوظ؟
- [ ] هل F-007 destroyed-widget guard مَحفوظ؟
- [ ] هل F-033 setWindowFlags re-entrancy مَحفوظ؟
- [ ] هل LO-7 view_details guard مَحفوظ؟
- [ ] هل BaseWindow inheritance forbidden tripwire مَحفوظ؟

### 6.6 Case Service
- [ ] هل DB-row authoritative model مَحفوظ؟
- [ ] هل F-22 real version read مَحفوظ؟
- [ ] هل F-21 batched updates مَحفوظ؟
- [ ] هل CR-3 chain version threading مَحفوظ؟
- [ ] هل CLI-07 auto-clear deadline مَحفوظ؟
- [ ] هل CLI-14 / CAS-01 compensating delete + surface failures مَحفوظ؟
- [ ] هل F-008 column meta fallback مَحفوظ؟
- [ ] هل History/event best-effort مَحفوظ؟

### 6.7 Import Pipeline
- [ ] هل CR-01 single transaction مَحفوظ (atomicity invariant)؟
- [ ] هل F-005 scope-aware writes مَحفوظ؟
- [ ] هل F-013 frozen column order مَحفوظ؟
- [ ] هل F-015 control char rejection مَحفوظ؟
- [ ] هل F-017 / IMP-02 generation guard مَحفوظ؟
- [ ] هل F-018 tombstone race protection مَحفوظ؟
- [ ] هل F-020 fixable items guard مَحفوظ؟
- [ ] هل ME-4 re-SELECT pattern مَحفوظ؟
- [ ] هل H-6 / IW-01 deferred meta على zero-row مَحفوظ؟
- [ ] هل Cancel = ROLLBACK مَحفوظ؟
- [ ] هل F-37 formula scrubbing مَحفوظ؟
- [ ] هل CLI-10 xlsx-bomb defense مَحفوظ؟
- [ ] هل F-09 / CLI-09 file handle release مَحفوظ؟
- [ ] هل F-21 _row_num pre-stamp مَحفوظ؟
- [ ] هل F-30 origin namespace مَحفوظ؟
- [ ] هل CLI-21 placeholder surface مَحفوظ؟
- [ ] هل caller publishes IMPORT_COMPLETED contract مَحفوظ (cross-layer)؟

### 6.8 Excel + iCal Export
- [ ] هل Atomic write (tmp + replace + retry) مَحفوظ؟
- [ ] هل Formula injection defense (Batch 08 / Snake.md 7.24 + ASC-01 + F-014) مَحفوظ؟
- [ ] هل EXP-01 sort by display_order مَحفوظ؟
- [ ] هل F-015 column meta source مَحفوظ؟
- [ ] هل CLI-11 vectorized widths مَحفوظ؟
- [ ] هل Round-trip safe with importer مَحفوظ؟
- [ ] هل Batch 08 / Snake.md 7.7 RFC 5545 byte-fold مَحفوظ؟
- [ ] هل CLI-20 pathological fold fallback مَحفوظ؟
- [ ] هل ICAL-01 stable UID مَحفوظ؟
- [ ] هل CLI-08 local-today comparison مَحفوظ؟
- [ ] هل Pre-M6 fallback مَحفوظ؟
- [ ] هل Privacy boundary (no PII beyond trademark + country) مَحفوظ؟

### 6.9 File Management
- [ ] هل FM-01 folder cache + lock مَحفوظ؟
- [ ] هل FB-002 cache invalidation مَحفوظ؟
- [ ] هل Issue 011 case-insensitive cache key مَحفوظ؟
- [ ] هل Issue 016 SMB retry pattern مَحفوظ؟
- [ ] هل CLI-12 / BUG-07 / FM-02 atomic copy مَحفوظ؟
- [ ] هل BUG-08 path containment مَحفوظ؟
- [ ] هل Batch 08 / Snake.md 7.1+7.2 sanitization مَحفوظ؟
- [ ] هل Batch 08 / Snake.md 7.21 bounded probe مَحفوظ؟
- [ ] هل F-14 file count limit مَحفوظ؟
- [ ] هل F-028 5-min age guard مَحفوظ؟
- [ ] هل Batch 08 / Snake.md 7.22 ctime preference مَحفوظ؟
- [ ] هل Batch 08 / Snake.md 7.11 verify folder gone مَحفوظ؟
- [ ] هل case_id never reused assumption مَحفوظ؟

### 6.10 Upload Staging (shared)
- [ ] هل Phase 4 atomic quarantine مَحفوظ؟
- [ ] هل F-011 heartbeat-protected marker (or replacement mechanism) مَحفوظ؟
- [ ] هل F-009 wall-clock + grace + flag detection مَحفوظ؟
- [ ] هل UPLD-02 SMB retry + pending orphans + age-gate مَحفوظ؟
- [ ] هل F-010 bounded recovery probe مَحفوظ؟
- [ ] هل Stat-based existence مَحفوظ؟
- [ ] هل Two-phase probe + classified exceptions مَحفوظ؟
- [ ] هل filename sanitization (Batch 08 / Snake.md 7.3+7.4) مَحفوظ؟
- [ ] هل F-013 _run_with_timeout مَحفوظ؟
- [ ] هل Async cleanup pool مَحفوظ؟
- [ ] هل winerror-first classification مَحفوظ؟

### 6.11 Cross-cutting Patterns
- [ ] هل Atomic write pattern (tmp + replace + retry) مَحفوظ across services؟
- [ ] هل SMB retry pattern مَحفوظ across services؟
- [ ] هل State machine pattern مَحفوظ (disk، breaker، notifier sentinel، listener)؟

### 6.12 Boundary respect (Ownership Note §0)
- [ ] هل scheduler ↔ tray UI direct call resolved (events vs direct)?
- [ ] هل scheduler ↔ rpc_app heartbeat ownership clarified?
- [ ] هل notifier ↔ PyQt6 coupling resolved?
- [ ] هل import_writer ↔ database Engine direct resolved?
- [ ] هل KNOWN LIMITATIONs explicitly documented (heartbeat-as-mitigation, F-37b، AUDIT_LOG_FAILURE dedup، caller publishes IMPORT_COMPLETED)?
- [ ] هل cross-layer contracts (F-12، R3-5، R5-4، F-014، F-017، F-018، F-021، F-022، F-011، IW-01) made explicit?

---

## §7. Closure Note

### 7.1 ما تَم توثيقه بثقة عالية

**Job orchestration**:
- 9-job topology + circuit breaker integration (02، 03).
- F-31 lock snapshot، Batch 10 auth bypass، suspend detection، CLI-15 localzone (02).

**Notifications**:
- Modal singleton + sentinel pattern + main-thread invariant (04).

**Case service**:
- Multi-step Save + version threading + compensating delete (05).

**Import pipeline (3 stages)**:
- excel_importer (06): xlsx-bomb defense + formula scrubbing.
- import_validator (07): atomic snapshot + scope-aware + origin namespace.
- import_writer (08): single transaction + 2-layer backup + generation guard + tombstone.

**Exports**:
- excel_exporter (09): atomic write + formula injection defense + display order.
- ical_exporter (10): RFC 5545 byte-fold + stable UID + local-today.

**File services**:
- file_manager (11): per-case folders + SMB retry + atomic copy.
- upload_staging (12, shared): atomic quarantine + heartbeat-as-mitigation.

**Cross-cutting**:
- Consumers (13).
- Boundary violations (14).
- Invariants & cross-layer contracts (15).

**Quality**:
- 30 active issues + 11 structural (16).
- 80+ historical fixes (17).
- 110+ strengths (18).
- 50+ weaknesses (19).

### 7.2 الـ Gaps المُتَبَقِّية

- **F-37b cached formula values silently accepted**: KNOWN LIMITATION + deferred fix.
- **F-011 heartbeat-as-mitigation**: NOT correctness invariant — tripwire-protected.
- **AUDIT_LOG_FAILURE no dedup**: KNOWN LIMITATION.
- **Caller publishes IMPORT_COMPLETED**: cross-layer hidden contract.
- **Atomic snapshot fallback availability** (validator): TRIPWIRE.
- **date_fields excluded from atomic snapshot**: TRIPWIRE.
- **Non-English Windows credential detection**: TRIPWIRE (text-matching English-only).
- **Programming errors absorbed in QThread** (upload_staging): KNOWN LIMITATION.
- **case_id never reused assumption**: future schema risk.
- **TOCTOU symlink check** (file_manager): accepted.
- **Multi-server HA NOT supported**.
- **Schedule-driven cycle (NO event-driven)**.
- **No event sourcing**.
- **Initial proxy install timing assumption** (excel_exporter).
- **F-22 sole producer** (cross-cutting): code review only.
- **R3-5 backup write_lock prohibition**: comment-only.
- **R5-4 heartbeat scheduler→rpc_app**: cross-layer hidden contract.
- **No automated full failure-injection tests**: full coverage gap.
- **No metrics on services health**: no p95/p99، no error rate buckets.
- **15+ hardcoded thresholds**: most configurable، some not.

### 7.3 ترتيب القراءة لكاتب `future/`

1. **20** (هذا الملف) — Filter القرار + Acid Test.
2. **19** — Weaknesses (ما يَجِب تَحسينه).
3. **18** — Strengths (ما يَجِب الحفاظ عليه).
4. **14** — Boundary Violations (ما يَجِب فَكّه).
5. **15** — Invariants & Cross-Layer Contracts.
6. **16** — Active Issues (tripwires + KNOWN LIMITATIONs).
7. **17** — Fixed Issues (historical invariants).
8. **02** — Scheduler & Jobs (the heart).
9. **08** — Import Writer (atomic transaction).
10. **07** — Import Validator (atomic snapshot).
11. **06** — Excel Importer (defensive parsing).
12. **05** — Case Service (multi-step Save).
13. **12** — Upload Staging (shared، file transfer).
14. **11** — File Manager.
15. **04** — Notifier.
16. **09**、**10** — Exporters.
17. **03** — Circuit Breaker (touched-by، not owned).
18. **13** — Consumers (refactor blast radius).
19. **01** — Overview (للسياق الكلي).

### 7.4 ما لا يَجوز اعتباره قرار `future/`

> الشكل التنفيذي **مَفتوح للنقاش**. كاتب `future/` يُقَرِّر:

- شَكل الـ scheduler library (APScheduler vs other vs custom).
- شَكل الـ job topology (single class vs registry vs declarative config).
- شَكل الـ circuit breaker integration (per-cycle vs per-resource vs per-tenant).
- شَكل الـ notification dispatch (modal QDialog vs toast vs system notification).
- شَكل الـ import pipeline (3-stage vs streaming vs reactive).
- شَكل الـ atomicity (single transaction vs saga vs CRDT).
- شَكل الـ backup (file copy vs WAL vs cloud snapshot).
- شَكل الـ generation guard (counter vs hash vs version).
- شَكل الـ progress reporting.
- شَكل الـ export dispatch (sync vs async vs streaming).
- شَكل الـ Excel reader/writer (pandas vs openpyxl direct vs streaming).
- شَكل الـ calendar export (iCal vs CalDAV vs Google API).
- شَكل الـ UID stability mechanism.
- شَكل الـ file storage (per-case folder vs object storage).
- شَكل الـ atomic file guarantee (tmp+replace vs transaction-like).
- شَكل الـ SMB retry mechanism.
- شَكل الـ staging mechanism (SMB share vs HTTP upload vs cloud).
- شَكل الـ heartbeat (file mtime vs DB row vs lock service).
- شَكل الـ cleanup policy.
- شَكل الـ classification (programmatic codes vs heuristics).
- شَكل الـ FileSpec dataclass (typed channel vs generic).
- شَكل الـ orchestration (façade vs saga vs orchestrator service).
- شَكل الـ partial failure handling.
- هل services يَكونون standalone microservices أم modules؟
- هل HA setup يَدْعَم multiple schedulers؟
- هل event-driven cycle يُسْتَخدَم؟
- هل multi-tenancy على single server يُدعَم؟
- هل cross-platform support (Linux، macOS) يُدعَم؟
- هل streaming uploads / chunked transfers؟
- هل folder-level versioning؟
- هل event sourcing يُضاف؟

### 7.5 الضمانات التي يَجِب نقلها أو استبدالها بضمان مكافئ

> **هذه ليست أوامر بنسخ تنفيذ current/، بل ضمانات سلوكية يَجِب الحفاظ عليها. يَجوز تغيير طريقة التنفيذ في `future/`، لكن لا يَجوز حذف الضمان دون بديل واضح وموثق.**

**ملاحظة الملكية**: بعض هذه الضمانات لا تَملكها هذه الطبقة وحدها (راجع §0). الـ `future/` يَجِب أن يُحَدِّد المالك الجديد لكل ضمان.

#### A. Behavioral Guarantees (Services & Jobs مَملوكة)

1. 9-job topology + circuit breaker integration.
2. Job lifecycle (init → start → stop) with F-31 lock snapshot.
3. AuthenticationError bypass breaker (Batch 10).
4. Reschedule budget + decay.
5. Per-day NOTIFY_STARTUP dedup.
6. Explicit localzone for cron.
7. Suspend detection + DATE catch-up.
8. Sentry forwarding.
9. Backup WAL contract (R3-5).
10. F-015 120s backup timeout.
11. F-003 explicit close.
12. Issue 012 UTC backup filenames.
13. R4-14 secondary backup.
14. F-38 two-layer backup (importer).
15. Atomic purge + reconciliation (Patch 1 #20 + F-014).
16. Disk threshold state machine (error.md #28).
17. F-004 background history cleanup.
18. Modal singleton notification + sentinel + main-thread invariant.
19. Per-PC notification opt-out (R3-6).
20. Per-row scope resolution (F-006).
21. Destroyed-widget guard + setWindowFlags re-entrancy.
22. BaseWindow inheritance forbidden (notifier tripwire).
23. DB-row authoritative case Save.
24. Real version read (F-22).
25. Batched file column writes (F-21).
26. File-spec chain version threading (CR-3).
27. Auto-clear deadline (CLI-07).
28. Compensating delete + surface failures (CLI-14 / CAS-01).
29. History/event best-effort.
30. Atomic import (CR-01 single transaction).
31. Scope-aware import + writes (F-005).
32. Frozen column order (F-013).
33. Control char rejection (F-15).
34. Generation guard between validate + write (F-017 / IMP-02).
35. Tombstone race protection (F-018).
36. Fixable items guard (F-020).
37. Re-SELECT pattern (ME-4).
38. Deferred column_meta على zero-row (H-6 + IW-01).
39. Cancel = ROLLBACK.
40. FTS5 trigger retry once.
41. Atomic snapshot (validator).
42. Row number stability (F-21).
43. Origin namespace (F-30).
44. Placeholder surface (CLI-21).
45. Memory budget + xlsx-bomb defense (CLI-10).
46. Formula scrubbing (F-37).
47. File handle release (F-09 / CLI-09).
48. Atomic Excel/iCal write (tmp + replace + retry).
49. Formula injection defense (Batch 08 / Snake.md 7.24 + ASC-01 + F-014).
50. Display order preservation (EXP-01).
51. Column meta source (F-015).
52. RFC 5545 byte-fold (Batch 08 / Snake.md 7.7).
53. Stable iCal UID (ICAL-01 + content hash).
54. Local-today comparison (CLI-08).
55. Privacy boundary (iCal no PII).
56. Per-case folder structure.
57. Folder cache + invalidation (FM-01 + FB-002).
58. SMB retry (Issue 016).
59. Atomic file copy (CLI-12 / BUG-07 / FM-02).
60. Path containment (BUG-08).
61. Filename sanitization (Batch 08 / Snake.md 7.1+7.2+7.3+7.4).
62. Bounded probe (Batch 08 / Snake.md 7.21).
63. File count limit (F-14).
64. 5-min age guard (F-028).
65. ctime preference (Batch 08 / Snake.md 7.22).
66. Verify folder gone (Batch 08 / Snake.md 7.11).

#### B. Cross-Layer Contracts (مَملوكة عبر طبقات)

67. **Lock ordering write_lock → cycle_lock → ...** — owner: cross-cutting + Repository.
68. **All-or-nothing mark_notified_batch (F-011 BL)** — owner: Repository (cases_db).
69. **Reset chain ordering** — owner: Repository (atomic_reset_notified) + main thread executor (F-12).
70. **Threshold cache shared (M-01)** — owner: cross-layer.
71. **Persist-first change_log** — owner: Engine + Communication (Communication-side R5-4 heartbeat).
72. **MIDNIGHT_RESET_REQUESTED main-thread (F-12)** — owner: cross-cutting + main thread.
73. **R5-4 heartbeat scheduler→rpc_app** — owner: cross-layer (Service + Communication).
74. **R3-5 backup write_lock prohibition** — owner: scheduler + DB.
75. **F-014 reconciliation** — owner: scheduler + file_manager + cases_db.
76. **Patch 1 #20 atomic purge** — owner: scheduler + cases_db + file_manager.
77. **F-017 generation guard** — owner: column_meta_db + import_validator + import_writer.
78. **F-018 tombstone race** — owner: cases_db + import_writer.
79. **F-021 batched updates** — owner: case_service + cases_db.
80. **F-022 real version read** — owner: case_service + cases_db.
81. **CLI-14 / CAS-01 compensating delete** — owner: case_service + file_manager.
82. **F-011 staging heartbeat (mitigation)** — owner: upload_staging + cleanup (tripwire).
83. **Cycle protection breaker** — owner: scheduler + circuit_breaker (Reliability primitive) + BL.
84. **Caller publishes IMPORT_COMPLETED** — owner: import_writer + caller (KNOWN LIMITATION).
85. **F-006 per-row scope resolution** — owner: notifier + column_meta_db.
86. **Tray balloon dispatch** — owner: scheduler + tray (UI) — boundary violation.

> كل ضمان في B يَجِب أن يُكْتَب صراحة في `future/` كـ contract بين الطبقات.

#### C. Anti-patterns مَطْلوب فَكّها (لكن السلوك يَنتقل)

87. Service ← UI direct calls → استبدال بـ events / subscriber pattern.
88. Service ← Communication coupling (R5-4) → concern allocation.
89. 4 monolithic services files → فَصل المسؤوليات.
90. Module-level globals (~36 across files) → scoped state، DI.
91. No "service" abstraction → explicit service contract.
92. import_writer Engine direct → transaction manager mechanism.
93. case_service multi-Repo coupling → DI / abstraction.
94. import_writer ← cases_db._ALLOWED_CASE_FIELDS (private) → validation API.
95. 6 ad-hoc retry/backoff implementations → unified primitive.
96. ~15 locks across Services → explicit lock hierarchy.
97. Hidden cross-layer contracts → explicit Protocol / abstract base.
98. Hardcoded thresholds (15+) → configuration injection.
99. No multi-server coordination → distributed coordination (لو HA يُطلب).
100. Heartbeat-as-mitigation tripwire (F-011) → invariant or replace mechanism.
101. 9-job topology hardcoded → declarative.
102. APScheduler coupling → scheduling abstraction.
103. Direct PyQt6 dependency في notifier → framework-agnostic dispatch.
104. Cross-platform support gap → portable abstractions.

> الأنماط في C تُفَكّ، لكن **السلوك المُغَطّى بـ A + B لا يَتَغَيَّر**.

### 7.6 معايير الجاهزية للانتقال إلى `future/`

- [x] جميع الـ 21 تقرير (00-20) مَكتوبة.
- [x] الـ 80+ markers تاريخية مَوَثَّقة (17).
- [x] الـ invariants مَفصولة عن الـ implementation.
- [x] الـ ownership notes للـ cross-layer guarantees مَكتوبة (§0).
- [x] الـ Acid Test مَوَثَّق (12 sections × 70+ check items) (§6).
- [x] الـ anti-patterns مَفصولة عن الـ behaviors التي تَنتقل (§7.5.A vs C).
- [x] الـ trade-offs المَحسومة موَثَّقة + مُمَيَّزة عن الـ open decisions (§4 vs §7.4).
- [x] الـ tripwires موَثَّقة (~10 من الكود + extras في 16).
- [x] الـ gaps المُتَبَقِّية مُعْتَرَف بها (§7.2).
- [x] ترتيب القراءة مُقْتَرَح (§7.3).
- [x] قائمة "ما ليس قراراً" مَكتوبة (§7.4).

### 7.7 الخاتمة الرسمية

**`services_and_jobs/current/`** = توصيف للواقع، وليس وصفة للمستقبل.

**`services_and_jobs/future/`** يَنطلق من هذا التوصيف، لكنه لا يَلتزم به إلا في حدود الضمانات السلوكية التي يَجِب الحفاظ عليها أو استبدالها بضمان مكافئ.

السلوك المَطلوب الحفاظ عليه = §1 + §2 + §5 (80+ markers) + §7.5 (A + B + C).
الـ trade-offs المَحسومة = §4 (لا تُعاد المُساوَمة).
الـ Acid Test = §6 (شرط قبول لأي تصميم في `future/`).
الأنماط المَطلوب فَكّها = §3 + §7.5.C (لكن السلوك يَنتقل).

> `services_and_jobs/future/` يُكْتَب بناءً على **هذا الملف** وليس بناءً على scheduler.py / import_writer.py / إلخ. الحالي مباشرة.
> الـ implementation الحالي = implementation history. هذا الملف = behavioral contract.

**الـ Closure**: عند اعتماد المُسْتَخْدِم لهذا التقرير، يَنفتح المَجال لكتابة `services_and_jobs/future/`.

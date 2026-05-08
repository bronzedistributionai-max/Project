# 00 — Services & Jobs Future Architecture

> **هذا الملف ليس implementation blueprint.**
> ليس refactor plan. ليس قَرار technology نهائي. ليس Lifecycle design ولا Communication transport ولا UI flow.
> هَدَفه الوحيد: **حسم ownership + boundaries + behavioral guarantees لِطبقة Services & Jobs قَبل أَيّ implementation step.**

---

## 1. الغرض

`current/` كَشَفَ أن طبقة Services & Jobs الحالية:
- تَجمَع 9 services + scheduler + 3-stage import pipeline + notifier + file services + circuit breaker primitive في ~5,400 سطر مَوَزَّعة على 4 ملفات monolithic.
- تَحوي boundary violations مُتَعَدِّدة: Service → UI (notifier QDialog، scheduler tray)، Service → Communication (R5-4 heartbeat → rpc_app)، Service → Database engine (import_writer SQL مُباشَر).
- تُدير ~36 module-level global، ~15 lock instance، 6 ad-hoc retry implementations، 15+ hardcoded threshold.
- تَملِك ضَمانات load-bearing لا يَجوز فَقدها (atomic import CR-01، dead-letter durability، notifier singleton، atomic purge، compensating delete، scope-aware writes).

هذا الملف يَحسِم:
1. **ما تَملِك** Services & Jobs في future (orchestration + background work).
2. **ما لا تَملِك** (rules، storage، presentation، transport، lifecycle boot).
3. **حُدود Application Services** كَمَوقِع نهائي تَحت Services & Jobs (per BL blueprint §6 + Manifest §3.1).
4. **lifecycle الكامل لِـ dead-letter** (BL classifies، Services owns queue، Database persists، Logging observes).
5. **boundaries مع كل طبقة مُجاوِرة** (UI، Communication، BL، Database، Configuration، Logging، Lifecycle، Eventing).
6. **acceptance criteria** قابِلَة للاختبار لِأَيّ implementation لاحِق.

**ما لا يَفعَله هذا الملف**:
- ❌ لا يَكتُب كود.
- ❌ لا يَفرِض library نِهائية (APScheduler يَبقى مُرَشَّحاً خَلف port، لا قَرار).
- ❌ لا يَختار technology بدون ضَرورَة سُلوكية مُوَثَّقَة.
- ❌ لا يُصَمِّم Lifecycle / Communication / UI / Eventing primitive بشَكل كامِل.
- ❌ لا يَنسَخ تَنفيذ `current/` كقَرار.
- ❌ لا يَتَجاوَز Manifest أَو Architecture Rules أَو Database/future أَو Configuration/future أَو Business Logic/future.

---

## 2. Current Lessons

> **مَصدَر**: `current/` reports 01-20 + قراءة scheduler.py / notifier.py / case_service.py / import_writer.py / upload_staging.py / logic.py / event_bus.py / circuit_breaker.py.

### 2.1 Strengths to preserve

#### Job orchestration & scheduling
- **9-job topology** يُغَطّي notification + maintenance + observability tiers.
- **F-31 lock snapshot pattern**: snapshot `_run_cycle_lock` locally per cycle ⇒ آمِن أمام stop()/init() rebinding.
- **F-31b refuse re-init while running** + **CLI-18 replace lock on init**.
- **H-3 atomic snapshot_and_try_reset** لِـ breaker state.
- **Batch 10 AuthenticationError bypass breaker** — token revocation لا يُفَعِّل الدائرة.
- **Reschedule budget + decay** (5 + 1/hour + backward time clamp).
- **NOTIFY_STARTUP per-day dedup** (latches date NOW قَبل firing).
- **CLI-15 explicit localzone** للـ midnight cron.
- **Suspend detection + DATE catch-up** (gap > 7260s، CLI-05 — NOT inline).
- **Sentry forwarding** للـ APScheduler swallowed exceptions.
- **daemon=True + max_instances=1 + non-blocking lock**.
- **Misfire grace alignment** (F-002 + F-019 minimum 300s).

#### Backup discipline
- **R3-5 backup write_lock prohibition** (WAL Connection.backup() لا يَتَطَلَّب write_lock).
- **F-015 120s timeout** للـ slow shares.
- **F-003 explicit close** لِـ file handle.
- **Issue 012 UTC backup filenames** (DST fall-back safe).
- **R4-14 secondary backup** + **R7-2 backup_retention_count**.
- **F-38 two-layer backup fallback** (BACKUPS_DIR + %TEMP%) في import_writer.

#### Maintenance safety
- **Patch 1 #20 atomic purge** (write_lock يُمسَك عبر DB + folder delete).
- **F-014 reconciliation phase** (post-purge audit).
- **error.md #28 disk thresholds** (20% WARN / 5% CRITICAL state machine).
- **R5-4 change_log heartbeat** (5 دقائق).
- **F-004 history cleanup background** (NOT main thread).

#### Notification dispatch
- **F-001 + CLI-13 + NTF-02 sentinel pattern** (TOCTOU + rollback + ordering).
- **G-7 main-thread QDialog**.
- **R3-6 per-PC opt-out**.
- **F-006 per-row scope resolution** للـ cross-workspace cases.
- **F-008 column meta fallback**.
- **F-007 destroyed-widget guard** + **F-033 setWindowFlags re-entrancy guard**.
- **LO-7 view_details guard**.
- **BaseWindow inheritance forbidden tripwire** (mandatory documented).
- **Action logging قَبل close** (history_db.log_notification).

#### Case service (multi-step Save)
- **DB-row authoritative** — file failure لا يُلْغي work، يَظهَر كـ warnings.
- **F-22 real version read** من inserted row.
- **F-21 batched file column writes** — single update_case.
- **CR-3 file-spec chain version threading**.
- **CLI-07 auto-clear deadline** عند `exp_date_is_na=True`.
- **CLI-14 / CAS-01 compensating delete** + surface failures في warnings.
- **F-008 column meta fallback** + **History/event best-effort**.

#### Import pipeline (3 stages)
- **excel_importer**: CLI-10 xlsx-bomb defense + 500 MB budget + F-37 formula scrubbing + F-09/CLI-09 file handle release + ZERO project imports (role model).
- **import_validator**: 3-stage pipeline + F-005 scope-aware + F-017 atomic snapshot + F-21 _row_num pre-stamp + F-30 origin namespace + G-4 tuple shape + CLI-21 placeholder surface + No DB writes (role model).
- **import_writer**: CR-01 single transaction + F-38 two-layer backup + F-017/IMP-02 generation guard + F-018 tombstone race + F-013 frozen column order + F-005 scope-aware + F-15 control char rejection + F-20 fixable items guard + ME-4 re-SELECT + H-6/IW-01 deferred column_meta + Cancel = ROLLBACK + FTS5 trigger retry once.

#### Excel + iCal export
- **EXP-01 sort by display_order** + **F-015 column meta source** + **CLI-11 vectorized widths** + **Atomic write** + **Formula injection defense** (Batch 08 / Snake.md 7.24 + ASC-01 + F-014) + **Round-trip safe** with importer.
- **iCal**: RFC 5545 byte-fold + CLI-20 fold fallback + ICAL-01 stable UID (scope+content hash) + CLI-08 local-today + Atomic write 3-attempt retry + Pre-M6 fallback + Privacy boundary (no PII beyond trademark+country) + VALARM -P1D.

#### File management
- **FM-01 folder cache + lock** + **FB-002 invalidation** + **Issue 011 case-insensitive key** + **Issue 016 SMB retry** (3 × 0.2/0.4/0.8s) + **CLI-12/BUG-07/FM-02 atomic copy** + **BUG-08 path containment** + **Filename sanitization** + **Bounded probe** + **F-14 file count limit** + **F-028 5-min age guard** + **ctime preference** + **Verify folder gone** + **No DB writes** (role model).

#### Upload/file staging (shared with Communication)
- **Phase 4 atomic quarantine** (`.inprogress_<uuid>` → marker → rename).
- **F-011 heartbeat-protected lock marker** (60s mtime bump — KNOWN LIMITATION، tripwire، NOT correctness invariant).
- **F-009 wall-clock + grace + flag detection**.
- **UPLD-02 SMB transient retry + pending orphans + age-gate**.
- **F-010 bounded recovery probe** (1s).
- **2026-04-23 stat-based existence**.
- **Two-phase probe + classified exceptions** (ShareUnreachable / NotFound / SubfolderMissing / ProbeHang / UNCAuth).
- **Filename sanitization + path containment**.
- **F-013 _run_with_timeout** + **Async cleanup pool** + **winerror-first classification**.

#### Cross-cutting strengths
- **circuit_breaker** = clean primitive (pure threading + time + logging — role model).
- **case_service** = no module-level globals (clean DI style).
- **excel_importer** = ZERO project imports (role model).
- **import_validator** = no DB writes (role model).
- **ical_exporter** = clean utility (column_meta_db + date_utils only).

### 2.2 Weaknesses to remove

#### Boundary violations (high severity)
- **scheduler ← UI tray**: `tray.show_balloon` direct import على breaker open ⇒ Service يَستهلك UI framework.
- **scheduler ← rpc_app heartbeat (R5-4)**: `from server import rpc_app; rpc_app.record_change(...)` ⇒ Service يَستهلك Communication transport directly.
- **notifier ← PyQt6 QDialog**: Service يُنشِئ UI components + framework dependency.
- **import_writer ← database engine**: `database.get_connection()` + `conn.execute("BEGIN IMMEDIATE")` + raw SQL ⇒ bypasses Repository contract.

#### Structural weaknesses
- **4 monolithic files** (~5,400 سطر مُجَمَّعة): scheduler 1,405 + import_writer 1,214 + import_validator 853 + upload_staging 2,095.
- **~36 module-level globals** عَبر الملفات.
- **No "service" abstraction** — لا common interface / lifecycle / contract.
- **Hidden cross-layer contracts** كـ comments فَقَط (F-12، R3-5، R5-4، F-014، F-017، F-018، F-021، F-022، F-011، IW-01، KNOWN: caller publishes IMPORT_COMPLETED).
- **6 ad-hoc retry implementations** (scheduler reschedule، file_manager SMB، upload_staging SMB، excel_exporter replace، ical_exporter replace، import_writer FTS5).
- **~15 lock instances** عَبر Services بدون hierarchy مُوَثَّق.
- **15+ hardcoded thresholds** بَعضها configurable، بَعضها code-only.
- **Coupling مع APScheduler** — لو يُستَبدَل = wholesale rewrite.
- **9-job topology hardcoded** — إِضافَة job = code change.

#### Reliability/observability weaknesses
- **F-011 heartbeat-as-mitigation** — KNOWN LIMITATION، tripwire، invariant غير enforceable بـ static analysis.
- **F-37b cached formula values silently accepted** — semantic corruption risk.
- **`maintenance.orphan_reconciliation_failed` no dedup** (Batch 19F semantic split — was historically `AUDIT_LOG_FAILURE` overload) — re-emits daily، tripwire 7+ cycles. Owner: Services & Jobs / MaintenanceService per Cross-Cutting §6.1.
- **Caller publishes IMPORT_COMPLETED** — cross-layer hidden contract (writer لا يَملِك event loop في QThread).
- **Atomic snapshot fallback availability** (validator) — chooses availability over fail-fast، tripwire.
- **Non-English Windows credential detection** — text-matching fallback English-only.
- **No metrics على services health** — لا p95/p99، لا error rate buckets.
- **Initial proxy install timing assumption** (excel_exporter).

### 2.3 Historical incidents to remember

- **CR-01**: per-batch transaction caused partial state corruption ⇒ single BEGIN IMMEDIATE wraps الكل.
- **F-018**: tombstone race allowed updates على soft-deleted rows ⇒ `AND deleted_at IS NULL`.
- **F-021**: per-spec update_case caused OCC retry storm ⇒ batched single update.
- **F-22**: hardcoded version=1 broke OCC على first file update ⇒ read real version.
- **CR-3**: stale version reuse caused doubled DB traffic + hidden architectural smell ⇒ thread version forward.
- **CLI-14 / CAS-01**: orphaned files after DB update failure ⇒ compensating delete + surface warnings.
- **CLI-07**: contradictory case (deadline + is_na=True) → silent exclusion from notifications ⇒ auto-clear deadline.
- **CLI-13 / NTF-02 / F-001**: notification window stuck على signal wiring failure ⇒ sentinel + finished.connect ordering + rollback.
- **F-006**: cross-workspace cases got wrong column names ⇒ per-row scope resolution.
- **F-007 / F-033**: late click على destroyed widget crashed ⇒ guards.
- **F-009**: rename succeeded after timeout caused premature deletion ⇒ wall-clock + grace + flag.
- **F-011**: aggressive cleanup wiped active uploads ⇒ heartbeat-protected marker (mitigation, NOT invariant).
- **F-014**: orphaned folders silently survived purge ⇒ reconciliation + `maintenance.orphan_reconciliation_failed` event (canonical name per Cross-Cutting §6.1, Batch 19F semantic split — replaces the previous overloaded `AUDIT_LOG_FAILURE` reference for this Services-owned orphan context).
- **F-017 / IMP-02**: stale metadata snapshot wrote wrong columns ⇒ generation guard.
- **F-37**: live formulas silently dropped data ⇒ scrubbed + logged.
- **F-38**: %TEMP% fallback after primary backup path failure.
- **H-3**: TOCTOU between is_open + try_reset ⇒ atomic snapshot.
- **H-6 / IW-01**: stale deferred metadata على failed/cancelled import ⇒ apply only post-commit، apply even على zero-row commit.
- **Issue 012**: DST fall-back created duplicate backup filenames ⇒ UTC stamps.
- **Issue 016**: SMB transient locks caused spurious failures ⇒ 3-attempt × exponential backoff.
- **Patch 1 #20**: concurrent undelete race after folder deletion ⇒ atomic purge under write_lock.

### 2.4 Behavioral flows currently observed

#### Notification flow
```
scheduler.run_protected_cycle (interval CHECK_INTERVAL)
  → breaker.snapshot_and_try_reset (H-3)
  → acquire _run_cycle_lock (F-31 snapshotted)
  → logic.run_check_cycle(notification_queue)
  → queue.put(case)  [BL produces، Service consumes]
  → main thread reads queue → notifier.show(candidates)
  → QDialog (singleton, F-001 sentinel)
  → "Dismiss" / "View Details" → history_db.log + finished + callback
```

#### Import flow
```
UI wizard
  → excel_importer.read_file(path)
  → import_validator.validate(rows, scope) → ImportReport(snapshot+generation)
  → UI shows preview + fixable items + confirm/cancel
  → import_writer.write(report, on_duplicate, progress, cancel, scope)
     ├── F-020 reject لو fixable_items
     ├── F-38 backup BEFORE transaction
     ├── BEGIN IMMEDIATE (CR-01)
     ├── F-017/IMP-02 verify generation
     ├── batch loop (cancel check + progress)
     ├── COMMIT
     └── H-6/IW-01 deferred column_meta apply
  → WriteResult
  → caller publishes Events.IMPORT_COMPLETED  [KNOWN LIMITATION]
```

#### Case Save flow
```
UI record_form
  → case_service.create_case / update_case
     ├── cases_db.insert_case / update_case
     ├── F-22 read real version
     ├── F-21 collect pending_updates
     ├── file_specs loop (logo / attachment via file_manager)
     ├── general_files loop (file_manager.copy_files)
     ├── batched cases_db.update_case(pending_updates)
     ├── history_db.log [best-effort]
     ├── event_bus.publish(CASE_ADDED/UPDATED) [best-effort]
     └── على DB update failure → CLI-14/CAS-01 compensating delete
  → SaveResult(case_id, version, file_warnings)
```

#### Daily maintenance
```
scheduler:
  ├── auto_backup (6h): WAL Connection.backup() [R3-5] + F-015 + F-003 + Issue 012 + R4-14 secondary + R7-2 retention
  ├── staging_cleanup (24h): upload_staging.cleanup_orphans()
  ├── change_log_heartbeat (5min): rpc_app.record_change('heartbeat') [R5-4 cross-layer]
  ├── db_optimize (7d): database.optimize_database()
  ├── history_cleanup (24h): history_db.cleanup_old_records [under write_lock]
  ├── purge_deletions (24h): write_lock { cases_db.purge_old_deletions + file_manager.delete_case_folder } + F-014 reconciliation
  ├── disk_usage_check (24h): error.md #28 thresholds + state machine
  ├── health_check (60min): suspend detect + CLI-05 catch-up DATE job
  └── midnight_reset (cron 00:05 local): publish MIDNIGHT_RESET_REQUESTED → main thread → cases_db.atomic_reset_notified [F-12]
```

---

## 3. Future Responsibility

Services & Jobs **يَملِك** في future:

### 3.1 Application Service orchestration (use-case composition)
- Thin orchestration functions/classes تَحت Services & Jobs (per Manifest §3.1 Vertical Owners + BL blueprint §6).
- composition: Repository (Database) + pure functions (Business Logic) + typed policies (Configuration) + audit context.
- entry points للـ UI و Communication.
- transaction boundary opening (عبر Database transaction contract).
- audit-write request (عبر Database audit contract).
- event publication (عبر Eventing contract، event-after-commit).

### 3.2 Background job orchestration
- scheduler abstraction (port) + job registry.
- job lifecycle (init / start / stop / drain).
- job overlap prevention (single-instance enforcement per job-id).
- role-based jobs (server/standalone vs client).
- system IdentityContext للـ internal jobs.
- cancellation/drain semantics.
- failure isolation (one job failure لا يَكسِر آخر).
- retry/backoff orchestration (state machine يَملِكها Reliability primitive).

### 3.3 Notification cycle orchestration
- trigger source (scheduler tick / manual).
- eligible-case query orchestration (via Database).
- threshold/notification policy retrieval (via Configuration).
- BL classification + decision call.
- mark-notified persistence call (via Database).
- dispatch call (via NotificationDispatcher port).
- dead-letter classification → queue handoff.
- cycle overlap prevention.
- event publication post-commit.

### 3.4 Notification dispatch orchestration
- NotificationDispatcher port owned by Services.
- modal request / tray request as port methods.
- delivery confirmation contract.
- dispatch failure → BL.classify_dead_letter → dead-letter queue.
- quiet hours / opt-out application (consumes Configuration).
- idempotency boundary.

### 3.5 Dead-letter lifecycle
- in-memory queue (bounded، with overflow policy).
- persistence via Database contract (Database owns rows; Services owns lifecycle decisions).
- hydration on boot (via Database query at startup).
- delivery confirmation removal (via Database contract).
- retry scheduling.
- capacity policy.
- shutdown drain semantics.

### 3.6 Import pipeline orchestration
- file selection / staging coordination.
- file reading via parser service.
- column mapping coordination.
- BL row validation call (single-source).
- Database duplicate lookup call.
- atomic transaction orchestration (transaction managed by Database contract).
- pre-import backup contract.
- progress reporting + cancellation token.
- warnings vs blocking errors handoff to UI.
- IMPORT_COMPLETED event publication post-commit.

### 3.7 Export pipeline orchestration
- export request handling.
- data query coordination (via Database read repositories).
- enrichment via BL.
- formatting via formatter service.
- file writing orchestrated by ExportApplicationService / formatter (Services-owned atomic-write code path; path validation via File Safety contract; retry policy via Reliability primitive's `EXPORT_WRITE_RETRY`).
- progress + cancellation + audit/logging request.

### 3.8 File staging / upload staging orchestration
- staging directory lifecycle (create + cleanup).
- atomic move orchestration (Services-owned via FileService / UploadStagingService; path validation via File Safety contract; retry policy via Reliability primitive's `SMB_FILE_OPERATION_RETRY` / `UPLOAD_STAGING_RETRY` per Cross-Cutting §16.4).
- heartbeat behavior (mitigation tripwire — KNOWN LIMITATION preserved).
- pending-orphans drain.
- shared-ownership contract with Communication (Communication transports، Services orchestrates).

### 3.9 Backup / cleanup / maintenance jobs
- backup job orchestration (delegates WAL backup mechanics to Database contract).
- pre-import backup trigger.
- scheduled backup cadence.
- cleanup/purge tombstones orchestration (atomicity + reconciliation).
- daily reset trigger (publishes event، main thread executes via Lifecycle).
- old file cleanup.
- dead-letter cleanup.
- retention policy consumption (typed policy from Configuration).

### 3.10 Worker execution boundary
- worker pool / executor abstraction.
- cancellation token propagation.
- progress reporting contract.
- bounded drain on shutdown.
- transaction rollback on cancellation.
- UI-thread marshalling EXCLUSIVELY via UI adapter (no PyQt in Services core).

### 3.11 Composition of Business Logic + Database + Configuration + Logging
- Application Services compose pure rules + Repositories + typed policies + audit/log requests.
- Services owns "when" + "in what order" + "in what transaction" + "with what audit context".
- Services does NOT own "what the rule decides" + "how the row is stored" + "what the threshold means" + "where the log goes".

> **القاعِدَة الأَساسية**: Services & Jobs يَملِك **execution flows + orchestration**، وليس rules / storage / presentation / transport / lifecycle boot.

---

## 4. Out of Scope

Services & Jobs **لا يَملِك** في future:

### 4.1 Business Logic territory
- ❌ Deadline classification rules (BL: `classify(input) → DeadlineStatusResult`).
- ❌ Notification decision rules (BL: `decide_notification(input) → NotificationDecision`).
- ❌ Date parsing / DatePolicy rules (BL: `parse_date(value, policy)`).
- ❌ Import row domain validation rules (BL: `validate_case_row(input)`).
- ❌ Deduplication key construction rules (BL: `compute_dedup_key(input)`).
- ❌ Status rule logic (BL: status_rules module).
- ❌ Dead-letter domain disposition rule (BL: `classify_dead_letter(input) → DeadLetterDisposition` per BL Blueprint §14.4 — canonical name `DeadLetterDisposition`, NOT `DeadLetterDecision`).
- ❌ Threshold semantics (BL injects via typed policy from Configuration).

### 4.2 Database territory
- ❌ SQL generation / execution.
- ❌ Repository implementations.
- ❌ Transaction mechanics (BEGIN / COMMIT / ROLLBACK primitives).
- ❌ OCC version checking primitive (Repository contract surface).
- ❌ Generation counter mechanics.
- ❌ Audit row storage (Database owns; Services requests writes via contract).
- ❌ Mark-notified persistence mechanics.
- ❌ Connection pooling / engine ownership.
- ❌ Schema awareness or column whitelisting (Repository contract).
- ❌ FTS5 trigger mechanics.

### 4.3 UI territory
- ❌ QDialog / QMessageBox / QWidget creation.
- ❌ PyQt6 imports inside Services core (only in UI adapter implementations).
- ❌ Tray icon UI behavior (UI owns).
- ❌ Modal dialog rendering (UI's NotificationDisplayAdapter implements).
- ❌ Wizard / form navigation.
- ❌ Status bar / progress display rendering.
- ❌ Topmost / window flags / Z-order management.

### 4.4 Communication territory
- ❌ RPC endpoint implementation (Communication owns).
- ❌ HTTP/transport mechanics.
- ❌ Request/response serialization.
- ❌ change_log emission mechanics (Services emits trigger، Communication owns transport).
- ❌ Token verification / authentication mechanics.
- ❌ TLS / pairing / discovery.
- ❌ rpc_app.record_change direct calls (Manifest §6 anti-pattern).

### 4.5 Configuration & Identity territory
- ❌ Settings meaning / defaults / ranges (Configuration owns).
- ❌ Token at-rest encryption (secret_store — Configuration/Security owns).
- ❌ current_user / current_ip resolution (Configuration/Identity owns; Services consumes IdentityContext).
- ❌ Scope ownership (per Manifest §4.12 split — scope/current_user/current_ip = Configuration).
- ❌ Direct `app_config` / `settings_db` / `setting_keys` / `local_settings` / `secret_store` imports (per Configuration future §4 + Manifest).
- ❌ Plaintext credential reads.

### 4.6 Lifecycle territory
- ❌ Process boot ordering (Lifecycle owns).
- ❌ Process shutdown ordering (Lifecycle owns; Services & Jobs declares stop hooks).
- ❌ OS startup integration (Lifecycle + Configuration split per Manifest §4.8).
- ❌ Single-instance enforcement (Lifecycle owns msvcrt.locking primitive).
- ❌ MAIN-NN restart workarounds (anti-pattern، not transferred).

### 4.7 Logging & Diagnostics territory
- ❌ Logging infrastructure (utils.logger setup — Logging owns).
- ❌ Sentry initialization / scrubbing primitives (Logging owns).
- ❌ Diagnostic payload schema (Logging owns).
- ❌ Metrics schema / redaction policy (Logging owns).
- ❌ Health endpoint payload schema (Logging owns; Communication exposes route).
- ✅ DR drill orchestration **IS owned by Services & Jobs / MaintenanceService** per Manifest §4.14 (confirmed Batch 16). Database owns backup/restore/checkpoint primitives (consumed); Lifecycle owns wiring/start/stop; Configuration owns settings/schedule; Logging owns reporting only.

### 4.8 Cross-cutting primitives
- ❌ Eventing primitive implementation (Shared Foundation / Eventing per Manifest §4.11).
- ❌ Reliability state machine internals (Reliability primitive per Manifest §4.2 — circuit_breaker، retry primitives).
- ❌ File path safety primitive (Shared Foundation / File Safety per Manifest §4.6).
- ❌ Security primitives (token encryption، TLS pinning، scrub).

> **القاعِدَة**: Services يَطلُب هذه القُدرات عبر contracts؛ لا يَملِك semantics ولا implementation.

---

## 5. Ownership Decisions

> **كل قَرار = Owner مَحسوم + Consumers مُحَدَّدين + Current behavior للمَرجِعية + Future decision + Risk introduced + Acceptance criteria قابِلَة للاختبار.**

| Concern | Owner in future | Consumers | Current behavior | Future decision | Risk | Acceptance criteria |
|---------|-----------------|-----------|------------------|-----------------|------|---------------------|
| **Application Services umbrella** | Services & Jobs | UI, Communication | لا توجد abstraction — call sites مُتَفَرِّقة | Thin orchestration classes/functions composing BL+DB+Config+Audit | Drift to "fat god services" | Static check: لا BL rule logic داخل Application Service body |
| **CaseApplicationService** | Services & Jobs | UI (record_form), Communication (RPC create/update_case) | case_service.py multi-Repo coupling | One Application Service per use case (create/update/restore/soft-delete/list) — composes BL validation + Repository + audit + event | Module sprawl | Each use case test passes end-to-end Repository read → BL evaluate → Repository write |
| **CaseQueryService / enrichment** | Services & Jobs | UI tables/lists, Communication search RPC | logic._build_enriched_cases مَخلوط مع BL + Repository | Application Service queries Repository, calls BL for computed fields (status, days_remaining), returns typed DTOs | Repository computed-fields creep | Static check: Repository returns raw rows only; computed fields in Application Service |
| **ImportApplicationService** | Services & Jobs | UI wizard, Communication import RPC | excel_importer + import_validator + import_writer (3 monoliths) | Orchestration only: parser → BL.validate → Repository transaction → Database backup contract → event publication | Re-monolithization | Static check: لا SQL في Services; لا validation rule re-implementation |
| **NotificationCycleService** | Services & Jobs | scheduler tick, manual trigger via UI | logic.run_check_cycle مَخلوط مع dead-letter persistence | Pure orchestration: query eligible cases → BL classify → BL decide → mark-notified → dispatch → dead-letter on failure | Cycle overlap re-introduced | Acceptance: 2 concurrent triggers ⇒ second skipped (lock + idempotency) |
| **MaintenanceService (backup/cleanup/purge)** | Services & Jobs | scheduler jobs, manual ops | scheduler 9-job inline implementations | Each maintenance use case as Application Service; scheduler invokes via job registry | Hidden coupling between maintenance + check cycle | Each maintenance job runnable standalone via test |
| **SettingsAwarePolicyProvider** | Services & Jobs (helper) | Application Services | scattered settings_db reads in services | Services-owned helper; constructed at boot; injected into Application Services | Stale snapshot drift | Test: policy generation change ⇒ next call returns fresh snapshot |
| **scheduler abstraction** | Services & Jobs (port) | scheduler jobs | direct APScheduler import in scheduler.py | Scheduler port; APScheduler is one adapter implementation; jobs declared via JobRegistry | Adapter complexity vs direct use | Test: swap adapter to in-memory test scheduler ⇒ all jobs still invoke correctly |
| **JobRegistry (declarative jobs)** | Services & Jobs | scheduler adapter | hardcoded 9-job topology in scheduler.start() | Declarative registry: each job declares id, trigger, role-restriction, IdentityContext source, retry policy, overlap policy | Registry over-engineering | Acceptance: adding job = declarative entry + handler function, لا scheduler.py edit |
| **APScheduler (technology)** | Reliability/Services adapter | hidden behind port | direct usage | Adapter implementation behind scheduler port; not core dependency | Continued APScheduler dependency masquerading | Open Question §28 — direct APScheduler usage in core = blocker |
| **daily_reset orchestration** | Services & Jobs (publishes trigger) | Lifecycle main-thread executor | scheduler publishes MIDNIGHT_RESET_REQUESTED, main thread calls atomic_reset_notified | Preserved: Services owns trigger timing; Lifecycle owns main-thread execution; Database owns atomic reset (per Manifest §5 reset chain) | Drift to scheduler-direct call | Cross-layer test: trigger publishes event; main thread executes; concurrent triggers ⇒ no double execution |
| **check cycle scheduling** | Services & Jobs | scheduler.run_protected_cycle | run_protected_cycle in scheduler.py | NotificationCycleService.run() invoked by scheduler; circuit breaker wraps; F-31 lock snapshot preserved | Hidden state | Acceptance: simulated concurrent ticks ⇒ one runs, others skip |
| **notification decision** | Business Logic | Services consumes | _should_notify in logic.py | BL.decide_notification(input) → typed result; Services calls per-case (per BL future §9) | Services re-implements rule | Static check: لا notification eligibility logic in Services |
| **notification dispatch port** | Services & Jobs | NotificationCycleService | notifier.show direct import + PyQt6 in notifier | NotificationDispatcher port (Services-owned); UI implements NotificationDisplayAdapter (per BL future §9 + this §9) | UI adapter contract drift | Acceptance: Services core has zero PyQt6 imports |
| **mark-notified call orchestration** | Services & Jobs | NotificationCycleService | logic calls cases_db.mark_notified_batch | Application Service calls Repository contract; Repository owns atomic batch (per Manifest §5) | Drift to BL calling Repository | Static check: BL has زero Repository imports |
| **dead-letter domain disposition** | Business Logic | Services consumes | mixed in logic.py + scheduler retry path | BL.classify_dead_letter(input) → typed `DeadLetterDisposition` (canonical name per BL Blueprint §14.4 / RCG-005 / F-023); Services interprets disposition action (`RETRY_REQUESTED` / `GIVE_UP` / `LOG_ONLY`) | BL re-implements queue state | Static check: لا queue mutation in BL |
| **dead-letter queue lifecycle** | Services & Jobs | NotificationCycleService, MaintenanceService | _dead_letter set + persist functions in logic.py (BL violation) | DeadLetterService (Services-owned) — bounded queue + capacity + dedup + retry scheduling + shutdown drain | Queue leak / unbounded growth | Acceptance: queue overflow → bounded drop with WARN; restart → hydrate from Database |
| **dead-letter persistence** | Database | DeadLetterService consumes | logic.py _dead_letter_persist_add/remove/clear (raw SQL in BL) | Database repository contract (e.g., DeadLetterRepository.add/remove/list/clear); Services calls contract | Bypass = raw SQL leak | Static check: لا raw `INSERT INTO notification_dead_letter` outside Database |
| **dead-letter hydration on boot** | Services & Jobs | startup orchestration | logic._dead_letter_hydrate_from_db (BL violation) | DeadLetterService.hydrate() called by Lifecycle boot orchestration | Boot timing race | Acceptance: hydration completes before first cycle tick |
| **dead-letter retry scheduling** | Services & Jobs | NotificationCycleService | per-cycle drain in logic.run_check_cycle | DeadLetterService offers `pop_eligible(now) → batch`; Cycle Service consumes at start | Retry storm | Acceptance: bounded retry batch per cycle; backoff respected |
| **import file reading** | Services & Jobs (parser service) | ImportApplicationService | excel_importer.py | Pure parser service (zero project imports preserved); returns typed rows | Parser does business logic | Static check: parser has لا BL imports |
| **import domain validation** | Business Logic | ImportApplicationService consumes | import_validator.py | BL.validate_case_row + BL.compute_dedup_key (per BL future §11) | Services re-implements row validation | Static check: لا row validation in Services |
| **import transaction orchestration** | Services & Jobs | ImportApplicationService | import_writer.py raw SQL + BEGIN IMMEDIATE | Application Service opens transaction via Database contract; Database executes inside; Services orchestrates batches/progress/cancel | SQL leak / partial commit | Static check: لا `conn.execute("BEGIN")` outside Database |
| **pre-import backup** | Services & Jobs (request) + Database (mechanics) | ImportApplicationService | F-38 two-layer fallback in import_writer | Application Service requests Database.create_pre_import_backup() → Database returns backup_path or raises BackupRequiredError; F-38 fallback owned by Database | Backup mechanics scattered | Acceptance: one Database method owns backup mechanics; Services only requests |
| **export pipeline** | Services & Jobs | UI export action, Communication export RPC | excel_exporter + ical_exporter direct Repository reads | Application Service composes Repository read + BL enrichment + formatter service + atomic write | Direct Repository reads in formatters | Static check: formatters receive typed data, don't query Repository |
| **upload/file staging** | Services & Jobs | Communication api_client, ImportApplicationService UI wizard | utils/upload_staging.py shared with Communication | Services owns staging orchestration; Communication consumes via api_client; File Safety owns path primitives | Re-coupling Communication ↔ Services state | Acceptance: Communication imports staging via Services-exported port only |
| **backup job orchestration** | Services & Jobs | scheduler | _run_auto_backup in scheduler.py | MaintenanceService.run_auto_backup() composes Database backup contract + retention policy + secondary copy | Backup logic scattered | Acceptance: one orchestrator; cancellation aware; failure publishes event |
| **cleanup/purge job** | Services & Jobs | scheduler | _run_purge_deletions in scheduler.py — Patch 1 #20 | MaintenanceService.run_purge() coordinates a scoped purge operation: Database transaction is atomic for DB rows ONLY; FileService deletes folders OUTSIDE the DB transaction under a per-purge-run coordination boundary (NOT a global write_lock); mandatory reconciliation handles any DB/filesystem mismatch | Coordination drift / orphan accumulation between DB and filesystem | Acceptance: DB-row purge atomic at the Database transaction level; folder deletion completes via FileService coordination; reconciliation publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split — NOT `audit_log.failure` which is Database's BUG-06 Semantic A) for surviving orphans (DB row gone but folder remains, OR folder gone but DB row not yet purged) |
| **file_manager operations** | Services & Jobs | case_service, MaintenanceService | modules/file_manager.py | FileService (Services-owned); File Safety primitives consumed for path/sanitization | Path safety leak | Static check: لا direct os.path operations bypassing File Safety |
| **circuit breaker state machine** | Reliability primitive (Horizontal) | Services consumes | utils/circuit_breaker.py | Reliability primitive (per Manifest §4.2); Services owns wiring/callbacks only | Hidden state in Services | Static check: state machine implementation outside Services |
| **retry primitive** | Reliability primitive (Horizontal) | Services + Communication consume | 6 ad-hoc implementations | Single Reliability retry primitive consumed via contract | Drift back to ad-hoc | Acceptance: 1 retry primitive serves all retry sites |
| **event publication** | Services & Jobs (publishes) + Eventing primitive (mechanism) | UI subscribes, Logging subscribes | Services publish via event_bus | Services publishes typed events post-commit; Eventing primitive (per Manifest §4.11) owns mechanism | Pre-commit publish | Acceptance: zero event publication before transaction commits |
| **UI notification display** | UI | NotificationDispatcher port consumes | notifier.py creates QDialog directly | UI implements NotificationDisplayAdapter (per Manifest §4.10 split + this §9) | Service-UI re-coupling | Acceptance: zero PyQt imports in Services |
| **Communication exposure of services** | Communication (transport) | Application Services consumed | RPC server.rpc_app calls case_service / etc. directly | Communication endpoints call Application Services via injected reference; Services do not import server | Service-Communication re-coupling | Static check: Services has zero `server.*` imports |
| **system/internal IdentityContext** | Configuration & Identity (constructs) | Services jobs consume | implicit/none in scheduler.py jobs | Services jobs receive SYSTEM IdentityContext (per Configuration future §11 + Manifest §4.12) | Scope leakage in jobs | Acceptance: every internal job has explicit SYSTEM context; لا "active scope" reuse in jobs |
| **policy retrieval** | Configuration & Identity (defines) + Services PolicyProvider (delivers) | Application Services | direct settings_db reads in services | SettingsAwarePolicyProvider (Services helper) wraps Configuration ConfigStore (per Configuration future §16) | Direct config reads creep | Static check: zero `from utils import app_config / settings_db / setting_keys` in Services |
| **audit request composition** | Services & Jobs (composes context) + Database (writes) + Logging (forensics semantics) | Application Services | history_db.log scattered calls | Services composes audit context (operation+actor+scope) and requests via Database contract; Database stores; Logging owns observability semantics (per Manifest §4.1) | Direct history_db calls bypass | Acceptance: audit-with-operation contract enforced via Application Service; لا direct history_db.log outside |
| **job cancellation/drain** | Services & Jobs | every long-running job | mixed: scheduler 10s shutdown timeout, import cancel_event | Cancellation token contract; bounded drain on shutdown; declared in JobRegistry | Worker leak on shutdown | Acceptance: shutdown test ⇒ all jobs drain within bounded time, no zombie threads |
| **job overlap prevention** | Services & Jobs | JobRegistry | non-blocking lock + max_instances=1 in scheduler.py | Per-job overlap policy declared in registry (skip / queue / serialize) | Implicit overlap | Acceptance: overlap policy declared per job; runtime enforces |
| **worker/thread ownership** | Services & Jobs | jobs, Application Services | mixed: scheduler daemon=True, import QThread, dispatch from main | Worker pool / executor abstraction; UI-thread marshalling EXCLUSIVELY via UI adapter port | Direct PyQt thread usage | Acceptance: worker pool owns thread lifecycle; لا direct QThread in Services core |

> **ملاحظة Manifest references**: 
> - Application Services location → Manifest §3.1 + BL future §6.
> - Dead-letter ownership split → Manifest §5 (audit-survives-purge cross-reference) + BL future §14.
> - circuit_breaker → Manifest §4.2 (Reliability primitive).
> - secret_store / settings_db / app_config → Manifest §4.4 + §4.5 (Configuration territory).
> - upload_staging → Manifest §4.9 (Services owns + Communication consumes).
> - notifier → Manifest §4.10 (4-way split).
> - event_bus → Manifest §4.11 (Eventing horizontal).
> - audit chain → Manifest §4.1 (history_db split).
> - tray balloon → Manifest §4.16 (UI surface, Services emits events).
> - import pipeline → Manifest §4.17 (5-way split).
> - file_manager → Manifest §4.18 (Services + File Safety split).

---

## 6. Application Services Architecture

> **هذا قِسم إِلزامي. Application Service boundary يُحسَم نِهائياً هنا.**

### 6.1 Definition (final)

**Application Services = thin use-case orchestrators living under Services & Jobs (per Manifest §3.1 Vertical Owners + BL future §6).**

- ليس طبقة جَديدَة مُسْتَقِلَّة.
- ليس Business Logic.
- ليس Data Access (Repository).
- ليس UI / Communication.
- **هو** نُقطة الالتقاء بين rule evaluation (BL) + data access (Repository) + policy retrieval (Configuration) + audit context propagation + event publication.

### 6.2 General contract (canonical — RESOLVED by Batch 8)

كل Application Service يَحوي:

**Inputs**:
- Use-case parameters (typed DTO).
- `IdentityContext` (frozen typed dataclass owned by Configuration & Identity per Configuration Architecture §6.4.1 + Blueprint §8 — Batch 7 canonical: `actor: str`, `actor_kind: ActorKind`, `scope: str`, `ip: str | None`, `request_id: str`, `correlation_id: str`, `role: Role`, `token_id: str | None`, `source: IdentitySource | None`).
- (Optional) Cancellation token.
- (Optional) Progress callback.

**Dependencies (injected at boot)**:
- Repository contracts (Database).
- BL pure functions (imported as module functions، NOT classes).
- `SettingsAwarePolicyProvider` (Services helper wrapping Configuration).
- `ClockProvider` implementation (per BL future §16).
- `AuditWriter` contract (Database — receives explicit `audit_ctx: AuditContext` per Database §6.5 + §12.1.8).
- `EventPublisher` contract (Eventing primitive — Cross-Cutting).
- (For Reliability) `RetryExecutor`, `CircuitBreaker` registry, `FailureClassifier` — operational primitives owned by Cross-Cutting; Services consumes them, never re-implements them.

**Outputs**:
- Typed result DTO.
- Optional warnings list.
- Published events (post-commit for committed-state events; immediate for diagnostic events — see Blueprint §6.3 / §6.4).

**Canonical AuditContext derivation pattern (Batch 8 / Batch 2 follow-up)**:
- Application Service receives `IdentityContext` explicitly as a method parameter.
- Application Service derives `AuditContext` from the explicit `IdentityContext` via the **only** canonical constructor `AuditContext.from_identity(identity_ctx, operation=...)` (per Configuration Blueprint §8a.4 + Database Blueprint §6.5 + §12.1.8).
- Application Service passes `audit_ctx` to Repository writes as a required keyword argument.
- Database fail-closes (`MissingAuditContextError`) if `audit_ctx` is missing on an audit-bearing write.
- `AuditContext.from_communication_context()` and `AuditContext.from_context_var()` are **FORBIDDEN** (Database §12.1.8 + RCG-003 / F-013 closure).

**Forbidden inside Application Service body**:
- ❌ SQL strings.
- ❌ `conn.execute(...)`.
- ❌ Direct `cases_db._...` private API calls.
- ❌ PyQt6 / QDialog / QMessageBox imports.
- ❌ `from server import rpc_app`.
- ❌ `from utils import app_config / settings_db / setting_keys / local_settings / secret_store`.
- ❌ BL rule re-implementation (call BL functions، don't duplicate).
- ❌ Module-level mutable state (caches، counters، flags).
- ❌ `date.today()` / `time.time()` for business decisions (use ClockProvider).
- ❌ **`current_user.get()` / `current_ip.get()` / `_current_scope_cv.get()` ContextVar reads as authority** (per Configuration §6.4.4 + Database §12.1.8). ContextVars are migration-only / Logging-correlation-only; Services never reads them for audit, scope, or authorization.
- ❌ **`AuditContext.from_communication_context()` / `AuditContext.from_context_var()`** — FORBIDDEN constructors (per Configuration §8a.5).
- ❌ **`IdentityContext(user=...)` field-naming as active future example** — canonical field is `actor` per Configuration §6.4.1 + Batch 7. Active code constructs `IdentityContext(actor=..., actor_kind=ActorKind.USER, ...)`.
- ❌ **`audit_ctx.user`** field access — canonical field is `audit_ctx.actor` per Configuration §6.4.2 + Database §12.1.8.

**Required acceptance per Application Service**:
- [ ] Test: full flow Repository read → BL evaluate → Repository write within transaction (with `audit_ctx` derived from `identity_ctx`).
- [ ] Test: BL rule changes ⇒ Service test fails (catches re-implementation drift).
- [ ] Test: every audit-bearing Repository call receives `audit_ctx: AuditContext` explicitly; missing → `MissingAuditContextError`.
- [ ] Test: every public method accepts `IdentityContext` as an explicit parameter; service does NOT read ContextVars.
- [ ] Static check: zero forbidden imports.
- [ ] Static check: zero `BEGIN IMMEDIATE` / `conn.execute` strings.
- [ ] Static check: zero `current_user.get()` / `current_ip.get()` / `_current_scope_cv.get()` calls in Services modules.
- [ ] Static check: zero `AuditContext.from_communication_context` / `AuditContext.from_context_var` usages in Services modules.
- [ ] Static check: zero `IdentityContext(user=...)` constructor usages in active code (only Resolution Notes / migration text).
- [ ] Static check: zero `audit_ctx.user` field accesses in active code (canonical `audit_ctx.actor`).

### 6.3 CaseApplicationService

**Purpose**: orchestrates case CRUD operations (create / update / restore / soft-delete) — replaces current `case_service.py` multi-Repo coupling.

**Use cases owned**:
- `create_case(input: CreateCaseInput, context: IdentityContext) → CreateCaseResult`
- `update_case(input: UpdateCaseInput, context: IdentityContext) → UpdateCaseResult`
- `soft_delete_case(case_id: int, context: IdentityContext) → DeleteResult`
- `restore_case(case_id: int, context: IdentityContext) → RestoreResult`
- `apply_file_specs(case_id, version, specs, context) → FileApplyResult` (internal helper, not public)

**Orchestration pattern (create_case)**:
1. Resolve target scope (input.scope or context.active_scope).
2. Call BL.validate_case_row(input, policy=policy_provider.get_validation_policy(scope)) → raises on rule failure.
3. Open transaction via Repository contract: `with cases_repository.transaction() as txn:`
   - txn.insert_case(input, scope=scope) → returns case_id, version (F-22 real version preserved).
   - For each FileSpec (CR-3 chain version threading preserved):
     - Compute target file via FileService (file_manager equivalent).
     - On copy failure: append warning, continue (DB-row authoritative preserved).
   - txn.batch_update_case_files(case_id, version, pending_updates) (F-21 batched preserved).
   - audit_ctx = AuditContext.from_identity(context, operation='case.create')  # canonical derivation per §6.2 / Configuration §8a.4 / Database §12.1.8.
   - txn.write_audit(audit_ctx=audit_ctx, scope=scope, snapshot=...) (audit-with-operation per Manifest §5; Database receives explicit `audit_ctx`).
4. On Repository update failure (after files copied):
   - Compensating delete via FileService.delete_orphans(copied_files) (CLI-14 / CAS-01 preserved).
   - Surface warnings.
5. event_publisher.publish(CASE_ADDED, payload, after_commit=True).
6. Return `CreateCaseResult(case_id, version, file_warnings)`.

**Behavioral guarantees preserved**:
- DB-row authoritative (file failure ≠ rollback).
- F-22 real version read from inserted row.
- F-21 batched file column writes (single update_case after collect).
- CR-3 file-spec chain version threading.
- CLI-07 auto-clear deadline (resolved by BL.validate_case_row, NOT in Service).
- CLI-14 / CAS-01 compensating delete + surface failures.
- F-008 column meta fallback (resolved by Repository / BL, NOT in Service).
- History/event best-effort (event publish wrapped, exception logged).

**Forbidden**:
- ❌ Direct cases_db / history_db / column_meta_db imports (uses Repository contract abstraction).
- ❌ Direct file_manager imports (uses FileService port).
- ❌ Direct event_bus imports (uses EventPublisher port).
- ❌ Auto-clear deadline rule re-implementation (BL owns).

**Acceptance**:
- [ ] Test: create_case with logo + 2 attachments + 1 dynamic field ⇒ all files copied, single Repository update call (F-21).
- [ ] Test: update_case with version conflict ⇒ raises typed VersionConflictError; لا silent retry.
- [ ] Test: file copy fails for attachment ⇒ warnings populated, DB row persists, compensating delete invoked.
- [ ] Test: BL.validate_case_row rejects ⇒ no Repository write.

### 6.4 CaseQueryService

**Purpose**: read-side orchestration — list / filter / search cases with enrichment.

**Use cases owned**:
- `list_cases(filter: CaseFilter, context: IdentityContext) → CaseListResult`
- `get_case_detail(case_id: int, context: IdentityContext) → CaseDetail`
- `search_cases(query: SearchQuery, context: IdentityContext) → SearchResult`
- `get_dashboard_summary(context: IdentityContext) → DashboardSummary`

**Orchestration pattern (list_cases)**:
1. Resolve scope.
2. Call repository: `rows = cases_repository.find(filter, scope) → list[CaseRow]` (raw rows).
3. For each row:
   - status = BL.classify(CaseDeadlineInput(row, current_date=clock.today(), policy=policy_provider.get_threshold_policy(scope))) → DeadlineStatusResult.
   - Build CaseDTO with computed fields (status, days_remaining).
4. Return `CaseListResult(cases=list[CaseDTO], total_count, scope_metadata)`.

**Behavioral guarantees preserved**:
- Repository returns raw rows ONLY (no computed fields per Manifest §6 anti-pattern: fat repository).
- BL owns classification (no Services-side status logic).
- Threshold cache (M-01) correctness via policy_provider generation awareness.
- Per-row scope resolution preserved (F-006 — caller passes scope, BL/Repository contract handles).

**Forbidden**:
- ❌ SQL.
- ❌ Repository returning enriched DTO with status (computed in Service ONLY).
- ❌ Status classification logic.

**Acceptance**:
- [ ] Test: list_cases ⇒ Repository call returns raw rows, Service enriches with BL.
- [ ] Test: BL classification change ⇒ Service test reflects new status without code change.

### 6.5 ImportApplicationService

**Purpose**: orchestrates 3-stage import pipeline as a single use case — replaces current import_writer / import_validator / excel_importer chain at the orchestration layer.

**Use cases owned**:
- `analyze_import(input: ImportAnalyzeInput, context: IdentityContext) → ImportReport`
- `commit_import(report: ImportReport, options: ImportOptions, context: IdentityContext, cancel: CancelToken, progress: ProgressCallback) → ImportResult`

**Orchestration pattern (commit_import)**:
1. Resolve target scope.
2. Reject if `report.fixable_items` (F-020 preserved).
3. Capture pre-import snapshot: `snapshot = column_meta_repository.snapshot(scope)` (F-017 generation guard data).
4. Request pre-import backup via Database contract: `backup_path = database.create_pre_import_backup(scope) → str | raises BackupRequiredError`.
   - Database contract owns F-38 two-layer fallback.
5. Open atomic import context via Database transaction contract:
   ```
   with database.atomic_import_transaction(scope) as txn:
       # Database verifies generation (F-017 / IMP-02): if mismatch → raises StaleSnapshotError.
       for batch in chunks(report.new + report.duplicate, options.batch_size):
           if cancel.requested: raise CancellationError  # → ROLLBACK
           for row in batch:
               # BL validation enforced at row entry (defense-in-depth)
               txn.upsert_case(row, on_duplicate=options.on_duplicate, ...)
           progress.report(processed, total)
       # Commit happens at context manager exit
   ```
6. Apply deferred column_meta updates via column_meta_repository.apply_deferred(deferred_cols, scope) (H-6 / IW-01 — even on zero-row commit).
7. event_publisher.publish(IMPORT_COMPLETED, payload, after_commit=True) — solves the KNOWN LIMITATION "caller publishes IMPORT_COMPLETED" by giving Application Service ownership.
8. Return `ImportResult(inserted, updated, skipped, statuses_added, backup_path)`.

**Behavioral guarantees preserved**:
- CR-01 atomic import (single transaction wraps all batches).
- F-38 two-layer backup.
- F-017 / IMP-02 generation guard (verified inside Database transaction contract).
- F-018 tombstone race protection (Repository contract owns).
- F-013 frozen column order (Repository owns).
- F-005 scope-aware (scope plumbed through).
- F-15 control char rejection (BL.validate_case_row owns).
- F-20 fixable items guard.
- ME-4 re-SELECT pattern (Repository owns).
- H-6 / IW-01 deferred column_meta (apply post-commit، even on zero-row).
- Cancel = ROLLBACK.
- FTS5 trigger retry (Repository / Database contract owns retry primitive).
- IMPORT_COMPLETED published by Service (solves KNOWN LIMITATION).
- **Date parsing delegated entirely to Business Logic** (Batch 8 / Issue C — Batch 6 / RCG-005 alignment): ImportApplicationService obtains the typed `DatePolicy` from `SettingsAwarePolicyProvider.get_date_policy()` (per BL Architecture §6.3 + BL Blueprint §13.1 — fields `format_priority` / `excel_handling` / `locale_months` / `two_digit_year_cutoff` / `input_prefixes` / `generation`); passes raw cell values + `DatePolicy` to `business_logic.dates.parse_date(value, policy)` for parsing; consumes the returned `DateParseResult` (success / parsed_date / parse_reason). Services NEVER re-implements parsing, never hardcodes prefixes, never picks a different Excel epoch base. Per BL Blueprint §8.8 the canonical Excel serial epoch base is **`1899-12-30`** (NOT `1900-01-01` — active use of `1900-01-01` is forbidden); the load-bearing acceptance test is `parse_date(45000, DatePolicy.default()) → date(2023, 3, 15)`. Per BL Blueprint §8.4 the canonical preserved scope is **13 format groups** (NOT 6 — listing only 6 in any active Services context is a regression). Suspicious-serial column (median_year < 1970, F-039) surfaces a confirmation/warning result via BL — Services NEVER silently converts suspicious serial columns; Application Service attaches the warning to `ImportReport` and the wizard / UI handles user confirmation.

**Forbidden**:
- ❌ `from modules import database; database.get_connection(); conn.execute("BEGIN IMMEDIATE")`.
- ❌ Raw SQL.
- ❌ `cases_db._ALLOWED_CASE_FIELDS` private import (Manifest §6 anti-pattern).
- ❌ Backup mechanics inline (Database contract owns).
- ❌ Validation re-implementation (BL owns).
- ❌ Excel parsing (parser service owns).
- ❌ **Hardcoded date prefix lists** (`"Due:"`, `"NEW DEADLINE:"`, `"Renewal Date:"` etc.) as parser constants in Services modules — these belong to `DatePolicy.input_prefixes` per BL Blueprint §8.4a + Configuration Blueprint §5.10.1 / `date.input_prefixes`. Adding a locale prefix is a Configuration data change, NOT a Services code change.
- ❌ **Excel epoch base `1900-01-01`** in any active Services text — canonical base is `1899-12-30` per BL Blueprint §8.8 / Batch 6.5 / RCG-005 / F-019. Active `1900-01-01` use silently corrupts every Excel-imported deadline by 2 days.
- ❌ Listing only 6 date formats as the full preserved scope — canonical scope is 13 format groups per BL Blueprint §8.4 / Batch 6 / RCG-005 / F-024.
- ❌ Services-side date parsing implementations — parsing is delegated to `business_logic.dates.parse_date(value, policy)` (per BL Blueprint §8 + §13.1).
- ❌ Silent conversion of suspicious serial columns — F-039 confirmation flow runs through BL warning + UI confirmation, NOT silent fallback.

**Acceptance**:
- [ ] Test: commit_import with 1 invalid row ⇒ entire transaction rollback، zero rows persist (CR-01).
- [ ] Test: backup primary fails ⇒ Database fallback succeeds ⇒ import proceeds.
- [ ] Test: backup primary + fallback both fail ⇒ BackupRequiredError ⇒ import aborts.
- [ ] Test: cancel mid-batch ⇒ ROLLBACK، (0,0,0,0).
- [ ] Test: zero rows committed but deferred date columns exist ⇒ column_meta updated (IW-01).
- [ ] Test: IMPORT_COMPLETED event publishes after commit, NOT before.
- [ ] Static: لا BEGIN/COMMIT strings in this Service.

### 6.6 NotificationCycleService

**Purpose**: orchestrates the deadline notification cycle — replaces logic.run_check_cycle's orchestration role (BL keeps the rules, Service owns the flow).

**Use cases owned**:
- `run_cycle(trigger: CycleTrigger, context: IdentityContext) → CycleResult`
- `run_manual_cycle(context: IdentityContext) → CycleResult` (UI-triggered)
- `reset_daily(context: IdentityContext) → ResetResult` (midnight)

**Orchestration pattern (run_cycle)** (canonical names per Batch 8 — DeadLetterDisposition naming + EXPIRED dedup distinction):
1. Acquire cycle lock (non-blocking — F-31 lock snapshot pattern preserved at adapter level).
   - If failed acquire ⇒ skip (Batch 07 / Snake.md 6.9 preserved).
2. Snapshot policy: `policy = policy_provider.get_notification_policy(scope=SYSTEM_SCOPE)`.
3. Snapshot date: `current_date = clock.today()`.
4. Drain dead-letter eligible: `dl_batch = dead_letter_service.pop_eligible(now=clock.now())`.
5. Query eligible cases: `eligible = cases_repository.find_due_for_check(scope, current_date)`.
6. For each case (same-cycle idempotency: case_ids already added to `cycle_context.added_ids` short-circuit per BL §9.11; H-2 invariant preserved across `dl_batch` + `eligible` lists):
   - status_result = BL.classify(CaseDeadlineInput(case, current_date, policy.thresholds))
   - decision = BL.decide_notification(NotificationDecisionInput(case, status_result, policy.notification, cycle_context))  # BL applies the canonical 5-step evaluation order per BL Blueprint §9.11: SAFE/NA → policy.notify_expired==False short-circuit → §9.11 cycle dedup (`added_ids`) → EXPIRED-with-NOTIFY_EXPIRED notify (notified_today IGNORED) → DANGER/WARNING daily-dedup branch using `notified_today` per `policy.repeat_notifications`. EXPIRED with NOTIFY_EXPIRED=True is **NOT** suppressed by `notified_today` — daily dedup applies only to DANGER/WARNING.
   - If decision.should_notify:
     - Call mark-notified via Repository: `mark_result = cases_repository.mark_notified_batch([case_id], current_date)` (F-011 BL atomicity preserved at Repository).
     - If mark_result.success:
       - dispatch_result = notification_dispatcher.dispatch(NotificationRequest(case, status_result, decision.reason)).
       - If dispatch_result.failed:
         - disposition = BL.classify_dead_letter(DeadLetterDecisionInput(case_id, dispatch_result.failure_category, attempt_count, ...))  # canonical BL output type = `DeadLetterDisposition` (per BL Blueprint §14.4 / RCG-005 / F-023).
         - If disposition.action == DeadLetterDispositionAction.RETRY_REQUESTED: dead_letter_service.enqueue(case_id, disposition.next_attempt_after, disposition.reason_code).  # canonical BL value = `RETRY_REQUESTED` (per BL Blueprint §14.5).
         - If disposition.action == DeadLetterDispositionAction.GIVE_UP: dead_letter_service.expire(case_id, disposition.reason_code).  # remove from queue if present; do NOT re-enqueue.
         - If disposition.action == DeadLetterDispositionAction.LOG_ONLY: log + no queue mutation.
       - else: nothing — already marked.
     - else (mark failed): disposition = BL.classify_dead_letter(...) → enqueue / expire / log_only per the disposition action.
   - On successful dispatch: Service mutates Service-side `cycle_context.added_ids.add(case.id)` for next per-case eval (BL receives an immutable snapshot per call; BL never mutates).
7. event_publisher.publish(CYCLE_COMPLETED, payload, after_commit=True for state-changing events; immediate for diagnostic — see Blueprint §6.3 / §6.4).
8. Release lock.
9. Return `CycleResult(notified_count, dead_letter_count, errors)`.

**Behavioral guarantees preserved (Batch 8 explicit dedup-model alignment)**:
- Single concurrent cycle (lock + non-blocking acquire).
- BL owns classification + decision + dead-letter domain disposition.
- Repository owns mark-notified atomicity (F-011 BL).
- DeadLetterService owns queue lifecycle (Services).
- Database owns DeadLetter persistence (separate concern).
- **Three-concept dedup model** (per BL Blueprint §9.7 / §9.11 / Batch 6 / RCG-006 / F-025 — Services preserves the boundary):
  1. **Daily-notification dedup** (`notified_today: bool` from Repository — calendar-day scope) — applies to DANGER / WARNING per `policy.repeat_notifications`; **NOT** to EXPIRED-with-`policy.notify_expired==True` (audit-pinned 2026-04-19 unlimited-nag contract; `notified_today=True` MUST NOT suppress EXPIRED).
  2. **Same-cycle idempotency** (`cycle_context.added_ids: frozenset[int]` — per-run scope; expires at end-of-cycle) — applies UNIFORMLY to ALL cases including EXPIRED (H-2 invariant — prevents double-emission of the same case_id within a single cycle when dead-letter retry path and main loop both surface the same case).
  3. **Other dedups** (UI duplicate-row prevention; dispatch retry dedup; event idempotency_key) — owned by UI / Communication / Cross-Cutting Eventing, NOT by Services notification logic.
- BL.decide_notification owns the rule application — Services never special-cases EXPIRED, never short-circuits BL, never applies `notified_today` to EXPIRED-with-NOTIFY_EXPIRED.
- No double notification (mark-notified before dispatch + Repository atomicity).
- No silent loss (dead-letter on dispatch OR mark failure with canonical `DeadLetterDisposition`).
- Event publication post-commit for state-changing events; immediate for diagnostic events (per Blueprint §6.3 / §6.4).

**Forbidden**:
- ❌ Direct PyQt / QDialog calls (uses NotificationDispatcher port).
- ❌ BL rule logic.
- ❌ Direct cases_db.mark_notified_batch import (uses Repository contract).
- ❌ Direct dead_letter SQL (uses DeadLetterService).
- ❌ `date.today()` (uses ClockProvider).

**Acceptance**:
- [ ] Test: 2 concurrent triggers ⇒ second skips immediately.
- [ ] Test: dispatch fails ⇒ dead-letter enqueued, queue persistence requested.
- [ ] Test: mark-notified fails ⇒ dead-letter enqueued, no dispatch attempted.
- [ ] Test: EXPIRED case ⇒ notified every cycle (BL rule preserved).
- [ ] Test: DANGER/WARNING case in same cycle as dead-letter retry ⇒ no duplicate dispatch (H-2 dedup).

### 6.7 SettingsAwarePolicyProvider

**Purpose**: bridge between Configuration's typed policies and Application Service consumption — replaces scattered `settings_db.get_int(...)` calls.

**Decision (final)**: Services-owned helper. Application Services consume directly. NOT a Configuration responsibility (Configuration owns ConfigStore; this wraps it for Services convenience).

**Public API**:
- `get_threshold_policy(scope) → ThresholdPolicy` (frozen dataclass with alert_days, danger_days, generation).
- `get_notification_policy(scope) → NotificationPolicy` (notify_expired, repeat_notifications, quiet_hours, generation).
- `get_validation_policy(scope) → ValidationPolicy` (date_format, deadline_required, etc., generation).
- `get_import_policy(scope) → ImportPolicy` (batch_size, max_rows, memory_budget, generation).
- `get_retention_policy(scope) → RetentionPolicy` (soft_delete_days, history_days, backup_count, generation).

**Construction**:
- Built at boot by Lifecycle: `policy_provider = SettingsAwarePolicyProvider(config_store=config_store)`.
- Injected into every Application Service constructor.

**Behavioral guarantees preserved**:
- Threshold cache freshness (M-01 — generation awareness preserved).
- Per-scope policies (F-005 / F-006 — scope-aware).
- No direct `app_config` / `settings_db` reads in Services (Manifest §4.5 + Configuration future §6).

**Forbidden**:
- ❌ Direct `from utils import app_config / settings_db` inside Services.
- ❌ Mutable cached policy (always returns frozen dataclass).
- ❌ Hidden generation drift (policy returned must include generation; caller compares for stale-detection).

**Acceptance**:
- [ ] Test: policy_provider.get_threshold_policy(scope) returns frozen dataclass.
- [ ] Test: settings change ⇒ next call returns fresh snapshot with new generation.
- [ ] Static check: zero `from utils import app_config|settings_db|setting_keys|local_settings|secret_store` in Services modules.

### 6.8 MaintenanceService

**Purpose**: orchestrates background maintenance jobs — replaces scheduler.py's inline implementations.

**Use cases owned**:
- `run_auto_backup(context: IdentityContext) → BackupResult`
- `run_history_cleanup(context: IdentityContext) → CleanupResult`
- `run_purge_deletions(context: IdentityContext) → PurgeResult`
- `run_db_optimize(context: IdentityContext) → OptimizeResult`
- `run_disk_usage_check(context: IdentityContext) → DiskCheckResult`
- `run_staging_cleanup(context: IdentityContext) → StagingCleanupResult`
- `run_change_log_heartbeat(context: IdentityContext) → HeartbeatResult` (publishes trigger; Communication owns transport)

**Orchestration patterns**:
- **run_auto_backup**: requests Database.create_backup(stamp=clock.utc_filename_stamp(), retention=policy.backup_retention) → returns BackupResult.
  - On success: Database publishes BACKUP_CREATED event; Service requests secondary copy via Database contract.
  - R3-5 backup write_lock prohibition: enforced at Database contract level (Database owns the contract; Services trusts).
- **run_purge_deletions**: coordinates a scoped purge operation. The Database transaction is atomic ONLY for DB rows — filesystem deletion happens OUTSIDE the transaction, coordinated by Services through FileService. A per-purge-run coordination lock (NOT a global write_lock) guards the operation against concurrent purges:
  ```
  with maintenance_coordinator.purge_run_lock():            # scoped, per-purge coordination boundary
      # Phase A: DB-row purge — atomic at Database transaction level
      with database.purge_transaction() as txn:             # atomic for DB rows ONLY
          purged_ids = txn.purge_old_deletions(retention=policy.soft_delete_days)
          # Transaction commits here; DB rows are gone.

      # Phase B: filesystem deletion — coordinated by Services, NOT inside DB transaction
      delete_results = file_service.delete_case_folders(purged_ids)

  # Phase C: mandatory reconciliation — handles any DB/filesystem mismatch from Phase A↔B gap
  reconciliation_result = reconciler.reconcile_orphan_folders()
  # Publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1; Batch 19F split) for any surviving orphans (folder remains after row purge,
  # OR folder gone but row was not purged this run).
  event_publisher.publish(DELETIONS_PURGED, purged_ids, after_commit=True)
  ```
  > **NOT a single ACID transaction across DB + filesystem.** A crash between Phase A commit and Phase B completion is intentionally tolerated and recovered by reconciliation (Phase C). This is required because filesystem operations are not transactional and cannot participate in the Database transaction.
- **run_disk_usage_check**: queries disk via OS contract; computes state machine (20% WARN / 5% CRITICAL); publishes DB_HEALTH_DEGRADED on transition.

**Behavioral guarantees preserved**:
- R3-5 backup WAL contract (Database owns, Services requests).
- F-015 120s backup timeout (Database owns).
- F-003 explicit close (Database owns).
- Issue 012 UTC backup filenames (UTC stamp via ClockProvider).
- R4-14 secondary backup + R7-2 retention.
- Patch 1 #20 + F-014 behavioral intent preserved as: **DB-row atomic purge inside a Database transaction** + **Services-coordinated filesystem deletion outside the transaction** + **mandatory reconciliation** to handle any DB/filesystem mismatch (NOT a single ACID transaction across DB + filesystem; NOT a global write_lock).
- error.md #28 disk threshold state machine.
- F-004 background history cleanup (worker pool, NOT main thread).
- R5-4 change_log heartbeat trigger (Service publishes; Communication owns transport — Manifest §4.3 split).

**Forbidden**:
- ❌ Direct `sqlite3.connect(...).backup(...)` calls.
- ❌ Direct `from server import rpc_app; rpc_app.record_change(...)` (Manifest §6 anti-pattern + Manifest §4.3 split).
- ❌ Direct `from utils import app_config` for backup paths.
- ❌ Inline retention policy logic (consumes typed policy).

**Acceptance**:
- [ ] Test: run_auto_backup invokes Database.create_backup with UTC stamp.
- [ ] Test: backup primary fails ⇒ Database fallback engaged ⇒ secondary copy requested.
- [ ] Test: run_purge_deletions ⇒ DB-row purge atomic at the Database transaction level; folder deletion completes via FileService coordination OUTSIDE the DB transaction; reconciliation publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1, Batch 19F split) for any surviving orphans.
- [ ] Test: simulated crash between DB-row purge commit and folder deletion ⇒ reconciliation on next run cleans up the orphan folder and publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1, Batch 19F split).
- [ ] Test: heartbeat trigger published; Communication subscriber records it.

### 6.9 DeadLetterService

**Purpose**: owns dead-letter queue lifecycle — extracts the queue concern out of BL (current logic.py violation).

**Public API**:
- `enqueue(case_id: int, retry_after: datetime, reason: str) → None`
- `pop_eligible(now: datetime, max_batch: int) → list[DeadLetterEntry]`
- `confirm_delivered(case_id: int) → None` (removes from persistence)
- `clear_all() → None` (midnight reset)
- `hydrate() → None` (boot-time load from Database)
- `count() → int`
- `inspect() → list[DeadLetterEntry]` (operator/diagnostics)

**Construction**:
- Built at boot by Lifecycle: `dead_letter_service = DeadLetterService(repository=dead_letter_repository, capacity=policy.dead_letter_max)`.
- Injected into NotificationCycleService.

**Behavioral guarantees preserved**:
- Bounded queue (DEAD_LETTER_MAX configurable).
- Partial-fill on near-capacity (HI-3 — keep what fits, log overflow, NOT drop entire batch).
- In-memory + persistent (Database owns rows; Service owns lifecycle).
- Hydration on boot.
- Delivery confirmation removal (CLI-06 — only confirmed ids removed from persistence).
- Atomic daily reset (Service triggers; clears in-memory; Database clears persistence).
- LGC-01 persist serialization (Database contract handles concurrency at storage layer).
- Restart-safe (queue survives process restart).

**Forbidden**:
- ❌ Inside BL: `_dead_letter` global, set/list mutation, persist functions, hydrate functions, raw SQL — all moved out to this Service.
- ❌ Raw SQL inside DeadLetterService (uses Database repository contract).
- ❌ Direct database connection access.

**Acceptance**:
- [ ] Test: enqueue beyond capacity ⇒ partial fill, WARN log, no batch drop (HI-3).
- [ ] Test: pop_eligible returns only entries with retry_after <= now.
- [ ] Test: confirm_delivered removes from persistence (CLI-06 confirmed-removal preserved).
- [ ] Test: hydrate on boot loads persisted entries; idempotent (second call no-op).
- [ ] Test: clear_all wipes in-memory + persistence.
- [ ] Test: process restart ⇒ queue restored from Database.
- [ ] Static check: zero raw SQL in DeadLetterService body.
- [ ] Static check: zero dead-letter state in BL modules.

### 6.10 FileService

**Purpose**: file operation orchestration — replaces direct file_manager imports across Services.

**Public API**:
- `copy_logo(case_id, src_path) → CopyResult`
- `copy_attachment(case_id, subfolder, src_path) → CopyResult`
- `copy_general_files(case_id, src_paths) → list[CopyResult]`
- `delete_case_folder(case_id) → DeleteResult`
- `delete_orphans(file_paths) → DeleteResult` (compensating)
- `get_case_folder(case_id) → Path`
- `cleanup_orphaned_folders(known_ids) → CleanupResult` (called by reconciliation)

**Construction**:
- Built at boot: `file_service = FileService(file_safety=path_safety_primitive, root=files_root_provider)`.
- Injected into CaseApplicationService and MaintenanceService.

**Behavioral guarantees preserved**:
- FM-01 folder cache + lock + FB-002 invalidation.
- Issue 011 case-insensitive cache key.
- Issue 016 SMB retry (3 × exponential).
- CLI-12 / BUG-07 / FM-02 atomic copy (tmp + replace + retry).
- BUG-08 path containment.
- Filename sanitization (delegated to File Safety primitive — Manifest §4.6 / §4.18).
- Bounded probe (Batch 08 / Snake.md 7.21).
- F-14 file count limit.
- F-028 5-min age guard (cleanup race).
- ctime preference + verify folder gone.

**Forbidden**:
- ❌ Direct os.path operations bypassing File Safety primitive.
- ❌ Direct DB writes (file_manager has no DB access — role model preserved).
- ❌ Hardcoded paths (uses files_root provider).

**Acceptance**:
- [ ] Test: copy_logo with locked target ⇒ retry succeeds (Issue 016).
- [ ] Test: delete_case_folder ⇒ folder removed + cache invalidated (FB-002).
- [ ] Test: cleanup_orphaned_folders skips folders < 5 min old (F-028).
- [ ] Static: File Safety primitive used for all path operations.

### 6.11 UploadStagingService

**Purpose**: file staging orchestration — extracts orchestration from utils/upload_staging.py while keeping primitives in File Safety.

**Public API**:
- `stage_for_upload(local_path, progress_callback=None) → StagedPath`
- `cleanup_staged(staged_path, timeout=5.0) → CleanupResult`
- `cleanup_staged_async(staged_path, timeout=5.0) → None`
- `cleanup_orphans() → CleanupResult` — **no per-call parameter**; threshold sourced exclusively from `staging_config.max_upload_duration_seconds` (per §13.19 Configuration-tunable enforcement). Decision rule per §13.11 + §13.19. Lifecycle composition root maps `RetentionPolicy.staging_max_age_seconds` (Configuration setting key) → `StagingConfig.max_upload_duration_seconds` at construction.
- `probe_share_access(unc_root, timeout=5.0) → ShareProbeResult`
- `is_already_staged(path) → bool`
- `read_state(folder) → StagingState` (per §13.19 — returns one of `PENDING / ACTIVE / COMMITTING / COMPLETED / ORPHANED`; returns `ORPHANED` if state file missing or unreadable)
- `transition_state(folder, new_state) → None` (per §13.19 — atomic via `.state.tmp` + `os.replace`)

**Construction**:
- Built at boot: `staging_service = UploadStagingService(file_safety=path_safety, share_config=share_config_provider, staging_config=staging_config)`.
- `staging_config` per §13.19 carries `max_upload_duration_seconds` (default 3600s = 1h hard-timeout floor) + `heartbeat_threshold_seconds` (default 60s fast-path) + `heartbeat_interval_seconds` (default 15s).
- Consumed by Communication (api_client) via injected port.
- Consumed by ImportApplicationService for excel wizard staging.
- Consumed by MaintenanceService.run_staging_cleanup.

**Behavioral guarantees preserved**:
- Phase 4 atomic quarantine.
- F-011 heartbeat-protected lock marker (KNOWN LIMITATION + tripwire — preserved as **fast-path mitigation** per Manifest §4.9; the active-upload deletion-race **correctness invariant** is enforced by §13.19 state-file + hard-timeout layers, NOT by heartbeat alone).
- F-009 wall-clock + grace + flag.
- UPLD-02 SMB retry + pending orphans + age-gate.
- F-010 bounded recovery probe.
- Stat-based existence (2026-04-23).
- Two-phase probe + classified exceptions.
- Filename sanitization + path containment (via File Safety).
- F-013 _run_with_timeout.
- Async cleanup pool.
- winerror-first classification (with non-English fallback tripwire preserved).
- **Active-upload deletion-race correctness invariant** (§13.19 — Batch 19E / FC-0003): cleanup_orphans CANNOT delete an active upload regardless of heartbeat liveness; enforced by state-file gate + hard-timeout floor.

**Forbidden**:
- ❌ Direct os.rename without atomic rename helper.
- ❌ Direct os.path operations bypassing File Safety.
- ❌ Hardcoded share paths (uses share_config provider).
- ❌ `cleanup_orphans` decision based on heartbeat staleness alone (per §13.19 — MUST consult state file AND hard-timeout AND heartbeat threshold; ALL three gates).
- ❌ Hardcoded `MAX_UPLOAD_DURATION` (must be Configuration-tunable per §13.19.5 static check).
- ❌ `cleanup_orphans(max_age_seconds=...)` per-call parameter override — no such parameter exists in the canonical signature (per §13.19). The threshold is supplied to `UploadStagingService` at construction time via `staging_config.max_upload_duration_seconds`; no per-call override path is permitted. This forbid prevents drift back to the pre-Batch-19E pattern that allowed callers to bypass the Configuration-tunable enforcement rule.

**Open question (per §28)**: final ownership split between Services & Jobs vs Communication vs File Safety primitive — Manifest §4.9 marks this as "يَحتاج تأكيد".

**Acceptance**:
- [ ] Test: stage_for_upload during cleanup_orphans ⇒ heartbeat fast-path protects active upload (Manifest §4.9 mitigation behavior).
- [ ] Test (§13.19): cleanup_orphans during stage_for_upload with heartbeat thread KILLED at t=30s of a 100s upload ⇒ folder NOT deleted at t=65s; protected by state-file + hard-timeout (correctness invariant).
- [ ] Test: SMB transient failure ⇒ retry succeeds within 3 attempts (UPLD-02).
- [ ] Test: probe with unreachable share ⇒ ShareUnreachableError raised, NOT silent.
- [ ] Test: cleanup_staged on unreachable share ⇒ timeout enforced (F-013).
- [ ] Test: state-file transitions are atomic per §13.19.3 (concurrent reader sees old or new state, never partial).

### 6.12 How UI calls Application Services

```
UI form / wizard / table
  ↓ (calls)
Application Service (CaseApplicationService.create_case / etc.)
  ↓
BL pure functions + Database Repository + Configuration policy provider + Audit + Event publisher
```

**Rules**:
- UI **does NOT** import: cases_db، history_db، column_meta_db، logic، event_bus، settings_db.
- UI **does NOT** call BL pure functions directly (Application Service mediates).
- UI **calls** Application Service methods only.
- UI **provides** IdentityContext (resolved at request boundary).
- UI **subscribes** to events via Eventing primitive (NOT direct Service callbacks).

### 6.13 How Communication calls Application Services

```
RPC endpoint (server.rpc_app)
  ↓ (delegates)
Application Service
  ↓
BL + Repository + Config + Audit + Event
```

**Rules**:
- Communication endpoints are thin wrappers that:
  1. Authenticate (Communication owns).
  2. Resolve IdentityContext (Communication injects user/ip/scope per Configuration future §11).
  3. Deserialize input.
  4. Call Application Service.
  5. Serialize output.
- Communication **does NOT** call BL directly.
- Communication **does NOT** call Repository directly.
- Communication **does NOT** own use-case orchestration.

### 6.14 How Services & Jobs call Application Services

```
scheduler tick / manual trigger / job runner
  ↓
Application Service (NotificationCycleService.run_cycle / MaintenanceService.run_auto_backup / etc.)
  ↓
BL + Repository + Config + Audit + Event
```

**Rules**:
- scheduler is thin: invokes Application Service via JobRegistry callable.
- scheduler **does NOT** contain orchestration logic.
- Other Application Services may compose other Application Services (sparingly — flag as smell if too deep).

### 6.15 Acceptance for Application Services boundary

- [ ] Static check: zero `from PyQt6` in Services modules (only NotificationDisplayAdapter implementation in UI).
- [ ] Static check: zero `from server` in Services modules.
- [ ] Static check: zero `conn.execute("BEGIN")` / raw SQL in Services modules.
- [ ] Static check: zero BL rule re-implementation (CI tool diffs Services source against BL function names; flags duplication).
- [ ] Static check: zero `from utils import app_config|settings_db|setting_keys|local_settings|secret_store` in Services.
- [ ] Static check: zero `date.today()` / `time.time()` for business decisions in Services (uses ClockProvider).
- [ ] Test suite: each Application Service has full-flow integration test (Repository read → BL evaluate → Repository write).
- [ ] Test suite: each Application Service has BL-mock test (mocks BL, verifies orchestration calls).
- [ ] Test suite: each Application Service has Repository-mock test (mocks Repository, verifies BL is called).

---

## 7. Scheduler / Job Architecture

### 7.1 Scheduler abstraction (final)

**Decision**: scheduler is consumed via a **Scheduler port**, NOT direct APScheduler imports in Services core. APScheduler is one possible adapter implementation.

**Rationale**:
- Manifest §7.1 explicitly leaves "APScheduler vs alternatives" open ⇒ port abstraction is the only design that respects this.
- Current weakness: "لو scheduler library يَتَغَيَّر → wholesale rewrite" — port resolves this.
- Adapter swap test: in-memory test scheduler ⇒ all jobs invoke correctly without APScheduler.

**Port surface (conceptual)**:
```
SchedulerPort:
    register_job(job: JobDescriptor) → None
    start() → None
    stop(timeout_seconds: float) → ShutdownReport
    pause_job(job_id) / resume_job(job_id) → None
    trigger_now(job_id) → None
    list_jobs() → list[JobStatus]
```

**Adapter responsibility**:
- Translates port calls to underlying library.
- Forwards exceptions to Sentry (preserved Batch 07 / Snake.md 6.7).
- Owns library-specific listener wiring.
- Owns library-specific reschedule / misfire mechanics.

### 7.2 JobRegistry (declarative jobs)

**Decision**: jobs are **declared** via JobRegistry, NOT hardcoded in scheduler.start().

**Rationale**:
- Current weakness: 9-job topology hardcoded in scheduler.start() (lines 1157-1359) ⇒ adding job = code change in scheduler + tests.
- Declarative registry: each job declares id, trigger, role-restriction, IdentityContext source, retry, overlap policy, callable.

**JobDescriptor (conceptual)**:
```
@dataclass(frozen=True)
class JobDescriptor:
    job_id: str                                   # unique identifier
    trigger: JobTrigger                           # IntervalTrigger / CronTrigger / OneShotTrigger
    callable_ref: str                             # 'services.maintenance.run_auto_backup' (importable path)
    role_restriction: RoleRestriction             # ANY | SERVER_ONLY | STANDALONE_ONLY | CLIENT_FORBIDDEN
    identity_source: IdentitySource               # SYSTEM (default for jobs) | NONE
    overlap_policy: OverlapPolicy                 # SKIP | QUEUE | SERIALIZE
    retry_policy: RetryPolicySpec                 # references Reliability primitive policy
    misfire_grace_seconds: int                    # default 300 (F-019)
    max_instances: int = 1
    coalesce: bool = True
    description: str = ''
```

**Registration**:
- At boot, Lifecycle invokes `job_registry.load_default_jobs()` → list of declared jobs.
- Each job's `callable_ref` resolved to function pointer at registration.
- Scheduler adapter receives the registry and registers each job.

### 7.3 Job topology (preserved use cases — declarative form)

The 9 current jobs become declarative entries:

| job_id | trigger | callable | role | identity | overlap |
|--------|---------|----------|------|----------|---------|
| check_cycle | IntervalTrigger(CHECK_INTERVAL min) | NotificationCycleService.run_cycle | SERVER_OR_STANDALONE | SYSTEM | SKIP |
| midnight_reset | CronTrigger(00:05 local) | NotificationCycleService.reset_daily | SERVER_OR_STANDALONE | SYSTEM | SKIP |
| notify_startup | OneShotTrigger(boot+N seconds, dedup per-day) | NotificationCycleService.startup_notification | SERVER_OR_STANDALONE | SYSTEM | SKIP |
| auto_backup | IntervalTrigger(6h) | MaintenanceService.run_auto_backup | SERVER_OR_STANDALONE | SYSTEM | SKIP |
| db_optimize | IntervalTrigger(7d) | MaintenanceService.run_db_optimize | SERVER_OR_STANDALONE | SYSTEM | SKIP |
| history_cleanup | IntervalTrigger(24h) | MaintenanceService.run_history_cleanup | SERVER_OR_STANDALONE | SYSTEM | SKIP |
| purge_deletions | IntervalTrigger(24h) | MaintenanceService.run_purge_deletions | SERVER_OR_STANDALONE | SYSTEM | SKIP |
| disk_usage_check | IntervalTrigger(24h) | MaintenanceService.run_disk_usage_check | SERVER_OR_STANDALONE | SYSTEM | SKIP |
| change_log_heartbeat | IntervalTrigger(5min) | MaintenanceService.run_change_log_heartbeat | SERVER_ONLY | SYSTEM | SKIP |
| staging_cleanup | IntervalTrigger(24h) | MaintenanceService.run_staging_cleanup | SERVER_OR_STANDALONE | SYSTEM | SKIP |
| health_check | IntervalTrigger(60min) | MaintenanceService.run_health_check | SERVER_OR_STANDALONE | SYSTEM | SKIP |

**Behavioral guarantees preserved**:
- `change_log_heartbeat` is SERVER_ONLY (clients have no rpc_app to update).
- `check_cycle` overlap = SKIP (preserves Batch 07 / Snake.md 6.9 non-blocking guard).
- `midnight_reset` publishes trigger (preserves F-12 main-thread execution).
- `notify_startup` per-day dedup (preserves Batch 07 / Snake.md 6.10 latch).
- All jobs use SYSTEM identity (no scope leakage from active UI scope).

### 7.4 Role-based jobs (final)

**Decision**: jobs declare `role_restriction`. Scheduler adapter at boot consults Configuration to determine current role and **skips registration** of jobs not allowed for the role.

**Rules**:
- `CLIENT_FORBIDDEN` jobs MUST NOT register on client mode (e.g., check_cycle، purge_deletions، auto_backup — server owns the data).
- `SERVER_ONLY` jobs register only on server mode.
- `STANDALONE_ONLY` jobs register only on standalone mode (rare).
- `ANY` jobs register everywhere.

**Acceptance**:
- [ ] Test: client mode boot ⇒ no data-mutating jobs registered.
- [ ] Test: server mode boot ⇒ all server-jobs registered.
- [ ] Test: standalone boot ⇒ all jobs except SERVER_ONLY registered.

### 7.5 SYSTEM IdentityContext for internal jobs (canonical — Batch 8 / Batch 7 alignment)

**Decision**: every internal job receives an explicit `SYSTEM` `IdentityContext` at invocation. Jobs do NOT read "active scope" or "current user" implicit globals; jobs do NOT read ContextVars as authority.

**Construction (canonical per Configuration §6.4.3 + Blueprint §8.5)**:
- Lifecycle constructs the SYSTEM identity via `IdentityContext.from_system(scope, job_name, run_id)` (or equivalent factory in `IdentityContextProvider`) at job invocation:
  ```
  identity_ctx = IdentityContext(
      actor='SYSTEM',
      actor_kind=ActorKind.SCHEDULER,    # or ActorKind.SYSTEM / ActorKind.MAINTENANCE per job
      scope=resolved_scope,
      ip=None,
      request_id=f'system:{job_name}:{run_id}',
      correlation_id=f'system:{job_name}:{run_id}',
      role=current_role,
      token_id=None,
      source=IdentitySource.scheduler,    # or IdentitySource.system
  )
  ```
- JobRegistry passes the context to the callable: `callable(context=identity_ctx)`.
- Application Service derives `AuditContext` via `AuditContext.from_identity(identity_ctx, operation=...)` for audit-bearing writes (per Database §6.5 + §12.1.8 + Configuration §8a.4).

**Behavioral guarantee preserved**:
- Audit rows for system operations have explicit `actor='SYSTEM'` and `actor_kind=ActorKind.SCHEDULER` (or `SYSTEM` / `MAINTENANCE`); the `actor_kind` field disambiguates SYSTEM-vs-USER actors in audit reports.
- `request_id` and `correlation_id` are deterministic (`system:<job-name>:<run-id>`) for traceability and Logging correlation; they satisfy the "non-empty required" validation rule per Configuration §6.4.1.
- لا scope leakage from UI session into background job.
- لا ContextVar reads as authority — identity flows by explicit parameter.

**Acceptance**:
- [ ] Test: internal job ⇒ audit row has `actor='SYSTEM'` + `actor_kind=ActorKind.SCHEDULER` (NOT real user; NOT `actor_kind=USER`).
- [ ] Test: scope-aware operation in job ⇒ scope explicitly resolved per-call (NOT inherited from UI thread / ContextVar).
- [ ] Test: SYSTEM `request_id` + `correlation_id` are deterministic strings of form `system:<job-name>:<run-id>`.
- [ ] Static check: zero `IdentityContext(user=...)` constructor usages in Services code (only the canonical `IdentityContext(actor=..., actor_kind=..., correlation_id=..., request_id=..., ...)` form is allowed).

### 7.6 Job overlap prevention

**Decision**: each job declares `overlap_policy`. Scheduler adapter enforces.

**Policies**:
- `SKIP`: if previous instance running, skip this trigger (current default — preserves Batch 07 / Snake.md 6.9).
- `QUEUE`: queue this trigger for after current finishes (rarely needed).
- `SERIALIZE`: serial via lock (current F-31 lock snapshot pattern).

**Implementation note**: F-31 lock snapshot pattern (snapshot lock locally, refuse re-init while running) is preserved at adapter level — Services core does not re-implement.

### 7.7 Manual trigger vs scheduled trigger

**Decision**: manual triggers go through SchedulerPort.trigger_now(job_id) AND include the same idempotency / overlap protection.

**Rationale**: current pattern (UI calls scheduler-internal method) is fragile. Single entry point ensures consistency.

### 7.8 Job cancellation/drain

**Decision**: every long-running job MUST accept a CancellationToken. Drain-on-shutdown is bounded.

**Cancellation contract**:
- JobDescriptor declares `supports_cancellation: bool = True` (default; set False with explicit reason).
- Scheduler.stop() iterates running jobs, signals cancellation, waits up to bounded time.

**Bounded drain**:
- Default shutdown timeout: 10 seconds (preserves current scheduler 10s timeout).
- Per-job override allowed via JobDescriptor.shutdown_timeout_seconds.
- After timeout: scheduler logs WARNING per still-running job; daemon thread mechanism kills on process exit.

**Acceptance**:
- [ ] Test: shutdown signaled mid-cycle ⇒ cycle exits within bounded time, transaction rolls back.
- [ ] Test: long-running import shutdown ⇒ ROLLBACK + (0,0,0,0) preserved (CR-01).
- [ ] Static check: every JobDescriptor with long-running callable declares supports_cancellation=True.

### 7.9 Retry / backoff via Cross-Cutting Reliability primitives (canonical — Batch 8 / Batch 6 / RCG-005 / F-023 alignment)

**Decision**: operational retry/backoff state machines + circuit-breaker state + timeout enforcement + operational `FailureClassifier` are **Cross-Cutting Reliability primitives** owned by Cross-Cutting Primitives (per Cross-Cutting Architecture §11–§17 + Manifest §4.2). Services consumes them via injected ports; Services NEVER re-implements them.

**Cross-Cutting owns (Services consumes — does NOT redefine)**:
- `RetryPolicy` (typed policy: `max_attempts`, `backoff`, `retryable_categories`, `non_retryable_categories`, `bypass_breaker`, etc.).
- `RetryExecutor` (executes a callable under a `RetryPolicy`).
- `TimeoutPolicy` (named timeout values per operation).
- `CircuitBreaker` + `BreakerRegistry` (CLOSED / OPEN / HALF_OPEN state machine; per Cross-Cutting Architecture §14.3 dot-namespaced breakers like `cycle.notification`, `comm.rpc_default`, `comm.changes_poll`, etc.).
- `FailureClassifier` (Cross-Cutting Architecture §13 — operational classification: typed exception → `FailureCategory` from the canonical 16-value enum).
- `NestedRetryGuard` (prevents nested retries collapsing budgets).

**Services owns (NOT a Reliability primitive)**:
- Composition of these primitives at use-case sites (e.g., wrapping a notification dispatch with `RetryExecutor.execute(...)` against the `cycle.notification` breaker + `COMMUNICATION_REQUEST_RETRY` policy).
- Per-service domain orchestration (e.g., DeadLetterService queue lifecycle, NotificationCycleService cycle orchestration).
- Application of BL `DeadLetterDisposition` results (the *domain* disposition rule output) to the queue — Services translates domain disposition to queue actions (RETRY_REQUESTED → enqueue; GIVE_UP → expire; LOG_ONLY → log + no queue mutation).

**Stacked retry-loop pattern (Services consumer side per BL Blueprint §14.0)**:
1. Services calls a transport / IO operation (e.g., `notification_dispatcher.dispatch(...)`) wrapped in Cross-Cutting `RetryExecutor` against the appropriate `RetryPolicy`.
2. Cross-Cutting Reliability handles the **operational retry loop within one dispatch attempt** (transient retry per `RetryPolicy.max_attempts` with backoff per `RetryPolicy.backoff` until success or non-retryable category).
3. After the operational loop exhausts (or classifies as non-retryable up front), the failure becomes a *domain* event — "this notification could not be delivered".
4. Application Service constructs `DeadLetterDecisionInput` with a domain-shaped `FailureReason` (mapped from the exception class — NOT from Cross-Cutting `FailureCategory`).
5. Services calls BL `classify_dead_letter(input) → DeadLetterDisposition` for the *domain* disposition.
6. Services translates the disposition action (RETRY_REQUESTED / GIVE_UP / LOG_ONLY) to a queue action via DeadLetterService.

The two retry loops are **stacked, not duplicated**: Cross-Cutting Reliability handles operational retries within one dispatch attempt; BL `DeadLetterDisposition` decides domain-level re-queueing across cycles.

**Forbidden under future**:
- ❌ Services re-implementing `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, `NestedRetryGuard`, or operational `FailureClassifier` — these names belong to Cross-Cutting Reliability only.
- ❌ Services defining a `FailureClassifier` class — the operational `FailureClassifier` lives in Cross-Cutting (`shared_primitives/reliability/failure_classifier.py` per Cross-Cutting Blueprint §437).
- ❌ Services calling its `DeadLetterDisposition` consumer logic "Reliability classification" — the BL output is a *domain disposition rule*, not a Reliability primitive.
- ❌ `for attempt in range(...)` ad-hoc retry loops in Services — use `RetryExecutor.execute(...)` against a registered `RetryPolicy`.

**Note**: Cross-Cutting Reliability primitives are fully specified in Cross-Cutting Architecture §11–§17 + Cross-Cutting Blueprint §16–§19. Services consumes via constructor injection from Lifecycle Phase 6 (per Cross-Cutting Blueprint §3030 consumer table).

### 7.10 Observability / logging

**Decision**: scheduler adapter forwards every job lifecycle event (start / success / failure / missed) to Logging contract — NOT inline log calls scattered across job bodies.

**Events**:
- JOB_STARTED(job_id, trigger_time)
- JOB_SUCCEEDED(job_id, duration, result_summary)
- JOB_FAILED(job_id, duration, exception_class, exception_message)
- JOB_MISSED(job_id, scheduled_time, actual_time)

**Sentry forwarding preserved** (Batch 07 / Snake.md 6.7) at adapter level.

### 7.11 Failure isolation

**Decision**: one job's failure MUST NOT affect another job. Each job runs in its own try/except at adapter level.

**Behavioral guarantee preserved**: current scheduler isolates jobs via APScheduler's worker thread-per-job + try/except in run_protected_cycle. Future preserves at adapter level.

### 7.12 APScheduler decision

**Decision**: APScheduler **may remain** as the default adapter implementation, but ONLY behind the SchedulerPort. Services core has zero APScheduler imports.

**Rationale**: 
- Migration cost vs benefit unknown.
- Current weakness: APScheduler coupling = wholesale rewrite risk.
- Port abstraction resolves the risk regardless of which library backs it.

**Open Question §28**: whether to write a custom scheduler vs keep APScheduler adapter — left open pending evidence (e.g., APScheduler maintainership concerns, missing features, performance issues).

### 7.13 Acceptance for scheduler architecture

- [ ] Static check: zero `from apscheduler` imports in Services core.
- [ ] Static check: zero hardcoded job topology in scheduler module.
- [ ] Test: job registry round-trip (declare → register → trigger → execute → result).
- [ ] Test: client mode boot ⇒ CLIENT_FORBIDDEN jobs not registered.
- [ ] Test: SYSTEM IdentityContext propagated to every job callable.
- [ ] Test: overlap SKIP policy enforced (concurrent triggers → second skipped).
- [ ] Test: cancellation token honored by every long-running job.
- [ ] Test: bounded drain within shutdown timeout.
- [ ] Test: adapter swap (APScheduler → in-memory test scheduler) ⇒ all jobs still work.

---

## 8. Check Cycle / Notification Cycle Architecture

### 8.1 Trigger source

**Decision**: cycle trigger originates from one of three sources, all routed through NotificationCycleService:
1. Scheduled (scheduler tick — JobRegistry).
2. Manual UI trigger (UI → SchedulerPort.trigger_now('check_cycle') OR direct UI → NotificationCycleService.run_manual_cycle).
3. Suspend recovery (CLI-05 catch-up DATE job — preserved as a one-shot scheduled trigger).

### 8.2 Eligible-case query

**Decision**: NotificationCycleService queries Repository directly for due cases.

**Repository contract method**: `cases_repository.find_due_for_check(scope, current_date) → list[CaseRow]`.

**Rationale**:
- Preserves "DB first ← then Queue" rule from current logic.py docstring.
- Repository owns query mechanics (predicates، scope filtering، tombstone exclusion).
- Service composes BL evaluation per case.

### 8.3 Threshold/notification policy retrieval

**Decision**: cycle snapshots policy ONCE at start, passes to BL per case.

**Code shape (conceptual)**:
```
threshold_policy = policy_provider.get_threshold_policy(SYSTEM_SCOPE)
notification_policy = policy_provider.get_notification_policy(SYSTEM_SCOPE)
```

**Behavioral guarantee preserved**:
- Threshold cache freshness (M-01) — generation awareness via PolicyProvider.
- Mid-cycle policy change ⇒ does NOT affect current cycle (snapshot is immutable).

### 8.4 Current date source

**Decision**: cycle reads `current_date = clock.today()` ONCE at start. BL functions receive as injected parameter.

**Behavioral guarantee preserved**:
- Cross-midnight cycle behaves consistently (date doesn't change mid-cycle).
- Per BL future §16: ClockProvider Protocol.

### 8.5 BL classification per case

**Decision**: for each candidate case, Service calls BL.classify with injected `current_date` and `threshold_policy`.

**Code shape**:
```
status_result = business_logic.deadlines.classify(
    CaseDeadlineInput(case=case, current_date=current_date, policy=threshold_policy)
)
```

**Rules preserved**:
- BL owns NA / EXPIRED / DANGER / WARNING / SAFE classification (BL future §7).
- BL owns CR-4 clamp + CLI-07 inconsistency surfaced.
- BL is pure deterministic.

### 8.6 BL notification decision per case

**Decision**: for each classified case, Service calls BL.decide_notification with cycle_context immutable snapshot.

**Code shape**:
```
decision = business_logic.notifications.decide_notification(
    NotificationDecisionInput(
        case=case,
        status_result=status_result,
        policy=notification_policy,
        cycle_context=cycle_context,  # added_ids + dead_letter_ids snapshot
    )
)
```

**Rules preserved (BL future §9)**:
- EXPIRED unlimited (audit-pinned 2026-04-19) — preserved by BL.
- DANGER/WARNING dedup (added_ids check) — preserved by BL with cycle_context.
- ALREADY_DECIDED_IN_CYCLE for second-pass-same-case dedup.

### 8.7 Mark-notified persistence

**Decision**: Service calls Repository contract (NOT direct cases_db).

**Code shape**:
```
mark_result = cases_repository.mark_notified_batch([case_id], current_date)
```

**Behavioral guarantee preserved**:
- F-011 BL atomicity (all-or-nothing) — Repository owns; Service trusts contract.
- Mark BEFORE dispatch (prevents double notification on dispatch retry).

### 8.8 Dispatch

**Decision**: Service calls `notification_dispatcher.dispatch(NotificationRequest)` via NotificationDispatcher port (per §9).

### 8.9 Dead-letter on failure (canonical naming per Batch 8 / Issue E)

**Decision**: dispatch failure OR mark failure ⇒ Service calls BL.classify_dead_letter (per BL future §14) ⇒ Service interprets the returned `DeadLetterDisposition.action` against `DeadLetterDispositionAction.RETRY_REQUESTED` (call `dead_letter_service.enqueue`), `GIVE_UP` (call `dead_letter_service.expire`), or `LOG_ONLY` (log + no queue mutation). Operational retries within ONE dispatch attempt are handled separately by Cross-Cutting `RetryExecutor` per Architecture §7.9 stacked-loop pattern.

**Behavioral guarantee preserved**:
- Worst case = "delayed by one cycle" not "permanently missing" (current logic.py docstring invariant).
- Mark + dispatch failure semantics:
  - dispatch fails after mark succeeds → enqueue (case marked notified but user didn't see — retry next cycle).
  - mark fails → enqueue (DB unstable — retry next cycle).

### 8.10 No double notification

**Decision**: mark-notified is the source of truth. Repository's atomic mark_notified_batch returns set of newly-marked ids; only those get dispatch attempts.

**Behavioral guarantee preserved**:
- F-011 BL all-or-nothing.
- Two concurrent cycles cannot both dispatch the same case.

### 8.11 EXPIRED unlimited preserved (canonical dedup model — Batch 8 / Batch 6 / RCG-006 / F-025 alignment)

**Decision**: BL.decide_notification owns the rule. NotificationCycleService does NOT special-case EXPIRED.

**Three-concept dedup model** (Services preserves the boundary; BL applies it per BL Blueprint §9.7 + §9.11):
- **Daily-notification dedup** (`notified_today: bool` from Repository — calendar-day scope) applies to DANGER / WARNING per `policy.repeat_notifications`. It does **NOT** apply to EXPIRED-with-`policy.notify_expired==True` (audit-pinned 2026-04-19 unlimited-nag contract — `notified_today=True` MUST NOT suppress EXPIRED).
- **Same-cycle idempotency** (`cycle_context.added_ids: frozenset[int]` — per-run scope; expires at end-of-cycle) applies UNIFORMLY to ALL cases including EXPIRED. H-2 invariant — prevents double-emission within a single cycle when dead-letter retry path and main loop both surface the same case_id.
- **Other dedups** (UI duplicate-row prevention; dispatch retry dedup; event idempotency_key) are owned outside Services notification logic — by UI / Communication / Cross-Cutting Eventing.

**Forbidden under future** (Services-side):
- ❌ Suppressing EXPIRED because `notified_today == True` when `policy.notify_expired == True`.
- ❌ Wording or code that says "dedup all cases" without explicitly excluding EXPIRED from daily-dedup OR explicitly distinguishing daily-dedup from cycle-dedup.
- ❌ Conflating `notified_today` (daily) with `cycle_context.added_ids` (per-run) in any Services decision branch.
- ❌ Services-side rule logic that bypasses or duplicates BL.decide_notification.

**Cross-reference**: BL future §9 (EXPIRED unlimited audit-pinned 2026-04-19) + BL Blueprint §9.7 (decision-table contract) + §9.11 (5-step canonical evaluation order).

### 8.12 Transaction boundaries

**Decision**: 
- mark_notified_batch is its own transaction (Repository owns).
- dispatch is NOT inside a transaction (best-effort with dead-letter fallback).
- dead-letter enqueue is its own transaction (DeadLetterService → Database).

**Rationale**: dispatch is a side effect (UI/system notification), not a business-data write. Including it in a transaction would create UI-data coupling and rollback complexity.

### 8.13 Cycle overlap prevention

**Decision**: cycle lock acquired non-blocking at cycle start. Failed acquire ⇒ skip immediately (preserved Batch 07 / Snake.md 6.9).

**Implementation**: lock owned by NotificationCycleService instance. F-31 lock snapshot pattern preserved within Service implementation (snapshot lock reference locally before acquire).

### 8.14 Failure behavior

| Failure | Cycle behavior |
|---------|----------------|
| Repository query fails | Cycle aborts; circuit breaker records failure; event published |
| BL.classify raises | Per-case failure logged; cycle continues with other cases |
| BL.decide_notification raises | Per-case failure logged; case enqueued via dead-letter classifier; cycle continues |
| mark_notified_batch raises | Per-batch failure ⇒ classify_dead_letter ⇒ enqueue; cycle continues |
| dispatch raises | Per-case failure ⇒ classify_dead_letter ⇒ enqueue; cycle continues |
| Cycle lock acquire fails | Skip immediately (preserved) |
| Cancellation requested | Exit gracefully; in-progress operations complete |
| Sentry forwarding | All cycle-level failures forwarded to Sentry via Logging contract |

### 8.15 Event publication

**Events published by NotificationCycleService**:
- CYCLE_STARTED(trigger, scope, current_date)
- CYCLE_COMPLETED(notified_count, dead_letter_count, errors_count, duration)
- DEAD_LETTER_ENQUEUED(case_id, reason, retry_after) — published per enqueue
- NOTIFICATION_DISPATCHED(case_id, dispatch_target) — published per successful dispatch

**Rules**:
- Events published AFTER state changes commit (event-after-commit).
- Eventing primitive (Manifest §4.11) owns delivery mechanism.

### 8.16 Daily reset (midnight)

**Decision**: midnight reset is **published as event** (preserves F-12 main-thread requirement); main thread executes via Lifecycle adapter.

**Flow**:
1. Cron trigger fires (00:05 local — CLI-15 explicit localzone preserved).
2. NotificationCycleService.reset_daily publishes MIDNIGHT_RESET_REQUESTED event with payload.
3. Lifecycle main-thread executor receives event, invokes `cases_repository.atomic_reset_notified()` + `dead_letter_service.clear_all()`.
4. Reset chain ordering preserved (Manifest §5: atomic_reset_notified → dead_letter clear).

**Behavioral guarantee preserved**:
- F-12 main-thread atomic_reset_notified invariant.
- CLI-15 explicit localzone (cron uses localzone, NOT system default).
- Reset chain ordering atomic.

### 8.17 Acceptance for cycle architecture

- [ ] Test: full cycle integration — query → classify → decide → mark → dispatch → event published.
- [ ] Test: dispatch fails ⇒ dead-letter enqueued; next cycle drains.
- [ ] Test: mark-notified fails ⇒ dead-letter enqueued; no dispatch attempt.
- [ ] Test: EXPIRED case ⇒ notified every cycle (no dedup).
- [ ] Test: DANGER first cycle ⇒ notified; same cycle within added_ids ⇒ skipped.
- [ ] Test: 2 concurrent cycle triggers ⇒ second skips.
- [ ] Test: cycle cancellation ⇒ in-progress dispatch completes; no new cases processed.
- [ ] Test: cross-midnight cycle ⇒ uses cycle-start date (not mid-cycle date.today()).
- [ ] Test: midnight reset event published; main-thread executor invokes Repository reset.
- [ ] Static check: zero `cases_db.mark_notified_batch` direct import in Services core.
- [ ] Static check: zero `_dead_letter` global state in Services or BL.
- [ ] Static check: zero PyQt6 imports in NotificationCycleService.

---

## 9. Notification Dispatch Architecture

### 9.1 NotificationDispatcher port (Services-owned)

**Decision**: Services owns the `NotificationDispatcher` port. UI implements `NotificationDisplayAdapter`. PyQt6 lives EXCLUSIVELY in UI adapter.

**Rationale**:
- Manifest §4.10 split: Services owns dispatch orchestration; UI owns dialog rendering.
- Current weakness: notifier.py is a Service file with PyQt6 import — boundary violation.
- Future preserves dispatch concern in Services, presentation concern in UI.

**Port surface (conceptual)**:
```
class NotificationDispatcher(Protocol):
    def dispatch(self, request: NotificationRequest) → NotificationDispatchResult: ...
    def cancel_all(self) → None: ...
```

**NotificationRequest (conceptual)**:
```
@dataclass(frozen=True)
class NotificationRequest:
    cases: list[CaseNotificationItem]      # batched candidates
    delivery_target: DeliveryTarget        # MODAL | TRAY_BALLOON | SYSTEM_NOTIFICATION
    quiet_until: datetime | None
    request_id: str                        # idempotency key
```

**NotificationDispatchResult (conceptual)**:
```
@dataclass(frozen=True)
class NotificationDispatchResult:
    success: bool
    delivered_case_ids: tuple[int, ...]
    failed_case_ids: tuple[int, ...]
    error: DispatchError | None
    delivery_target_used: DeliveryTarget
```

### 9.2 NotificationDisplayAdapter (UI-owned)

**Decision**: UI implements the adapter. UI owns:
- QDialog rendering.
- Modal lifecycle (singleton, sentinel — preserved at adapter level).
- Main-thread enforcement (G-7 preserved at adapter level).
- Tray balloon rendering.
- Per-PC opt-out check (or pass-through if Service handles).

**Adapter surface** (UI implements):
```
class NotificationDisplayAdapter(Protocol):
    def show_modal(self, cases, ...) → ModalDisplayResult: ...
    def show_tray_balloon(self, title, body) → BalloonResult: ...
```

### 9.3 No QMessageBox / PyQt6 inside Services core

**Decision**: Services core (Application Services + Job orchestration + DispatcherService) has zero PyQt6 imports.

**Rationale**: 
- Architecture Rules §3 forbids Service → QDialog/QMessageBox/PyQt6 widgets.
- Manifest §6 anti-pattern: "service creates QDialog".
- Future preserves separation; UI adapter is the only PyQt6 consumer.

**Acceptance**: 
- [ ] Static check: zero `from PyQt6` imports in Services modules other than UI adapter implementation.

### 9.4 Delivery confirmation

**Decision**: dispatch result includes `delivered_case_ids` (cases that adapter confirmed displayed). NotificationCycleService treats only those as delivered.

**Rationale**: 
- Current behavior: notifier.show treated as "fire and forget".
- Future: explicit confirmation enables better dead-letter classification (which case actually failed to display vs which adapter rejected entirely).

### 9.5 Dispatch failure behavior

**Failure modes**:
- Adapter unavailable (UI not started yet): DispatcherService returns failure with reason=ADAPTER_UNAVAILABLE.
- Adapter raises exception: DispatcherService catches, returns failure with reason=ADAPTER_EXCEPTION + exception details.
- Adapter declines (e.g., per-PC opt-out): DispatcherService returns success with delivered_case_ids=[] + reason=OPT_OUT.

**Cycle handling**: failures route through BL.classify_dead_letter ⇒ DeadLetterService.enqueue.

### 9.6 Quiet hours / opt-out

**Decision**: 
- **Per-PC opt-out** (R3-6): UI adapter consults `local_settings` via Configuration contract (NOT direct import). DispatcherService aware via injected policy.
- **Quiet hours** (if added later): part of NotificationPolicy from PolicyProvider; DispatcherService applies before invoking adapter.

**Behavioral guarantee preserved**: R3-6 per-PC opt-out behavior preserved in adapter implementation.

### 9.7 Idempotency

**Decision**: every NotificationRequest carries a `request_id` (generated by NotificationCycleService). Adapter SHOULD reject duplicate request_id within active session.

**Rationale**: prevents duplicate display if Service retries dispatch on transient error.

### 9.8 Singleton + sentinel pattern preserved

**Decision**: singleton + sentinel + finished.connect ordering + CLI-13 rollback are **adapter-level concerns**, NOT Service-level. UI adapter implementation owns these.

**Behavioral guarantees preserved at adapter level**:
- F-001 singleton (one active modal at a time).
- NTF-02 finished.connect BEFORE assignment.
- CLI-13 sentinel rollback on exception.
- F-007 destroyed-widget guard.
- F-033 setWindowFlags re-entrancy guard.
- LO-7 view_details guard.
- BaseWindow inheritance forbidden tripwire (UI adapter's responsibility to preserve).

### 9.9 Per-row scope resolution (F-006)

**Decision**: NotificationRequest carries already-resolved column names per case (resolved by Repository / BL). Adapter receives ready-to-display data, NOT raw rows requiring scope lookup.

**Rationale**: 
- Current weakness: notifier imports column_meta_db (Service ← Repository for cross-workspace cases).
- Future: Service prepares display-ready DTOs; adapter is "dumb renderer".

### 9.10 Dispatch ↔ dead-letter handoff

**Flow**:
```
NotificationCycleService.run_cycle:
    for case in eligible:
        if mark_succeeded:
            result = dispatcher.dispatch(request)
            if result.failed:
                disposition = BL.classify_dead_letter(...)   # canonical output: DeadLetterDisposition (BL Blueprint §14.4)
                if disposition.action == DeadLetterDispositionAction.RETRY_REQUESTED:
                    dead_letter_service.enqueue(case_id, disposition.next_attempt_after, disposition.reason_code)
                elif disposition.action == DeadLetterDispositionAction.GIVE_UP:
                    dead_letter_service.expire(case_id, disposition.reason_code)
                # else LOG_ONLY: log + no queue mutation
        else:
            disposition = BL.classify_dead_letter(...)
            if disposition.action == DeadLetterDispositionAction.RETRY_REQUESTED:
                dead_letter_service.enqueue(case_id, disposition.next_attempt_after, disposition.reason_code)
            elif disposition.action == DeadLetterDispositionAction.GIVE_UP:
                dead_letter_service.expire(case_id, disposition.reason_code)
            # else LOG_ONLY: log + no queue mutation
```

### 9.11 Action logging قبل close

**Decision**: action logging (Dismiss / View Details) happens **inside UI adapter** (preserves current main-thread + history_db.log_notification pattern). Adapter calls `audit_writer.write_notification_action(...)` via injected port.

**Behavioral guarantee preserved**: action logged BEFORE window closes (current pattern preserved at adapter level).

### 9.12 Acceptance for dispatch architecture

- [ ] Test: dispatcher.dispatch invoked → adapter.show_modal called → result returned.
- [ ] Test: adapter unavailable ⇒ DispatcherService returns failure; cycle enqueues dead-letter.
- [ ] Test: per-PC opt-out ⇒ adapter declines; case treated as delivered (no dead-letter).
- [ ] Test: duplicate request_id within session ⇒ adapter rejects (idempotency).
- [ ] Test: action logging happens before window close (preserves current behavior).
- [ ] Static check: zero PyQt6 imports outside UI adapter.
- [ ] Static check: NotificationCycleService never imports notifier or QDialog.
- [ ] Static check: NotificationDispatcher port has no PyQt6 in signature.

---

## 10. Dead-Letter Lifecycle Architecture

### 10.1 Ownership split (canonical — Batch 8 / Batch 6 / RCG-005 / F-023 alignment)

**Per BL future §14 + Manifest §5 + this architecture + Batch 6 / Batch 8 reconciliation**:

| Concern | Owner |
|---------|-------|
| **Domain disposition rule** (pure-function — does this *kind* of failure outcome warrant re-queueing for a later domain cycle?) | **Business Logic** — `classify_dead_letter(input: DeadLetterDecisionInput) → DeadLetterDisposition` per BL Blueprint §14.1 + §14.4 (canonical name `DeadLetterDisposition`, NOT `DeadLetterDecision`). NOT a Reliability primitive. |
| **Operational retry primitives** (RetryPolicy, RetryExecutor, TimeoutPolicy, CircuitBreaker, BreakerRegistry, operational FailureClassifier — how do I execute the next attempt?) | **Cross-Cutting Reliability** (per Cross-Cutting Architecture §11–§17 + Manifest §4.2). Services consumes via injection; Services NEVER re-implements. |
| **Queue lifecycle** (enqueue / dequeue / capacity / dedup / retry scheduling for the DOMAIN-level dead-letter queue) | **Services & Jobs** (`DeadLetterService`) |
| **Persistence** (rows, atomic operations, query for the dead-letter table) | **Database** (`DeadLetterRepository`) |
| **Observability** (counters, `maintenance.orphan_reconciliation_failed` event subscription per Cross-Cutting §6.1 Batch 19F split, metrics) | **Logging & Diagnostics** |
| **Boot hydration trigger** | **Lifecycle** (calls `dead_letter_service.hydrate()` at boot) |

> **مَنع صَريح**: `_dead_letter` set / list / dict / SQL لا يَعود إلى Business Logic — current logic.py violation is REMOVED. BL is pure deterministic per Cross-Cutting §19; BL imports zero Cross-Cutting Reliability primitives.

### 10.2 BL domain disposition input/output (cross-reference — canonical naming per Batch 6 / RCG-005 / F-023)

**Per BL Blueprint §14.1 + §14.4 + §14.5**:

```
BL.classify_dead_letter(input: DeadLetterDecisionInput) → DeadLetterDisposition

DeadLetterDisposition:
    action: DeadLetterDispositionAction    # RETRY_REQUESTED | GIVE_UP | LOG_ONLY
    next_attempt_after: timedelta | None    # domain hint only — Services may override per queue capacity / load
    reason_code: ReasonCode
```

**Canonical naming discipline (Batch 8 forbidden in Services)**:
- ❌ `DeadLetterDecision` (output type) — superseded by `DeadLetterDisposition` per BL Blueprint §14.4.
- ❌ `DeadLetterAction` (action enum) — superseded by `DeadLetterDispositionAction` per BL Blueprint §14.5.
- ❌ Action values `ENQUEUE` / `SKIP` / `EXPIRE` — superseded by `RETRY_REQUESTED` / `LOG_ONLY` / `GIVE_UP` per BL Blueprint §14.5.
- ❌ Calling the BL output a "Reliability classification" — it is a *domain disposition rule*, NOT a Reliability primitive.
- ❌ Defining `FailureClassifier` in Services — that name belongs to Cross-Cutting `FailureClassifier(Protocol)` per Cross-Cutting Architecture §13.

**Service consumption (canonical)**:
- `disposition.action == DeadLetterDispositionAction.RETRY_REQUESTED` → `dead_letter_service.enqueue(case_id, disposition.next_attempt_after, disposition.reason_code)`.
- `disposition.action == DeadLetterDispositionAction.GIVE_UP` → `dead_letter_service.expire(case_id, disposition.reason_code)` (remove from queue if present; do NOT re-enqueue).
- `disposition.action == DeadLetterDispositionAction.LOG_ONLY` → log via Logging contract; no queue mutation.

**Domain ↔ operational stacking**: per §7.9, Cross-Cutting `RetryExecutor` handles transient retry within ONE dispatch attempt; on exhaustion, Services calls BL `classify_dead_letter` for the domain disposition that decides domain-level re-queueing across cycles. The two retry loops are stacked, not duplicated.

### 10.3 Queue ownership (Services)

**DeadLetterService** owns:
- In-memory bounded set (with capacity policy).
- Enqueue / dequeue API.
- Dedup (case_id is the key — current behavior preserved).
- Retry scheduling (next-eligible-time per entry).
- Capacity policy (HI-3 partial-fill — keep what fits, log overflow).
- Shutdown drain semantics (persist-then-stop).

**Service does NOT own**:
- Failure classification (BL).
- Persistence (Database).
- Observability counters (Logging).

### 10.4 Persistence ownership (Database)

**Database** provides `DeadLetterRepository` contract:
- `add(entry: DeadLetterEntry) → None`
- `remove(case_ids: list[int]) → int` (returns count removed)
- `clear_all() → int`
- `list_eligible(now: datetime, limit: int) → list[DeadLetterEntry]`
- `count() → int`
- `inspect_all() → list[DeadLetterEntry]`

**Persistence guarantees (Database owns)**:
- Atomic add (single transaction per add).
- Atomic remove (CLI-06 — only confirmed ids removed).
- Atomic clear_all (single transaction).
- LGC-01 serialization (Repository owns concurrency primitives).
- Schema preserved (`notification_dead_letter` table or equivalent).

**Service uses Repository contract — never raw SQL**.

### 10.5 Hydration on boot

**Decision**: Lifecycle invokes `dead_letter_service.hydrate()` at boot orchestration step, **before** scheduler starts.

**Hydration flow**:
1. `entries = dead_letter_repository.inspect_all()`
2. For each entry, check capacity.
3. Insert into in-memory queue (bounded — Batch 07 / Snake.md 6.6 preserved).
4. Idempotent (latch — second call no-op, current `_dead_letter_hydrated` pattern preserved).

**Behavioral guarantee preserved**: process restart ⇒ queue resumes (NOT lost).

**Acceptance**:
- [ ] Test: process restart with 5 persisted entries ⇒ all 5 hydrated.
- [ ] Test: hydrate() called twice ⇒ second is no-op.
- [ ] Test: capacity exceeded during hydrate ⇒ partial fill + WARN log.

### 10.6 Delivery confirmation removal (CLI-06)

**Decision**: only confirmed deliveries remove from persistence. NotificationCycleService calls `dead_letter_service.confirm_delivered(case_id)` after successful dispatch.

**Code shape**:
```
# Inside NotificationCycleService.run_cycle, dead-letter retry path:
dl_batch = dead_letter_service.pop_eligible(now=clock.now(), max_batch=MAX_RETRY_PER_CYCLE)
for entry in dl_batch:
    case = cases_repository.get_by_id(entry.case_id)
    if case is None or case.deleted_at is not None:
        dead_letter_service.expire(entry.case_id, reason='CASE_DELETED')
        continue
    # Re-classify and dispatch via same flow as fresh cases
    ...
    if dispatch_succeeded:
        dead_letter_service.confirm_delivered(entry.case_id)
```

**Behavioral guarantee preserved (CLI-06)**:
- DELETE happens AFTER confirmation, NOT before.
- Crash between dispatch and confirmation ⇒ entry remains in persistence ⇒ re-attempted next cycle (harmless duplicate, deduplicated by mark-notified atomicity).

### 10.7 Retry scheduling

**Decision**: each enqueued entry has `retry_after` (computed by BL.classify_dead_letter per RetryPolicy). DeadLetterService.pop_eligible returns entries with `retry_after <= now`.

**Backoff**: BL classifier uses RetryPolicy from PolicyProvider (Configuration). Backoff strategy: linear / exponential — TBD by policy.

### 10.8 Capacity policy

**Decision**: bounded queue. Capacity = `policy.dead_letter_max` (configurable, current default DEAD_LETTER_MAX).

**Overflow behavior (HI-3 preserved)**:
- Partial fill: insert as many as fit, log overflow with count and ids.
- NOT: drop entire batch on near-capacity.

### 10.9 Bounded queue + dedup

**Decision**: in-memory queue is a `set[int]` keyed by case_id. Adding existing case_id is no-op (no duplicate retries).

**Persistence is the source of truth** for `retry_after` per entry — in-memory is just "is it queued?".

### 10.10 Lock / serialization needs

**Decision**: DeadLetterService uses internal lock for in-memory mutation. Database operations serialized via Repository contract (LGC-01 preserved at Repository level).

### 10.11 Shutdown behavior

**Decision**: on shutdown, DeadLetterService.shutdown():
1. Stop accepting new enqueues.
2. Flush any pending in-memory writes to persistence.
3. Return.

**Bounded**: shutdown timeout enforced by Lifecycle.

### 10.12 Inspection / manual retry

**Decision**: operators can inspect queue via `dead_letter_service.inspect()` (returns all current entries). Manual retry via UI / admin endpoint that calls `dead_letter_service.force_retry(case_ids)`.

**Future enhancement** (Open Question §28): admin UI for dead-letter inspection. Out of scope for first implementation.

### 10.13 Relationship with Logging

**Decision**: DeadLetterService publishes events on key transitions:
- DEAD_LETTER_ENQUEUED(case_id, reason, retry_after)
- DEAD_LETTER_DELIVERED(case_id, attempts)
- DEAD_LETTER_EXPIRED(case_id, reason)
- DEAD_LETTER_OVERFLOW(dropped_count, kept_count)

**Logging contract** subscribes to these for observability + metrics.

### 10.14 Forbidden in BL (cross-reference BL future §14)

- ❌ Module-level set / list / dict for dead-letter queue (current `_dead_letter` REMOVED).
- ❌ Persisted `notification_dead_letter` table awareness in BL.
- ❌ Raw SQL writing to `notification_dead_letter` in BL.
- ❌ DB connection access in BL.
- ❌ Hydration logic in BL.
- ❌ Capacity enforcement in BL (BL classifies, Service decides if capacity allows).

### 10.15 Forbidden in Services

- ❌ Raw SQL for dead-letter operations (uses Database repository contract).
- ❌ Direct `notification_dead_letter` table awareness (Repository owns).
- ❌ Failure classification rule re-implementation (BL owns).

### 10.16 Acceptance for dead-letter lifecycle

- [ ] Test: BL.classify_dead_letter called for every dispatch failure; output is typed `DeadLetterDisposition` (canonical name per BL §14.4).
- [ ] Test: enqueue beyond capacity ⇒ partial fill + overflow event.
- [ ] Test: pop_eligible only returns entries with `retry_after <= now`.
- [ ] Test: confirm_delivered removes from persistence (not before).
- [ ] Test: process restart ⇒ entries hydrated.
- [ ] Test: midnight reset ⇒ clear_all wipes in-memory + persistence.
- [ ] Test: case deleted while in dead-letter ⇒ expire on next pop.
- [ ] **Test (Batch 8 / Issue E — canonical name discipline)**: Service consumes `DeadLetterDisposition` (NOT `DeadLetterDecision`); reads `disposition.action` against `DeadLetterDispositionAction.RETRY_REQUESTED` / `GIVE_UP` / `LOG_ONLY` (NOT `ENQUEUE` / `SKIP` / `EXPIRE`).
- [ ] **Test (Batch 8 / Issue E — stacked retry loops)**: dispatch fails first with transient transport error → Cross-Cutting `RetryExecutor` retries operationally → after exhaustion, Application Service constructs `DeadLetterDecisionInput` with `failure_reason=TRANSPORT_ERROR` → BL returns `DeadLetterDisposition(action=RETRY_REQUESTED, ...)` → DeadLetterService.enqueue. Proves the two retry loops stack correctly without overlap.
- [ ] Static check: zero `_dead_letter` global in BL modules.
- [ ] Static check: zero raw SQL in DeadLetterService.
- [ ] Static check: zero `from modules import database` in DeadLetterService (uses Repository).
- [ ] Static check: zero classification logic in DeadLetterService body (calls BL).
- [ ] **Static check (Batch 8 / Issue E)**: zero references to Cross-Cutting Reliability primitive types in `services/dead_letter/` modules — CI grep proves none of the following symbols are defined in Services dead-letter code: `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, `NestedRetryGuard`, operational `FailureClassifier`. (Services consumes; never re-implements.)
- [ ] **Static check (Batch 8 / Issue E)**: active Services code uses canonical names — `DeadLetterDisposition`, `DeadLetterDispositionAction`, `RETRY_REQUESTED`, `GIVE_UP`, `LOG_ONLY`. Legacy names `DeadLetterDecision` / `DeadLetterAction` / `ENQUEUE` / `SKIP` / `EXPIRE` appear only in Resolution Notes / migration shim / historical text.
- [ ] Manifest cross-reference: §5 dead-letter durability invariant satisfied.

---

## 11. Import Pipeline Architecture

### 11.1 Pipeline shape (final)

**Decision**: 3-stage pipeline preserved as **conceptual stages**, each with clear ownership:

| Stage | Owner | Concern |
|-------|-------|---------|
| Read (parse Excel/file) | Services & Jobs (parser service — keeps current excel_importer purity) | File I/O + parser library wrapping |
| Validate (domain rules + dedup) | Business Logic (`validate_case_row` + `compute_dedup_key`) | Rules + classification |
| Write (atomic transaction + storage) | Database (repository transaction contract) | Persistence + atomicity primitives |
| Orchestrate (above stages) | Services & Jobs (`ImportApplicationService`) | Composition + transaction boundary + backup + events |

**Cross-reference**: Manifest §4.17 — 5-way split (Services, BL, Database, Configuration, UI).

### 11.2 File selection / staging

**Decision**: 
- UI selects source file path.
- For client mode: ImportApplicationService delegates to UploadStagingService (per §6.11) to stage file to server-readable location.
- For server/standalone mode: pass-through (no staging).

**Behavioral guarantee preserved**: F-024 auto-stage / explicit staging strategies preserved.

### 11.3 File reading

**Decision**: parser service reads file into typed rows.

**Parser service contract**:
```
class ImportParser(Protocol):
    def parse(self, path: str, scope: str) → ParsedFile: ...

@dataclass(frozen=True)
class ParsedFile:
    rows: tuple[ParsedRow, ...]
    detected_columns: tuple[str, ...]
    row_count: int
    parsing_warnings: tuple[ParsingWarning, ...]
```

**Behavioral guarantees preserved**:
- CLI-10 xlsx-bomb defense (lightweight row-count probe BEFORE pd.read_excel).
- 500 MB memory budget (peak monitor).
- F-37 formula scrubbing (unevaluated formulas → None + log).
- F-09 / CLI-09 file handle release (open with 'rb' context).
- Numpy → Python primitives (.item()).
- ZERO project imports inside parser (role model preserved — parser depends only on parsing libraries).

**Forbidden in parser**:
- ❌ DB writes.
- ❌ BL imports.
- ❌ Project module imports beyond stdlib + parsing library.

### 11.4 Column mapping

**Decision**: column mapping is part of ImportApplicationService (NOT parser). 

**Mapping flow**:
1. Parser returns raw column names.
2. Application Service requests `column_meta_repository.get_essential_mapping_with_generation(scope)` (F-017 atomic snapshot).
3. Application Service builds mapping dict (raw column → canonical role).
4. Mapping passed to BL.validate_case_row per row.

### 11.5 Dynamic field mapping

**Decision**: dynamic fields (extra columns beyond essential roles) handled by Repository contract (writes raw column names directly per scope's column_meta).

**Behavioral guarantee preserved**: F-005 scope-aware writes (Repository receives scope; writes target correct workspace).

### 11.6 Business Logic row validation

**Decision**: Application Service calls `BL.validate_case_row(row, mapping, policy)` per row.

**BL validates**:
- Required fields present.
- Date parsing (BL.parse_date with DatePolicy).
- Dedup key construction (BL.compute_dedup_key).
- Status name validity.
- Field length / format.
- Returns `ValidationResult` (ok / error / warning + fixable_items).

**Behavioral guarantees preserved (BL future §11)**:
- F-21 `_row_num` pre-stamp (per BL future).
- F-30 origin namespace (per BL future).
- G-4 tuple shape consistency.
- CLI-21 placeholder surface (TBD، pending، N/A).
- F-15 control char rejection (BL).
- DD/MM/YYYY date policy (BL).

### 11.7 Duplicate semantic check

**Decision**: 
- BL computes dedup key (BL future §11).
- Application Service queries Repository: `existing = cases_repository.find_duplicates_by_key(keys, scope)`.
- BL classifies each row as `new` / `duplicate` based on existence (per BL future §11.10).

### 11.8 Atomic transaction orchestration

**Decision**: Application Service requests atomic import context via Database contract.

**Database contract**:
```
class AtomicImportTransaction(Protocol):
    def __enter__(self) → AtomicImportTransactionContext: ...
    def __exit__(self, exc_type, exc_val, exc_tb) → bool: ...

class AtomicImportTransactionContext:
    def upsert_case(self, row, on_duplicate, ...) → UpsertResult: ...
    def verify_generation(self, expected_generation) → None: ...  # raises StaleSnapshotError
    def add_status_type(self, name, color) → int: ...
```

**Behavioral guarantees preserved**:
- CR-01 single transaction wraps entire import (Database owns BEGIN/COMMIT).
- F-017 / IMP-02 generation guard (Database checks at transaction start).
- F-018 tombstone race (Database SQL has `AND deleted_at IS NULL`).
- F-013 frozen column order (Database owns).
- ME-4 re-SELECT after INSERT OR IGNORE (Database owns).
- FTS5 trigger retry once (Database owns retry primitive).

### 11.9 Pre-import backup

**Decision**: Application Service requests `database.create_pre_import_backup(scope) → str` BEFORE opening transaction.

**Database contract owns**:
- F-38 two-layer fallback (primary BACKUPS_DIR + %TEMP%).
- Backup integrity check (PRAGMA quick_check).
- BackupRequiredError raised if both fail.

**Application Service** receives backup_path (or BackupRequiredError); on error, aborts import (NOT proceed without backup).

### 11.10 All-or-nothing behavior

**Decision**: cancellation, validation failure, generation mismatch, or any exception inside transaction context manager ⇒ ROLLBACK.

**Code shape**:
```
backup_path = database.create_pre_import_backup(scope)  # raises BackupRequiredError
try:
    with database.atomic_import_transaction(scope, expected_generation=snapshot.generation) as txn:
        for batch in chunks(report.new + report.duplicate, batch_size):
            if cancel.requested:
                raise CancellationError()  # → ROLLBACK
            for row in batch:
                txn.upsert_case(row, on_duplicate=options.on_duplicate)
            progress.report(processed, total)
        # __exit__ commits if no exception
except CancellationError:
    return ImportResult(0, 0, 0, 0, backup_path)  # ROLLBACK happened
except StaleSnapshotError as e:
    raise ImportFailedError(...) from e
except Exception as e:
    raise ImportFailedError(...) from e
```

**Behavioral guarantee preserved**: Cancel = ROLLBACK + return (0, 0, 0, 0, backup_path).

### 11.11 Warnings vs blocking errors

**Decision**:
- **Blocking errors** (raise): generation mismatch، fixable_items present، backup failure، transaction failure.
- **Warnings** (collect, return in result): per-row validation warnings (BL surfaces), formula-scrubbed values, control-char rejected status names.

**Behavioral guarantee preserved**:
- F-020 fixable items guard (raise if present).
- F-37 formula scrubbing surfaced as warnings.

### 11.12 UI issue inspector output

**Decision**: ImportReport (returned by analyze_import) contains structured `fixable_items` + `warnings` for UI rendering.

**UI consumes**:
- Renders fixable_items as user-resolvable list.
- Renders warnings as informational.
- User confirms or cancels.

### 11.13 Progress reporting

**Decision**: ImportApplicationService accepts `progress: ProgressCallback` and invokes per batch.

**ProgressCallback contract**:
```
class ProgressCallback(Protocol):
    def report(self, processed: int, total: int) → None: ...
    def report_stage(self, stage: ImportStage) → None: ...
```

**Behavioral guarantee preserved**: per-batch progress reporting (current batch loop pattern).

### 11.14 Cancellation

**Decision**: `cancel: CancelToken` passed to Application Service. Token checked at every batch boundary.

**Cancellation contract**:
```
class CancelToken(Protocol):
    @property
    def requested(self) → bool: ...
    def request(self) → None: ...
```

**Behavioral guarantee preserved**: Cancel = ROLLBACK (CR-01 atomicity preserved).

### 11.15 Audit + event publication

**Decision**:
- Audit row written inside transaction (Database contract; Application Service composes context).
- IMPORT_COMPLETED event published AFTER commit by Application Service (solves KNOWN LIMITATION "caller publishes IMPORT_COMPLETED").

### 11.16 Forbidden in import pipeline

- ❌ `from modules import database; conn = database.get_connection(); conn.execute("BEGIN IMMEDIATE")` (Manifest §6 anti-pattern + Architecture Rules §3).
- ❌ `from modules.cases_db import _ALLOWED_CASE_FIELDS` (private import — current weakness 2.6).
- ❌ Validation rule re-implementation in Services (BL owns single-source — per BL future §11.13).
- ❌ Direct `from utils.helpers import BACKUPS_DIR` (Database contract owns backup paths).
- ❌ Date parsing in Services (BL.parse_date owns).
- ❌ Inline IMPORT_COMPLETED publish in caller (Application Service owns).

### 11.17 Acceptance for import pipeline

- [ ] Test: full import flow — parse → validate → backup → transaction → commit → event published.
- [ ] Test: 1 invalid row mid-batch ⇒ entire transaction rollback.
- [ ] Test: backup primary + fallback both fail ⇒ ImportFailedError + transaction not opened.
- [ ] Test: generation mismatch ⇒ StaleSnapshotError + ROLLBACK.
- [ ] Test: cancel mid-batch ⇒ ROLLBACK + (0,0,0,0).
- [ ] Test: zero rows imported, deferred date columns ⇒ column_meta updated (IW-01).
- [ ] Test: IMPORT_COMPLETED event published after commit (NOT inside transaction).
- [ ] Test: BL.validate_case_row called per row (mock verifies call count).
- [ ] Static check: zero raw SQL in ImportApplicationService body.
- [ ] Static check: zero `_ALLOWED_CASE_FIELDS` private import.
- [ ] Static check: zero validation rule duplicating BL functions.
- [ ] Manifest cross-reference: §5 atomic import + pre-import safety net + metadata generation guard invariants satisfied.

---

## 12. Export Pipeline Architecture

### 12.1 Scope

Current `excel_exporter.py` + `ical_exporter.py` produce export files for external consumption. Future architecture preserves capability with clearer boundaries.

### 12.2 Pipeline shape

**Decision**: thin pipeline:
1. Application Service queries Repository for raw rows.
2. Application Service enriches rows via BL (computed status, days_remaining, etc.).
3. Formatter service (Services-owned) transforms enriched data to file format.
4. Formatter (Services-owned) writes atomically using its own atomic-write code path; path validation via File Safety contract; retry via Reliability primitive's `EXPORT_WRITE_RETRY`.

**Stages**:

| Stage | Owner | Concern |
|-------|-------|---------|
| Query | Database (Repository) | Row retrieval + scope filter |
| Enrich | Business Logic (classify + format) | Derived fields |
| Format | Services (formatter) | Layout + ordering + escape |
| Write | Services (formatter — Services-owned atomic-write code path) | Atomic write orchestration; path validation via File Safety contract (`assert_inside` / `create_safe_path`); retry via Reliability primitive (`EXPORT_WRITE_RETRY` per Cross-Cutting §16.4) |

### 12.3 ExportApplicationService

**Use cases owned**:
- `export_excel(input: ExportExcelInput, context: IdentityContext) → ExportResult`
- `export_ical(input: ExportIcalInput, context: IdentityContext) → ExportResult`

**Orchestration pattern (export_excel)**:
1. Resolve scope.
2. rows = cases_repository.find(filter, scope).
3. enriched = [enrich_for_export(row, BL_classify(row), policy) for row in rows].
4. formatter = ExcelFormatter(column_meta_repository, scope).
5. file_path = file_safety.create_safe_path(target_dir, sanitized_filename) (path validation via File Safety contract).
6. formatter.write(file_path, enriched) — formatter owns the atomic-write code path internally (Services-owned tmp + os.replace pattern; retry via Reliability primitive's `EXPORT_WRITE_RETRY`; File Safety NOT involved at the write step).
7. Return `ExportResult(path, row_count, warnings)`.

### 12.4 Excel export specifics (preserved guarantees)

- **EXP-01 sort by display_order**: Formatter consults column_meta_repository for ordering.
- **F-015 column meta source**: Formatter uses column_meta_repository (NOT hardcoded).
- **CLI-11 vectorized column widths**: implementation detail of Formatter.
- **Atomic write**: tmp + os.replace orchestrated by the formatter (Services-owned atomic-write code path); path validation via File Safety contract (`assert_inside`); retry via Reliability primitive's `EXPORT_WRITE_RETRY` policy (per Cross-Cutting §16.4). File Safety contract is consumed for path validation only — NOT for the write itself.
- **Formula injection defense**: Formatter applies invisible-prefix normalization + leading whitespace strip + escape (Batch 08 / Snake.md 7.24 + ASC-01 + F-014).
- **Round-trip safe**: Formatter column headers MUST match parser expectations.

### 12.5 iCal export specifics (preserved guarantees)

- **RFC 5545 byte-fold**: Formatter handles UTF-8 boundary fold.
- **CLI-20 pathological fold fallback**: errors='replace' fallback.
- **ICAL-01 stable UID**: Formatter computes scope + content hash (sha1 — Manifest §7.3 leaves hash mechanism open; sha1 preserved as default).
- **CLI-08 local-today comparison**: Formatter uses local date via ClockProvider.
- **Atomic write**: 3-attempt retry via Reliability primitive's `EXPORT_WRITE_RETRY` policy (per Cross-Cutting §16.4); orchestrated by the formatter (Services-owned atomic-write code path). File Safety contract is consumed for target path validation only.
- **Pre-M6 fallback**: rows lacking created_at handled gracefully.
- **No PII beyond trademark + country**: Formatter strips PII at format step (privacy invariant preserved).
- **VALARM trigger -P1D**: 24h reminder (currently hardcoded; future may make configurable via policy).

### 12.6 Path safety

**Decision**: file paths constructed via File Safety primitive. NO direct os.path operations.

**File Safety responsibilities** (Manifest §4.6):
- sanitize_user_filename.
- assert_inside (path containment).
- safe_path construction.

### 12.7 Cancellation + progress

**Decision**: export accepts cancel + progress callbacks. Formatter checks cancel between rows.

**Cancellation behavior**: partial file deleted on cancel (no half-written export).

### 12.8 Audit / logging

**Decision**: export operations write audit row via Database audit contract (operation='export.excel' / 'export.ical').

### 12.9 Initial proxy install timing assumption (KNOWN LIMITATION)

**Current**: excel_exporter.py docstring (lines 283-288) assumes `cases_db` and `column_meta_db` proxy installation complete before invocation.

**Future**: this is an artifact of sys.modules monkey-patching (Manifest §6 anti-pattern; planned for elimination). Once eliminated, the assumption is moot.

**Until then**: documented limitation preserved with tripwire — if delayed proxy install becomes problem, Lifecycle invokes `application_services.assert_dependencies_ready()` before exposing endpoints.

### 12.10 Forbidden in export pipeline

- ❌ Direct cases_db / column_meta_db imports in formatter (uses Repository contract via Application Service).
- ❌ Hardcoded column lists.
- ❌ Direct os.replace / os.rename without (a) path validation via File Safety contract (`assert_inside` / `create_safe_path`) AND (b) the owning service's atomic-write code path (Services-owned for export; not delegated to File Safety, which is path/name validation only per Cross-Cutting §22.12).
- ❌ PII columns in iCal output.

### 12.11 Acceptance for export pipeline

- [ ] Test: Excel export with mixed deadline statuses ⇒ status column populated via BL classification.
- [ ] Test: Excel export with formula-attempting cell ⇒ escaped.
- [ ] Test: iCal UID stable across exports (same case ⇒ same UID).
- [ ] Test: iCal output contains NO email/phone/address PII.
- [ ] Test: cancel mid-export ⇒ partial file removed.
- [ ] Test: round-trip — export then re-import ⇒ no data loss.
- [ ] Static check: zero direct cases_db imports in formatter.
- [ ] Static check: File Safety contract consumed for all path operations (sanitize / contain / safe-join / safe-name); the atomic-write step itself is Services-owned per Cross-Cutting §22.12.

---

## 13. Upload / File Staging Architecture

### 13.1 Ownership split (final)

**Per Manifest §4.9 + this architecture**:

| Concern | Owner |
|---------|-------|
| Staging orchestration (lifecycle of staged file) | **Services & Jobs** (`UploadStagingService` per §6.11) |
| Transport (HTTP / RPC carrying staged path reference) | **Communication** (api_client) |
| Path safety / sanitization / containment | **Shared Foundation / File Safety primitive** |
| Metadata about staged files (if persisted) | **Database** (rare; usually transient) |

### 13.2 Staging directory

**Decision**: staging_root resolved via `share_config_provider` (Configuration contract). Services does NOT hardcode paths.

### 13.3 Atomic quarantine pattern (preserved)

**Phase 4 pattern** preserved:
1. mkdir `.inprogress_<uuid>/`
2. write marker `<uuid>.lock`
3. copy file
4. rename `.inprogress_<uuid>/` → `<uuid>/`

**Behavioral guarantee preserved**: لا window يَكون فيه final dir بدون marker.

### 13.4 Heartbeat-protected lock marker (KNOWN LIMITATION preserved — fast-path mitigation per Manifest §4.9)

**Decision (final, governance per Manifest §4.9)**: heartbeat preserved as **mitigation, NOT correctness invariant**. Documented as KNOWN LIMITATION + tripwire. This governance decision (Manifest §4.9) is unchanged by Batch 19E.

**Cross-reference (Batch 19E / FC-0003 reconciliation)**: see §13.19 — the active-upload deletion-race **correctness invariant** is enforced by the state-file marker + hard-timeout floor (a 3-layer defense), NOT by heartbeat alone. Heartbeat operates as the **fast-path** for orphan detection only; the correctness invariant survives heartbeat failure / absence. Manifest §4.9's "heartbeat IS mitigation" stands precisely because §13.19 carries the correctness load via independent mechanisms.

**Tripwire**: any alternative uploader MUST inherit heartbeat OR replace with stronger mechanism (lock service, reference-counted cleanup). Without alternative, removing heartbeat ⇒ regress to pre-fix race for the FAST-PATH only — the §13.19 correctness invariant remains intact even if heartbeat is removed (state file + hard timeout are independent of heartbeat).

**Cross-reference**: per `feedback_tripwire_over_speculative_machinery.md` — preserve as documented constraint, NOT additional speculative dedup/retry.

### 13.5 F-009 wall-clock + grace + flag

**Decision**: F-009 mechanism preserved at adapter level. Distinguishes "rename never happened" from "rename succeeded after timeout".

### 13.6 SMB transient retry (preserved)

**Decision**: UPLD-02 SMB retry pattern (3 attempts × exponential) consumed via Reliability primitive's retry contract (NOT inline implementation).

### 13.7 Pending orphans drain

**Decision**: pending orphans state machine preserved. UPLD-02 follow-up age-gate preserved.

### 13.8 Two-phase probe + classified exceptions (preserved)

**Decision**: probe_share_access_classified preserved. Five distinct exceptions (ShareUnreachable / NotFound / SubfolderMissing / ProbeHang / UNCAuth) preserved.

**UI consumes**: classified result enables tailored remediation messages.

### 13.9 Stat-based existence (2026-04-23)

**Decision**: preserved. `.stat()` instead of `.exists()` for SMB error code preservation.

### 13.10 winerror-first classification

**Decision**: preserved with non-English fallback tripwire (text-matching English-only) documented.

**Future enhancement** (Open Question §28): localize text-matching for non-English Windows.

### 13.11 cleanup_orphans (decision rule — 3-layer defense per §13.19)

**Decision**: scheduled via JobRegistry (`staging_cleanup` job) + on-startup sweep.

**Cleanup decision rule** (declarative — implementer encodes as a single function; per §13.19 active-upload deletion-race correctness invariant):

A folder is **reclaim-eligible** if and only if ALL of the following are true:

1. **State-file gate** (CORRECTNESS — §13.19 layer 1): state file says `ORPHANED` OR state file is missing entirely (e.g., crash mid-creation).
2. **Heartbeat-threshold gate** (FAST-PATH MITIGATION — Manifest §4.9 / §13.4): folder mtime + `HEARTBEAT_THRESHOLD` (default 60s for `.inprogress_<uuid>/` Cat 1; equivalent threshold for Cat 2) is in the past — i.e., no heartbeat update in the threshold window.
3. **Hard-timeout floor** (CORRECTNESS — §13.19 layer 2): folder mtime + `MAX_UPLOAD_DURATION` (default 1h, Configuration-tunable) is in the past. Even if state file says ORPHANED AND heartbeat is silent, cleanup MUST NOT delete a folder whose mtime is within `MAX_UPLOAD_DURATION` of now. This is the absolute floor that holds even if state file is corrupted or heartbeat thread crashed silently.

If ANY of (1) / (2) / (3) is false, the folder is **NOT** reclaim-eligible — cleanup skips and logs a `staging.cleanup.skipped` diagnostic event with the reason.

**Two categories preserved (per current code, both subject to the decision rule above)**:
- Cat 1: `.inprogress_<uuid>/` older than `HEARTBEAT_THRESHOLD` (default 60s) — in-progress orphans (the auditor's race-window category; protected by §13.19).
- Cat 2: `<uuid>/` where marker mtime > `staging_config.max_upload_duration_seconds` (stale completed; default 1h hard-timeout floor per §13.19; sourced exclusively from `staging_config`, never per-call).

**Why the 3-layer rule is safer than current code's 2-category check**: the current code's category 1 ("`.inprogress_<uuid>/` older than 60s") implicitly trusts heartbeat to keep mtime fresh. If heartbeat thread crashes during a slow copy (e.g., 90s upload over slow SMB), mtime stops getting bumped at 60s, cleanup runs at 65s, and the active upload is deleted. The 3-layer rule prevents this: gate (3) MAX_UPLOAD_DURATION = 1h dominates; cleanup waits 1h regardless of heartbeat health.

### 13.12 Communication integration

**Decision**: Communication's api_client imports `UploadStagingService` via Services-exported port. NOT direct utils import.

**Rationale**: Manifest §4.9 — shared ownership; future requires explicit boundary.

### 13.13 File Safety primitive consumption

**Decision**: all path operations (sanitize, contain, safe-name) go through File Safety primitive. UploadStagingService does NOT re-implement.

### 13.14 No path traversal

**Decision**: every path crossing the staging boundary validated via `file_safety.assert_inside(path, staging_root)`. Failure ⇒ exception (NOT silent skip).

### 13.15 No stale staged files

**Decision**: cleanup orphans guarantees stale staged files removed within bounded time (max 1h default).

### 13.16 No direct UI file mutation

**Decision**: UI does NOT directly write to staging directory. UI requests staging via UploadStagingService.

### 13.17 Failure behavior

| Failure | Behavior |
|---------|----------|
| mkdir inprogress fails | Raise ShareUnreachableError or PermissionError |
| copy fails | Rollback (delete inprogress dir) |
| marker write fails | Rollback (delete inprogress dir) |
| rename fails after timeout | F-009 grace + flag check: if dst exists ⇒ success; else register orphan + raise StagingPromotionTimeoutError |
| heartbeat thread fails | Continue copy (best-effort; the **fast-path mitigation** degrades). The active-upload deletion-race **correctness invariant** is unaffected because §13.19 layers (1) state-file gate + (2) hard-timeout floor protect independently of heartbeat liveness. KNOWN LIMITATION per Manifest §4.9 affects only orphan-detection speed (cleanup waits up to MAX_UPLOAD_DURATION instead of HEARTBEAT_THRESHOLD), not correctness. |
| Concurrent stage_for_upload | uuid uniqueness guarantees no collision |
| Server-mode | No-op pass-through |

### 13.18 Acceptance for staging architecture

- [ ] Test: stage_for_upload creates `.inprogress_<uuid>/` then renames to `<uuid>/` atomically.
- [ ] Test: heartbeat-protected upload survives concurrent cleanup_orphans (F-011 fast-path mitigation preserved per Manifest §4.9).
- [ ] Test: SMB transient permission error ⇒ retry succeeds within 3 attempts (UPLD-02).
- [ ] Test: probe_share_access_classified returns correct exception per failure mode.
- [ ] Test: path traversal attempt ⇒ rejected by File Safety primitive.
- [ ] Test: cleanup_orphans removes stale inprogress (>60s heartbeat threshold AND >MAX_UPLOAD_DURATION hard-timeout) + completed (>max_age).
- [ ] Test: §13.19 correctness invariant — cleanup_orphans during stage_for_upload does NOT delete the active folder even when heartbeat thread is killed mid-copy (state file + hard timeout protect independently).
- [ ] Static check: zero direct os.path / shutil operations bypassing File Safety.
- [ ] Static check: Communication imports UploadStagingService via Services port (NOT direct utils import).
- [ ] Static check (§13.19): cleanup decision-rule code path consults state file AND hard-timeout AND heartbeat threshold (all three gates) — NOT heartbeat alone (CI grep / AST guard).
- [ ] Manifest cross-reference: §4.9 shared ownership resolved via explicit Services-Communication contract.

### 13.19 Active-upload deletion-race correctness invariant (Batch 19E / FC-0003 reconciliation)

> **Authored by Batch 19E (FC-0003 reconciliation).** External-auditor escalation: the heartbeat mechanism alone (Manifest §4.9 / §13.4) is fast-path mitigation, not a correctness primitive. If the implementer treats heartbeat as the only safeguard, an active upload can be deleted by `cleanup_orphans` when the heartbeat thread fails or is delayed. This section authors the canonical **correctness invariant** that holds independently of heartbeat liveness, satisfying the auditor's escalation while preserving Manifest §4.9's heartbeat = mitigation governance.

#### 13.19.1 The correctness invariant (declarative)

**Invariant**: `cleanup_orphans` MUST NOT delete a staged folder where `stage_for_upload` is currently writing OR has finished writing within the past `MAX_UPLOAD_DURATION` window — **regardless of heartbeat liveness**.

This is the implementation-level safety contract the AI implementer / human implementer MUST honor. Code that violates this invariant fails the §13.18 / §13.19.5 acceptance tests.

#### 13.19.2 The 3-layer defense

The invariant is enforced by three complementary mechanisms. The first two are **CORRECTNESS** (always enforced, no dependencies); the third is **MITIGATION** (per Manifest §4.9 governance):

| Layer | Mechanism | Role | Independence |
|-------|-----------|------|--------------|
| **(1) State-file gate** | Per-folder state-marker file `<uuid>.state` containing one of `PENDING / ACTIVE / COMMITTING / COMPLETED / ORPHANED`. Transitions written via `<uuid>.state.tmp` + `os.replace` (atomic). Cleanup reads state file before any delete decision. | **CORRECTNESS** | Independent of heartbeat thread; survives heartbeat thread crash. |
| **(2) Hard-timeout floor** | `MAX_UPLOAD_DURATION` (Configuration-tunable; default 1h). Cleanup MUST NOT delete a folder whose mtime is within this window of `now`, regardless of state file content (defensive: handles state-file corruption / mid-creation crash). | **CORRECTNESS** | Independent of heartbeat AND state file; survives both failures. |
| **(3) Heartbeat fast-path** | Heartbeat marker (e.g., `<uuid>.heartbeat`) updated every `HEARTBEAT_INTERVAL` (default 15s) by the active upload thread. Cleanup considers a folder "active" if heartbeat mtime is within `HEARTBEAT_THRESHOLD` (default 60s). Allows cleanup to reclaim ORPHANED folders **faster than `MAX_UPLOAD_DURATION`** when the upload finishes / aborts cleanly. | **MITIGATION** (per Manifest §4.9) | Optional; degrades gracefully (see §13.17). |

**The correctness invariant is enforced by (1) + (2). Heartbeat (3) is observability sugar, not safety primitive.**

#### 13.19.3 State-file lifecycle

The state file `<uuid>.state` transitions through declared states. Each transition is atomic (write `.state.tmp` + `os.replace`):

```
                     ┌─────────────────────────────────────────┐
stage_for_upload     │                                         │
─────────────────►   │ PENDING ───►ACTIVE───►COMMITTING───►COMPLETED ───► (folder renamed; staging entry retired)
(mkdir done)         │  (1)        (2)      (3)            (4)
                     │
                     └─►ORPHANED  ◄─── transition on failure / cancellation / partial state recovery
                         (5)
```

Transitions:
- **(1) PENDING**: written by `stage_for_upload` AFTER mkdir of `.inprogress_<uuid>/` AND BEFORE first byte of payload. State file path: `.inprogress_<uuid>/.state`. Atomic via `.state.tmp` + `os.replace`.
- **(2) ACTIVE**: written immediately before first write to the payload file. Heartbeat thread starts now (Layer 3 fast-path begins).
- **(3) COMMITTING**: written after copy completes, before promote-to-target rename starts.
- **(4) COMPLETED**: written after promote-to-target rename succeeds AND target exists. Folder is no longer in staging (renamed); state file moves with it as forensic evidence.
- **(5) ORPHANED**: written by `stage_for_upload` on detected failure (rollback path), OR by recovery sweep when partial-state folder is detected (e.g., post-crash). Cleanup is now allowed (subject to Layer 2 hard-timeout).

**Cleanup decision rule** (canonical Python; the implementer encodes this exactly):

```python
def is_reclaim_eligible(folder: Path, *, now: float, config: StagingConfig) -> bool:
    """Returns True iff cleanup_orphans may delete this folder.

    Implements §13.19 active-upload deletion-race correctness invariant.
    All three gates MUST pass; ANY false ⇒ skip + log staging.cleanup.skipped.
    """
    state = read_state_file(folder)  # returns ORPHANED if state file missing OR unreadable
    folder_age = now - folder.stat().st_mtime
    heartbeat_age = now - read_heartbeat_mtime(folder, default=folder.stat().st_mtime)

    # Layer 1: state-file gate (CORRECTNESS)
    if state not in (StagingState.ORPHANED,):
        return False

    # Layer 2: hard-timeout floor (CORRECTNESS — defensive even if state says ORPHANED)
    if folder_age < config.max_upload_duration_seconds:  # default 3600 (1h)
        return False

    # Layer 3: heartbeat fast-path (MITIGATION per Manifest §4.9 — already implied by Layer 2 unless heartbeat-only fast-reclaim path is configured)
    if heartbeat_age < config.heartbeat_threshold_seconds:  # default 60
        return False

    return True
```

For Cat 1 in §13.11 (`.inprogress_<uuid>/` orphans), the same rule applies: state-file gate + hard-timeout + heartbeat-threshold. The heartbeat-threshold of 60s is now the FAST path (when heartbeat is alive); the hard-timeout of 1h is the FLOOR (always).

#### 13.19.4 Race scenarios prevented

The 3-layer defense prevents these scenarios that pure heartbeat-based cleanup CANNOT handle:

| Scenario | Pre-§13.19 outcome | Post-§13.19 outcome |
|----------|--------------------|----------------------|
| Heartbeat thread crashes mid-copy (slow upload, e.g., 90s over slow SMB; heartbeat dies at 30s; cleanup runs at 65s) | ❌ Active folder deleted at 65s (heartbeat older than 60s threshold). Race condition confirmed. | ✅ State file says `ACTIVE`; Layer 1 gate fails; cleanup skips. Even if state file is corrupted, Layer 2 hard-timeout (1h) skips. |
| Cleanup races with `stage_for_upload` start (mkdir done, state file not yet written) | ❌ State unknown; Cat 1 heartbeat threshold 60s allows immediate reclaim. | ✅ State file written BEFORE first byte; if cleanup runs in the tiny window before state write, Layer 2 hard-timeout (mtime < 1h) skips. |
| Crash between mkdir and state-file write (system crash) | ❌ Folder orphaned silently; pre-§13.19 reclaimed at 60s. | ✅ Layer 2 hard-timeout (1h) protects; recovery sweep on next boot writes ORPHANED state and the eventual reclaim is safe. |
| State file corruption (rare; partial write recovered to garbage) | N/A | ✅ Layer 2 hard-timeout independent of state file; folder protected for 1h. By 1h, recovery sweep will have rewritten state cleanly. |
| Adversarial: malicious heartbeat-only override that disables hard-timeout | ❌ Cleanup deletes active uploads. | ✅ Layer 2 is a hard floor; cannot be disabled by heartbeat manipulation. CI static check (§13.19.5) detects code that bypasses Layer 2. |

#### 13.19.5 Acceptance + static checks (build-blocking — Batch 19E authored)

- [ ] **Test (race-prevention, Layer 1 + 3)**: stage_for_upload writes 1MB payload over a slow injected SMB connection (effective rate 10KB/s ⇒ 100s upload). Inject a heartbeat-thread crash at t=30s. Trigger cleanup_orphans at t=65s (heartbeat older than 60s threshold). **Acceptance**: folder is NOT deleted; state file says ACTIVE; cleanup logs `staging.cleanup.skipped` with `reason='state_active'`.
- [ ] **Test (race-prevention, Layer 2 hard-timeout)**: simulate state-file corruption (write `XYZ` instead of valid state). Trigger cleanup_orphans within `MAX_UPLOAD_DURATION` of folder mtime. **Acceptance**: folder is NOT deleted; cleanup logs `staging.cleanup.skipped` with `reason='hard_timeout_floor'`.
- [ ] **Test (recovery)**: simulate post-crash state where folder exists with no state file. After `MAX_UPLOAD_DURATION` elapses, cleanup_orphans runs. **Acceptance**: folder IS deleted; cleanup logs `staging.cleanup.completed` with `reason='hard_timeout_elapsed'`.
- [ ] **Test (state file atomic transitions)**: concurrent reader during state file write observes either old state OR new state, NEVER partial / corrupt content (verified via filesystem `os.replace` atomicity contract).
- [ ] **Test (AI-coder regression)**: synthetic broken implementation that reclaims based ONLY on heartbeat staleness (skipping state file + hard-timeout checks) FAILS the race-prevention test in §13.19.5 line 1. This test exists to catch regressions where an implementer "simplifies" cleanup to use only heartbeat — it MUST fail.
- [ ] **Static check (CI grep + AST)**: `cleanup_orphans` code path includes a call to `read_state_file(...)` AND a comparison to `config.max_upload_duration_seconds` AND a comparison to `config.heartbeat_threshold_seconds`. Missing any of the three checks fails the build.
- [ ] **Static check**: `MAX_UPLOAD_DURATION` is read from Configuration (NOT hardcoded); default value documented at 3600s (1h); operator-tunable per `staging.max_upload_duration_seconds` config key.
- [ ] **Static check (post-review tightening)**: `UploadStagingService.cleanup_orphans` signature has zero parameters besides `self` (no `max_age_seconds`, no `max_upload_duration_seconds`, no per-call override path). Threshold MUST be sourced from `self._staging_config.max_upload_duration_seconds`. CI grep + AST guard on the method definition + every call site enforces this — prevents drift back to per-call-parameter ambiguity.

#### 13.19.6 What §13.19 does NOT change

- ❌ Does NOT modify Manifest §4.9 — heartbeat IS mitigation per governance, unchanged. The Manifest's `ما لا يَجوز نَسخه` clause ("اعتِبار heartbeat invariant بَدَلاً من mitigation") is honored: heartbeat (Layer 3) IS mitigation; the correctness invariant comes from Layers 1 + 2 (state file + hard timeout) which are independent of heartbeat.
- ❌ Does NOT modify §13.4's "heartbeat = mitigation, NOT correctness invariant" decision — that statement is correct as-is. §13.19 adds the correctness mechanism alongside, not in place of, heartbeat.
- ❌ Does NOT remove the F-011 KNOWN LIMITATION marker — heartbeat-as-mitigation remains a documented limitation. §13.19 reduces the BLAST RADIUS of that limitation: a heartbeat failure can no longer cause an active-upload deletion (only delays orphan reclaim from 60s to 1h).
- ❌ Does NOT add `feedback_tripwire_over_speculative_machinery.md` violations — the state file is a single small file, written atomically, transitioning through 5 declared states. Not "speculative machinery"; it is the minimum mechanism that guarantees the correctness invariant.

#### 13.19.7 Why this resolution closes FC-0003

The auditor's escalation: "إن كانت الـ implementation تَتَعامَل مع heartbeat كَـ 'mitigation' ولَيس 'invariant'، يُمكِن أن يَكتب AI كود يُكَرِّر active-upload deletion race." (If the implementation treats heartbeat as mitigation only, an AI may write code that reproduces the active-upload deletion race.)

§13.19 closes this by **separating the correctness contract from the heartbeat contract**:
- The IMPLEMENTER's contract is now §13.19's 3-gate decision rule, NOT heartbeat alone.
- The AI implementer reading §13.19 sees explicit code (§13.19.3 `is_reclaim_eligible` function) that demonstrates the canonical pattern; copying it produces correct behavior.
- The acceptance test at §13.19.5 line "AI-coder regression" specifically catches simplified implementations that fall back to heartbeat-only.
- Manifest §4.9's "heartbeat = mitigation" governance is preserved unchanged; the correctness load moves to §13.19's state-file + hard-timeout layers.

The race condition the auditor flagged CANNOT occur in code that follows §13.19, even if the implementer:
- Writes the heartbeat thread incorrectly.
- Disables the heartbeat thread.
- Has the heartbeat thread crash silently mid-upload.
- Misreads heartbeat staleness due to clock skew.

In all cases, Layer 1 (state file says ACTIVE) OR Layer 2 (hard timeout) protects the active upload.

---

## 14. Backup / Cleanup / Maintenance Jobs Architecture

### 14.1 MaintenanceService (per §6.8)

All maintenance operations are use cases of `MaintenanceService`. Jobs invoke MaintenanceService methods via JobRegistry.

### 14.2 Backup job orchestration

**Decision**: `MaintenanceService.run_auto_backup(context)` composes:
1. Read retention policy: `policy = policy_provider.get_retention_policy(SYSTEM_SCOPE)`.
2. Compute UTC stamp via ClockProvider: `stamp = clock.utc_filename_stamp()`.
3. Request backup: `backup_result = database.create_backup(stamp=stamp)` (Database contract owns mechanics: WAL backup, integrity check, F-015 timeout, F-003 close).
4. If success: `database.cleanup_old_backups(retention_count=policy.backup_retention)`.
5. If success: request secondary copy: `database.copy_to_secondary(backup_path, secondary_path)` (R4-14).
6. Publish event: `BACKUP_CREATED(backup_path, secondary_path)` after-commit.
7. Return `BackupResult(backup_path, secondary_path, warnings)`.

**Behavioral guarantees preserved (R3-5 + F-015 + F-003 + Issue 012 + R4-14 + R7-2)**:
- WAL backup contract (Database owns; Services trusts).
- 120s timeout (Database).
- Explicit close (Database).
- UTC filename (Services provides via ClockProvider).
- Secondary backup (Services orchestrates; Database executes).
- Retention (Services provides count from policy; Database executes cleanup).

### 14.3 Pre-import backup trigger

**Decision**: ImportApplicationService requests pre-import backup via Database contract (per §11.9). MaintenanceService is NOT involved (pre-import backup is import-specific concern).

### 14.4 Scheduled backup cadence

**Decision**: 6-hour cadence preserved as JobDescriptor default. Configurable via JobRegistry override (future enhancement; not first-implementation requirement).

### 14.5 Cleanup / purge tombstones

**Decision**: `MaintenanceService.run_purge_deletions(context)` coordinates a scoped purge operation. The Database transaction is atomic ONLY for DB rows. Filesystem deletion is performed by Services through FileService OUTSIDE the DB transaction. A per-purge-run coordination boundary (NOT a global write_lock) guards against concurrent purges. Mandatory reconciliation handles any DB/filesystem mismatch.

**Phases**:
1. Read retention: `policy = policy_provider.get_retention_policy(SYSTEM_SCOPE)`.
2. Acquire scoped purge coordination boundary (per-purge-run lock; NOT a global write_lock):
   ```
   with maintenance_coordinator.purge_run_lock():
       # Phase A — DB-row purge (atomic at Database transaction level ONLY)
       with database.purge_transaction() as txn:
           purged_ids = txn.purge_old_deletions(retention_days=policy.soft_delete_days)
       # Transaction commits; DB rows are gone before Phase B starts.

       # Phase B — Filesystem deletion (coordinated by Services, NOT inside DB transaction)
       delete_results = file_service.delete_case_folders(purged_ids)
       # FileService records per-case success/failure for the reconciliation step.
   ```
3. Phase C — Mandatory reconciliation (handles any Phase A↔B gap, e.g. crash mid-flight):
   - `known_ids = cases_repository.get_all_ids_including_tombstoned()`.
   - `cleanup_result = file_service.cleanup_orphaned_folders(known_ids)` — removes folders for rows that no longer exist.
   - For surviving orphans (folder remains after row purge → `phase='phase_a_dangling_folder'`, OR folder gone but row not yet purged → `phase='phase_b_dangling_row'`), publish `maintenance.orphan_reconciliation_failed` event (canonical per Cross-Cutting §6.1 Batch 19F semantic split — payload: `stuck_folders`, `purge_run_id`, `phase`). **Single-Owner Rule**: only Services publishes this event; this is NOT `audit_log.failure` (which is Database's BUG-06 audit-write threshold per Semantic A).
4. Publish `DELETIONS_PURGED(purged_ids)` after-commit (Phase A commit).
5. Return `PurgeResult(purged_count, deleted_folder_count, reconciled_count, surviving_orphan_count)`.

**Behavioral guarantees preserved — restated in cross-store terms (Patch 1 #20 + F-014)**:
- **DB-row atomic purge** at the Database transaction level (Phase A).
- **Services-coordinated filesystem deletion** outside the DB transaction (Phase B), under a per-purge-run coordination boundary.
- **Mandatory reconciliation** to detect and surface any DB/filesystem mismatch (Phase C).
- **`maintenance.orphan_reconciliation_failed`** event (canonical per Cross-Cutting §6.1 Batch 19F split) for any surviving orphan after reconciliation. NOT `audit_log.failure` (which is the Database BUG-06 audit-write threshold per Semantic A).

> **Explicit non-goal**: this is NOT a single ACID transaction spanning DB + filesystem. Filesystem operations cannot participate in the Database transaction. The Phase A↔B gap is intentionally tolerated and recovered by Phase C reconciliation. The previous "single global write_lock around DB + folder delete" mechanism (current `Patch 1 #20`) is NOT carried into the future architecture; only its behavioral intent (no permanent DB/filesystem mismatch) is preserved through Phase A + Phase B + Phase C decomposition.

### 14.6 Daily reset

**Decision**: per §8.16 — published as event, main thread executes via Lifecycle adapter. MaintenanceService is NOT directly involved (NotificationCycleService publishes the trigger).

### 14.7 Old file cleanup

**Decision**: `cleanup_orphaned_folders` is called by purge_deletions (reconciliation) AND by a separate scheduled job for proactive cleanup. F-028 5-min age guard preserved.

### 14.8 Dead-letter cleanup

**Decision**: dead-letter clear is part of midnight reset (per §8.16). NotificationCycleService.reset_daily invokes `dead_letter_service.clear_all()` via main-thread executor.

### 14.9 Retention policy consumption

**Decision**: typed `RetentionPolicy` from PolicyProvider:
```
@dataclass(frozen=True)
class RetentionPolicy:
    soft_delete_days: int       # default 30
    history_days: int            # default 365
    backup_retention_count: int  # default 30
    staging_max_age_seconds: int # default 3600
    generation: int
```

**No hardcoded retention values** in Services (current weakness 4.6 resolved).

### 14.10 Database calls

**Decision**: maintenance Services call Repository / Database contracts ONLY. Zero raw SQL.

### 14.11 Failure behavior

| Job | Failure behavior |
|-----|------------------|
| auto_backup | Log + Sentry forward + publish DB_HEALTH_DEGRADED on secondary copy failure (F-012 preserved); next tick retries |
| db_optimize | Log + skip; next tick retries |
| history_cleanup | Log + Sentry forward; partial cleanup acceptable; next tick retries |
| purge_deletions | If Phase A (DB-row purge) fails: log + Sentry forward + DB transaction ROLLBACK + skip Phase B + retry next tick. If Phase B (FileService deletion) partially fails: log per-case failure + continue + Phase C reconciliation surfaces surviving orphans via `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split) on this run AND subsequent runs. If Phase C reconciliation itself fails: log + Sentry forward; next run re-attempts reconciliation. |
| disk_usage_check | Log + skip; next tick retries; CRITICAL state re-emits every tick (preserved) |
| staging_cleanup | Log + skip; non-fatal |
| change_log_heartbeat | Log + skip silently if persistence off (current behavior preserved) |

### 14.12 Audit / logging

**Decision**: maintenance jobs write audit rows via Database audit contract (operation='maintenance.<job_id>'). Services composes context (actor=SYSTEM, scope=None).

### 14.13 Role restrictions (per §7.4)

- `change_log_heartbeat`: SERVER_ONLY.
- All other maintenance: SERVER_OR_STANDALONE.
- Client: NO maintenance jobs (data is on server).

### 14.14 Forbidden in maintenance Services

- ❌ `import sqlite3; sqlite3.connect(...).backup(...)` (Database contract owns).
- ❌ `from server import rpc_app; rpc_app.record_change(...)` (Manifest §6 anti-pattern; per §4.3 split: Services emits trigger, Communication owns transport).
- ❌ `from utils import app_config` for backup paths (Configuration future §6 — typed policy injection).
- ❌ Hardcoded retention values.
- ❌ Direct database.optimize_database() if it bypasses Repository contract (acceptable as long as Database exposes this as part of contract).

### 14.15 Acceptance for maintenance architecture

- [ ] Test: run_auto_backup invokes Database.create_backup with UTC stamp (Issue 012).
- [ ] Test: backup primary fails ⇒ Database fallback engaged ⇒ secondary copy requested.
- [ ] Test: backup primary + secondary both fail ⇒ DB_HEALTH_DEGRADED published.
- [ ] Test: run_purge_deletions ⇒ Phase A DB-row purge atomic at the Database transaction level; Phase B folder deletion via FileService coordination OUTSIDE the DB transaction; Phase C reconciliation publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split) for any surviving orphans.
- [ ] Test: simulated crash between Phase A commit and Phase B completion ⇒ next run's Phase C reconciliation cleans up the orphan folder and publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split).
- [ ] Test: concurrent purge attempts ⇒ second one blocked by per-purge-run coordination boundary (NOT by a global write_lock).
- [ ] Test: run_disk_usage_check ⇒ state machine transitions correct; CRITICAL re-emits every tick.
- [ ] Test: change_log_heartbeat publishes trigger event ⇒ Communication subscriber records change.
- [ ] Test: client mode boot ⇒ maintenance jobs NOT registered.
- [ ] Static check: zero raw `sqlite3.connect(...).backup(...)` in MaintenanceService.
- [ ] Static check: zero `from server import rpc_app` in MaintenanceService.
- [ ] Static check: zero hardcoded retention literals in MaintenanceService.
- [ ] Static check: zero references to a "global write_lock" pattern in MaintenanceService (per-purge-run coordination only).
- [ ] Manifest cross-reference: §4.3 (heartbeat split), §5 (backup discipline + scoped purge coordination + reconciliation invariants — NOT a single ACID transaction across DB + filesystem).

---

## 15. Reliability / Retry / Circuit Breaker Boundary

### 15.1 Reliability primitive (Horizontal — per Manifest §4.2)

**Decision**: Reliability primitive owns:
- Circuit breaker state machine (3-state, dual-clock, atomic snapshot — current `circuit_breaker.py` mechanics).
- Retry primitives (RetryPolicySpec + executor).
- Backoff strategies (FIXED / EXPONENTIAL / EXPONENTIAL_JITTER).
- Timeout primitives.

**Services consumes** via injected contracts. Services does NOT own state machine internals.

### 15.2 Circuit breaker consumption

**Decision**: Services consumes `CircuitBreaker` instances injected at boot:
```
class CircuitBreaker(Protocol):
    def snapshot_and_try_reset(self) → tuple[bool, bool]: ...  # (was_open, is_open_after) — H-3 atomic
    def record_success(self) → None: ...
    def record_failure(self) → None: ...
    @property
    def is_open(self) → bool: ...
```

**Behavioral guarantees preserved (CB-01 + H-3 + dual-clock + Batch 10 + NTP backward step + callbacks-outside-lock)**:
- CB-01: count >= max ⇔ opened_at is not None.
- H-3: atomic snapshot_and_try_reset.
- Dual-clock (wall + monotonic) for NTP backward step protection.
- Callbacks invoked outside lock.
- Reset() distinct from record_success.

### 15.3 Retry policies via Reliability primitive

**Decision**: 6 ad-hoc retry implementations (current weakness 3.4) consolidated via Reliability primitive's executor:
```
result = reliability.retry(
    callable=lambda: file_manager.copy_with_retry(...),
    policy=RetryPolicySpec(max_attempts=3, backoff=EXPONENTIAL, ...),
)
```

**Sites that retry today**:
- scheduler reschedule (5 + decay) → Reliability primitive.
- file_manager SMB retry (3 × 0.2/0.4/0.8) → Reliability primitive.
- upload_staging SMB retry (3 × 0.1/0.3) → Reliability primitive.
- excel_exporter replace retry (3 × 0.1/0.2/0.4) → Reliability primitive.
- ical_exporter replace retry (3 × 0.1/0.2/0.3) → Reliability primitive.
- import_writer FTS5 trigger retry (1 retry) → Reliability primitive (with policy max_attempts=2).

### 15.4 Failure classification

**Decision**: failure classification (which exceptions are retryable, which aren't, which bypass breaker) declared in RetryPolicySpec.

**Batch 10 AuthenticationError bypass preserved**: AuthenticationError declared as `non_retryable_exceptions` AND `bypass_breaker=True`.

### 15.5 No circuit breaker hidden globals in Services

**Decision**: zero module-level `breaker` globals in Services. CircuitBreaker instances are constructor-injected.

### 15.6 No duplicate retry logic across jobs

**Decision**: zero ad-hoc `for attempt in range(N): try... except: sleep(...)` patterns in Services.

### 15.7 Logging / Diagnostics expectations

**Decision**: Reliability primitive publishes telemetry events (CIRCUIT_BREAKER_OPENED / CLOSED / HALF_OPEN, RETRY_ATTEMPTED, RETRY_EXHAUSTED). Logging subscribes for observability.

### 15.8 Reliability primitive ownership — RESOLVED

Reliability primitive ownership is **confirmed** as **Cross-Cutting Reliability primitive (Horizontal — Shared Foundation)** per Manifest §4.2 (Batch 1) + §7.2 (closed by Batch 1, reaffirmed by Batch 16.1). NOT a separate Reliability layer folder. Cross-Cutting Architecture §11 + Cross-Cutting Implementation Blueprint §17.3 are canonical for `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `FailureClassifier`, `CircuitBreaker`, `CircuitBreakerRegistry`. Services consumes via injected `RetryExecutor` / `RetryPolicy` / `CircuitBreakerRegistry`. As a transitional implementation, Services may use a Reliability adapter that wraps current `utils/circuit_breaker.py` until the Cross-Cutting Reliability code is in place — this is implementation-level transitional, not ownership ambiguity.

### 15.9 Acceptance for reliability boundary

- [ ] Static check: zero `for attempt in range(...)` retry patterns in Services beyond Reliability adapter.
- [ ] Static check: zero module-level `breaker = CircuitBreaker(...)` in Services.
- [ ] Test: scheduler check_cycle + breaker integration via injected breaker (not module global).
- [ ] Test: AuthenticationError ⇒ does NOT increment breaker count (Batch 10).
- [ ] Test: SMB retry consolidated through Reliability primitive (mock counts attempts).

---

## 16. Identity / Policy / Context Consumption

### 16.1 IdentityContext (canonical — Configuration-owned per §6.4.1; Batch 7 / Batch 8 / Batch 10 alignment)

**Decision**: every Application Service method accepts `IdentityContext` as parameter.

**Ownership**: `IdentityContext` is owned by Configuration & Identity (per Configuration Architecture §6.4.1 + Blueprint §8 — Batch 7 canonical). Services consumes the typed dataclass via injection; Services does NOT redeclare the type. The earlier draft local re-declaration with `user: str` + `ContextSource` enum is REMOVED (Batch 10 / NEW-001 alignment with Services Blueprint §9.5).

**Canonical shape** (re-stated from Configuration Architecture §6.4.1 + Services Blueprint §9.5 for cross-reference — single source of truth = Configuration):
```
IdentityContext (frozen Pydantic BaseModel — Configuration-owned):
    actor: str                  # required, sanitized, 1-256 chars (canonical name; renamed from prior `user` per Batch 7)
    actor_kind: ActorKind       # USER | SYSTEM | SCHEDULER | RPC_CALLER | API_TOKEN
    scope: str                  # required, validated against RoleProfile.allowed_scopes
    ip: str | None              # IPv4/IPv6 string for RPC, None for SYSTEM/local
    request_id: str             # required (RPC request id; SYSTEM jobs use 'system:<job-name>:<run-id>')
    correlation_id: str         # required (cross-process tracing id)
    source: IdentitySource | None = None  # rpc | local_ui | system | scheduler | maintenance — annotation, not authorization evidence
```

`ActorKind` and `IdentitySource` enums are also Configuration-owned (per Configuration Architecture §6.4.1 + Blueprint §8.1).

**Forbidden in Services future**:
- ❌ `IdentityContext(user=...)` — canonical field is `actor`.
- ❌ `ContextSource` enum (with values `'ui' | 'rpc' | 'internal_job'`) — canonical is `IdentitySource` (with values `rpc | local_ui | system | scheduler | maintenance`).
- ❌ Local re-declaration of `IdentityContext` dataclass within Services — Configuration owns the type.

### 16.2 SYSTEM IdentityContext for internal jobs

**Per §7.5**: every internal job receives explicit SYSTEM context. Services NEVER reads "active scope" implicitly.

### 16.3 Per-scope policies

**Decision**: PolicyProvider returns per-scope policies. Services passes scope explicitly.

```
threshold = policy_provider.get_threshold_policy(scope=context.scope or SYSTEM_SCOPE)
```

### 16.4 Typed policies

**Decision**: all policies are frozen dataclasses with explicit `generation` field. Per BL future §13 + Configuration future §16.

**Examples**:
- `ThresholdPolicy(alert_days, danger_days, generation)`.
- `NotificationPolicy(notify_expired, repeat_notifications, generation)`.
- `ImportPolicy(batch_size, max_rows, memory_budget, generation)`.
- `RetentionPolicy(soft_delete_days, history_days, backup_retention_count, generation)`.
- `ValidationPolicy(date_format, deadline_required, generation)`.

### 16.5 No raw config reads

**Forbidden in Services**:
- ❌ `from utils import app_config`.
- ❌ `from utils import settings_db`.
- ❌ `from utils import setting_keys`.
- ❌ `from utils import local_settings`.
- ❌ `from utils import secret_store`.

**All consumed via PolicyProvider** (§6.7).

### 16.6 Hidden globals (app_state) policy

**Decision per Manifest §4.12 split**:
- `scope / current_user / current_ip` ContextVars: Configuration & Identity owns.
- `import slot / cancellation`: Services & Jobs owns.
- `pause notifications counter`: UI / Notification ownership.
- Communication writes context vars in middleware; Database reads via contract.

**Services consumes context** EXCLUSIVELY via:
- IdentityContext parameter (preferred).
- ContextVar read at Service entry point IF unavoidable (e.g., legacy adapter).

**Forbidden**: module-level mutable state for identity/scope inside Services (current weakness 4.12).

### 16.7 Policy generation awareness

**Decision**: Application Service captures policy generation at start of operation. Compares against fresh generation post-operation if subsequent operation needed (BL future §13).

**Rationale**: stale policy snapshot mid-operation handled gracefully; fresh fetch only if generation changed.

### 16.8 Stale policy behavior

**Decision**: if policy generation changes mid-operation:
- Current operation completes with snapshot.
- Next operation fetches fresh policy.
- No mid-operation policy reload (avoids inconsistency).

### 16.9 Acceptance for identity/policy

- [ ] Test: every Application Service method has IdentityContext parameter.
- [ ] Test: internal job ⇒ audit row has actor='SYSTEM' (NOT real user).
- [ ] Test: PolicyProvider returns frozen dataclass with generation.
- [ ] Test: settings change ⇒ next PolicyProvider call returns fresh generation.
- [ ] Static check: zero `from utils import app_config|settings_db|setting_keys|local_settings|secret_store` in Services modules.
- [ ] Static check: zero module-level mutable identity/scope state in Services.
- [ ] Manifest cross-reference: §4.12 split (app_state ContextVars).

---

## 17. Database Boundary Contract

### 17.1 Repository contracts

**Decision**: Services consumes Database via Repository contracts. Zero raw SQL in Services.

**Repository contracts (conceptual — Database owns)**:
- `CasesRepository` — find / find_due_for_check / get_by_id / insert_case / update_case / mark_notified_batch / atomic_reset_notified / soft_delete / restore / find_duplicates_by_key / get_all_ids_including_tombstoned.
- `HistoryRepository` — log / cleanup_old_records.
- `ColumnMetaRepository` — get_essential_mapping / get_essential_mapping_with_generation / get_column_for_role_safe / update_column_type / refresh_cache / snapshot.
- `SettingsRepository` — get / set (consumed by Configuration's ConfigStore, NOT directly by Services).
- `DeadLetterRepository` — add / remove / clear_all / list_eligible / count / inspect_all.
- `AuditWriter` — write_with_operation (composed: actor + operation + scope + snapshot).

### 17.2 Transaction scopes

**Decision**: transactions opened via Database contract context managers:
```
with database.atomic_import_transaction(scope, ...) as txn:
    ...

with database.purge_transaction() as txn:
    # atomic for DB rows ONLY; filesystem deletion happens OUTSIDE this block (per §14.5)
    ...
```

**Services does NOT** manage BEGIN/COMMIT/ROLLBACK primitives.

> **Atomicity scope reminder**: a Database transaction is atomic ONLY for the DB rows it touches. It does NOT — and CANNOT — make filesystem operations (folder deletion, file copy, file rename) atomic. Cross-store coordination (DB + filesystem) is achieved by Services through phased orchestration + mandatory reconciliation, NOT by a single transaction (per §14.5).

### 17.3 Audit-with-operation (canonical per Batch 8 / Batch 2 / Batch 7 alignment)

**Decision**: every Application Service that modifies state derives `AuditContext` from explicit `IdentityContext` (per Configuration §6.4.2 + Database §12.1.8), then requests audit write inside transaction.

**Audit write contract**:
```
# Derive AuditContext from explicit IdentityContext (the ONLY canonical constructor):
audit_ctx = AuditContext.from_identity(context, operation='case.create')
# audit_ctx fields: actor, actor_kind, ip, scope, correlation_id, request_id (per Configuration §6.4.2)

txn.write_audit(
    audit_ctx=audit_ctx,
    target_id=case_id,
    snapshot=audit_snapshot,
)
# Database receives explicit audit_ctx; missing → MissingAuditContextError per Database §12.1.8.
```

The earlier draft signature `txn.write_audit(operation=..., actor=context.user, scope=context.scope, target_id=..., snapshot=...)` (legacy field naming + non-canonical contract) is REMOVED (Batch 12 / NEW-001-discovery-4 reconciliation). Canonical is `audit_ctx=audit_ctx`.

**Audit row** is part of the transaction — atomicity preserved.

### 17.4 OCC version checking

**Decision**: OCC primitive owned by Repository (`update_case` contract). Services passes `original_version`; Repository raises `VersionConflictError` on mismatch.

**Services**:
- Receives current version.
- Passes to Repository.
- Catches `VersionConflictError` and surfaces to caller (NOT silent retry — per Manifest §6 anti-pattern resolution).

### 17.5 Generation guard

**Decision**: F-017 / IMP-02 generation guard owned by ColumnMetaRepository + atomic transaction context. Services snapshots at analyze time; passes to commit time; Database verifies.

### 17.6 Mark-notified batch

**Decision**: F-011 BL atomicity owned by CasesRepository. Services calls; trusts atomicity contract.

### 17.7 Search / list / read operations

**Decision**: Services calls Repository find / get methods. Repository returns raw rows (no computed fields per Manifest §6 anti-pattern resolution).

### 17.8 Import write operations

**Decision**: per §11 — Database contract owns transaction; Services orchestrates batches/cancel/progress.

### 17.9 Cleanup / purge operations

**Decision**: per §14.5 — the Database contract owns the DB-row purge transaction (atomic for DB rows ONLY). Services orchestrates filesystem deletion through FileService OUTSIDE the DB transaction, under a per-purge-run coordination boundary (NOT a global write_lock). Mandatory reconciliation handles any DB/filesystem mismatch. The Database is NOT responsible for folder deletion, and the DB transaction does NOT make folder deletion atomic.

### 17.10 Dead-letter persistence

**Decision**: per §10.4 — DeadLetterRepository owns CRUD; DeadLetterService owns lifecycle.

### 17.11 No SQL in Services

**Forbidden**:
- ❌ `import sqlite3` in Services.
- ❌ `conn.execute("...")` in Services.
- ❌ `database.get_connection()` in Services.
- ❌ Raw connection / cursor exposure.

### 17.12 No private API imports

**Forbidden**:
- ❌ `from modules.cases_db import _ALLOWED_CASE_FIELDS` (current weakness 2.6 — leaky abstraction).
- ❌ Any `_*` private import from data layer modules.

### 17.13 Forbidden: import_writer-style direct SQL bypass

**Decision**: import_writer's current pattern (`database.get_connection(); conn.execute("BEGIN IMMEDIATE")`) is REMOVED. Replaced by atomic_import_transaction context manager (Database contract).

### 17.14 Forbidden: Repository-enriched domain fields

**Decision**: Repository returns raw rows; Services enriches via BL. Repository does NOT compute deadline status, days_remaining, or other derived fields.

### 17.15 Acceptance for Database boundary

- [ ] Static check: zero `import sqlite3` in Services modules.
- [ ] Static check: zero `database.get_connection()` calls in Services.
- [ ] Static check: zero raw SQL strings in Services modules.
- [ ] Static check: zero `from modules.cases_db import _*` private imports.
- [ ] Test: Application Service mocks Repository; verifies contract calls.
- [ ] Test: Repository returns raw rows; Services performs all enrichment via BL.
- [ ] Manifest cross-reference: §6 anti-patterns (direct SQL outside repositories, fat repository, leaky abstraction).

---

## 18. Business Logic Boundary Contract

### 18.1 BL is pure deterministic (per BL future §3)

**Decision**: Services consumes BL as pure functions. BL has zero state, zero I/O, zero side effects.

### 18.2 Pure function calls

**Calls Services makes**:
- `business_logic.deadlines.classify(input) → DeadlineStatusResult`.
- `business_logic.notifications.decide_notification(input) → NotificationDecision`.
- `business_logic.dates.parse_date(value, policy) → ParseResult`.
- `business_logic.import_validation.validate_case_row(row, mapping, policy) → ValidationResult`.
- `business_logic.deduplication.compute_dedup_key(input) → DedupKey`.
- `business_logic.status_rules.classify_status(...)` (whatever BL exposes).
- `business_logic.dead_letter_rules.classify_dead_letter(input: DeadLetterDecisionInput) → DeadLetterDisposition` (canonical output type per BL Blueprint §14.4 — renamed from `DeadLetterDecision` per Batch 6 / RCG-005 / F-023).

### 18.3 Typed inputs

**Decision**: every BL function accepts a typed input dataclass. Services constructs these from Repository rows + Configuration policies + ClockProvider.

### 18.4 Typed outputs

**Decision**: every BL function returns a typed result. Services interprets and orchestrates next step (DB write, dispatch, dead-letter enqueue, etc.).

### 18.5 Policy injection

**Decision**: BL never reads Configuration. Services injects typed policy at every BL call.

### 18.6 Current date injection

**Decision**: BL accepts `current_date: date` parameter. Services obtains via ClockProvider.

```
current_date = clock.today()
result = business_logic.deadlines.classify(
    CaseDeadlineInput(case=case, current_date=current_date, policy=threshold_policy)
)
```

### 18.7 No BL global state

**Decision**: BL has zero module-level mutable state. Services does NOT depend on BL globals.

### 18.8 No direct BL calls from UI / Communication

**Decision**: UI and Communication call Application Services. Application Services call BL.

**Rationale**: 
- Manifest §6 anti-pattern: "UI imports repositories" (similar logic for BL).
- Architecture Rules §3 forbidden direct calls.
- Future enforces single entry point through Application Services.

### 18.9 Translating BL results into actions

**Pattern**:
- `DeadlineStatusResult.status` → drives display + downstream classification.
- `NotificationDecision.should_notify` → drives mark-notified + dispatch.
- `NotificationDecision.reason_code` → audit context.
- `ValidationResult.errors` → blocking import.
- `ValidationResult.fixable_items` → user-resolvable wizard step.
- `ValidationResult.warnings` → informational display.
- `DedupKey` → Repository duplicate query.
- `DeadLetterDisposition.action` → enqueue (`RETRY_REQUESTED`) / log_only (`LOG_ONLY`) / expire (`GIVE_UP`) per BL Blueprint §14.5.

### 18.10 No rule duplication

**Forbidden in Services**:
- ❌ Re-implementing deadline classification logic.
- ❌ Re-implementing notification eligibility rules.
- ❌ Parsing dates independently (uses BL.parse_date).
- ❌ Computing dedup keys independently.
- ❌ Validating import rows independently.
- ❌ Classifying dead-letter failures independently.

### 18.11 Acceptance for BL boundary

- [ ] Static check: zero rule logic in Services that duplicates BL function names.
- [ ] Test: Service mocks BL; verifies BL called with correct typed input.
- [ ] Test: changing BL rule ⇒ Service test fails (catches rule re-implementation drift).
- [ ] Static check: BL has zero `from modules.database` imports (BL never reads Repository).
- [ ] Manifest cross-reference: §3.1 (BL position) + BL future §3 (no DB / config / global state).

---

## 19. UI Boundary Contract

### 19.1 UI calls Application Services

**Decision**: UI calls Application Services. UI does NOT call Repository / BL / Configuration internals directly.

**Examples**:
- record_form ⇒ CaseApplicationService.create_case / update_case.
- cases_table ⇒ CaseQueryService.list_cases.
- import_wizard ⇒ ImportApplicationService.analyze_import / commit_import.
- export_action ⇒ ExportApplicationService.export_excel / export_ical.
- manual_check ⇒ NotificationCycleService.run_manual_cycle.

### 19.2 Services return typed results / events

**Decision**: Services return typed result DTOs. UI displays.

**Pattern**:
- `SaveResult(case_id, version, file_warnings)`.
- `CaseListResult(cases, total_count, scope_metadata)`.
- `ImportResult(inserted, updated, skipped, statuses_added, backup_path)`.
- `ExportResult(path, row_count, warnings)`.
- `CycleResult(notified_count, dead_letter_count, errors)`.

### 19.3 Services do NOT show dialogs

**Decision**: Services have zero UI display logic. UI displays results.

**Forbidden in Services**:
- ❌ `from PyQt6.QtWidgets import QDialog | QMessageBox | QWidget`.
- ❌ Direct `notifier.show(...)` (replaced by NotificationDispatcher port + UI adapter — §9).
- ❌ `tray.show_balloon(...)` (replaced by event publication; UI subscribes — §9).

### 19.4 Services do NOT import PyQt

**Decision**: Services core has zero PyQt imports. UI adapters are the ONLY PyQt consumers.

### 19.5 Notification display adapter boundary

**Per §9**: NotificationDispatcher port (Services-owned) + NotificationDisplayAdapter (UI-owned).

### 19.6 Progress reporting

**Decision**: UI provides ProgressCallback to Services. Services invokes per progress unit.

**Pattern**:
```
class ProgressCallback(Protocol):
    def report(self, processed: int, total: int) → None: ...
```

UI implementation marshals to UI thread internally (UI's responsibility).

### 19.7 Cancellation requests

**Decision**: UI provides CancelToken to long-running Services. UI signals cancellation via token.

**Pattern**:
```
cancel_token = CancelToken()
# UI thread: cancel_token.request() on user click.
# Service: checks cancel_token.requested at boundaries.
```

### 19.8 Import issue inspector data

**Decision**: ImportApplicationService.analyze_import returns ImportReport with structured fixable_items + warnings. UI renders.

### 19.9 No UI state mutation from background jobs

**Decision**: background jobs (scheduler) NEVER call UI directly. Jobs publish events; UI subscribes via Eventing primitive.

**Forbidden**:
- ❌ Scheduler → UI widget mutation.
- ❌ Background job → QApplication.processEvents().
- ❌ Background job → tray.show_balloon (use event_bus.publish + UI subscriber).

### 19.10 Acceptance for UI boundary

- [ ] Static check: zero `from PyQt6` imports in Services modules (other than UI adapter implementation).
- [ ] Static check: zero direct `notifier.show` calls outside UI adapter.
- [ ] Static check: zero `tray.show_balloon` calls in Services (use event publication).
- [ ] Test: UI cancel request ⇒ Service exits gracefully + ROLLBACK if applicable.
- [ ] Test: Service progress ⇒ UI receives updates (via callback).
- [ ] Manifest cross-reference: §4.10 (notifier 4-way split) + §4.16 (tray UI surface).

---

## 20. Communication Boundary Contract

### 20.1 RPC endpoints call Application Services

**Decision**: Communication endpoints (server.rpc_app) are thin wrappers that delegate to Application Services.

**Endpoint shape**:
```python
# In Communication layer (NOT Services):
def rpc_create_case(request: RpcRequest) → RpcResponse:
    # 1. Auth (Communication owns)
    user, ip = authenticate(request)
    # 2. Build IdentityContext (Communication composes — canonical fields per Configuration §6.4.1 + Batch 7 / Batch 8)
    context = IdentityContext(
        actor=actor,                          # canonical name (renamed from `user` per Batch 7)
        actor_kind=ActorKind.USER,            # or RPC_CALLER / API_TOKEN per auth path
        scope=request.scope,
        ip=ip,
        request_id=request.id,
        correlation_id=request.correlation_id or request.id,
        role=current_role,
        source=IdentitySource.rpc,
    )
    # 3. Deserialize input
    input = CreateCaseInput.from_dict(request.payload)
    # 4. Call Application Service (which Services & Jobs owns)
    result = case_application_service.create_case(input, context)
    # 5. Serialize output
    return RpcResponse(payload=result.to_dict())
```

### 20.2 Communication does NOT own use-case orchestration

**Decision**: Communication is transport. Application Services own orchestration.

**Forbidden in Communication**:
- ❌ `cases_db.insert_case(...)` direct calls (use Application Service).
- ❌ BL function calls directly (use Application Service).
- ❌ Multi-step orchestration in RPC handler body.

### 20.3 Services do NOT own transport

**Decision**: Services do NOT know about HTTP / RPC / sockets / tokens.

**Forbidden in Services**:
- ❌ `from server import rpc_app` (Manifest §6 anti-pattern, current weakness 2.4 + 4.2).
- ❌ HTTP request / response handling.
- ❌ Token verification.

### 20.4 Long-running job submission / status

**Decision**: 
- For long-running operations (import, export, backup): Communication endpoint submits via Application Service; receives a job_id; client polls via separate status endpoint.
- Or: Communication endpoint waits synchronously (current pattern for most operations).

**Open Question §28**: dedicated long-running job status API — left for Communication/future to decide.

### 20.5 Idempotency keys

**Decision**: Communication may pass `request_id` (idempotency key) into Application Service. Service uses for dispatch idempotency (per §9.7).

### 20.6 Authentication / IdentityContext from Communication

**Per §16 + Configuration future §11**: Communication authenticates and constructs IdentityContext. Services receives.

### 20.7 Result serialization

**Decision**: Communication serializes result DTOs. Services returns typed dataclasses (no JSON awareness).

### 20.8 No _RemoteModule style mutation

**Decision**: per Manifest §6 anti-pattern + sys.modules monkey-patch removal — Services does NOT depend on Communication mutating module references.

### 20.9 No Services calling rpc_app internals

**Decision**: Services do NOT import `server.rpc_app` for ANY purpose. The current `R5-4 heartbeat` violation (scheduler imports rpc_app.record_change) is REMOVED via Manifest §4.3 split:
- Services publishes `HEARTBEAT_TRIGGERED` event (or scheduled job emits).
- Communication subscribes; calls `record_change('heartbeat')` itself.

### 20.10 change_log integration

**Per Manifest §4.3 + Manifest §5 (change_log persist-first)**:
- Services publishes events (CASE_ADDED, IMPORT_COMPLETED, etc.).
- Communication consumes events; emits change_log rows for clients.
- Persist-first invariant owned by Database engine + Communication coordination.

### 20.11 Acceptance for Communication boundary

- [ ] Static check: zero `from server` imports in Services modules.
- [ ] Static check: zero `rpc_app.*` calls in Services.
- [ ] Test: RPC endpoint delegates to Application Service (mock verifies).
- [ ] Test: Communication subscriber receives Service events ⇒ emits change_log.
- [ ] Test: heartbeat job publishes event ⇒ Communication subscriber records (verifies §4.3 split).
- [ ] Manifest cross-reference: §4.3 (scheduler heartbeat split), §6 (sys.modules monkey-patch anti-pattern, scheduler ↔ rpc_app coupling).

---

## 21. Eventing / Observability Contract

### 21.1 Eventing primitive (Horizontal — per Manifest §4.11)

**Decision**: event publication mechanism owned by Eventing primitive (Shared Foundation / Horizontal). Services publishes; Eventing routes; subscribers receive.

**Services does NOT** own:
- Subscriber registry mechanics.
- Cross-thread marshalling primitive.
- Strong-ref handler bookkeeping.
- Destroyed-widget guards (UI adapter concern).

### 21.2 Event types Services publishes

**From cycle**:
- CYCLE_STARTED(trigger, scope, current_date)
- CYCLE_COMPLETED(notified_count, dead_letter_count, errors_count, duration)
- NOTIFICATION_DISPATCHED(case_id, dispatch_target)
- DEAD_LETTER_ENQUEUED(case_id, reason, retry_after)
- DEAD_LETTER_DELIVERED(case_id, attempts)
- DEAD_LETTER_EXPIRED(case_id, reason)
- DEAD_LETTER_OVERFLOW(dropped_count, kept_count)
- MIDNIGHT_RESET_REQUESTED (existing — preserved)

**From import/export**:
- IMPORT_STARTED(scope, row_count, source_path)
- IMPORT_COMPLETED(inserted, updated, skipped, statuses_added, backup_path) — published by Application Service post-commit (solves KNOWN LIMITATION)
- IMPORT_CANCELLED(processed_rows)
- IMPORT_FAILED(error_class, error_message, backup_path)
- EXPORT_COMPLETED(target_path, row_count, format)

**From case service**:
- CASE_ADDED(case_id, scope) — preserved
- CASE_UPDATED(case_id, scope) — preserved
- CASE_SOFT_DELETED(case_id, scope)
- CASE_RESTORED(case_id, scope)

**From maintenance**:
- BACKUP_CREATED(backup_path, secondary_path)
- BACKUP_FALLBACK_USED(reason)
- HISTORY_CLEANED(rows_removed)
- DELETIONS_PURGED(purged_ids)
- DB_HEALTH_DEGRADED(reason, free_bytes, total_bytes, free_fraction, path) — preserved
- `maintenance.orphan_reconciliation_failed(stuck_folders, purge_run_id, phase)` — preserved (with future dedup TBD via Logging contract). Canonical per Cross-Cutting §6.1 Batch 19F semantic split. The pre-Batch-19F `AUDIT_LOG_FAILURE(stuck_folders)` framing was an overload of Database's `audit_log.failure` event (Semantic A — audit-write threshold) and is RETIRED for Services orphan-reconciliation contexts.
- DISK_USAGE_TRANSITION(from_level, to_level)
- HEARTBEAT_TRIGGERED — published by Service; Communication subscribes (§4.3 split)

**From scheduler**:
- CIRCUIT_BREAKER_OPENED — preserved
- CIRCUIT_BREAKER_CLOSED — preserved
- SCHEDULER_INTERVAL_CHANGED — subscribed (Configuration publishes)
- JOB_STARTED / JOB_SUCCEEDED / JOB_FAILED / JOB_MISSED (per §7.10)

### 21.3 Event payload principles

**Decision**:
- Payload is typed dataclass (frozen).
- Payload contains only data needed by subscribers (no implementation references).
- No raw rows / no PII beyond what subscribers absolutely need.
- Payload is JSON-serializable (Eventing primitive may serialize for cross-process delivery).

### 21.4 Idempotency

**Decision**: events with potential duplicate delivery (e.g., retry after transient publish failure) carry `event_id` + `idempotency_key`. Subscribers use to dedupe.

### 21.5 Event-after-commit rule

**Decision (final, mandatory)**: events that announce state changes are published ONLY after the corresponding transaction commits.

**Pattern**:
```
result = repository.transaction_commit(...)
event_publisher.publish(STATE_CHANGED, payload, after_commit=True)
```

**Rationale**: 
- Pre-commit publish + post-commit rollback ⇒ subscribers act on phantom state.
- Manifest §6 anti-pattern: "event publish before DB commit".

### 21.6 Local synchronous guarantee vs cross-process

**Decision**:
- **Local subscribers** (in-process): receive event synchronously after publish (current pattern preserved at Eventing primitive level).
- **Cross-process subscribers** (multi-client, multi-server): require Eventing/future to design transport. Out of scope for first Services implementation.

### 21.7 Relationship with Logging / Diagnostics

**Decision**: Logging subscribes to many Service events for observability + metrics. Logging owns:
- Log line formatting per event.
- Metrics counters (CYCLE_COMPLETED counter, IMPORT_COMPLETED rate, etc.).
- Dashboard payload.

Services publishes; Logging interprets.

### 21.8 Relationship with Configuration Eventing

**Open Question §28**: Configuration future references Eventing for cross-process config invalidation (Configuration future §22). Whether the same Eventing primitive serves both is open.

### 21.9 What is blocked until Eventing/future

**Blocked**:
- Cross-process event delivery (multi-client, multi-server).
- Remote dead-letter inspection.
- Remote job status streaming.
- Cross-process config invalidation propagation.

**Not blocked**:
- In-process event publication (current event_bus mechanism continues to back the Eventing primitive until future replaces).
- Service event design (this section).

### 21.10 Acceptance for Eventing/Observability

- [ ] Test: every state-changing event published AFTER commit (verify with mock that publish is called post-COMMIT).
- [ ] Test: zero pre-commit event publication (CI grep / static check).
- [ ] Test: typed payload validation (subscribers receive expected shape).
- [ ] Test: Logging subscribes to CYCLE_COMPLETED and increments counter.
- [ ] Manifest cross-reference: §4.11 (Eventing primitive), §5 (eventing/main-thread marshalling).

---

## 22. Worker / Thread / Cancellation Architecture

### 22.1 Worker pool / executor abstraction

**Decision**: Services has a single worker pool abstraction for background execution. Long-running operations submit to this pool.

**Conceptual surface**:
```
class WorkerPool(Protocol):
    def submit(self, callable, *args, **kwargs) → WorkerHandle: ...
    def shutdown(self, timeout_seconds: float, drain: bool = True) → ShutdownReport: ...
```

**Implementation**: ThreadPoolExecutor backed (or QThreadPool adapter for UI-side work). Services core uses standard ThreadPool; UI adapter may swap.

### 22.2 Cancellation tokens

**Decision**: every long-running Service operation accepts CancelToken. Token checked at boundaries (per batch, per case, per row).

```
class CancelToken(Protocol):
    @property
    def requested(self) → bool: ...
    def request(self) → None: ...
    def reset(self) → None: ...
```

### 22.3 Progress reporting

**Decision**: ProgressCallback contract (per §19.6). Services invokes per progress unit.

### 22.4 Bounded worker drain

**Decision**: shutdown drains workers within bounded time (default 10 seconds; per-job override).

**Drain semantics**:
- Existing tasks signaled to cancel.
- Wait up to timeout for graceful exit.
- After timeout: log WARNING per still-running task.
- Daemon thread fallback (process exit kills zombies).

**Behavioral guarantee preserved**: current scheduler 10s shutdown timeout pattern preserved at WorkerPool level.

### 22.5 No unsafe thread terminate

**Decision**: NEVER force-terminate threads. Always cooperative cancellation.

**Rationale**:
- Cooperative cancellation preserves transaction atomicity (cancellation point inside transaction ⇒ ROLLBACK).
- Force-terminate corrupts SQLite WAL (per `feedback_testing_db_shutdown.md`).

### 22.6 UI-thread marshalling

**Decision**: UI-thread marshalling EXCLUSIVELY via UI adapter port. Services core does NOT call QTimer / QMetaObject / pyqtSlot.

**Rationale**:
- Architecture Rules §3 + Manifest §6 anti-pattern.
- Eventing primitive owns marshalling for cross-thread events (UI adapter implements).

### 22.7 Transaction rollback on cancellation

**Decision**: cancellation inside transaction ⇒ exception ⇒ context manager rollback ⇒ no partial commit.

**Behavioral guarantee preserved**: CR-01 import atomicity (Cancel = ROLLBACK + (0,0,0,0)).

### 22.8 Shutdown behavior

**Decision per Lifecycle coordination**:
1. Lifecycle calls SchedulerPort.stop() → drain jobs.
2. Lifecycle calls WorkerPool.shutdown() → drain workers.
3. Lifecycle calls DeadLetterService.shutdown() → flush pending.
4. Lifecycle calls Application Services (if needed).

Services declares "stop hooks" via Lifecycle contract; Lifecycle owns ordering.

### 22.9 Job timeout policy

**Decision**: per-job timeout declared in JobDescriptor. WorkerPool enforces.

### 22.10 Resource cleanup

**Decision**: Services use context managers (`with` blocks) for resource acquisition. WorkerPool ensures cleanup runs on cancellation.

### 22.11 Acceptance for worker/thread architecture

- [ ] Test: cancel during long-running import ⇒ ROLLBACK + workers exit within timeout.
- [ ] Test: shutdown signaled ⇒ all workers drain within bounded time.
- [ ] Test: long-running task without CancelToken ⇒ static check fails (or explicit opt-out documented).
- [ ] Static check: zero direct `QThread` / `QTimer.singleShot` / `QMetaObject.invokeMethod` in Services core.
- [ ] Static check: zero `thread.daemon = False` for non-Lifecycle-managed threads.
- [ ] Manifest cross-reference: §6 anti-pattern (worker threads without cancellation/drain).

---

## 23. Error / Failure Behavior

| Failure | Services behavior | Owner | Retry? | Rollback? | User-visible? | Logging/event |
|---------|------------------|-------|--------|-----------|---------------|---------------|
| **Scheduler job failure (generic)** | Catch + log + Sentry forward + circuit breaker increments (if applicable) | Services + Reliability | Yes (next tick) | N/A | No (unless breaker opens) | JOB_FAILED event |
| **Check cycle failure** | Catch at run_protected_cycle level + breaker increment + lock release | NotificationCycleService | Yes (next tick) | N/A | No (unless breaker opens; balloon fires) | CIRCUIT_BREAKER_OPENED if threshold met |
| **AuthenticationError in cycle** | Catch + log + DO NOT increment breaker (Batch 10 preserved) | Services | Yes (next tick) | N/A | Yes (token-expired UI prompt) | Auth-specific event |
| **Notification dispatch failure** | BL.classify_dead_letter ⇒ DeadLetterService.enqueue | Services + BL | Yes (next eligible cycle) | N/A | No (silent retry) | DEAD_LETTER_ENQUEUED |
| **Mark-notified failure** | BL.classify_dead_letter ⇒ DeadLetterService.enqueue + skip dispatch | Services + BL + Database | Yes (next eligible cycle) | Per-batch (Repository owns atomicity) | No | DEAD_LETTER_ENQUEUED |
| **Dead-letter persistence failure** | Log + WARN + in-memory continues (best-effort persistence) | Services + Database | N/A (in-memory authoritative for current process) | No | No | Internal log only |
| **Dead-letter overflow (capacity exceeded)** | Partial fill + WARN log + DEAD_LETTER_OVERFLOW event | Services | N/A | No | No (operator concern) | DEAD_LETTER_OVERFLOW event |
| **Import validation failure (per row)** | Append to ValidationResult.errors / warnings; processing continues for collection | Services + BL | No (user fixes) | N/A | Yes (UI issue inspector) | None per-row |
| **Import: fixable_items present** | Reject before transaction (F-020 preserved) | Services | No | N/A | Yes (UI prompts user) | IMPORT_FAILED event |
| **Import transaction failure** | ROLLBACK + ImportFailedError raised + backup_path included | Services + Database | No (user retries after fix) | Yes (entire transaction) | Yes (user sees error + backup path) | IMPORT_FAILED event |
| **Import generation mismatch** | StaleSnapshotError ⇒ ImportFailedError ⇒ user re-analyzes | Services + Database | No | Yes | Yes | IMPORT_FAILED with reason=STALE_SNAPSHOT |
| **Pre-import backup primary fails** | Database fallback (F-38) → Database returns backup_path | Database | Internal (within Database contract) | N/A | No (transparent to user) | BACKUP_FALLBACK_USED event |
| **Pre-import backup primary + fallback fail** | BackupRequiredError ⇒ ImportFailedError ⇒ import aborts BEFORE transaction | Database raises; Services aborts | No | N/A | Yes (user prompted for free disk) | DB_HEALTH_DEGRADED event |
| **Import cancellation** | ROLLBACK + return (0,0,0,0,backup_path) | Services + Database | N/A | Yes | Yes (UI shows cancellation) | IMPORT_CANCELLED event |
| **File staging failure** | Raise classified exception (ShareUnreachable / NotFound / etc.) ⇒ caller decides retry | Services | Per Reliability primitive policy | No (no transaction yet) | Yes (UI shows tailored remediation) | Internal log |
| **File copy failure (case_service)** | Append warning to SaveResult.file_warnings; continue | Services | No (DB-row authoritative) | No (DB row persists) | Yes (warnings displayed) | Internal log |
| **File copy failure + DB update failure** | CLI-14/CAS-01 compensating delete of copied files + surface failures | Services + FileService | No | DB row commits before files | Yes (warnings + DB state) | Internal log |
| **Export write failure** | Raise + delete partial file | Services | No (user retries) | Partial file deleted | Yes (error dialog) | Internal log |
| **Backup failure (auto_backup)** | Log + Sentry + DB_HEALTH_DEGRADED on secondary copy fail; next tick retries | Services + Database | Yes (next tick) | N/A | No (unless health degraded) | DB_HEALTH_DEGRADED event |
| **Cleanup/purge failure** | If atomic phase: ROLLBACK + log + Sentry + retry next tick. If reconciliation: `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split) | Services + Database + FileService | Yes (next tick) | Atomic phase yes | No (operator concern) | `maintenance.orphan_reconciliation_failed` event (NOT `audit_log.failure` — that's Database's BUG-06 Semantic A) |
| **Policy retrieval failure** | Use last-known-good cached policy + WARN + retry next call | Services PolicyProvider | Yes (next call) | N/A | No | Internal log |
| **IdentityContext missing** | Raise IdentityRequiredError + reject operation | Services | No | No (no operation started) | Yes (Communication returns 401) | Internal log |
| **Database unavailable** | Raise DatabaseUnavailableError ⇒ caller decides | Services + Database | Per Reliability primitive | N/A | Yes (UI shows degraded state) | DB_HEALTH_DEGRADED event |
| **Communication disconnected (client mode)** | Job not registered (CLIENT_FORBIDDEN); UI shows disconnected state | Communication + UI | N/A | N/A | Yes | CommunicationDisconnected event |
| **Eventing primitive unavailable** | Best-effort: log + continue (event publication is observability, not state) | Services + Eventing | No (event lost) | No | No | Internal log |
| **Cancellation request mid-job** | Cooperative cancellation at next boundary + ROLLBACK if applicable | Services + WorkerPool | No (user-initiated) | Yes (if transaction open) | Yes (UI shows cancellation) | Job-specific event |
| **Shutdown mid-job** | Cooperative cancellation + bounded drain + log if exceeded timeout | Services + WorkerPool + Lifecycle | No (process exiting) | Yes (if transaction open) | No (process exiting) | Internal log |

### 23.1 Failure isolation principle

**Decision**: failure in one operation MUST NOT cascade to unrelated operations. Each Application Service operation is isolated; each job is isolated; each event subscriber is isolated.

### 23.2 Sentry forwarding

**Decision**: every uncaught exception in Services forwarded to Sentry via Logging contract (Batch 07 / Snake.md 6.7 preserved at adapter / Logging level).

### 23.3 No silent partial failures

**Decision**: per Manifest §6 anti-pattern — every partial failure either:
- Surfaces as warning in result DTO (file_warnings, validation warnings).
- Publishes events per context (canonical names per Cross-Cutting §6.1 + §7.4.1 EventNames):
  - `dead_letter.enqueued` — dead-letter queue enqueue (Services).
  - `maintenance.orphan_reconciliation_failed` — Services Phase C orphan reconciliation alert (Batch 19F Semantic B; replaces the previous overload of `AUDIT_LOG_FAILURE` for orphan contexts).
  - `db.health_degraded` — Database health degradation (Database).
  - Note: `audit_log.failure` (Semantic A — Database BUG-06 audit-write threshold) is **NOT** published from this context; that is Database-internal.
- Raises typed exception (ImportFailedError, BackupRequiredError, etc.).

NEVER silently logged-and-forgotten.

---

## 24. Anti-patterns Avoided

| Current anti-pattern | How future avoids it |
|----------------------|----------------------|
| **Services owning Business Logic rules** | Application Services compose BL pure functions; BL owns rules; Static check: zero rule logic in Services that duplicates BL function names |
| **Services writing SQL** | Repository contracts; static check: zero `import sqlite3` / `conn.execute("...")` / `database.get_connection()` in Services |
| **Services importing UI** | UI adapter ports (NotificationDisplayAdapter); static check: zero `from PyQt6` in Services core |
| **Scheduler calling tray directly** | Event publication; UI subscribes to CIRCUIT_BREAKER_OPENED / etc.; static check: zero `tray.show_balloon` in Services |
| **Scheduler calling rpc_app directly** | Manifest §4.3 split: Services publishes HEARTBEAT_TRIGGERED event; Communication subscribes; static check: zero `from server` in Services |
| **import_writer bypassing Database contract** | atomic_import_transaction context manager owned by Database; Services orchestrates batches/cancel/progress; static check: zero raw SQL in import Services |
| **import validation duplicated** | BL.validate_case_row is single source; static check: zero validation rule re-implementation in Services |
| **notifier owning UI display** | NotificationDispatcher port (Services) + NotificationDisplayAdapter (UI); static check: zero PyQt in dispatcher |
| **Dead-letter queue in Business Logic** | DeadLetterService owns lifecycle (Services); BL only classifies (BL future §14); static check: zero `_dead_letter` global in BL |
| **Raw file paths without path safety** | File Safety primitive (Manifest §4.6) consumed for all path operations; static check: zero direct `os.path` bypassing primitive |
| **Worker threads without cancellation/drain** | CancelToken contract + bounded drain at WorkerPool; static check: every long-running op has CancelToken parameter |
| **Event publish before DB commit** | event-after-commit rule (§21.5); static check: events published outside transaction context |
| **Hidden app_state globals** | IdentityContext parameter + Manifest §4.12 split; static check: zero module-level mutable identity/scope state in Services |
| **Config reads from Services** | PolicyProvider contract; static check: zero `from utils import app_config|settings_db|setting_keys|local_settings` in Services |
| **Direct credential reads** | Configuration future §6 owns secret_store; static check: zero `from utils import secret_store` in Services |
| **Unbounded queues** | DeadLetterService capacity policy + bounded queue + partial-fill on overflow |
| **Silent partial failures** | Typed exceptions OR warnings in result DTO OR events; never silent log-and-forget (§23.3) |
| **Comment-only invariants** | Architecture Rules §7.2 — every invariant must be in contract + test/type/assertion + documented; markers in code remain for archaeology only |
| **Monolithic services files (~5,400 lines)** | Application Service per use case + ports per concern; size bound enforced via CI lint (e.g., 500 line warning, 800 line failure) |
| **Module-level globals (~36)** | Constructor injection for all dependencies; static check: zero module-level mutable state for business concerns |
| **No "service" abstraction** | Application Service contract + Job contract + adapter ports — explicit abstraction layer |
| **6 ad-hoc retry implementations** | Reliability primitive consolidates; static check: zero ad-hoc `for attempt in range(...)` retry in Services |
| **APScheduler coupling** | SchedulerPort abstraction; APScheduler is one adapter; static check: zero `from apscheduler` in Services core |
| **9-job topology hardcoded** | JobRegistry declarative entries; adding job = registry entry, NOT scheduler.py edit |
| **Services as fat layer** | Use-case-per-Application-Service decomposition; size bound per Service (~300-500 lines) |
| **F-008 marker overload** | Manifest §8 marker naming convention (SVC-NN per-layer); future markers follow convention; historical markers preserved |
| **Heartbeat-as-mitigation tripwire (F-011)** | Preserved as KNOWN LIMITATION + tripwire (per `feedback_tripwire_over_speculative_machinery.md`) — NOT escalated to invariant without alternative mechanism |
| **Caller publishes IMPORT_COMPLETED** | ImportApplicationService publishes post-commit (§11.15) — KNOWN LIMITATION resolved |
| **Hardcoded thresholds (15+)** | Typed policies from PolicyProvider; Configuration owns defaults; static check: zero hardcoded threshold literals for business decisions |
| **Cross-platform support gap** | Acknowledged in §28 Open Questions; not first-implementation requirement |
| **No multi-server coordination** | Acknowledged in §28 Open Questions; multi-server HA out of scope for first implementation |
| **Initial proxy install timing assumption** | sys.modules monkey-patch removal (Manifest §6 anti-pattern); Lifecycle ensures dependency readiness before exposing endpoints |

---

## 25. Required Behavioral Guarantees

| Guarantee | Current behavior | Future requirement | Owner / consumer | Acceptance criteria |
|-----------|------------------|--------------------|------------------|---------------------|
| **Application Service boundary** | Implicit (case_service exists; scheduler/notifier/import_writer don't follow pattern) | Explicit thin Application Services for every use case; UI/Communication call only Application Services | Services owns; UI + Communication consume | Static check: UI/Communication zero direct Repository / BL imports |
| **No direct UI/Communication access to BL/DB** | Violated (UI imports modules.cases_db, scheduler imports rpc_app) | Forbidden | All vertical layers | Static check: import graph |
| **No Services SQL** | Violated (import_writer raw SQL) | Forbidden | Services + Database | Static check: zero `conn.execute("...")` in Services |
| **Scheduler role restrictions** | Implicit (client mode skips data jobs) | Explicit role_restriction per JobDescriptor | Services | Test: client boot ⇒ data-mutating jobs not registered |
| **No overlapping cycles** | Preserved (non-blocking lock) | Preserved + declared overlap_policy per job | Services | Test: 2 concurrent triggers ⇒ second skips |
| **EXPIRED behavior preserved through cycle** | Audit-pinned 2026-04-19 | Preserved exactly (BL future §9) | Business Logic | Test: EXPIRED case ⇒ notified every cycle |
| **No double notification** | Preserved (mark-before-dispatch) | Preserved (Repository atomicity + mark-before-dispatch) | Services + Database | Test: 2 cycle triggers ⇒ same case notified once |
| **Mark-notified + dispatch failure handling** | Dead-letter mechanism in BL | Mark-notified failure ⇒ BL classify ⇒ Service enqueue; dispatch failure ⇒ same | BL + Services + Database | Test per failure mode |
| **Durable dead-letter** | Persisted (Batch 07 / Snake.md 6.6) | Preserved + DeadLetterRepository contract owns persistence | Services + Database | Test: process restart ⇒ entries hydrated |
| **Dead-letter delivery confirmation removal** | CLI-06 confirmed-only removal | Preserved (confirm_delivered after successful dispatch) | Services | Test: dispatch fails between commit and confirm ⇒ entry remains |
| **Import atomicity (CR-01)** | Single transaction wraps all batches | Preserved via Database contract | Services + Database | Test: 1 invalid row ⇒ entire ROLLBACK |
| **Pre-import backup** | F-38 two-layer fallback | Preserved (Database contract owns mechanics) | Services requests + Database executes | Test: primary + fallback both fail ⇒ ImportFailedError BEFORE transaction |
| **Generation guard** | F-017 / IMP-02 | Preserved (snapshot at analyze; verify at commit) | Services + Database | Test: metadata change between analyze and commit ⇒ StaleSnapshotError |
| **Validation single-source** | import_validator | Preserved via BL.validate_case_row | Business Logic | Test: validation rule changes ⇒ Services tests reflect without code change |
| **File staging atomicity (Phase 4)** | quarantine pattern | Preserved at adapter level | Services | Test: SIGKILL between mkdir + rename ⇒ no half-staged dir |
| **Path safety** | path_safety primitive | Preserved + consolidated as File Safety primitive | File Safety + Services consume | Test: path traversal attempt ⇒ rejected |
| **Cancellation rollback** | Cancel = ROLLBACK in import | Preserved + extended to all long-running ops | Services + Database | Test: cancel mid-import ⇒ ROLLBACK + (0,0,0,0) |
| **Bounded worker drain** | 10s shutdown timeout | Preserved + per-job override | Services WorkerPool + Lifecycle | Test: shutdown ⇒ workers drain within timeout |
| **Event-after-commit** | Mostly preserved (some violations in current) | Mandatory (§21.5) | Services | Static check + test |
| **Policy generation awareness** | M-01 cache | Preserved via PolicyProvider | Services | Test: generation change ⇒ next call returns fresh |
| **SYSTEM IdentityContext for jobs** | Implicit | Explicit per §7.5 | Services + Configuration | Test: job audit row has actor='SYSTEM' |
| **Scoped purge coordination + reconciliation** (behavioral intent of Patch 1 #20 + F-014) | Single global write_lock around DB purge + folder delete | DB-row purge atomic at the Database transaction level ONLY; FileService deletes folders OUTSIDE the DB transaction under a per-purge-run coordination boundary (NOT a global write_lock); mandatory reconciliation surfaces any DB/filesystem mismatch via `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split) | Services (orchestration + coordination + reconciliation) + Database (DB-row transaction) + FileService (filesystem deletion) | Test: DB-row purge atomic at transaction level; folder deletion via FileService outside DB transaction; reconciliation publishes `maintenance.orphan_reconciliation_failed` for surviving orphans; simulated mid-flight crash recovered by next-run reconciliation |
| **Backup WAL contract** | R3-5 (WAL backup no write_lock) | Preserved at Database contract level | Database owns; Services trusts | Test: backup runs while writes happen |
| **Disk threshold state machine** | error.md #28 (20% / 5%) | Preserved + state machine in MaintenanceService | Services | Test: transitions correct + CRITICAL re-emits |
| **R5-4 heartbeat split (§4.3)** | Violated (scheduler ↔ rpc_app direct) | Services publishes; Communication subscribes | Services + Communication | Test: heartbeat event ⇒ Communication records change |
| **Per-PC opt-out (R3-6)** | Preserved | Preserved at UI adapter level | UI adapter + Configuration | Test: opt-out ⇒ adapter declines; case treated as delivered |
| **DB-row authoritative (case_service)** | File failure ≠ rollback; warnings surfaced | Preserved | Services CaseApplicationService | Test: file copy fails ⇒ DB persists + warnings populated |
| **Compensating delete (CLI-14 / CAS-01)** | Orphan files deleted on DB update fail | Preserved via FileService.delete_orphans | Services | Test: DB update fails after copy ⇒ orphans deleted |
| **F-21 batched file column writes** | Single update_case after collect | Preserved | Services | Test: 3 file_specs ⇒ 1 update_case call |
| **F-22 real version read** | Read from inserted row | Preserved | Services + Database | Test: insert ⇒ version read from row, NOT hardcoded |
| **CR-3 file-spec chain version threading** | Preserved | Preserved | Services | Test: 3 sequential file updates ⇒ versions threaded |
| **CLI-07 auto-clear deadline** | Implemented in case_service | Moved to BL.validate_case_row (BL future §11) | Business Logic | Test: is_na=True + deadline set ⇒ deadline cleared by BL |
| **F-006 per-row scope resolution** | Per-row column resolution in notifier | Preserved at adapter level (Service prepares display-ready DTOs) | Services + UI adapter | Test: cross-workspace cases ⇒ correct column names displayed |
| **History/event best-effort** | save doesn't fail on history/event fail | Preserved (Application Service catches and logs) | Services | Test: history_db raises ⇒ save still returns success + warning |
| **Communication calls Application Services** | Violated (calls case_service which is service-ish) | Mandatory per §20 | Communication + Services | Static check: RPC handlers delegate to Application Services |
| **UI receives typed results / progress** | Preserved | Preserved + typed result DTOs | UI + Services | Test: UI handler receives typed dataclass |

---

## 26. Technology / Representation Decisions

> **هذا architecture، ليس implementation. لكن قَرارات الـ representation تُحْسَم هنا حَيث الأَدِلَّة كافية.**

### 26.1 Application Service style

**Decision**: thin **classes** (NOT functions, NOT modules).

**Rationale**:
- Constructor injection of dependencies (Repository, BL functions, PolicyProvider, ClockProvider, AuditWriter, EventPublisher).
- Stateful per-instance configuration (e.g., scope override capability).
- Test mockability via dependency substitution.
- Functions would require partial-application or global injection (worse).

**Pattern**:
```
class CaseApplicationService:
    def __init__(
        self,
        cases_repository: CasesRepository,
        column_meta_repository: ColumnMetaRepository,
        file_service: FileService,
        history_repository: HistoryRepository,
        policy_provider: PolicyProvider,
        clock: ClockProvider,
        audit_writer: AuditWriter,
        event_publisher: EventPublisher,
    ):
        ...

    def create_case(self, input: CreateCaseInput, context: IdentityContext) → CreateCaseResult:
        ...
```

### 26.2 Job registry

**Decision**: **declarative** registry (JobDescriptor frozen dataclass list) loaded at boot.

**Rationale**: per §7.2 — adding job = registry entry, NOT scheduler.py edit.

### 26.3 Scheduler abstraction

**Decision**: SchedulerPort + APScheduler adapter.

**Rationale**: per §7.1 + §7.12.

### 26.4 Job result objects

**Decision**: typed frozen dataclasses per job.

**Rationale**: avoids dict[str, Any] returns; enables type-safe consumers.

### 26.5 Progress / cancellation model

**Decision**: 
- Progress: Protocol-based callback (`ProgressCallback.report(processed, total)`).
- Cancellation: Protocol-based token (`CancelToken.requested` property).

**Rationale**: per §22.2 + §22.3.

### 26.6 Dispatch adapter model

**Decision**: NotificationDispatcher port (Services) + NotificationDisplayAdapter (UI).

**Rationale**: per §9.

### 26.7 Dead-letter queue abstraction

**Decision**: DeadLetterService class + DeadLetterRepository contract (Database).

**Rationale**: per §10.

### 26.8 Import pipeline stages

**Decision**: parser service + BL validation + atomic_import_transaction context manager + Application Service orchestration.

**Rationale**: per §11.

### 26.9 Event publishing contract

**Decision**: EventPublisher Protocol + Eventing primitive backs implementation.

**Rationale**: per §21.

### 26.10 Worker pool

**Decision**: ThreadPoolExecutor adapter behind WorkerPool Protocol.

**Rationale**: standard library; well-tested; adapter swap allowed.

### 26.11 Service module size discipline

**Decision**: per Architecture Rules-style discipline:
- Per Service module: ≤ 500 lines (warning), ≤ 800 lines (failure).
- Replaces current 1,000-2,000 line monoliths.

**Rationale**: enforces decomposition discipline; prevents re-monolithization.

### 26.12 Frozen dataclasses for inputs/outputs

**Decision**: every Service input / output / result DTO is a frozen dataclass (NOT Pydantic, NOT plain dict).

**Rationale**:
- Per BL future §4 — frozen dataclasses for in-memory types.
- Pydantic is for boundary validation (Configuration future §4.1).
- Services are NOT a serialization boundary (Communication is).
- Frozen ensures immutability across thread boundaries.

### 26.13 Typed exceptions

**Decision**: every Service exception is a typed class extending a Service-specific base.

**Examples**:
- `ServiceError` (base)
- `ImportFailedError`
- `BackupRequiredError`
- `StaleSnapshotError`
- `VersionConflictError`
- `IdentityRequiredError`
- `CancellationError`
- `DispatcherError`

**Rationale**: typed exceptions enable typed catch + UI mapping (per `messages` per Manifest §4.7).

---

## 27. Acceptance Criteria

### 27.1 Static checks (CI-enforced)

- [ ] Zero `import sqlite3` in Services modules.
- [ ] Zero `database.get_connection()` calls in Services.
- [ ] Zero `conn.execute("...")` raw SQL in Services.
- [ ] Zero `from modules.cases_db import _*` private imports in Services.
- [ ] Zero `from PyQt6` in Services core (only in UI adapter implementations).
- [ ] Zero `from server` imports in Services.
- [ ] Zero `from utils import app_config` in Services.
- [ ] Zero `from utils import settings_db` in Services.
- [ ] Zero `from utils import setting_keys` in Services (uses Configuration contract).
- [ ] Zero `from utils import local_settings` in Services.
- [ ] Zero `from utils import secret_store` in Services.
- [ ] Zero `from apscheduler` in Services core (only adapter).
- [ ] Zero `tray.show_balloon` direct calls in Services (uses event publication).
- [ ] Zero `notifier.show` direct calls outside UI adapter (uses NotificationDispatcher port).
- [ ] Zero `rpc_app.*` calls in Services.
- [ ] Zero `_dead_letter` global state in Services or BL.
- [ ] Zero `for attempt in range(N): try... except: sleep(...)` retry patterns in Services beyond Reliability adapter.
- [ ] Zero module-level `breaker = CircuitBreaker(...)` in Services (constructor-injected).
- [ ] Zero direct `QThread` / `QTimer` / `QMetaObject` / `pyqtSlot` in Services core.
- [ ] Zero `date.today()` / `time.time()` for business decisions in Services (uses ClockProvider).
- [ ] Zero hardcoded threshold literals for business decisions in Services.
- [ ] Zero rule logic in Services that duplicates BL function names.
- [ ] Zero `from modules import history_db` direct calls in Services (uses Repository contract).
- [ ] Zero `from modules import column_meta_db` direct private calls in Services (uses contract).

### 27.2 Behavioral acceptance tests

- [ ] **Application Service composition**: each Application Service has full-flow integration test (Repository read → BL evaluate → Repository write → event publish).
- [ ] **Scheduler role restrictions**: client mode boot ⇒ data-mutating jobs not registered.
- [ ] **SYSTEM IdentityContext**: every internal job audit row has actor='SYSTEM'.
- [ ] **No overlapping cycles**: 2 concurrent triggers ⇒ second skips immediately.
- [ ] **EXPIRED notification preserved**: EXPIRED case ⇒ notified every cycle (BL rule preserved).
- [ ] **DANGER/WARNING no double-send**: DANGER case in same cycle as added_ids ⇒ skipped.
- [ ] **Dispatch failure enters dead-letter**: dispatch fails ⇒ BL classify ⇒ Service enqueue ⇒ Database persists.
- [ ] **Dead-letter survives restart**: process restart ⇒ DeadLetterService.hydrate() loads persisted entries.
- [ ] **Dead-letter delivery confirmation**: dispatch fails between commit and confirm ⇒ entry remains in persistence (CLI-06 preserved).
- [ ] **Import rollback on invalid row**: 1 invalid row mid-batch ⇒ entire ROLLBACK + (0,0,0,0).
- [ ] **Pre-import backup failure aborts import**: primary + fallback both fail ⇒ ImportFailedError BEFORE transaction.
- [ ] **File staging blocks path traversal**: traversal attempt ⇒ rejected by File Safety primitive.
- [ ] **Cancellation rolls back transaction**: cancel mid-import ⇒ ROLLBACK + (0,0,0,0,backup_path).
- [ ] **Shutdown drains workers boundedly**: shutdown signaled ⇒ workers drain within bounded time + log WARN if exceeded.
- [ ] **Events publish after commit only**: every state-changing event published AFTER COMMIT (verify with mock + static check).
- [ ] **Policy generation refresh**: settings change ⇒ next PolicyProvider call returns fresh generation.
- [ ] **Communication delegates to Application Services**: RPC handler calls Application Service (mock verifies); zero direct Repository / BL calls.
- [ ] **UI receives typed results**: UI handler receives typed dataclass result DTOs.
- [ ] **R5-4 heartbeat via event split**: heartbeat job publishes event ⇒ Communication subscriber records change (verifies Manifest §4.3 split).
- [ ] **Scoped purge coordination + reconciliation**: purge_deletions ⇒ DB-row purge atomic at the Database transaction level; folder deletion via FileService coordination OUTSIDE the DB transaction under a per-purge-run coordination boundary (NOT a global write_lock); mandatory reconciliation publishes `maintenance.orphan_reconciliation_failed` (canonical per Cross-Cutting §6.1 Batch 19F split) for any surviving orphans (DB row gone but folder remains → `phase='phase_a_dangling_folder'`, OR folder gone but DB row not yet purged → `phase='phase_b_dangling_row'`); simulated mid-flight crash recovered by next-run reconciliation.
- [ ] **Backup WAL contract**: backup runs while concurrent writes happen (no write_lock held).
- [ ] **Disk threshold state machine**: transitions correct + CRITICAL re-emits every tick.
- [ ] **DB-row authoritative**: file copy fails after DB insert ⇒ DB persists + warnings populated + compensating delete invoked.
- [ ] **F-21 batched file column writes**: 3 file_specs ⇒ 1 update_case call (NOT 3).
- [ ] **F-22 real version read**: insert ⇒ version read from row, NOT hardcoded 1.
- [ ] **CR-3 file-spec chain version threading**: 3 sequential file updates ⇒ versions threaded forward correctly.
- [ ] **CLI-07 auto-clear deadline**: handled by BL.validate_case_row (BL future §11), NOT Services.
- [ ] **Singleton notification + sentinel**: F-001 + CLI-13 + NTF-02 preserved at UI adapter.
- [ ] **Per-PC opt-out**: R3-6 preserved at UI adapter.
- [ ] **Adapter swap test**: swap APScheduler adapter to in-memory test scheduler ⇒ all jobs invoke correctly.
- [ ] **All BL invariants from BL future §22 preserved through Services orchestration**.

### 27.3 Architectural acceptance

- [ ] Each Application Service ≤ 500 lines.
- [ ] Each Service module declares its dependencies via constructor (no module-level imports for business state).
- [ ] Job topology declared in JobRegistry (NOT hardcoded in scheduler.py).
- [ ] Dead-letter classified by BL only (`classify_dead_letter`); queue/persistence/observability split per §10.1.
- [ ] Application Service boundary documented per Service in implementation blueprint.
- [ ] Manifest §4 ownership decisions referenced explicitly in each relevant Service.
- [ ] Manifest §5 cross-layer invariants referenced explicitly in each guarantee.

---

## 28. Open Questions

> **فقط الأَسئلَة غير القابِلَة للحَسم بأَدِلَّة current/. كل سؤال = why-not-decidable + ما يَحسِمه + هل يَحجُب implementation + المالِك.**

### 28.1 APScheduler permanence vs custom scheduler

**Why not decidable now**: 
- APScheduler works for current 9-job topology.
- Migration cost vs benefit unknown.
- Maintainership concerns / missing features not yet evaluated.

**What resolves**:
- Survey of APScheduler maintenance status + community.
- Performance evaluation against future job count.
- Evaluation of needed features (e.g., distributed scheduling).

**Blocks implementation?**: NO — SchedulerPort abstraction works regardless. Adapter implementation can be APScheduler initially.

**Owner**: Services & Jobs decision, but coordinated with Reliability primitive design.

### 28.2 Eventing primitive design before cross-process job/status propagation

**Why not decidable now**:
- Multi-client + multi-server scenarios out of scope for first implementation.
- Local in-process eventing works via current event_bus (backed by Eventing primitive).
- Cross-process design needs Manifest §4.11 finalization.

**What resolves**:
- Eventing primitive future design (separate task per Manifest §3.2 Horizontal).
- Decision on cross-process transport (event bus over RPC? message queue? polling?).

**Blocks implementation?**: PARTIAL — local in-process Services can proceed. Cross-process features blocked.

**Owner**: Eventing primitive (Horizontal); Services consumes.

### 28.3 Reliability primitive ownership — RESOLVED by Batch 1 + Batch 16.1

**Resolution**: Reliability is **Cross-Cutting Reliability primitive (Horizontal — Shared Foundation)** per Manifest §4.2 (confirmed by Batch 1) + Manifest §7.2 (closed by Batch 1, reaffirmed by Batch 16.1 — NOT a separate Reliability layer folder). Cross-Cutting Architecture §11 + Cross-Cutting Implementation Blueprint §17.3 are canonical for `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `FailureClassifier`, `CircuitBreaker`, `CircuitBreakerRegistry`. Named breaker registry canonical: `cycle.notification`, `comm.rpc_default`, `comm.changes_poll`, `comm.upload_staging`, `secret_store.fetch`. The 6 ad-hoc retry implementations consolidate into `RetryPolicy` + `RetryExecutor`.

**Blocks implementation?**: NO — owner confirmed and contracts canonical. Services consumes via injection. Transitional adapter wrapping `utils/circuit_breaker.py` is acceptable while the Cross-Cutting Reliability code is being implemented; this is implementation-level transitional, not ownership ambiguity.

**Owner**: Cross-Cutting Reliability primitive (Horizontal — Shared Foundation); Services consumes via injection.

### 28.4 Upload staging final ownership split

**Why not decidable now**:
- Manifest §4.9 marks shared between Services + Communication + File Safety as "يَحتاج تأكيد".
- Current upload_staging is utility consumed by both layers.
- Boundary precision requires Communication/future + File Safety/future input.

**What resolves**:
- Communication/future architecture (boundary contract for staged file references).
- File Safety/future design (primitive interface for path operations).

**Blocks implementation?**: PARTIAL — UploadStagingService can be implemented under Services initially with boundary refinements after Communication/future.

**Owner**: shared decision (Services + Communication + File Safety); coordinated.

### 28.5 NotificationDisplayAdapter — UI/future or Services port

**Why not decidable now**:
- Per Manifest §4.10 split: UI owns dialog rendering, Services owns dispatch orchestration.
- Adapter location (UI module vs Services-exposed port) is implementation detail.
- UI/future not yet designed.

**Recommended direction (per §9.2)**: UI implements NotificationDisplayAdapter; Services owns NotificationDispatcher port + Adapter Protocol definition.

**What resolves**:
- UI/future architecture (where adapters live).
- Decision: UI module / shared adapter package / Services-defined Protocol consumed by UI.

**Blocks implementation?**: NO — Services can define Protocol; UI implements when UI/future is designed.

**Owner**: shared (Services defines port; UI implements adapter); coordinated with UI/future.

### 28.6 Long-running job status API

**Why not decidable now**:
- Current long-running ops (import, export) use synchronous RPC with progress callback.
- Async submit + polling pattern would require Communication design.
- Dead-letter inspection / manual retry endpoint design open.

**What resolves**:
- Communication/future architecture for long-running operations.
- Decision: synchronous + progress vs submit-and-poll vs streaming.

**Blocks implementation?**: NO — first implementation can stay synchronous with progress callback.

**Owner**: Communication/future design; Services adapts.

### 28.7 Custom scheduler vs APScheduler retention

**Why not decidable now**:
- Same as §28.1.

**Decision deferred**: APScheduler stays as default adapter; reconsider if evidence accumulates (maintenance issues, missing features).

### 28.8 Multi-server / HA support

**Why not decidable now**:
- Current weakness 5.11: single PID lock, no multi-server coordination.
- Multi-server design requires distributed coordination primitive (lock service, leader election).
- Not requested for first implementation.

**Blocks implementation?**: NO — single-server implementation proceeds.

**Owner**: future architectural decision; out of scope here.

### 28.9 Cross-platform support (Linux / macOS)

**Why not decidable now**:
- Current weakness 4.12: Windows-specific (file_manager SMB, server_setup, msvcrt.locking).
- Cross-platform requires substantial refactoring.

**Blocks implementation?**: NO — Windows-only first implementation acceptable.

**Owner**: future architectural decision; out of scope here.

### 28.10 SchedulerInterval change propagation across processes

**Why not decidable now**:
- Current SCHEDULER_INTERVAL_CHANGED event is in-process.
- Multi-process propagation requires Eventing primitive cross-process design.

**Blocks implementation?**: NO — in-process propagation continues to work.

**Owner**: Eventing primitive future.

---

## 29. Review Notes Before Coding

> **هذا قِسم مُنقِذ. اقرأه قَبل أَيّ implementation step حتى لا تُكَرِّر القَرارات.**

### 29.1 Application Service ownership note

- Application Services live under **Services & Jobs** unless a future governance amendment creates a separate Application layer (per Manifest §3.1 Vertical Owners + BL future §6).
- Coding may start ONLY for Application Services + Job orchestration that do NOT require unresolved Communication / Lifecycle / Eventing decisions (§28).
- لا يَجوز إِنشاء طبقة "Application Services" مُستَقِلَّة بدون تَعديل Manifest أَوَّلاً.
- Application Services compose BL + Database + Configuration + Audit + Event publication. They are NOT BL، NOT Database، NOT UI.

### 29.2 Dead-letter lifecycle note

- **BL** owns ONLY the domain disposition rule (`classify_dead_letter` returns typed `DeadLetterDisposition` per BL Blueprint §14.4 — canonical name; `DeadLetterDecision` is the legacy name superseded per Batch 6 / RCG-005 / F-023).
- **Services** owns lifecycle / queue orchestration (DeadLetterService class).
- **Database** owns persistence contract (DeadLetterRepository).
- **Logging** owns observability (events + counters).
- **Lifecycle** owns boot hydration trigger (calls `dead_letter_service.hydrate()` at boot).
- Do NOT recreate `_dead_letter` global inside BL.
- Do NOT use raw SQL in DeadLetterService (uses Repository contract).
- لا تُكَرِّر classification logic في Services.

### 29.3 Eventing dependency note

- Cross-process job status, config invalidation propagation, multi-client notifications require **Eventing/future** to be designed.
- Services may **define event needs** but MUST NOT implement ad-hoc event infrastructure.
- In-process event publication continues via current `event_bus` (which Eventing primitive will eventually replace transparently).

### 29.4 UI boundary note

- Services core MUST NOT import PyQt or show dialogs.
- UI display is via **adapters / events** only.
- NotificationDispatcher port (Services) + NotificationDisplayAdapter (UI) per §9.
- لا يُسْمَح بـ `from PyQt6` في Services core بأَيّ شَكل.

### 29.5 Lifecycle boundary note

- Services may **declare** start/stop requirements (via Lifecycle contract).
- **Lifecycle** owns final boot/shutdown order.
- Do NOT implement Lifecycle decisions inside Services.
- DeadLetterService.hydrate() must be invoked by Lifecycle boot orchestration BEFORE scheduler starts.
- WorkerPool.shutdown() must be invoked by Lifecycle shutdown orchestration.

### 29.6 Reliability primitive dependency note

- circuit_breaker + retry primitives owned by Reliability primitive (Horizontal — Manifest §4.2).
- Services may use **Reliability adapter** wrapping current `utils/circuit_breaker.py` UNTIL Reliability primitive future is finalized.
- Do NOT implement state machine internals inside Services.
- Retry consolidation across 6 sites (current weakness 3.4) blocked until Reliability primitive design.

### 29.7 No weakening approved decisions

- Do NOT move rules from BL back into Services during coding.
- Do NOT bypass Repository contract with raw SQL "for performance".
- Do NOT add direct UI imports "for convenience".
- Do NOT add direct Communication imports "for heartbeat" (Manifest §4.3 split is final).
- Do NOT add direct config imports "to skip the wrapper" (Configuration future §6 forbids).
- Do NOT introduce `_dead_letter` style globals "to avoid the overhead" (BL future §14 + this §10).
- Do NOT publish events pre-commit "to avoid the wait" (§21.5).

### 29.8 Boundary discipline reminders

- Every module-level identifier in Services that is NOT a constant or class definition is a smell. Constructor-inject dependencies.
- Every `from utils import X` in Services that imports config / settings / secret / state is a violation. Use PolicyProvider / IdentityContext / ConfigStore contract.
- Every `for attempt in range(N): ...` is a smell. Use Reliability primitive retry.
- Every `date.today()` / `time.time()` for business decision is a smell. Use ClockProvider.
- Every QDialog / QMessageBox / PyQt import in Services core is a violation. Use UI adapter port.

### 29.9 What is ready vs blocked

**Ready for implementation blueprint**:
- Application Services design (§6).
- NotificationDispatcher port + UI adapter contract (§9).
- DeadLetterService (§10).
- ImportApplicationService orchestration (§11).
- ExportApplicationService (§12).
- MaintenanceService (§14).
- JobRegistry + JobDescriptor (§7).

**Blocked pending dependent decisions**:
- Cross-process event delivery (waits Eventing/future).
- Retry consolidation (waits Reliability primitive).
- Long-running job status API (waits Communication/future).
- UploadStagingService final boundary (waits Communication/future + File Safety/future).
- Multi-server HA (out of scope).
- Cross-platform support (out of scope).

### 29.10 Implementation discipline

- Build Application Services FIRST (replace case_service.py).
- Then NotificationDispatcher + UI adapter.
- Then DeadLetterService (extracts BL violation).
- Then ImportApplicationService (replaces import_writer monolith with orchestration + Database contract).
- Then MaintenanceService (consolidates scheduler.py inline implementations).
- Then JobRegistry + SchedulerPort (replaces scheduler.py monolith).
- Last: deprecate current monoliths (after parity tests pass).

---

## 30. Closure

### 30.1 Status

This architecture is **ready for review**.

### 30.2 Decisions made (final)

1. ✅ **Application Service boundary finalized** — thin classes under Services & Jobs (per Manifest §3.1 + BL future §6).
2. ✅ **Application Services enumerated**: CaseApplicationService, CaseQueryService, ImportApplicationService, NotificationCycleService, SettingsAwarePolicyProvider, MaintenanceService, DeadLetterService, FileService, UploadStagingService, ExportApplicationService.
3. ✅ **Scheduler abstraction**: SchedulerPort + JobRegistry + JobDescriptor declarative model. APScheduler kept as adapter behind port.
4. ✅ **Notification dispatch**: NotificationDispatcher port (Services) + NotificationDisplayAdapter (UI). Zero PyQt in Services core.
5. ✅ **Dead-letter lifecycle**: BL classifies (per BL future §14) + DeadLetterService owns queue + DeadLetterRepository persists + Logging observes.
6. ✅ **Import pipeline**: orchestrated via ImportApplicationService composing BL validation + Database atomic_import_transaction contract + Database backup contract + post-commit event publish (resolves IMPORT_COMPLETED KNOWN LIMITATION).
7. ✅ **R5-4 heartbeat split (Manifest §4.3)**: Services publishes HEARTBEAT_TRIGGERED event; Communication subscribes; ZERO `from server import rpc_app` in Services.
8. ✅ **Tray balloon (Manifest §4.16)**: Services publishes events; UI subscribes; ZERO `tray.show_balloon` in Services.
9. ✅ **Reliability primitive consumption**: circuit_breaker + retry consolidated as Horizontal primitive (Manifest §4.2); Services consumes via injected contracts.
10. ✅ **Worker / cancellation model**: WorkerPool abstraction + CancelToken Protocol + bounded drain on shutdown.
11. ✅ **Event-after-commit rule**: mandatory; static check enforced.
12. ✅ **SYSTEM IdentityContext for jobs**: explicit; never implicit "active scope" reuse.
13. ✅ **Role-restricted jobs**: declared per JobDescriptor; CLIENT_FORBIDDEN data-mutating jobs not registered on client.
14. ✅ **PolicyProvider injection**: SettingsAwarePolicyProvider wraps Configuration ConfigStore; zero direct config imports in Services.
15. ✅ **Repository contracts**: zero raw SQL in Services; zero `database.get_connection()` calls.
16. ✅ **No BL rule duplication**: static check enforces.
17. ✅ **Frozen dataclass DTOs**: for inputs / outputs / results.
18. ✅ **Module size discipline**: ≤ 500 lines per Service module (warning), ≤ 800 (failure).
19. ✅ **Application Services compose**: BL + Database + Configuration + Audit + Event publication. NOT rules + NOT storage + NOT UI + NOT transport + NOT lifecycle boot.

### 30.3 Decisions left open (per §28)

- APScheduler permanence vs custom scheduler.
- Eventing primitive design (cross-process).
- Reliability primitive layer separation.
- Upload staging final ownership boundary.
- NotificationDisplayAdapter location (UI module vs shared package).
- Long-running job status API.
- Multi-server HA.
- Cross-platform support.

### 30.4 Ready for implementation blueprint?

**YES** — for the items in §29.9 "Ready" list:
- Application Services (§6).
- NotificationDispatcher port + UI adapter contract (§9).
- DeadLetterService (§10).
- ImportApplicationService (§11).
- ExportApplicationService (§12).
- MaintenanceService (§14).
- JobRegistry + JobDescriptor (§7).

**PARTIAL** — for items requiring dependent layer decisions:
- Cross-process eventing (waits Eventing/future).
- Retry consolidation (waits Reliability primitive).
- Long-running async job status (waits Communication/future).

### 30.5 Other layers to consult before implementation

- **Reliability primitive**: design before retry consolidation (current 6 ad-hoc remain until then).
- **Eventing primitive**: design before cross-process event delivery; in-process event_bus continues meanwhile.
- **Communication/future**: design before long-running async job status + finalize upload_staging boundary.
- **UI/future**: design before NotificationDisplayAdapter location finalized.
- **Lifecycle/future**: design before boot ordering finalized (DeadLetterService.hydrate, WorkerPool, scheduler start).

### 30.6 Manifest references summary

This architecture references and respects:
- Manifest §2 (governing rules) — Single-Owner Rule applied throughout.
- Manifest §3.1 + §3.2 (Vertical + Horizontal owners) — Application Services under Services & Jobs; circuit_breaker / Eventing / File Safety as Horizontal.
- Manifest §4.1 (audit) — Services composes audit context; Database stores; Logging observes.
- Manifest §4.2 (circuit_breaker) — Reliability primitive Horizontal.
- Manifest §4.3 (R5-4 heartbeat split) — Services publishes; Communication transports.
- Manifest §4.4 (secret_store) — Configuration owns; Services NEVER reads.
- Manifest §4.5 (settings_db) — Configuration owns schema; Database stores; Services consumes via PolicyProvider.
- Manifest §4.6 (path_safety) — File Safety primitive consumed.
- Manifest §4.9 (upload_staging) — Services owns orchestration; Communication consumes.
- Manifest §4.10 (notifier 4-way split) — explicit split implemented.
- Manifest §4.11 (event_bus) — Eventing Horizontal; Services publishes.
- Manifest §4.12 (app_state ContextVars) — split applied per concern.
- Manifest §4.16 (tray) — UI surface; Services publishes events.
- Manifest §4.17 (import pipeline 5-way split) — explicit split implemented.
- Manifest §4.18 (file_manager) — Services owns FileService; File Safety primitive consumed.
- Manifest §5 (cross-layer invariants) — referenced explicitly throughout (atomic import, pre-import safety, audit survives purge, generation guard, write/lock ordering, change_log persist-first, event-after-commit, file safety, circuit breaker state machine).
- Manifest §6 (anti-patterns) — every anti-pattern listed has prevention mechanism in §24.
- Manifest §7 (open questions) — none assumed; tracked in §28.
- Manifest §8 (marker convention) — SVC-NN prefix to be used for new Services markers.
- Manifest §9 (future ordering) — Services & Jobs is step 5 (depends on Database + Configuration + BL — all of which are approved).

### 30.7 BL future + Database future + Configuration future references

This architecture aligns with:
- **BL future §6**: Application Service boundary finalized here (BL deferred; this resolves).
- **BL future §9**: NotificationCycleService consumes BL.decide_notification per case with cycle_context.
- **BL future §11**: ImportApplicationService consumes BL.validate_case_row per row.
- **BL future §14**: Dead-letter classification consumed; queue lifecycle owned here.
- **BL future §16**: ClockProvider Protocol implemented and injected.
- **BL future §22**: build sequencing — Services & Jobs is step 11 (Application Service composition); becomes possible after this architecture approval.
- **Database future**: Repository contracts + atomic transaction contracts + audit contracts consumed.
- **Configuration future §6**: PolicyProvider wraps ConfigStore; zero direct config imports in Services.
- **Configuration future §11**: IdentityContext consumed as parameter; never implicit.
- **Configuration future §16**: typed policies with generation awareness consumed.

### 30.8 الخاتمَة الرَسمية

> **`services_and_jobs/current/`** = توصيف للواقع الحالي.
> **`services_and_jobs/future/00_*`** = هذا الملف. يَحسِم ownership + boundaries + behavioral guarantees.
> **`services_and_jobs/future/01_*`** (implementation blueprint) = خَطوَة تالية بَعد اعتِماد هذا الملف.

**هذا الملف لا يَفتَح implementation. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء أَيّ implementation step.**

عند الاعتماد، الـ implementation blueprint يَكتُب `01_services_jobs_implementation_blueprint.md` ضِمن نَفس قَواعِد `00_FUTURE_ARCHITECTURE_RULES.md` + هذه القَرارات + لا يُغَيِّر أَيّ قَرار من هذا الملف بدون اقتِراح تَعديل صَريح.

---

## Batch 10 — Services Architecture §16.1 IdentityContext Stale Re-declaration Removal (sub-finding)

**Status**: Resolved by Batch 10 (extended scope) on 2026-05-06.

**Files modified**:
- `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` — §16.1 IdentityContext shape replaced with canonical Configuration-owned reference + forbidden-pattern callouts.
- `layers/00_cross_reference_audit.md` — Batch 10 status section updated with sub-finding closure.

**Finding addressed**: Services Architecture §16.1 (line 2566 area) declared a stale local `IdentityContext` shape with legacy fields:
- `user: str` (legacy — canonical = `actor: str` per Configuration §6.4.1 / Batch 7).
- `source: ContextSource` enum with values `'ui' | 'rpc' | 'internal_job'` (legacy — canonical = `IdentitySource` enum with values `rpc | local_ui | system | scheduler | maintenance`).
- Missing `actor_kind: ActorKind` field (required per canonical).
- Missing `correlation_id: str` field (required per canonical).

This contradicted Services Blueprint §9.5 (which already declared the canonical shape per Batch 8 alignment) and Configuration Architecture §6.4.1 (canonical owner per Batch 7).

**Root cause**: Services Architecture §16.1 was authored before Batch 7's IdentityContext field renaming and Batch 8's Services & Jobs follow-up reconciliation; the local re-declaration drifted from the canonical shape and was not updated when Blueprint §9.5 absorbed the Batch 7 / Batch 8 canonical form.

**Options considered**:
1. Keep the local re-declaration as a Services-internal shape distinct from Configuration's canonical. **Rejected** — Configuration & Identity owns `IdentityContext` (per Manifest §4.12 + Configuration §6.4.1); Services consumes via injection, not via local redefinition; Blueprint §9.5 explicitly states "Services does NOT redeclare the type".
2. **Replace the local re-declaration with a canonical reference + forbidden-pattern callouts**. **Chosen.** Mirrors Blueprint §9.5 framing; eliminates Services-internal Architecture-vs-Blueprint drift; aligns with Configuration-as-canonical-owner principle.

**Resolution summary**:
Services Architecture §16.1 rewritten:
- Title updated: "IdentityContext (canonical — Configuration-owned per §6.4.1; Batch 7 / Batch 8 / Batch 10 alignment)".
- Ownership statement added: Configuration owns; Services consumes via injection; no local re-declaration.
- Canonical shape re-stated cross-referencing Configuration §6.4.1 + Services Blueprint §9.5 (single source of truth = Configuration).
- Forbidden-pattern callouts added: `IdentityContext(user=...)` (legacy field), `ContextSource` enum (legacy enum name), and local re-declaration.

**Verification** (greps run after edits):
- `grep -n "user: str.*'SYSTEM'\|ContextSource" layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` → zero active matches inside §16.1 active code box; remaining `ContextSource` matches in the architecture file are now inside the forbidden-pattern callout. (Pre-existing line 2566 ContextSource reference in earlier audit was in this exact §16.1 stale shape, now removed.)
- `grep -n "actor: str\|actor_kind: ActorKind\|IdentitySource" layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` → canonical fields present in §16.1.

**Residual risk**: none. Services Architecture §16.1 + Blueprint §9.5 + Configuration §6.4.1 are fully aligned. Cross-layer drift NEW-001 closed at all four locations (Communication arch §3.8, UI arch §7.6, UI blueprint §10.5, Services arch §16.1).

---

**End of Batch 10 — Services Architecture §16.1 Resolution Notes.**

---

## Batch 12 — Services audit_ctx Migration Completion (NEW-001-discovery-4)

**Status**: Resolved by Batch 12 on 2026-05-06.

**Files modified**:
- `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` — §17.3 Audit-with-operation example rewritten to canonical `audit_ctx` pattern.
- `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md` — 6 active sites + 3 contract definitions migrated.
- `layers/00_cross_reference_audit.md` — Batch 12 status section added.
- `audit/batch_12_closure.md` — closure report.

**Finding addressed**: NEW-001-discovery-4 — 6 active `context.user` sites in Services future + 3 stale contract definitions, all violating Batch 8's declared canonical `audit_ctx` pattern. **Critical**: Batch 8 Resolution Notes (lines 4738, 4741) explicitly claimed `actor=context.user` was replaced with `audit_ctx = AuditContext.from_identity(context, ...)` — but the actual edits did NOT close all sites. Batch 8 closure was incomplete at code level.

**Sites migrated (9 total)**:

**Services Architecture (1 site)**:
1. §17.3 line 2691 — Audit-write contract example: `txn.write_audit(operation=..., actor=context.user, scope=context.scope, target_id=..., snapshot=...)` → `audit_ctx = AuditContext.from_identity(context, operation='case.create')` + `txn.write_audit(audit_ctx=audit_ctx, target_id=..., snapshot=...)`. Forbidden-pattern callout added.

**Services Blueprint Active Code (5 sites)**:
2. §5.4 CaseApplicationService.create_case (line 542) — `txn.write_audit(operation='case.create', actor=context.user, scope=target_scope, ...)` → canonical `audit_ctx` pattern.
3. §5.4 CASES_ADDED_EVENT_INSTANCE (line 551) — `actor=context.user` → `actor=context.actor`.
4. §5.4 CaseApplicationService.update_case write_audit_diff (line 576) — `txn.write_audit_diff(operation='case.update', actor=context.user, scope=target_scope, ...)` → canonical `audit_ctx` pattern.
5. §5.4 CASES_UPDATED_EVENT_INSTANCE (line 586) — `actor=context.user` → `actor=context.actor`.
6. §20.3 CaseAddedPayload (line 3392) — `actor=context.user` → `actor=context.actor`; `correlation_id=context.request_id` → `correlation_id=context.correlation_id` (canonical field per Configuration §6.4.1).

**Services Blueprint Contract Definitions (3 sites — required for internal consistency)**:
7. §15.1 CasesTransactionContext.write_audit (line 1524) — `(operation, actor, scope, target_id, snapshot)` → `(audit_ctx: AuditContext, target_id, snapshot)`.
8. §15.1 CasesTransactionContext.write_audit_diff (line 1525) — `(operation, actor, scope, target_id, old, new)` → `(audit_ctx: AuditContext, target_id, old, new)`.
9. §15.1 ImportTransactionContext.write_audit (line 1536) — `(operation, actor, scope, metadata)` → `(audit_ctx: AuditContext, scope, metadata)` — `scope` retained per ImportApplicationService canonical use (line 814-820).

**Why contract definitions were updated** (scope justification):
The 3 active call sites at lines 542, 576, 2691 used legacy `txn.write_audit(operation, actor, scope, ...)` matching the OLD contract def at lines 1524-1525. After migrating call sites to `audit_ctx=audit_ctx`, the contract defs would be inconsistent with the call sites unless ALSO migrated. Batch 8's claimed migration (lines 4738, 4741) was incomplete because it migrated some call sites (e.g., ImportApplicationService line 814-820) but not the contract defs. Batch 12 closes this internal inconsistency.

**Verification** (broader greps after edits):
- `grep -n "context\.user" layers/05_services_and_jobs/future/*.md` → zero active matches; only Resolution Notes + forbidden-pattern callouts.
- `grep -n "actor=context\.user" layers/05_services_and_jobs/future/*.md` → zero active matches.
- `grep -n "def write_audit\(self, operation" layers/05_services_and_jobs/future/*.md` → zero matches (legacy signature removed).
- `grep -n "def write_audit\(self, audit_ctx" layers/05_services_and_jobs/future/*.md` → 2 canonical contract defs.
- `grep -n "def write_audit_diff\(self, audit_ctx" layers/05_services_and_jobs/future/*.md` → 1 canonical contract def.
- `grep -n "audit_ctx=audit_ctx\|AuditContext\.from_identity" layers/05_services_and_jobs/future/*.md` → 22 canonical pattern usages.
- `grep -n "context\.actor" layers/05_services_and_jobs/future/*.md` → canonical field accesses present in active code.

**Cross-layer alignment status post Batch 12**:
- Services Architecture §16.1 + §17.3 ✅ canonical (Batch 10 + Batch 12).
- Services Blueprint §5.1 (canonical pattern declaration) ✅ matches §5.4 (CaseApplicationService) + §5.5 (ImportApplicationService) call sites.
- Services Blueprint §15.1 contract defs ✅ canonical `audit_ctx: AuditContext` signatures.
- Configuration §6.4.1 + §6.4.2 ✅ canonical owner (unchanged).
- Database §12.1.8 ✅ canonical receiver (unchanged).
- Communication / UI ✅ canonical (Batch 10 + Final Cleanup).

**Residual risk**: none for Services future files. NEW-001 + NEW-001-extension + NEW-001-discovery-2 + NEW-001-discovery-3 + NEW-001-discovery-4 all closed. Batch 8's incomplete migration is now COMPLETED by Batch 12.

**Lifecycle Blueprint SYSTEM-identity construction follow-up** (mentioned in Batches 7, 8, 10): remains pending — out-of-scope for Batch 12 (Services-only allowed-files). Tracked for Batch 9 (Lifecycle Crosswalk) integration or separate batch.

---

**End of Batch 12 — Services audit_ctx Migration Completion Resolution Notes.**

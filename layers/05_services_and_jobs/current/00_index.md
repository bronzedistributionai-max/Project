# 00 — فهرس تقارير طبقة Services & Jobs (الوضع الحالي)

> **حالة هذا المجلد**: توثيق طبقة Services & Jobs كما هي مكتوبة الآن في المشروع.
> **المصدر الأول**: الكود الحالي (~9 ملفات أساسية، ~9,217 سطر).
> **المنهج**: تركيز على السلوك والقواعد والضمانات — لا شرح الكود حرفياً.
> **القاعدة**: لا تخمين، لا افتراضات، لا future design.

---

## 1. نطاق الدراسة (Scope)

### 1.1 مَسؤولية الطبقة (من `00_INITIAL_LAYER_MAP.md`)

> "تنفّذ العمليات المركّبة في التطبيق مثل الإشعارات، الجدولة، الاستيراد، التصدير، وإدارة الملفات."

> "ما لا تفعله: عرض، تخزين مباشر، أو إنشاء قواعد عمل جديدة خارج طبقة Business Logic."

### 1.2 الملفات المُحَلَّلة + نوع العلاقة

| الملف | الأسطر | نوع العلاقة | الدور المختصر |
|------|--------|------|----------------|
| `modules/scheduler.py` | 1,405 | Core service (job orchestration) | 9 cron jobs + circuit breaker integration |
| `modules/notifier.py` | 500 | Core service (notification dialog) | modal QDialog + queue + dedup |
| `modules/case_service.py` | 568 | Core service (case CRUD orchestration) | create_case + update_case + FileSpec handling |
| `modules/import_validator.py` | 853 | Core service (import stage 2) | validate + classify + dedup + scope-aware |
| `modules/import_writer.py` | 1,214 | Core service (import stage 3) | atomic write + backup + transaction |
| `modules/excel_importer.py` | 730 | Core service (import stage 1) | Excel read + clean + memory budget |
| `modules/excel_exporter.py` | 443 | Core service (export) | Excel write + atomic replace + sanitize |
| `modules/ical_exporter.py` | 301 | Core service (export) | RFC 5545 .ics + UTF-8 byte-fold |
| `modules/file_manager.py` | 758 | Core service (file/folder mgmt) | per-case folder ops + SMB retry |
| `utils/upload_staging.py` | 2,095 | File-transfer service (cross-layer) | atomic staging + heartbeat + orphan sweep — **مَلكية مُشْتَرَكة مع Communication** |
| `utils/circuit_breaker.py` | 257 | Reliability primitive (touched by) | state machine — **مَلكية أساسية: Reliability/Cross-cutting** |

**الإجمالي**: ~9,124 سطر (بدون الملفات المُشْتَرَكة).

### 1.3 ملاحظة على المَواقع والمَلكية

- `modules/` — الـ services الأساسية الموَحَّدة في مَوقع واحد.
- `utils/` — يَحوي helpers (upload_staging، circuit_breaker، sample_data).
- **scheduler.py** — في `modules/`، **مَلكيته الأساسية = Services & Jobs** (job topology + circuit breaker as service)، وقد تَم تَحليله أيضاً في Communication/current من زاوية orchestration touched by communication.
- **upload_staging.py** — مَلكية مُشْتَرَكة بين Services & Jobs (file-transfer service) و Communication (transport-level integration with api_client).
- **circuit_breaker.py** — مَلكيته الأساسية = Reliability primitive (cross-cutting). حُلِّل هنا لأن scheduler يَستهلكه.
- **notifier.py** — UI-adjacent (يَستخدم QDialog) لكنه service لأن مَسؤوليته عَرض إشعارات scheduled. مَلكية مُشْتَرَكة مع UI.
- **import pipeline (3 ملفات)** — pipeline مُتَكامل: excel_importer (read) → import_validator (classify) → import_writer (write atomic).

> **هذه الملفات تَم تَحليلها ضمن Services & Jobs/current** لأنها تُنَفِّذ عمليات مُرَكَّبة:
> - **الجدولة** (scheduler — 9 cron jobs).
> - **الإشعارات** (notifier — modal dialog، tray balloon via scheduler events).
> - **الاستيراد** (excel_importer + import_validator + import_writer).
> - **التصدير** (excel_exporter + ical_exporter).
> - **إدارة الملفات** (file_manager + upload_staging).
> - **Reliability** (circuit_breaker — touched by scheduler).
> - **CRUD orchestration** (case_service — multi-step Save).
>
> **هذا لا يَعني أن مَلكيتها المستقبلية مَحسومة داخل Services & Jobs.** بعض هذه الملفات مَلكية مُشْتَرَكة:
> - **Communication**: scheduler (R5-4 heartbeat)، upload_staging (api_client integration).
> - **UI**: notifier (QDialog)، tray (consumer of scheduler events).
> - **Reliability/Cross-cutting**: circuit_breaker.
> - **File Services**: upload_staging، file_manager.
> - **Import Support**: import pipeline shared concept.
>
> القرار النهائي للـ ownership يُحسَم في `future/` بعد مُقارَنة الطبقات. هنا، الـ تَحليل = **من زاوية Services & Jobs فقط**.

### 1.4 ما يَخرج عن الطبقة لكنه مرتبط بها

- `utils/write_lock.py` — cross-cutting lock chain.
- `utils/event_bus.py` — pub/sub (Communication).
- `utils/circuit_breaker.py` — reliability primitive (touched but not owned).
- `modules/cases_db.py`، `history_db.py`، `column_meta_db.py`، `mapping_db.py`، `status_db.py`، `settings_db.py`، `database.py` — Repository layer (services يَستهلكونها).
- `modules/logic.py` — Business Logic (scheduler يَستهلك `run_check_cycle`).
- `utils/setting_keys.py` — Events constants.
- `utils/exceptions.py` — domain exceptions.
- `utils/date_utils.py` — date parsing helpers.
- `utils/path_safety.py` — filename sanitization.
- `utils/files_root.py` — UNC/SMB path routing.
- `utils/helpers.py` — BACKUPS_DIR، cleanup_backups.
- `utils/sentry_setup.py` — error reporting (scheduler forwards via Batch 07 / Snake.md 6.7).

### 1.5 ما تَستهلك Services & Jobs مباشرة

- `main.py` — يَستدعي `scheduler.init` + `scheduler.start`.
- UI (`ui/redesign/import_wizard.py`، `record_form.py`، إلخ) — يَستهلك case_service، import pipeline، exporters.
- `server/rpc_app.py` — يَستهلك case_service، import_writer، import_validator (proxied) + يُسَلِّم heartbeat إلى scheduler.
- `modules/api_client.py` — يَستهلك upload_staging (file-staging interception).
- `modules/tray.py` — يَستهلك event_bus events من scheduler (CIRCUIT_BREAKER_OPENED، DB_HEALTH_DEGRADED).

---

## 2. خريطة التقارير

### القسم أ — Job Orchestration

| التقرير | المحتوى |
|---------|---------|
| [01_overview.md](01_overview.md) | نظرة كلية + هيكل + 5 مَسؤوليات + 3-mode interaction |
| [02_scheduler_jobs.md](02_scheduler_jobs.md) | 9 cron jobs + circuit breaker integration + service tiers |
| [03_circuit_breaker.md](03_circuit_breaker.md) | state machine + dual-clock + ownership note (Reliability primary) |

### القسم ب — Notifications + Case Operations

| التقرير | المحتوى |
|---------|---------|
| [04_notifier.md](04_notifier.md) | modal QDialog + singleton guard + thread invariants + tray balloon |
| [05_case_service.md](05_case_service.md) | create_case + update_case + FileSpec + SaveResult + compensating delete |

### القسم ج — Import Pipeline

| التقرير | المحتوى |
|---------|---------|
| [06_excel_importer.md](06_excel_importer.md) | stage 1: read Excel + clean + memory budget + xlsx-bomb defense |
| [07_import_validator.md](07_import_validator.md) | stage 2: validate + classify + scope-aware + atomic snapshot |
| [08_import_writer.md](08_import_writer.md) | stage 3: write atomic + backup + transaction + cancel |

### القسم د — Exports + File Management

| التقرير | المحتوى |
|---------|---------|
| [09_excel_exporter.md](09_excel_exporter.md) | export Excel + atomic replace + formula sanitize |
| [10_ical_exporter.md](10_ical_exporter.md) | RFC 5545 .ics + UTF-8 byte-fold + UID stability |
| [11_file_manager.md](11_file_manager.md) | per-case folder ops + SMB retry + atomic copy |
| [12_upload_staging.md](12_upload_staging.md) | atomic staging + heartbeat + orphan sweep — **shared with Communication** |

### القسم هـ — Cross-cutting

| التقرير | المحتوى |
|---------|---------|
| [13_consumers.md](13_consumers.md) | من يَستهلك Services & Jobs |
| [14_boundary_violations.md](14_boundary_violations.md) | كسور الحدود + cross-layer guarantees |
| [15_invariants_and_contracts.md](15_invariants_and_contracts.md) | invariants عبر الـ pipeline + cross-layer contracts |

### القسم و — Issues + Quality + Closure

| التقرير | المحتوى |
|---------|---------|
| [16_known_issues_active.md](16_known_issues_active.md) | KNOWN LIMITATIONs + tripwires + gaps |
| [17_known_issues_fixed.md](17_known_issues_fixed.md) | bugs تاريخية: F-NN، CR-N، CLI-N، Batch NN، إلخ |
| [18_strengths.md](18_strengths.md) | نقاط القوة |
| [19_weaknesses.md](19_weaknesses.md) | نقاط الضعف |
| [20_services_and_jobs_current_preservation_summary.md](20_services_and_jobs_current_preservation_summary.md) | **Preservation Summary + Closure Note** |

---

## 3. ترتيب القراءة المقترح

### للقارئ الذي يريد فهماً كاملاً
01 → 20 بالترتيب.

### للقارئ الذي يَكتب `future/`
ابدأ بـ 20 (Preservation Summary). ثم: 19 → 18 → 14 → 15 → 16 → 17 → 02 → 06-08 (import pipeline) → 05 → 04 → 11-12 → 09-10 → 03 → 13 → 01.

---

## 4. اصطلاحات التوثيق

- روابط للكود: `scheduler.py:441` (clickable).
- أسماء حرفية: `code style` للـ classes/functions/events.
- Markers الموجودة في الكود:
  - `F-NN` / `F-NNN` — Fix marker.
  - `CR-N` / `CR-NN` — Code review.
  - `CLI-NN` — Client-related.
  - `IMP-NN` — Import pipeline.
  - `IW-NN` — Import writer.
  - `FM-NN` — File manager.
  - `EXP-NN` — Export.
  - `ICAL-NN` — iCal exporter.
  - `CAS-NN` — Case service.
  - `NTF-NN` — Notifier.
  - `UPLD-NN` — Upload staging.
  - `CB-NN` — Circuit breaker.
  - `Batch NN / Snake.md X.Y` — batched cleanup.
  - `error.md #N` — external error log.
  - `Issue 0NN` — issue tracker.
  - `Patch 1 #N` — Patch series.
  - `analysis/00N` — analysis docs.

---

## 5. حالة التقارير

تَم إنشاء تقارير `05_services_and_jobs/current/` من **00 إلى 20**.

**الحالة**: مسودة قيد الكتابة.

> `services_and_jobs/future` خارج النطاق — لا يُبدَأ قبل اعتماد الـ Closure.

---

## 6. ما لا يدخل في هذا المجلد

- **future/**: التصميم المستقبلي — في `05_services_and_jobs/future/`.
- **قرارات تقنية مستقبلية**: لا تدخل هنا.
- **refactor proposals**: current يَصف الواقع.
- **مسودات قديمة**: لو وُجدَت، تُنقَل إلى `_drafts/` (غير معتمد).

---

## 7. الـ Gaps المُتَوَقَّعة (سَتُسَجَّل في 20)

- F-37b (cached formula values silently accepted في excel_importer) — deferred.
- AUDIT_LOG_FAILURE dedup للـ stuck folders — KNOWN LIMITATION.
- Tier 3 of backup fallback ("CONFIRM NO BACKUP" dialog) — deferred (cross-thread Qt marshalling).
- circuit_breaker dual-clock interaction with scheduler suspend-detect = full coverage gap.
- Multi-server HA — NOT supported (single PID lock).
- IPv6 / cross-platform — not supported.
- F-011 staging heartbeat = mitigation NOT invariant — tripwire.
- Hidden cross-layer contracts (R3-5، R5-4، F-12، F-31) documented في comments فقط.

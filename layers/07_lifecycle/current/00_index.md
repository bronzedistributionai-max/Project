# 00 — فهرس تقارير طبقة Lifecycle (الوضع الحالي)

> **حالة هذا المجلد**: توثيق طبقة Lifecycle كما هي مكتوبة الآن في المشروع.
> **المصدر الأول**: الكود الحالي (~5 ملفات، ~4,533 سطر مع main.py).
> **المنهج**: تركيز على السلوك والقواعد والضمانات — لا شرح الكود حرفياً.
> **القاعدة**: لا تخمين، لا افتراضات، لا future design.

---

## 1. نطاق الدراسة (Scope)

### 1.1 مَسؤولية الطبقة (من `00_INITIAL_LAYER_MAP.md`)

> "تنسّق الإقلاع والإغلاق وإدارة العملية."

> "ما لا تفعله: تخزين بيانات الأعمال، عرض، تطبيق قواعد العمل، أو الاتصال بالشبكة خارج التنسيق الأولي."

### 1.2 الملفات المُحَلَّلة + نوع العلاقة

| الملف | الأسطر | نوع العلاقة | الدور المختصر |
|------|--------|------|----------------|
| `main.py` | 3,014 | Core lifecycle (PRIMARY OWNERSHIP) | entry point + boot + shutdown + signals + check_queue + daily reset + role resolution + single-instance lock |
| `server/launcher.py` | 869 | Server-mode lifecycle (touched-by) | server bootstrap + uvicorn thread + drain shutdown — **مَلكية مُشْتَرَكة مع Communication** |
| `modules/tray.py` | 524 | System tray (touched-by) | QSystemTrayIcon + menu + balloons — **مَلكية أساسية: UI** |
| `utils/startup_manager.py` | 212 | Windows auto-startup (touched-by) | HKCU\Run Registry — **مَلكية أساسية: Configuration & Identity** |
| `server/cutover_verify.py` | 122 | Audit tool (touched-by) | post-merge orphan check — **مَلكية أساسية: Communication** |

**الإجمالي**: ~4,541 سطر (مع touched-by files).

### 1.3 ملاحظة على المَواقع والمَلكية

- `main.py` في root — **PRIMARY OWNERSHIP** للـ Lifecycle. كل boot + shutdown + signal handling + daily reset + check_queue.
- `server/launcher.py` — حُلِّل أيضاً في Communication/current من زاوية server bootstrap. هنا تَحليل من زاوية Lifecycle.
- `modules/tray.py` — **مَلكية أساسية: UI** (QSystemTrayIcon widget). حُلِّل هنا لأن tray يَتَفاعل مع lifecycle (setup على boot، stop على shutdown).
- `utils/startup_manager.py` — **مَلكية أساسية: Configuration & Identity** (auto-startup decision). حُلِّل في `06_configuration_and_identity/current/08_startup_manager.md`. mentioned هنا فقط للـ relation.
- `server/cutover_verify.py` — **مَلكية أساسية: Communication** (R7-3 post-merge audit). mentioned هنا فقط.

> **هذه الملفات تَم تَحليلها ضمن Lifecycle/current** لأنها تَشارك في:
> - **Boot orchestration** (main.py + launcher.py).
> - **Shutdown ordering** (main.py + launcher.py).
> - **Single-instance enforcement** (main.py + launcher.py).
> - **Signal handling** (main.py).
> - **System tray lifecycle** (tray.py setup/stop).
> - **Auto-startup decision** (startup_manager — touched-by).
>
> **هذا لا يَعني أن مَلكيتها المستقبلية مَحسومة داخل Lifecycle.** بعض هذه الملفات قد تَكون مَملوكة أو مُشْتَرَكة مع:
> - **Communication**: launcher.py (server-mode bootstrap).
> - **UI**: tray.py (system tray widget).
> - **Configuration & Identity**: startup_manager.py (auto-startup decision).
> - **Communication / Diagnostics**: cutover_verify.py (audit tool).
>
> القرار النهائي للـ ownership يُحسَم في `future/` بعد مُقارَنة الطبقات. هنا، الـ تَحليل = **من زاوية Lifecycle فقط**.

### 1.4 ما يَخرج عن الطبقة لكنه مرتبط بها

- **Configuration & Identity** files (app_config، secret_store، helpers، app_state، setting_keys، local_settings، files_root) — main.py يَستهلكها بكثافة في boot.
- **Communication** files (rpc_app، api_client، event_bus، change_listener، server_watchdog، lan_discovery، tls_cert) — main.py يُهَيِّئها في boot.
- **Services & Jobs** files (scheduler، notifier، case_service، file_manager) — main.py يَستهلكها.
- **Database** files (database، cases_db، settings_db، status_db) — main.py يُنادي database.initialize.
- **UI** files (main_window، first_run_dialog، settings_window، detail_window، dialog_service، theme) — main.py يُنشِئ ويَدير.

### 1.5 ما تَستهلك Lifecycle مباشرة

- **OS** (Windows) — single-instance lock + signal handlers + atexit.
- **PyInstaller** (frozen builds) — `sys._MEIPASS` للـ icons، `sys.frozen` لـ role detection.
- **All other layers** — لأن Lifecycle يُهَيِّئها على boot ويُغْلِقها على shutdown.

---

## 2. خريطة التقارير

### القسم أ — Core Lifecycle (main.py)

| التقرير | المحتوى |
|---------|---------|
| [01_overview.md](01_overview.md) | نظرة كلية + 5 مَسؤوليات + 3-mode boot/shutdown |
| [02_main_entry_point.md](02_main_entry_point.md) | main.py boot + shutdown + check_queue + 21-step boot sequence |
| [03_role_resolution_and_first_run.md](03_role_resolution_and_first_run.md) | _resolve_role flow + first-run wizard + late-wizard restart |
| [04_signal_handling.md](04_signal_handling.md) | SIGINT/SIGTERM/SIGBREAK + atexit + main-thread processing |
| [05_single_instance_lock.md](05_single_instance_lock.md) | main.py file-lock + show-signal coordination |
| [06_daily_reset_flow.md](06_daily_reset_flow.md) | _daily_reset + MIDNIGHT_RESET_REQUESTED + backoff + give-up |

### القسم ب — Touched-by (Lifecycle-related but not primary)

| التقرير | المحتوى |
|---------|---------|
| [07_server_launcher.md](07_server_launcher.md) | launcher.py from Lifecycle lens — **shared with Communication** |
| [08_tray_lifecycle.md](08_tray_lifecycle.md) | tray.py setup/stop + balloon handlers — **primary UI** |

### القسم ج — Cross-cutting

| التقرير | المحتوى |
|---------|---------|
| [09_consumers.md](09_consumers.md) | من يَستهلك Lifecycle |
| [10_boundary_violations.md](10_boundary_violations.md) | كسور الحدود + cross-layer guarantees |
| [11_invariants_and_contracts.md](11_invariants_and_contracts.md) | invariants + cross-layer contracts + behavioral flows |

### القسم د — Issues + Quality + Closure

| التقرير | المحتوى |
|---------|---------|
| [12_known_issues_active.md](12_known_issues_active.md) | KNOWN LIMITATIONs + tripwires + gaps |
| [13_known_issues_fixed.md](13_known_issues_fixed.md) | bugs تاريخية: MAIN-NN، F-NN، LCH-NN، TRY-NN، إلخ |
| [14_strengths.md](14_strengths.md) | نقاط القوة |
| [15_weaknesses.md](15_weaknesses.md) | نقاط الضعف |
| [16_lifecycle_current_preservation_summary.md](16_lifecycle_current_preservation_summary.md) | **Preservation Summary + Closure Note** |

---

## 3. ترتيب القراءة المقترح

### للقارئ الذي يريد فهماً كاملاً
01 → 16 بالترتيب.

### للقارئ الذي يَكتب `future/`
ابدأ بـ **16** (Preservation Summary). ثم: 15 → 14 → 10 → 11 → 12 → 13 → 02 → 03 → 04 → 05 → 06 → 07 → 08 → 09 → 01.

---

## 4. اصطلاحات التوثيق

- روابط للكود: `main.py:1501` (clickable).
- أسماء حرفية: `code style` للـ classes/functions/events.
- Markers الموجودة في الكود:
  - `MAIN-NN` — main.py-specific.
  - `F-NN` / `F-NNN` — Fix marker.
  - `LCH-NN` — Launcher.
  - `TRY-NN` — Tray.
  - `R-N-N` — Roadmap requirement.
  - `H-NN` — Hardening.
  - `CR-NN` — Code review.
  - `CF-N` — Change-listener fix.
  - `G-NN` — General fix.
  - `M-NN` — Memory/milestone.
  - `Patch 1 #N` — Patch series.
  - `Issue 0NN` — Issue tracker.
  - `Batch NN / Snake.md X.Y` — batched cleanup.
  - `error.md #N` — external error log.
  - `DIAG-HTTPS` — diagnostic HTTPS tracer.
  - `SHOW-SPY` — Toplevel-widget tracer.
  - `PERF-NN` — Performance.

---

## 5. حالة التقارير

تَم إنشاء تقارير `07_lifecycle/current/` من **00 إلى 16**.

**الحالة**: مسودة قيد الكتابة.

> `lifecycle/future` خارج النطاق — لا يُبدَأ قبل اعتماد الـ Closure.

---

## 6. ما لا يدخل في هذا المجلد

- **future/**: التصميم المستقبلي — في `07_lifecycle/future/`.
- **قرارات تقنية مستقبلية**: لا تدخل هنا.
- **refactor proposals**: current يَصف الواقع.
- **مسودات قديمة**: لو وُجدَت، تُنقَل إلى `_drafts/` (غير معتمد).

---

## 7. الـ Gaps المُتَوَقَّعة (سَتُسَجَّل في 16)

- main.py = 3,014 سطر monolithic — testing complexity.
- Launcher ownership shared with Communication.
- tray.py primary UI ownership — Lifecycle interaction limited.
- startup_manager primary Configuration & Identity ownership.
- cutover_verify primary Communication ownership.
- Single-instance enforcement = Windows-specific (.lock file).
- Signal handlers = Unix + Windows differences.
- atexit hook MUST cover EVERY sys.exit path (MAIN-13).
- Late-wizard restart loop guard = env var TRADEM_LATE_WIZARD_RESTART_ENV.
- Boot ordering brittleness (21-step sequence).
- Cross-platform support (frozen vs dev، PyInstaller، sys._MEIPASS).

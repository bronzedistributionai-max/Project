# 00 — فهرس تقارير طبقة Configuration & Identity (الوضع الحالي)

> **حالة هذا المجلد**: توثيق طبقة Configuration & Identity كما هي مكتوبة الآن في المشروع.
> **المصدر الأول**: الكود الحالي (~11 ملف، ~3,479 سطر).
> **المنهج**: تركيز على السلوك والقواعد والضمانات — لا شرح الكود حرفياً.
> **القاعدة**: لا تخمين، لا افتراضات، لا future design.

---

## 1. نطاق الدراسة (Scope)

### 1.1 مَسؤولية الطبقة (من `00_INITIAL_LAYER_MAP.md`)

> "تحفظ إعدادات التطبيق، تدير الأسرار، وتحدد الدور (standalone/server/client)."

> "ما لا تفعله: تخزين بيانات الأعمال، عرض، أو تطبيق قواعد العمل."

### 1.2 الملفات المُحَلَّلة + نوع العلاقة

| الملف | الأسطر | نوع العلاقة | الدور المختصر |
|------|--------|------|----------------|
| `utils/app_config.py` | 645 | Core config | المصدر الأوحد لـ app_config.json + role + token + paths |
| `utils/app_state.py` | 364 | Core identity (ContextVars) | active scope + per-request scope + pause/import slot |
| `utils/secret_store.py` | 662 | Core identity (security) | 3-tier token encryption — **مَلكية مُشْتَرَكة مع Communication** |
| `utils/local_settings.py` | 134 | Per-PC config | local_settings.json (theme، START_ON_BOOT، notifications_enabled_on_this_pc) |
| `utils/setting_keys.py` | 206 | Constants + DEFAULTS | StrEnum keys + Events + DEFAULTS dict |
| `utils/helpers.py` | 187 | Path foundation | BASE_DIR + DATA_DIR + DB_PATH + ensure_dirs + cleanup_backups |
| `utils/startup_manager.py` | 212 | Identity (auto-startup) | Windows Registry HKCU\Run entry |
| `utils/files_root.py` | 96 | Path routing | role-based attachment root (local/UNC) |
| `utils/path_safety.py` | 194 | Support primitive (touched-by) | sanitize_user_filename + assert_inside — **مَلكية: cross-cutting File Safety** |
| `utils/messages.py` | 95 | Support primitive (touched-by) | Arabic error catalog — **مَلكية: UI/Error Reporting** |
| `modules/settings_db.py` | 684 | Settings store (touched-by) | DB-backed settings — **مَلكية أساسية: Database layer** |

**الإجمالي**: ~3,479 سطر.

### 1.3 ملاحظة على المَواقع والمَلكية

- `utils/` — يَحوي معظم الـ Configuration & Identity files.
- `modules/settings_db.py` — في `modules/` لأنه DB-backed، مَلكيته الأساسية = Database layer. حُلِّل هنا لأنه يَخزُن settings.
- **secret_store.py** — مَلكية مُشْتَرَكة بين Configuration & Identity (token at-rest = identity material) و Communication (security support للـ pairing/auth). حُلِّل أيضاً في Communication/current.
- **path_safety.py + messages.py** — support primitives. تُسْتَهْلَك من Configuration & Identity لكن مَلكيتها الأساسية = cross-cutting (File Safety / UI Error).
- **startup_manager.py** — auto-startup = identity decision (هل التَطبيق يَنطلق مع OS؟). Windows-only.

> **هذه الملفات تَم تَحليلها ضمن Configuration & Identity/current** لأنها تَشارك في:
> - **حفظ الإعدادات** (app_config.py + local_settings.py + settings_db).
> - **إدارة الأسرار** (secret_store.py + token encryption).
> - **تَحديد الدور** (app_config.role: standalone/server/client + startup_manager).
> - **تَحديد الهوية** (app_state ContextVars: scope/user/IP).
> - **مَسارات الـ paths** (helpers.BASE_DIR + files_root + app_config paths).
>
> **هذا لا يَعني أن مَلكيتها المستقبلية مَحسومة داخل Configuration & Identity.** بعض هذه الملفات قد تَكون مَملوكة أو مُشْتَرَكة مع:
> - **Communication / Security** (secret_store، token encryption).
> - **Cross-cutting File Safety** (path_safety).
> - **UI / Error Reporting** (messages).
> - **Database** (settings_db).
> - **Lifecycle** (startup_manager، helpers.ensure_dirs).
>
> القرار النهائي للـ ownership يُحسَم في `future/` بعد مُقارَنة الطبقات. هنا، الـ تَحليل = **من زاوية Configuration & Identity فقط**.

### 1.4 ما يَخرج عن الطبقة لكنه مرتبط بها

- `utils/exceptions.py` — domain exceptions (catches ConfigError).
- `utils/event_bus.py` — config change events (SETTINGS_CHANGED).
- `utils/tls_cert.py` — uses app_config (Communication-owned).
- `utils/invite.py` — uses app_config (Communication-owned).
- `server/launcher.py` — reads app_config (boots based on role).
- `modules/api_client.py` — reads app_config + secret_store (Communication-owned).
- `server/rpc_app.py` — reads app_config (Communication-owned).
- `main.py` — entry point, calls helpers.ensure_dirs + app_config.load + sets up scope.

### 1.5 ما تَستهلك Configuration & Identity مباشرة

- `main.py` — boot sequence (load config، detect role، set scope).
- All Communication files (rpc_app، api_client، launcher، watchdog، invite، tls_cert، secret_store).
- All Services & Jobs files (scheduler reads settings، import_writer reads IMPORT_BATCH_SIZE، etc.).
- All Database files (cases_db، history_db، column_meta_db scope-aware via app_state).
- UI files (settings_window writes config، record_form reads scope).
- Tests pinned by tests/test_app_config_*.py + test_secret_store_*.py + test_F004_*.py + test_F-29_*.py.

---

## 2. خريطة التقارير

### القسم أ — Core Config + Identity

| التقرير | المحتوى |
|---------|---------|
| [01_overview.md](01_overview.md) | نظرة كلية + 5 مَسؤوليات + 3-mode role detection |
| [02_app_config.md](02_app_config.md) | central app_config.json + ConfigError + atomic update + roles |
| [03_app_state.md](03_app_state.md) | ContextVars + active scope vs current scope + pause/import slot |
| [04_secret_store.md](04_secret_store.md) | 3-tier token encryption — **shared with Communication** |

### القسم ب — Per-PC + Constants + Paths

| التقرير | المحتوى |
|---------|---------|
| [05_local_settings.md](05_local_settings.md) | per-PC settings (theme، START_ON_BOOT، notifications_enabled_on_this_pc) |
| [06_setting_keys.md](06_setting_keys.md) | StrEnum keys + Events + DEFAULTS |
| [07_helpers_and_files_root.md](07_helpers_and_files_root.md) | BASE_DIR foundation + role-based attachment root |
| [08_startup_manager.md](08_startup_manager.md) | Windows Registry auto-startup |

### القسم ج — Support Primitives (touched-by)

| التقرير | المحتوى |
|---------|---------|
| [09_path_safety.md](09_path_safety.md) | sanitize_user_filename + assert_inside — **مَلكية: cross-cutting** |
| [10_messages.md](10_messages.md) | Arabic error catalog — **مَلكية: UI/Error** |
| [11_settings_db_relation.md](11_settings_db_relation.md) | DB-backed settings — **مَلكية: Database** |

### القسم د — Cross-cutting

| التقرير | المحتوى |
|---------|---------|
| [12_consumers.md](12_consumers.md) | من يَستهلك Configuration & Identity |
| [13_boundary_violations.md](13_boundary_violations.md) | كسور الحدود + cross-layer guarantees |
| [14_invariants_and_contracts.md](14_invariants_and_contracts.md) | invariants + cross-layer contracts |

### القسم هـ — Issues + Quality + Closure

| التقرير | المحتوى |
|---------|---------|
| [15_known_issues_active.md](15_known_issues_active.md) | KNOWN LIMITATIONs + tripwires + gaps |
| [16_known_issues_fixed.md](16_known_issues_fixed.md) | bugs تاريخية: F-NN، CFG-N، MAIN-N، SS-NN، إلخ |
| [17_strengths.md](17_strengths.md) | نقاط القوة |
| [18_weaknesses.md](18_weaknesses.md) | نقاط الضعف |
| [19_configuration_and_identity_current_preservation_summary.md](19_configuration_and_identity_current_preservation_summary.md) | **Preservation Summary + Closure Note** |

---

## 3. ترتيب القراءة المقترح

### للقارئ الذي يريد فهماً كاملاً
01 → 19 بالترتيب.

### للقارئ الذي يَكتب `future/`
ابدأ بـ **19** (Preservation Summary). ثم: 18 → 17 → 13 → 14 → 15 → 16 → 02 → 03 → 04 → 05 → 06 → 07 → 08 → 09-11 → 12 → 01.

---

## 4. اصطلاحات التوثيق

- روابط للكود: `app_config.py:412` (clickable).
- أسماء حرفية: `code style` للـ classes/functions/events.
- Markers الموجودة في الكود:
  - `F-NN` / `F-NNN` — Fix marker.
  - `CFG-NN` — Config-specific.
  - `MAIN-NN` — Main entry / startup.
  - `SS-NN` — Secret store.
  - `STARTUP-NN` — Startup manager / boot.
  - `PATH-NN` — Path safety.
  - `R-N-N` — Roadmap requirement.
  - `Issue 0NN` — Issue tracker.
  - `Patch 1 #N` — Patch series.
  - `M-N` / `M2`, `M5`, `M6`, `M9` — milestones.
  - `L-N` / `L4`, `L6` — observability/logging.
  - `H2`، `C1` — error.md hardening references.
  - `Batch NN / Snake.md X.Y` — batched cleanup.
  - `error.md #N` — external error log.
  - `2026-04-18` — path unification date.

---

## 5. حالة التقارير

تَم إنشاء تقارير `06_configuration_and_identity/current/` من **00 إلى 19**.

**الحالة**: مسودة قيد الكتابة.

> `configuration_and_identity/future` خارج النطاق — لا يُبدَأ قبل اعتماد الـ Closure.

---

## 6. ما لا يدخل في هذا المجلد

- **future/**: التصميم المستقبلي — في `06_configuration_and_identity/future/`.
- **قرارات تقنية مستقبلية**: لا تدخل هنا.
- **refactor proposals**: current يَصف الواقع.
- **مسودات قديمة**: لو وُجدَت، تُنقَل إلى `_drafts/` (غير معتمد).

---

## 7. الـ Gaps المُتَوَقَّعة (سَتُسَجَّل في 19)

- Tier 3 plaintext fallback (secret_store) = WARNING-only، حدود الأمان غير مَحسومة.
- Legacy DPAPI envelope compat (pre-F-27) = deprecation pathway غير مَحسوم.
- Cross-platform support: Windows-only (DPAPI، startup_manager، file_manager SMB).
- Settings drift between local DEFAULTS (setting_keys) and DB DEFAULTS (settings_db.insert_defaults) = manual sync.
- ConfigError raised + main aborts startup = good behavior لكن recovery flow ليس مَوثقاً بشكل كامل.

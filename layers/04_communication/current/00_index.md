# 00 — فهرس تقارير طبقة Communication (الوضع الحالي)

> **حالة هذا المجلد**: توثيق طبقة Communication كما هي مكتوبة الآن في المشروع.
> **المصدر الأول**: الكود الحالي (16 ملف، ~14,609 سطر).
> **المنهج**: تركيز على السلوك والقواعد والضمانات — لا شرح الكود حرفياً.
> **القاعدة**: لا تخمين، لا افتراضات، لا future design.

---

## 1. نطاق الدراسة (Scope)

### 1.1 الملفات المُحَلَّلة في هذه الطبقة + نوع العلاقة

| الملف | الأسطر | نوع العلاقة | الدور المختصر |
|------|--------|------|----------------|
| `server/rpc_app.py` | 3,639 | Core communication | FastAPI server + endpoints + auth + change-log + presence + import sessions |
| `modules/api_client.py` | 2,312 | Core communication | client-side RPC proxy (_RemoteModule) + TLS pinning + retry/scope injection |
| `utils/rpc_types.py` | 409 | Wire contract | dataclass/exception/enum registries + JSON codec |
| `utils/change_listener.py` | 293 | Cross-process sync | client-side /changes long-poll (R3-1) |
| `utils/event_bus.py` | 401 | In-process pub/sub (cross-cutting) | main-thread marshaller (F-01) — مُسْتَخْدَم من كل الطبقات |
| `modules/scheduler.py` | 1,405 | Orchestration **touched by** communication | 9 cron jobs (مَلكية أساسية: Services & Jobs / Lifecycle) |
| `utils/upload_staging.py` | 2,095 | File-transfer/staging **touched by** communication | atomic ops + orphan cleanup + heartbeat (مَلكية مُشْتَرَكة: File Services / Import Support) |
| `utils/circuit_breaker.py` | 257 | Reliability **touched by** communication | state machine (مَلكية أساسية: Reliability / Cross-cutting) |
| `utils/server_watchdog.py` | 294 | Health monitoring | client-side /health poller (مَلكية: Reliability / Lifecycle) |
| `server/launcher.py` | 869 | Server lifecycle / communication bootstrap | PID-lock + TLS + drain (مَلكية مُشْتَرَكة مع Lifecycle) |
| `utils/secret_store.py` | 662 | Security support | DPAPI/Fernet/plaintext token encryption (مَلكية: Security / Configuration) |
| `utils/tls_cert.py` | 582 | Security support | self-signed cert generation + validation (مَلكية: Security) |
| `utils/invite.py` | 497 | Pairing/security support | tradem://v1/ URI codec (مَلكية: Security / Pairing) |
| `utils/lan_discovery.py` | 383 | Discovery support | UDP responder + client probe (مَلكية: Setup / Discovery) |
| `utils/server_setup.py` | 389 | Setup/deployment support | Windows SMB share + firewall automation (مَلكية: Setup / Deployment) |
| `server/cutover_verify.py` | 122 | Audit tool (cross-cutting) | post-merge audit (مَلكية: Diagnostics / QA) |

**الإجمالي**: ~14,609 سطر.

### 1.2 ملاحظة على النطاق والمَلكية

- `server/` — يَحوي الـ RPC server + launcher + cutover.
- `modules/api_client.py` — في `modules/` تاريخياً، لكن سلوكياً = client transport (Core communication).
- `modules/scheduler.py` — في `modules/`، **مَلكيته الأساسية ليست Communication** — هو orchestration / Services & Jobs.
- `utils/` — يَحوي cross-cutting infrastructure: event_bus، circuit_breaker، TLS، secret_store، LAN discovery، watchdog، change_listener، rpc_types، invite، server_setup، server_watchdog، upload_staging.

> **هذه الملفات تَم تَحليلها ضمن Communication/current** لأنها تَشارك في:
> - النَقل عبر العمليات (RPC server + client proxy).
> - المَزامنة عبر العمليات (/changes long-poll، change_listener).
> - الـ pub/sub داخل العملية (event_bus).
> - الأمان (TLS، secret store، token encryption، pairing).
> - الـ discovery + setup (LAN discovery، server_setup).
> - مُراقَبة الاتصال (watchdog).
> - الـ file transfer (upload_staging).
> - الـ orchestration التي تَلتمس Communication (scheduler + circuit breaker).
>
> **هذا لا يَعني أن مَلكيتها المستقبلية مَحسومة داخل Communication.** بعض هذه الملفات قد تَكون مَملوكة أو مُشْتَرَكة مع:
> - **Services & Jobs** (scheduler، upload_staging).
> - **Lifecycle** (launcher، server_watchdog، graceful shutdown).
> - **Logging/Diagnostics** (cutover_verify، metrics).
> - **Security/Reliability** (secret_store، tls_cert، invite، circuit_breaker).
> - **Setup/Deployment** (server_setup، lan_discovery).
> - **Cross-cutting** (event_bus).
>
> القرار النهائي للـ ownership يُحسَم في `future/` بعد مُقارَنة الطبقات. هنا، الـ تَحليل = **من زاوية Communication فقط**.

### 1.3 ما يخرج عن الطبقة لكنه مرتبط بها

- `utils/write_lock.py` — cross-cutting lock chain، تَستهلكه الـ Communication لكنه ليس مَملوكاً لها.
- `utils/app_state.py` — ContextVar للـ scope، تَستهلكها الـ Communication.
- `utils/exceptions.py` — domain exceptions (DatabaseError، RPCError، AuthenticationError) تُسْتَخدَم في encoding.
- `utils/setting_keys.py` — `Events` constants للـ event_bus.
- `modules/database.py` — VALID_SCOPES، init flow.
- `modules/cases_db.py` — write_lock chain target.

### 1.4 ما تَستهلك Communication مباشرة

- `main.py` — entry point لـ client/server/standalone modes.
- `server/launcher.py` — يُحَمِّل الـ rpc_app + يَتحكم بالـ uvicorn thread.
- UI layer — يَستهلك event_bus للـ pub/sub، api_client للـ RPC dispatch.
- Business Logic — يَستهلك event_bus، scheduler، circuit_breaker.
- Database — تُنادي event_bus.publish عند changes.
- Tests — pinning behavior pinned by tests/test_rpc_*.py + test_F* + test_batch*.

---

## 2. خريطة التقارير

### القسم أ — الـ Transport (RPC Core)

| التقرير | المحتوى |
|---------|---------|
| [01_overview.md](01_overview.md) | نظرة كلية + هيكل + 3 modes (standalone/server/client) |
| [02_rpc_server.md](02_rpc_server.md) | `rpc_app.py` — endpoints + auth + dispatch + idempotency + change-log |
| [03_rpc_client_proxy.md](03_rpc_client_proxy.md) | `api_client.py` — _RemoteModule + retry + scope/limit injection + file staging |

### القسم ب — Pub/Sub + Orchestration

| التقرير | المحتوى |
|---------|---------|
| [04_event_bus_and_change_listener.md](04_event_bus_and_change_listener.md) | `event_bus.py` (in-process) + `change_listener.py` (cross-process) |
| [05_scheduler_circuit_breaker.md](05_scheduler_circuit_breaker.md) | `scheduler.py` (9 cron jobs) + `circuit_breaker.py` (state machine) |

### القسم ج — File Transfer + Lifecycle

| التقرير | المحتوى |
|---------|---------|
| [06_upload_staging.md](06_upload_staging.md) | `upload_staging.py` — atomic staging + orphan cleanup + heartbeat |
| [07_server_lifecycle.md](07_server_lifecycle.md) | `launcher.py` + `cutover_verify.py` — bootstrap + PID lock + shutdown + audit |

### القسم د — Security + Pairing + Discovery

| التقرير | المحتوى |
|---------|---------|
| [08_security_pairing.md](08_security_pairing.md) | `tls_cert.py` + `secret_store.py` + `invite.py` — TLS, secret encryption, pairing URIs |
| [09_lan_discovery_setup.md](09_lan_discovery_setup.md) | `lan_discovery.py` + `server_setup.py` + `server_watchdog.py` |

### القسم هـ — Wire Contract

| التقرير | المحتوى |
|---------|---------|
| [10_rpc_contract.md](10_rpc_contract.md) | `rpc_types.py` — registries + JSON codec + exception transport + change-log protocol |

### القسم و — Cross-cutting

| التقرير | المحتوى |
|---------|---------|
| [11_consumers.md](11_consumers.md) | من يَستهلك Communication: main، UI، BL، DB، tests |
| [12_boundary_violations.md](12_boundary_violations.md) | كسور الحدود + acceptable cross-cutting |

### القسم ز — Issues + Quality + Closure

| التقرير | المحتوى |
|---------|---------|
| [13_known_issues_active.md](13_known_issues_active.md) | KNOWN LIMITATIONs، tripwires، gaps |
| [14_known_issues_fixed.md](14_known_issues_fixed.md) | bugs تاريخية: F-001 إلى F-045، CLI-N، SRV-N، WDG-01، CB-01، Batch 04-10 |
| [15_strengths.md](15_strengths.md) | نقاط القوة |
| [16_weaknesses.md](16_weaknesses.md) | نقاط الضعف |
| [17_communication_current_preservation_summary.md](17_communication_current_preservation_summary.md) | **Preservation Summary + Closure Note** |

---

## 3. ترتيب القراءة المقترح

### للقارئ الذي يريد فهماً كاملاً
01 → 17 بالترتيب.

### للقارئ الذي يبحث عن مشكلة محددة
- **"كيف يَتم authentication؟"** → 02 + 08.
- **"كيف يُسَلَّم event من server إلى client؟"** → 04 + 02 (change-log).
- **"كيف يَعمل circuit breaker؟"** → 05.
- **"كيف يَتم staging الملف؟"** → 06.
- **"ما هو R7-1 / X-Caller-Scope؟"** → 02 + 03.
- **"ما هو F-001 lock ordering؟"** → 02 + 12.

### للقارئ الذي يَكتب `future/`
**ابدأ بـ 17** (Preservation Summary + Closure).
ثم: 16 (weaknesses) → 15 (strengths) → 12 (boundary violations) → 02-03 (RPC core) → 04 (event_bus) → 05 (scheduler) → 06 (staging) → 08 (security).

---

## 4. اصطلاحات التوثيق

- روابط للكود: `rpc_app.py:1574` (clickable).
- أسماء حرفية: `code style` للـ classes/functions/events/headers.
- Markers الموجودة في الكود:
  - `F-NN` / `F-NNN` — Fix marker.
  - `R-N-N` — Roadmap requirement marker.
  - `SRV-NN` — Server-specific fix marker.
  - `CLI-NN` — Client-specific fix marker.
  - `WDG-NN` — Watchdog-specific.
  - `CB-NN` — Circuit-breaker-specific.
  - `INV-NN` — Invite-specific.
  - `LCH-NN` — Launcher-specific.
  - `TLS-NN` — TLS-specific.
  - `SS-NN` — Secret store-specific.
  - `UPLD-NN` — Upload-staging-specific.
  - `EVT-NN` — Event bus-specific.
  - `Batch NN / Snake.md X.Y` — batched cleanup references.
  - `error.md #N` — external error log references.
  - `Issue 0NN` — issue tracker references.
  - `analysis/00N` — analysis document references.
  - `audit-fix` — audit-driven fix.

---

## 5. حالة التقارير

تَم إنشاء تقارير `04_communication/current/` من **00 إلى 17**.

**الحالة**: مسودة قيد الكتابة — تَحت العمل.

> `communication/future` خارج النطاق — لا يُبدَأ قبل اعتماد الـ Closure.

---

## 6. ما لا يدخل في هذا المجلد

- **future/**: التصميم المستقبلي للـ Communication — في `04_communication/future/`.
- **قرارات تقنية مستقبلية**: لا تدخل هنا.
- **refactor proposals**: current يَصف الواقع.

---

## 7. الـ Gaps المُتَوَقَّعة (سَتُسَجَّل في 17)

- `circuit_breaker.py` interaction مع scheduler موَثَّق نمطياً، لكن full failure-injection coverage غير مُتاحة.
- بعض markers في `rpc_app.py` (P4_DAY2_DESIGN_NOTE.md، GOOD.md) مَرجعيات خارجية.
- `cutover_verify.py` audit tool — تَوصيف سطحي فقط (122 سطر).
- `upload_staging.py` heartbeat thread interaction مع cleanup_orphans = race-mitigation، ليس correctness invariant.
- `secret_store.py` Tier 3 (plaintext fallback) = WARNING-only، حدود الأمان غير مَحسومة.
- `lan_discovery.py` security model = unauthenticated UDP — مَقصود لكن documented gap.

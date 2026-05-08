# 00 — Future Ownership Manifest

> **هذا الملف ليس future design.**
> ليس refactor plan. ليس migration plan. ليس قَراراً بـ microservices أو ORM أو MVVM أو PostgreSQL.
> هَدَفه الوَحيد: **حسم قَواعِد الملكية قَبل بَدء أي `[layer]/future/`** حتى لا نُكَرِّر shared ownership المَوجود في `current/` كأنه تَصميم مَقصود.

---

## 1. الغرض

`current/` كَشَفَ أن:
- 13+ ضَماناً عابِراً للطبقات بدون مالِك واحد مَحسوم.
- بِعض الـ items مَوصوفَة كـ "shared ownership" في طبقة + "NOT owned by me" في طبقة أخرى — مَلكية مَفقودَة.
- أنماط مثل F-008 marker overload + SHOW-SPY + DIAG-HTTPS mirror — تَكشف غياب canonical layer لكل concern.

هذا الملف:
1. يَفصِل بين **الضَمان** (يَملِك) و **الملف** (مَكانه).
2. يَقتَرِح **مالِك مَبدئي** لكل ضَمان عابِر للطبقات.
3. يُحَدِّد **consumers** + **contract** + **ما لا يَجوز نَقله**.
4. يَرفَع gaps إلى ownership decisions صَريحَة.
5. لا يَكتُب future design ولا يَختار technology.

**لا يَبدَأ أي `[layer]/future/` قَبل اعتِماد هذا الملف.**

---

## 2. القواعد الحاكمة

### 2.1 الضَمان يَملِك قَبل الملف
لا نَسأل "من يَملِك `history_db.py`؟". نَسأل "من يَملِك audit storage؟" + "من يَملِك audit semantics؟" + "من يَملِك متى يُكتَب audit؟". قَد تَكون الإجابات في 3 طَبقات مُختَلِفَة لِنَفس الملف.

### 2.2 لكل invariant عابِر للطبقات owner واحد
لا "shared ownership" كنَمَط دائم. shared في `current/` = توصيف، ليس توصِيَة. لو ضَمان يَخدِم 3 طبقات، له مالِك واحد + 3 consumers بـ contract.

### 2.3 الطبقة المالِكَة لا تُنَفِّذ كل شَيء بنَفسها
المالِك يَملِك:
- الـ contract (ماذا يَضمَن).
- الـ enforcement (متى يَنكَسِر).
- الـ documentation (أين يَعيش الـ truth).

لا يَلزَم أن يَملِك:
- كل سَطر كود.
- كل ملف فيزيائياً.
- كل callsite.

### 2.4 الطبقات الأخرى تَستَهلِك عبر contract
consumer يَستَهلِك ضَمان عبر API/interface مُعلَن، لا عبر import غامِض من utils/. الـ contract = invariant + observability + failure mode.

### 2.5 current/ يَصِف الواقع ولا يَفرِض future/
كل tnفيذ في `current/` = شَكل واحد محتَمَل. الـ behaviors تَنتَقِل، الـ implementations مَفتوحَة.

### 2.6 التَنفيذ الحالي قابِل للاستِبدال إذا بَقِيَ الضَمان أو بَديل مُكافِئ
لو future يُغَيِّر msvcrt.locking إلى cross-platform filelock، الـ behavior نَفسه (single-instance enforcement). لو future يُغَيِّر sentry-sdk إلى بَديل، الـ behavior نَفسه (PII scrub + opt-in + per-install salt).

### 2.7 Shared ownership الحالي يَجِب تَفكيكه أو تَحويله إلى contract
كل entry في §4 = حسم لـ shared case في `current/`. **لا entry يَبقى "shared" بَدون formulation كـ owner + consumers + contract**.

### 2.8 أي ownership غير-مَحسوم يَبقى مُعَلَّماً بوضوح
لا نَكذِب على أنفُسنا — لو الـ decision غير-جاهِزَة، يُكتَب صَراحَة "**يحتاج تأكيد عند كتابة future/**". لا تَخفي ambiguity.

### 2.9 هذا الملف هو المَرجِع الأَعلى لقَواعِد ownership

> **هذا الملف هو المَرجِع الأَعلى لقَواعِد ownership. إذا غابَت صياغَة Single-Owner Rule أو كانَت أَضعَف في أَيّ `current/` layer، تُطَبَّق قاعِدَة هذا الملف. لا نَحتاج تَعديل `current/` الآن لمُجَرَّد تَوحيد الصياغَة.**

تَطبيقياً:
- لو طبقة `current/` لا تَحوي blockquote صَريحاً للـ Single-Owner Rule (مَوجود في 05 + 06 + 08، غير-مَوجود نَصِّياً في 01 + 02 + 03 + 04)، الـ rule في §2.2 + §2.7 من هذا الملف يَعلو.
- لو طبقة `current/` تَوصِف shared ownership كـ "حالة قائمة"، هذا الملف يُؤَكِّد أنها **حالة current**، **ليست design pattern مَطلوب نَقله**.
- لا يُفتَح أَيّ تَقرير `current/` لإِعادَة-كِتابَة Single-Owner Rule نَصاً.

---

## 3. نموذج الملكية المُقتَرَح

> **هذا نَموذج مَبدئي لِتَنظيم الـ ownership categories. ليس قَراراً بـ folders أو services نِهائية.**

### 3.1 Vertical Owners (الطبقات الفِعلية في `current/`)

1. **UI** — user-facing rendering + input capture.
2. **Database** — storage + retrieval + transaction integrity.
3. **Business Logic** — calculations + classification + business rules.
4. **Communication** — client-server transport + sync.
5. **Services & Jobs** — composite operations (notifications، scheduling، import/export، file management).
6. **Configuration & Identity** — settings + secrets + role determination.
7. **Lifecycle** — boot/shutdown/process orchestration.
8. **Logging & Diagnostics** — structured logging + error reporting + diagnostic surface.

### 3.2 Horizontal / Shared Foundation Owners

> **هذه ليست بالضَرورَة طبقات تَنفيذية أو مُجَلَّدات قائمة. هي ownership categories لحَسم ضَمانات مُشْتَرَكَة بدون فَرض pattern.**

| Category | الضَمانات |
|----------|-----------|
| **Shared Foundation / Contracts** | typed events، StrEnum keys، DEFAULTS، schema constants، interface definitions cross-layer |
| **Eventing** | pub/sub mechanism، main-thread marshalling، event lifecycle، subscriber registry |
| **File Safety** | path containment، sanitization، traversal/ADS/control chars protection، reserved-names rejection |
| **Reliability primitives** | circuit_breaker state machine، retry primitives، timeout primitives |
| **Security primitives** | token at-rest encryption، TLS pinning، scrub/redaction primitives |
| **Operations / DR** | backup verification، DR drill، recovery procedures، operational scheduling |

**كَون category "horizontal" لا يَعني أنها خِدمَة مُسْتَقِلَّة في future**. قَد تَكون:
- مُجَلَّد standalone.
- module داخل طبقة قائمة.
- contract مُجَرَّد دون code-owner واحد.
- mix.

الشَكل التَنفيذي يُحسَم في كل `[layer]/future/` بَعد هذا الملف.

---

## 4. Ownership Decisions المُقتَرَحَة

> **كل decision = "المالِك المقترح مَبدئياً" + "يحتاج تأكيد عند كتابة future/" + "هذا قَرار ownership، وليس تَصميم implementation".**

> **قاعِدَة "split" الإلزامية**: أَيّ split مَذكور في هذا الملف هو **split مَلكية ومَسؤولية**، وليس بالضَرورَة split ملفات أو خِدمات أو مُجَلَّدات. الشَكل التَنفيذي (هل يَنفصِل الملف، هل تُنشَأ services، هل يُجَزَّأ المُجَلَّد) يُحسَم لاحِقاً داخل `future/` لكل طبقة. <br>**مثال**: "history_db audit = split بين Database storage + Logging forensics" لا يَعني أن `history_db.py` يُقَسَّم إلى ملفَّين. يَعني أن **مَن يَملِك الـ contract** للـ storage مُختَلِف عن **مَن يَملِك الـ contract** للـ forensics/observability — حتى لو الـ code يَعيش في ملف واحد.

### 4.1 history_db audit / AUDIT_LOG_FAILURE

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 02_database (storage)، 04_communication (rpc_app dispatch)، 05_services_and_jobs (history cleanup)، 08_logging_and_diagnostics (alert mechanism) |
| المشكلة الحالية | history_db يَخزِّن audit rows + يُصدِر AUDIT_LOG_FAILURE event + يُدير cleanup_skip_threshold escalation. ownership semantics مُلتَبِسَة بين Database storage و Logging observability |
| الضَمان المَطلوب | ① audit rows persist atomically with business operation. ② audit forensics survive hard delete (case_id_snapshot). ③ AUDIT_LOG_FAILURE event published when N consecutive failures observed. ④ cleanup skip streak surfaces DB_HEALTH_DEGRADED |
| ما لا يَجوز نَسخه | "shared ownership" بدون split. event publisher chain غامِض. atomic latch BUG-06/F-15 لا يُستَنسَخ كآلية، بل كضَمان "no duplicate alerts" |
| Owner المُقتَرَح مَبدئياً | **Split**: <br>• **Database** يَملِك audit row storage + transactional inclusion + tombstone-survival. <br>• **Logging & Diagnostics** يَملِك audit/forensics semantics + observability/failure alert contract. <br>• **Business Logic / Services / Communication** يَطلبون كِتابَة audit حَسب العَمَلية، عبر contract |
| Consumers | Database (writers via conn pass-through)، Logging (subscribes to AUDIT_LOG_FAILURE)، UI (tray balloon)، Communication (RPC dispatch routes through history_db.log) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 1 + Batch 11 (2026-05-06)** — Cross-Cutting Architecture §6.1 declares canonical event `audit_log.failure` (Batch 1 RCG-001 / F-006 reconciliation); Logging Architecture §7.6 + Blueprint §17 implement subscriber + alert taxonomy (Batch 11 — RCG-004 Logging Audit Event Consolidation, all 16 sites canonical); Database §1.5 + §1.6 implement storage + transactional inclusion + `case_id_snapshot` survival. Three-way split (Database storage + Logging semantics/observability + per-layer caller via contract) is implemented. Per Batch 15 Conservative Sweep. |

**الأَسئلَة الجَوهَرية**:
- من يَملِك تَخزين الـ rows؟ → **Database**.
- من يَملِك معنى audit/forensics + observability؟ → **Logging & Diagnostics**.
- من يَملِك متى يُكتَب audit؟ → **الطبقة التي تُنَفِّذ العَمَلية، عبر contract**.

---

### 4.2 circuit_breaker

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 04_communication (§1.11 + tab 05_scheduler_circuit_breaker)، 05_services_and_jobs (§1.4 "Reliability primitive، NOT owned") |
| المشكلة الحالية | اثنان من الطبقات يَتَّفِقان "primitive، ليس عِندي". لا layer تَدَّعي ownership |
| الضَمان المَطلوب | ① 3-state machine صَحيح (CLOSED ↔ OPEN ↔ HALF_OPEN). ② threshold + cooldown configurable. ③ dual-clock (wall + monotonic) لـ NTP backward step protection. ④ callbacks خارج lock. ⑤ atomic snapshot_and_try_reset (H-3) |
| ما لا يَجوز نَسخه | أن يَبقى "primitive في utils/ بدون layer-owner". أن يَكون مَدفوناً داخل scheduler أو rpc_app كأنه implementation detail |
| Owner المُقتَرَح مَبدئياً | **Reliability primitives (Horizontal)** |
| Consumers | Services & Jobs (scheduler wraps logic.run_check_cycle)، Communication (api_client retry decisions في future) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 1 (2026-05-05)** — Cross-Cutting Reliability primitive owns CircuitBreaker contract + 3-state machine + dual-clock + atomic snapshot per Architecture §11 + §14.3 + Blueprint §17.3. Named breaker registry (`cycle.notification`, `comm.rpc_default`, `comm.changes_poll`, `comm.upload_staging`, `secret_store.fetch`) canonical. Services + Communication consume via injection. Decision: **cross-cutting primitive داخل Shared Foundation** (NOT separate Reliability layer folder). Per Batch 15 Conservative Sweep. |

---

### 4.3 scheduler heartbeat / change_log heartbeat (R5-4)

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 04_communication (§1.12 + scheduler section)، 05_services_and_jobs (§0 shared ownership) |
| المشكلة الحالية | scheduler.py يَستَدعي `rpc_app.record_change('heartbeat', ...)` مُباشَرَة (boundary violation موَثَّق) |
| الضَمان المَطلوب | clients لا تَبقى في timeout limbo أثناء idle server. heartbeat كل 5 دَقائق يَضمَن change_log polling progresses |
| ما لا يَجوز نَسخه | scheduler يَستَدعي rpc_app مُباشَرَة كحَل دائم. coupling بين Service timing و Communication transport |
| Owner المُقتَرَح مَبدئياً | **Split**: <br>• **Services & Jobs** يَملِك توقيت الـ job (scheduling cadence). <br>• **Communication** يَملِك change_log protocol + record_change emission. <br>• **Logging & Diagnostics** قَد يَستَهلِك heartbeat كإِشارَة observability |
| Consumers | client polling loop (Communication client side)، monitoring (Logging) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 8 (2026-05-06)** — heartbeat split via event subscription canonical: scheduler publishes `heartbeat.triggered` event (Cross-Cutting §6.6 operational/observability registry); Communication's `audit_writer` adapter subscribes + writes change_log row (replaces direct `rpc_app.record_change`); Logging may consume as observability signal. Decision: **event-driven boundary** (NOT direct call). Per Services Blueprint §10.x + Communication Blueprint line 2237. Per Batch 15 Conservative Sweep. |

---

### 4.4 secret_store

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 04_communication (§1.7 3-Tier)، 06_configuration_and_identity (§1.2 + Boundary 3.1 — shared) |
| المشكلة الحالية | كِلا الطبقتَين تَوصِفان كـ shared. لا واحدَة تَدَّعي ownership نِهائية |
| الضَمان المَطلوب | ① 3-tier encryption (DPAPI / Fernet / plaintext+WARNING). ② self-describing prefixes. ③ entropy lock invariant (F-004 — DO NOT loosen). ④ per-install entropy (F-27 — 32-byte). ⑤ no silent plaintext downgrade |
| ما لا يَجوز نَسخه | shared ownership الغامِض. اعتِبار secret_store جزء من utils/ بدون security-aware boundary |
| Owner المُقتَرَح مَبدئياً | **Configuration & Identity** (مع احتِمال standalone Security primitives layer في future) |
| Consumers | Communication (token verification في rpc_app + api_client)، Configuration (app_config encrypts/decrypts token)، Lifecycle (boot reads/writes token) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 7 (2026-05-05)** — secret_store owned by **Configuration & Identity** via `SecretProvider` contract per Configuration Architecture §6 + Blueprint §6 (SecretProvider). Communication consumes via injection (token verification). 3-tier encryption (DPAPI / Fernet / plaintext+WARNING) preserved with **Plaintext PROHIBITED for required secrets** (Configuration Blueprint §3.6 + §7.6). F-004 entropy lock + F-27 per-install entropy + SS-01 LOCAL_MACHINE scope all preserved. Decision: **Configuration-owned (NOT standalone Security category)**; SecretProvider Protocol consumed by other layers via DI. Per Batch 15 Conservative Sweep. |

**السَبَب**: token at-rest = identity material. الـ Communication يَستَهلِكه ولا يَملِك semantics لِلـ encryption.

---

### 4.5 settings_db

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 02_database (core repository)، 06_configuration_and_identity (touched-by — schema/defaults) |
| المشكلة الحالية | ME-3 manual sync بين `setting_keys.py` (Identity defines) و `settings_db.py` (Database stores). drift غير-مَحمي |
| الضَمان المَطلوب | ① single source للـ key namespace + DEFAULTS. ② generation counter للـ stale-read detection. ③ post-write hook (HI-2) primary path. ④ no drift between StrEnum + DB CHECK |
| ما لا يَجوز نَسخه | ME-3 manual sync كمَسؤولية ضِمنية بدون اختبار/contract. dual ownership بدون split واضح |
| Owner المُقتَرَح مَبدئياً | **Split**: <br>• **Configuration & Identity** يَملِك schema/defaults/meaning of settings (key namespace + DEFAULTS + range constraints). <br>• **Database** يَملِك storage adapter + generation counter + cache invalidation |
| Consumers | Business Logic (thresholds)، Services & Jobs (auto-backup، cleanup retention)، UI (settings dialog)، Communication (per-token rate limits) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 6.5 + Batch 7 (2026-05-05)** — Split implemented: Configuration & Identity owns `SettingsDefinitionRegistry` (key namespace + DEFAULTS + ranges + ownership='local'/'shared'/'secret') per Configuration Architecture §6 entry 3 + Blueprint §5.10. Database owns `SettingsStorageRepository` storage adapter per Database Architecture §7.4 + Blueprint §10. ME-3 manual sync eliminated — Registry = single source of truth, Storage validates against Registry on write. Generation counter + post-commit hook (`register_post_commit_hook`) preserved (Batch 2 / F-012). Per Batch 15 Conservative Sweep. |

---

### 4.6 path_safety

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 06_configuration_and_identity (§1.9 cross-cutting touched-by)، 05_services_and_jobs (consumer)، 02_database (نَفس الـ utility) |
| المشكلة الحالية | يَعيش في `utils/` لكن يَخدِم Services + UI + Configuration. لا layer تَدَّعي ownership نِهائية |
| الضَمان المَطلوب | ① filename sanitization (PATH-01). ② path containment (M6). ③ reserved names rejection. ④ traversal/ADS/control chars protection |
| ما لا يَجوز نَسخه | اعتِباره Configuration-owned فقط لأنه في utils/ |
| Owner المُحَدَّد (نِهائي) | **Shared Foundation / File Safety (Horizontal)** — owns: ① path containment، ② filename sanitization، ③ traversal protection، ④ ADS / control-character rejection، ⑤ reserved-name rejection. هذا قَرار **ownership category**، ليس قَرار implementation package. الـ primitives قَد تَعيش في module أَو folder أَو cross-cutting library — الشَكل التَنفيذي مَفتوح. |
| Consumers | Services & Jobs (file_manager، upload_staging، import pipeline)، Configuration & Identity (paths في app_config validation)، Database (path validation عند ingestion إن لَزِم) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 16 (2026-05-06) — Final Manifest Ownership Closure**. Status promoted from "Implicit (Batch 15 Conservative Sweep — NOT confirmed)" إلى **Confirmed Governance**. الـ ownership category = horizontal primitive بِنَفس مستوى §4.2 circuit_breaker (Reliability) + §4.11 event_bus (Eventing). Independent review §6.1 (review_report.md) أَوصى بالـ explicit batch confirmation — Batch 16 يَنفِّذ هذه التَوصِيَة. كل consumers يَستَهلِكون primitives عبر contract، لا عبر import غامِض من utils/. Per Manifest §3.2 horizontal foundation rule + Configuration Architecture §6 + Services Blueprint §12. |

---

### 4.7 messages

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 06_configuration_and_identity (touched-by — Arabic strings)، 01_ui (consumer للـ user-facing errors) |
| المشكلة الحالية | يَعيش في utils/ لكن يَخدِم UI + error reporting. ليس Configuration-specific |
| الضَمان المَطلوب | ① user-facing Arabic messages catalog. ② error translation (ConfigError + RPCError + AuthenticationError → Arabic). ③ no business logic — pure mapping |
| ما لا يَجوز نَسخه | اعتِباره Configuration-owned. خَلط catalog مع config schema |
| Owner المُحَدَّد (نِهائي) | **UI / i18n** — UI owns display-message catalog + error-code → user-facing Arabic message mapping. **NO standalone i18n service is created** in the future architecture; the i18n catalog stays UI-owned with horizontal aspects (Configuration / Communication / Services raise typed errors with `error.code`; UI maps to Arabic display string via the catalog). |
| Consumers | UI (display errors)، Configuration (raises typed error with `error.code` — UI maps إلى Arabic via catalog)، Communication (typed wire-error envelope — UI maps `error.code` to Arabic)، Services (typed errors propagate via Application Service contracts — UI maps) |
| نِهائي؟ | **مُؤَكَّد** (Batch 4 — RCG-002 / F-010 reconciliation, 2026-05-05). The split is: **UI owns display-message catalog**; **Configuration / Communication / Services own typed error codes** (raise with `error.code`, never with raw Arabic text); **theme-token consolidation is structural-only** (single source of truth for token values in UI-owned `ui/theme/`) — visual appearance MUST NOT change (per UI Architecture §1.1 + §2.4 visual preservation rule). The previously-open question "UI-owned أم standalone i18n service?" is closed: UI-owned catalog with horizontal aspects. |

---

### 4.8 startup_manager

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 06_configuration_and_identity (§1.8 shared)، 07_lifecycle (consumer للـ boot configuration) |
| المشكلة الحالية | auto-startup = lifecycle decision. لكن preference (هل يُفَعَّل) = configuration. shared explicit |
| الضَمان المَطلوب | ① safe auto-start registration (no admin، quoted paths، MAIN-11). ② frozen-only execution. ③ path mismatch detection (case-insensitive). ④ HKCU scope (no admin) |
| ما لا يَجوز نَسخه | خَلط startup preference مع OS implementation داخل Configuration بدون lifecycle contract |
| Owner المُقتَرَح مَبدئياً | **Split**: <br>• **Lifecycle** يَملِك OS startup integration (Registry write/read). <br>• **Configuration & Identity** يَخزِّن الـ preference. <br>• **UI** يُتيح التَحَكُّم |
| Consumers | Lifecycle (boot reads + applies)، UI (settings toggle)، Configuration (preference persistence) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 9 (2026-05-06)** — Lifecycle Crosswalk §29.5 maps single-instance lock + atexit + boot-orchestration to Phase 0 `SingleInstanceLockComponent`; Lifecycle owns OS Registry HKCU\Run write/read (per Architecture §13 + §26). Configuration owns startup preference storage (per `LocalMachineConfig` Store §6.1 + Architecture §6 entry 11). UI owns toggle in settings dialog (per UI future). MAIN-11 late-wizard restart workaround retired (per Architecture §24.7 + Manifest §6 anti-pattern). Per Batch 15 Conservative Sweep. |

---

### 4.9 upload_staging

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 04_communication (06_upload_staging)، 05_services_and_jobs (12_upload_staging) — كِلاهُما يَوصِف shared explicit |
| المشكلة الحالية | يَخدِم client→server file transfer. كِلا الطبقتَين يَملِكان جزءاً |
| الضَمان المَطلوب | ① atomic staging (quarantine pattern). ② heartbeat-protected lock marker (mitigation، NOT invariant). ③ cleanup_orphans على startup. ④ classified failures (non-English Windows defended). ⑤ probe_share_access preflight |
| ما لا يَجوز نَسخه | اعتِباره Communication-owned فقط. اعتِبار heartbeat invariant بَدَلاً من mitigation. F-011 KNOWN LIMITATION must remain visible |
| Owner المُقتَرَح مَبدئياً | **Services & Jobs / File Transfer Service** |
| Consumers | Communication (api_client._stage_file_specs auto-stage)، UI (excel import explicit staging)، File Safety (consumes path_safety) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 8 (2026-05-06)** — Services owns UploadStagingService composition per Services Architecture §6.13 + Blueprint §12. Atomic staging (quarantine pattern) + heartbeat-protected lock marker (mitigation, NOT invariant per F-011 KNOWN LIMITATION) + cleanup_orphans on startup + classified failures preserved. Communication consumes via Services-exposed port. F-011 KNOWN LIMITATION remains visible (operator-feedback-driven per Audit §F-017 tripwire). Per Batch 15 Conservative Sweep. |

---

### 4.10 notifier

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 05_services_and_jobs (§1.5 dispatch + boundary 3.3 PyQt6 import)، 01_ui (display)، 03_business_logic (decision)، 02_database (mark notified) |
| المشكلة الحالية | notifier يَستورد PyQt6 مُباشَرَة (Service ينشئ UI). 4 ownership concerns مَخلوطَة |
| الضَمان المَطلوب | ① singleton sentinel (single active dialog). ② main-thread QDialog dispatch. ③ per-PC opt-out (R3-6). ④ per-row scope resolution (F-006). ⑤ action logging قَبل close. ⑥ BaseWindow inheritance forbidden tripwire |
| ما لا يَجوز نَسخه | Service ينشئ QDialog مُباشَرَة كحَل دائم. خَلط dispatch + render في طبقة واحدة |
| Owner المُقتَرَح مَبدئياً | **Split** (4 owners): <br>• **Services & Jobs** يَملِك notification dispatch orchestration. <br>• **UI** يَملِك dialog rendering. <br>• **Business Logic** يَملِك decision (هل case يَستَحِق notification — `_should_notify`). <br>• **Database** يَملِك marking notified (cases_db.mark_notified_batch atomicity) |
| Consumers | scheduler (triggers via check cycle)، UI (renders modal)، event_bus (cross-cutting marshalling) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 8 (2026-05-06)** — 4-way split implemented per Services Architecture §6.6 (NotificationCycleService) + §8.11 (EXPIRED 3-concept dedup) + Blueprint §12 (NotificationDispatcher port + UI adapter). Services owns dispatch orchestration; UI owns dialog rendering (per `NotificationDispatcher` port + UI adapter — replaces direct PyQt6 import in notifier per Manifest §6 anti-pattern); BL owns `_should_notify` decision (per BL Blueprint §9.7 + §9.11 — daily-dedup + same-cycle idempotency); Database owns `mark_notified_batch` atomicity (F-011 + SCH-01 idempotent guard preserved). Per Batch 15 Conservative Sweep. |

---

### 4.11 event_bus

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 04_communication (§1.3 main-thread marshalling)، 02_database (publishes DB_HEALTH_DEGRADED + AUDIT_LOG_FAILURE)، 01_ui (subscribes)، 05_services_and_jobs (publishes IMPORT_COMPLETED مُؤَجَّل)، 08_logging (touched-by) |
| المشكلة الحالية | يَعيش في utils/ — كل طبقة تَنشُر/تَستَهلِك. لا canonical owner |
| الضَمان المَطلوب | ① pub/sub واضح. ② event names typed (StrEnum Events). ③ no silent swallowed critical events. ④ main-thread marshalling عند الحاجة (F-01 audit-fix _MainThreadMarshaller). ⑤ strong-ref handlers (F-004) ⑥ destroyed-widget guard |
| ما لا يَجوز نَسخه | event_bus كـ utils غامِض بدون ownership ولا contracts. كل طبقة تَنشُر بدون formal event registry |
| Owner المُقتَرَح مَبدئياً | **Shared Foundation / Eventing (Horizontal)** + **UI adapter** يَملِك main-thread marshalling إن وُجِد |
| Consumers | Database publishes، Services & Jobs publishes، Communication publishes (change_log)، UI subscribes |
| نِهائي؟ | **مُؤَكَّد بـ Batch 1 (2026-05-05)** — Cross-Cutting Eventing primitive owns pub/sub mechanism per Architecture §5 + §6.1 (33-event closed-list registry) + §6.6 (operational/observability namespace amendment) + Blueprint §6 + §7.4. F-01 main-thread marshaller + F-11 identity-based cleanup + F-003 set_root invariant + F-004 + EVT-02 lifetime warnings + WeakRef cleanup + destroyed-widget guard all preserved. UI adapter owns Qt-specific MainThreadDispatcher concrete (per §22.11 amendment). Decision: **cross-cutting primitive** (NOT standalone module). Per Batch 15 Conservative Sweep. |

---

### 4.12 app_state ContextVars

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 06_configuration_and_identity (§1.3 ContextVars + scope + import slot + pause counter) |
| المشكلة الحالية | ملف واحد يَجمَع 4 concerns مُختَلِفَة: scope (RPC isolation)، import slot (Services lifecycle)، pause counter (UI notification suppression)، active scope (UI singleton) |
| الضَمان المَطلوب | ① RPC isolation عبر ContextVar (R7-1). ② no scope leakage بين requests. ③ single import slot enforcement. ④ pause counter correctness (counter-based، not boolean). ⑤ F-12 ContextVar replaces freeze/unfreeze |
| ما لا يَجوز نَسخه | app_state كملف يَجمَع identity + UI pause + import lifecycle بدون فَصل ownership |
| Owner المُقتَرَح مَبدئياً | **Split** حَسب الوَظيفَة: <br>• **scope / current_user / current_ip**: Configuration & Identity. <br>• **import slot / cancellation**: Services & Jobs. <br>• **pause notifications**: UI / Notification ownership. <br>• **per-request ContextVar usage**: Communication يَكتُب، Database يَقرَأ عبر contract |
| Consumers | Communication (writes user/ip/scope in middleware)، Database (reads in history_db enrichment)، UI (reads pause counter)، Services (reads import slot) |
| نِهائي؟ | **مُؤَكَّد بـ Batches 7 + 8 + 10 + 12 (2026-05-05 → 2026-05-06)** — Per-concern split implemented across 4 batches: <br>• **Configuration** owns canonical `IdentityContext(actor, actor_kind, scope, ip, request_id, correlation_id, source)` + `AuditContext.from_identity(...)` per Architecture §6.4 + §7.4 (Batch 7). Field renaming `user` → `actor` enforced. <br>• **Services** owns import slot + WorkerPool + CancelToken (Batch 8 + Batch 12 audit_ctx migration completion). <br>• **UI** owns pause notifications counter via Notification ownership. <br>• **Communication** writes ContextVars at request boundary + constructs explicit `IdentityContext` (Batch 10 — 8 sites canonical migration). <br>• **Database** consumes explicit `AuditContext` parameter (NOT ContextVars) per §12.1.8 + Blueprint §6.5 (Batch 2 / F-013). <br>ContextVar reads in deeper layers FORBIDDEN per Configuration §6.4.4. Per Batch 15 Conservative Sweep. |

---

### 4.13 diagnostic / metrics / health endpoints

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 04_communication (rpc_app endpoints)، 08_logging_and_diagnostics (§3 V-LCH-01 + V-LCH-02 + V-LCH-03 boundary violations) |
| المشكلة الحالية | `_build_diagnostic_payload` + `_build_metrics_text` + `/health` كُلّها في rpc_app.py (Communication file) — observability concerns مَخلوطَة مع transport |
| الضَمان المَطلوب | ① auth-gated observability (F-010). ② health visibility (status + uptime + version). ③ init_error visibility (R6-13 — propagated to /rpc as 503). ④ safe diagnostic payload (no business data، path redaction). ⑤ metrics snapshot consistency (SRV-04 lock-pair). ⑥ atomic init_error read (F-044) |
| ما لا يَجوز نَسخه | `_build_diagnostic_payload` + metrics builder داخل rpc_app كملكية مَخلوطَة بدون boundary |
| Owner المُقتَرَح مَبدئياً | **Split**: <br>• **Communication** يَملِك HTTP route + auth + transport mechanics. <br>• **Logging & Diagnostics** يَملِك payload schema + metrics semantics + redaction policy. <br>• **Lifecycle** قَد يَملِك readiness/liveness during boot/shutdown فقط (init_error state setter من launcher) |
| Consumers | external scrapers (Prometheus etc.)، client-mode boot probes، UI settings diagnostic dialog (in-process via fetch facade) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 3 + Batch 11 (2026-05-05 → 2026-05-06)** — 3-way split implemented: <br>• **Communication** owns HTTP route + auth + transport mechanics + `ReadinessGateMiddleware` (Batch 3 / F-011 / RCG-003) per Architecture §23.6 + §23.11 + Blueprint §24a. Three canonical wire codes (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`) replace bare "NOT_READY". 4-class route classification (PUBLIC_HEALTH / DIAGNOSTIC_CONDITIONAL / PROTECTED_BUSINESS / LEGACY_COMPATIBILITY). <br>• **Logging & Diagnostics** owns payload schema + metrics semantics + redaction policy + audit alert event canonical `audit_log.failure` (Batch 11 / RCG-004 — 16 sites canonical). <br>• **Lifecycle** owns readiness/liveness state via `LifecycleHandle.readiness` + `ReadinessGate` Protocol + init_error reason isolation (R6-13 preserved). <br>Decision: **same RPC port** (no separate observability port for first impl); auth-gated `/health` (PUBLIC_HEALTH bypass) + `/ready` + `/metrics` + `/diagnostic`. Per Batch 15 Conservative Sweep. |

---

### 4.14 dr_drill

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 08_logging_and_diagnostics (§0.1 + §0.3 — bumped from "Logging-owned" to "ownership unresolved" بَعد user feedback) |
| المشكلة الحالية | Disaster Recovery script يَستَخدِم `logging.basicConfig` (يَتَجاوَز utils.logger). ownership غير-مَحسومَة |
| الضَمان المَطلوب | ① backup restore smoke tests (5 tests baseline). ② read-only on real backup (scratch copy). ③ WAL/SHM siblings handling. ④ WAL checkpoint TRUNCATE. ⑤ non-zero exit on failure. ⑥ scheduler integration (Task Scheduler) |
| ما لا يَجوز نَسخه | اعتِباره Logging-owned بالكامل. اعتِبار logging.basicConfig bypass كحَل دائم |
| Owner المُحَدَّد (نِهائي) | **Services & Jobs / MaintenanceService** — owns: ① DR drill orchestration، ② scheduling integration، ③ execution workflow، ④ result classification. **Multi-layer split**: <br>• **Database** owns backup / restore / WAL-checkpoint verification primitives (consumed by MaintenanceService). <br>• **Logging & Diagnostics** owns reporting + diagnostics + observability output (per Logging Architecture §24.1 — verification/reporting flavor only، NOT execution). <br>• **Lifecycle** owns wiring / start / stop of scheduled maintenance jobs (Task Scheduler entry registration). <br>• **Configuration & Identity** owns DR drill settings + schedule (intervals، paths، retention). <br>• **Operators** may run manually أَو via scheduler؛ Operations is **NOT** the code owner. <br>**Standalone Task Scheduler entry-point script** (current `scripts/dr_drill.py`) MAY invoke MaintenanceService directly. هذا **process boundary** legitimate — يَحفَظ current operational mode (separate process، Task Scheduler integration، logging.basicConfig في الـ standalone script لأنه boundary process مُسْتَقِل). ليس regression ولا boundary violation. |
| Consumers | Windows Task Scheduler (via thin entry-point script)، operators (manual invocation)، CI (post-merge verification) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 16 (2026-05-06) — Final Manifest Ownership Closure**. Status promoted from "Open (post-Batch 15 Conservative Sweep)" إلى **Confirmed Governance**. الـ 3 candidates (Operations / DR Horizontal، Lifecycle subtree، MaintenanceService) جَرى تَقييمها: <br>• **ضِد Operations / DR**: يَخلُق category جَديدَة قبل الحاجَة الفِعلية. يُخالِف "no new layer without architectural reason" (IDEA.md). <br>• **ضِد Lifecycle**: Lifecycle = boot/shutdown core. DR drill = recurring smoke test، ليس lifecycle event. الـ scheduling integration كافٍ كـ Lifecycle wiring concern، لكن execution body = MaintenanceService. <br>• **مع MaintenanceService**: يَتَطابق مع pattern existing maintenance jobs (auto_backup، history_cleanup، purge_deletions، disk_usage_check) في Services & Jobs. لا category جَديدَة. cross-layer split مُحَدَّد بِوُضوح. <br>Independent review §6.3 (review_report.md) أَوصى تَوصِيَة tentative بـ MaintenanceService — Batch 16 يُؤَكِّد هذه التَوصِيَة بَعد analysis. Logging Architecture §24.1 explicit "DR drill NOT stolen by Logging" preserved. Lifecycle Architecture §31.8 + Blueprint §32.8 open status closed. |

---

### 4.15 DIAG-HTTPS

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 08_logging_and_diagnostics (§3 V-DUP-04 — mirror)، 04_communication (api_client._install_http_connection_tracer)، 07_lifecycle (main.py:2403-2430 process-wide install) |
| المشكلة الحالية | نَسختان في 2 ملف مُختَلِف مع 2 sentinels مُختَلِفَة (`_GLOBAL_HTTP_TRACE` + `_DIAG_HTTPS_TRACE_INSTALLED`) — كلاهُما يَعمَلان معاً |
| الضَمان المَطلوب | detect rogue non-loopback HTTP caller أثناء production. log ERROR مع stack trace |
| ما لا يَجوز نَسخه | نَسختان mirrored في main.py + api_client.py كحَل دائم. لا cleanup tracking |
| Owner المُقتَرَح مَبدئياً | **Logging & Diagnostics** (temporary diagnostic). installation hooks may live في Lifecycle / Communication adapters لكن semantics + cleanup condition = Logging |
| Consumers | operators تَتَتَبَّع rogue calls. لا runtime consumers |
| نِهائي؟ | **مُؤَكَّد بـ Batch 14 (2026-05-06)** — **Logging & Diagnostics** owns tracer semantics + cleanup condition + automated CI removal-gate per Logging Architecture §24.10 + Blueprint §24.10 + §28.11. **Lifecycle** + **Communication** adapters install hooks (process-wide + ApiClient client-side); Logging owns single `HttpsTraceContract` Protocol consumed by both. Removal condition + automated CI gate `diag_https_removal_gate` declared (3 rules: WARNING + ERROR-build-fails + quarterly review). Retirement marker pattern `DIAG-HTTPS-RETIRED-<date>` reserved. Tracker location moved to §24.10 (NOT §33 generic open-questions). "Must have removal condition" requirement satisfied via automated enforcement. Per Batch 15 Conservative Sweep. |

---

### 4.16 tray lifecycle

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 01_ui (20_tray.md — UI surface)، 07_lifecycle (08_tray_lifecycle.md — touched-by) |
| المشكلة الحالية | tray = UI surface، لكن lifecycle integration (cleanup ordering، shutdown) coordinated بـ Lifecycle. scheduler يَستَدعي `tray.show_balloon` مُباشَرَة (boundary violation موَثَّق) |
| الضَمان المَطلوب | ① safe tray cleanup (TRY-01 7-step). ② typed callbacks (HI-6 TypedDict). ③ no UI calls from scheduler. ④ DB_HEALTH balloon throttle (F-07 R3 1/300s). ⑤ thread-safe icon swap (F-16) |
| ما لا يَجوز نَسخه | scheduler → `tray.show_balloon` direct call. tray ownership منخَفِض الإِعلان |
| Owner المُحَدَّد (نِهائي) | **UI** owns tray visual surface + tray UI events + tray cleanup mechanics (TRY-01 7-step) + balloon throttle + thread-safe icon swap. **Lifecycle** owns shutdown-request contract + tray-coordinated teardown ordering. **Services & Jobs** publishes typed status events via Eventing primitive — never calls tray directly (Manifest §6 anti-pattern + Cross-Cutting Eventing §10). |
| Consumers | UI subscribes to its own tray events for visual refresh، Lifecycle coordinates teardown via shutdown-request contract، Eventing primitive mediates Service-side status events |
| نِهائي؟ | **مُؤَكَّد** (Batch 4 — RCG-002 / F-010 reconciliation, 2026-05-05). The ownership split is closed: UI owns visual surface; Lifecycle owns shutdown contract; Services publishes events only. The physical file move (`modules/tray.py` → `ui/tray.py`) is **approved** as part of the UI layer's "location reflects responsibility" discipline — see UI Architecture §22.4 + Blueprint §3 + §28 migration sequencing. The visual appearance of the tray (icon, balloon style, system-tray context menu) is preserved exactly per UI Architecture §1.1 + §2.4 visual preservation rule. |

---

### 4.17 import pipeline

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 05_services_and_jobs (Stage 1/2/3 + invariants)، 02_database (transaction)، 03_business_logic (validation rules)، 06_configuration_and_identity (settings consumed)، 01_ui (wizard) |
| المشكلة الحالية | import_writer يَكتُب SQL مُباشَرَة (Engine bypass). 5 ownership concerns مَخلوطَة في 3-stage pipeline |
| الضَمان المَطلوب | ① 3-stage pipeline (read → validate → write). ② atomic import (single BEGIN IMMEDIATE / CR-01). ③ pre-import safety net (F-38 backup mandatory). ④ generation guard (F-017 atomic mapping snapshot). ⑤ fixable item handling (multi-correction). ⑥ xlsx-bomb defense (CLI-10). ⑦ formula scrubbing (F-37). ⑧ user-confirmed suspicious data (F-039) |
| ما لا يَجوز نَسخه | import_writer bypasses repositories/Engine direct as default future pattern بدون قَرار صَريح |
| Owner المُقتَرَح مَبدئياً | **Split** (5 owners): <br>• **Services & Jobs / Import Service** يَملِك orchestration. <br>• **Business Logic** يَملِك validation/domain rules (duplicate semantics، deadline normalization). <br>• **Database** يَملِك transaction/storage contracts. <br>• **Configuration & Identity** يَملِك settings used by import. <br>• **UI** يَملِك wizard/display |
| Consumers | UI (wizard)، Database (writes commit)، Logging (audit trail)، event_bus (IMPORT_COMPLETED) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 6 + Batch 8 + Batch 12 (2026-05-05 → 2026-05-06)** — 5-way split implemented across 3 batches: <br>• **Services / ImportApplicationService** owns orchestration per Services Architecture §6.5 + Blueprint §5.4 (Batch 8) + Batch 12 audit_ctx migration completion. Canonical `audit_ctx = AuditContext.from_identity(context, operation='import.commit')` + `txn.write_audit(audit_ctx=audit_ctx, ...)` pattern enforced. <br>• **Business Logic** owns 13 date format groups + DatePolicy + Excel base 1899-12-30 + DeadLetterDisposition (Batch 6 / RCG-005). `DatePolicy.input_prefixes` field added (Batch 6 / F-018). <br>• **Database** owns transaction (single BEGIN IMMEDIATE per CR-01) + JSONB dynamic fields (Batch 6.5). <br>• **Configuration** owns `date.input_prefixes` SettingDefinition (Batch 7) + import-related settings. <br>• **UI** owns wizard/display per UI Architecture. <br>F-39 1970 false-positive preserved (audit cross-reference §F-027 — UX policy decision pending). Per Batch 15 Conservative Sweep. |

---

### 4.18 file_manager

| المُحَلِّل | القَرار |
|------------|---------|
| ظَهَر في | 05_services_and_jobs (file service)، 02_database (CAS-01 compensating delete) |
| المشكلة الحالية | per-case folders + atomic file ops + SMB retry. boundary مع file_safety primitives |
| الضَمان المَطلوب | ① per-case folders. ② atomic copy. ③ SMB retry policy. ④ cleanup orphan folders (post-purge reconciliation). ⑤ file count/size limits enforcement. ⑥ compensating delete on case_service failure (CAS-01) |
| ما لا يَجوز نَسخه | file paths logic مُوَزَّع بدون service boundary. Database لا يَملِك file system operations |
| Owner المُحَدَّد (نِهائي) | **Services & Jobs / File Service** — owns orchestration: ① per-case folders، ② atomic copy orchestration، ③ SMB retry policy (consumes Reliability primitive — Manifest §4.2)، ④ orphan cleanup، ⑤ compensating delete on case_service failure (CAS-01)، ⑥ file count / size limits enforcement. **Consumes** **Shared Foundation / File Safety** (Manifest §4.6) للـ path-safety primitives (containment، sanitization، traversal protection، reserved-name rejection). الـ split الواضح: <br>• **File Safety** يُجاوِب: «هل المسار آمن؟» <br>• **File Service** يُجاوِب: «متى وكيف نَنقل / نَنسَخ / نُنَظِّف الملفات؟» |
| Consumers | case_service (creates per-case folders)، scheduler (purge_deletions reconciliation)، UI (attachment display)، import pipeline (logo / attachment ingestion) |
| نِهائي؟ | **مُؤَكَّد بـ Batch 16 (2026-05-06) — Final Manifest Ownership Closure**. Status promoted from "Implicit (Batch 15 Conservative Sweep — NOT confirmed)" إلى **Confirmed Governance**. الـ split بين File Service (orchestration) و File Safety (primitives) يَتَطابق مع pattern §4.9 upload_staging (Services-owned consuming Reliability). CAS-01 compensating delete + atomic copy + SMB retry (via Reliability primitive) + file count/size limits + orphan cleanup كلها behavioral guarantees مَحفوظَة في Services Blueprint §12. Independent review §6.2 (review_report.md) أَوصى بالـ explicit batch confirmation — Batch 16 يُنَفِّذ. **F-014 + F-028 + Issue 016 + FM-01 + FM-02 + BUG-07 + CLI-12** historical fixes preserved as guarantees. |

---

## 5. Cross-layer Invariants

> **هذه ضَمانات سُلوكية لا قابلة للتَفاوض. التَنفيذ الحالي = شَكل واحد محتَمَل، ليس مُلْزِماً.**

| invariant | الضَمان السلوكي | Owner المُقتَرَح | Consumers | التَنفيذ الحالي (غير مُلْزِم) | ملاحظات |
|-----------|-----------------|-------------------|-----------|--------------------------------|---------|
| **atomic import** | لا partial write. all-or-nothing | Services & Jobs (import) + Database (transaction) | UI، Logging | single BEGIN IMMEDIATE في import_writer (CR-01) | shared invariant بـ contract صَريح |
| **pre-import safety net** | backup قَبل أي write | Services & Jobs (Import) | Configuration (paths) | mkdir + DB backup قَبل import (F-38) | mandatory invariant |
| **soft delete + 30-day Undo** | tombstone بَدَلاً من DELETE | Database core | UI، Business Logic | `deleted_at IS NOT NULL` + retention purge | foundational |
| **tombstone-aware reads/writes/search** | tombstones invisible في user-facing | Database core | كل readers | partial unique index + AU trigger conditional + query injection | لا exception |
| **audit survives hard delete** | audit row قابِل للاستِرجاع post-purge | Database core | Logging (forensics consumer) | `case_id_snapshot` denormalised | legal compliance |
| **metadata generation guard** | mapping + generation captured atomically | Database (column_meta_db) + Services (import_writer) | Import pipeline | F-017 snapshot atomicity | cross-layer contract |
| **active/current scope isolation** | UI singleton vs RPC ContextVar distinct | Configuration & Identity (app_state) | Communication writes، Database reads | R7-1 ContextVar + active_scope | RPC isolation invariant |
| **write/lock ordering** | canonical chain، no inverse | Database core (definitive)، cross-cutting (write_lock) | جَميع writers | `write_lock → cycle_lock → cache_lock → failure_lock → app_state._lock → database._lock` | F-001 / F-6 |
| **main-thread UI dispatch** | UI mutations on main thread | UI + Eventing (cross-cutting) | كل publishers | QMetaObject.invokeMethod + bridge timer F-018 | foundational |
| **logging fail-loud** | LoggingSetupError → MessageBoxW → sys.exit(1) | Logging & Diagnostics | Lifecycle (entry point) | F-002/F-003 unification | startup-time only |
| **PII redaction** | 6-layer scrub + per-install salt | Logging & Diagnostics (Sentry) | جَميع crash callers | `_scrub_event_core` + `_resolve_user_salt` | privacy invariant |
| **single-instance lifecycle** | OS file lock + show-signal IPC + stale-lock takeover | Lifecycle | OS | msvcrt.locking + MAIN-04 | Windows-specific |
| **graceful shutdown** | should_exit + drain + write_lock probe + force_exit | Lifecycle + Communication (server-side) | Services (G-10 stop ordering) | 13-step shutdown order | R5-6 + SRV-08 |
| **change_log persist-first** | seq → SQLite → deque → notify_all | Communication + Database (engine) | client polling | F-001 _persisted_seq + SRV-04 | core sync invariant |
| **token encryption** | DPAPI / Fernet / plaintext+WARN + entropy lock | Configuration & Identity (secret_store) | Communication consumers | secret_store 3-tier | F-004 NEVER loosen |
| **config atomic update** | read-merge-write under single lock | Configuration & Identity (app_config) | Lifecycle، Communication | _config_lock + tmp + os.replace | F-29 |
| **eventing/main-thread marshalling** | safe cross-thread event dispatch | Shared Foundation / Eventing + UI adapter | جَميع publishers/subscribers | _MainThreadMarshaller (F-01 audit-fix) | foundational |
| **file safety / path containment** | sanitization + traversal protection | Shared Foundation / File Safety | Services + Configuration | path_safety primitives | cross-cutting |
| **circuit breaker state machine** | 3-state + dual-clock + atomic snapshot | Reliability primitives (Horizontal) | Services (scheduler)، Communication (future retry) | utils/circuit_breaker.py | primitive، layer مَفقودَة |

---

## 6. Anti-patterns العامَّة التي لا يَجوز نَقلها

| anti-pattern | ظَهَر أين (current/) | لماذا خَطِر | الضَمان الذي يَجِب حَفظه بدلاً منه |
|--------------|----------------------|-------------|----------------------------------|
| **monolithic main.py 3,015 سطر** | 07 (Lifecycle anti-pattern صَريح)، 01 (consumer)، 08 (consumer) | يَخلِط Lifecycle + UI bootstrap + system integration + signal handling | orchestration boundaries واضحة بين Lifecycle + UI bootstrap + system integrations |
| **fat repository (cases_db: validation + computed + OCC + FTS)** | 02 (§8.7) | mixes concerns | separation بين CRUD + validation + computed fields. الشَكل التَنفيذي مَفتوح |
| **UI imports repositories** | 01 (§4.1)، 02 (§8.4) | breaks remote-mode invariant + testing | UI ↔ Application Service / Command boundary، الشَكل مَفتوح |
| **direct SQL outside repositories** | 02 (§8.5 import_writer)، 05 (§14_boundary 3.4) | duplicates validation + audit + retry | Service يَعتَمِد على Repository contract لا على schema knowledge |
| **sys.modules monkey-patching** | 07 (M-14)، 01 (§4.2)، 02 (§8.4) | timing-fragile + binding-time bugs | client/server transparency بدون runtime mutation |
| **shared ownership بدون owner** | 06، 08 (DIAG-HTTPS)، 04 (multiple) | "current describes، doesn't endorse" | كل invariant له owner واحد + consumers + contract |
| **module-level globals as authoritative state** | 08 (§3 V-LCH)، 07 (§0 _app)، 06 (multiple) | testing isolation hard | state ownership خارج module-level |
| **hidden comment-only contracts** | 02 (markers F-NN)، 03 (logic.py docstrings) | docstring-only convention يَتَدَهوَر | invariants مُعَلَنَة في contracts قابِلَة للاختبار |
| **hardcoded thresholds** | 03 (date cutoff 1970/2069)، 08 (multiple)، 02 (timeouts) | tuning يَتَطَلَّب code change | configurable values مع defaults واضحَة |
| **direct UI calls من services** | 05 (scheduler ← tray، notifier ← PyQt6) | service-UI coupling | event-driven communication أو explicit UI adapter |
| **cross-layer event coupling** | 02 (DB publishes)، 05 (notifier ↔ tray) | direct coupling عَبر boundaries | event_bus owned + typed events + clear publishers |
| **metrics/diagnostics داخل rpc_app** | 08 (§3 V-LCH-01-03) | observability في transport file | observability surface مَملوك Logging مع Communication transport |
| **logging/diagnostics داخل Lifecycle main.py** | 08 (§3 SHOW-SPY + DIAG-HTTPS + Sentry init)، 07 (consumer) | Lifecycle-flavored Logging code | Logging يَملِك semantics، Lifecycle يَملِك boot timing فقط |
| **service creates QDialog** | 05 (notifier.py PyQt6 import) | service-UI coupling | dispatch via UI adapter / event bus |
| **scheduler calls rpc_app heartbeat directly** | 04 + 05 | tight coupling Service ↔ Communication | scheduler emits trigger، Communication owns transport |
| **F-008 marker overload (5 concerns)** | 02، 04، 06، 07، 08 | naming chaos، tracking impossible | marker namespace per-layer (see §8) |
| **late-wizard restart workaround (MAIN-11)** | 07 (Lifecycle anti-pattern) | env-guarded relaunch لـ sys.modules issue | role transparency بدون restart |
| **manual `globals()['_logger_initialized'] = True`** | 08 (logger.py:393) | redundant + idiom-violating | explicit state mutation pattern |
| **DIAG-HTTPS mirror as permanent solution** | 08 + 07 + 04 | 2 sentinels في 2 files | temporary diagnostic مع cleanup condition |

---

## 7. قَرارات غير مَحسومَة لا يَجوز افتِراضها

> **لا يَجوز اعتِبار أَيٍّ من التالي مَحسوماً عند بَدء `[layer]/future/`.**

### 7.1 Architecture & technology

- ❌ **microservices vs modular monolith** — مَفتوح.
- ❌ **API vs internal interfaces** — مَفتوح.
- ❌ **PostgreSQL vs SQLite vs غيره** — مَفتوح.
- ❌ **ORM vs SQL Core vs repository API** — مَفتوح.
- ❌ **MVVM vs MVC vs MVI** — مَفتوح.
- ❌ **PyQt6 vs Web vs Native** — مَفتوح.
- ❌ **APScheduler vs alternatives** — مَفتوح.
- ❌ **HTTP REST + FastAPI vs gRPC vs غيره** — مَفتوح.
- ❌ **Sentry vs alternative error reporting** — مَفتوح.
- ❌ **JSON config files vs YAML vs binary** — مَفتوح.

### 7.2 Layer structure

- ✅ **Reliability primitive = Cross-Cutting Shared Foundation (Horizontal)** — **closed by Batch 1** (per §4.2). NOT a separate Reliability layer folder. Cross-Cutting primitive داخل Shared Foundation. Named breaker registry canonical.
- ✅ **Logging health/metrics/diagnostic endpoints** — **closed by Batch 3 + Batch 11** (per §4.13). 3-way split: Communication owns HTTP route + auth + transport؛ Logging owns payload schema + metrics semantics + redaction policy؛ Lifecycle owns readiness/liveness state.
- ✅ **audit semantics تَنفصل عن audit storage** — **closed by Batch 1 + Batch 11** (per §4.1). 3-way split: Database storage + Logging semantics/observability + per-layer caller via contract. Canonical event `audit_log.failure`.
- ✅ **secret_store ownership** — **closed by Batch 7** (per §4.4). Configuration & Identity owned via SecretProvider contract. NOT standalone Security layer.
- ✅ **path_safety = Shared Foundation / File Safety (Horizontal)** — **closed by Batch 16** (per §4.6). ownership category مُؤَكَّدَة كـ horizontal primitive؛ الشَكل التَنفيذي (standalone module / folder / cross-cutting library) مَفتوح.
- ✅ **dr_drill = Services & Jobs / MaintenanceService** — **closed by Batch 16** (per §4.14). multi-layer split مُحَدَّد. ليس Operations layer جَديدَة، ليس Lifecycle core، ليس Logging.
- ✅ **event_bus = Cross-Cutting Eventing primitive (Horizontal)** — **closed by Batch 1** (per §4.11). Cross-Cutting primitive (NOT standalone module). UI adapter owns Qt-specific MainThreadDispatcher concrete.

### 7.3 Implementation continuity

- ❌ **app_config يَبقى JSON** — مَفتوح.
- ❌ **write_lock يَبقى كما هو (RLock single-process)** — مَفتوح.
- ❌ **APScheduler يَبقى** — مَفتوح.
- ❌ **sys.modules proxy يَبقى** — مَرَشَّح للحَذف، لكن الـ alternative مَفتوح.
- ❌ **event_bus يَبقى بنَفس الشَكل** — مَفتوح.
- ❌ **DPAPI يَبقى mechanism الأَساسي** — مَفتوح (مع fallback Fernet موجود حالياً).
- ❌ **current directory/file names ستَبقى** — مَفتوح.
- ❌ **Windows-only (msvcrt.locking)** — مَفتوح.
- ❌ **rpc.log channel يَبقى ملف منفصل** — مَفتوح.

### 7.4 Workarounds

- ❌ **late-wizard restart** — anti-pattern، لا يَنتَقِل.
- ❌ **DIAG-HTTPS mirror** — temporary، يَنتَهي.
- ❌ **SHOW-SPY tracer** — opt-in، مَفتوح.
- ❌ **manual `globals()['_logger_initialized'] = True`** — يَنتَهي.
- ❌ **module-level globals (`_app`، `_logger_initialized`، `_enabled`، `_release`، `_init_error`)** — anti-pattern.

---

## 8. Marker Naming Convention

### 8.1 المُشكِلَة

نَفس marker مثل **F-008** ظَهَر في 5 سياقات مُختَلِفَة:
- في `utils/logger.py:29-31` (mkdir moved من module-level).
- في `utils/sentry_setup.py:158-226` (per-install salt audit).
- في `utils/diagnostic.py:89-111` (redact_text exposed).
- في `modules/database.py` (مَوضع آخَر).
- في `utils/local_settings.py:F-008` (atomic write).

كَون 5 fixes تَستَخدِم نَفس الـ marker = tracking مُستَحيل + history ambiguous.

نَفس النَمَط لـ:
- **MAIN-NN** (Lifecycle + Logging + Configuration).
- **R-NN** (Communication + Database).
- **F-NN** generic (cross-cutting).
- **Batch NN** (cross-layer).

### 8.2 الصياغَة المُقتَرَحَة

prefix per-layer + numeric:

| Prefix | الطبقة |
|--------|--------|
| `UI-NN` | UI |
| `DB-NN` | Database |
| `BL-NN` | Business Logic |
| `COMM-NN` | Communication |
| `SVC-NN` | Services & Jobs |
| `CFG-NN` | Configuration & Identity |
| `LCH-NN` | Lifecycle |
| `LOG-NN` | Logging & Diagnostics |
| `REL-NN` | Reliability primitives |
| `FS-NN` | File Safety |
| `SEC-NN` | Security primitives |
| `EVT-NN` | Eventing |
| `OPS-NN` | Operations / DR |
| `SHARED-NN` | Shared Foundation / Contracts |

### 8.3 قَواعِد إِضافية

1. **One marker per fix** — لا تَكرار عبر طبقات.
2. **Cross-layer fix** يَستَخدِم prefix الطبقة المالِكَة + يُذكَر cross-layer في الـ comment.
3. **Historical markers** في `current/` لا تُعَدَّل — تَبقى للأَركيولوجيا.
4. **Future markers** فقط تَلتَزِم بالـ convention الجَديدَة.

### 8.4 ما هذا الـ section ليس

- **ليس** أمراً بإعادَة-تَسمِيَة markers الحالية في `current/`.
- **ليس** قَراراً بـ migration tool.
- **هو** convention للـ markers الجَديدَة في `future/`.

---

## 9. ترتيب future المقترح

> **هذا ترتيب مَبدئي قابِل للتَعديل بَعد اعتِماد هذا الملف.**

1. ✅ **`layers/00_FUTURE_OWNERSHIP_MANIFEST.md`** — هذا الملف.
2. ⬜ **`layers/00_FUTURE_ARCHITECTURE_RULES.md`** (اختِياري) — قَواعِد عامَّة (boundary enforcement، testing strategy، dependency direction). لا يُحَدِّد technology.
3. ⬜ **`02_database/future/`** — أَكبر عَدَد invariants تَنتَقِل سُلوكياً. أَو **`06_configuration_and_identity/future/`** — أَنظَف cross-layer touchpoints.
4. ⬜ **`03_business_logic/future/`** — يَعتَمِد على Database/Configuration contracts.
5. ⬜ **`05_services_and_jobs/future/`** — يَعتَمِد على Database + BL contracts.
6. ⬜ **`04_communication/future/`** — يَعتَمِد على Services + Configuration.
7. ⬜ **`01_ui/future/`** — يَعتَمِد على Application Services / Commands من 05.
8. ⬜ **`07_lifecycle/future/`** + **`08_logging_and_diagnostics/future/`** — طَبقات أَفقية / تشغيلية، تَنفَذ بَعد الطبقات الـ vertical.

### 9.1 سبب هذا الترتيب

- **Database/Configuration first**: الطبقات الأخرى تَعتَمِد على contracts من هاتَين الطبقتَين.
- **Business Logic second**: pure validation + classification يَنتَقِل بسهولَة لو contracts ثابتَة.
- **Services third**: composite operations فَوق Database + BL.
- **Communication fourth**: transport + sync فَوق Services + Configuration.
- **UI fifth**: presentation فَوق Application Services / Commands.
- **Lifecycle + Logging last**: orchestration + observability يَلتَزِمون بكُل الطبقات أعلاه.

### 9.2 ما يَتَغَيَّر هذا الترتيب

- لو `00_FUTURE_ARCHITECTURE_RULES.md` يَكشِف cross-cutting concern مَجهول → ترتيب يُعَدَّل.
- لو `02_database/future` يَكشِف ضَرورَة قَرار في Configuration → backtrack.
- لو cross-layer ownership يَتَطَلَّب decision في 2+ طَبقات معاً → joint session.

---

## 10. Closure

> **هذا الملف لا يَفتَح `future/`.**
> **هذا الملف فَقَط يُحَدِّد ownership rules.**
> **لا يَبدَأ أَيّ تَصميم طبقة قَبل اعتِماد هذا الملف من المُستَخدِم.**

### 10.1 ما تَم إنجازه هنا

- ✅ صياغَة 8 قَواعِد حاكِمَة لـ ownership.
- ✅ نَموذج ownership (Vertical + Horizontal) مَبدئي.
- ✅ 18 ownership decision مُقتَرَحَة (كل مع Owner + Consumers + Contract + ما لا يَنتَقِل).
- ✅ 19 cross-layer invariant مع Owner + Consumers + Behavior vs Implementation.
- ✅ 19 anti-pattern مع why-not + alternative principle.
- ✅ 30+ قَرار غير-مَحسوم مُعَلَّم صَراحَةً.
- ✅ Marker naming convention مُقتَرَح.
- ✅ ترتيب `future/` مَبدئي.

### 10.2 ما لم يَتَم

- ❌ لم تُفتَح أَيّ `[layer]/future/`.
- ❌ لم يُعَدَّل كود تَطبيق.
- ❌ لم يُعَدَّل `current/`.
- ❌ لم تُتَّخَذ قَرارات architecture / technology.
- ❌ لم يُحْسَم API vs internal interface.

### 10.3 الخُطوَة التالِيَة

- المُستَخدِم يُراجِع هذا الملف.
- يُعتَمَد، يُعَدَّل، أو يُرفَض.
- بَعد الاعتِماد، يَبدَأ أَوَّل `[layer]/future/` بِناءً على ترتيب §9.

### 10.4 الخاتمَة الرَسمية

> **`current/` يَصِف الواقع. هذا الملف يُحَدِّد قَواعِد الملكية. `future/` يُصَمَّم بَعد ذلك. الترتيب مَقصود — لا تَخطّى مَرحَلَة.**

---

## Batch 15 — Manifest §4 Conservative Confirmation Sweep Resolution Notes

> **⚠️ HISTORICAL SECTION — SUPERSEDED BY BATCH 16 (2026-05-06) for the 3 still-open entries (BIR-BLOCKER-003 / Batch 19G annotation, 2026-05-07)**:
> This section captures the state of Manifest §4 as of **Batch 15 Conservative Sweep**. At that time:
> - 13 entries were promoted to "مُؤَكَّد".
> - 2 entries (§4.6 path_safety + §4.18 file_manager) were annotated as "implicit support, pending explicit confirmation".
> - 1 entry (§4.14 dr_drill) was marked "ما زال مَفتوح" with 3 options.
>
> **Batch 16 (2026-05-06) closed all 3 remaining entries** and promoted them to Confirmed Governance (post-Batch-16 tally is **18 / 18 Confirmed**):
> - §4.6 path_safety → Shared Foundation / File Safety (Horizontal). See §4.6 entry body + §7.2 line 452.
> - §4.18 file_manager → Services & Jobs / File Service. See §4.18 entry body line 371 + §7.2 (referenced).
> - §4.14 dr_drill → Services & Jobs / MaintenanceService with multi-layer split (Database backup primitives + Logging reporting + Lifecycle wiring + Configuration settings). See §4.14 entry body line 313 + §7.2 line 453.
>
> **Batch 16.1 (2026-05-06) reconciled Manifest §7.2** to reflect the 7/7 closures.
>
> The text below is preserved as historical record of the Batch 15 state. Each in-section claim about §4.6 / §4.14 / §4.18 being open/pending has an inline "SUPERSEDED" annotation. Current canonical state lives in the §4 entry bodies + §7.2 closure list. See `audit/batch_16_closure.md` + `audit/batch_16_1_closure.md` + `audit/batch_19G_closure.md`.

**Status**: Resolved by Batch 15 (Conservative Sweep) on 2026-05-06. **Updated 2026-05-06**: §4.6 + §4.14 + §4.18 superseded by Batch 16 — see superseded annotation block above.

**Scope**: User-authorized **Conservative Sweep** mode — update only entries with **explicit confirming Batch attribution** (13 entries). Annotate 2 entries as **implicit support requiring explicit confirmation batch** (NOT confirmed). Expand 1 entry as **truly open with 3 options** (NOT chosen).

**Files modified**:
- `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` — 16 §4 entries updated (13 explicit-batch confirmations + 2 implicit annotations + 1 open expansion); this Resolution Notes section.
- `layers/00_cross_reference_audit.md` — Batch 15 status section.
- `audit/batch_15_closure.md` — closure report.

**Files NOT modified** (per user-authorized scope):
- All layer future files (canonical — already implement the splits documented here).
- All `current/` files.
- All `Code/` files.
- All other governance files (Architecture Rules, Layer Map, Navigation Guide, IDEA, current_quality_review).
- Any roadmap files.

**Finding addressed**: **audit_summary.md §3 final residual** — "16/18 Manifest entries 'يحتاج تأكيد' — internally consistent but not approved". The Manifest itself was stale: layer futures already implemented the proposed splits via Batches 1–14, but Manifest §4 entries still said "يحتاج تأكيد" (needs confirmation), creating governance-vs-reality drift.

**Resolution summary**:

### 13 Entries Confirmed via Explicit Batch Attribution

| Entry | Confirming Batch(es) |
|---|---|
| §4.1 history_db audit / AUDIT_LOG_FAILURE | Batch 1 + Batch 11 |
| §4.2 circuit_breaker | Batch 1 |
| §4.3 scheduler heartbeat (R5-4) | Batch 8 |
| §4.4 secret_store | Batch 7 |
| §4.5 settings_db | Batch 6.5 + Batch 7 |
| §4.8 startup_manager | Batch 9 |
| §4.9 upload_staging | Batch 8 |
| §4.10 notifier (4-way split) | Batch 8 |
| §4.11 event_bus | Batch 1 |
| §4.12 app_state ContextVars | Batches 7 + 8 + 10 + 12 |
| §4.13 diagnostic / metrics / health | Batch 3 + Batch 11 |
| §4.15 DIAG-HTTPS (with automated CI removal-gate) | Batch 14 |
| §4.17 import pipeline (5-way split) | Batch 6 + Batch 8 + Batch 12 |

Each entry's "نِهائي؟" cell now contains: `**مُؤَكَّد بـ Batch N (date)** — [evidence + cross-reference + brief description] — Per Batch 15 Conservative Sweep.`

### 2 Entries Annotated as Implicit Support (NOT Confirmed)

> **Superseded by Batch 16 (2026-05-06) — Final Manifest Ownership Closure (BIR-BLOCKER-003 / Batch 19G annotation, 2026-05-07)**: both §4.6 path_safety and §4.18 file_manager were promoted to **مُؤَكَّد (Confirmed Governance)** by Batch 16. The "implicit support, pending explicit confirmation" status recorded below is the Batch 15 historical snapshot; it no longer reflects current state. Canonical post-Batch-16 status is in §4.6 entry body + §4.18 entry body (line 371: "مُؤَكَّد بـ Batch 16 — Final Manifest Ownership Closure") + §7.2 closure list (lines 452-453). See `audit/batch_16_closure.md` + `audit/batch_19G_closure.md`.

| Entry | Status (per Batch 15 — HISTORICAL; superseded by Batch 16) |
|---|---|
| §4.6 path_safety | "**يحتاج تأكيد — مَدعوم ضِمنياً، يَحتاج batch تَأكيد صَريح**" — **SUPERSEDED**: closed by Batch 16 (Shared Foundation / File Safety Horizontal) |
| §4.18 file_manager | Same annotation — **SUPERSEDED**: closed by Batch 16 (Services & Jobs / File Service) |

These entries (per Batch 15 wording, preserved as historical record) had layer-future consumption (Services + Configuration consume path_safety; Services Blueprint §12 implements file_manager-equivalent) per Manifest §3.2 horizontal foundation rule, BUT at the time of Batch 15 no explicit Batch had closed the ownership decision. Per user-authorized Conservative Sweep mode at that time, these were NOT promoted to "مُؤَكَّد". **This pending status was closed by Batch 16 on 2026-05-06**: §4.6 was closed as Shared Foundation / File Safety Horizontal; §4.18 was closed as Services & Jobs / File Service. The Batch 15 wording above is preserved as historical record only.

### 1 Entry Marked Truly Open (with 3 Options)

> **Superseded by Batch 16 (2026-05-06) — Final Manifest Ownership Closure (BIR-BLOCKER-003 / Batch 19G annotation, 2026-05-07)**: §4.14 dr_drill was resolved by Batch 16 with option (ج) **MaintenanceService (Services & Jobs)** + multi-layer split (Database backup primitives + Logging reporting + Lifecycle wiring + Configuration settings + Operators may invoke). The "ما زال مَفتوح" status recorded below is the Batch 15 historical snapshot; it no longer reflects current state. Canonical post-Batch-16 status is in §4.14 entry body (line 313: "Owner المُحَدَّد (نِهائي): Services & Jobs / MaintenanceService") + §7.2 closure list (line 453). See `audit/batch_16_closure.md` + `audit/batch_19G_closure.md`.

| Entry | Status (per Batch 15 — HISTORICAL; superseded by Batch 16) |
|---|---|
| §4.14 dr_drill | "**ما زال مَفتوح (post-Batch 15 Conservative Sweep)**" with 3 explicit options enumerated: (أ) Operations / DR (Horizontal); (ب) Lifecycle subtree; (ج) MaintenanceService (Services & Jobs). — **SUPERSEDED**: closed by Batch 16 with option (ج) MaintenanceService + multi-layer split. |

Logging Architecture §24.1 + Lifecycle Architecture §31.8 + Lifecycle Blueprint §32.8 (per Batch 15 snapshot) all explicitly stated DR drill ownership unresolved at that time. Batch 15 documented the 3 viable options + flagged as needing user decision. **Batch 16 closed this with option (ج) MaintenanceService**; Batch 17 propagated the closure into Logging Architecture §24.1 + Lifecycle Architecture §31.8 + Lifecycle Blueprint §32.8 (those sections now reflect the Batch 16 closure).

### 2 Entries Pre-existing (Batch 4 — already confirmed prior to Batch 15)

| Entry | Confirming Batch |
|---|---|
| §4.7 messages | Batch 4 (RCG-002 / F-010) — preserved unchanged |
| §4.16 tray lifecycle | Batch 4 (RCG-002 / F-010) — preserved unchanged |

**Manifest §4 Final Tally (post-Batch 15)**: 15 of 18 entries confirmed (2 Batch 4 + 13 Batch 15) + 2 implicitly supported (NOT confirmed) + 1 truly open = 18.

> **Superseded by Batch 16 (2026-05-06) — Final Manifest Ownership Closure (BIR-BLOCKER-003 / Batch 19G annotation)**: post-Batch-16 tally is **18 of 18 Confirmed** (Batch 16 promoted §4.6 + §4.14 + §4.18 from implicit/open to Confirmed Governance). Batch 16.1 reconciled §7.2 layer-structure tracker. The "15 + 2 + 1 = 18" tally above is the Batch 15 historical snapshot; current state is **18/18 Confirmed**. See `audit/batch_16_closure.md` + `audit/batch_16_1_closure.md`.

**Verification (greps post-edit) — HISTORICAL Batch 15 counts; superseded by Batch 16**:
- `grep -c "مُؤَكَّد بـ Batch" 00_FUTURE_OWNERSHIP_MANIFEST.md` → 13 at Batch 15; **post-Batch-16: 16** (added §4.6 + §4.14 + §4.18 promotions; line 371 etc.).
- `grep "مُؤَكَّد (Batch 4" 00_FUTURE_OWNERSHIP_MANIFEST.md` → 2 (pre-existing §4.7 + §4.16, preserved).
- `grep -c "ما زال مَفتوح" 00_FUTURE_OWNERSHIP_MANIFEST.md` → 1 at Batch 15 (§4.14); **post-Batch-16: 0 active** (§4.14 closed; the historical wording above is now annotated as superseded).
- `grep -c "مَدعوم ضِمنياً" 00_FUTURE_OWNERSHIP_MANIFEST.md` → 2 at Batch 15 (§4.6 + §4.18); **post-Batch-16: 0 active** (both closed; historical wording annotated as superseded).
- `grep -c "يحتاج تأكيد" 00_FUTURE_OWNERSHIP_MANIFEST.md` → 4 at Batch 15: 2 in governance/rule text (§2.8 + §4 intro — intentional rule definitions, still active) + 2 in §4.6 + §4.18 annotations (HISTORICAL post-Batch-16; superseded).

**Cross-reference for governance integrity**:
- Each Batch cited in Batch 15 confirmations has a corresponding Resolution Notes section in `cross_reference_audit.md` (Batches 1, 3, 6, 6.5, 7, 8, 9, 10, 11, 12, 14).
- Each cited Batch's evidence (layer future Resolution Notes, acceptance criteria, static checks) verified prior to Batch 15 in respective batch closures (`audit/batch_*_closure.md`).
- Batch 15 does NOT introduce new design decisions — only documents existing reality.

**Residual after Batch 15** (HISTORICAL — superseded by Batch 16):
- §4.6 path_safety + §4.18 file_manager: implicit support, pending explicit confirmation batch (recommended: post-implementation governance batch when Services + Configuration code is in place).
- §4.14 dr_drill: needs user decision among 3 options before DR drill implementation work begins.

> **Superseded by Batch 16 (2026-05-06) — Final Manifest Ownership Closure (BIR-BLOCKER-003 / Batch 19G annotation, 2026-05-07)**: all 3 residuals listed above are CLOSED:
> - §4.6 path_safety → **closed by Batch 16** as Shared Foundation / File Safety Horizontal (per §4.6 entry body + §7.2 line 452).
> - §4.18 file_manager → **closed by Batch 16** as Services & Jobs / File Service (per §4.18 entry body line 371: "مُؤَكَّد بـ Batch 16 — Final Manifest Ownership Closure").
> - §4.14 dr_drill → **closed by Batch 16** as Services & Jobs / MaintenanceService with multi-layer split (per §4.14 entry body line 313 + §7.2 line 453).
>
> Post-Batch-16 residuals: **none** in Manifest §4 ownership decisions. See `audit/batch_16_closure.md` + `audit/batch_16_1_closure.md` + `audit/batch_19G_closure.md`.

**No unauthorized scope expansion (per Batch 15 mode)**: Batch 15 did NOT promote §4.6, §4.18, or §4.14 to "مُؤَكَّد" status. Per user-authorized Conservative Sweep mode at that time, only entries with explicit confirming Batch were updated. **Batch 16 explicitly authorized and executed the promotion** of all three to Confirmed Governance with full evidence trail (`audit/batch_16_closure.md`).

---

**End of Batch 15 — Manifest §4 Conservative Confirmation Sweep Resolution Notes.**

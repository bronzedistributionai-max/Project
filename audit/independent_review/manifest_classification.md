# Manifest Classification — Phase 3

> **Source**: `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` §4 (18 entries) + Conservative Sweep statement (Batch 15).
> **Method**: قراءة عمود «نِهائي؟» لكل entry. تَصنيف 3 فئات: Governance / Claim-Implicit / Claim-Open.

---

## Summary

| Category | Count | Treatment |
|----------|-------|-----------|
| **Governance (Confirmed)** | 15 | Manifesto-level. لا تُفتَح بدون تَناقض موثَّق فعلياً (انظر plan.md §6.2). |
| **Claim — Implicit** | 2 | مَدعومة ضِمنياً، تَحتاج تأكيد batch صَريح. أَختبرها في Phase 4. |
| **Claim — Open** | 1 | غير مَحسومة. تَحتاج user decision قَبل أَيّ implementation work. |
| **Total** | 18 | |

---

## §A — Governance Entries (15)

> **هذه entries مُؤَكَّدَة بـ Batches مُحَدَّدَة. أُعاملها كـ Laws مَلكية. لا أُعيد فتحها في Phase 4 إلا عند layer future يَنحرف عن الـ entry (= governance-deviation finding).**

| # | Manifest entry | Owner Decision | Confirmed by | الـ Cross-Cutting reference |
|---|------|------|--------------|------|
| G1 | §4.1 history_db audit / AUDIT_LOG_FAILURE | **Split**: Database (storage + transactional inclusion + tombstone-survival) + Logging (audit/forensics semantics + observability/failure alert) + per-layer caller (writes via contract) | Batch 1 + Batch 11 (2026-05-06) | Cross-Cutting Architecture §6.1 declares canonical event `audit_log.failure` |
| G2 | §4.2 circuit_breaker | **Reliability primitive (Horizontal)** — Cross-Cutting Shared Foundation. Named registry: `cycle.notification`, `comm.rpc_default`, `comm.changes_poll`, `comm.upload_staging`, `secret_store.fetch` | Batch 1 (2026-05-05) | Cross-Cutting Architecture §11 + §14.3 + Blueprint §17.3 |
| G3 | §4.3 scheduler heartbeat / change_log heartbeat | **Event-driven boundary**: scheduler publishes `heartbeat.triggered` (Cross-Cutting §6.6) → Communication's `audit_writer` adapter subscribes + writes change_log row. NOT direct call | Batch 8 (2026-05-06) | Cross-Cutting §6.6 operational/observability registry |
| G4 | §4.4 secret_store | **Configuration & Identity** owns via `SecretProvider` contract. Communication consumes via injection. **Plaintext PROHIBITED for required secrets**. F-004 entropy lock + F-27 + SS-01 preserved | Batch 7 (2026-05-05) | Configuration Architecture §6 + Blueprint §6 (SecretProvider) |
| G5 | §4.5 settings_db | **Split**: Configuration (`SettingsDefinitionRegistry` — schema/defaults/ranges/ownership) + Database (`SettingsStorageRepository` — adapter + generation counter + cache invalidation). ME-3 manual sync ELIMINATED | Batch 6.5 + Batch 7 | Configuration Architecture §6 entry 3 + Blueprint §5.10; Database Architecture §7.4 + Blueprint §10 |
| G6 | §4.7 messages | **UI / i18n** — UI owns display-message catalog. NO standalone i18n service. Layers raise typed errors with `error.code`؛ UI maps to Arabic via catalog | Batch 4 (2026-05-05) | UI Architecture §1.1 + §2.4 visual preservation rule |
| G7 | §4.8 startup_manager | **Split**: Lifecycle (OS Registry HKCU\Run write/read) + Configuration (preference storage `LocalMachineConfig`) + UI (toggle in settings dialog). MAIN-11 late-wizard restart RETIRED | Batch 9 (2026-05-06) | Lifecycle Crosswalk §29.5 + Architecture §13/§26 |
| G8 | §4.9 upload_staging | **Services & Jobs / UploadStagingService**. Communication consumes via Services-exposed port. F-011 KNOWN LIMITATION remains visible | Batch 8 (2026-05-06) | Services Architecture §6.13 + Blueprint §12 |
| G9 | §4.10 notifier | **4-way Split**: Services (NotificationCycleService dispatch) + UI (`NotificationDispatcher` port + UI adapter — replaces direct PyQt6 import) + BL (`_should_notify` + EXPIRED 3-concept dedup) + Database (`mark_notified_batch` atomicity preserving F-011 + SCH-01) | Batch 8 (2026-05-06) | Services Architecture §6.6 + §8.11 + Blueprint §12 |
| G10 | §4.11 event_bus | **Cross-Cutting / Eventing primitive (Horizontal)** with **UI adapter** for Qt-specific MainThreadDispatcher. 33-event closed-list registry. F-01 + F-11 + F-003 + F-004 + EVT-02 lifetime warnings + WeakRef cleanup + destroyed-widget guard preserved | Batch 1 (2026-05-05) | Cross-Cutting Architecture §5 + §6.1 + §6.6 + Blueprint §6 + §7.4; UI §22.11 |
| G11 | §4.12 app_state ContextVars | **Per-concern Split (4 owners)**: Configuration (`IdentityContext` + `AuditContext.from_identity`) + Services (import slot + WorkerPool + CancelToken) + UI (pause notifications counter) + Communication (writes ContextVars at request boundary). ContextVar reads in deeper layers FORBIDDEN | Batches 7 + 8 + 10 + 12 (2026-05-05 → 2026-05-06) | Configuration Architecture §6.4 + §7.4; Services + UI + Communication architectures |
| G12 | §4.13 diagnostic / metrics / health endpoints | **3-way Split**: Communication (HTTP route + auth + transport + `ReadinessGateMiddleware` + 4-class route classification) + Logging (payload schema + metrics semantics + redaction policy + canonical `audit_log.failure`) + Lifecycle (readiness/liveness via `LifecycleHandle.readiness` + `ReadinessGate` Protocol). 3 canonical wire codes: `SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY` | Batch 3 + Batch 11 (2026-05-05 → 2026-05-06) | Communication Architecture §23.6 + §23.11 + Blueprint §24a; Logging §7.6 + Blueprint §17 |
| G13 | §4.15 DIAG-HTTPS | **Logging & Diagnostics** owns tracer semantics + cleanup condition + automated CI removal-gate. Lifecycle + Communication adapters install hooks. Single `HttpsTraceContract` Protocol | Batch 14 (2026-05-06) | Logging Architecture §24.10 + Blueprint §24.10 + §28.11 |
| G14 | §4.16 tray lifecycle | **UI** owns tray visual surface + tray UI events + cleanup mechanics (TRY-01) + balloon throttle + thread-safe icon swap. **Lifecycle** owns shutdown-request contract + tray-coordinated teardown. **Services** publishes typed status events via Eventing primitive — never calls tray directly. **Physical file move** `modules/tray.py` → `ui/tray.py` approved | Batch 4 (2026-05-05) | UI Architecture §22.4 + Blueprint §3 + §28; Cross-Cutting Eventing §10 |
| G15 | §4.17 import pipeline | **5-way Split**: Services (ImportApplicationService orchestration + canonical `audit_ctx`) + BL (13 date format groups + DatePolicy + Excel base 1899-12-30 + DeadLetterDisposition) + Database (transaction + JSONB dynamic fields) + Configuration (`date.input_prefixes` SettingDefinition) + UI (wizard/display) | Batch 6 + Batch 8 + Batch 12 (2026-05-05 → 2026-05-06) | Services Architecture §6.5 + Blueprint §5.4; BL §RCG-005 |

---

## §B — Claim Entries (Implicit) — 2

> **مَدعومة ضِمنياً في Architecture/Blueprint، لكن لا batch صَريح خَتَمَ ownership decision. أَختبرها في Phase 4.**

| # | Manifest entry | Implicit Owner | Status |
|---|------|------|--------|
| C1 | §4.6 path_safety | **Shared Foundation / File Safety (Horizontal)** | يحتاج تأكيد — مَدعوم ضِمنياً per Manifest §3.2 horizontal foundation rule + Configuration Architecture §6 + Services Blueprint §12. لا batch صَريح خَتَمَ ownership decision لـ "Shared Foundation / File Safety (Horizontal) vs in-Configuration". قَرار مَفتوح بالاسم. |
| C2 | §4.18 file_manager | **Services & Jobs / File Service** (consuming path_safety primitives) | يحتاج تأكيد — مَدعوم ضِمنياً. Services Blueprint §12 implements file service composition. CAS-01 compensating delete + atomic copy + SMB retry policy + file count/size limits + cleanup orphan folders كُلّها behavioral guarantees معرَّفة، لكن Manifest entry لم يُؤَكَّد بشكل صَريح. |

---

## §C — Claim Entries (Open) — 1

> **غير مَحسومة. تَحتاج user decision قَبل أَيّ implementation work.**

| # | Manifest entry | Open question | 3 candidates |
|---|------|------|------|
| O1 | §4.14 dr_drill | DR drill execution + scheduling + reporting ownership غير مَحسومة | (أ) **Operations / DR (Horizontal)** — category جَديدَة. (ب) **Lifecycle subtree** — boot/shutdown verification. (ج) **MaintenanceService (Services & Jobs)** — scheduled maintenance job. Logging يُوَثِّق DR drill من زاوية verification/reporting فقط. |

---

## §D — كيف أَستخدم هذا التَصنيف في Phase 4

### Governance entries
- لا أَفتحها لِنَقدها. أُعاملها كَ inputs نهائية للـ adversarial review.
- أَستخدمها للـ **consistency check**: لو layer future يَدّعي ownership مختلفة عن الـ entry → finding (governance-deviation).
- أَستخدمها لـ **completeness check**: لو layer future لا يَذكر الـ entry بَشكل صَريح حين relevant → finding (Manifest reference missing).

### Claims (Implicit)
- أَختبرها أَدائياً: هل layer future يَفترض الـ owner المُقتَرَح؟ هل الـ contract واضح؟ هل consumers مَحَدَّدُون؟
- لو layer future يَتَّفِق مع الـ implicit owner → ✓ + توصية بـ batch تأكيد.
- لو layer future يَخالف → finding أكبر (claim مفتوح + future يَختار owner مختلف).

### Claims (Open)
- لا finding عند غياب layer future لِحَلّها — هي مَفتوحة بِالحَقّ.
- finding فقط لو layer future **يَفترض** الـ entry محسومة (= ادّعاء غير-صحيح).

---

## §E — Marker naming convention (Manifest §8)

من قراءَتي للـ Manifest §8: prefix per-layer + numeric مُقتَرَح. الـ historical markers في current/ لا تُعَدَّل.

| Prefix | Layer |
|--------|-------|
| `DB-NN` | Database |
| `UI-NN` | UI |
| `LOG-NN` | Logging & Diagnostics |
| `BL-NN` | Business Logic |
| `SVC-NN` | Services & Jobs |
| `COM-NN` | Communication |
| `CFG-NN` | Configuration & Identity |
| `LIFE-NN` | Lifecycle |
| `CC-NN` | Cross-Cutting Shared Foundation |

في Phase 4، أَفحص layer future: هل markers جديدة تَلتزم بالـ taxonomy؟ هل historical markers في current/ غُيِّرَت (= violation)?

---

> **Phase 3 — manifest_classification deliverable مَكتوب.**

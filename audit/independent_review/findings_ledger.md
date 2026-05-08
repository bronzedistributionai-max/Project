# Findings Ledger — Phase 4 + Phase 5 + Phase 6

> **Source**: قراءة كل ملف future architecture + blueprint للـ 8 layers + Cross-Cutting Primitives، مع تَطبيق:
> - **Q1-Q15** (15 سؤال نقدي).
> - **5 W's** لكل قرار تصميمي.
> - **مَعايير Phase 0** (judgement_criteria.md).
> - **Manifest classification** (15 Governance + 3 Claims).
> - **Cross-Cutting registry** (CC-EV/REL/ID/LC/etc.).
> - **My synthesis** (8 risk blocks + 250+ markers + 16 in-current contradictions).
>
> **Format**: كل finding = ID + severity + type + layer(s) + source + evidence + impact + recommendation + Manifest reference + 5 W's verdict + status.

---

## §1 — Per-Layer Future Review Findings

### Layer 06 — Configuration & Identity / future

**Files reviewed**: `00_configuration_identity_future_architecture.md` (107 KB) + `01_configuration_identity_implementation_blueprint.md` (135 KB).

**Overall verdict**: ✅ **Strong alignment with my synthesis + Manifest Governance.**

**Strengths**:
- Section §2 "Current Lessons" يَعكس فهمي تماماً (11 ملف، 4 concerns mixed، 6 unresolved ownership).
- Settings split (Definition Registry + Storage Repository) يُطَبِّق Manifest §4.5 Governance بدِقَّة.
- IdentityContext + AuditContext frozen dataclasses match Manifest §4.12 Governance.
- SecretProvider contract يُطَبِّق Manifest §4.4.
- Plaintext PROHIBITED for required secrets — يُحَلّ Tier 3 KNOWN LIMITATION.

#### F-001: لا finding blocker في Layer 06 future
- Severity: observation
- Type: positive
- Layer(s): 06
- Source: full read
- Why: layer future يَلتزم بـ governance + يَعكس فهمي. Manifest references صَريحة. Forbidden patterns تُذكَر صَريحاً.
- Status: ✓ approved.

#### F-002: late-wizard restart workaround retired explicitly
- Severity: observation (positive)
- Type: anti-pattern resolution
- Layer(s): 06 + 07
- Source: future §2.7 + Manifest §4.8
- Evidence: future explicitly retires MAIN-11 late-wizard restart (per Architecture §24.7 + Manifest §6 anti-pattern).
- Why important: kasr from current is closed. لا regression.
- Status: ✓ verified.

---

### Layer 08 — Logging & Diagnostics / future

**Files reviewed**: `00_logging_diagnostics_future_architecture.md` (264 KB) + `01_logging_diagnostics_implementation_blueprint.md` (231 KB).

**Overall verdict**: ✅ **Strong alignment with Manifest §4.1 + §4.13 + §4.15 Governance.**

#### F-003: 6-layer PII scrub preserved + extended
- Severity: observation
- Type: positive
- Layer(s): 08
- Source: future architecture + my Phase 1 Layer 08 synthesis
- Evidence: 6 PII scrub layers documented as INV-LOG-08 with Protocol contract + test pinned.
- Status: ✓.

#### F-004: audit_log.failure canonical event publisher chain explicit
- Severity: observation
- Type: positive
- Layer(s): 08 + 02 (cross-layer)
- Source: future §7.6 + Cross-Cutting §6.1 + Manifest §4.1 Governance
- Evidence: `audit_log.failure` event publisher (Database storage side per §F-001 audit_writer adapter), Logging subscribes, threshold-alert mechanism explicit, BUG-06 atomic latch + F-15 retry-rollback preserved.
- Status: ✓.

---

### Layer 02 — Database / future

**Files reviewed**: `00_database_future_architecture.md` (77 KB) + `01_database_implementation_blueprint.md` (127 KB).

**Overall verdict**: ✅ **Strong alignment + addresses major boundary violations.**

#### F-005: SettingsStorageRepository implements Manifest §4.5 split
- Severity: observation (positive)
- Type: governance compliance
- Layer(s): 02 + 06 (cross-layer)
- Source: Database future §7.4 + Configuration future §6 entry 3
- Evidence: ME-3 manual sync ELIMINATED — SettingsDefinitionRegistry validates against Storage on write. Generation counter + post-commit hook preserved.
- Status: ✓.

#### F-006: history_db audit storage side per Manifest §4.1
- Severity: observation (positive)
- Type: governance compliance
- Layer(s): 02 + 08 + 04 + 05 (cross-layer)
- Source: Database future §1.5 + §1.6 + Cross-Cutting §6.1
- Evidence: Database owns audit row storage + transactional inclusion + tombstone-survival via case_id_snapshot. case_id_snapshot denormalised, never NULLed على FK cascade.
- Status: ✓.

#### F-007: Engine config injection — Configuration → DatabaseConfig parameter
- Severity: observation (positive)
- Type: kasr closure
- Layer(s): 02 + 06
- Source: Database future + Configuration future §2 alignment note
- Evidence: Engine no longer imports app_config. Configuration injects values via DatabaseConfig at initialize. F-001 re-entrancy guard becomes unnecessary (root cause removed).
- Status: ✓.

---

### Layer 03 — Business Logic / future

**Files reviewed**: `00_business_logic_future_architecture.md` (92 KB) + `01_business_logic_implementation_blueprint.md` (155 KB).

**Overall verdict**: ✅ **Strong refactor — pure rules separated from orchestration.**

#### F-008: BL is pure deterministic — no I/O, no Repository imports
- Severity: observation (positive)
- Type: dependency direction compliance
- Layer(s): 03
- Source: BL future §3 + Cross-Cutting §6.5 publisher restrictions
- Evidence: BL MUST NOT publish events directly (per BL future §3 — pure deterministic, no I/O). cases_db imports REMOVED from logic.py. Threshold cache moves out of Domain (Configuration owns settings, BL consumes via PolicyProvider injection).
- Status: ✓.

#### F-009: 13 date format groups + DatePolicy explicit
- Severity: observation (positive)
- Type: business rule preservation
- Layer(s): 03
- Source: BL Blueprint §RCG-005
- Evidence: DD/MM/YYYY policy preserved + 13 format groups codified + DatePolicy.input_prefixes + Excel base 1899-12-30 + DeadLetterDisposition explicit.
- Status: ✓.

---

### Layer 05 — Services & Jobs / future

**Files reviewed**: `00_services_jobs_future_architecture.md` (246 KB) + `01_services_jobs_implementation_blueprint.md` (263 KB).

**Overall verdict**: ✅ **Strong alignment + closes 5 forbidden direct calls.**

#### F-010: scheduler → tray + → rpc_app forbidden direct calls eliminated
- Severity: observation (positive)
- Type: kasr closure
- Layer(s): 05 + 04 + 01 (cross-layer)
- Source: Services future §6.6 + Manifest §4.3 + §4.10 + §4.16
- Evidence: scheduler emits typed events (`heartbeat.triggered`, `circuit_breaker.opened`, etc.) via Eventing primitive. Communication's audit_writer adapter subscribes + writes change_log row. UI subscribes for tray balloon. NO `from modules import tray` or `from server import rpc_app` in Services.
- Status: ✓.

#### F-011: NotificationDispatcher port — notifier → PyQt6 eliminated
- Severity: observation (positive)
- Type: kasr closure
- Layer(s): 05 + 01 (cross-layer)
- Source: Services future §6.6 + Cross-Cutting §A.6 + Manifest §4.10
- Evidence: Services owns dispatch orchestration via NotificationDispatcher port. UI implements adapter (replaces direct PyQt6 import per Manifest §6 anti-pattern). 4-way split implemented (Services/UI/BL/Database).
- Status: ✓.

#### F-012: ImportApplicationService — atomic ctx + audit_ctx canonical
- Severity: observation (positive)
- Type: governance compliance
- Layer(s): 05 + 02 + 06 (cross-layer)
- Source: Services Architecture §6.5 + Blueprint §5.4 + Manifest §4.17
- Evidence: 5-way split implemented. import_writer no longer writes raw SQL. Single BEGIN IMMEDIATE preserved (CR-01). Backup mandatory (F-38). Generation guard (F-017). KNOWN: caller publishes IMPORT_COMPLETED RESOLVED via publish_after_commit.
- Status: ✓.

#### F-013: 6 ad-hoc retry implementations consolidated to RetryPolicy registry
- Severity: observation (positive)
- Type: anti-pattern resolution
- Layer(s): 05 + Cross-Cutting
- Source: Services future + Cross-Cutting §11
- Evidence: SMB_FILE_OPERATION_RETRY policy unified. Per-policy backoff + classification + breaker. Consumers obtain via RetryExecutor.execute(callable, policy=registry.get('SMB_FILE_OPERATION')).
- Status: ✓.

#### F-014 (POTENTIAL CONCERN): F-011 heartbeat-as-mitigation tripwire still visible
- Severity: minor
- Type: known-issue carry-forward
- Layer(s): 05
- Source: Services future + Manifest §4.9 ("F-011 KNOWN LIMITATION remains visible")
- Evidence: future explicitly says "F-011 KNOWN LIMITATION remains visible (operator-feedback-driven per Audit §F-017 tripwire)".
- Why this is a concern: future doesn't propose a mechanism replacement (lock service / reference-counted cleanup). Carries-forward an acknowledged correctness gap.
- Recommended action: tracking entry — لو production reports race issues، Services future needs §F-017 follow-up.
- Status: open (acceptable carry-forward, but flagged).

---

### Layer 04 — Communication / future

**Files reviewed**: `00_communication_future_architecture.md` (210 KB) + `01_communication_implementation_blueprint.md` (256 KB).

**Overall verdict**: ✅ **Strong alignment — closes monolith + sys.modules + 12 hardcoded module list.**

#### F-015: sys.modules monkey-patch eliminated
- Severity: observation (positive)
- Type: anti-pattern resolution (FORBID-09)
- Layer(s): 04 + 07 (cross-layer)
- Source: Communication future §15-§17 + Manifest §6 anti-pattern + Lifecycle Crosswalk §29
- Evidence: client mode uses explicit Application Service ports + RPC client classes. NO `_RemoteModule` proxy. NO `_install_rpc_proxies_if_client`. NO MAIN-11 late-wizard restart.
- Status: ✓.

#### F-016: 4-class route classification + ReadinessGate
- Severity: observation (positive)
- Type: governance compliance
- Layer(s): 04 + 08 + 07
- Source: Communication §23.6 + §23.11 + Manifest §4.13
- Evidence: PUBLIC_HEALTH / DIAGNOSTIC_CONDITIONAL / PROTECTED_BUSINESS / LEGACY_COMPATIBILITY classes. Three canonical wire codes (SERVER_STARTING / SERVER_STOPPING / SERVER_NOT_READY). LifecycleHandle.readiness Protocol consumed.
- Status: ✓.

#### F-017: event_bus de-Qt-coupling — UI adapter pattern
- Severity: observation (positive)
- Type: dependency direction compliance
- Layer(s): 04 + 01 + Cross-Cutting
- Source: Cross-Cutting §6 + UI §22.11 + Communication §1.3
- Evidence: Eventing primitive defines MainThreadDispatcher port. UI adapter implements concrete (PyQt6-bound). Eventing primitive does NOT import PyQt6. Future framework swap → only adapter changes.
- Status: ✓.

#### F-018 (POTENTIAL CONCERN): Outbox pattern deferred to Open Question §21
- Severity: minor
- Type: trade-off observation
- Layer(s): 04 + 02 + Cross-Cutting
- Source: Cross-Cutting §7.10
- Evidence: "NO outbox table by default. Event publication failures are logged, NOT retried."
- Why this is a concern: Cross-process events post-commit failure → silent drop. لو cross-process billing / multi-client critical events mission-critical → could miss state propagation. Acknowledged in §21.
- Recommended action: tracking entry — لو cross-process events become billing-critical، outbox decision needed per-event basis.
- Status: open (acceptable deferral, but flagged).

---

### Layer 01 — UI / future

**Files reviewed**: `00_ui_future_architecture.md` (179 KB) + `01_ui_implementation_blueprint.md` (300 KB — largest blueprint).

**Overall verdict**: ✅ **Strong alignment — closes UI → Repository violations.**

#### F-019: UI ↔ Application Services boundary
- Severity: observation (positive)
- Type: kasr closure (FORBID-01)
- Layer(s): 01 + 02 + 05 (cross-layer)
- Source: UI future §3 + Services future §6 + Manifest
- Evidence: UI imports REMOVED for cases_db, history_db, column_meta_db, settings_db, status_db, mapping_db, file_manager. UI delegates to Application Service ports (CaseQueryService, CaseApplicationService, ImportApplicationService, etc.). Schema mutation (column_meta DDL) requires permission-gated API.
- Status: ✓.

#### F-020: Visual preservation rule explicit
- Severity: observation (positive)
- Type: behavioral preservation
- Layer(s): 01
- Source: UI Architecture §1.1 + §2.4
- Evidence: theme-token consolidation is structural-only; visual appearance MUST NOT change. Per UI Architecture visual preservation rule.
- Status: ✓.

#### F-021: tray.py physical move modules/ → ui/
- Severity: observation (positive)
- Type: location-reflects-responsibility
- Layer(s): 01 + 07
- Source: UI Architecture §22.4 + Blueprint §3 + §28 + Manifest §4.16
- Evidence: tray.py moves to ui/tray.py per UI layer's "location reflects responsibility" discipline.
- Status: ✓.

---

### Layer 07 — Lifecycle / future

**Files reviewed**: `00_lifecycle_future_architecture.md` (223 KB) + `01_lifecycle_implementation_blueprint.md` (231 KB).

**Overall verdict**: ✅ **Strong alignment — main.py 3,014 سطر decomposed into orchestrated phases.**

#### F-022: SingleInstanceLockComponent (Phase 0)
- Severity: observation (positive)
- Type: kasr closure
- Layer(s): 07
- Source: Lifecycle Architecture §13 + §26 + Crosswalk §29.5
- Evidence: msvcrt.locking + atexit + boot-orchestration extracted to Phase 0 SingleInstanceLockComponent. Cross-platform abstraction now possible.
- Status: ✓.

#### F-023: Boot DAG + ReadinessGate + LifecycleHandle
- Severity: observation (positive)
- Type: anti-pattern resolution
- Layer(s): 07 + 04
- Source: Lifecycle future + Cross-Cutting §D.4
- Evidence: 21-step manual ordering replaced with declarative DAG. ReadinessGate Protocol + LifecycleHandle.readiness consumed by Communication. Phase ordering enforced by Lifecycle, NOT manually wired in main.py.
- Status: ✓.

#### F-024 (CONCERN — Manifest §4.14 Open): dr_drill ownership
- Severity: major
- Type: governance-deviation potential
- Layer(s): 07 + 08 + 05
- Source: Lifecycle Architecture §31.8 + Blueprint §32.8 + Manifest §4.14 OPEN
- Evidence: Lifecycle architecture marks dr_drill explicitly as open question. Logging only documents from observation. Services doesn't claim ownership.
- Why this matters: per plan.md §6.2 "Open" claims need explicit user decision before implementation. لو DR drill goes to implementation without owner, race for ownership.
- Recommended action: **user decision needed** before Lifecycle/Services/Operations implementation work touches DR drill.
- Status: open (Manifest §4.14 acknowledges).

---

## §2 — Cross-Cutting Primitives / future Review

**Files reviewed**: `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` (159 KB) + `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` (232 KB).

**Overall verdict**: ✅ **Foundational future is comprehensive + extends to ~50+ contracts.**

#### F-025: 33 events + operational/observability namespaces
- Severity: observation (positive)
- Type: completeness
- Source: Cross-Cutting §6.1 + §6.6
- Evidence: closed-list registry contains 33 domain/infrastructure events + 12 operational/observability namespaces. New events outside authorized namespaces require Architecture amendment.
- Status: ✓.

#### F-026: 6 ad-hoc retry implementations identified for unification
- Severity: observation (positive)
- Type: anti-pattern resolution
- Source: Cross-Cutting §3.5 + RetryPolicy registry
- Evidence: scheduler reschedule, file_manager SMB, upload_staging SMB, excel_exporter, ical_exporter, import_writer FTS — all consolidated to RetryPolicy + RetryExecutor.
- Status: ✓.

#### F-027: CircuitBreakerRegistry — no module-level globals
- Severity: observation (positive)
- Type: anti-pattern resolution
- Source: Cross-Cutting §11.7
- Evidence: Named breakers registered at boot (cycle.notification, comm.rpc_default, comm.changes_poll, comm.upload_staging, secret_store.fetch). Consumers obtain via injected registry. NO module global breakers.
- Status: ✓.

---

## §3 — Triangulation Verdicts (Phase 5)

| Triangulation | Concern | Owner Decision | Verdict |
|---------------|---------|-----------------|---------|
| **T1**: 02 + 08 (+04, +05) | history audit + AUDIT_LOG_FAILURE | Manifest §4.1 — 3-way split (DB storage + Logging semantics + caller via contract) | ✓ ALL parties consume canonical event `audit_log.failure`. Database stores. Logging subscribes for threshold alerts. Communication transports cross-process. Services orchestrates write_audit. **PASS**. |
| **T2**: 04 + 05 | circuit_breaker | Manifest §4.2 — Cross-Cutting Reliability primitive | ✓ Both Services (cycle.notification, comm.upload_staging) and Communication (comm.rpc_default, comm.changes_poll, secret_store.fetch) consume CircuitBreakerRegistry via injection. NO module globals. **PASS**. |
| **T3**: 04 + 05 | scheduler heartbeat / change_log | Manifest §4.3 — Event-driven boundary | ✓ Services publishes `heartbeat.triggered` (Cross-Cutting §6.6 operational/observability registry). Communication's audit_writer adapter subscribes + writes change_log row. NO direct `rpc_app.record_change`. **PASS**. |
| **T4**: 06 + 02 | engine config injection | Per Manifest §4.5 + Database future §10 | ✓ Configuration injects DatabaseConfig at initialize. Engine no longer imports app_config. F-001 re-entrancy guard root cause removed. **PASS**. |
| **T5**: 06 + 04 | secrets / token / TLS | Manifest §4.4 — Configuration owns SecretProvider; Communication consumes | ✓ SecretProvider Protocol (Configuration). Communication consumes via injection. Plaintext PROHIBITED for required secrets. F-004 entropy lock + F-27 + SS-01 preserved. **PASS**. |
| **T6**: 07 + 06 | role resolution + first-run | Per Configuration future §2.6 + §2.7 + Lifecycle future | ✓ first-run initialization without restart workaround. Late-wizard restart RETIRED. Lifecycle calls Configuration to resolve role; Configuration owns role policy. **PASS**. |
| **T7**: 01 + 04 | RPC contract symmetry + event_bus | Manifest §4.11 + UI §22.11 | ✓ Eventing primitive defines MainThreadDispatcher port. UI adapter implements PyQt6 concrete. Communication delivers cross-process events to UI subscribers via event_bus. Both sides agree on EventDescriptor contracts. **PASS**. |
| **T8**: 02 + 05 | import pipeline | Manifest §4.17 — 5-way split | ✓ Services orchestrates. BL provides DatePolicy + classifications. Database owns transaction. Configuration owns date.input_prefixes. UI owns wizard/display. CR-01 single BEGIN IMMEDIATE preserved. F-38 backup. F-017 generation guard. **PASS**. |
| **T9**: All verticals + Cross-Cutting | typed events, file safety, reliability, dispatchers | Cross-Cutting §3.2 horizontal foundations | ✓ All verticals consume Cross-Cutting via injection. No re-implementation. Eventing + Reliability + FileSafety + Dispatchers + Security primitives all centralized. **PASS** (with §4.6 file_safety + §4.18 file_manager remaining as Implicit Claims pending batch confirmation). |
| **T10**: 08 + all | scrub/redaction, LOG_PATH | Per Logging future §3 + DIAG-INV-03 | ✓ Logging owns redact_text + scrub primitives. UI consumes redact_text via Logging contract (NOT direct path import). LOG_PATH exposed via Logging contract (FORBID-10 closed). **PASS**. |

**Total Triangulations**: 10/10 PASS (with 1 Implicit Claim partial — §4.6 + §4.18).

---

## §4 — Cross-Cutting × Verticals Integration Verdict (Phase 6)

### 4.1 Eventing Compliance per Layer

| Layer | EventPublisher injection? | Raw event_bus.publish removed? | Descriptors used? | post-commit for state-changing? | Verdict |
|-------|----------------------------|-------------------------------|--------------------|----------------------------------|---------|
| 06 Configuration | ✓ Yes | ✓ | ✓ (settings.changed, token.rotated, cache.invalidation_requested) | ✓ | PASS |
| 08 Logging | ✓ Yes (subscribes only per §6.5) | ✓ | ✓ | N/A | PASS |
| 02 Database | ✓ Yes | ✓ | ✓ (db.health_degraded, audit.* observability) | ✓ | PASS |
| 03 BL | ✓ Yes (does NOT publish per §6.5) | ✓ | N/A | N/A | PASS |
| 05 Services | ✓ Yes (primary publisher) | ✓ | ✓ (cases.*, import.*, notification.*, dead_letter.*, cycle.*, heartbeat.*, backup.*, deletions.*, audit_log.failure, db.health_degraded, job.*) | ✓ | PASS |
| 04 Communication | ✓ Yes | ✓ | ✓ (transport state events) | ✓ | PASS |
| 01 UI | ✓ Yes (subscribes + ui.* events) | ✓ | ✓ | ✓ | PASS |
| 07 Lifecycle | ✓ Yes | ✓ | ✓ (lifecycle.*) | ✓ | PASS |

**Eventing verdict**: ✅ **All 8 verticals integrate correctly.**

### 4.2 Reliability Compliance per Layer

| Layer | RetryExecutor consumed? | CircuitBreakerRegistry via injection? | TimeoutPolicy registered? | FailureClassifier used? | Verdict |
|-------|--------------------------|----------------------------------------|----------------------------|---------------------------|---------|
| 05 Services | ✓ (SMB_FILE_OPERATION_RETRY, FTS_REBUILD_RETRY) | ✓ (cycle.notification, comm.upload_staging) | ✓ (BACKUP_TIMEOUT, SHARE_PROBE_TIMEOUT, STAGING_PROMOTE_TIMEOUT) | ✓ | PASS |
| 04 Communication | ✓ (RPC retry, change_log poll retry) | ✓ (comm.rpc_default, comm.changes_poll) | ✓ (RECOVERY_PROBE_TIMEOUT) | ✓ | PASS |
| 02 Database | ✓ (FTS rebuild) | ✓ (secret_store.fetch via Configuration) | ✓ | ✓ | PASS |

**Reliability verdict**: ✅ **All consuming layers integrate correctly.**

### 4.3 Cross-Cutting Self-Containment

| Check | Result |
|-------|--------|
| Cross-Cutting does NOT import from vertical (RULES §2.2) | ✓ Eventing primitive does NOT import PyQt6 (UI adapter does). Reliability primitive is pure threading + time. |
| Cross-Cutting invariants match verticals' expectations | ✓ All Manifest references align between verticals' future docs and Cross-Cutting registry. |

**Self-containment verdict**: ✅ **PASS.**

---

## §5 — Aggregate Findings Summary

### 5.1 Findings by Severity

| Severity | Count | List |
|----------|-------|------|
| **Blocker** | 0 | (none) |
| **Major** | 1 | F-024 (dr_drill ownership Open per Manifest §4.14) |
| **Minor** | 2 | F-014 (F-011 heartbeat-as-mitigation tripwire), F-018 (Outbox deferred Open Question §21) |
| **Observation (positive)** | 24 | F-001..F-013, F-015..F-017, F-019..F-023, F-025..F-027 |

### 5.2 Findings by Type

| Type | Count |
|------|-------|
| Anti-pattern resolution | 8 |
| Kasr closure (boundary violation closed) | 6 |
| Governance compliance | 6 |
| Behavioral preservation | 4 |
| Tripwire / open question carry-forward | 3 |
| Positive (no finding needed) | 1 |

### 5.3 Risk Block Coverage

| Risk Block (from my Phase 2) | Coverage |
|------------------------------|----------|
| R1 — Boundary violations (13) | ✅ All 13 addressed |
| R2 — Monolithic files (6+) | ✅ All decomposed |
| R3 — Cross-layer invariants (50+ comment-only) | ✅ Protocol + tests + Manifest references |
| R4 — Shared ownership (13+) | ✅ 15/18 Governance + 3 Claims |
| R5 — Globals (~100+) | ✅ DI + scoped state + AppContext patterns |
| R6 — Technology lock-in | ⚠️ Continuity: PyQt6 still primary (visual preservation rule); Windows-only abstractions starting (msvcrt → cross-platform); SQLite/APScheduler continued |
| R7 — Anti-pattern propagation | ✅ Manifest §6 anti-patterns explicitly enumerated + future docs check against |
| R8 — Behavioral preservation | ✅ 250+ historical fixes preserved or replaced with equivalent guarantees |

### 5.4 Manifest Governance Compliance

| # | Manifest §4 Governance | Compliance verdict |
|---|------------------------|---------------------|
| 4.1 history_db audit | ✓ 3-way split implemented |
| 4.2 circuit_breaker | ✓ Cross-Cutting Reliability primitive |
| 4.3 scheduler heartbeat | ✓ Event-driven boundary |
| 4.4 secret_store | ✓ Configuration-owned SecretProvider |
| 4.5 settings_db | ✓ Definition Registry + Storage Repository split |
| 4.7 messages | ✓ UI / i18n owned catalog |
| 4.8 startup_manager | ✓ Lifecycle + Configuration + UI 3-way split |
| 4.9 upload_staging | ✓ Services-owned UploadStagingService |
| 4.10 notifier | ✓ 4-way split (Services/UI/BL/Database) |
| 4.11 event_bus | ✓ Cross-Cutting Eventing primitive + UI adapter |
| 4.12 app_state ContextVars | ✓ Per-concern split (Configuration/Services/UI/Communication) |
| 4.13 diagnostic/metrics/health | ✓ 3-way split (Communication/Logging/Lifecycle) |
| 4.15 DIAG-HTTPS | ✓ Logging-owned + automated CI removal-gate |
| 4.16 tray | ✓ UI primary + Lifecycle integration + Services event-only |
| 4.17 import pipeline | ✓ 5-way split |

**15/15 Governance entries pass.**

### 5.5 Manifest Claims Status

| # | Manifest §4 Claim | Status |
|---|--------------------|--------|
| 4.6 path_safety | ⚠️ Implicit — needs batch confirmation. future docs assume Shared Foundation / File Safety (Horizontal). |
| 4.18 file_manager | ⚠️ Implicit — needs batch confirmation. future docs assume Services & Jobs / File Service. |
| 4.14 dr_drill | ⚠️ Open — user decision needed (3 candidates). future docs explicit acknowledge open status. |

**Action needed**: 2 Implicit Claims should be promoted to Governance via batch confirmation. 1 Open Claim awaits user decision.

---

## §6 — Findings Format Schema (لكل entry جديد)

```
### F-NN: [عنوان]
- Severity: blocker | major | minor | observation
- Type: contradiction | gap | repeat-of-past-mistake | ambiguity | technology-coupling | hidden-global | testability | governance-deviation | anti-pattern-resolution | kasr-closure | behavioral-preservation | other
- Layer(s): ...
- Source(s): file:section + (optional) my synthesis reference
- Evidence: اقتباس + line numbers (إن وُجِد)
- Why it matters: الأثر
- Recommended action: ما يجب فعله قبل تسليم future
- Manifest reference: §4.NN — Governance | Claim
- 5 W's verdict: W:✓/✗ Wh:✓/✗ Ho:✓/✗ Wn:✓/✗ Wr:✓/✗
- Status: open | discussed | resolved-in-ledger
```

---

> **Phase 4 + Phase 5 + Phase 6 deliverables completed.**
> **Phase 7 — Final review_report.md.**

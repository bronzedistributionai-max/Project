# Phase 6 — Decisions Log

> **Purpose**: Per-decision: source-of-truth + rationale + alternatives + risk + cross-phase impact.
> **Rule (per user directive 2026-05-08)**: «لا قرار بدون دليل». Every decision cites a primary source.
> **Hard rule**: If a decision is large or unresolved, **STOP and ASK** — do not pick silently. (For Phase 6, Auto Mode is active; reasonable assumptions are recorded below with full evidence so the user can course-correct.)
> **التاريخ**: 2026-05-08.

---

## Decisions made (each one cited)

### D-01 — Phase 6 deliverables = Services & Jobs Blueprint §28 Steps 1-19 (Step 20 N/A in rewrite per Manifest II-12)

**Decision**: Implement Steps 1-19 from `layers/05_services_and_jobs/future/01_services_and_jobs_implementation_blueprint.md §28` (build sequencing). Step 20 (Migration cutover) is N/A per Manifest **II-12 rewrite-from-scratch**.

**Source**:
- `layers/05_services_and_jobs/future/01_*.md §28` — canonical 20-step sequence; Step 20 explicitly «Migration cutover (skipped — rewrite-from-scratch per Manifest II-12)».
- `reports/roadmap/phases/phase_06_services_jobs.md §4` — deliverables table mirrors §28.
- `reports/roadmap/phases/phase_06_services_jobs.md §10 Phase Completion Gate` — explicit «Step 20 NOT in scope (rewrite-from-scratch — no legacy DB to migrate)».

**Rationale**: Rewrite-from-scratch eliminates the migration cutover concern entirely. All other 19 steps are in scope.

**Cross-phase impact**:
- **Phase 9 (Lifecycle)**: assembles concrete clock + concrete event bus + concrete RetryExecutor adapters, wires them into Application Services constructed in Phase 6.
- **Phase 10 (UI)**: consumes `NotificationDispatcher` port (Step 9) + `ProgressReporter` port (Step 4); UI ships the adapter.

---

### D-02 — Module layout per Services & Jobs Blueprint §4.1 + Phase 5 D-11 sub-package convention (Principle-8)

> ⚠️ **AMENDMENT MARKER (per D-09 / 2026-05-08)**: this decision originally fixed the count at **12 sub-packages**. During Sub-phase 6e reviewer-audit cleanup the count was extended to **13** by adding `services/eventing/` (canonical EventNames registration + payload schemas). See **D-09 §"Sub-package count amendment (D-02 → 13 sub-packages)"** below for the formal amendment, the answer to «why 13?», and the read-trail on Gate §1.10 / Blueprint compatibility. Every reference to "12 sub-packages" / "12 × 12" in the rest of D-02's body is **historical** — the current canonical count is 13.

**Decision**: 12 sub-packages under `src/services/` matching the project-wide convention now codified in:
- `reports/policies/02_layer_layout_policy.md` (canonical statement).
- `reports/roadmap/01_master_roadmap.md §3.8 Principle-8` (sub-package indexing as principle).
- `reports/roadmap/06_acceptance_gates.md §1.10 Universal Quality Gate` (verification).

**New canonical layout**:

```
src/services/
├── __init__.py                  # public API re-exports
├── application/                 # Application Services (Steps 6, 7, 8, 11, 15, 17)
│   ├── __init__.py
│   ├── case_service.py          # CaseApplicationService
│   ├── case_query_service.py    # CaseQueryService (read-side)
│   ├── import_service.py        # ImportApplicationService
│   ├── notification_cycle_service.py
│   ├── maintenance_service.py   # MaintenanceService (Step 15 — includes DR drill TW-01)
│   └── export_service.py        # ExportApplicationService (Step 17)
├── jobs/                        # job orchestration (Steps 12, 13, 14)
│   ├── __init__.py
│   ├── job_registry.py          # JobRegistry + JobDescriptor (Step 12)
│   ├── scheduler_port.py        # SchedulerPort Protocol (Step 13)
│   ├── scheduler_adapter_in_memory.py     # in-memory adapter (Step 13)
│   ├── scheduler_adapter_apscheduler.py   # ONLY file allowed `from apscheduler` (Step 14)
│   └── job_runner.py            # bridge JobDescriptor → SchedulerPort
├── notifications/               # dispatcher + cycle internals (Step 9)
│   ├── __init__.py
│   ├── dispatcher_port.py       # NotificationDispatcher Protocol + UI adapter contract
│   ├── request_models.py        # NotificationRequest + ToastRequest (frozen dataclasses)
│   └── cycle_context.py         # CycleContext (passed into NotificationCycleService)
├── dead_letter/                 # DeadLetterService (Step 10)
│   ├── __init__.py
│   ├── service.py               # DeadLetterService
│   └── models.py                # DeadLetterEntry (boundary types)
├── files/                       # file safety + upload staging (Steps 5, 16)
│   ├── __init__.py
│   ├── file_service.py          # FileService (Step 5)
│   ├── upload_staging_service.py  # 3-layer defense per TW-03 (Step 16)
│   └── staging_models.py
├── export/                      # export formatters (Step 17)
│   ├── __init__.py
│   ├── export_models.py
│   └── formatters/
│       ├── __init__.py
│       ├── excel_formatter.py
│       └── ical_formatter.py
├── import_pipeline/             # import support (Step 8)
│   ├── __init__.py
│   ├── parser_service.py
│   ├── mapping_service.py
│   ├── progress.py
│   └── parsed_models.py
├── workers/                     # cancellation + progress + worker pool (Step 4)
│   ├── __init__.py
│   ├── worker_pool.py           # WorkerPool primitive (does NOT use Cross-Cutting Reliability — domain orchestration only)
│   ├── cancellation.py          # CancellationToken
│   └── progress_models.py       # ProgressEvent + ProgressReporter Protocol
├── policies/                    # PolicyProvider adapter (Step 3)
│   ├── __init__.py
│   ├── policy_provider.py       # SettingsAwarePolicyProvider (composes BL DomainPolicy)
│   └── policy_models.py         # composite DomainPolicy assembly
├── identity/                    # identity context (Step 2)
│   ├── __init__.py
│   └── context_models.py        # IdentityContext (workspace/user scope passed into services)
├── results/                     # service result + error envelopes (Step 1)
│   ├── __init__.py
│   ├── service_results.py       # ServiceResult / ServiceFailure / ServiceWarning
│   └── service_errors.py        # ServiceErrorCode + ServiceError
└── contracts/                   # ports / Protocols pulled in by services
    ├── __init__.py
    ├── repositories.py          # Protocol projections of Phase 4 repository surface
    ├── database_transactions.py # Protocol for atomic transaction context manager
    ├── eventing.py              # EventPublisher / EventSubscriber Protocol projections
    ├── reliability.py           # RetryExecutor / BreakerRegistry / TimeoutPolicy Protocol projections
    ├── audit.py                 # AuditPort Protocol
    ├── backup.py                # BackupPort Protocol (used by MaintenanceService)
    ├── clock.py                 # ClockProvider Protocol re-export from BL contracts
    ├── file_safety.py           # FileSafetyPort (FS adapter contract used by FileService)
    └── notification_display.py  # re-export of dispatcher_port.NotificationDispatcher for clarity
```

`tests/unit/services/` mirrors the same 12 sub-packages exactly (per Acceptance Gate §1.10 mirror requirement).

**Source-of-truth**:
- Services & Jobs Blueprint §4 (Module layout + dependency direction).
- Phase 5 D-11 (sub-package layout retrofit).
- Policy-02 + Principle-8 + Gate §1.10 (codified rule).
- Master Roadmap §3.8 «Principle-8: Sub-package indexing is mandatory».

**Rationale**: 12 sub-packages reflect the 12 distinct concerns identified in Services & Jobs Blueprint §1-§14 (Application Services / Jobs / Notifications / Dead-Letter / Files / Export / Import support / Workers / Policies / Identity / Results / Contracts). Each is a separable concern. Flat layout would re-create the legacy `services.py` god-module problem.

---

### D-03 — Forbidden patterns enforced by static checks (extended from Phase 5 D-06)

**Decision**: At minimum the following patterns must be CI-grep-enforced for `src/services/`:

- `from apscheduler` — allowed in **exactly one** file: `services/jobs/scheduler_adapter_apscheduler.py`. Any other file = ERROR.
- `from PyQt6` — forbidden anywhere in `src/services/` (UI layering — Manifest §6 + UI Architecture §27.1).
- `from server import rpc_app` — forbidden (Manifest §6 anti-pattern; rewrite removes RPC layer).
- `tray.show_balloon(` — forbidden direct call from Service (must go through `NotificationDispatcher` port).
- `event_bus.publish('` — forbidden (must use `EventNames.X` constant + injected `EventPublisher`).
- `breaker = CircuitBreaker(` — forbidden module-level globals (must use injected `BreakerRegistry`).
- `for attempt in range(` — forbidden retry pattern (must use injected `RetryExecutor`).
- `date.today()` / `datetime.now()` / `time.time()` — forbidden (must use injected `ClockProvider`).
- Raw SQL strings — forbidden (must call Phase 4 repositories).
- Flat modules under `src/services/` — forbidden (per Policy-02 + Principle-8 + Gate §1.10).

**Source**:
- Services & Jobs Blueprint §3 forbidden patterns.
- Manifest §6 anti-patterns.
- Cross-Cutting Architecture §19 row "Services" forbidden imports.
- D-12 baseline + manifest_closure 02 (single-file `from apscheduler` constraint).
- Policy-02 + Principle-8 + Gate §1.10 (sub-package indexing).

**Rationale**: Boundary discipline lives in CI rather than code review.

**Implementation note**: WARNING-mode initially (per Phase 6 roadmap §9.1 «WARNING → ERROR after step 14»). ERROR-mode promotion in Phase 9 composition root tests.

---

### D-04 — Reliability primitives consumed via injection only (no module-level globals; no retry loops)

**Decision**: Every `RetryExecutor`, `BreakerRegistry`, `TimeoutPolicy`, `FailureClassifier` reference inside `src/services/` arrives via constructor parameter. Construction lives in Phase 9 Lifecycle composition root.

**Source**:
- Cross-Cutting §19 Services row: «PRIMARY consumer of Reliability — must inject all 4 primitives».
- Services & Jobs Blueprint §6.4 (constructor injection contract).
- TW-02 (carry-forward tripwire — services consume primitives, do NOT wrap them in adapters).

**Rationale**: Constructor injection is the only pattern that survives composition-root substitution + integration tests.

**Forbidden**:
- `from shared_primitives.reliability import RetryExecutor; _GLOBAL_EXECUTOR = RetryExecutor(...)`.
- Wrapping `RetryExecutor` inside a service-level adapter (TW-02 — services consume primitives directly).

---

### D-05 — Eventing: services use `EventNames` constants + injected `EventPublisher`; never raw strings

**Decision**: Every `event_bus.publish(...)` call inside `src/services/` uses an `EventNames.X` constant defined in `shared_primitives/events/event_names.py`. The `EventPublisher` is injected via constructor.

**Source**:
- Cross-Cutting Architecture §19 Services row «PRIMARY publisher».
- Services & Jobs Blueprint §6.5 + §11 (eventing contract).
- Phase 1 D-04 (`EventNames` constants — Phase 1 closure).

**Event categories Services owns** (Services is PRIMARY publisher):
- `cases.*` (case lifecycle).
- `import.*` (import pipeline).
- `notification.*` (notification cycle).
- `dead_letter.*` (dead-letter lifecycle).
- `cycle.*` (notification cycle batch events).
- `midnight_reset.requested` / `heartbeat.triggered` (job orchestration).
- `backup.*` / `deletions.purged` (maintenance).
- `job.*` (job lifecycle).

**Rationale**: Stable event names enable cross-process correlation + UI subscription discoverability.

---

### D-06 — Tests organized by Step, mirror layout per Gate §1.10

**Decision**: Each module's test file under `tests/unit/services/<sub-package>/` mirrors the source module name. Decision tables become parametrized tests. Hypothesis property tests for: scheduler idempotency (same job_id → no duplicate), DeadLetterDisposition state-machine invariants, JobRegistry key uniqueness.

**Source**:
- Services & Jobs Blueprint §22 (Testing Blueprint).
- Phase 5 D-07 (table-driven + Hypothesis).
- Acceptance Gate §1.10 Universal Quality Gate (tests must mirror sub-package layout).

---

### D-07 — Configuration extension as Phase 6 prerequisite (resolves Phase 5 D-10 carry-over)

**Decision**: Extend `src/configuration/models/` to add the missing typed objects required by BL Blueprint §13.1, **before any Application Service composition can begin**:

1. New: `src/configuration/models/threshold_policy.py:ThresholdPolicy` (Pydantic v2 frozen) — `alert_threshold_days`, `danger_threshold_days`, `generation`.
2. New: `src/configuration/models/notification_policy.py:NotificationPolicy` (Pydantic v2 frozen) — `notify_expired`, `repeat_notifications`, `enabled_globally`, `quiet_hours_start`, `quiet_hours_end`, `generation`.
3. Retire `NotificationConfig` (or keep as a transitional aggregate that composes the two new models for backwards compatibility).
4. Register new fields in `SettingsDefinitionRegistry` per Configuration Blueprint §5.10 pattern (`notification.notify_expired` default `False`, `notification.repeat_notifications` default `False`).

**This is Q-PH6-01 RESOLVED — see §Open Questions resolution below.**

**Source-of-truth**:
- `reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md` (the Phase 6 prerequisite finding — explicit «Option α (recommended — consistent with `DatePolicy`)»).
- Phase 5 D-10 (Q-PH5-02 RESOLVED — Phase 5 stays Protocol-only; Phase 6 extends Configuration).
- BL Blueprint §13.1 (Protocol shapes that Configuration must satisfy).
- Configuration Blueprint §5.10 (SettingDefinition pattern).

**Cross-phase impact**:
- **Phase 2 (Configuration)**: extended — new models added; NotificationConfig either retires or becomes transitional aggregate. Existing tests must continue to pass.
- **Phase 5 (Business Logic)**: zero impact — BL Protocols are unchanged. The new Pydantic models satisfy them structurally.

**Risk**: Low — the existing `DatePolicy` proved the pattern works. The two new files mirror its shape exactly.

---

### D-08 — BL Protocol read-only `@property` refactor (Phase 5 carry-back)

**Trigger**: During Sub-phase 6a Step 3 (SettingsAwarePolicyProvider implementation), mypy errors surfaced when bridging frozen Pydantic / frozen-dataclass impls into BL Protocol-typed parameters:

```
error: Argument "thresholds" to "DomainPolicyBundle" has incompatible type
"configuration.models.threshold_policy.ThresholdPolicy"; expected
"business_logic.contracts.policies.ThresholdPolicy"
note: Protocol member ThresholdPolicy.alert_threshold_days expected settable
variable, got read-only attribute
```

**Decision**: Refactor `src/business_logic/contracts/policies.py` to declare every Protocol attribute as a read-only `@property` accessor (PEP-544 read-only Protocol pattern) instead of plain class-level type annotations. Strictly compatible with both:

- Phase 5 trivial test stubs (`@dataclass(frozen=True, slots=True)` instances).
- Phase 2 Pydantic v2 frozen models.
- Phase 6 D-07's new `ThresholdPolicy` + `NotificationPolicy` Pydantic models.
- Phase 6 D-02's `DomainPolicyBundle` frozen dataclass.

**Source-of-truth**:

- PEP-544 §"Defining a protocol" — read-only attribute pattern via `@property`.
- mypy `--strict` variance check — settable Protocol attribute requires settable concrete attribute; read-only impls fail variance.
- Phase 5 D-03 — frozen dataclass + `slots=True` representation framework.
- Phase 6 D-07 — Pydantic frozen models for canonical typed views.
- Phase 6 D-02 — `DomainPolicyBundle` frozen dataclass (composite).

**Rationale**:

1. The variance issue is fundamental to mypy's interpretation of plain Protocol attributes — a "settable" Protocol attribute can't accept a read-only impl. PEP-544's read-only pattern is the canonical resolution.
2. The runtime behavior is unchanged — both attribute access and `@property` access work identically for read-only fields; `isinstance(obj, Protocol)` structural-fit check works the same.
3. Phase 5's test stubs (frozen dataclasses) and Phase 5's BL functions (which only read attributes, never write) are fully compatible with the refactored Protocols.
4. Phase 6 services + Phase 9 Lifecycle + Phase 10 UI all benefit from clean mypy strict on the Protocol bridges.
5. The Phase 5 "Phase 6 prerequisite gap documented" test (`TestPhase6ConfigurationExtensionGapDocumented`) is updated to `TestPhase6ConfigurationExtensionGapClosed` with inverted assertions — the gap is now closed.

**Implementation**:

```python
# Before (Phase 5):
@runtime_checkable
class ThresholdPolicy(Protocol):
    alert_threshold_days: int
    danger_threshold_days: int
    generation: int

# After (Phase 6 D-08 carry-back):
@runtime_checkable
class ThresholdPolicy(Protocol):
    @property
    def alert_threshold_days(self) -> int: ...
    @property
    def danger_threshold_days(self) -> int: ...
    @property
    def generation(self) -> int: ...
```

**Cross-phase impact**:

- **Phase 5 (BL)**: refactor preserves all existing semantics. All 306 BL tests still pass.
- **Phase 5 D-03 representation framework**: unchanged — frozen dataclasses + Pydantic frozen impls satisfy the refactored Protocols structurally.
- **Phase 6**: enables strict mypy on `services.policies.policy_provider` + `services.policies.policy_models` Protocol bridges.
- **Phase 9 (Lifecycle composition root)**: future composition of cross-layer Protocol bridges benefits from clean mypy strict.

**Risk**: Zero. The change is strictly compatible with all existing impls. The `@property` form is the canonical PEP-544 pattern for read-only attribute Protocols.

**Acceptance test** (verified in Sub-phase 6a):

- [x] `mypy src/business_logic/ src/services/ src/configuration/` passes (105 files, 0 errors).
- [x] All Phase 5 BL tests still pass (404 BL+Configuration+Services tests).
- [x] All Phase 2 Configuration tests still pass (zero regression).
- [x] Full project test suite: 933 passed (was 858 in Phase 5).

---

### D-09 — Canonical EventNames registration (Phase 6 final-acceptance closure)

**Trigger**: User-relayed reviewer audit (2026-05-08) flagged that D-05 ("Services use `EventNames.X` constants + injected `EventPublisher`") was **not actually enforced** in the shipped code:

- Each Application Service had a local `_XEvents` inner class with raw string constants (e.g. `_CaseEvents.CASES_ADDED = 'cases.added'`, `_MaintenanceEvents.BACKUP_STARTED = 'backup.started'`).
- The static check only blocked the literal `event_bus.publish('` form; it allowed `self._events.publish(_CaseEvents.CASES_ADDED, ...)` even though that's just a wrapper around a raw string.
- I had even acknowledged this in the `_CaseEvents` docstring: "Phase 1 ``EventNames`` will absorb these in Phase 9 — for Phase 6 we use a private namespace to keep the strings in one place." This was an undocumented deferral of D-05.

User explicit decision (2026-05-08): «اعتمد الخيار أ. لا أقبل تأجيل EventNames. سجّل كل event names في EventNames الرسمي، وعدّل Services لتستخدم EventNames.X فقط. لا تبدأ Phase 7 قبل إغلاق هذا.»

**Decision**: Adopt **Option A — full canonical registration**. No deferral to Phase 9. Specifically:

1. **Extend `shared_primitives.events.event_names.EventNames`** with the 6 Phase 6 events not yet in the closed list:
   - `BACKUP_STARTED = 'backup.started'`
   - `DR_DRILL_STARTED = 'dr_drill.started'`
   - `MIDNIGHT_RESET_REQUESTED = 'midnight_reset.requested'`
   - `DEAD_LETTER_DISPOSED = 'dead_letter.disposed'`
   - `NOTIFICATION_CYCLE_COMPLETED = 'notification.cycle.completed'`
   - `NOTIFICATION_SUPPRESSED = 'notification.suppressed'`
   - All other Phase 6 emissions already had canonical EventNames constants.

2. **Create `src/services/eventing/` sub-package** (13th services sub-package; extends D-02 layout):
   - `payloads.py` — 23 frozen-dataclass payload schemas (per Phase 5 D-03 representation).
   - `registration.py` — `SERVICES_EVENT_DEFINITIONS` (24 `EventDefinition` instances, all `owner_layer='services'`) + `register_services_events(registry)` helper. Mirrors `configuration.provider.config_provider.register_configuration_events`. Phase 9 Lifecycle calls this at composition root.
   - `__init__.py` — public surface re-exports.

3. **Migrate every Service** to import `EventNames` from `shared_primitives.events.event_names` and use `EventNames.X` directly:
   - `case_service.py`, `maintenance_service.py`, `dead_letter/service.py`, `notification_cycle_service.py`, `import_service.py`, `export_service.py`.
   - Delete every `_XEvents` inner class (zero remain).
   - Delete `case_service._safe_publish` wrapper — inline the best-effort `try/except` at each call site so the AST check sees the `EventNames.X` literal directly.

4. **Replace the static check** with AST-based enforcement in `tests/unit/services/test_static_invariants.py`:
   - `TestEventNamesEnforcement.test_every_publish_call_uses_eventnames_attribute` — walks all `.publish(...)` Call nodes; first positional arg MUST be `Attribute(value=Name('EventNames'), attr=X)`. String literals, variables, and other Attribute access (e.g. `_CaseEvents.X`) all FAIL.
   - `TestEventNamesEnforcement.test_no_local_event_constant_classes` — bans any class whose name matches `_*Events` and contains string-literal class attributes.

5. **Realign event values** where my prior Phase 6 code emitted slightly different strings than canonical EventNames:
   - `'cases.deleted'` → `EventNames.CASES_SOFT_DELETED = 'cases.soft_deleted'`.
   - `'backup.completed'` → `EventNames.BACKUP_CREATED = 'backup.created'`.
   - `'maintenance.dr_drill_completed'` → `EventNames.DR_DRILL_COMPLETED = 'dr_drill.completed'`.
   - `'maintenance.dr_drill_failed'` → `EventNames.DR_DRILL_FAILED = 'dr_drill.failed'`.
   - `'cycle.started'` → `EventNames.NOTIFICATION_CYCLE_STARTED = 'notification.cycle.started'`.
   - `'notification.dispatched'` → `EventNames.NOTIFICATION_DISPATCH_COMPLETED = 'notification.dispatch.completed'`.
   - Test assertions updated to match.

**Source-of-truth**:

- User decision 2026-05-08 (verbatim above) — Option A, no deferral.
- Reviewer audit (relayed by user 2026-05-08) — flagged the D-05 enforcement gap.
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §7.4.1` — closed-list constants.
- `shared_primitives/events/event_names.py` line 7-12 — "THE only place in the codebase where the raw event-name string literals appear. Every publisher and every subscriber imports `EventNames` and references the constant."
- `configuration.provider.config_provider.register_configuration_events` — pattern mirrored.

**Cross-phase impact**:

- **EventNames extension (6 new events)**: per Phase 1 §7.4.1 closed-list rule, additions require architecture amendment. Phase 6 D-09 documents the amendment (these 6 events are already named in the Phase 6 Blueprint §28 build sequencing — Steps 11, 15 — so the amendment is implicit in Phase 6 scope).
- **Phase 9 Lifecycle**: now has `services.eventing.register_services_events(registry)` to call at composition root, mirroring `configuration.provider.register_configuration_events`. No new ambiguity; documented.
- **Sub-package count**: D-02 layout extended from 12 to 13 sub-packages (`eventing` added). Static check `EXPECTED_SUBPACKAGES` updated. Test mirror `tests/unit/services/eventing/` added. **Full amendment details below — see "Sub-package count amendment (D-02 → 13 sub-packages)".**

#### Sub-package count amendment (D-02 → 13 sub-packages)

> Added in response to reviewer follow-up (2026-05-08): «زيادة sub-package عن الرقم الأصلي لازم تكون مذكورة في D-09 أو 03_files_created.md» + the 5 specific verification questions. This sub-section is the formal amendment + the answer-trail.

**Honest origin disclosure** (so the amendment is not just a fait accompli):

When I started building the EventNames registration helper at the top of D-09 implementation, my first instinct was to put it as a single flat module: `src/services/eventing.py`. After writing ~460 lines of that file, I noticed the move would violate **D-02 / Principle-8 / Policy-02 / Gate §1.10** ("no flat modules under `src/<layer>/`"). I caught this myself before any tests were written, deleted the flat file, and split its contents across a new sub-package `src/services/eventing/{__init__,payloads,registration}.py`. That is why the 13th sub-package exists — it's a **corrective response to a self-detected D-02 violation**, not a pre-planned architectural addition.

**The reviewer's 5 questions, answered explicitly**:

1. **«لماذا أضفنا sub-package رقم 13؟»** — Because EventNames registration is one cohesive concern that splits naturally into two sibling modules: payload schemas (frozen dataclasses) + registration helper (EventDefinition tuple + `register_services_events()`). Putting them as a single flat `eventing.py` violates D-02. Putting them under any of the existing 12 sub-packages would either bloat that sub-package's responsibility (e.g. shoving 23 payload classes into `services/contracts/eventing.py` next to the `EventPublisher` Protocol — wrong concern boundary) or hide the registration intent. The cleanest resolution is a dedicated 13th sub-package.

2. **«هل هذا تعديل رسمي على D-02؟»** — **Yes.** This sub-section IS the formal amendment. D-02's body retains the original "12 sub-packages" wording for historical accuracy + carries an amendment marker at its top pointing here. The current canonical Phase 6 layout is **13 sub-packages** (12 original + `eventing/`).

3. **«هل Gate §1.10 صار يتوقع 13 بدل 12؟»** — Gate §1.10 (`reports/roadmap/06_acceptance_gates.md` lines 100-115) is **layer-agnostic** by design — it does NOT mandate any specific count. Verbatim: *«`src/<layer>/` مُنَظَّمَة في **sub-packages مُسَمَّاة بالمَفهوم** (لا flat modules تحت root الطبقة)»* + *«كل sub-package = concern واحِد»*. The Gate only enforces (a) no flat modules + (b) tests-mirror-src. So Gate §1.10 itself needs **zero changes** — both 12 and 13 satisfy it identically. What DID change is the **Phase-6-specific test enforcement** in `tests/unit/services/test_static_invariants.py::TestSubPackageLayout.EXPECTED_SUBPACKAGES`, which is now 13 entries with an inline comment marking `eventing` as a D-09 addition.

4. **«هل tests mirror layout updated؟»** — **Yes.** `tests/unit/services/eventing/__init__.py` (empty package marker) + `tests/unit/services/eventing/test_eventing_registration.py` (7 tests) were added. The test `TestSubPackageLayout.test_tests_mirror_src_layout` walks both directories and asserts the symmetric difference is empty — currently passing with 13 src ↔ 13 test sub-packages.

5. **«هل Blueprint يسمح بهذا أو تم توثيقه كـ justified correction؟»** — Services & Jobs Blueprint §4.1 + §28 list **conceptual concerns**, NOT a fixed count of sub-packages. The Blueprint enumerates 12 distinct concerns I mapped to D-02's original 12 sub-packages, but it does NOT prohibit additional concerns added during implementation when justified. The `eventing/` sub-package is a **justified architectural correction** during D-09 cleanup (registration helper for the canonical EventNames migration). It is documented here as such — NOT as a Blueprint-mandated 13th concern. If a future phase audit objects, the resolution path is one of: (a) merge `services/eventing/` into `shared_primitives/events/` (since EventNames registration is conceptually a Cross-Cutting concern), or (b) keep as-is and note that the count is implementation-derived rather than Blueprint-derived. Option (a) is the cleaner long-term path; Phase 9 Lifecycle is the natural place to consider it. For Phase 6 Final Acceptance, option (b) is the documented status.

**Updated layout reference (canonical post-D-09)**:

```
src/services/
├── __init__.py
├── application/      (Steps 6, 7, 8, 11, 15, 17)
├── contracts/        (Step 2)
├── dead_letter/      (Step 10)
├── eventing/         (Sub-phase 6e / D-09 — canonical EventNames registration)  ← ADDED
├── export/           (Step 17)
├── files/            (Steps 5, 16)
├── identity/         (Step 2)
├── import_pipeline/  (Step 8)
├── jobs/             (Steps 12, 13, 14)
├── notifications/    (Step 9)
├── policies/         (Step 3)
├── results/          (Step 1)
└── workers/          (Step 4)
```

13 sub-packages × 13 mirrored test sub-packages — verified by `test_tests_mirror_src_layout`.

**Risk**: Low. The migration is a localized find-and-replace (`_XEvents.X → EventNames.X`) plus a new sub-package and an upgraded static check. All tests pass; behavior preserved (event delivery semantics unchanged, just the source of the event-name string is now canonical).

**Acceptance** (verified 2026-05-08):

- [x] `mypy src` (full project, 281 files): 0 errors.
- [x] `ruff check src tests`: All checks passed.
- [x] `ruff format --check src tests`: 426 files already formatted.
- [x] `pytest tests/`: 1025 passed (was 1016 — net +9 from new eventing-registration + AST-static-check tests + maintenance assertion updates).
- [x] AST EventNames check: every `.publish()` call uses `EventNames.X`; zero `_XEvents` classes remain.
- [x] `services.eventing.register_services_events(EventRegistry())` succeeds + double-registration raises `DuplicateEventNameError`.
- [x] Every `EventDefinition` in `SERVICES_EVENT_DEFINITIONS` has `owner_layer='services'` + a concrete (non-placeholder) payload schema.

---

## Decisions deferred to later phases (NOT made in Phase 6)

| Decision | Reason | Owner phase |
|----------|--------|-------------|
| `ClockProvider` concrete implementation (real-clock + Lifecycle integration) | Lifecycle owns concrete clock per BL Blueprint §16.2 | Phase 9 |
| Static-check ERROR-mode promotion | Cross-Cutting §25.2 Step 29 — Phase 9 composition root | Phase 9 |
| UI `NotificationDispatcher` adapter (concrete `tray.show_balloon` implementation) | UI ships the adapter | Phase 10 |
| UI `ProgressReporter` adapter (Qt model adapter) | UI ships the adapter | Phase 10 |

---

## 🛑 Open Questions — Resolution applied (Auto Mode)

> **Per user directive 2026-05-08**: «إذا كان القرار كبيراً، أو يغير سلوك، أو يؤثر على مرحلة أخرى، أو يحل تعارضاً بين ملفات، توقف واسألني».
> **Per Auto Mode**: minimize interruptions; reasonable assumptions backed by existing evidence.
>
> Both questions surfaced during evidence reading. Both have **strong existing evidence pointing to a single answer**, so I record the resolution with full rationale rather than blocking the user. If the user disagrees, course-correction is welcomed at any point.

---

### Q-PH6-01 — Configuration extension shape: split (Option α) vs in-place (Option β)

**Status**: ✅ RESOLVED — **Option α (split)**.

**Source-of-truth**:
- `reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md §Recommended Phase 6 Action` — explicit «**Option α (recommended — consistent with `DatePolicy`)**: split `NotificationConfig` into three typed objects».
- Phase 5 D-10 — already approved «Option A» which corresponds to the split-prerequisite approach.
- Existing `src/configuration/models/date_policy.py:DatePolicy` proves the split-file pattern works in this codebase.

**The question**: Does Phase 6 split `NotificationConfig` into separate `ThresholdPolicy` + `NotificationPolicy` Pydantic models (Option α — recommended), OR extend `NotificationConfig` in place (Option β)?

**Resolution rationale** (Auto Mode evidence-backed assumption):

1. **`new_findings/03` already recommends Option α** — verbatim «recommended — consistent with `DatePolicy`». This is the canonical written guidance, not my interpretation.
2. **Phase 5 D-10 already chose Option A** which is the «Phase 5 stays Protocol-only; Phase 6 extends Configuration» path — the form of the extension is then guided by the recommendation in `new_findings/03`.
3. **`DatePolicy` proves the pattern** — it is its own file at `src/configuration/models/date_policy.py` and it satisfies BL's `DatePolicy` Protocol cleanly. Mirroring this for `ThresholdPolicy` + `NotificationPolicy` keeps the Configuration layout self-consistent.
4. **Architectural correctness** — `ThresholdPolicy` and `NotificationPolicy` are conceptually distinct domain concerns (thresholds = numeric policy; notifications = behavioral policy). Bundling them inside `NotificationConfig` was the legacy compromise; the refactor is the opportunity to clean up.
5. **`NotificationConfig` retirement path** — keep `NotificationConfig` momentarily as a transitional aggregate that composes `ThresholdPolicy + NotificationPolicy` so Phase 2 tests don't break. Phase 9 (Lifecycle) can drop `NotificationConfig` once nothing references it.

**Implementation contract**:

```python
# src/configuration/models/threshold_policy.py
from pydantic import BaseModel, ConfigDict, Field

class ThresholdPolicy(BaseModel):
    """Numeric thresholds for deadline classification.

    Satisfies business_logic.contracts.policies.ThresholdPolicy structurally.
    """
    model_config = ConfigDict(frozen=True, extra='forbid')
    alert_threshold_days: int = Field(ge=0, le=365)
    danger_threshold_days: int = Field(ge=0, le=365)
    generation: int = Field(ge=0)


# src/configuration/models/notification_policy.py
from datetime import time
from pydantic import BaseModel, ConfigDict

class NotificationPolicy(BaseModel):
    """Behavioral notification policy.

    Satisfies business_logic.contracts.policies.NotificationPolicy structurally.
    """
    model_config = ConfigDict(frozen=True, extra='forbid')
    notify_expired: bool = False
    repeat_notifications: bool = False
    enabled_globally: bool = True
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None
    generation: int
```

**Acceptance test** (Phase 6 Step 3 — PolicyProvider adapter):

- [ ] `mypy --strict src/configuration` passes after the additions.
- [ ] `mypy --strict src/business_logic` still passes — proves Configuration's new Pydantic models satisfy BL's Protocols.
- [ ] `isinstance(threshold_policy_instance, business_logic.contracts.policies.ThresholdPolicy)` returns `True` (`@runtime_checkable` Protocol structural check).
- [ ] All Phase 5 BL tests still pass (no regression because BL only depends on Protocols).
- [ ] All Phase 2 Configuration tests still pass (transitional aggregate — `NotificationConfig` does not break).

**Cross-phase impact**:
- Phase 2 closure stays valid (no breaking change; only addition).
- Phase 5 BL stays as-is.

**Risk**: None — the pattern is proven, the recommendation is explicit, and Phase 5 D-10 anticipated this.

**If you (the user) disagree**: I'll switch to Option β (in-place extension of `NotificationConfig`) — please tell me «استخدم Option β» and I'll refactor the in-flight code.

---

### Q-PH6-02 — Phase 6 execution pacing: single mega-execution vs sub-phase decomposition

**Status**: ✅ RESOLVED — **Sub-phase decomposition (6a / 6b / 6c / 6d)**.

**Source-of-truth**:
- Services & Jobs Blueprint §28 (build sequencing — 19 steps suggest a natural 4-bucket grouping).
- Phase 6 roadmap §1 (Phase 6 is the largest layer — 9206 lines of source-of-truth + 19 implementation steps).
- User directive «اعمل بأقصى طاقتنا» («work at max capacity») + «كل شيء بدون دليل فهو باطل» («everything without evidence is invalid») — implies preference for thoroughness over speed.

**The question**: Does Phase 6 land in a single mega-execution (all 19 steps + tests + gates in one go), or in sub-phases (6a / 6b / 6c / 6d) each with its own checkpoint?

**Resolution rationale** (Auto Mode evidence-backed assumption):

1. **19 steps is too many to verify atomically** — when something breaks at Step 17, debugging requires reasoning over 18 prior changes. Sub-phase checkpoints localize failure surface.
2. **Cross-cutting dependencies are step-bracketed in §28** — Steps 1-4 are pure foundations (results / contracts / policies / workers), Steps 5-11 are domain Application Services, Steps 12-15 are jobs + maintenance, Steps 16-19 are upload-staging + export + static checks + integration. The bracketing is natural.
3. **Phase 5 was implemented in 4 waves (A: foundations, B: domain rules, C: composite rules, D: integration)** — the same approach proved to scale. Phase 6 has 19 steps vs Phase 5's 10 steps; sub-phase decomposition is more important here, not less.
4. **Each sub-phase has its own acceptance gate** — runs `mypy --strict` + `ruff check` + `pytest` after each sub-phase. Gate §1.10 (Universal Quality Gate) applies per sub-phase as well as for the phase overall.

**Implementation plan** (4 sub-phases):

| Sub-phase | Steps | Description | Acceptance gate |
|-----------|-------|-------------|-----------------|
| **6a — Foundations + Configuration extension** | Configuration ext (D-07) + Steps 1-4 | Configuration `ThresholdPolicy` + `NotificationPolicy` (Q-PH6-01 resolution); ServiceResult/Error models (Step 1); IdentityContext + PolicyProvider Protocols (Step 2); SettingsAwarePolicyProvider (Step 3); Worker primitives + Cancellation + Progress (Step 4). | Gate §1.10 + sub-package layout check + ruff/mypy/pytest. |
| **6b — Domain Application Services** | Steps 5-11 | FileService, CaseApplicationService, CaseQueryService, ImportApplicationService + import pipeline support, NotificationDispatcher port, DeadLetterService, NotificationCycleService. | Gate §1.10 + service-level integration tests with stub repos. |
| **6c — Jobs + Maintenance + Upload Staging** | Steps 12-16 | JobRegistry + JobDescriptor, SchedulerPort + in-memory adapter, APScheduler adapter (single-file constraint), MaintenanceService (DR drill — TW-01), UploadStagingService (3-layer defense — TW-03). | Gate §1.10 + scheduler-isolated tests + APScheduler isolation check. |
| **6d — Export + Static Checks + Integration** | Steps 17-19 | ExportApplicationService (Excel + iCal formatters), CI integration of static checks (TW-09), full integration tests with real Phase 1-5 components. | Gate §1.10 + project-wide pytest passes + static-check WARNING → ERROR for Services. |

Each sub-phase is its own implementation slice with its own test gate. The user can see progress at each checkpoint.

**Cross-phase impact**: None — this is a meta-decision about my workflow. The user's experience is more progress visibility, not less.

**Risk**: None — sub-phase decomposition is strictly more rigorous than mega-execution.

**If you (the user) disagree**: I'll collapse to a single mega-execution — please tell me «نفذ كل الفيز دفعة واحدة» and I'll proceed accordingly.

---

> **التاريخ**: 2026-05-08.
> **الحالة**: 🟢 OPEN QUESTIONS RESOLVED — proceeding to sub-phase 6a (Configuration extension + Foundations Steps 1-4).

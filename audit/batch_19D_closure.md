# Batch 19D — FC-0005 Raw Event-Name Strings Cleanup

> **Date**: 2026-05-07
> **Driver**: External-auditor finding **FC-0005** — Cross-Cutting Implementation Blueprint §3.3 forbids raw event-name string literals at publisher / subscriber call sites and declares a CI static check (`tests/static/primitives/test_no_raw_event_strings.py`). But Communication blueprint + Logging blueprint contain raw event-name string literals in copyable code examples, plus the Cross-Cutting Blueprint itself + Database blueprint contain similar examples. An implementer copying these would fail the approved CI checks.
> **Verification source**: `audit/external_auditor_comparison.md` (FC-0005 accepted as a real BLOCKER finding I missed in the Final Readiness Gate).
> **Resolution model selected**: **Author canonical `EventNames` symbolic-constants module + class (Cross-Cutting Blueprint §7.4.1) + replace all raw event-name strings in code-block call examples with `EventNames.X` references.** Anti-pattern markers, migration descriptions, CI-grep static-check descriptions, and pure-prose markdown documentation are preserved as-is — they describe forbidden / legacy behavior, not canonical guidance.

---

## 1. Why FC-0005 was a real BLOCKER

Cross-Cutting Implementation Blueprint §3.3 (canonical rule):
> "**No raw event names outside event definitions** — Event names are closed-list constants in `shared_primitives/events/event_registry.py`. Publishers + subscribers reference symbolic constants, never string literals. AST + grep CI: zero `event_bus.publish('STRING')` raw calls. Acceptance test: `tests/static/primitives/test_no_raw_event_strings.py`."

But the rule was authored without:
1. An authoritative module shape declaring what the "symbolic constants" look like (no `event_names.py` or `EventNames` class declared).
2. A canonical usage example showing publishers / subscribers consuming the constants.

As a result, every layer's blueprint that needed to show a publish/subscribe example reverted to raw string literals. The auditor flagged 4 specific BLOCKER violations:
- Communication blueprint line 3550: `event_name='lifecycle.readiness_gate.rejected'` in a `_event_publisher.publish(...)` call.
- Logging blueprint line 3599: `subscribe('dr_drill.completed', ...)`.
- Logging blueprint line 3603: `subscribe('dr_drill.failed', ...)`.
- Logging blueprint line 3607: `subscribe('dr_drill.no_backup', ...)`.

A sweep across allowed files revealed three additional code-block violations the auditor didn't flag but which fall under the same rule:
- Cross-Cutting Blueprint line 1431: `publish_after_commit(event_name='cases.added', ...)` in §11.3's canonical example.
- Database blueprint line 361: `publish_after_commit(event_name='cases.updated', ...)` in §3 example.
- Database blueprint line 745: `publish_after_commit(event_name='cases.updated', ...)` in §6 example.

**The implementer harm** (why it's a BLOCKER, not a doc nit): if an AI rewrite or human implementer follows the Cross-Cutting Blueprint's own §11.3 example or any of the layer-blueprint examples literally, they will write raw-string call sites, then fail the approved CI checks (`test_no_raw_event_strings.py`). The "canonical" example violates the canonical rule. Without a canonical alternative (an `EventNames` module), there's no way to write a passing example.

---

## 2. Resolution model — selected

**Author the canonical `EventNames` symbolic-constants module** + replace all raw event-name strings in code-block call examples.

### 2.1 The canonical module

**Location**: `Code/shared_primitives/events/event_names.py`.

**Shape**: a single `EventNames` class with class-level `UPPER_SNAKE_CASE` string constants. One constant per closed-list event_name in §7.4. The string literal for each event_name appears in **exactly one place**: as the value of a constant in `event_names.py`. All other code references the constant.

**Usage at publishers**:
```python
from shared_primitives.events import EventNames

event_publisher.publish(
    event_name=EventNames.CASES_ADDED,
    payload=CasesAddedEvent(...),
)
```

**Usage at subscribers**:
```python
from shared_primitives.events import EventNames

self._sub_completed = self._events.subscribe(
    event_descriptors=(EventNames.DR_DRILL_COMPLETED,),
    handler=self._on_completed,
    owner=self,
)
```

**Usage at registry** (the only place that pairs the constant with the EventDefinition):
```python
# Code/shared_primitives/events/event_registry.py
from shared_primitives.events.event_names import EventNames

CASES_ADDED_DEF = EventDefinition(
    event_name=EventNames.CASES_ADDED,
    payload_schema=CasesAddedEvent,
    ...
)
```

### 2.2 Static-check enforcement (tightened post-19D review — closed allow-list)

Per Cross-Cutting Implementation Blueprint §3.3 + §7.4.1 (sharpened by this batch):

**Closed allow-list** — raw event-name string literals matching the closed-list pattern are permitted ONLY in:
- `Code/shared_primitives/events/event_names.py` — the canonical home (where the `EventNames.X` constants are assigned their values).
- `Code/shared_primitives/events/compatibility/legacy_event_bus_adapter.py` — legacy translation path (removal-gated per Cross-Cutting Blueprint §22; required during migration to translate legacy raw-string `event_bus.publish('cases.added')` calls into the new typed Eventing primitive).

**`event_registry.py` is NOT on the allow-list.** It MUST reference `EventNames.X` when constructing `EventDefinition` instances. The single-source-of-truth invariant is: the literal for each event name appears in **exactly one place** — `event_names.py` — and the registry imports the constant.

**Two CI tests enforce the allow-list** — both build-blocking:

1. `tests/static/primitives/test_no_raw_event_strings.py`:
   - **Regex grep** across `Code/**/*.py` (excluding ONLY the 2 allow-listed files above) for string literals matching the closed-list event-name pattern. Any match outside the allow-list fails CI.
   - **AST guard**: any `publish(...)` / `publish_after_commit(...)` / `subscribe(...)` call whose `event_name=` / `event_descriptors=` / first positional argument is a `Constant(str)` AST node fails CI; the argument MUST be an `Attribute` node referencing `EventNames.<CONSTANT>`.

2. `tests/static/primitives/test_event_registry_uses_event_names_constants.py`:
   - **AST guard targeted at `event_registry.py`**: any `EventDefinition(...)` call whose `event_name=` argument is a `Constant(str)` fails CI; MUST be an `Attribute` node referencing `EventNames.<CONSTANT>`. This test exists because `event_registry.py` is the most-tempting place for an implementer to "just put the literal here" — the targeted test prevents that drift even if the broader regex ever loosens.

**Why the tightening matters**: an earlier (pre-tightening) draft of §7.4.1 listed `event_registry.py` on the broader regex allow-list. That created a loophole — an implementer could write `EventDefinition(event_name='cases.added', ...)` directly in the registry and the regex check would not catch it. The single-source-of-truth invariant ("literal appears in exactly one place") would silently break. Removing `event_registry.py` from the allow-list + adding the targeted AST guard closes this loophole.

### 2.3 Why this resolution is correct

- **Honors the existing API**: `EventPublisher.publish(event_name: str, ...)` and `EventSubscriber.subscribe(event_descriptors: tuple[str, ...], ...)` already take strings; constants are strings. No API change.
- **Honors the §7.4 closed list**: constants are directly derived from §7.4's bullet-listed event names. Adding/removing requires the same architecture-amendment gate.
- **Single source of truth**: the literal appears exactly once. Implementer doesn't have to know which copy is canonical.
- **Static-check enforceable**: regex + AST guard with explicit allow-list of where literals may appear.
- **Aligns with existing Services-blueprint convention** (line 128 of Services blueprint already showed `publisher.publish(CASES_ADDED_EVENT)` as the canonical alternative; this batch makes the convention authoritative and renames the constant to `EventNames.CASES_ADDED` for namespacing).
- **Distinguishes from Logging's LogRecord taxonomy**: the closing note in §7.4.1 clarifies that log-record names mirroring Eventing event names should reuse the same constant; log-record-only names live in a Logging-owned constants module (out of scope for FC-0005).

### 2.4 Alternatives considered (and rejected)

- **Module-level constants instead of `EventNames` class** (e.g., `CASES_ADDED = 'cases.added'` at module level) — rejected: less namespacing; harder for IDE autocomplete; clutters module-level namespace. Class-level constants are the cleaner Python idiom for closed-list enums.
- **`Enum` class instead of plain class with class-level strings** — rejected: enums require `EventNames.CASES_ADDED.value` to get the string at call sites; ugly. Class-level string constants give `EventNames.CASES_ADDED` directly.
- **Reference `EventDefinition` instances instead of name strings** (e.g., `publisher.publish(CASES_ADDED_DEF, payload)`) — rejected: would require API change (publish/subscribe signatures take strings, not definitions); and the mental model of "publish to a name" is well-established. Definitions are constructed FROM names + schemas + ownership; they are not the canonical name surface.
- **Sweep all `event_name='X'` in Logging/Lifecycle markdown prose to use `EventNames.X` notation** — rejected: those are pure markdown descriptions of what gets logged (LogRecord field values), not code call sites. They're not at risk of being copied as code. Editing them risks introducing inconsistencies and would expand scope beyond the §3.3 forbid.

---

## 3. What Batch 19D Did

### 3.1 Cross-Cutting Implementation Blueprint — canonical pattern authored + own examples fixed

| Section / line | Edit |
|----------------|------|
| §3.3 (lines 196-204) | Updated rule wording to reference `EventNames` class explicitly + show canonical usage + sharpen the CI-grep + AST guard description + cite §7.4.1 as authoritative module shape + cite FC-0005 as reconciliation source. |
| **NEW §7.4.1** (~140 lines, between §7.4 and §7.5) | Authored: canonical `EventNames` class (closed-list constants for ~50 event names spanning Cases / Import / Export / Jobs / Notifications / Lifecycle / DR drill / Database+audit+health / Configuration / Communication / Reliability observability / Eventing observability / Backup / Heartbeat). Includes module location, class shape, usage examples for publishers + subscribers + registry, static-check enforcement description, forbidden-patterns list, and a closing note distinguishing Eventing event names from Logging's LogRecord taxonomy (with mirror-events directive: same constant should be reused at log-emit call sites). |
| §11.3 example (lines 1426-1436) | Replaced raw string with `EventNames.CASES_ADDED`. Added `from shared_primitives.events import EventNames` import in the example. |

### 3.2 Database Implementation Blueprint — code examples fixed

| Section / line | Edit |
|----------------|------|
| §3 example (lines 360-365) | `event_name='cases.updated'` → `event_name=EventNames.CASES_UPDATED` + clarifying comment citing §7.4.1. |
| §6 example (lines 744-753) | Same. |

### 3.3 Communication Implementation Blueprint — code example fixed

| Section / line | Edit |
|----------------|------|
| §32 example (lines 3550-3556) | `event_name='lifecycle.readiness_gate.rejected'` → `event_name=EventNames.LIFECYCLE_READINESS_GATE_REJECTED` + clarifying comment citing §7.4.1 / §3.3. |

### 3.4 Logging & Diagnostics Implementation Blueprint — DrObserver code examples fixed

| Section / line | Edit |
|----------------|------|
| §24.2 DrObserver.start (lines 3599-3624) | Replaced 3 `subscribe('dr_drill.X', handler)` raw-string calls with `subscribe(event_descriptors=(EventNames.DR_DRILL_X,), handler=..., owner=self)` per the canonical API signature. Added `from shared_primitives.events import EventNames` import. Added class-level docstring noting the symbolic-constants pattern. |
| §24.2 DrObserver._on_completed (lines 3626-3636) | Replaced `_logger.info('dr_drill.completed', extra={'event_name': 'dr_drill.completed', ...})` with `_logger.info(EventNames.DR_DRILL_COMPLETED, extra={'event_name': EventNames.DR_DRILL_COMPLETED, ...})` per the §7.4.1 closing note (LogRecord event_name mirrors Eventing event_name → reuse the same constant). |

---

## 4. What Batch 19D Did NOT Do

### 4.1 Categories preserved as-is

- **Anti-pattern markers** (e.g., `❌ Direct event_bus.publish('cases.soft_deleted', ...)` in UI / Services / Communication blueprints): preserved. They explicitly mark the forbidden pattern; they are negative examples documenting what NOT to do, not canonical guidance.
- **Migration step descriptions** (e.g., "Migrate Services post-commit events from raw `event_bus.publish('cases.added', ...)` to typed `publish_after_commit(...)`"): preserved. They describe the legacy → new transition; the legacy form must remain visible in the migration narrative.
- **Compatibility-shim behavior descriptions** (e.g., "Legacy `event_bus.publish('cases.added', ...)` still works during migration; emits DEPRECATION_WARN"): preserved. They describe what the compatibility adapter accepts at runtime; the adapter file (`compatibility/legacy_event_bus_adapter.py`) is on the static-check allow-list per §3.3.
- **CI-grep static-check descriptions** (e.g., "Static check: zero `event_bus.publish('` raw string literals" in various blueprints): preserved. They describe what the CI test catches; the example pattern within backticks is illustrative.
- **§7.4 closed-list bullet points** (e.g., "- `cases.added` — payload: `CasesAddedEvent(...)`. Committed-state."): preserved. They declare the registry contents; this is the authoritative naming surface that `EventNames` mirrors as code constants.
- **Markdown prose describing log-record content** in Lifecycle architecture/blueprint + Logging architecture/blueprint (e.g., "- `event_name='lifecycle.phase.started'` with `phase=<name>`"): preserved. These are descriptive prose with backticks, not call-site code blocks. They describe what the LogRecord's `event_name` field will contain at runtime; they are not at risk of being copied as `_logger.X('STRING')` call examples.

### 4.2 Out of FC-0005 strict scope — tracked under LG-0001 (non-blocking)

- **Logging primitive emit calls** in `_logger.emit(...)` / `_structured_logger.emit(...)` code blocks (Logging architecture line 2060 + Logging blueprint line 2417 — `event_name='external_report.failed'`). These are the Logging primitive's own API — not Eventing's `publish` / `subscribe`. The Cross-Cutting §3.3 forbid is specifically about Eventing API call sites. If Logging wants to enforce closed-list constants for its own emit API, that is a Logging-owned concern (a separate `LogEventNames` constants module per the §7.4.1 closing note); FC-0005 does not require it. Left as-is.

> **Tracker opened**: `audit/lg_0001_logging_event_name_constants.md` (LG-0001) — non-blocking carry-forward to ensure the same FC-0005-style raw-string drift does not recur inside Logging's own emit API. Severity: light. Does NOT block Final Readiness Gate PASS CLEAN; does NOT block Master Implementation Roadmap. Recommended scheduling: bundle with Logging primitive implementation work, or run as a standalone hygiene batch post-roadmap.

### 4.3 Files NOT modified (per scope discipline)

- ❌ `Code/**` — untouched.
- ❌ `Code/tests/**` — untouched.
- ❌ `layers/**/current/**` — untouched (Configuration current line 239 + UI current line 131 contain raw-string examples; those are CURRENT-CODE descriptions, not future-architecture guidance).
- ❌ `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` — untouched.
- ❌ Roadmap files — untouched.
- ❌ `audit/final_readiness_gate.md` — untouched.
- ❌ Previous closure reports (`batch_16_*`, `batch_17`, `batch_18`, `batch_19A`, `batch_19B`, `batch_19C`) — untouched.
- ❌ `audit/external_auditor_comparison.md` — untouched.

---

## 5. Files Modified

| File | Edits |
|------|-------|
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` | 3 edits: §3.3 sharpened + cross-reference to §7.4.1; **NEW §7.4.1 EventNames canonical module** (~140 lines) authored between §7.4 and §7.5; §11.3 example raw-string replaced with `EventNames.CASES_ADDED` |
| `layers/02_database/future/01_database_implementation_blueprint.md` | 2 edits: §3 example + §6 example raw-string `event_name='cases.updated'` replaced with `EventNames.CASES_UPDATED` + clarifying comments |
| `layers/04_communication/future/01_communication_implementation_blueprint.md` | 1 edit: §32 example raw-string `event_name='lifecycle.readiness_gate.rejected'` replaced with `EventNames.LIFECYCLE_READINESS_GATE_REJECTED` + clarifying comment |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` | 2 edits: §24.2 DrObserver.start (3 `subscribe('dr_drill.X', handler)` calls → `subscribe(event_descriptors=(EventNames.DR_DRILL_X,), handler=..., owner=self)`); §24.2 DrObserver._on_completed (`_logger.info('dr_drill.completed', extra={'event_name': 'dr_drill.completed', ...})` → `_logger.info(EventNames.DR_DRILL_COMPLETED, extra={'event_name': EventNames.DR_DRILL_COMPLETED, ...})`) |
| `audit/batch_19D_closure.md` | Created (this file) |

**Total (Batch 19D original)**: 8 edits across 4 files + 1 new file.

**Post-review tightening (2026-05-07)**: §3.3 + §7.4.1 allow-list narrowed (closed allow-list = `event_names.py` + `compatibility/legacy_event_bus_adapter.py` only; `event_registry.py` removed); second targeted CI test `test_event_registry_uses_event_names_constants.py` declared; Batch closure §2.2 updated to document the tightening + the loophole it closes. 2 additional edits (Cross-Cutting Blueprint §3.3 + §7.4.1 enforcement section) + this closure report's §2.2 + §5 — total 3 post-review documentation edits across 2 files. No new files added by the tightening.

---

## 6. Validation

### 6.1 The 4 auditor-flagged BLOCKER lines

| Auditor flag | Pre-Batch 19D | Post-Batch 19D |
|--------------|---------------|----------------|
| Communication blueprint line 3550: `event_name='lifecycle.readiness_gate.rejected'` | ❌ raw string | ✅ `event_name=EventNames.LIFECYCLE_READINESS_GATE_REJECTED` |
| Logging blueprint line 3599: `subscribe('dr_drill.completed', ...)` | ❌ raw string | ✅ `subscribe(event_descriptors=(EventNames.DR_DRILL_COMPLETED,), handler=..., owner=self)` |
| Logging blueprint line 3603: `subscribe('dr_drill.failed', ...)` | ❌ raw string | ✅ `subscribe(event_descriptors=(EventNames.DR_DRILL_FAILED,), handler=..., owner=self)` |
| Logging blueprint line 3607: `subscribe('dr_drill.no_backup', ...)` | ❌ raw string | ✅ `subscribe(event_descriptors=(EventNames.DR_DRILL_NO_BACKUP,), handler=..., owner=self)` |

### 6.2 Additional violations found in sweep + fixed

| Found-by-sweep flag | Pre-Batch 19D | Post-Batch 19D |
|----------------------|---------------|----------------|
| Cross-Cutting Blueprint §11.3 line 1431: `event_name='cases.added'` | ❌ raw string | ✅ `event_name=EventNames.CASES_ADDED` |
| Database blueprint §3 line 361: `event_name='cases.updated'` | ❌ raw string | ✅ `event_name=EventNames.CASES_UPDATED` |
| Database blueprint §6 line 745: `event_name='cases.updated'` | ❌ raw string | ✅ `event_name=EventNames.CASES_UPDATED` |
| Logging blueprint §24.2 _on_completed `_logger.info('dr_drill.completed', ...)` | ❌ raw string in log-emit call | ✅ `_logger.info(EventNames.DR_DRILL_COMPLETED, extra={'event_name': EventNames.DR_DRILL_COMPLETED, ...})` (per §7.4.1 closing note: LogRecord event_name mirrors Eventing → reuse constant) |

### 6.3 `EventNames.X` references propagated

```
grep -rln "EventNames\." layers/
```

Returns 4 files (the 4 modified by Batch 19D — all consumers of the canonical `EventNames` constants).

### 6.4 Remaining `event_name='X'` / `publish('X')` / `subscribe('X')` matches classified

A grep for all remaining `event_name='[a-z]+\.[a-z.]+'` / `publish\('[a-z]+\.[a-z.]+'` / `subscribe\('[a-z]+\.[a-z.]+'` matches in `layers/**` returns ~40 hits, classified as follows (none are FC-0005 violations):

| Category | Count (approx) | Status |
|----------|----------------|--------|
| Anti-pattern markers (❌ Direct ...) in UI / Services / Communication blueprints | ~6 | ✅ KEEP (negative examples documenting forbid) |
| Migration step descriptions (raw → typed) | ~3 | ✅ KEEP (describing legacy → new transition) |
| Compatibility-shim behavior descriptions ("Legacy ... still works during migration") | ~2 | ✅ KEEP (describing legacy compat) |
| CI-grep static-check descriptions ("Static check: zero `event_bus.publish('` raw") | ~5 | ✅ KEEP (describing the static check) |
| §7.4 closed-list bullet points (`- 'cases.added' — payload: ...`) | ~50 | ✅ KEEP (registry declaration; THE source of names) |
| Markdown prose describing log-record content (Lifecycle + Logging) | ~25 | ✅ KEEP (descriptive prose, not call-site code) |
| Logging primitive emit calls (`_logger.emit(...)` with raw event_name) | 2 | ⚠ Out of FC-0005 strict scope (Logging API, not Eventing API). Tracked under **LG-0001** (`audit/lg_0001_logging_event_name_constants.md`) — non-blocking; light severity; scheduled for closure when Logging primitive implementation work is undertaken or as a standalone hygiene batch post-roadmap. |

### 6.5 Manifest unchanged

`grep -n "event_name" layers/00_FUTURE_OWNERSHIP_MANIFEST.md` returns expected event-name references inside Manifest §4 / §5 / §7 ownership tables; no edits made. ✅ OK.

### 6.6 No code / current / Manifest / roadmap modified

- `Code/**` — untouched.
- `Code/tests/**` — untouched.
- `layers/**/current/**` — untouched.
- Manifest — untouched.
- Roadmap files — untouched.
- Final Readiness Gate — untouched.
- Previous closure reports — untouched.
- External auditor comparison — untouched.

✅ Confirmed.

---

## 7. Final Readiness Gate Impact

The external-auditor finding **FC-0005** is now **closed**:

| Aspect | Pre-Batch 19D | Post-Batch 19D |
|--------|---------------|----------------|
| Cross-Cutting §3.3 forbids raw event-name strings | ✅ (rule declared) | ✅ (rule sharpened with §7.4.1 cross-reference) |
| Canonical `EventNames` module authored | ❌ (rule had no canonical pattern) | ✅ (`Code/shared_primitives/events/event_names.py` declared in §7.4.1; ~50 closed-list constants spanning all event categories) |
| Cross-Cutting Blueprint own example follows the rule | ❌ (§11.3 used raw string) | ✅ (§11.3 uses `EventNames.CASES_ADDED`) |
| Database blueprint examples follow the rule | ❌ (lines 361 + 745 used raw strings) | ✅ (both use `EventNames.CASES_UPDATED`) |
| Communication blueprint example follows the rule | ❌ (line 3550 used raw string) | ✅ (uses `EventNames.LIFECYCLE_READINESS_GATE_REJECTED`) |
| Logging blueprint DrObserver follows the rule | ❌ (3 `subscribe('STRING')` + 1 `_logger.info('STRING')` raw strings) | ✅ (all use `EventNames.DR_DRILL_X` constants + correct subscribe API signature) |
| Static-check enforcement description sharpened | ❌ (vague "AST + grep" mention) | ✅ (allow-list of files + AST guard rule + regex grep — per §7.4.1 enforcement section) |
| Implementer can copy any blueprint example without failing CI | ❌ (every example used raw strings) | ✅ (every example uses `EventNames.X`) |

After Batch 19D, the remaining external-auditor blockers for Final Readiness Gate PASS CLEAN:

| Finding | Description | Status |
|---------|-------------|--------|
| FC-0001 | Database audit `audit_log.failure` event reconciliation | ✅ Closed Batch 19A |
| FC-0002 | File Safety contract approval (path/name only; AtomicFileOps Excluded) | ✅ Closed Batch 19B |
| FC-0003 | Upload staging correctness — heartbeat as mitigation vs invariant | 🔶 Pending Batch 19E |
| FC-0004 | Endpoint access matrix | ✅ Closed Batch 19C |
| FC-0005 | Raw event-name strings cleanup (this batch) | ✅ Closed Batch 19D |
| FC-0006 | Stale future-architecture wording | ✅ Already closed Batch 17 |

---

## 8. Next Step

> **Batch 19E — FC-0003 upload staging correctness decision** (recommended next, last remaining blocker).

Brief overview:
- External auditor flagged that the upload staging blueprint frames the heartbeat mechanism as **mitigation** (operator-feedback-driven tripwire) when implementation needs to treat it as **invariant** to prevent the active-upload deletion race.
- Per `audit/external_auditor_comparison.md`: the auditor's escalation to BLOCKER severity is justified for the upload-staging implementation specifically.
- Resolution: explicit decision in Services future architecture (UploadStagingService section) declaring whether heartbeat is an enforced invariant at the staging-write boundary or a mitigation tripwire surfaced via diagnostics. The implementer needs unambiguous guidance to avoid re-introducing the race.

After Batch 19E → re-run Final Readiness Gate aiming for **PASS CLEAN** → Master Implementation Roadmap → AI rewrite handoff.

> **Stop. Do not start Batch 19E or roadmap from this batch.**

---

## 9. References

| File | Purpose |
|------|---------|
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §3.3 + §7.4.1 + §11.3 | Authoritative `EventNames` canonical module + sharpened §3.3 forbid + corrected §11.3 example |
| `layers/02_database/future/01_database_implementation_blueprint.md` §3 + §6 | Code examples now use `EventNames.CASES_UPDATED` |
| `layers/04_communication/future/01_communication_implementation_blueprint.md` §32 | Code example now uses `EventNames.LIFECYCLE_READINESS_GATE_REJECTED` |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` §24.2 | DrObserver code example now uses `EventNames.DR_DRILL_X` constants + correct API signature |
| `audit/external_auditor_comparison.md` FC-0005 section | Source of FC-0005 finding |
| `audit/batch_19A_closure.md` + `batch_19B_closure.md` + `batch_19C_closure.md` | Precedents for Batch 19* discipline |
| `audit/final_readiness_gate.md` | Will be re-run after Batch 19E |

---

> **End of Batch 19D closure report.**
> **FC-0005 closed. Canonical `EventNames` symbolic-constants module authored at Cross-Cutting Blueprint §7.4.1. All raw event-name strings in code-block call examples replaced with `EventNames.X` references. Anti-pattern markers, migration descriptions, CI-grep static-check descriptions, and pure-prose markdown documentation preserved as-is per scope discipline.**

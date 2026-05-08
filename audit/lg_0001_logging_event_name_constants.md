# LG-0001 — Logging Event-Name Constants Discipline

> **Status**: OPEN — non-blocking carry-forward.
> **Severity**: Light (does NOT block Final Readiness Gate; does NOT block Master Implementation Roadmap).
> **Opened**: 2026-05-07 (after Batch 19D / FC-0005 closure).
> **Origin**: User-driven — flagged during review of Batch 19D scope as a follow-up tracker so the same FC-0005-style issue does not propagate inside Logging's own API surface.
> **Owning layer**: Logging & Diagnostics (`layers/08_logging_and_diagnostics/future/`).
> **Related**: FC-0005 (closed Batch 19D); Cross-Cutting Implementation Blueprint §3.3 + §7.4.1.

---

## 1. Background

**FC-0005** (closed by Batch 19D) targeted raw event-name string literals at **Eventing primitive** call sites — i.e., `EventPublisher.publish(event_name='X', ...)` and `EventSubscriber.subscribe(event_descriptors=('X',), ...)`. The resolution authored a canonical `EventNames` symbolic-constants class in `Code/shared_primitives/events/event_names.py` (Cross-Cutting Blueprint §7.4.1) and replaced all raw strings at Eventing publish/subscribe call sites with `EventNames.X` references.

**Out of FC-0005 strict scope**: the **Logging primitive's own API** (`_logger.emit(...)`, `_structured_logger.emit(...)`, `_logger.info(...)`, etc.) takes a `LogRecord.event_name` string identifying the log-record kind. Cross-Cutting Blueprint §3.3's forbid is specifically about Eventing API call sites. A few code-block examples in Logging's future docs still use raw string literals at log-emit call sites for log-record-only names that have **no Eventing counterpart** (e.g., `'external_report.failed'`, `'logging.serialize.failed'`, `'sentry.init.partial_state_warning'`).

The Cross-Cutting Blueprint §7.4.1 closing note already anticipates this gap:

> "Where the log-record name mirrors an Eventing event, the same `EventNames.X` constant SHOULD be used at the log-emit call site for consistency. Log-record-only names that have no Eventing counterpart … live in a Logging-owned constants module per Logging blueprint conventions; that is outside §7's scope."

LG-0001 tracks the work to (a) author that Logging-owned constants module and (b) replace the remaining raw-string log-record names at Logging emit call sites with the constants — so Logging's own discipline matches Eventing's, and the same FC-0005-style drift does not recur inside the Logging surface.

---

## 2. Why this is non-blocking now

- The remaining raw-string sites are **inside Logging's own emit API**, not Eventing's `publish` / `subscribe`. Cross-Cutting Blueprint §3.3 + §7.4.1 do NOT mandate the constants discipline for Logging's emit API; that is a Logging-owned governance decision.
- The number of affected sites is small (2 confirmed code-block emits + ~30 markdown-prose descriptions; only the code-block sites are runtime-impacting).
- The **closed-list discipline** for Eventing event names is preserved — Logging's mirroring log records (e.g., `'dr_drill.completed'`) already use `EventNames.DR_DRILL_COMPLETED` per Batch 19D fix. LG-0001 covers only log-record-only names with no Eventing counterpart.
- The Final Readiness Gate verdict is independent of this finding — the auditor's BLOCKER set (FC-0001..FC-0005) does not include this Logging-internal discipline.

---

## 3. Affected sites (catalog)

### 3.1 Code-block emit calls using raw strings (runtime-impacting)

| File | Line | Snippet | Notes |
|------|------|---------|-------|
| `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` | 2060 | `self._logger.emit(level='WARNING', event_name='external_report.failed')` | Inside §15.6 excepthook code block. Log-record-only name. |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` | 2417 | `event_name='external_report.failed',` (inside `self._structured_logger.emit(...)` call) | Inside §15.1 excepthook code block. Same log-record-only name as above. |

These two sites are the immediate fix targets when LG-0001 is closed.

### 3.2 Markdown-prose descriptions (not code-block; lower priority)

The following are descriptive prose with backticks (`` `event_name='X'` `` notation), not runnable code blocks. They describe what the LogRecord's `event_name` field will contain at runtime; an implementer reading them would NOT copy them as code. They are listed for completeness; replacing them is OPTIONAL when LG-0001 is closed (recommendation: leave as descriptive prose, but cite the future `LogEventNames` module for canonical names).

| File | Lines (approx) | Names mentioned |
|------|----------------|-----------------|
| `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` | 2244, 2383, 2581, 2787, 3105, 3280, 4125 | `'sentry.init.partial_state_warning'`, `'lifecycle.boot.started'`, `'eventing.subscriber.failed'`, `'job.cancelled'`, `'dr_drill.completed/failed/no_backup'`, `'ui.error.displayed'`, `'audit_log.failure'` |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` | 944, 1036, 1053, 1193, 2709, 3145, 3933 | `'lifecycle.boot.started'`, `'logging.record.validation_failed'`, `'logging.serialize.failed'`, `'logging.event_name.unknown'`, `'sentry.init.partial_state_warning'`, `'eventing.subscriber.failed'`, `'ui.error.displayed'` |
| `layers/07_lifecycle/future/00_lifecycle_future_architecture.md` | 2679, 2785, 3377-3411 | Various `'lifecycle.X'` log-record names |
| `layers/07_lifecycle/future/01_lifecycle_implementation_blueprint.md` | 1776, 1921, 3346-3348 | Various `'lifecycle.X'` log-record names |

---

## 4. Proposed resolution (when LG-0001 is opened for active work)

### 4.1 Author Logging-owned constants module

**Proposed location**: `Code/logging_diagnostics/log_event_names.py` (or whatever package layout Logging future adopts — Logging blueprint owns the placement decision).

**Proposed shape**: parallel to `EventNames` — a `LogEventNames` class with class-level `UPPER_SNAKE_CASE` string constants for log-record-only names.

```python
# Code/logging_diagnostics/log_event_names.py — proposed under LG-0001
"""Closed-list LogRecord event-name constants — log-record-only names.

Names that mirror Eventing events live in shared_primitives/events/event_names.py
(EventNames) — those MUST be reused for log records that document an Eventing
event, per Cross-Cutting Blueprint §7.4.1 closing note.

Names in this module are log-record-only (no Eventing counterpart).
"""


class LogEventNames:
    # ---- External reporting ----
    EXTERNAL_REPORT_FAILED = 'external_report.failed'

    # ---- Logging internals ----
    LOGGING_RECORD_VALIDATION_FAILED = 'logging.record.validation_failed'
    LOGGING_SERIALIZE_FAILED = 'logging.serialize.failed'
    LOGGING_EVENT_NAME_UNKNOWN = 'logging.event_name.unknown'

    # ---- Sentry integration ----
    SENTRY_INIT_PARTIAL_STATE_WARNING = 'sentry.init.partial_state_warning'

    # ---- UI display ----
    UI_ERROR_DISPLAYED = 'ui.error.displayed'

    # ... (full list authored when LG-0001 is opened for active work; expected ~10-15 constants)
```

### 4.2 Replace code-block emit calls

The 2 confirmed code-block emit sites (per §3.1) are replaced with `LogEventNames.X` references:

```python
# Before:
self._logger.emit(level='WARNING', event_name='external_report.failed')

# After:
from logging_diagnostics.log_event_names import LogEventNames
self._logger.emit(level='WARNING', event_name=LogEventNames.EXTERNAL_REPORT_FAILED)
```

### 4.3 Static-check enforcement

Mirror Cross-Cutting's pattern (`tests/static/primitives/test_no_raw_event_strings.py` per §7.4.1 enforcement description) but for Logging's own emit API:
- Regex grep across `Code/**/*.py` (excluding `Code/logging_diagnostics/log_event_names.py` itself) for string literals matching the closed-list LogRecord-only event-name pattern.
- AST guard: any `_logger.emit(...)` / `_structured_logger.emit(...)` / `_logger.info(...)` / `_logger.warning(...)` / `_logger.error(...)` call whose `event_name=` argument is a `Constant(str)` AST node fails CI; the argument MUST be an `Attribute` node referencing `LogEventNames.<CONSTANT>` OR `EventNames.<CONSTANT>` (when the log record mirrors an Eventing event per §7.4.1 closing note).

### 4.4 Acceptance criteria for closure

- [ ] `Code/logging_diagnostics/log_event_names.py` (or equivalent Logging-owned location) authored with the `LogEventNames` class containing all log-record-only constants.
- [ ] The 2 code-block emit sites in §3.1 use `LogEventNames.EXTERNAL_REPORT_FAILED` (or whatever final constant name).
- [ ] Static check (regex + AST guard) added to CI for Logging's emit API.
- [ ] Cross-Cutting Blueprint §7.4.1 closing note updated with cross-reference to the Logging-owned module.
- [ ] (Optional, lower-priority) Markdown-prose descriptions per §3.2 updated to mention `LogEventNames.X` notation OR retain prose form with a note pointing to the canonical module.

---

## 5. What LG-0001 is NOT

- ❌ Not a blocker for Final Readiness Gate PASS CLEAN.
- ❌ Not a blocker for Master Implementation Roadmap.
- ❌ Not a re-opening of FC-0005 (FC-0005 is closed by Batch 19D for the Eventing API surface).
- ❌ Not a critique of Logging's existing API design — Logging's emit API correctly takes a string identifying the log record; LG-0001 only proposes that the string come from a closed-list constant rather than a literal at the call site.
- ❌ Not in scope to modify the Manifest or any Cross-Cutting governance file beyond a small forward-reference cross-link in §7.4.1 (deferred to LG-0001 closure batch).

---

## 6. Recommended scheduling

Open LG-0001 for active work **after** the Master Implementation Roadmap is authored and the rewrite phase begins, in one of two ways:

1. **Bundled with Logging implementation work**: the implementer author the `LogEventNames` module as part of writing the Logging primitive's emit API code; the discipline is enforced from the first commit. Lowest cost.
2. **As a standalone hygiene batch (e.g., Batch 25 or later)**: similar to Batch 19D's pattern but scoped to Logging's own surface. Acceptable if (1) is missed.

Either path is fine — LG-0001 is small enough that it doesn't need its own roadmap milestone.

---

## 7. References

| File | Purpose |
|------|---------|
| `audit/batch_19D_closure.md` §4.2 + §6.4 | FC-0005 closure that explicitly defers Logging's emit-API discipline to LG-0001 |
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §3.3 + §7.4.1 | Eventing canonical `EventNames` module + closing note distinguishing Eventing vs LogRecord taxonomy |
| `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` line 2060 | First code-block emit site (raw string) |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` line 2417 | Second code-block emit site (raw string) |

---

> **End of LG-0001 finding tracker.**
> **Status: OPEN, non-blocking. Scheduled for closure when Logging primitive implementation work is undertaken or as a standalone hygiene batch post-roadmap.**

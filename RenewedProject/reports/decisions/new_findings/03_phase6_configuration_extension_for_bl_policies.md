# 03 — Finding: Phase 6 Configuration Extension Required for BL Policies

> **🟡 OPEN — Phase 6 Prerequisite** (this is a Phase-6 deliverable surfaced explicitly so it is not lost).

## Phenomenon

BL Blueprint §13.1 expects Configuration to produce three typed objects that BL accepts via `typing.Protocol` duck-typing:

- `DatePolicy(format_priority, excel_handling, locale_months, two_digit_year_cutoff, input_prefixes, generation)`.
- `ThresholdPolicy(alert_threshold_days, danger_threshold_days, generation)`.
- `NotificationPolicy(notify_expired, repeat_notifications, generation)`.

Audit of the Phase 2 (Configuration & Identity) shipped models reveals **partial** coverage:

| BL Protocol | Phase 2 ships | Gap |
|---|---|---|
| `DatePolicy` | ✅ Full match — `src/configuration/models/date_policy.py:DatePolicy` Pydantic v2 frozen model with all 6 required fields including `input_prefixes` (per Batch 6 / F-018). | None |
| `ThresholdPolicy` | ⚠️ Fields `alert_threshold_days` + `danger_threshold_days` exist inside `src/configuration/models/services_config.py:NotificationConfig`. **Missing**: `generation: int`. **Architectural mismatch**: ThresholdPolicy is conceptually a separate domain concern, not bundled with notification settings. | Add `generation`; consider splitting from `NotificationConfig`. |
| `NotificationPolicy` | ⚠️ `NotificationConfig` has `enabled_globally`, `quiet_hours_start`, `quiet_hours_end`, `alert_threshold_days`, `danger_threshold_days`. **Missing**: `notify_expired: bool`, `repeat_notifications: bool`, `generation: int`. | Add the three missing fields. |

## Evidence

- `layers/03_business_logic/future/01_business_logic_implementation_blueprint.md §13.1` lines 1352-1383 (canonical Protocol shapes).
- `src/configuration/models/services_config.py` (current `NotificationConfig` shape).
- `src/configuration/models/date_policy.py` (full match — proves the Configuration team can ship this shape).
- `reports/execution/phase_02/99_completion.md` (Phase 2 closed; modifying Phase 2 requires deliberate Phase-6-or-later step).
- `reports/execution/phase_05/02_decisions_log.md D-10` (Q-PH5-02 RESOLVED — Phase 5 stays Protocol-only; Phase 6 extends Configuration).

## Impact (cross-phase)

| Concern | Impact |
|---------|--------|
| Phase 5 BL pure functions | None — Phase 5 defines Protocols + accepts via duck-typing. BL is fully testable with stub policy objects. |
| Phase 5 BL acceptance tests | None — tests use trivial `@dataclass(frozen=True)` implementations of the Protocols. |
| Phase 6 Application Service composition | **CANNOT BEGIN** until this finding is resolved. `SettingsAwarePolicyProvider.get_threshold_policy(...)` and `.get_notification_policy(...)` need typed objects to return. |
| Phase 6 `NotificationCycleService` | Cannot dispatch without `notify_expired` + `repeat_notifications` from Configuration. |
| Configuration Manifest §4.5 | Settings ownership is Configuration's responsibility — the extension lives in `src/configuration/`, not in BL or Services. |

## Recommended Phase 6 Action

When Phase 6 begins, **before any Application Service composition**:

1. Decide structure:
   - **Option α (recommended — consistent with `DatePolicy`)**: split `NotificationConfig` into three typed objects:
     - `src/configuration/models/threshold_policy.py:ThresholdPolicy` Pydantic v2 frozen — `alert_threshold_days`, `danger_threshold_days`, `generation`.
     - `src/configuration/models/notification_policy.py:NotificationPolicy` Pydantic v2 frozen — `notify_expired`, `repeat_notifications`, `enabled_globally`, `quiet_hours_start`, `quiet_hours_end`, `generation`.
     - Keep `NotificationConfig` as a transitional aggregate or retire it (D-X decision).
   - **Option β**: extend `NotificationConfig` in place with the missing fields. Less clean but minimum-disruption.
2. Register settings in `SettingsDefinitionRegistry` per Configuration Blueprint §5.10 pattern. Add `notification.notify_expired` (default `False`), `notification.repeat_notifications` (default `False`), and the `generation` propagation.
3. Build `SettingsAwarePolicyProvider` (under Services & Jobs / `services/policy/` per Manifest §4.10 + BL Blueprint §6.3) that:
   - Reads typed Pydantic models from `ConfigProvider`.
   - Composes `DomainPolicy(thresholds, notifications, dates, required_fields, dedup_fields, generation)` per BL Blueprint §13.1.
   - Caches per-scope. Generation-driven invalidation per Configuration Blueprint §16.

## Verification (when this finding is closed)

- [ ] `mypy --strict src/configuration` passes after the additions.
- [ ] `mypy --strict src/business_logic` passes — proves Configuration's new Pydantic models satisfy BL's `Protocol`s structurally.
- [ ] `SettingsAwarePolicyProvider.get_domain_policy(scope='workspace1')` returns an object that satisfies `DomainPolicy` Protocol (runtime structural check via `isinstance(obj, DomainPolicy)` with `@runtime_checkable`).
- [ ] All BL Phase 5 tests still pass (no regression because BL only depends on Protocols).
- [ ] One acceptance test in Phase 6 that:
  - Constructs the real `SettingsAwarePolicyProvider` with a real `ConfigProvider`.
  - Calls BL `decide_notification(...)` with the policies.
  - Confirms behavior matches BL Blueprint §9.7 + §9.11 dedup rules using real Configuration values.

## Status

🟡 **OPEN — Phase 6 prerequisite**. No action required for Phase 5; this entry exists so Phase 6 inherits the work explicitly.

---

## References

- `reports/execution/phase_05/02_decisions_log.md D-10` (Q-PH5-02 resolution).
- `reports/execution/phase_05/01_evidence_log.md §10` (Phase 2 vs BL Blueprint comparison table).
- `layers/03_business_logic/future/01_business_logic_implementation_blueprint.md §13.1` (Protocol shapes).
- `layers/06_configuration_and_identity/future/01_configuration_and_identity_implementation_blueprint.md §5.10` (SettingDefinition pattern).
- `layers/03_business_logic/future/01_business_logic_implementation_blueprint.md §6.3` (SettingsAwarePolicyProvider conceptual contract).
- `src/configuration/models/services_config.py` (current `NotificationConfig` — partial coverage).
- `src/configuration/models/date_policy.py` (reference — DatePolicy proves Configuration can ship this shape).

---

> **التاريخ**: 2026-05-08.
> **Severity**: 🟡 Phase 6 prerequisite (NOT a Phase 5 blocker).
> **Phase 5 status**: Continues with BL Protocol-only definition.
> **Phase 6 status**: This finding is the first item to resolve before any Application Service composition.

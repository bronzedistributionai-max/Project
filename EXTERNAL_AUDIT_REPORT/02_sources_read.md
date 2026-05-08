# 02 — Sources Read + Commands Run

## 1. الأوامر المُشغَّلة (مع المخرجات الفعلية)

### 1.1 mypy

```bash
$ cd RenewedProject && .venv/Scripts/mypy.exe src
Success: no issues found in 281 source files
```

```bash
$ .venv/Scripts/mypy.exe --strict src/services
Success: no issues found in 57 source files
```

```bash
$ .venv/Scripts/mypy.exe --strict src
Success: no issues found in 281 source files
```

```bash
$ .venv/Scripts/mypy.exe --strict tests
Found 140 errors in 18 files (checked 145 source files)
```

> **ملاحظة**: tests غير-strict بـ pyproject.toml line 514-518 — `disallow_untyped_defs = false` overrides. هذا قرار مُعلَن ليس bug. لكن يُلاحظ أن Phase 6 99_completion يدّعي «mypy.....Passed» في pre-commit، وهذا صحيح فقط لأن pre-commit hook يفحص 3 packages من src فقط (راجع F-AUD-CI-01).

### 1.2 ruff

```bash
$ .venv/Scripts/ruff.exe check src tests
All checks passed!
```

```bash
$ .venv/Scripts/ruff.exe format --check src tests
426 files already formatted
```

### 1.3 pytest

```bash
$ .venv/Scripts/pytest.exe tests --collect-only -q
1025 tests collected in 2.69s
```

```bash
$ .venv/Scripts/pytest.exe tests -q --no-header --timeout=60
1025 passed in 14.42s
```

## 2. الملفات المقروءة كـ source-of-truth

### 2.1 Governance + Roadmap

- `RenewedProject/reports/00_INDEX.md`
- `RenewedProject/reports/roadmap/01_master_roadmap.md` (full).
- `RenewedProject/reports/roadmap/phases/00_INDEX.md` + listing.
- `RenewedProject/reports/policies/02_layer_layout_policy.md` (partial).
- `RenewedProject/reports/decisions/new_findings/00_INDEX.md`.
- `RenewedProject/reports/decisions/new_findings/03_phase6_configuration_extension_for_bl_policies.md` (partial).

### 2.2 Phase Completion Reports

- `RenewedProject/reports/execution/00_INDEX.md`
- `RenewedProject/reports/execution/phase_00/99_completion.md`
- `RenewedProject/reports/execution/phase_06/99_completion.md`
- `RenewedProject/reports/execution/full_audit_after_phase_04/07_final_audit_verdict.md`
- `RenewedProject/reports/execution/fixes_after_full_audit/06_final_fix_verdict.md`

### 2.3 Configuration files

- `RenewedProject/pyproject.toml`
- `RenewedProject/.pre-commit-config.yaml`
- `RenewedProject/.github/workflows/ci.yml`

### 2.4 Source Code (selected critical files)

#### shared_primitives/
- `events/event_names.py` — closed-list 92 names.
- `events/event_registry.py` — `EventDefinition` + `EventRegistry` + `_PendingPayloadSchema` + `_DEFAULT_REGISTRY` global.
- `events/event_bus.py` — `InProcessEventBus.publish()` + `publish_after_commit()` + `_build_envelope`.

#### configuration/
- `secrets/dpapi_backend.py` — DPAPI backend.
- `models/threshold_policy.py` (existence verified).
- `models/notification_policy.py` (existence verified).
- `models/date_policy.py` (DatePolicy + ExcelDateHandling + MonthLocale).

#### database/
- `engine/database_engine.py` — DatabaseEngine + connection URL.
- `migrations/versions/0001_initial.py` — canonical PostgreSQL schema.
- listing of repositories/, schema/tables/, contracts/.

#### business_logic/
- `__init__.py` — public API of 53 names.
- `dates/dates.py` — parse_date + F-039 logic + Excel epoch.
- `contracts/policies.py` — 7 @runtime_checkable Protocols (DatePolicy, ThresholdPolicy, NotificationPolicy, ...).

#### services/
- `contracts/eventing.py` — `EventPublisher` Protocol (signature critical).
- `contracts/clock.py` — re-export of BL ClockProvider.
- `eventing/registration.py` — SERVICES_EVENT_DEFINITIONS (24 events).
- `application/case_service.py` — publish patterns + try/except.
- `application/maintenance_service.py` — publish patterns.
- `files/upload_staging_service.py` — 3-layer defense.
- `jobs/scheduler_port.py` — APScheduler isolation header.

#### logging_diagnostics/
- `external/sentry_adapter.py` — before_send + lazy init.

### 2.5 Tests (selected)

- `tests/unit/services/test_static_invariants.py` — 13 invariant checks.
- `tests/unit/services/conftest.py` — StubConfigProvider + FrozenClockProvider fixture.
- `tests/unit/services/application/test_application_services.py` — `def publish(self, name, payload, *, scope, correlation_id=None)` stub.
- `tests/unit/services/application/test_maintenance_service.py` — same stub pattern.
- `tests/unit/services/export/test_export_service.py` — same.
- `tests/unit/services/contracts/test_protocols.py` — Protocol shape tests.

## 3. Greps الكليّة المُنفَّذة (مع نطاقها)

| Pattern | Path | الغرض |
|---------|------|-------|
| `^from (database\|services\|...)` | `src/business_logic` | Layer-boundary scan |
| `^from (database\|services\|...)` | `src/database` | Layer-boundary scan |
| `^from (database\|services\|...)` | `src/configuration` | Layer-boundary scan |
| `^from (database\|services\|...)` | `src/logging_diagnostics` | Layer-boundary scan |
| `^from (database\|services\|...)` | `src/shared_primitives` | Layer-boundary scan |
| `^from (database\|services\|...)` | `src/services` | Layer-boundary scan |
| `dialect_name\|PortableBigInteger\|sqlite` | `src/` | SQLite remnant scan |
| `datetime\.now\|date\.today\|time\.time\(` | `src/` | Bare-clock scan |
| `^from apscheduler\|^import apscheduler` | `src/` | APScheduler isolation |
| `^_[A-Z_]+\s*:.*=\s*(None\|...)` | `src/` | Module-level singleton scan |
| `^[a-z_]+\s*=\s*(EventBus\|CircuitBreaker\|...)\(` | `src/` | Module-level instance scan |
| `dialect_name\s*==` | `src/` | Production dialect branching |
| `_PendingPayloadSchema` | `src/` | Pending-schema usage |
| `before_send` | `src/logging_diagnostics/external/sentry_adapter.py` | Sentry redaction wiring |
| `F039\|F-039\|SUSPICIOUS_F039` | `src/business_logic/dates/dates.py` | F-039 preservation |
| `publish_after_commit\|self\._events\.publish` | `src/services` | Post-commit discipline |
| `def publish` | `tests/unit/services` | Stub publisher signatures |

## 4. ما لم يُقرأ (وأثره على الفحص)

| ملف | السبب | الأثر |
|------|-------|-------|
| كل `audit/batch_*_closure.md` | تقارير داخلية قديمة، غير authoritative بحسب القاعدة الذهبية. | أي ادعاء فيها ليس evidence. |
| `Code/` legacy directory | Policy-01 Rule-1: read-only. | لا أثر — الفحص حول `RenewedProject/`. |
| كل `tests/unit/*/test_*.py` بشكل شامل | الفحص اقتصر على عينة (ما يخص eventing + boundaries + invariants). | احتمال findings إضافية في tests الأخرى — راجع تقريرنا §07. |
| `layers/[N]/future/01_*_implementation_blueprint.md` بالكامل | المرجع للـ Phase items؛ قُرأت الإشارات حسب الحاجة. | الفحص اعتمد على citations في completion reports + الـ Master Roadmap كـ authoritative. لو كانت الـ blueprints نفسها متناقضة، هذه فجوة. |
| `Code/` legacy comparison | غير ضروري في فحص rewrite-from-scratch. | — |

> **القاعدة**: كل ما لم يُقرأ تم وسمه «غير مؤكد» في `12_findings_register.md`، ولم تُبنَ أي recommendation عليه.

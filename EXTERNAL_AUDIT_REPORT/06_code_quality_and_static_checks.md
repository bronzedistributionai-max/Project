# 06 — Code Quality and Static Checks

## 1. النتائج الفعلية للـ Gates

| Gate | الأمر | النتيجة |
|------|-------|---------|
| ruff check | `ruff check src tests` | ✅ "All checks passed!" |
| ruff format | `ruff format --check src tests` | ✅ "426 files already formatted" |
| mypy (configured) | `mypy src` | ✅ "Success: no issues found in 281 source files" |
| mypy --strict on src | `mypy --strict src` | ✅ "Success: no issues found in 281 source files" |
| mypy --strict on services | `mypy --strict src/services` | ✅ "Success: no issues found in 57 source files" |
| mypy --strict on tests | `mypy --strict tests` | ❌ "Found 140 errors in 18 files" — **متوقع** بسبب pyproject relaxed for tests |
| pytest collect | `pytest tests --collect-only -q` | ✅ "1025 tests collected" |
| pytest run | `pytest tests` | ✅ "1025 passed in 14.42s" |

## 2. تحليل pyproject.toml

### 2.1 Mypy strict overrides

```toml
# pyproject.toml:444-512
[[tool.mypy.overrides]]
module = ["shared_primitives.*"]
strict = true
disallow_any_explicit = true   # الأكثر صرامة

[[tool.mypy.overrides]]
module = ["database.*"]
strict = true
disallow_any_explicit = false   # SQLAlchemy 2.0 Result[Any] etc.

[[tool.mypy.overrides]]
module = ["configuration.*"]
strict = true
disallow_any_explicit = false   # Pydantic Field defaults

[[tool.mypy.overrides]]
module = ["logging_diagnostics.*"]
strict = true
disallow_any_explicit = false   # LogRecord.payload etc.

[[tool.mypy.overrides]]
module = ["business_logic.*"]
strict = true
disallow_any_explicit = false   # Mapping[str, Any] for incoming Excel rows

[[tool.mypy.overrides]]
module = ["tests.*"]
disallow_untyped_defs = false
ignore_errors = false
```

**الـ overrides المغطّاة**: shared_primitives, database, configuration, logging_diagnostics, business_logic.

**المفقود**: `services.*` — **لا strict override**.

### 2.2 R-AUD-MYPY-01: services لا يخضع لـ mypy strict في configured mypy

**الدليل**:

```bash
$ grep "module = \[\"services" pyproject.toml
# (zero matches)
```

```bash
$ grep "services" pyproject.toml | head -10
161:    "services*",                # Layer 05 (per Services §28 step 1 line 4090)
396:# - C901 / PLR0912 / PLR0915: orchestration services have multi-step
400:"src/services/**/*.py" = [
410:"tests/unit/services/**/*.py" = [
531:    "integration: integration tests (require running services)",
```

`services` مذكور في:
1. `[tool.setuptools.packages.find]:154-164` (للحزم).
2. `[tool.ruff.lint.per-file-ignores]:400-414` (ruff exemptions).
3. NOT in `[[tool.mypy.overrides]]` ⇒ default `strict = false` يُطبَّق.

**النتيجة**: عند تشغيل `mypy src` فإن services يخضع للـ default settings فقط — وهي `strict = false` بحسب `pyproject.toml:430`.

**اختبار التحقق**:

تم تشغيل `mypy --strict src/services` يدوياً → 0 errors. الكود ينظف strict mode حتى بدون override. لكن CI/pre-commit لا يطبق هذا — أي regression بـ strict-mode-violation سيمر صامتاً.

**Severity**: REQUIRED FIX (R-AUD-MYPY-01).

**Recommendation**: أضف:

```toml
[[tool.mypy.overrides]]
module = ["services.*"]
strict = true
disallow_any_explicit = false
warn_unused_ignores = true
```

### 2.3 Ruff ignores per-file

```toml
"src/shared_primitives/**/*.py" = [RUF022, N818, S101, S105, S311, C901]
"src/configuration/**/*.py" = [RUF022, N818, S105, SIM105, E501]
"src/logging_diagnostics/**/*.py" = [RUF022, N818, S101, S105, S110, SIM103, SIM105, SIM117, BLE001, DTZ005, DTZ011, E501, C901, PLC0415, PLC0414]
"src/database/**/*.py" = [RUF022, N818, S101, S105, S110, SIM105, SIM117, BLE001, DTZ005, DTZ011, E501, C901, PLC0415]
"src/business_logic/**/*.py" = [C901, S110, RUF003, PLR0911, PLR0912, E501]
"src/services/**/*.py" = [BLE001, S110, SIM105, C901, PLR0911, PLR0912, PLR0915]
```

**التقييم**:
- معظم الـ ignores مُبَرَّرة بـ comments.
- `BLE001` + `S110` + `SIM105` في services = «broad except + try/except/pass» = هذه هي المشكلة المعمارية في B-AUD-EVT-02 (silent swallowing) مُسماة في pyproject.
- pyproject يقول «best-effort event publish + audit write blocks per Architecture §6.3» — هذا citation صحيح، لكن:
  - Architecture §6.3 يقول «history/event best-effort» — لا يقول «swallow CommittedEventBypassError».
  - الـ rationale المُعلَن: «post-commit event delivery failure does NOT fail business state» — لكن silent swallow يخفي bugs أيضاً.

**Severity**: WARNING — مُبَرَّر بـ blueprint clause لكن السياسة تحتاج توضيح + logging hook.

## 3. Pre-commit Configuration

```yaml
# .pre-commit-config.yaml:30-33
- id: mypy
  files: ^src/(shared_primitives|configuration|database)/
  additional_dependencies: [...]
```

**النطاق**: `shared_primitives`, `configuration`, `database` فقط.

**المفقود**: `business_logic`, `logging_diagnostics`, `services`, (مستقبلاً `communication`, `ui`, `lifecycle`).

**Severity**: REQUIRED FIX (R-AUD-PRECOMMIT-01).

## 4. CI Configuration

```yaml
# .github/workflows/ci.yml:68-71
- name: Run mypy on core packages
  # I23 lines 50-54: strict on core packages only.
  # Phase 0: empty packages, so this is fast.
  run: mypy src/shared_primitives src/configuration src/database
```

**النطاق**: نفس pre-commit — 3 packages فقط.

**التعليق في الكود**: «# Phase 0: empty packages, so this is fast.» — هذا التعليق يعكس أن CI ما زال يعكس Phase 0 reality. Phases 1-6 أضافت packages بكميات كبيرة، CI لم يُحدَّث.

**Severity**: REQUIRED FIX (R-AUD-CI-01).

## 5. Forbidden Patterns Checks

### 5.1 EventNames usage (Phase 6 D-09)

تم تطبيق AST-based check في `tests/unit/services/test_static_invariants.py:212-274`:
- `test_every_publish_call_uses_eventnames_attribute` — يفحص أن كل `.publish(name, ...)` يستخدم `EventNames.X`.
- `test_no_local_event_constant_classes` — يفحص أن لا `_XEvents` classes مع string literals.

✅ **PASS** — كلاهما يمرّان.

### 5.2 Bare clock calls

```python
# test_static_invariants.py:143-150
def test_no_bare_clock_calls_in_src(self, services_dir: Path) -> None:
    pattern = re.compile(r'\b(?:date\.today\(\)|datetime\.now\(\)|time\.time\(\))')
    violations = _scan_for_pattern(services_dir, pattern, exclude_files={'clock.py'})
```

✅ **PASS** — تم استثناء `clock.py` المُبرَّر.

### 5.3 module-level CircuitBreaker globals

```python
# test_static_invariants.py:133
def test_no_module_level_circuit_breaker_globals(self, services_dir: Path) -> None:
    pattern = re.compile(r'^[a-zA-Z_]\w*\s*=\s*CircuitBreaker\(')
```

✅ **PASS** — لكن مسموح فقط لـ services. لم يُختبَر بقية الطبقات. هل `database/audit/` تحوي `breaker = CircuitBreaker(...)`? غير مفحوص.

🟡 **W-AUD-STATIC-01**: الـ static check موجود فقط في `tests/unit/services/`. هل هناك static check مماثل لباقي الطبقات؟ غير مؤكد. لو في `database` كان هناك module-level breaker، لن يُكتشف.

### 5.4 retry loops

```python
# test_static_invariants.py:138
def test_no_for_attempt_in_range_retry_pattern(self, services_dir: Path) -> None:
    pattern = re.compile(r'for\s+attempt\s+in\s+range\(')
```

✅ **PASS** — pattern آمن لكن قد يفوت `for i in range(retries):` أو `for n in range(...)` — patterns أخرى. **هش جزئياً**.

### 5.5 PyQt6 imports في services

```python
# test_static_invariants.py:118-121
def test_no_pyqt6_imports_in_services(self, services_dir: Path) -> None:
    pattern = re.compile(r'\b(?:from PyQt6|import PyQt6)\b')
```

✅ **PASS**.

### 5.6 APScheduler isolation

```python
# test_static_invariants.py:107-116
def test_apscheduler_isolated_to_single_adapter(self, services_dir: Path) -> None:
    pattern = re.compile(r'\bfrom apscheduler\b')
    violations = _scan_for_pattern(
        services_dir, pattern,
        exclude_files={'scheduler_adapter_apscheduler.py'},
    )
```

✅ **PASS** — اختبار خاص بنطاق `src/services`. **لكن**: لا يفحص باقي الطبقات (لو import `from apscheduler` في `lifecycle/` لن يُكتشف). الـ check ضيِّق النطاق.

🟡 **W-AUD-STATIC-02**: ضيق نطاق الـ static checks. تطبَّق على `src/services/` فقط. لو أُضيفت intuitions في طبقات أخرى مستقبلاً (Phase 9 lifecycle)، لن تُغطّى.

## 6. Forbidden Patterns غير المفحوصة

| Pattern | حالة الـ static check |
|---------|------------------------|
| `from server import rpc_app` | يُفحص في services فقط ⇒ لو أُضيف في communication/ui لاحقاً، لن يُكتشف. |
| `tray.show_balloon(...)` | يُفحص في services ⇒ نفس المشكلة. |
| `event_bus.publish('raw_string')` | لا static check نصي صريح؛ AST check يفحص .publish() لكن قد يُخرَق بـ wrapper functions. |
| `INSERT INTO change_log` | لا static check موجود الآن (سيُضاف في Phase 7 per Phase 0 99_completion §3.1). |
| `from PyQt6` خارج UI | لا static check global الآن. |
| `from sqlalchemy.orm import Session` | لا static check. |
| `import psycopg2` (vs psycopg) | لا static check. |
| `_RemoteModule` | غير مُضاف بعد. |

🟡 **W-AUD-STATIC-03**: معظم الـ forbidden patterns مذكورة في Phase 0 99_completion §3.1 كـ deferred لـ Phase الـ relevant. حتى Phase 6، فقط 12 invariant مُطبَّقة. الـ Phase 7+ سيضيف الباقي.

## 7. خلاصة جودة الكود

| البند | النتيجة |
|--------|---------|
| Configured gates pass | ✅ |
| Strict mypy على services في CI | 🔴 (R-AUD-MYPY-01) |
| Pre-commit mypy gate scope | 🔴 (R-AUD-PRECOMMIT-01) |
| CI mypy step scope | 🔴 (R-AUD-CI-01) |
| AST-based static checks في services | ✅ |
| Static checks في طبقات أخرى | 🟡 (متناثرة، غير شاملة) |
| Forbidden patterns مذكورة كـ deferred | 🟡 (مفهوم) |
| Ruff per-file ignores مبررة بتعليقات | ✅ |
| Tests strict mypy | ❌ متعمد (relaxed) — موثق |

# 11 — Boundary Violations (Business Logic)

## 1. الغرض

تَجميع كسور الحدود التي تَخص BL.

## 2. الكسور الكبرى

### 2.1 `logic.py` ← Repository (Domain ← Persistence)

**الموقع**: `modules/logic.py:42` و lazy imports لاحقاً.

```python
from modules import cases_db, settings_db
```

و:

```python
# in _dead_letter_persist_*
from modules import database
```

**الكسر**: Domain Logic يَعرف عن Repository APIs و Engine.

**الأثر**:
- cannot test logic in isolation (لا mock injection بدون monkey-patch).
- changes to schema → logic.py يَنكسر.
- circular dependency latent (cases_db._build_enriched_cases yet imports logic).

**ما يَفعل في الـ سياق الحالي**:
- `logic._get_thresholds` calls `settings_db.get_int`.
- `_run_cycle_locked` calls `cases_db.get_all_with_status`، `mark_notified_batch`، `unmark_notified_batch`، `acquire_cycle_lock`.
- `_dead_letter_persist_*` calls `database.get_connection` directly.

**الحد المتوقع حسب الخريطة**: BL لا تَعرف عن Repos. data fetching عبر injection (cases_fetcher، thresholds_fetcher موجود لـ tests، لكن production code يَستدعي defaults). **مرشح للحسم في `future/` بـ التوافق مع طبقة Services**.

---

### 2.2 `cases_db._build_enriched_cases` ← Domain Logic

**الموقع**: `modules/cases_db.py:1154+`.

```python
from modules import logic
_thr = logic._get_thresholds()
case['deadline_status'] = classify(...)
```

**الكسر**: Repository يَستهلك Domain Logic (computed field calculation).

**الأثر**:
- circular dependency: logic ← cases_db، cases_db ← logic.
- mitigation: lazy import داخل `_build_enriched_cases`.
- Repository "fat" — يَخلط CRUD + computed fields.

**الحد المتوقع**: computed fields (deadline_status، days_remaining) تُحْسَب في Domain Logic، تُمَرَّر للـ Repository result. **مرشح للحسم في `future/`**.

---

### 2.3 `cases_db._validate_case_fields` = validation rules in Repository

**الموقع**: `modules/cases_db.py:150-189`.

validation rules (deadline + exp_date_is_na consistency، tm_col not empty) في Repository، ليست في BL.

**الأثر**:
- duplicates مع `record_form._validate_fields` (UI level).
- duplicates مع DB CHECK constraints.
- domain rules scattered.

**الحد المتوقع**: validation rules في Domain Logic. **مرشح للحسم في `future/`**.

---

### 2.4 Threshold consts في `utils/setting_keys`

**الموقع**: `utils/setting_keys.py`.

```python
DEFAULT_ALERT_THRESHOLD_DAYS = 30
DEFAULT_DANGER_THRESHOLD_DAYS = 7
DEAD_LETTER_MAX = 10000
```

**الموقع المعنوي**: ثوابت business logic (deadline thresholds، dead-letter cap) في `utils/`.

**الأثر**: BL imports from cross-cutting constants module. acceptable للـ shared constants لكن غير مَعنوي.

**الحد المتوقع**: business constants في BL. infrastructure constants في cross-cutting. **مَفتوح للحسم**.

---

### 2.5 `_dead_letter_persist_*` ← Database direct

**الموقع**: `modules/logic.py:131+`.

```python
from modules import database
conn = database.get_connection()
conn.executemany('INSERT OR IGNORE INTO notification_dead_letter ...')
```

**الكسر**: BL يَكتب SQL مباشر على DB.

**الأثر**:
- BL يَعرف عن schema (`notification_dead_letter` table).
- BL يَعرف عن SQL.
- لو schema يَتغير، BL يَنكسر.

**الحد المتوقع**: persistence concerns عبر Repository. dead-letter يَكون dead_letter_db.py (مَكتب في Repository layer)، يُتَعَامَل معه عبر API. **مرشح للحسم في `future/`** بالتوافق مع Database/future.

---

### 2.6 `colors.py` consumes `settings_db.get_color` (acceptable via DI)

**الموقع**: `utils/colors.py`.

```python
def set_settings_reader(fn):
    global _settings_reader
    _settings_reader = fn

# main.py:
colors.set_settings_reader(settings_db.get_color)
```

**ليس كسر** — clean dependency injection. utils/colors.py لا يَستورد modules/.

> exemplary pattern. النَموذج لـ "logic.py" المستقبلي.

---

### 2.7 `logic._publish_mark_failure` و `_dead_letter_*` ← `event_bus`

**الموقع**: `modules/logic.py`.

acceptable. event_bus = cross-cutting، BL → cross-cutting OK.

---

### 2.8 `write_lock` external invariant

**الموقع**: `utils/write_lock.py`.

`logic._run_cycle_locked` يَفترض contract:
- `write_lock` → `cases_db._cycle_lock` → ...

invariant موَثَّق في `utils/write_lock.py`. logic.py يَلتزم. clean (Cross-cutting layer owns the lock chain).

---

## 3. تَلَخُّص الجدول

| الكسر | الاتجاه | الخطورة | الحالة في future/ |
|-------|---------|---------|---------------------|
| logic.py ← cases_db, settings_db, database | Domain ← Repos/Engine | عالية | مرشح للحسم — DI / Application Service |
| cases_db._build_enriched_cases ← logic | Repo ← Domain | متوسطة | مرشح — computed fields في Domain |
| cases_db._validate_case_fields = validation in Repo | duplicate-rules | متوسطة | مرشح — validation owner واحد |
| _dead_letter_persist_* ← database direct | BL ← Engine | متوسطة | مرشح — dead-letter via Repo |
| BL constants في utils/setting_keys | misplaced | منخفضة | مَفتوح |
| colors.py via DI | clean | لا | acceptable |
| write_lock external invariant | acceptable | لا | acceptable |

## 4. الـ Issues المُتَجَذِّرة

### 4.1 Domain logic مُمَزَّق
business rules في:
- `logic.py` (notification rules، EXPIRED policy).
- `deadline_status.classify` (status rules — pure).
- `cases_db._build_enriched_cases` (computed fields).
- `cases_db._validate_case_fields` (validation).
- `import_validator` (input rules).
- `record_form` (UI validation).

كل مكان يُكَرِّر أو يَتَكامل بطريقة implicit.

### 4.2 logic.py ≠ Pure Domain
الـ "Heart of the monitoring system" = orchestrator، لا pure domain.

`deadline_status.classify` و `_should_notify` = pure.
الباقي = orchestration.

### 4.3 Reverse dependency بين logic و cases_db
`logic` يَستورد `cases_db` (read).
`cases_db._build_enriched_cases` يَستورد `logic._get_thresholds` (read).

resolved by lazy imports، لكنه يُشير إلى ill-defined boundary.

## 5. ملاحظات للمستقبل

### 5.1 الكسور المُتَوَقَّع معالجتها في `BL/future`

كل الكسور أعلاه مُرَشَّحة للحسم في `future/`. الـ approach التنفيذي **مَفتوح**:
- Application Service لـ orchestration.
- Pure Domain Logic للـ rules.
- Repository abstraction للـ data access.
- DI pattern عبر كل الـ layer.

### 5.2 ما يَنتقل سلوكياً (الضمانات، لا الشكل)
- DB-first ← Queue-second.
- Lock ordering canonical.
- F-011 cross-layer atomic contract.
- Generation guard على cached settings.
- EXPIRED policy.
- Date conventions (UTC events، local "today").
- All-or-nothing cycle.
- Dead-letter retry semantics.

### 5.3 ما لا يَنتقل بشكله الحالي
- direct repo imports من logic.py.
- circular dep (logic ↔ cases_db).
- _build_enriched_cases في Repository.
- _validate_case_fields في Repository.
- direct SQL في _dead_letter_persist_*.
- module-level globals في logic.py.

كلها **مَفتوحة للحسم في `future/`** — لا current/ يُحَدِّد الـ remedy.

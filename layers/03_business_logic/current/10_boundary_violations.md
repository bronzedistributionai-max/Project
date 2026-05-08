# 10 — Boundary Violations (Business Logic)

## 1. الغرض

تَجميع كل كسور الحدود التي تَخص BL.

## 2. الفكرة الأساسية

`IDEA.md` + `00_INITIAL_LAYER_MAP.md` يُحَدِّدان BL كـ:
> "تحسب، تصنّف، وتطبّق قواعد التطبيق (مثل حساب الأيام المتبقية، تصنيف المواعيد، عتبات التنبيهات)."
> "ما لا تفعله: عرض، تخزين مباشر بقاعدة البيانات، أو اتصال مباشر بالشبكة خارج العقود المحددة."

الواقع الحالي يُخالف.

## 3. الكسور المُكتَشَفة

### 3.1 `logic.py` ← `cases_db، settings_db` (الكسر الأكبر)

**الموقع**: `modules/logic.py:42`:
```python
from modules import cases_db, settings_db
```

**الكسر**: Domain ← Repository. اتجاه معكوس.

**الأثر**:
- `logic` لا يُمكن اختباره بمعزل.
- changes في cases_db schema تَكسر logic.
- circular import potential (cases_db._build_enriched_cases lazy-imports logic).

**الحالة في future**: مرشح للحسم في `future/` عبر عقد/وسيط واضح بين Business Logic وPersistence. الشكل التنفيذي مَفتوح.

### 3.2 `logic.py` ← `database` (Engine direct)

**الموقع**: `modules/logic.py` lines 133, 153, 182 (في `_dead_letter_persist_*`):
```python
from modules import database
conn = database.get_connection()
```

**الكسر**: Domain ← Engine. أعمق من Repository.

**الأثر**:
- BL يَملك schema awareness (`notification_dead_letter` table).
- BL يَكتب SQL مباشرة (INSERT OR IGNORE، DELETE).

**الحالة في future**: مرشح للحسم في `future/`. الـ persistence لـ dead-letter قد يَنتقل خارج BL — الشكل التنفيذي مَفتوح.

### 3.3 `logic.py` ← `cases_db._cycle_lock` (internal repository lock)

**الموقع**: `logic.get_cases_to_notify`:
```python
with cases_db.acquire_cycle_lock():
    _run_cycle_locked(...)
```

**الكسر**: Domain يَعرف عن Repository internal lock.

**الأثر**:
- coupling tight.
- cycle_lock contract spans 2 layers.
- لو cases_db تَستبدل lock، logic يَنكسر.

**الحالة في future**: مرشح للحسم في `future/`. orchestration concern قد يُفْصَل عن Domain — الشكل التنفيذي مَفتوح.

### 3.4 `logic.py` ← write_lock (Cross-cutting)

**الموقع**: `from utils.write_lock import write_lock`.

**الكسر**: BL يَعرف عن write_lock.

**الأثر**: acceptable — cross-cutting concerns موَحَّدة.

### 3.5 `logic.py` يَنشُر events

**الموقع**:
- `event_bus.publish(NOTIFICATION_DROPPED، ...)`.
- `event_bus.publish(AUDIT_LOG_FAILURE، ...)`.

**الكسر**: BL يَعرف عن event_bus + Events constants.

**الأثر**: acceptable — observability cross-cutting.

### 3.6 `cases_db._build_enriched_cases` ← `logic._get_thresholds` (lazy)

**الموقع**: `cases_db.py:1194`:
```python
from modules import logic
_thr = logic._get_thresholds()
```

**الكسر**: Repository ← Domain. circular مع 3.1.

**الأثر**:
- mutual dependency محلولة بـ lazy imports.
- threshold cache shared (M-01).
- testing complexity.

**الحالة في future**: مرشح للحسم في `future/`. shared cache قد يَنتقل لطبقة مُسْتَقِلَّة — الشكل التنفيذي مَفتوح.

### 3.7 `logic.py` ← `cases_db._clear_deadline_warnings` (via `set_essential_role`)

**الموقع**: `column_meta_db.set_essential_role` يَستدعي `cases_db._clear_deadline_warnings()` (L-7).

**الكسر**: ليس logic مباشرة، لكن cases_db cleanup مرتبط بـ deadline column changes — domain-level concern.

**الأثر**: acceptable لأن cleanup مَنطقي.

### 3.8 `notification_dead_letter` table ownership

**الموقع**: `modules/database.py:2690-2700` (v22 migration):
```sql
CREATE TABLE IF NOT EXISTS notification_dead_letter (case_id PK، added_at)
```

**الكسر**: schema لـ BL state (dead-letter) يَعيش في DB. BL يَكتب SQL مباشرة.

**الأثر**:
- BL state in DB = good for persistence.
- BL writes SQL directly = bad for boundaries.

**الحالة في future**: مرشح للحسم في `future/`. مَلكية الـ queue/dead-letter قد تَنتقل — الشكل التنفيذي مَفتوح.

### 3.9 `colors.py` ← `event_bus.SETTINGS_CHANGED`

**الموقع**: `colors.subscribe_cache_refresh()`.

**الكسر**: pure utility module subscribes to events.

**الأثر**: acceptable — DI pattern keeps utils/ framework-independent.

### 3.10 `date_utils.py` standalone (clean)

**الكسر**: لا.

**الأثر**: pure module. mass consumed without coupling. role model.

### 3.11 `deadline_status.py` standalone (clean)

**الكسر**: لا.

**الأثر**: purest module. classify is pure function. role model.

### 3.12 `cases_db._validate_case_fields` = validation rules في Repository

**الموقع**: `modules/cases_db.py:150-189`.

validation rules (deadline + exp_date_is_na consistency، tm_col not empty) في Repository، ليست في BL.

**الأثر**:
- duplicates مع `record_form._validate_fields` (UI level).
- duplicates مع DB CHECK constraints.
- domain rules scattered across layers.

**الحالة في future**: مرشح للحسم في `future/`. مالك validation rules مفتوح — الشكل التنفيذي حر.

### 3.13 Business constants في `utils/setting_keys`

**الموقع**: `utils/setting_keys.py`.

```python
DEFAULT_ALERT_THRESHOLD_DAYS = 30
DEFAULT_DANGER_THRESHOLD_DAYS = 7
DEAD_LETTER_MAX = 10000
```

**الموقع المعنوي**: ثوابت business logic (deadline thresholds، dead-letter cap) في `utils/`.

**الأثر**: BL imports from cross-cutting constants module. acceptable للـ shared constants لكن غير مَعنوي.

**الحالة في future**: مرشح للحسم في `future/`. توزيع الثوابت بين BL و cross-cutting مفتوح.

## 4. كسور هيكلية إضافية

### 4.1 BL كـ "fat module"
`logic.py` 1,029 سطر يَخلط:
- Pure rules (`_should_notify`).
- Threshold cache.
- Dead-letter management.
- Cycle orchestration.

في تَصميم أنقى: rules مَفصولة عن orchestration. الشكل التنفيذي مَفتوح للحسم في `future/`.

### 4.2 Threshold cache في BL لكنه persistence concern
caching = infrastructure. لكن `_cached_thresholds` في `logic.py`.

### 4.3 Dead-letter cycle في BL
queue management = infrastructure. لكن daemon لـ persisted dead-letter في `logic.py`.

### 4.4 Multiple time conventions in date_utils
3-tier conventions (UTC، local، julianday) موَثَّقة. لكن لا type-safety enforced.

### 4.5 EXPIRED toggle settings-driven
`notify_expired` setting قَرار بـ business config. يُمَرَّر إلى `_should_notify` كـ threshold dict member. acceptable لكن mixes notification toggle مع classification thresholds.

### 4.6 Domain logic مُمَزَّق عبر ملفات

business rules مُوَزَّعة:
- `logic.py` — notification rules، EXPIRED policy.
- `deadline_status.classify` — status rules (pure).
- `cases_db._build_enriched_cases` — computed fields.
- `cases_db._validate_case_fields` — validation.
- `import_validator` — input rules.
- `record_form` — UI validation.

كل مكان يُكَرِّر أو يَتَكامل بطريقة implicit. **مالك الـ rule واحد** غائب.

**الحالة في future**: مرشح للحسم في `future/`. توحيد ملكية الـ rules مفتوح.

## 5. ملخّص الجدول

| الكسر | الاتجاه | الخطورة | تقرير | الحالة في future |
|-------|---------|---------|------|---------------------|
| logic ← cases_db | Domain ← Repo | عالية | 09 | مرشح للحسم — عقد/وسيط واضح |
| logic ← settings_db | Domain ← Repo | عالية | 04 | مرشح — config injection |
| logic ← database (Engine) | Domain ← Engine | عالية | 05 | مرشح — مَلكية الـ persistence مفتوحة |
| logic ← cycle_lock (internal) | Domain ← Repo internal | متوسطة-عالية | 03 | مرشح — حدود orchestration مفتوحة |
| logic publishes events | acceptable | منخفضة | 03 | acceptable cross-cutting |
| cases_db ← logic._get_thresholds | Repo ← Domain (circular) | عالية | 09 | مرشح — shared cache مَلكيته مفتوحة |
| dead_letter table ownership | Domain owns table | متوسطة | 05 | مرشح — مَلكية مفتوحة |
| colors subscribes events | acceptable (DI pattern) | منخفضة | 08 | acceptable |
| date_utils standalone | clean | — | 06، 07 | role model |
| deadline_status standalone | clean | — | 02 | role model |
| validation rules في cases_db | duplicate-rules | متوسطة | 09 | مرشح — مالك validation مفتوح |
| business constants في utils/setting_keys | misplaced | منخفضة | 04 | مَفتوح |
| Domain logic مُمَزَّق عبر ملفات | scattered ownership | متوسطة-عالية | 09 | مرشح — توحيد مَلكية الـ rules مفتوح |

## 6. ما يَعمل بشكل صحيح

### 6.1 `deadline_status.py` = purest pattern
no I/O، no DB، pure function. role model.

### 6.2 `date_utils.py` = clean utility
no module imports beyond stdlib + optional pandas. consumed broadly.

### 6.3 `colors.py` = DI pattern
`set_settings_reader(fn)` keeps utils/ independent.

### 6.4 BL → cross-cutting (event_bus، write_lock) = acceptable
expected pattern.

## 7. ملاحظات للمستقبل

### 7.1 الـ Closure (للـ future)
الـ business_logic/future مَفتوح. الـ candidates للـ refactor (لا قرارات):
1. فَصل Pure Rules عن Orchestration.
2. فَك Domain ← Repository coupling عبر عقد/وسيط واضح.
3. مَلكية مُسْتَقِلَّة لـ persistence (dead-letter).
4. typed contracts للـ thresholds وَإدخالها بـ injection.
5. الحفاظ على date_utils + deadline_status purity.

> الشكل التنفيذي **مَفتوح للنقاش**. كاتب `future/` يُقَرِّر.

### 7.2 ما يَنتقل سلوكياً (الضمانات، لا الشكل)
- pure classify rule.
- DB-first ordering.
- All-or-nothing batch.
- Lock ordering invariant.
- EXPIRED unlimited.
- Threshold generation guard.
- Dead-letter persistence + retry.
- DD/MM/YYYY policy.
- Time conventions (UTC، local، julianday).
- Color cache cosmetic exception.

### 7.3 ما لا يَنتقل بشكله الحالي
- direct cases_db imports من logic.
- direct database imports للـ persistence.
- shared M-01 cache via globals.
- 1,029-line monolithic logic.py.
- circular cases_db ↔ logic.

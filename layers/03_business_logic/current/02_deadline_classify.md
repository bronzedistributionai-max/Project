# 02 — Deadline Classify (Pure Function + Enum)

## 1. الغرض

`utils/deadline_status.py` (139 سطر) — أنقى business rule في النظام: تصنيف case إلى deadline status. dependency-free تماماً.

## 2. الفكرة الأساسية

دالة pure واحدة + enum واحد:
- `DeadlineStatus`: enum بـ 5 قيم (NA، EXPIRED، DANGER، WARNING، SAFE).
- `classify(days، is_na، danger_threshold، alert_threshold) → DeadlineStatus`.

> "Pure function: does not read from DB and does not import settings. The caller passes the thresholds after reading them from settings_db."

## 3. السلوكيات الموجودة

### 3.1 ترتيب الفحص الإلزامي

```
1. NA       → is_na == True (regardless of days)
2. NA       → days is None (defensive guard)
3. EXPIRED  → days < 0
4. DANGER   → days <= danger_threshold
5. WARNING  → days <= alert_threshold
6. SAFE     → كل ما تبقى
```

### 3.2 Examples من الـ docstring

```python
classify(5, False, 7, 30)    # → DANGER (5 <= 7)
classify(None, True, 7, 30)  # → NA (is_na=True)
classify(31, False, 7, 30)   # → SAFE (31 > 30)
classify(-1, False, 7, 30)   # → EXPIRED (days < 0)
classify(15, False, 7, 30)   # → WARNING (7 < 15 <= 30)
```

### 3.3 Threshold clamp (CR-4)

`classify` يَفرض invariants على الـ thresholds:
1. `alert_threshold >= 0`.
2. `danger_threshold >= 0`.
3. `danger_threshold < alert_threshold` (لو `alert > 0`).
4. لو `alert == 0` → collapse `danger = 0` أيضاً (single-day alert config).

> **السبب** (CR-4): user قد يُدخل thresholds بَعكس المنطق. الـ clamp يَضمن DANGER reachable.

### 3.4 DeadlineStatus enum

```python
class DeadlineStatus(Enum):
    NA = 'na'
    EXPIRED = 'expired'
    DANGER = 'danger'
    WARNING = 'warning'
    SAFE = 'safe'
```

> **invariant مُهِم**: Member names (NA، EXPIRED، DANGER، WARNING، SAFE) **يَجب** أن تَطابق `ColorKeys` constant names في `setting_keys.py`. لو تَغَيَّر اسم enum واحد، colors lookup يَكسر.

### 3.5 Inconsistency detection (CLI-07)

عندما `is_na=True` و `days is not None`:
- contradictory state — case marked "N/A" لكن يَحوي real deadline.
- `classify` يُعيد `NA` (is_na wins).
- لكن يُسجِّل `WARNING` log: "INCONSISTENT STATE — is_na=True but days=...".
- dedup عبر `_INCONSISTENCY_SEEN: set[(int, bool)]` للـ بَوْزِ unbounded growth.
- bounded بـ `_INCONSISTENCY_SEEN_MAX = 1000`.

> **السبب**: case marked N/A بدون مَسْح exp_date يَختفي من الـ notifications بصمت — exactly the failure the app exists to prevent.

## 4. القواعد والضمانات

### 4.1 Pure function = no I/O، no DB
caller يُمَرِّر thresholds. `classify` لا يَستَورد settings_db.

### 4.2 Check ordering load-bearing
ترتيب الـ if-else متَعَمَّد. swap order يَكسر:
- لو `days < 0` يُفحَص قبل `is_na`، expired N/A cases تُصَنَّف EXPIRED بدلاً من NA.
- لو `danger` يُفحَص قبل `EXPIRED`، expired cases (negative days < danger threshold) تُصَنَّف DANGER.

### 4.3 NA wins over real deadline
`is_na=True` + non-None days = inconsistency. الـ rule: NA. الـ comment يَشرَح:
> "is_na wins — the safest policy for a legal deadline app".

السبب: لو نُعَامِل كـ EXPIRED، user يُلاحظ ويُصَحِّح. لو نُعَامِل كـ N/A، notification fires ليَكشَف.

> Wait, العكس — comment يَقول NA يُعَامَل، لكن log warns. الـ assumption: user سيُصَحِّح بعد warning.

### 4.4 Clamp ضد thresholds مَكسورة
`alert=0`، `danger=5`؟ → الـ classify يَكشف `danger >= alert` → clamp. لا crash.

### 4.5 Strict-band semantics
`days <= danger` (≤، ليس <). day 0 = DANGER (not SAFE).

### 4.6 Invariant: enum names = ColorKeys constants
لو enum يَتَوَسَّع، `ColorKeys` في setting_keys.py يَجب أن يَتَوَسَّع معه.

### 4.7 Inconsistency log dedup bounded
1000 distinct (days، is_na) pairs max per session. cleared on process restart.

## 5. الحالات الخاصة والـ edge cases

### 5.1 days = 0 (today is deadline)
- لو `is_na=False` و `danger=7`، `alert=30`: 0 <= 7 → DANGER.
- لو `alert=0` و `danger=0` (collapsed): 0 <= 0 → DANGER. day-of-deadline = DANGER. (Single-day alert config).

### 5.2 days = exactly alert
`days <= alert_threshold` → WARNING. (≤، not <).

### 5.3 alert == 0
collapse danger to 0. day 0 = DANGER. days > 0 = SAFE. (single same-day alert).

### 5.4 alert < 0 user input
clamp to 0 silently.

### 5.5 danger > alert (مكسور)
clamp `danger = alert - 1` لو `alert > 0`، وإلا `danger = 0`.

### 5.6 days = 1000 (very far future)
SAFE (assumes thresholds < 1000).

### 5.7 days = -1000 (long expired)
EXPIRED. لا upper bound (by design — لا "1000 days expired = SAFE").

### 5.8 unknown enum value (L-5)
`_should_notify` (في logic.py، ليس classify) يَلتقط value غير مَعروف:
- ERROR log.
- treated as SAFE (no notification — fail-safe).
- يَكشف schema drift بدلاً من silent miss.

## 6. المشاكل أو التعقيدات

### 6.1 Inconsistency state warning في classify
الـ warning يُولَد في `classify` (per-call) رغم أن الـ source هو DB inconsistency. لو call rate عالٍ، الـ dedup set ينمو.
- L-2 fix: نُقِل الـ warning إلى `_refresh_thresholds_cache` (per-settings-change). الـ inconsistency check باقٍ في classify لكنه dedup-ed.

### 6.2 Member names = ColorKeys = hidden contract
لا runtime check. لو developer يُغَيِّر enum name بدون تَحديث ColorKeys، classify يَعمل، colors تَفشل بصمت.

### 6.3 Two NA branches
```
if is_na: return NA
if days is None: return NA
```
السبب الثاني: defensive guard. case مع is_na=False و days=None (شذوذ) → NA fallback.

### 6.4 No "EXPIRED_SHORT" vs "EXPIRED_LONG"
single EXPIRED state — لا تَمييز بين "expired yesterday" و "expired 5 years ago". design choice — RECT GOOD.md.

## 7. الكسور الحدودية

- لا. pure module.
- يَستورد فقط `enum.Enum` (stdlib) و `logging` (stdlib).
- لا cases_db، لا settings_db، لا I/O.

> **هذا الـ modul هو الـ purest في كل المشروع**. مَطلوب نقل الـ pattern.

## 8. الدليل المختصر

- الملف: `utils/deadline_status.py` (139 سطر).
- Class: `DeadlineStatus(Enum)` (5 values).
- Function: `classify(days، is_na، danger_threshold، alert_threshold) → DeadlineStatus`.
- Module-level state: `_INCONSISTENCY_SEEN: set[tuple[int, bool]]` (bounded 1000).
- Markers: CR-4 (clamp)، CLI-07 (inconsistency detection)، L-2 (warning relocated to logic).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Pure function** بدون I/O.
- **Check ordering** invariant.
- **NA wins** over real deadline (with warning).
- **Clamp** ضد thresholds مَكسورة.
- **Strict-band semantics** (≤، not <).
- **EXPIRED no upper bound** (by design).
- **Inconsistency detection** + bounded dedup.
- **Enum names = ColorKeys** invariant (مع enforcement).
- **L-5 unknown enum** → fail-safe.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- module-level `_INCONSISTENCY_SEEN` global — قد يَكون structured diagnostic stream.
- `Enum` member-string convention — قد يَكون typed enum أو const class في framework آخر.
- inconsistency log dedup hardcoded 1000 — قد يَكون configurable.

### 9.3 الـ open questions
- "EXPIRED tier" (recently expired vs long expired)? RCT REJECTED في GOOD.md — يَنقل كقرار.
- runtime enforcement لـ Enum-ColorKeys invariant?
- multi-language inconsistency warnings?
- structured diagnostic events بدلاً من log strings?

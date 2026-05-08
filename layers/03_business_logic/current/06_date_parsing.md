# 06 — Date Parsing & Normalization

## 1. الغرض

`utils/date_utils.py` (811 سطر) — defensive date parsing للـ import pipeline + normalization للـ DB writes.

## 2. الفكرة الأساسية

deadline column = أهم field في النظام. user input messy:
- Excel date formats متَنوعة.
- Arabic vs English month names.
- Two-digit years.
- Excel serial numbers (1899-12-30 base).
- Pandas Timestamp / NaT.
- Prefixed strings ("Due: 15/03/2026").
- Mixed whitespace، NBSP، zero-width chars.
- Arabic-Indic / Persian digits.

`to_date(value)` يَتعامل مع كل ذلك defensively.

## 3. السلوكيات الموجودة

### 3.1 Supported input formats

من الـ docstring:

| Format | Example |
|--------|---------|
| ISO | `2026-03-15`، `2026/03/15`، `2026.03.15` |
| European numeric | `15/03/2026`، `15-03-2026`، `15.03.2026`، `15 03 2026` |
| Two-digit year | `15/03/26` (00-69 → 20xx، 70-99 → 19xx) |
| English named months | `April 26, 2026`، `Apr 26 2026`، `26 April 2026` |
| Arabic named months | `26 نيسان 2026`، `26 كانون الثاني 2026`، `ديسمبر 5 2026` |
| Ordinals | `26th April 2026`، `April 26th, 2026`، `1st of May 2026` |
| Excel serial numbers | `45678` أو `45678.0` (base 1899-12-30) |
| ISO datetime | `2026-03-15T00:00:00`، `2026-03-15 09:30:00` |
| Pandas Timestamp / NaT | passthrough |
| Python `date` / `datetime` | passthrough |
| Prefixed | `NEW DEADLINE: April 26, 2026`، `Due: 15/03/2026` |
| Arabic-Indic / Persian digits | `٢٦/٠٤/٢٠٢٦` |
| Mixed whitespace | NBSP، zero-width، tabs، stray commas |

### 3.2 Ambiguity policy

> "When a date looks like `DD/MM/YYYY` vs `MM/DD/YYYY`، we ALWAYS interpret as DD/MM/YYYY (European/Arabic convention). This is an intentional product decision — US-style MM/DD is not supported."

`15/03/2026` → 15 March (not 15 March vs 3 March). `03/15/2026` → 15 March (impossible to parse as US since 15 > 12).

### 3.3 Two-digit year cutoff

`00-69` → `20xx`. `70-99` → `19xx`.
- `26` → `2026`.
- `99` → `1999`.
- `70` → `1970`.
- `69` → `2069`.

choice baseline: 2026 = 26 → 20xx makes sense.

### 3.4 Excel serial numbers

Base `1899-12-30`. example: `45678` → some date in 2025 (calculated forward).

> Detection heuristic: pure number 0-100000-ish range. F-039 fix added user confirmation لو median_year < 1970 (suggests serial misinterpretation of small ints).

### 3.5 Arabic month names

both `نيسان` (Levantine) و `أبريل` (Modern Standard). `كانون الثاني` (January) = composite.

### 3.6 Arabic-Indic / Persian digits

`٢٦/٠٤/٢٠٢٦` translated to `26/04/2026` via `unicodedata.normalize`.

### 3.7 Prefix tolerance

regex strips common prefixes: `NEW DEADLINE:`، `Due:`، `Renewal Date:`، إلخ.

### 3.8 NaT / None / empty

- `pandas.NaT` → None.
- `None` → None.
- `''` → None.
- whitespace-only → None.

### 3.9 Public API

```python
to_date(value: Any) -> date | None
clean_deadline(value: Any) -> str  # normalize string
days_remaining(target: date) -> int  # date - today
validate_deadline_value(value: Any) -> None  # raises if invalid
normalize_deadline_field(fields: dict, dl_col: str) -> None  # in-place
```

### 3.10 `clean_deadline(value)`

return string ready for storage:
- ISO format `'YYYY-MM-DD'` لو parsed successfully.
- empty string لو unparseable.
- preserves input للـ debugging لو exception.

### 3.11 `normalize_deadline_field(fields, dl_col)` (M-02 / CF-02)

shared between `cases_db._normalize_deadline_fields` و `import_writer`. single source of truth.

```python
if dl_col in fields:
    raw = fields[dl_col]
    cleaned = clean_deadline(raw)
    fields[dl_col] = cleaned if cleaned else None
```

### 3.12 `days_remaining(target_date)`

```python
return (target_date - date.today()).days
```

simple integer. local time (matches user's "today").

### 3.13 `validate_deadline_value(value)`

raises `ImportValidationError` لو value cannot be parsed. used by `record_form` للـ UI validation.

## 4. القواعد والضمانات

### 4.1 DD/MM/YYYY product decision (load-bearing)
ambiguous parsing always DD/MM. لو user yields MM/DD-format Excel، some dates wrong. by design.

### 4.2 Single source of truth for normalization
`normalize_deadline_field` shared. لو cases_db و import_writer diverge، silent corruption.

### 4.3 Defensive parsing — never raises على unparseable input
`to_date(garbage)` → None، not exception. caller handles None.

### 4.4 Preserve original on parse failure
`clean_deadline(garbage)` → original string. user can see + correct.

### 4.5 NaT/None/empty all → None
single semantic for "no deadline".

### 4.6 Time zone awareness
`days_remaining` uses local `date.today()`. matches user's wall-clock day.

### 4.7 Prefix tolerance bounded
common prefixes hardcoded. unknown prefix → fail to parse.

### 4.8 Excel serial detection heuristic
F-039: median_year < 1970 = suspicious. user confirmation required.

## 5. الحالات الخاصة والـ edge cases

### 5.1 `15/13/2026` (invalid month)
parsed as DD/MM → month 13 invalid → None.

### 5.2 `2/3/2026` (ambiguous DD/MM)
2 March (DD/MM) — not 3 February (MM/DD).

### 5.3 `15/03/26` (two-digit year)
2026 (00-69 → 20xx).

### 5.4 `15-أبريل-2026` (mixed Arabic + Latin)
parsed: 15 April 2026.

### 5.5 `February 30, 2026` (invalid day)
None (no Feb 30).

### 5.6 leap year edge: `2024-02-29` vs `2025-02-29`
2024-02-29 → valid. 2025-02-29 → None.

### 5.7 `45678.5` (Excel serial with fraction)
fraction = time-of-day. converted to date (truncated).

### 5.8 future Excel dates (year 9999+)
parsed but `days_remaining` returns very large int. SAFE classification.

### 5.9 negative Excel serial (before 1899-12-30)
None (out of range).

### 5.10 Mixed prefix: `Due: 15-أبريل-2026`
prefix stripped + Arabic month parsed.

### 5.11 NBSP between number and month: `15 March 2026`
normalized to single spaces.

### 5.12 RTL marker: `‏` (Right-to-Left mark)
stripped via `unicodedata.normalize`.

## 6. المشاكل أو التعقيدات

### 6.1 الحجم: 811 سطر
12+ formats × parsing logic per format = monolithic.

### 6.2 Ambiguity policy invisible في UI
user import file مع dates that look US format (e.g. `03/15/2026` for March 15) — يُعَامَل كـ DD/MM = March 15. matches intent. لكن `02/03/2026` ambiguous: user may mean March 2 (US) but parsed as 2 March (EU). silent corruption لـ small-day months.

### 6.3 Two-digit year cutoff hardcoded
2069/1970 boundary. لو app يَستمر بعد 2069، interpretation تَنكسر. acceptable trade-off.

### 6.4 Excel serial detection heuristic
F-039 median_year < 1970 = suspicious. correct dates from 1960s flagged.

### 6.5 Performance
parsing complex strings expensive. Excel imports with 10K rows = 10K parse calls. cached? unclear.

### 6.6 No locale awareness
Arabic months hardcoded. لو user adds Persian, German, Spanish months → fails.

## 7. الكسور الحدودية

- لا يَستورد cases_db أو settings_db.
- يَستورد `pandas` (optional)، `unicodedata` (stdlib)، `datetime` (stdlib)، `re` (stdlib).
- pure utility — no I/O.

> **clean module** — مَطلوب نقل الـ pattern.

## 8. الدليل المختصر

- الملف: `utils/date_utils.py` (811 سطر).
- Public functions: `to_date`، `clean_deadline`، `days_remaining`، `validate_deadline_value`، `normalize_deadline_field`.
- Time helpers (separate concern — تقرير 07): `utc_now_iso`، `utc_filename_stamp`، `today_local_iso`.
- Markers: M-02، CF-02، F-039 (date detection).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **DD/MM/YYYY product decision** explicit.
- **Defensive parsing — never raises**.
- **Preserve original on failure**.
- **Single source of truth** للـ normalization.
- **Two-digit year cutoff** documented.
- **Arabic + English month support**.
- **Excel serial handling**.
- **Prefix tolerance**.
- **NaT/None/empty unified**.
- **Ambiguity policy** explicit (user-confirmable for suspicious cases — F-039).

### 9.2 ما لا يَجب نسخه
- 811 سطر monolithic — split per format.
- hardcoded Arabic month strings — locale-aware library.
- hardcoded prefix patterns — configurable.
- two-digit year hardcoded — domain-driven config.

### 9.3 الـ open questions
- locale support أوسع (Persian، Spanish، German)?
- US format support optional (per user setting)?
- typed input (date column = date type في DB، parsing client-side فقط)?
- caching parsed values?
- structured parsing errors (vs "None")?
- date validation وقت إدخال user (live in record_form)?

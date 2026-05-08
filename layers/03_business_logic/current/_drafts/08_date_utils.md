# 08 — Date Utils (Parsing + Conventions)

## 1. الغرض

`utils/date_utils.py` (811 سطر) — smart date parsing لكل صيغة Excel/user يَرميها + canonical helpers لـ UTC/local/retention math conventions.

## 2. الفكرة الأساسية

deadline column = أهم حقل. `to_date()` مُصَمَّمة لـ defensive: تَقبل ~15 صيغة + Arabic + Persian digits + Excel serial. مع canonical helpers لـ time-storage conventions (Batch 03 / Snake.md 2.12, 6.2).

## 3. السلوكيات الموجودة

### 3.1 `to_date(value) → date | None`

يَقبل:
- ISO: `2026-03-15`، `2026/03/15`، `2026.03.15`.
- European/Arabic numeric: `15/03/2026`، `15-03-2026`، `15.03.2026`، `15 03 2026`.
- Two-digit year: `15/03/26` (00-69 → 20xx، 70-99 → 19xx).
- Named month English (full + abbreviated): `April 26، 2026`، `Apr 26 2026`، `26 April 2026`.
- Named month Arabic / Levantine: `26 نيسان 2026`، `26 كانون الثاني 2026`، `ديسمبر 5 2026`.
- Ordinals: `26th April 2026`، `April 26th، 2026`، `1st of May 2026`.
- Excel serial numbers: `45678` أو `45678.0` (base 1899-12-30).
- ISO datetime: `2026-03-15T00:00:00`، `2026-03-15 09:30:00`.
- Pandas Timestamp / NaT، Python `date`/`datetime` passthrough.
- Prefixed: `NEW DEADLINE: April 26، 2026`، `Due: 15/03/2026`.
- Arabic-Indic / Persian digits: `٢٦/٠٤/٢٠٢٦`.
- NBSP، zero-width، tabs، stray commas، mixed whitespace.

### 3.2 Ambiguity policy

> "When a date looks like DD/MM/YYYY vs MM/DD/YYYY، we **ALWAYS** interpret as DD/MM/YYYY (European/Arabic convention). This is an intentional product decision — US-style MM/DD is not supported."

15/03 → March 15. 03/15 → March 15 (still DD/MM, but resolves identically because 15 > 12). 03/04 → April 3 (DD=3, MM=4).

### 3.3 Canonical Time Helpers (Batch 03)

3 representations:

#### (1) UTC timestamps — for events
```
utc_now_iso() → 'YYYY-MM-DD HH:MM:SS' في UTC
```
- matches SQLite's `CURRENT_TIMESTAMP` exactly.
- Use for: `changed_at`، `sent_at`، `created_at`، `deleted_at`.

#### (2) Local calendar dates — for "today" concepts
```
today_local_iso()  →  'YYYY-MM-DD' في local timezone
```
- Use for: `last_notified`، `LAST_RESET_DATE`.
- user's "today" = local wall-clock day. UTC هنا = wrong wall-clock moment.

#### (3) Retention math — UTC-vs-UTC
```
sql: julianday('now') - julianday(col)
python: datetime.now(timezone.utc) - timestamp
```
- Use for: "is X older than N days?".
- **NEVER chain `'localtime' → '-N days' → 'utc'`** — DST inside window shifts result by 1 hour.

### 3.4 `utc_filename_stamp()` — Issue 012

```
'YYYY-MM-DD_HH-MM-SS' في UTC
```

> "Issue 012 (2026-04-18): naive datetime.now().strftime() على DST-observing system produces identical filenames for the hour that repeats on fall-back. Two auto-backups أو two exports taken at the same local wall-clock instant would overwrite each other silently. UTC is monotonic on a correctly-synced host."

### 3.5 `clean_deadline(value) → str` 

normalization: strip whitespace، normalize line endings، remove control chars، convert Persian digits to Latin، etc. used للـ DB writes (single representation).

### 3.6 `days_remaining(deadline_date) → int`

`(deadline - today).days`. uses local today (user's wall-clock).

### 3.7 `validate_deadline_value(value)`

raises `ImportValidationError` لو value cannot be parsed. used بـ record_form before save.

### 3.8 `normalize_deadline_field(fields, col)` — M-02 / CF-02

shared between `cases_db._normalize_deadline_fields` و `import_writer`. single source of truth.

## 4. القواعد والضمانات

### 4.1 DD/MM/YYYY ambiguity policy
ALWAYS DD/MM/YYYY على ambiguity. US-style MM/DD/YYYY rejected. product decision.

### 4.2 Defensive parsing — never raises (mostly)
`to_date(value)`:
- valid → returns date.
- unparseable → returns None.

`validate_deadline_value(value)`:
- raises ImportValidationError.
- used للـ "fail-loud" paths (form validation).

### 4.3 UTC for events, Local for "today", UTC-vs-UTC for retention
> "If it answers 'when exactly did X happen?'، use UTC timestamps."
> "If it answers 'on what calendar day did this matter to the user?'، use local dates."
> "If it answers 'has enough elapsed time passed?'، use julianday / UTC-vs-UTC comparison."

> "Breaking these rules silently introduces 1–24h drifts depending on the user's timezone and DST position — invisible in tests، painful in prod."

### 4.4 Two-digit year cutoff: 00-69 → 20xx, 70-99 → 19xx
arbitrary but consistent.

### 4.5 Excel serial origin: 1899-12-30
Microsoft's deliberate Lotus-compat bug (1900-02-29 doesn't exist لكن Excel treats it).

### 4.6 Persian/Arabic-Indic digits → Latin
`٢٦` → `26`. handled before parsing.

### 4.7 Stripping prefixes
"NEW DEADLINE: April 26 2026" → strip prefix → parse "April 26 2026".

### 4.8 Issue 012 — UTC filename stamp
DST fall-back: 02:00 local → 01:00 (repeats). naive local stamp would collide. UTC monotonic.

### 4.9 Pure functions
no I/O، no globals (except regex compile cache implicit).

## 5. الحالات الخاصة والـ edge cases

### 5.1 Empty string / None / whitespace
returns None.

### 5.2 Pandas NaT
returns None (passthrough).

### 5.3 Python date/datetime instance passed
returns as-is (passthrough).

### 5.4 Excel serial 45678
- 45678 days from 1899-12-30 = 2025-01-25 approximately.
- supports float (45678.5 = noon).

### 5.5 Excel serial small int (e.g., 45)
- 45 days from 1899-12-30 = 1900-02-14.
- F-039 detection (in import_validator) flags suspicious. but `to_date` itself converts naively.

### 5.6 Year > 9999 or < 100
Python date constructor raises. wrapped → returns None.

### 5.7 Mixed digit scripts (`2٠26-03-15`)
normalized digit-by-digit before parse.

### 5.8 `26/02/2025` vs `02/26/2025`
- 26/02 → DD/MM (legitimate).
- 02/26 → DD=2, MM=26 → invalid month → None (or fall-through).

### 5.9 DST transitions في retention math
`julianday('now') - julianday(col)` UTC-vs-UTC = stable. `datetime('now', '-30 days')` mixed = 1-hour drift على DST shift.

## 6. المشاكل أو التعقيدات

### 6.1 811 سطر للـ date parsing
كثير. comprehensive but heavy.

### 6.2 ambiguity policy hardcoded
لو international deployment (US user, e.g.), MM/DD/YYYY needed. لا config option.

### 6.3 Performance
regex على كل value. 1M rows = 1M regex calls. acceptable لكن قد يَكون optimized.

### 6.4 Two-digit year cutoff arbitrary
69 → 2069. لو user enters 70 ostensibly 2070، gets 1970. need 4-digit input للـ avoid.

### 6.5 Locale-aware month names
Arabic + Levantine + English + Hebrew (?). more locales = more code.

### 6.6 No timezone in dates
all dates naive. timezone math via UTC ISO strings + julianday.

## 7. الكسور الحدودية

- لا.
- imports: stdlib (`datetime`، `re`، `unicodedata`).
- pure utility module.

## 8. الدليل المختصر

- الملف: `utils/date_utils.py` (811 سطر).
- Functions: `to_date`, `clean_deadline`, `days_remaining`, `validate_deadline_value`, `normalize_deadline_field`, `utc_now_iso`, `today_local_iso`, `utc_filename_stamp`.
- Markers: Batch 03 / Snake.md 2.12, 6.2 (canonical conventions), Issue 012 (UTC filename), M-02 / CF-02 (shared normalize), F-039 (date detection — in import_validator, not here).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمانات)
- **DD/MM/YYYY ambiguity policy** (Arabic/European convention).
- **Defensive parsing** (returns None، not raise).
- **3 time storage conventions** (UTC events، local "today"، UTC-vs-UTC retention).
- **Issue 012 — UTC filename stamps** (DST safe).
- **Persian/Arabic-Indic digit conversion**.
- **Excel serial number support**.
- **Prefix stripping** ("NEW DEADLINE: ...").
- **NaT / None / passthrough handling**.
- **Pure functions** — testable في isolation.
- **Shared normalize** between cases_db و import_writer.

### 9.2 ما لا يَجب نسخه
- 811 سطر pure parsing — قد يَستحق library (dateparser، pendulum).
- regex-heavy — قد يَكون parser combinator.
- ambiguity policy hardcoded — قد يَكون configurable.
- locales hardcoded — قد يَكون i18n module.

### 9.3 الـ open questions
- هل موَحَّد إلى library خارجية (dateparser، pandas)؟
- هل ambiguity policy configurable per-deployment؟
- هل timezone-aware datetimes throughout (لا naive)؟
- هل Excel serial support يَنتقل لـ Excel adapter (لا core)؟

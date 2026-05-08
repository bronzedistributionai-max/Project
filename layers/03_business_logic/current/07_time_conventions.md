# 07 — Time Conventions (UTC vs Local vs Julianday)

## 1. الغرض

كل اتفاقيات الـ time storage في النظام — موَثَّقة في `utils/date_utils.py` docstring. هذا التقرير يُلَخِّص.

## 2. الفكرة الأساسية

> "The schema deliberately mixes three representations. Use the right one for each class of value."

3 أنواع من time values، كل واحد له canonical convention:

1. **UTC timestamps** — للـ events.
2. **Local calendar dates** — للـ user-facing "today" concepts.
3. **julianday / UTC-vs-UTC** — للـ retention math.

> **Batch 03 / Snake.md 2.12، 6.2**.

## 3. السلوكيات الموجودة

### 3.1 UTC timestamps (`utc_now_iso`)

```python
def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
```

- format `'YYYY-MM-DD HH:MM:SS'`.
- matches SQLite `CURRENT_TIMESTAMP` exactly.
- Python writes interleave with SQL defaults بدون mismatch.

**Use for**:
- `changed_at` (history_log).
- `sent_at` (notification_log).
- `created_at` (cases).
- `deleted_at` (cases — when written from Python).

### 3.2 Local calendar dates (`today_local_iso`)

```python
def today_local_iso() -> str:
    return date.today().isoformat()  # 'YYYY-MM-DD'
```

equivalent to SQLite `date('now', 'localtime')`.

**Use for**:
- `last_notified` (cases) — "when was this last notified to user".
- `LAST_RESET_DATE` (app_settings) — "what calendar day was the last daily reset".

> **Why local**: user definition of "today" is wall-clock day. UTC would fire reset at wrong moment for users in non-UTC timezones.

### 3.3 julianday / UTC-vs-UTC (retention math)

في SQL:
```sql
-- "rows whose deleted_at is older than 30 days"
WHERE deleted_at < datetime('now', '-30 days')
```

في Python:
```python
from datetime import datetime, timezone, timedelta
cutoff = datetime.now(timezone.utc) - timedelta(days=30)
```

> **Critical anti-pattern**: NEVER chain `'localtime' → '-N days' → 'utc'`. DST transition inside the window shifts result by 1 hour.

### 3.4 `utc_filename_stamp`

```python
def utc_filename_stamp() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%d_%H-%M-%S')
```

filename-safe UTC stamp.

**Use for**:
- Backup filenames.
- Export filenames.

### 3.5 Issue 012 (DST safety)

> "naive `datetime.now().strftime(...)` on a DST-observing system produces identical filenames for the hour that repeats on fall-back. Two auto-backups or two exports taken at the same local wall-clock instant would overwrite each other silently."

UTC monotonic on a correctly-synced host. collision window = same literal second (handled by callers via uniqueness suffixes).

## 4. القواعد والضمانات

### 4.1 Three-tier convention (load-bearing)

| نوع | متى | أمثلة | لا تَستخدم |
|-----|-----|-------|------------|
| UTC timestamp | "when exactly did X happen?" | changed_at، sent_at، created_at، deleted_at | local time |
| Local date | "on what calendar day did this matter to the user?" | last_notified، LAST_RESET_DATE | UTC date |
| julianday/UTC-UTC | "has enough elapsed time passed?" | retention math | local-time chains |

### 4.2 Format invariants
- UTC timestamp format = `'YYYY-MM-DD HH:MM:SS'`.
- Local date format = `'YYYY-MM-DD'`.
- filename stamp format = `'YYYY-MM-DD_HH-MM-SS'`.

تَطابق SQLite formats بدون conversion.

### 4.3 NEVER mix conventions
- localtime → '-N days' → utc chain = bug under DST.
- UTC stamp compared with local date = bug.
- مذكور صراحة في comments: "Breaking these rules silently introduces 1–24h drifts depending on the user's timezone and DST position — invisible in tests، painful in prod."

### 4.4 Lexicographic sort guarantee
filename stamps sort correctly كنصوص: `'2026-04-18_00-00-00' < '2026-04-18_01-00-00'`.

### 4.5 SQLite CURRENT_TIMESTAMP = UTC
SQLite default. لو cross-write Python + SQL، Python يَجب يَستخدم `utc_now_iso` للـ consistency.

## 5. الحالات الخاصة والـ edge cases

### 5.1 DST fall-back (1 AM repeats)
- naive `datetime.now()` → 2 entries with same wall-clock.
- UTC monotonic → no collision.

### 5.2 DST spring-forward (2 AM skipped)
- naive local time → gap.
- UTC continuous.

### 5.3 Server-client timezone mismatch
- server in Riyadh (UTC+3).
- client in Cairo (UTC+2).
- both write UTC events → consistent ordering.
- both read local "today" → user sees own wall-clock.

### 5.4 NTP drift
- if host clock drifts، UTC ordering may invert briefly.
- Sentry / logs could show "B happened before A" wrongly.
- not addressed in current/.

### 5.5 SQLite `'localtime' '-30 days'`
DST transitioning within 30-day window:
- mismatch by 1 hour.
- bug class avoided by always using `datetime('now', '-N days')` (UTC).

### 5.6 Comparing `last_notified` (local date) with `CURRENT_TIMESTAMP` (UTC)
near midnight local: discrepancy possible. comparison logic must use same convention.

### 5.7 Case displayed "Last notified: 2026-04-18"
- local date.
- user sees what they expect ("yesterday I got the alert").

### 5.8 changed_at = "2026-04-18 23:30:00" UTC
- في Riyadh (UTC+3) = "2026-04-19 02:30 local".
- audit log displays UTC by default.
- UI may convert to local for display (gap محتمل).

## 6. المشاكل أو التعقيدات

### 6.1 Multiple conventions = mental overhead
3 different time representations. developers must know which to use where. typo → silent corruption.

### 6.2 No type-safety
all stored as TEXT/strings. compiler can't catch wrong-convention writes.

### 6.3 Conventions documented in docstring
not in API design. typo doesn't fail at import time.

### 6.4 UI conversion ad-hoc
display layer doesn't have unified "show stored UTC as user-local" helper.

### 6.5 Migration history shows mixed schemas
some early columns may use mixed conventions. v22 cleanup touched some.

### 6.6 Tests on naive `datetime.now()`
some tests may rely on naive. CI on UTC-aware machine masks bugs visible in DST-observing local environments.

## 7. الكسور الحدودية

- `utils.date_utils` no imports from modules/ — clean.
- consumed by: cases_db، history_db، settings_db، scheduler، notifier، record_form، import_writer، main.py.

## 8. الدليل المختصر

- الملف: `utils/date_utils.py` (sections 67-150 approx).
- Functions: `utc_now_iso`، `utc_filename_stamp`، `today_local_iso`.
- Markers: Batch 03، Snake.md 2.12، 6.2، Issue 012.
- Constants: تواريخ Format strings hardcoded.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **3-tier time convention** explicit.
- **UTC for events** invariant.
- **Local for user-facing "today"** invariant.
- **julianday/UTC-UTC for retention** invariant.
- **NEVER mix conventions** rule.
- **Lexicographic sort guarantee** على filenames.
- **DST-safe filenames** (Issue 012).

### 9.2 ما لا يَجب نسخه
- string-formatted timestamps — قد يَكون typed datetime objects.
- mental-overhead docstring-only documentation — قد يَكون typed wrappers.
- no UI display conversion helper — يَحتاج centralization.

### 9.3 الـ open questions
- typed datetime types (UtcTimestamp، LocalDate، Duration) للـ compile-time enforcement?
- timezone-aware UI display (user prefers local view of UTC events)?
- NTP drift detection / alerting?
- timestamp precision (currently second; ms/μs needed?)?
- timezone migration (لو user يَنتقل بين timezones)?

# 10 — iCal Exporter (`ical_exporter.py`)

## 1. الغرض

`modules/ical_exporter.py` (301 سطر) = export case deadlines إلى RFC 5545 iCalendar (.ics). events تُسْتَورَد بنظافة في Outlook، Google Calendar، Apple Calendar، Thunderbird مع 24h-ahead VALARM.

## 2. الفكرة الأساسية

- Single entry: `export_cases(cases, out_path) → int` (event count).
- RFC 5545 compliant: CRLF، byte-fold، escaping.
- UID stable across re-exports (scope + content hash).
- All-day events (DATE not DATETIME).
- UTC-only (no DST).

## 3. السلوكيات الفعلية

### 3.1 Public surface
- `export_cases(cases, out_path)` → `int`.

### 3.2 RFC 5545 compliance

#### CRLF line endings
all lines end `\r\n`.

#### Line folding (RFC 5545 §3.1)
**Batch 08 / Snake.md 7.7**: fold at 75-octet boundaries on **UTF-8 byte** length، NOT Python char count.
- walk back إلى UTF-8 boundary لو fold point lands mid-codepoint.
- fixes mojibake في Arabic / CJK content.

#### CLI-20 pathological fold (lines 78-87)
لو codepoint > 75 bytes → fall back to over-run + `errors='replace'` (avoid crash).

#### Escaping (RFC 5545 §3.3.11)
- `\` → `\\`.
- `;` → `\;`.
- `,` → `\,`.
- newline → `\n`.

### 3.3 UID structure (Batch 08 / Snake.md 7.8 + ICAL-01 lines 167-196)

```python
content_hash = sha1(f"{scope_id}|{title}|{country}|{deadline}|{created_at}").hexdigest()[:16]
uid = f"trademark-{scope_id}-{case_id}-{content_hash}@trademarkmonitor.local"
```

Pre-fix: collision across re-inserts reusing auto-increment IDs after restore-from-backup.
Post-fix: scope + content hash → stable + collision-free.

**Pre-M6 fallback**: rows lacking `created_at` use old hash scheme (id + title + country + deadline) so existing calendar subscribers لا يَتَلَقَّون duplicate "new events" emails.

### 3.4 CLI-08 local-today comparison (lines 128-137)

```python
# Compare deadline against LOCAL today, not UTC
today_local = date.today()
if deadline_date < today_local:
    continue  # past, skip
```

Pre-fix: UTC comparison caused off-by-one في timezone extremes.

### 3.5 VALARM trigger
`-P1D` (24h before deadline). standard reminder.

### 3.6 Atomic write (Batch 08 / Snake.md 7.6 lines 268-290)

```python
tmp = out_path.with_suffix('.ics.tmp')
tmp.write_text(...)
for attempt in range(3):
    try:
        os.replace(tmp, out_path)
        return
    except PermissionError:
        time.sleep(0.1 * (attempt+1))  # 0.1، 0.2، 0.3s
# cleanup tmp on exception (try/finally)
```

retries على PermissionError (Outlook / OneDrive holding .ics open).

### 3.7 Column resolution per scope (lines 235-241)

```python
# Cached scope_cache to avoid repeated DB calls
mapping = scope_cache.get(scope_id)
if mapping is None:
    mapping = column_meta_db.get_essential_mapping(scope=scope)
    scope_cache[scope_id] = mapping

deadline_col = mapping.get('deadline')
trademark_col = mapping.get('trademark_name')
country_col = mapping.get('country')
```

### 3.8 Edge cases

- Unparseable deadline → log debug، event skipped (lines 118-123).
- Missing case ID → event skipped (lines 109-110).
- Deadline in past (local date) → event skipped (CLI-08).
- Pathological line folding → CLI-20 fallback.

## 4. القواعد والضمانات

### 4.1 RFC 5545 compliance
**الضمان**: events import cleanly في Outlook/Google/Apple/Thunderbird.

### 4.2 Batch 08 / Snake.md 7.7 byte-fold
**الضمان**: Arabic/CJK content لا يَتَحَوَّل إلى mojibake.

### 4.3 CLI-20 pathological fold fallback
**الضمان**: errors='replace' بدلاً من crash.

### 4.4 ICAL-01 + Batch 08 / Snake.md 7.8 stable UID
**الضمان**: re-export لا يُنتج duplicate "new events" emails.
**الضمان**: restore-from-backup + auto-increment ID reuse → no collision.

### 4.5 CLI-08 local-today comparison
**الضمان**: timezone extremes لا يُسَبِّبون off-by-one.

### 4.6 Atomic write
**الضمان**: existing .ics preserved على failure.

### 4.7 Pre-M6 fallback (created_at missing)
**الضمان**: legacy data + new code lا يَفعل duplicate emails.

### 4.8 Privacy
**Design choice**: لا PII beyond trademark name + country.

## 5. الـ Edge cases المُعالَجة

- Unparseable deadline → skip + log.
- Missing case ID → skip.
- Past deadline (local) → skip.
- Pathological codepoint > 75 bytes → CLI-20 fallback.
- File open في Outlook → 3-attempt retry.
- Missing column mapping → fallback.
- Pre-M6 row (no created_at) → old UID hash.

## 6. التَعقيدات

- 301 سطر.
- RFC 5545 byte-level compliance.
- UID stability requires content hash.
- Pre-M6 fallback for backwards compat.

## 7. كسور الحدود

### 7.1 ical_exporter → column_meta_db (Repository)
- lazy import. acceptable.

### 7.2 ical_exporter → utils.date_utils
- to_date().

### 7.3 No DB writes
- pure read + format + write file.

## 8. الدليل المختصر

**File**: `modules/ical_exporter.py` (301 سطر).
**Public**: export_cases.
**Helpers**: _escape_text، _fold_line، _build_event، format helpers.
**Markers**: ICAL-01، CLI-08، CLI-20، Batch 08 / Snake.md 7.6+7.7+7.8.
**Constants**: line fold limit 75 octets، VALARM trigger -P1D.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- RFC 5545 byte-fold (UTF-8 boundary).
- Stable UID with scope + content hash.
- Local-today comparison (not UTC).
- Atomic write + retry.
- Pre-M6 fallback لـ backwards compat.
- No PII beyond trademark + country.

### 9.2 ما لا يَنتقل بشكله الحالي
- 301-line single file.
- Hardcoded RFC 5545 line fold limit.

### 9.3 ما هو غير مَحسوم
- شَكل الـ calendar export (iCal vs CalDAV vs Google API).
- شَكل الـ UID stability mechanism.
- هل reminder duration configurable؟

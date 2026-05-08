# 12 — Known Issues — Active (Business Logic)

## 1. الغرض

مشاكل حالية معروفة. لا حلول تنفيذية — مُجرَّد توصيف للواقع.

## 2. KNOWN LIMITATIONs / TRIPWIREs / TODOs

### 2.1 EXPIRED daily-until-action قد يَكون noisy
design decision documented (audit 2026-04-19، rejected grace window). لكن user feedback قد يَرى "nag forever" annoying.

**Tripwire**: لو user complaints accumulate، re-evaluation justified. حالياً = accepted by design.

### 2.2 _DEAD_LETTER_MAX = 10000 cap arbitrary
`utils.setting_keys.DEAD_LETTER_MAX`. لو user مع 100K cases و mass-failure (DB outage)، 90% lost.

**حالياً**: bounded fill on overflow (HI-3) + log error.

### 2.3 Persisted dead-letter rows لا TTL
لو case-A في dead-letter لـ أسابيع (cycle keeps failing)، الـ row يَبقى. لا cleanup.

**حالياً**: relies on midnight reset to clear (atomic_reset_notified).

### 2.4 generation counter shared globally
`settings_db.get_generation()` increments على ANY settings write. logic's threshold cache invalidates على non-threshold key writes.

**حالياً**: HI-2 post-write hook filters by `_THRESHOLD_KEYS`. الـ event channel لا يُفلتر — refresh on every SETTINGS_CHANGED.

### 2.5 Threshold snapshot retry hardcoded 3
`_THRESHOLD_SNAPSHOT_MAX_ATTEMPTS = 3`. لو settings churn أكثر، RuntimeError → caller logs warning + uses defaults.

**حالياً**: edge case، user-driven settings churn rarely > 3 in milliseconds.

### 2.6 L-4 back-off hardcoded 30s
`_REFRESH_RETRY_BACKOFF_SECONDS = 30`. لو settings DB recovers في 31 ثانية، next read uses defaults للـ extra cycle.

**حالياً**: acceptable trade-off.

### 2.7 to_date ambiguity policy = DD/MM/YYYY hardcoded
US deployments cannot configure MM/DD/YYYY. need 4-digit dates أو separators.

**حالياً**: accepted product decision.

### 2.8 Two-digit year cutoff arbitrary (00-69 → 20xx)
year 70 → 1970، not 2070.

**حالياً**: documented limitation.

### 2.9 Excel serial small int converts to 1900-01-XX silent
رقم 45 → 1900-02-14. F-039 detection (in import_validator) flags suspicious. but `to_date` itself converts naively.

**حالياً**: detection layer in import_validator، not in date_utils.

### 2.10 colors.py refresh على every SETTINGS_CHANGED
لا key filter. wasted refreshes (5 reads) on threshold changes etc.

**حالياً**: acceptable — colors refresh = 5 quick reads.

### 2.11 Inconsistency dedup set bounded but never clears
`_INCONSISTENCY_SEEN` cleared only on process restart. لو user fixes inconsistency mid-session، the (days, is_na) tuple stays in set → no fresh warning even لو user introduces a new inconsistent case with same shape.

**حالياً**: low-impact (warnings observable لـ different shapes).

### 2.12 logic.py module-level globals make testing harder
- `_cached_thresholds`، `_dead_letter`، `_thresholds_lock`، `_dead_letter_lock`، إلخ.
- tests need module reload أو explicit reset.

**حالياً**: acceptable.

### 2.13 Lazy imports inconsistent
- `from modules import database` lazy in dead-letter functions.
- `from modules import cases_db` top-level.
- pattern غير متَوَحَّد.

**حالياً**: works، لكن fragile لو import order يَتغيَّر.

### 2.14 ME-9 — event_bus may be down
several places: `try: event_bus.publish ... except: logger.debug(...)` — graceful degradation. لكن يُخفي event publishing failures.

**حالياً**: acceptable as best-effort.

### 2.15 No metrics على check cycle duration
لا metric "cycle_duration_seconds". لو cycles slow down، invisible until logs grep.

**حالياً**: gap. observability يَستحق.

### 2.16 `_publish_mark_failure` AUDIT_LOG_FAILURE event semantic mixing
event name = `AUDIT_LOG_FAILURE`. but the failure is mark_notified، not audit log. semantic drift — event reused لـ similar purpose.

**حالياً**: documented but confusing.

## 3. مشاكل بنيوية

### 3.1 Domain Logic مُمَزَّق
موزَّع عبر `logic.py`، `deadline_status.py`، `cases_db._build_enriched_cases`، `cases_db._validate_case_fields`، `import_validator`، `record_form`. لا single source of truth.

### 3.2 logic.py 1,029 سطر و 5 sub-systems
threshold cache + dead-letter + cycle + decision + helpers في ملف واحد.

### 3.3 reverse dependency logic ↔ cases_db
resolved by lazy import. لكنه يُشير إلى ill-defined boundary.

### 3.4 Cross-layer contract F-011 = exception protocol
ربط implicit بين logic و cases_db. typed Result protocol better.

### 3.5 dead-letter dual storage complexity
2 locks، 3 fix markers (LGC-01، CLI-06، HI-3) لـ subtle bugs.

### 3.6 date_utils 811 سطر pure parsing
locale-aware regex-heavy. قد يُفضَّل library.

### 3.7 No automated tests للـ EXPIRED-N-days behavior
`tests/test_F011_*` يَختبر mark_notified contract. لكن "EXPIRED case fires daily for 90 days then user renews and goes silent" workflow uncovered.

## 4. Tripwires موَثَّقة

### 4.1 EXPIRED grace window — rejected في 2026-04-19
لو re-evaluation needed، GOOD.md يَحفظ deliberation.

### 4.2 mark_notified_batch return value refactor — F-011 invariant
> "DO NOT REFACTOR mark_notified_batch to return a status code without also updating this block."
>
> tests/test_F011_mark_notified_tombstone.py pin.

### 4.3 _THRESHOLD_KEYS drift
لو threshold key جديد مَضاف، 4 places تَحتاج update.

## 5. Gaps في التَوثيق

- اختبارات check_cycle مع real DB (integration) محدودة.
- date_utils corner cases (DST، leap years، locale switching mid-session).
- dead-letter persistence under SQLite WAL pressure (rare).
- circuit_breaker integration مع check cycle (في scheduler، خارج هذا المجلد).
- threshold cache في client mode (RPC overhead).

## 6. الخلاصة

16 مشكلة active موَثَّقة + 7 مشاكل بنيوية + 3 tripwires.
معظم الـ active issues = trade-offs مَقبولة أو edge cases نادرة.
الـ structural issues = scattered Domain Logic + monolithic logic.py — تُعالَج في `future/`.

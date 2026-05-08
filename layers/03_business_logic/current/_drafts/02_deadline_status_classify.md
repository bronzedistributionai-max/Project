# 02 — Deadline Status + classify (Pure Function)

## 1. الغرض

`utils/deadline_status.py` (139 سطر) — الـ enum `DeadlineStatus` + الـ pure function `classify`. أصغر ملف في الطبقة لكنه القلب الفعلي للـ business logic.

## 2. الفكرة الأساسية

تَصنيف case إلى 5 حالات بناءً على (days_remaining، is_na، thresholds). pure — لا DB، لا UI، لا globals (باستثناء dedup set للـ inconsistency warnings).

## 3. السلوكيات الموجودة

### 3.1 `DeadlineStatus` enum

5 قيم:
- `NA`     = 'na'      — لا deadline.
- `EXPIRED` = 'expired' — days < 0.
- `DANGER`  = 'danger'  — days <= danger_threshold.
- `WARNING` = 'warning' — days <= alert_threshold.
- `SAFE`    = 'safe'    — كل ما عدا.

### 3.2 `classify(days, is_na, danger, alert) → DeadlineStatus`

ترتيب الفحص **إلزامي**:
```
1. is_na=True               → NA  (regardless of days)
2. days is None             → NA  (defensive)
3. days < 0                 → EXPIRED
4. days <= danger_threshold → DANGER
5. days <= alert_threshold  → WARNING
6. otherwise                → SAFE
```

### 3.3 CR-4 — Threshold pair clamp

invariants:
- (a) `danger >= 0` و `alert >= 0` (negative = unreachable band).
- (b) `danger <= alert` (وإلا WARNING band غير موجود).

clamp logic:
- لو `alert < 0` → `alert = 0`.
- لو `danger < 0` → `danger = 0`.
- لو `danger >= alert`:
  - لو `alert > 0` → `danger = alert - 1` (preserve strict bands).
  - لو `alert == 0` → `danger = 0` (collapse — يَحتفظ بـ DANGER لـ day-0).

### 3.4 CLI-07 — Inconsistency detection

سيناريو: case مع `is_na=True` و `days != None`. يَحدُث عند:
- UI يَضع `exp_date_is_na=1` بدون clear `exp_date`.
- admin SQL edit يُنتج التَناقض.

السلوك:
- يُعيد `NA` (is_na يَفوز — أأمن policy لـ legal app).
- يَنشُر warning في log.
- يَستخدم dedup set `_INCONSISTENCY_SEEN: set[tuple[int, bool]]`.
- bounded بـ `_INCONSISTENCY_SEEN_MAX=1000` لمنع unbounded growth.
- per-session (cleared on restart).

### 3.5 L-2 — Silent clamp

> "previously: warning fired on EVERY classify() call (potentially thousands per UI refresh)، deduped via module-level set that grew without bound and never cleared after the user fixed config."
>
> Post-fix: `classify` clamps silently. Warning نُقِل إلى `logic._refresh_thresholds_cache` — يَفعل **مرة واحدة** عند settings change، لا يَرى stale pairs.

## 4. القواعد والضمانات

### 4.1 Pure function
- نفس `(days، is_na، danger، alert)` = نفس `DeadlineStatus` دائماً.
- لا I/O، لا hidden dependencies.
- testable بدون mocking.

### 4.2 Order of checks load-bearing
- `is_na=True` يَفوز فوراً (حتى لو days معروف).
- `days=None` ثاني (defensive).
- `days < 0` ثالث (expired يَقع قبل threshold checks).
- thresholds checks بعد الـ defensive guards.

### 4.3 is_na wins على contradictions
حتى لو days مَعروف (تَناقض)، `is_na=True` يَتفوّق. السبب: legal-deadline app — أأمن أن لا نُرسل notification (NA) عن أن نُرسل واحد لـ deadline قد لا يَكون موجود فعلاً (ثقة المستخدم).

### 4.4 negative thresholds clamped to 0
يَمنع unreachable bands.

### 4.5 alert=0 + danger collapse
single same-day alert configuration: `danger=0، alert=0` → day 0 = DANGER، باقي الأيام = SAFE.

### 4.6 dedup bounded
`_INCONSISTENCY_SEEN_MAX=1000` — لو فاض، الـ warnings تَستمر بدون dedup (acceptable لـ pathological state).

### 4.7 No exceptions raised
كل الـ inputs (None، negative، zero، huge int) تَنتج DeadlineStatus صالح.

## 5. الحالات الخاصة والـ edge cases

### 5.1 days = 0
- لو `danger >= 0`: day 0 = DANGER (يَدخل `days <= danger_threshold`).
- لو `danger=0، alert=0`: day 0 = DANGER (collapse semantic).

### 5.2 days = -365 (expired سنة كاملة)
- DANGER ثم EXPIRED ترتيب. الـ check `days < 0` ثالث، فيُلتَقط EXPIRED.
- `_should_notify` يَفحص لو `notify_expired` لمتابعة.

### 5.3 days = 99999 (deadline بعيد جداً)
- `days <= danger`: False. `days <= alert`: False. → SAFE.
- لا overflow أو exception.

### 5.4 alert > danger مع gap كبير (alert=365، danger=7)
- شائع. WARNING band واسع.
- تَصنيف صحيح بدون clamping.

### 5.5 alert == danger (مَكسور)
- clamp: `danger = alert - 1` (لو alert > 0).
- WARNING band يَصير ضيق (1 day).

### 5.6 (is_na=True، days=5) — inconsistency
- يُعيد NA.
- `_INCONSISTENCY_SEEN.add((5, True))`.
- log warning.
- لو نفس الـ case يَتكرَّر، dedup يَمنع log spam.

### 5.7 (is_na=False، days=None)
- defensive guard #2 → NA.
- لا inconsistency (داعٍ مَشروع: case بدون deadline لكن user لم يَضع N/A flag).

## 6. المشاكل أو التعقيدات

### 6.1 CR-4 clamp logic معقدة
3 cases (negative، crossover، alert=0). يَتطلَّب test coverage لكل branch.

### 6.2 L-2 fix nuance
الـ clamp يَحدث في `classify` (silent)، الـ warning يَحدث في `logic._refresh_thresholds_cache` (once per settings change). الـ separation **مَقصودة** لكنها قد تُربك (يَلزم قراءة 2 ملف لفهم الـ full picture).

### 6.3 dedup set nature
`_INCONSISTENCY_SEEN: set[tuple[int, bool]]` — keyed on `(days، is_na)`. لو case-A بـ days=5 يَتَناقض، وcase-B بـ days=5 يَتَناقض أيضاً، يُسَجَّل log واحد فقط. acceptable لكنه قد يُخفي أن **عدة** cases في حالة متَناقضة.

### 6.4 الـ `is_na=False && days=None` صامت
defensive case #2 لا warning. user قد لا يَعرف أن case "بلا deadline" يَستخدم NA.

## 7. الكسور الحدودية

- لا. `deadline_status.py` clean — يَستورد فقط `enum.Enum` و `logging`.
- نَموذج لـ pure Domain Logic.

## 8. الدليل المختصر

- الملف: `utils/deadline_status.py` (139 سطر).
- enum: `DeadlineStatus`.
- function: `classify(days، is_na، danger، alert) → DeadlineStatus`.
- module-level: `_INCONSISTENCY_SEEN: set[tuple[int, bool]]`، `_INCONSISTENCY_SEEN_MAX=1000`.
- Markers: CR-4، CLI-07، L-2.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمانات)
- **Pure function semantics** — نفس inputs = نفس outputs.
- **Order of checks**: is_na → None defensive → expired → danger → alert → safe.
- **is_na wins على contradictions** (legal-app safety).
- **Threshold pair clamp** (negative + crossover + alert=0 collapse).
- **Inconsistency detection** + bounded dedup.
- **No exceptions raised** — function never crashes.
- **Five status values** (NA, EXPIRED, DANGER, WARNING, SAFE).

### 9.2 ما لا يَجب نسخه (التنفيذ)
- `_INCONSISTENCY_SEEN` كـ module-level set — قد يَكون injected logger context.
- `Enum` class — قد يَكون typed string union في framework آخر.
- ترتيب الـ checks الصريح — قد يَكون pattern matching.

### 9.3 الـ open questions للـ future
- هل DANGER threshold عبر "days remaining" فقط، أم weighted (importance، type of trademark)؟
- هل EXPIRED-N-days يَستحق sub-status (EXPIRED_RECENT vs EXPIRED_LONG)؟
- هل "grace window" بعد expired أصبح مَعقول الآن؟ (audit 2026-04-19 رفض، لكن قابل للنقاش لاحقاً).
- هل inconsistency warning يَستحق UI banner، لا فقط log؟

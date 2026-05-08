# 07 — `_should_notify` Decision Table + EXPIRED Policy

## 1. الغرض

`_should_notify(deadline_status, thresholds)` — pure decision function. يُحَدِّد لو case (post-classify) يَستحق notification هذا cycle. أصغر function في `logic.py` لكنه يَحمل **design decision موَثَّق ومَرفوض-التعديل** حول EXPIRED.

## 2. الفكرة الأساسية

`classify` يُحَدِّد الـ status. `_should_notify` يُحَدِّد لو الـ status يَستحق UI notification. الـ separation:
- `classify` = math على (days, is_na, thresholds).
- `_should_notify` = business policy (EXPIRED toggle).

## 3. السلوكيات الموجودة

### 3.1 Decision Table

| DeadlineStatus | Result | Notes |
|----------------|--------|-------|
| `EXPIRED` | `thresholds['notify_expired']` | toggle-controlled |
| `DANGER` | `True` | always |
| `WARNING` | `True` | always |
| `SAFE` | `False` | always |
| `NA` | `False` | always |
| (unknown enum) | `False` + ERROR log | L-5 fail-safe |

### 3.2 EXPIRED policy — DESIGN DECISION 2026-04-19

> **EXPIRED has NO upper bound BY DESIGN.**
>
> "A case expired N days ago (whether N=1 or N=365) fires a daily notification as long as:
>   * notify_expired toggle is ON, AND
>   * the case status is still ``is_monitored=1`` (e.g. 'Ongoing')."

> "The notification stream stops ONLY when the user takes one of three explicit actions:
>   1. Updates exp_date (renewal) → days_remaining becomes positive → SAFE → silent.
>   2. Changes the case status to one with is_monitored=0 (Closed / Abandoned) → filter 3 in `_run_cycle_locked` excludes the case.
>   3. Disables the 'Notify for expired cases' toggle → every EXPIRED case goes silent (blunt instrument; rare)."

> "This is the user-facing contract for a legal-deadline tracker: 'nag every day until I act.' Silencing expired cases after N days via a 'grace window' was specifically PROPOSED and REJECTED in the 2026-04-19 audit because it would let a forgotten case slip silently — the exact failure mode the application exists to prevent."
>
> See GOOD.md for the full deliberation.

### 3.3 L-5 — Unknown enum value

```python
if deadline_status in (SAFE, NA): return False

logger.error(
    'unknown DeadlineStatus value %r — treating as SAFE (no notification). '
    'This indicates a code bug or schema drift.',
    deadline_status,
)
return False
```

> "Pre-L-5: fall-through to `return False` was unsafe — the missing branch would suppress notifications without any signal."

post-fix: log ERROR + return False. fail-safe (no spam) + visible.

## 4. القواعد والضمانات

### 4.1 EXPIRED daily until user action
موَثَّق صراحة. **لا silent grace window**.

### 4.2 DANGER always notifies
لا toggle. critical band — close to deadline.

### 4.3 WARNING always notifies
لا toggle. early-warning band.

### 4.4 SAFE silent
> alert threshold. لا toggle.

### 4.5 NA silent
لا deadline → لا notification. حتى لو inconsistency (handled in classify).

### 4.6 Unknown enum value = SAFE + ERROR
fail-safe. enum addition بدون updating this block = ERROR log + no spam.

### 4.7 Pre-computed status
> "Relies on deadline_status pre-computed in get_all_with_status() via classify() — single source of truth، no recalculation."

`_should_notify` لا يُعَيِّد classify. يَستهلك pre-computed value من cases_db.

### 4.8 Stateless function
نفس (deadline_status, thresholds) = نفس bool. لا I/O.

## 5. الحالات الخاصة والـ edge cases

### 5.1 EXPIRED + notify_expired=False
returns False. user disabled expired notifications globally.

### 5.2 EXPIRED + notify_expired=True
returns True. daily notification يَستمر.

### 5.3 New DeadlineStatus value added
لو future adds e.g. `URGENT`، الـ code falls through to ERROR log. fail-safe + visible.

### 5.4 deadline_status is None
caller (cycle) checks `if deadline_status is not None and _should_notify(...)`. None never reaches `_should_notify`.

### 5.5 thresholds dict missing notify_expired key
`thresholds['notify_expired']` KeyError. caller passes dict from `_get_thresholds` which always has the key. لو cycle uses custom thresholds_fetcher (test injection)، يَجب يُوفِّر الـ key.

## 6. المشاكل أو التعقيدات

### 6.1 EXPIRED design decision controversial
some users may consider "nag forever" annoying. design rejection of grace window documented but قد يُعاد فتح.

### 6.2 Decision table in code، not data
لو future يُريد per-status configuration (e.g. SAFE notify=False unless user pinned)، code change.

### 6.3 thresholds dict shape implicit
no Protocol typing. caller responsibility to pass correct dict.

### 6.4 No rate limiting per case
case في EXPIRED بـ notify_expired=True → notification كل cycle (typically 30 min). لا "max 1 per day" gate في `_should_notify` نفسه (الـ gate في cycle's Filter 1: notified_today=1).

## 7. الكسور الحدودية

- لا. pure function.
- imports: `DeadlineStatus` enum (utils.deadline_status) — same layer.
- لا knowledge عن DB، Queue، scheduler.

> الـ decision table = clean Domain Logic.

## 8. الدليل المختصر

- الملف: `modules/logic.py` (lines ~533-602).
- Function: `_should_notify(deadline_status, thresholds) → bool`.
- Decision table: 5 status values + unknown fallback.
- Markers: L-5 (fail-safe على unknown enum), F-09-withdrawn (EXPIRED bound proposed-and-rejected, see GOOD.md).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمانات)
- **EXPIRED daily until action** — legal-app contract.
- **DANGER، WARNING always notify**.
- **SAFE، NA silent**.
- **notify_expired toggle** — global gate لـ EXPIRED.
- **Fail-safe على unknown enum** — log + return False.
- **Pre-computed deadline_status** — single source of truth.
- **Stateless function** — testable.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- decision in code — قد يَكون configuration-driven في future.
- thresholds dict implicit shape — قد يَكون typed.
- no per-case overrides — قد يَكون feature لاحقاً.

### 9.3 الـ open questions
- هل grace window للـ EXPIRED يَستحق re-evaluation؟ (rejected 2026-04-19 لكن مَفتوح للنقاش).
- هل per-case rate limiting (max 1 notification per case per day) explicit في `_should_notify` بدلاً من cycle Filter 1؟
- هل decision table data-driven (config table) أم code-driven؟
- هل EXPIRED sub-statuses (recently expired vs long-expired) يَستحقون مَنطق منفصل؟

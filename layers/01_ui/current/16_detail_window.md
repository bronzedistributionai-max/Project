# 16 — Detail Window

## 1. الغرض

`ui/redesign/detail_window.py` (387 سطر) — non-modal window يَفتح عند click على notification (من tray أو notifier popup). يَعرض تفاصيل الـ case + actions.

## 2. الفكرة الأساسية

عند ظهور notification "Case X: Deadline approaching"، user يَضغط للـ details → DetailWindow يَفتح بدون block للـ main_window.

## 3. السلوكيات الموجودة

### 3.1 Inputs

- list of cases (واحد أو أكثر) من notifier.
- البطاقات تَعرض: trademark_name، country، days_remaining، deadline_status، owner، إلخ.

### 3.2 Quick actions per card

- "Open in Main": main_window.show + select هذا الـ case.
- "Edit": يَفتح RecordForm.
- "Mark as Done" (لو applicable).
- "Snooze": لا تُذَكّرني لـ N days.

### 3.3 Auto-refresh

events_to_subscribe:
- `CASE_UPDATED` → reload card.
- `CASE_DELETED` → remove card، لو فارغ → close window.

### 3.4 Close behavior

X button → close. لا notification pause (read-only essentially، لكن actions يُمكن أن تُحَفّز editing).

## 4. القواعد والضمانات

### 4.1 Non-modal
لا يُعَطِّل main_window. user يُمكن أن يُحَرِّر main_window أثناء detail مفتوح.

### 4.2 يَتلَقَّى cases list من notifier
الـ caller يُمَرِّر `cases: list[dict]`. لا fetch من DB في الـ window نفسها.

### 4.3 events_to_subscribe automatic via BaseWindow
unsubscribe على close.

### 4.4 close on empty
لو كل cases تُحذَف، window auto-closes. user expectation معقول.

## 5. الحالات الخاصة والـ edge cases

### 5.1 case stale data
الـ caller passed cases منذ N seconds. لو case تَغيَّرت في DB، الـ display stale. CASE_UPDATED event يُحَفِّز refresh لكن window لا يُعَيِّد fetch من DB يدوياً.

### 5.2 case deleted أثناء display
CASE_DELETED → card يَختفي. لو case واحد فقط → window closes.

### 5.3 multiple notifications
each notification → separate DetailWindow؟ أم تُفَتَّح بعدد cases في واحدة؟ — حالياً واحد per notifier dispatch.

## 6. المشاكل أو التعقيدات

### 6.1 لا fetch fresh from DB
يَعتمد على caller للـ fresh data. لو data stale → stale display.

### 6.2 لا multi-select
detail window يَعرض cards فردية. لا bulk action على multiple cards من هنا.

## 7. الكسور الحدودية

- `from ui.base_window import BaseWindow` — clean.
- `from utils.deadline_status import DeadlineStatus` — utility.
- `from utils.setting_keys import Events` — constants.
- لا يَستورد cases_db مباشرة (caller يُمَرِّر data).

> **clean boundary** — أحد الـ windows القليلة بدون كسر حدود واضح.

## 8. الدليل المختصر

- الملف: `ui/redesign/detail_window.py` (387 سطر).
- Class: `DetailWindow(BaseWindow)`.
- Constructor: `__init__(self, cases: list[dict])`.
- Methods: `_build_ui`، `_build_card`، `_on_case_updated`، `_on_case_deleted`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Non-modal** للـ notification follow-up.
- **Auto-close on empty**.
- **Auto-refresh on data events**.
- **Quick actions per card**: edit، mark done، snooze.
- **Caller-provided data** — UI لا تَفتح DB في constructor.

### 9.2 ما لا يَجب نسخه
- stale data risk — يَستحق fresh fetch على open.
- single-card per dispatch بدون batching.

### 9.3 الـ open questions
- snooze persistence (per-case، per-machine)؟
- batch view (10 cases في tabs)؟
- swipe gestures (على touch devices)؟

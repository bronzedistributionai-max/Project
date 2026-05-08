# 27 — Known Issues — Active (UI Layer)

## 1. الغرض

مشاكل حالية مَعروفة في UI. لم تُحلّ بعد. لا اقتراحات تَنفيذية — مُجرَّد توصيف للواقع.

## 2. KNOWN LIMITATIONs / TRIPWIREs / TODOs (من الكود)

### 2.1 main_window scope race
لو user يُغَيِّر scope بسرعة (2 events متتاليان قبل reload الأول يَنتهي)، main_window قد يَفوت refresh. **gap**: لا lock على reload pipeline.

### 2.2 record_form لا يُعَيَّد بناءه على COLUMNS_CHANGED
form يُلتَقط column_meta عند open. لو user يَفتح form ثم admin يُغَيِّر columns، form لا تَتحَدَّث. user يَجب يُغلق + يُعيد فتح.

### 2.3 Multi-correction undo في import inspector
user يُصَحِّح 50 fixable items. لا "undo last correction" — re-typing فقط.

### 2.4 Pagination في history_window غير موجودة
500 records max display (configurable). لا "load more" أو "jump to page". records قديمة غير مرئية.

### 2.5 Cell editing race في table_widget
cell editor مفتوح، CASE_UPDATED يَصِل من thread آخر، main_window يُعَيد reload → cell editor قد يُفقد content.
> mitigation: editing عبر modal RecordForm، لكن inline editing في table_widget يَبقى عُرضة.

### 2.6 Distinct values query بطيء
filter_popup `cases_db.get_distinct_column_values` على columns بدون index. لا UI hint للـ user أن query بطيء.

### 2.7 Date detection heuristic قد يَخطئ
F-039 detection: median_year < 1970 → suspicious. لكن historic data من 1960 → flagged خاطئ.

### 2.8 UndoToast queue غير موجود
user يَحذف 3 cases بسرعة، 3 toasts overlapping. لا dedup أو stacking.

### 2.9 Import preview لا يَعرض rows
counts فقط. user يَعتمد على trust.

### 2.10 settings_window زر "Manage Columns" يَفتح dialog منفصل
لا integration كاملة — user يَغلق dialog، يَعود لـ settings.

### 2.11 first_run_dialog discovery بدون authentication
UDP broadcast trivially spoofable. F-012 fix يَخفف SMB injection لكن discovery نفسها vulnerable.

### 2.12 Sidebar items hardcoded
no user customization.

### 2.13 لا keyboard shortcuts unified
بعض windows: Ctrl+S (settings)، Ctrl+B لـ sidebar (لو implemented). لا map شامل.

### 2.14 inline QSS duplicate مع style_dark.qss
بعض values مَكتوبة في كل من theme.py و resources/style_dark.qss. مصدر الحقيقة غير واضح.

### 2.15 column_meta drift في table_widget
لو column_meta يَحوي column مَحذوف physically، header يَظهر، cell value = empty. silent.

### 2.16 attachment per-file feedback غائب
record_form attach 5 files، 3 نَجحت، 2 فشلت → message واحدة. لا per-file detail.

### 2.17 IP address column في history_window
v19 أَضاف `history_log.ip_address`. UI قد لا يَعرضها. **gap**: يَحتاج تحقّق.

### 2.18 stat cards assume 5 deadline statuses
لو user أَضاف status جديد، sort order قد يَكسر (`_STATUS_SORT_ORDER` في table_widget hardcoded 5).

### 2.19 Data layer events publish duplicate مع UI publish
2026-04-23: data layer publishes events. لكن record_form و common_actions ما زالت تنشر بعض events. تكرار absorbed visually لكن inconsistent.

### 2.20 Cancellation race في import
import_writer يَستجيب للـ cancel flag. لكن RPC slow → user يَرى progress freeze قبل rollback يَكتمل.

## 3. مشاكل بنيوية

### 3.1 الحجم
- main_window: 2,891 سطر.
- import_window: 2,537 سطر.
- table_widget: 1,879 سطر.
- settings_window: 1,484 سطر.
- import_issue_inspector: 1,403 سطر.
- record_form: 1,176 سطر.
- first_run_dialog: 1,117 سطر.

كل واحد monolithic.

### 3.2 No MVVM separation
view + state + behavior في class واحد per window. testing UI logic isolated صعب.

### 3.3 inline custom widgets
`_BackgroundWidget`، `_StatCard` مَكتوبة inline في main_window. لا extraction.

### 3.4 Lazy imports inconsistent
بعض UI files lazy imports داخل دوال. أخرى top-level. لا convention.

### 3.5 try: ... except RuntimeError: pass overuse
يَحمي من Qt-level crashes، لكن قد يُخفي bugs.

### 3.6 client mode = monkey-patch fragile
`_RemoteModule` يَعتمد على proxy install timing. أي ord change قد يَكسر.

### 3.7 لا integration tests للـ UI
manual Qt testing فقط. لا automated UI tests.

### 3.8 lots of stale gap warnings (logger.warning)
"failed silently — log only" pattern في كثير من places. user لا يَعرف أن شيء فشل.

## 4. Tripwires موَثَّقة (في الكود)

`grep -r "TRIPWIRE\|KNOWN LIMITATION\|TODO\|FIXME" ui/` لـ القائمة الكاملة. أهمها:
- `Sentry post-init` "if failed→initialized transition recurs، add SDK-state verification" (main.py related).
- `BaseWindow worker drain timeout` "worker hang past timeout = leaked daemon thread".

## 5. الـ Gaps في التَوثيق

- اختبارات UI manual فقط — لا توثيق رسمي.
- بعض الـ UI handlers الفردية لم تُغَطَّ في تقارير 02-19.
- inline QSS rules لم تُفَصَّل (مَجموعة في 04 و 19).
- `_RootWindow` في main.py له lifecycle خاص (ME-2 + closeEvent override) — قد يَستحق توثيق منفصل في Lifecycle layer.

## 6. الخلاصة

20 مشكلة active موَثَّقة + 8 مشاكل بنيوية + 4 tripwires.
معظم الـ active issues = UX rough edges أو missing features، ليست crashes.
الـ structural issues = monolithic + coupling — تُعالَج في `future/`.

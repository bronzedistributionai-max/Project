# 31 — UI/current Preservation Summary + Closure Note

> **الغرض**: filter قرار مركَّز لمصمم `UI/future`. ليس تجميعاً ضخماً، بل **ما لا يَجوز ضياعه** + **ما لا يَجب نقله**.
> **القارئ**: من سيكتب `01_ui/future/`.
> **القاعدة**: كل بند له مرجع موثق في تقارير 01-30.

---

## §0 ملاحظة على الـ ownership

> **بعض الضمانات المُدْرَجة في §1 و §2 و §8.5 لا تَنفذها UI وحدها** — معظمها مَملوكة لطبقات Database أو Application Services أو Lifecycle.
>
> **دور UI/future**: احترام هذه الضمانات + عدم تجاوزها + عرض flow لا يَكسرها + إظهار نتائجها للمستخدم بصدق.
>
> مثلاً: pre-import safety net، F-017 metadata snapshot، bulk atomicity، audit-failure rollback — UI يَستفيد منها لكنه لا يُنفّذها.

---

## §1 الـ User-Facing Behaviors التي يَجب الحفاظ عليها

### 1.1 Soft delete + Undo
- 30-day retention window (configurable).
- Toast بـ Undo button 10s.
- Attachment folders preserved حتى hard purge.
- **مرجع**: 05 + 06 + 25 (Database Layer §3.2).

### 1.2 Destructive confirmation safety
- Yes | No explicit، default=No.
- Enter/Space على unfocused = safe.
- **مرجع**: 05 + Snake.md 5.5.

### 1.3 OCC visible conflict
- Edit مع stale version → "Edited externally" message.
- لا silent overwrite.
- **مرجع**: 13 + 12.

### 1.4 Read-only mode تحت outage
- Circuit breaker open → toolbar disabled، alert banner.
- User يَعرف الـ state.
- **مرجع**: 11 + 21.

### 1.5 Per-changed-field audit
- 3 fields changed → 3 audit rows.
- Forensic detail.
- **مرجع**: 13.

### 1.6 Bulk operations all-or-nothing
- Atomic delete، update، import.
- لا "X of Y" partial.
- **مرجع**: 05 + 14.

### 1.7 Dynamic columns (per scope)
- table، form، filter كلها تُبنى من column_meta.
- **مرجع**: 11 + 12 + 13 + 18.

### 1.8 Per-machine theme
- لا تَنشره عبر shared DB.
- **مرجع**: 04.

### 1.9 Pre-import backup إجباري
- failure → abort.
- secondary safety beyond atomicity.
- **مرجع**: 14 + Database/current §3.4.

### 1.10 First-run wizard re-openable
- Role change → restart prompt.
- **مرجع**: 10.

---

## §2 الـ Technical Invariants التي يَجب الحفاظ عليها

### 2.1 BaseWindow contract
- Auto subscribe/unsubscribe.
- Counter-based pause (لا boolean).
- Deterministic cleanup order.
- **مرجع**: 02.

### 2.2 Thread-safety pattern
- كل UI mutation عبر main thread.
- Background workers مَرَشَّقة عبر marshalling primitive.
- **مرجع**: 03 + 21 + 23.

### 2.3 Liveness guards
- check قبل cross-thread Qt access.
- absorb race-failure exceptions.
- **مرجع**: 03 + 23.

### 2.4 Worker drain bounded، no force-kill
- write_lock + import-slot قد تَكون held.
- terminate = leaked locks.
- daemon thread leakage acceptable.
- **مرجع**: 02 + Snake.md 5.7.

### 2.5 Lock guards critical section فقط
- modal بدون lock.
- timeout retry بدلاً من blocking=False.
- **مرجع**: 05 + F-36.

### 2.6 Audit failure → rollback
- delete/undelete: audit fail = rollback whole.
- Legal compliance preserved.
- **مرجع**: 05 + BUG-02/BUG-03.

### 2.7 Decoupling عبر event bus
- UI لا يَعرف عن data writers.
- Multiple subscribers per event.
- **مرجع**: 21.

### 2.8 Server-side event publishing بعد commit
- data layer ownership of post-commit events.
- cross-process sync.
- **مرجع**: 21 + 2026-04-23.

### 2.9 CASE_RESTORED ≠ CASE_ADDED
- distinction load-bearing.
- prevent duplicate-row UI bugs.
- **مرجع**: 21 + error.md #27.

### 2.10 F-012 SMB security in wizard
- UNC paths من validated host فقط.
- لا trust في discovery hostname.
- **مرجع**: 10.

### 2.11 F-038 cross-mode dataclass imports
- dataclass constructors من rpc_types.
- prevent client-mode proxy callable confusion.
- **مرجع**: 13 + 15 + 22.

### 2.12 F-039 user-confirmed date detection
- median_year < 1970 = suspicious.
- user approval قبل use.
- **مرجع**: 14.

### 2.13 F-017 atomic snapshot في import
- (mapping، generation) captured atomically.
- write fails loud لو metadata changed.
- **مرجع**: 14.

---

## §3 ما يَجب نقله **كسلوك** لا كتنفيذ

| السلوك المَطلوب | التنفيذ الحالي (لا تنسخ) | البديل المَفتوح |
|----------------|---------------------------|------------------|
| Deterministic Qt teardown | `WA_DeleteOnClose=True` | framework lifecycle hook |
| Liveness check | `sip.isdeleted` | object identity validation |
| Thread marshalling | `QTimer.singleShot(0, ...)` | async/await dispatch |
| Worker drain | `wait_for_owned_workers` mixin | structured concurrency |
| Counter-based pause | `app_state._pause_count` global | scoped state context |
| Singleton root | `dialog_service._root` global | DI parent injection |
| Slide drawer | `QPropertyAnimation` | CSS transition |
| Cards background | `paintEvent` + QRadialGradient | SVG/CSS gradient |
| QSS templates | inline string format | design tokens + CSS-in-JS |
| Tray icon | `QSystemTrayIcon` | OS-native API abstraction |
| Modal dialogs | `QMessageBox` | reactive modal system |
| Inline editing | custom table widget | native data grid |

---

## §4 الـ Anti-patterns التي لا يَجب نقلها

> **ملاحظة**: كل بند أدناه يُحَدِّد **المبدأ المطلوب** فقط. الشكل التنفيذي (Application Service، MVVM، Hexagonal، إلخ) **مفتوح للنقاش في `01_ui/future/`** — لا يُحْسَم في current/.

### 4.1 UI ← Repository direct imports
- 7+ files يَستوردون cases_db، history_db، column_meta_db، إلخ.
- **المبدأ المطلوب**: UI لا تَتعامل مباشرة مع Repositories، بل عبر عقد/وسيط تطبيقي واضح. شكل هذا الوسيط (service، facade، command bus، آخر) يُحْسَم لاحقاً.

### 4.2 client mode = monkey-patch sys.modules
- `_RemoteModule` لا يَنتقل.
- proxy install timing fragile.
- **المبدأ المطلوب**: client/server mode transparent للـ UI بدون mutation للـ runtime imports. آلية الـ remoting (proxies، SDK، code generation، آخر) مَفتوحة.

### 4.3 UI يَملك schema mutation
- `column_meta_db.add_column` من UI.
- **المبدأ المطلوب**: تَغيير schema = عملية مَحكومة بـ permission/role، ليست متاحة لكل user UI flow.

### 4.4 UI يَلمس Engine lifecycle
- `database.close_all()` من settings_window.
- **المبدأ المطلوب**: maintenance operations (backup، restore، close) تَعيش خلف عقد، لا في UI handlers مباشرة.

### 4.5 UI يَكتب history_log مباشرة
- redundant مع DB-05 fix.
- **المبدأ المطلوب**: audit ownership = Repository (data side). UI لا يُكَرِّر audit insertions.

### 4.6 main.py orchestrator monolithic
- 12 مسؤوليات.
- **المبدأ المطلوب**: orchestration boundaries واضحة بين Lifecycle، UI bootstrap، system integrations (tray، notifier). الشكل التنفيذي مَفتوح.

### 4.7 Window monoliths (2K-3K سطر)
- **المبدأ المطلوب**: فصل العرض عن الحالة والمنطق القابل للاختبار. النمط التنفيذي (MVVM / MVC / MVI / Component-based / آخر) يُحْسَم في future/.

### 4.8 inline `_BackgroundWidget`، `_StatCard` في main_window
- **المبدأ المطلوب**: visual primitives قابلة لإعادة الاستخدام بمعزل عن window-specific logic.

### 4.9 Lazy imports as workaround
- timing-sensitive.
- **المبدأ المطلوب**: stable interface contracts لا تَعتمد على import order.

### 4.10 inline QSS duplicate مع .qss files
- **المبدأ المطلوب**: single source of truth للـ styling. شكل الـ design system (CSS-like، tokens، theme provider، آخر) مَفتوح.

### 4.11 Two design token files (theme.py + redesign/styles.py)
- **المبدأ المطلوب**: tokens موَحَّدة في مكان واحد.

### 4.12 modules/tray.py في modules/
- **المبدأ المطلوب**: مَوقع الملف يَعكس مسؤوليته (tray = user-facing surface). الـ folder structure النهائي مَفتوح.

### 4.13 try: ... except RuntimeError: pass overuse
- يَحمي من crashes لكن يُخفي bugs.
- **المبدأ المطلوب**: error handling مُنَظَّم — failures إما تُعالَج explicitly أو تُنقَل عبر observability layer.

### 4.14 Duplicate validation across 3 layers
- UI + Repo + DB.
- **المبدأ المطلوب**: ownership واضح للـ validation (مع delegated checks عند الحدود)، لا تكرار unmanaged.

### 4.15 Duplicate event publishing (UI + data layer)
- 2026-04-23 added data-side publish لكن UI ما زالت تنشر.
- **المبدأ المطلوب**: ownership لكل event نوع واحد. شكل الـ event ownership مَفتوح.

---

## §5 الـ Trade-offs الواعية في current/ (قابلة للنقاش في future/)

### 5.1 PyQt6 framework
- Mature، production-grade Windows support.
- Heavy، C++ FFI quirks، Qt-specific lifetime issues.
- بديل في future: لا يُحسَم — Web UI، Native، QML، آخر.

### 5.2 Single QApplication thread
- All UI mutations on main thread.
- Background workers via QThread.
- Trade-off: simplicity vs throughput.

### 5.3 Glassmorphism Light aesthetic
- Visual identity established.
- بديل في future: لا يُحسَم.

### 5.4 dynamic columns (column_meta)
- مرونة عالية للـ user.
- ALTER TABLE من UI.
- بديل: typed columns + JSON for user fields.

### 5.5 Modal dialogs everywhere
- Confirmations، edits، imports كلها modal.
- بديل في future: non-modal للـ light operations.

### 5.6 Per-window state (no persistence)
- filter، sort، page lost on close.
- بديل: persistent UI state.

### 5.7 Local cache vs server-of-truth
- client mode = thin (RPC every read).
- بديل: offline-first cache + sync.

---

## §6 Bugs تاريخية يَجب تَذَكُّرها

| الـ pattern | لماذا تكسر | الـ fix |
|-------------|-----------|---------|
| destroyed.connect مع dead self | child outlives parent | ME-1 + WA_DeleteOnClose |
| QDialog default hide() | C++ alive حتى Python GC | ME-2 |
| dialog_service.show_error على dead root | dangling C++ pointer crash | M-10 sip.isdeleted |
| dict callbacks typo | silent dead menu item | HI-6 TypedDict |
| modal ordering race | second behind first | Snake.md 5.16 GUI fast path |
| BaseWindow cleanup raises | leaked pause counter | C-4 try/finally |
| pause_notifications raises | counter desync | Snake.md 6.13 self-disable |
| unsubscribe failure | event.accept() not called | C-4 try/finally |
| common_actions delete | phantom dead button | F-36 (lock around critical section فقط) |
| unfocused destructive default=Yes | accidental delete | Snake.md 5.5 default=No |
| audit failure post-delete logged | legal-compliance gap | BUG-02/BUG-03 rollback |
| toast survives parent | QTimer on dead C++ | F-033 + Snake.md 5.3 |
| `WarningItem` proxy callable | client mode isinstance fails | F-038 from rpc_types |
| Excel serial date (small int) | 1900-01-XX silent | F-039 user confirmation |
| import metadata change mid-write | rows في wrong columns | F-017 generation guard |
| QPainter exception | pixmap locked | Snake.md 5.9 try/finally |
| terminate() on QThread holding write_lock | leaked lock permanent | Snake.md 5.7 no-terminate |
| UI publishes CASE_DELETED + data publishes too | duplicate refresh | 2026-04-23 (UI removes its publish) |
| CASE_RESTORED published as CASE_ADDED | duplicate-row UI bugs | error.md #27 |
| Wizard always-HTTP probe | post F-26 fails on HTTPS server | Wizard-bug fix 2026-04-20 |
| discovery hostname trusted for SMB | split-brain RPC vs SMB | F-012 |

---

## §7 Acid Test للـ UI/future

عند كتابة `01_ui/future/`، اِسأل عن كل tab/window:

1. هل الـ user-facing behavior preserved؟ (تقرير 29).
2. هل الـ technical invariants preserved؟ (تقارير 02، 03، 21، 23، 24).
3. هل الـ anti-patterns avoided؟ (تقرير 26 + §4 هنا).
4. هل الـ historical bugs لا تَتَكَرَّر؟ (تقرير 28 + §6 هنا).
5. هل الـ implementation الجديد يَستبدل الـ old بـ guarantee مكافئ؟

---

## §8 UI/current Closure Note

> العقد بين `01_ui/current/` و `01_ui/future/`. إغلاق صريح للمرحلة قبل الانتقال.

### 8.1 ما أصبح موثَّقاً بثقة عالية

- **Foundations**: BaseWindow contract، dialog_service، theme، common_actions، undo_toast.
- **Secondary windows**: settings، history، status_manager، first_run_dialog.
- **Redesign core**: main_window، table_widget، record_form، import_window، import_issue_inspector، detail_window، sidebar، filter_popup، styles.
- **System integration**: tray.
- **Behavioral cross-cutting**: event_bus، data layer consumption، Qt lifecycle، UI state/scope.
- **Issues**: ~40 active، ~40 fixed، ~40 strengths، ~40 weaknesses.
- **Boundary violations**: 10 distinct categories.

### 8.2 ما ما زال غير محسوم (Gaps)

- بعض الـ slot handlers الفردية (per-method-level analysis) لم تُغَطَّ.
- inline QSS rules detail (مَوْحَدة في 04 + 19، tested individually).
- IP address column في history_window (v19 schema، display gap محتمل — 2.17).
- Manual Qt tests غير موثَّقة (ليست automated).
- بعض الـ tripwires غير المُفَعَّلة (Sentry post-init، scheduler F-014).
- Import workflow stage transitions detail.
- Wizard probe_health alternative scenarios.
- Window geometry persistence (current state غير معروف بدقة).

### 8.3 ما يجب قراءته **أولاً** عند كتابة `01_ui/future/`

```
1. هذا الملف (31 §1-§8)        ← المرجع الرئيسي
2. 30_weaknesses               ← المشاكل التي يجب على future حلّها
3. 29_strengths                ← السلوكيات للحفاظ
4. 26_boundary_violations      ← الكسور التي يجب أن تَختفي
5. 22_data_layer_consumption   ← أكبر coupling problem
6. 21_event_bus_integration    ← decoupling pattern
7. 23_qt_lifecycle_threading   ← lifetime patterns
8. 02_base_window              ← contract foundation
9. 11_main_window              ← largest implementation
10. 28_known_issues_fixed      ← bugs لا تَكَرَّرها
```

**ليس مطلوباً قراءة 01، 03-10، 12-20، 24-25، 27 إلا عند الحاجة المرجعية**.

### 8.4 ما لا يَجوز اعتباره قرار `01_ui/future/`

> الفصل بين "موثق" و "مفتوح" حرج. ليست قرارات pre-decided:

- **اختيار UI framework** (PyQt6 / Qt 7 / Web / Native / Tauri / إلخ).
- **اختيار state management** (Redux، MobX، context، vanilla).
- **اختيار aesthetic** (Glassmorphism Light، Material، Fluent، Custom).
- **MVVM vs MVC vs MVI**.
- **Modal vs non-modal للـ confirmations**.
- **Single window vs multi-window vs SPA**.
- **Window state persistence policy**.
- **Localization strategy** (current = English + بعض Arabic).
- **Theme = local_settings vs synced** (current = local، open للنقاش).
- **Offline-first cache strategy** للـ client mode.
- **Animation library/strategy**.
- **Design system** (tokens external؟ Figma sync؟).

### 8.5 الضمانات التي يجب أن تنتقل إلى `01_ui/future/` أو تُستبدل بضمان مكافئ

> ليست أوامر بنسخ تنفيذ current/، بل **ضمانات سلوكية**.
> يجوز تغيير التنفيذ، لا يجوز حذف الضمان.
>
> **تَذكير من §0**: بعض هذه الضمانات لا تَنفذها UI وحدها (مثل pre-import safety net، atomicity، audit rollback). UI/future يَحترمها ويُظهرها للمستخدم بصدق، ولا يَتجاوزها.

1. **Soft delete + Undo window** (في شكل ما).
2. **Destructive confirmations safety** (default safe path).
3. **OCC visible conflict** (لا silent overwrite).
4. **Read-only mode تحت circuit breaker** (transparency).
5. **Per-machine theme** (لا shared propagation).
6. **Pre-import safety net** (backup أو snapshot أو rollback).
7. **Dynamic schema awareness** (UI يَتَكَيَّف مع column changes).
8. **Per-scope independence** (workspaces).
9. **Bulk atomicity** (all-or-nothing).
10. **Audit-failure rollback** (legal compliance).
11. **Cross-mode consistency** (standalone + remote modes نفس الـ UX).
12. **Liveness guards على cross-thread access** (لا crashes).
13. **Worker drain without force-kill** (lock safety).
14. **Lifecycle-bound subscriptions** (no ghost callbacks).
15. **Marshalling إلى main thread** للـ UI mutations.
16. **First-run wizard role-change restart prompt** (لا silent role mismatch).
17. **F-012 SMB invariant** (UNCs من validated host).
18. **F-017 metadata snapshot atomicity** (import safety).
19. **F-038 cross-mode constructor invariant** (dataclasses).
20. **F-039 user-confirmed suspicious data** (data integrity).

### 8.6 معايير "01_ui/current جاهز للانتقال"

- [ ] قرأت §1-§7 من هذا الملف؟
- [ ] فهمت §4 (anti-patterns لا تنقلها)؟
- [ ] فهمت §5 (الـ trade-offs المفتوحة)؟
- [ ] الـ gaps في §8.2 إما مَفهومة أو غير مُهمَّة لـ scope الـ future الحالي؟
- [ ] الـ §8.5 (ضمانات تنتقل) مَلْفُوفة في الـ future design؟
- [ ] الـ §6 historical bugs مَفهومة لتَجَنّب التكرار؟

كل نعم → ابدأ `01_ui/future/`.
كل لا → اِسد الـ gap.

### 8.7 الخاتمة الرسمية

> **`01_ui/current/`** هو **توصيف للواقع**، ليس وصفة للمستقبل.
> **`01_ui/future/`** سيَنطلق من هذا التوصيف لكن **لا يَلتزم به** إلا في حدود §8.5.
> الـ closure هذه هي العقد بين المرحلتين.

`01_ui/current/` — ✅ مُغْلَق مبدئياً، في انتظار مراجعة المستخدم النهائية.

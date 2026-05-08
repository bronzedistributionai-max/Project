# 24 — UI State + Scope Management

## 1. الغرض

UI يَعتمد على state عابر للـ windows: active scope، notification pause counter، global root reference. هذا التقرير يَجمَع الـ patterns.

## 2. الفكرة الأساسية

UI = multiple windows مع shared state. الـ state يَعيش في `utils/app_state.py` (cross-cutting layer)، يُستَهلَك من كل UI components.

## 3. السلوكيات الموجودة

### 3.1 Active scope (workspace)

`utils.app_state.get_active_scope() / set_active_scope(scope)`:
- 'trademarks' أو 'law' (DEFAULT_SCOPE = 'trademarks').
- read everywhere في UI لـ scope-aware queries.
- write من sidebar workspace switcher.

publish `Events.SCOPE_CHANGED` على write → kل windows تُحَدِّث.

### 3.2 Notification pause counter

`app_state._pause_count: int`:
- `pause_notifications()` → counter += 1.
- `resume_notifications()` → counter -= 1.
- `is_notifications_paused()` → counter > 0.

main.py's `_drain_queue` يَفحص: لو paused، notifications لا تُعرَض.

managed by BaseWindow (Service 2 — counter-based).

### 3.3 Import active flag

`app_state.is_import_active() / set_import_active(bool)`:
- يُسْتَخدَم في `_quit_app` و `restart_app` للـ confirmation.
- import_window يَضع flag على open، يُلغيه على close.

### 3.4 Root window reference

`dialog_service._root: QMainWindow`:
- set مرة واحدة في main.py عبر `set_root`.
- كل dialog يُسْتَخدَم كـ parent.

نفس النَمط في `event_bus._root` و `notifier._root`.

### 3.5 Persisted UI state

`local_settings.json` (per-machine):
- `theme`: 'dark' / 'light'.
- (potentially window geometry — يَحتاج تحقّق).

`app_settings` (shared DB):
- `LAST_RESET_DATE`، `FIRST_RUN`، إلخ.
- thresholds، colors.

### 3.6 In-window state

كل window يَملك state داخلي:
- main_window: current_filter، current_search، selected_rows.
- table_widget: page، page_size، sort_column، sort_direction.
- record_form: _original_version (OCC).
- import_window: stage، report، corrections.

لا persistence بين sessions غالباً.

### 3.7 _shutting_down flag

`_app._shutting_down: bool` (في main.py AppState):
- set في `_quit_app`.
- UI handlers يَفحصون → bail out cleanly.
- يَمنع actions جديدة بعد teardown يَبدأ.

### 3.8 Active scope load on startup

```python
# في _setup_services
app_state.load_active_scope_from_settings()
```

scope الذي كان user يَستخدمه آخر session يُسْتَعاد.

## 4. القواعد والضمانات

### 4.1 Counter-based pause = invariant
لو counter يَتحول إلى bool، multiple windows مفتوحة → close أحدها → notifications تُسْتَأنَف رغم أن window آخر ما زال يَستحق pause.

### 4.2 SCOPE_CHANGED publish بعد set
order: `set_active_scope(s)` → `publish(SCOPE_CHANGED, s)`. لو order معكوس، subscribers قد يَقرؤوا old scope.

### 4.3 Root set مرة واحدة
`set_root` يَرفض None. يَجب نُداء قبل أي dialog.

### 4.4 import_active flag respected في shutdown
`_quit_app` يَفحص → confirmation prompt.

### 4.5 _shutting_down flag honored في timers/handlers
- `check_queue` (main loop) يَفحص.
- proxy watchdog يَفحص.
- background workers يَفحصون.

## 5. الحالات الخاصة والـ edge cases

### 5.1 active scope محذوف من DB
لا يَحدث (scope='trademarks' و 'law' في `VALID_SCOPES` constant). لكن لو يُضاف scope مستقبلاً ثم يُحذَف، fallback إلى DEFAULT_SCOPE.

### 5.2 pause counter underflow
لو `resume_notifications` يُنادى أكثر من `pause_notifications`:
- counter يَهبط تحت 0.
- `is_notifications_paused()` يَرجع False.
- BaseWindow Snake.md 6.13 يَحمي ضد ذلك (pause failure → _should_pause=False → skip resume).

### 5.3 Import active مع crash
لو import يُحَطِّم بدون reset flag:
- next launch يَرى flag = True.
- في الواقع، الـ flag in-memory فقط (لا persistence).

### 5.4 Multi-process state
client + server PCs لها app_state منفصل. لا shared state عبر network. scope في client A لا يُؤَثِّر على server's UI scope.

### 5.5 Root deleted أثناء dialog dispatch
`sip.isdeleted` يَلتقط. dialog يُتَجاوَز.

## 6. المشاكل أو التعقيدات

### 6.1 Module-level globals
`_root`، `_pause_count`، scope state كلها globals. testing صعب — تَحتاج setup/teardown.

### 6.2 SCOPE_CHANGED race
لو user يُغَيِّر scope بسرعة، main_window may receive 2 events. handler reentrancy غير مَضمونة.

### 6.3 لا persistence لكثير من الـ in-window state
filter selection، table page، sort order كلها تُفقد على close. user expects "remember where I was".

### 6.4 _shutting_down ليس في app_state
في `main.AppState`. UI يَستهلكه عبر `from main import _app` → coupling خفيف بين UI و main.py.

## 7. الكسور الحدودية

- UI ↔ app_state: acceptable (cross-cutting).
- UI ↔ local_settings: acceptable.
- UI ↔ main.py `_app`: غريب — UI يَعرف عن AppState في Lifecycle.

## 8. الدليل المختصر

- `utils/app_state.py`: scope، pause counter، import active.
- `utils/local_settings.py`: per-machine prefs.
- `dialog_service._root`: global root.
- `main.AppState`: process-wide state (UI consumes via global).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Counter-based pause** للـ multi-window awareness.
- **Per-machine theme/geometry persistence**.
- **Active scope publish-after-set ordering**.
- **Singleton root reference** للـ dialog parenting.
- **Import-active flag respected في shutdown**.
- **_shutting_down honored everywhere** to skip late actions.

### 9.2 ما لا يَجب نسخه
- module-level globals — قد يَكون injected DI.
- mixed state ownership (app_state + main.AppState + window-internal).
- in-window state lost on close — يَستحق persistence.

### 9.3 الـ open questions
- structured state management (Redux-like store)؟
- per-window state persistence (page، filters، sort)؟
- multi-window scope independence (window-A على trademarks، window-B على law)؟
- typed state schema (Pydantic / dataclass)؟

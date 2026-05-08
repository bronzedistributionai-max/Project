# 02 — BaseWindow Template

## 1. الغرض

`ui/base_window.py` (357 سطر) — base class لكل windows في التطبيق. يُوَفِّر 3 خدمات تلقائية + worker drain mixin.

## 2. الفكرة الأساسية

UI يَتكوَّن من ~10+ windows (settings، history، first-run، record_form، detail، إلخ). بدون base class، كل window كان سيُكَرِّر:
- subscribe/unsubscribe على event_bus.
- pause/resume notifications أثناء editing.
- cleanup على close.
- Qt teardown patterns.

`BaseWindow` يُوحِّد كل ذلك.

## 3. السلوكيات الموجودة

### 3.1 Service 1 — Auto subscribe/unsubscribe

```python
class MyWindow(BaseWindow):
    def __init__(self):
        super().__init__(events_to_subscribe=[
            (Events.SETTINGS_CHANGED, self._on_settings),
        ])
```

- يُسجِّل callbacks على event_bus عند construction.
- يَمسحها كلها في `_on_close`.
- لا "ghost callbacks" بعد close.

### 3.2 Service 2 — Pause/Resume notifications (counter-based)

```python
window opens  → app_state.pause_notifications()  → counter += 1
window closes → app_state.resume_notifications() → counter -= 1
```

**counter** (لا boolean) يَدعم windows متعددة مفتوحة في وقت واحد:
- نافذتان مفتوحتان → counter = 2.
- إغلاق الأولى → counter = 1 → ما زال paused.
- إغلاق الثانية → counter = 0 → resume.

`pause_notifications=False` لـ read-only windows (history مثلاً).

### 3.3 Service 3 — Deterministic cleanup order

```
closeEvent → _on_close():
  1. unsubscribe كل event subscriptions
  2. resume_notifications (في finally — يَجب أن يَحدث حتى لو unsubscribe فشل)
  3. event.accept()
```

C-4: cleanup مَلْفُوف بـ try/finally. أي exception في unsubscribe **لا تَمنع** event.accept() ولا resume.

### 3.4 ME-2 — `WA_DeleteOnClose=True`

كل `BaseWindow` يُحَدَّد بـ:
```python
self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
```

> **السبب**: بدون هذا، QDialog default = `hide()` فقط على close. الـ C++ object يَبقى حياً حتى Python GC. الـ ME-1 fixes كانت تَتعامل مع `destroyed.connect` race بين parent-gone و child-still-alive. WA_DeleteOnClose يُغلق هذه النافذة.

### 3.5 worker drain mixin (`wait_for_owned_workers`)

hardening Phase 2: اي subclass يَملك QThread workers على نفسه يَستدعي:

```python
def _on_close(self):
    leaked = self.wait_for_owned_workers(
        'backup_worker', 'import_worker',
        worker_list='all_workers',
        timeout_ms=5000,
    )
    super()._on_close()
```

السلوك:
1. `quit()` لكل running worker (parallel).
2. `wait(timeout_ms)` لكل واحد.
3. `disconnect()` للـ `finished` و `error` signals (لمنع post-teardown emissions).

> **CRITICAL invariant**: لا `terminate()` أبداً. import/backup workers قد تَحمل `write_lock` أو import-slot semaphore. forced termination = leaked locks دائمة. **القرار** (Batch 09 / Snake.md 5.7): لو worker hung past timeout، نُسَرِّب الـ daemon thread ونَترك الـ OS ينظِّف عند process exit.

## 4. القواعد والضمانات

### 4.1 Counter-based pause = invariant load-bearing
لو الـ counter يَتحول إلى boolean، windows متعددة مفتوحة → close أحدها → notifications تَعود للـ user رغم أن window آخر ما زال مفتوحاً → distraction أثناء editing.

### 4.2 Pause failure self-disabling (Batch 07 / Snake.md 6.13)
لو `app_state.pause_notifications()` يَرفع exception:
- الـ `_should_pause` يَتحول إلى `False`.
- `_on_close` لا يَستدعي resume → counter لا يَهبط تحت الصفر.
- invariant: counter ≥ 0 دائماً.

### 4.3 Snake.md 5.19 — DB_HEALTH_DEGRADED on cleanup failure
لو `_on_close` يَرفع exception:
- log error.
- `event_bus.publish(DB_HEALTH_DEGRADED)` ليَرى المشغل signal مرئي.
- previously: leaked pause counter → silent notifications freeze.

### 4.4 Double-close protection
`self._subscriptions.clear()` يَمنع loop ثاني لو `_on_close` نُودي مرتين.
`self._should_pause = False` بعد resume يَمنع double-resume.

### 4.5 worker drain: never terminate
`wait_for_owned_workers` لا يَستخدم `terminate()` — تَركه يَعلِق ويُنَظَّف عند process exit أأمن من leaking write_lock.

## 5. الحالات الخاصة والـ edge cases

### 5.1 notifier لا يَرِث من BaseWindow (مَقصود)
`modules/notifier.py` لا يَرِث. السبب موثَّق:
> "BaseWindow calls pause_notifications() → stops notifications when the notification window opens. The notification window is itself a notification — pausing notifications because of it makes no sense."

### 5.2 toast (UndoToast) لا يَرِث من BaseWindow
نفس السبب — toast non-modal overlay، يَجب ألاّ يُؤَثّر على event_bus subscriptions.

### 5.3 events_to_subscribe = None vs []
default `None` (mutable default avoidance). الـ subclass يَمَرّر list حقيقي.

### 5.4 Bring-to-front helper
`_bring_to_front(win)` يَستخدم `show()` + `raise_()` + `activateWindow()`. الـ Qt equivalent للـ legacy CTk `lift() + focus_force() + topmost`.

## 6. المشاكل أو التعقيدات

### 6.1 الـ subclass يَجب أن يُنادي `super().__init__()` أولاً
لو نَسي، الـ event subscriptions و pause لا تَحدث، cleanup لا يَعمل.

### 6.2 hardening Phase 5A.3: observability INFO log
عند close، لو هناك workers running، INFO log واحد بـ:
```
wait_for_owned_workers owner=<class> worker_count=N leaked=K total_wait_ms=...
```
- تَعرف operator أن close بطيء بسبب workers.
- لا spam: log يُصدَر فقط لو `running_count > 0`.

### 6.3 UI subscriber الذي يُنادي UI من thread خارجي
لو callback مَسجَّل في events_to_subscribe يُنفَّذ خارج main thread → UI mutation crashes.
**القاعدة الضمنية**: callbacks يَجب أن تَكون main-thread-only، أو event_bus نفسه يَتولى marshalling عبر `QTimer.singleShot(0, ...)`.

## 7. الكسور الحدودية

- BaseWindow يَستورد `from utils import app_state, event_bus` — متَوَقَّع (UI ↔ Cross-cutting).
- لا تَعرف عن repositories — هذا الـ subclass الفعلي (مثل main_window) هو الذي يَكسر الحدود.
- BaseWindow نفسها clean معمارياً.

## 8. الدليل المختصر

- الملف: `ui/base_window.py` (357 سطر).
- الـ class: `BaseWindow(QDialog)`.
- الـ methods: `__init__`، `closeEvent`، `_on_close`، `_bring_to_front`، `wait_for_owned_workers`.
- markers: ME-1، ME-2، C-4، Batch 07/Snake.md 6.13، Batch 09/Snake.md 5.19، hardening Phase 2، hardening Phase 5A.3.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Cleanup contract**: subscribe/unsubscribe symmetric، pause/resume symmetric.
- **Counter-based pause** (لا boolean).
- **Deterministic teardown order**: cleanup → finally → accept.
- **Worker drain without terminate** = lock-safe shutdown.
- **WA_DeleteOnClose** للـ deterministic Qt teardown.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- الـ Qt-specific patterns (WA_DeleteOnClose، closeEvent، sip).
- `events_to_subscribe` كـ `list[tuple]` API — قد يَكون decorator أو context manager في future framework.
- worker drain mixin بـ `getattr` heuristics — قد يَكون lifecycle protocol صريحة.
- `_subscriptions: list[tuple[str, Callable]]` كـ in-memory state — قد يَكون declarative في framework آخر.

### 9.3 الـ open question للـ future
`BaseWindow` حالياً يَخلط 4 مسؤوليات (Qt lifetime، event subs، notification pause، worker drain). ربما تُفَكَّك إلى mixins/protocols منفصلة.

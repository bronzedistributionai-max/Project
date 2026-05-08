# 04 — Event Bus + Change Listener

## 1. الغرض

`utils/event_bus.py` (401 سطر) + `utils/change_listener.py` (293 سطر) = الـ pub/sub backbone للـ application:
- **event_bus**: in-process pub/sub، main-thread guarantee، WeakRef cleanup.
- **change_listener**: client-side bridge من /changes (server) إلى local event_bus.

## 2. الفكرة الأساسية

### 2.1 event_bus — single shared channel

كل subsystem (UI، scheduler، DB، logic، notifier) يَنشُر + يَستهلك events عبر event_bus بدلاً من coupling مباشر.

**Events** المُعَرَّفة في `setting_keys.Events` (الأمثلة):
- `SETTINGS_CHANGED`، `CHECK_INTERVAL_CHANGED`.
- `case_added`، `case_updated`، `case_deleted`، `case_restored`.
- `import_completed`، `import_started`.
- `columns_changed`، `statuses_changed`.
- `daily_reset_ok`، `MIDNIGHT_RESET_REQUESTED`.
- `history_cleaned`، `deletions_purged`.
- `CIRCUIT_BREAKER_OPENED`، `CIRCUIT_BREAKER_CLOSED`.
- `DB_HEALTH_DEGRADED`، `AUDIT_LOG_FAILURE`.
- `SERVER_UNREACHABLE`، `SERVER_RECONNECTED`.
- `RPC_DISABLED`، `RPC_ENABLED`.
- `IMPORT_IN_PROGRESS_START`، `IMPORT_PROGRESS_UPDATE`.
- `FORCE_RESYNC`.
- `NOTIFICATION_DROPPED`.

### 2.2 change_listener — cross-process bridge (client mode)

في `client` mode:
1. event_bus events تَحدُث على الـ server (DB writes).
2. Server يَكتب changes إلى persisted change_log (R4-5).
3. `change_listener` daemon thread على client يُطَوِّل-poll `/changes?since=N`.
4. عند receive، يَنشُر events محلياً عبر `event_bus.publish()`.

### 2.3 R5-8 contract
`change_listener` لا يُبدَأ في server mode. `_is_client_mode()` guards entry.

### 2.4 Main-thread guarantee (F-01)
كل callback يُنَفَّذ على Qt main thread عبر `QMetaObject.invokeMethod(QueuedConnection)`. Worker-thread `publish()` آمن.

## 3. السلوكيات الموجودة — event_bus

### 3.1 set_root() initialization
```python
event_bus.set_root(qmainwindow_instance)
```
- يُنْشِئ `_MainThreadMarshaller` parented to root.
- يَفحص thread affinity (موجودة على main thread).
- لو `_marshaller is None` على main-thread publish → invariant violation.

### 3.2 subscribe(event, callback)
```python
event_bus.subscribe(Events.CASE_ADDED, self.refresh_table)
```
**Guards**:
- **Lambda rejection**: lambda → `ValueError`. weakref يَموت فوراً.
- **F-004 local-function WARNING**: `<locals>` في qualname و no `__self__` → log WARNING. caller يَجِب أن يَحتفظ بـ strong ref.
- **EVT-02 bound-method-of-local-class WARNING**: bound method على instance من locally-defined class — same lifetime trap.
- WeakRef storage:
  - Bound methods → `weakref.WeakMethod`.
  - Regular functions → `weakref.ref`.

### 3.3 publish(event, data)
```python
event_bus.publish(Events.CASE_ADDED, {'case_id': 42})
```

**Flow**:
1. Snapshot subscribers list تحت `_lock` (shallow copy).
2. لكل ref:
   - dereference. لو dead → skip.
   - لو `_root` set → route via `QMetaObject.invokeMethod(_marshaller, '_dispatch', QueuedConnection)`.
   - لو `_root` is None (early init / tests) → direct call.
3. Lazy cleanup: dead refs تُحْذَف بعد iteration (F-11 identity-based).

**Off-thread fallback warning** (Batch 07 / Snake.md 6.12):
لو publish يَحدُث على worker thread قبل `set_root()` — log WARNING once per process. callback يُنَفَّذ على caller thread (Qt widget mutation undefined).

### 3.4 _safe_dispatch — destroyed-widget guard
- لو callback owner هو `QWidget` مَحذوف (between scheduling + execution) → `RuntimeError`.
- Guard: try `owner.isVisible()` → silent skip لو RuntimeError.

### 3.5 unsubscribe + unsubscribe_all
- Compares bound methods via `__self__` و `__func__` (object identity insufficient).
- `unsubscribe_all(owner_callbacks)` لـ window cleanup.

### 3.6 _MainThreadMarshaller (F-01)
```python
class _MainThreadMarshaller(QObject):
    @pyqtSlot(object, object)
    def _dispatch(self, callback, data):  # runs on main thread
        _safe_dispatch(callback, data)
```
- Parented to root → lives على GUI thread.
- `QueuedConnection` guarantees cross-thread hop.
- analysis/003 (2026-04-18): old `QTimer.singleShot` fallback was unreachable لكن لو `_marshaller=None` while `_root set`، silent drop. Replaced بـ CRITICAL log + skip.

### 3.7 Dispatch failure handling (F-003)
- Qt teardown → `invokeMethod` raises.
- Pre-fix: log + swallow → silent drop (e.g., DB_HEALTH_DEGRADED على shutdown).
- Post-fix: log error + stderr fallback message + skip.

## 4. السلوكيات الموجودة — change_listener

### 4.1 Lifecycle
```python
change_listener.start()  # spawns daemon thread
change_listener.stop()   # signals + joins (2s timeout)
change_listener.is_running()  # query
change_listener.get_last_seq()  # sync access
```

### 4.2 Thread loop
```python
while not _stop_flag.is_set():
    if _paused_flag.is_set():
        _paused_flag.wait(0.5)  # unblock shutdown <50ms
        continue
    
    try:
        result = api_client.poll_changes(since=_last_seq, timeout=30)
        _process_result(result)
    except AuthenticationError:
        # Batch 06 / Snake.md 3.13: stop loop, log error
        break
    except Exception:
        _consecutive_failures += 1
        # escalate log level after 3 failures
```

### 4.3 Process result
```python
{
    'changes': [{kind, payload, seq, ...}, ...],
    'seq': N,
    'epoch': "uuid-...",
    'full_resync': bool,
}
```

**Steps**:
1. **Epoch detection** (Batch 06 / Snake.md 3.10):
   - `_last_epoch` mismatch → `Events.FORCE_RESYNC` published locally.
   - Pre-fix: missing epoch field → silent. Post-fix CLI-16 (2026-04-17): only act على ACTIVE mismatch.
2. **Update `_last_seq`** تحت `_lock`.
3. **Deferred publish** (lines 233-236): release lock قبل `event_bus.publish()` لـ منع subscriber blocking.
4. **Pause/resume**: subscribe to `Events.RPC_DISABLED` / `Events.RPC_ENABLED` (R9-2).

### 4.4 Generation token (CL-5)
```python
_listener_token = 0
_listener_generation_lock = Lock()

def start():
    global _listener_token
    with _listener_generation_lock:
        _listener_token += 1
    
    def loop():
        my_token = _listener_token  # captured
        while not _stop_flag.is_set():
            if my_token != _listener_token:
                break  # detect stop/start race
```

Worker observes token mismatch → exits cleanly. Prevents duplicate listeners after rapid restart.

### 4.5 One-shot RPC event subscription (CL-6)
`_rpc_events_wired` boolean guard:
- `subscribe(RPC_DISABLED، _on_rpc_disabled)` runs ONCE.
- Re-start يَستخدم same subscription. لا unbounded subscriber growth.
- Bare functions (F-006) — not lambdas — لـ stable reference.

### 4.6 Failure escalation (Batch 06 / Snake.md 3.13)
- Consecutive failures < 3 → DEBUG log.
- Consecutive failures >= 3 → WARNING log (rate-limited).
- AuthenticationError → ERROR log + stop loop. operator must reconfigure.

### 4.7 Server epoch detection
- Server boot → new epoch UUID.
- Client receives mismatch → `Events.FORCE_RESYNC` → UI knows to invalidate caches.
- CLI-16 fix: only act على mismatch لو client previously had non-empty epoch.

## 5. القواعد والضمانات

### 5.1 event_bus

#### 5.1.1 Main-thread guarantee (F-01)
**الضمان**: callback يَعمل على Qt main thread دائماً.
**لو ضاع**: Qt widget mutation crashes / undefined behavior.

#### 5.1.2 WeakRef cleanup
**الضمان**: closed windows لا يَتركون subscribers stale.
**لو ضاع**: memory leak + zombie callbacks.

#### 5.1.3 Lambda rejection (subscribe)
**الضمان**: developer لا يُسَجِّل lambdas تَموت فوراً.
**لو ضاع**: silent subscription loss.

#### 5.1.4 Local-function WARNING (F-004)
**الضمان**: developer يَعرف لو closure قَصير العمر.
**لو ضاع**: silent dropped subscriptions على scope exit.

#### 5.1.5 Bound-method-of-local-class WARNING (EVT-02)
**الضمان**: catches F-004-class bugs even when `__self__` exists.
**لو ضاع**: same trap، different signature.

#### 5.1.6 Destroyed-widget guard (_safe_dispatch)
**الضمان**: timer-scheduled callbacks لا يُحَطِّمون التطبيق على QWidget destroy.
**لو ضاع**: random shutdown crashes.

#### 5.1.7 Identity-based cleanup (F-11)
**الضمان**: dead refs identified by `is`، not `id()`.
**لو ضاع**: false-match لـ recycled id() slots → real subscribers dropped.

#### 5.1.8 set_root invariant (F-003)
**الضمان**: `_root` set ⇔ `_marshaller` set.
**لو ضاع**: silent dropped events.

### 5.2 change_listener

#### 5.2.1 Client-mode-only (R5-8)
**الضمان**: server mode لا يُشَغِّل listener (لا sense — server هو source).
**لو ضاع**: infinite loop / log spam.

#### 5.2.2 Generation token (CL-5)
**الضمان**: rapid stop/start races لا تُنتج duplicate listeners.
**لو ضاع**: events delivered N×.

#### 5.2.3 One-shot subscription (CL-6)
**الضمان**: unbounded subscriber growth مَحظور.
**لو ضاع**: memory leak + perf degrade.

#### 5.2.4 Bare functions (F-006)
**الضمان**: subscriptions stable across listener lifecycle.
**لو ضاع**: lambdas die → pause/resume broken.

#### 5.2.5 Deferred publish
**الضمان**: subscriber code لا يُحَجِّز listener loop.
**لو ضاع**: slow subscriber → stalled change delivery.

#### 5.2.6 AuthenticationError stops loop (Batch 06 / Snake.md 3.13)
**الضمان**: revoked credentials لا تُنتج log spam.
**لو ضاع**: thousands of 401 errors per hour.

#### 5.2.7 Epoch active-mismatch only (CLI-16)
**الضمان**: missing epoch field لا يُسَبِّب false force_resync.
**لو ضاع**: client refreshes everything على every poll cycle.

## 6. الـ Edge cases المُعالَجة

### 6.1 publish() before set_root() — تصرف صحيح
- Direct call (no marshaller).
- لو caller هو main thread → فقط direct invoke.
- لو caller هو worker → WARNING + direct invoke (Qt widget mutation undefined).

### 6.2 Lambda passed to subscribe()
- ValueError raised. caller يُجْبَر استخدام bound method.

### 6.3 Local nested function passed to subscribe()
- Stored as weakref.
- WARNING logged.
- Caller MUST keep strong ref (e.g., `self._cb = cb`).

### 6.4 Bound method of locally-defined class
- WARNING logged (EVT-02).
- Hint: prefer module-level أو class-level owners.

### 6.5 Subscribe during publish (re-entrancy)
- `_lock` is RLock — recursive acquire OK.
- New subscriber added during publish iteration → seen on next publish (snapshot).

### 6.6 Publish during shutdown
- Qt event loop torn down → `invokeMethod` raises.
- F-003: log error + stderr fallback.

### 6.7 change_listener on client startup
- subscribes to RPC_DISABLED/ENABLED (CL-6 one-shot).
- starts thread.
- pre-fix: stop/start race → 2 listeners. post-fix CL-5: generation token.

### 6.8 Server restart while listener polling
- /changes returns new epoch.
- listener publishes FORCE_RESYNC.
- UI invalidates cached views.

### 6.9 Token revocation while listener polling
- next /changes → 401.
- AuthenticationError caught.
- listener stops loop. operator notified.

### 6.10 Slow subscriber blocking listener
- F-006 + deferred publish: lock released قبل publish.
- subscriber على main thread (event_bus marshaller).
- listener thread continues polling.

## 7. المشاكل أو التعقيدات

### 7.1 event_bus
- ~400 سطر، single file، module-level globals (`_root`، `_marshaller`، `_subscribers`، `_lock`، `_off_thread_fallback_warned`).
- Multiple WARNING patterns (lambda، F-004، EVT-02، off-thread fallback) — harder to audit.
- Test setup requires QApplication، some tests mock `set_root`.

### 7.2 change_listener
- ~300 سطر مع complex state machine (running، paused، stopped، generation token).
- Pause/resume contract (RPC_DISABLED/ENABLED) coupled تَعالى مع watchdog.
- /changes payload size cap (Batch 06 / Snake.md 3.17): 5 MB. لو exceeded → refuse.

## 8. الكسور الحدودية

### 8.1 event_bus → PyQt6 directly
- imports `QObject`، `QMetaObject`، `Qt`، `Q_ARG`، `pyqtSlot`، `QWidget`.
- لو UI framework يَتَغَيَّر → wholesale rewrite.

### 8.2 change_listener → api_client + event_bus
- imports `api_client.poll_changes`، `event_bus.publish`، `event_bus.subscribe`.
- Bridges transport (api_client) + local pub/sub (event_bus).

### 8.3 event_bus → setting_keys.Events
- imports Events constants. acceptable cross-cutting.

### 8.4 change_listener → app_config
- `_is_client_mode()` reads role from config.

## 9. الدليل المختصر

**Files**:
- `utils/event_bus.py` (401 سطر).
- `utils/change_listener.py` (293 سطر).

**event_bus public surface**:
- `set_root(qwidget)` — line 51.
- `subscribe(event, callback)` — line 127.
- `unsubscribe(event, callback)` — line 198.
- `unsubscribe_all(owner_callbacks)` — line 227.
- `publish(event, data)` — line 264.

**event_bus globals**:
- `_root`، `_marshaller` — main-thread bridge.
- `_subscribers: dict[str, list]` — event → list of weakref.
- `_lock: RLock`.
- `_off_thread_fallback_warned: bool`.

**change_listener public surface**:
- `start()`، `stop()`، `is_running()`، `get_last_seq()`.

**change_listener globals**:
- `_thread`، `_stop_flag` (Event)، `_paused_flag` (Event).
- `_last_seq`، `_last_epoch`، `_lock`.
- `_listener_token` (generation)، `_listener_generation_lock`.
- `_rpc_events_wired` (one-shot guard).

**Markers الأساسية**:
- event_bus: F-01، F-003، F-004، F-11، EVT-02، Batch 07 / Snake.md 6.11+6.12.
- change_listener: R3-1، R5-8، R9-2، CL-5، CL-6، CLI-16، Batch 06 / Snake.md 3.10+3.13+3.17، F-006.

## 10. ملاحظات للمستقبل

### 10.1 ما يَنتقل سلوكياً

**event_bus**:
- Main-thread guarantee (cross-thread marshalling).
- WeakRef cleanup pattern.
- Lambda + local-function rejection / warning.
- Destroyed-widget guard.
- Identity-based cleanup.
- set_root invariant.
- Off-thread fallback warning.

**change_listener**:
- Client-mode-only invariant.
- Generation-token race protection.
- One-shot subscription guard.
- Deferred publish (no subscriber-blocks-listener).
- Auth failure stops loop.
- Epoch-mismatch full_resync.
- Active-mismatch-only check (CLI-16).

### 10.2 ما لا يَنتقل بشكله الحالي

**event_bus**:
- Direct PyQt6 dependency في pub/sub (لو UI framework يَتَغَيَّر).
- Module-level globals.
- Single-file 400-line implementation.
- Multiple ad-hoc warnings (lambda، local، EVT-02، off-thread).

**change_listener**:
- Module-level state machine.
- Polling-only model (no SSE / WebSocket).
- Hardcoded 30s timeout.
- 5 MB payload cap.

### 10.3 ما هو غير مَحسوم في current

- شَكل الـ pub/sub (in-process events vs message bus).
- شَكل الـ cross-process delivery (long-poll vs SSE vs WebSocket).
- شَكل الـ FORCE_RESYNC trigger (epoch UUID vs other).
- شَكل الـ subscriber lifetime management (WeakRef vs explicit register/unregister).
- شَكل الـ main-thread marshalling (Qt-bound vs framework-agnostic).
- هل subscribers يَجِب أن يَكونوا أصحاب pause/resume control بأنفسهم؟

# 21 — UI ↔ Event Bus Integration

## 1. الغرض

UI يَتفاعل بشكل كثيف مع `utils/event_bus`. هذا التقرير يَجمَع الـ patterns عبر windows: ما الـ events التي UI يَستهلكها/يُنتجها، marshalling إلى main thread، lifecycle subscription.

## 2. الفكرة الأساسية

event_bus هو **decoupling layer** بين:
- data writers (cases_db، scheduler، rpc_app).
- UI watchers (windows).

نَموذج loose coupling:
- writer publishes event بـ payload.
- subscribers يَستجيبون بدون knowledge عن writers.
- multiple subscribers per event مدعوم.

## 3. السلوكيات الموجودة

### 3.1 Events التي UI يَستهلكها (consumer)

| Event | Subscriber | الفعل |
|-------|-----------|-------|
| `CASE_ADDED` | main_window، history_window | reload table، update history |
| `CASE_UPDATED` | main_window، history_window، detail_window | reload affected card/row |
| `CASE_DELETED` | main_window، detail_window، history_window | remove row، possibly close detail |
| `CASE_RESTORED` (error.md #27) | main_window | re-add row (لا duplicate) |
| `IMPORT_COMPLETED` | main_window، history_window | reload table، reload columns |
| `STATUSES_CHANGED` | main_window | refresh status dropdowns |
| `COLUMNS_CHANGED` | main_window، table_widget | rebuild table headers |
| `SETTINGS_CHANGED` | main_window، table_widget | reload colors، invalidate row tint cache |
| `SCOPE_CHANGED` (publish من sidebar) | main_window | reload columns + table |
| `CIRCUIT_BREAKER_OPENED` | main_window، tray | show alert banner، set error icon |
| `CIRCUIT_BREAKER_CLOSED` | main_window، tray | hide banner، set normal icon |
| `DAILY_RESET_FAILED` | main_window | show DB warning banner |
| `DAILY_RESET_OK` | main_window | hide banner |
| `MIDNIGHT_RESET_REQUESTED` | (handled by main.py to call atomic_reset_notified) | — |
| `AUDIT_LOG_FAILURE` | main.py shows error dialog (via dialog_service) | — |
| `DB_HEALTH_DEGRADED` | (potential UI subscriber) | show warning banner (gap محتمل) |
| `FORCE_RESYNC` | main_window | reload everything |

### 3.2 Events التي UI يُنتجها (producer)

| Event | المُنتِج | السبب |
|-------|---------|------|
| `CASE_ADDED` | record_form بعد insert | tell others a new row exists |
| `CASE_UPDATED` | record_form، table_widget inline edit، common_actions batch_update | row changed |
| `CASE_DELETED` | (removed from common_actions in 2026-04-23 — DB layer publishes instead) | — |
| `CASE_RESTORED` | common_actions Undo callback | row restored |
| `IMPORT_COMPLETED` | import_window بعد write success | refresh UI |
| `SCOPE_CHANGED` | sidebar workspace switcher | tell others workspace changed |
| `STATUSES_CHANGED` | status_manager، (also status_db internal) | dropdowns refresh |
| `COLUMNS_CHANGED` | settings_window column manager | tables rebuild |

### 3.3 Subscription pattern (BaseWindow contract)

```python
class HistoryWindow(BaseWindow):
    def __init__(self):
        super().__init__(events_to_subscribe=[
            (Events.CASE_UPDATED, self._on_data_changed),
            (Events.CASE_ADDED, self._on_data_changed),
            (Events.CASE_DELETED, self._on_data_changed),
            (Events.IMPORT_COMPLETED, self._on_data_changed),
        ])
```

- subscriptions تُسَجَّل تلقائياً.
- تُلغى تلقائياً على close.
- لا "ghost callbacks" (BaseWindow Service 1).

### 3.4 main_window's special subscription (لا BaseWindow inheritance!)

`MainWindow` ليس QDialog → لا يَرِث BaseWindow → يَدير subscriptions يدوياً عبر `event_bus.subscribe` + `event_bus.unsubscribe` في `cleanup()`.

### 3.5 Marshalling إلى main thread

event_bus يَستخدم `QTimer.singleShot(0, callback)` لـ subscribers تَعمل على main thread. السبب: events قد تَأتي من scheduler thread أو RPC handler thread.

تفاصيل في تقرير منفصل (utils/event_bus.py — Foundation layer).

### 3.6 Server-side publishing for cross-client sync (2026-04-23)

`cases_db.batch_update_field` و `delete_cases_batch` تُنشر `CASE_UPDATED` / `CASE_DELETED` **من الـ data layer** بدلاً من UI.

السبب:
- في client mode، UI publishes event محلياً → main_window في same process refreshes.
- لكن server has its own UI (لو operator يَستخدم server PC). الـ server's main_window لا يَعرف حتى ينشر event محلياً.
- الحل: data layer يَنشر بعد commit. server's local UI يَستجيب. cross-client sync via change_log.

الـ duplication المحتملة (UI publish + DB layer publish) absorbs بـ visual refresh throttle.

## 4. القواعد والضمانات

### 4.1 BaseWindow contract = automatic cleanup
كل subclass يَستخدم `events_to_subscribe`. unsubscribe على close مَضمون.

### 4.2 لا direct event references في UI
UI لا يَستخدم strings مباشرة. كل event عبر `Events.<NAME>` (utils.setting_keys).

### 4.3 publish بعد commit (server-side في data layer)
لـ atomic semantics: لا event قبل DB commit.

### 4.4 CASE_RESTORED ≠ CASE_ADDED
distinction load-bearing (error.md #27). conflating them = duplicate-row UI bugs.

### 4.5 Marshalling guarantee
events من background threads safely arrive في main thread.

## 5. الحالات الخاصة والـ edge cases

### 5.1 Window closes أثناء event in-flight
event مَركَّب على `QTimer.singleShot(0, callback)` queue. window close → unsubscribe. لو event يَصِل بعد unsubscribe، callback لا يُنفَّذ.

### 5.2 Multiple windows of same type
لو 2 history_windows مفتوحتان، kلاهما subscribes. event يُنشَر → kلاهما يُحَدِّث. acceptable.

### 5.3 Event flood (1000 cases bulk update)
- batch_update_field → publish 1 event (ليس 1000).
- subscribers refresh once.

### 5.4 publisher fails بعد publish
event delivered already. subscribers can't undo. أحياناً = stale UI لو DB commit فشل (لكن code patterns تَنشر بعد commit دائماً).

### 5.5 SCOPE_CHANGED أثناء reload
race: reload يَأخذ 2 seconds، user يُغَيِّر scope في الـ middle. event_bus يَلتقط. main_window يَنتظر reload الأولى تُنتهي ثم يُحَفِّز second reload؟ — implementation detail يَحتاج تحقّق.

## 6. المشاكل أو التعقيدات

### 6.1 لا enforcement على contract الـ payload
`event_bus.publish('CASE_UPDATED', {'id': X})` payload free-form. لو publisher يَنسى include id، subscriber crashes.

### 6.2 Event names hardcoded
`utils.setting_keys.Events` يَحوي constants. لو event جديد، يَجب update هناك + كل subscribers + كل publishers.

### 6.3 No event ordering guarantee
`QTimer.singleShot(0, ...)` لا يَضمن FIFO. قد يَصل CASE_UPDATED قبل CASE_DELETED على نفس case (wrong order).

### 6.4 Lazy imports في subscribers
كثير من subscribers `from utils.setting_keys import Events` lazily. typo = AttributeError runtime.

## 7. الكسور الحدودية

- UI ↔ event_bus = clean (cross-cutting boundary).
- data layer publishes events في 2026-04-23 — UI يَستهلك. لكن UI أيضاً يَنشر — duplication.

## 8. الدليل المختصر

- Files: كل UI files.
- Module: `utils/event_bus.py` (موَ�ثَّق في Foundation/Cross-cutting، ليس UI).
- Pattern: `events_to_subscribe=[(Events.X, callback)]` في BaseWindow.
- Markers: error.md #27، 2026-04-23 (server-side publish).

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **Decoupling عبر event bus** بين data + UI.
- **Marshalling تلقائي** إلى main thread.
- **Lifecycle-bound subscriptions** (BaseWindow).
- **Server-side publish** بعد commit (cross-process sync).
- **CASE_RESTORED ≠ CASE_ADDED** distinction.
- **Event constants centralized**.

### 9.2 ما لا يَجب نسخه
- payload schema غير مَفروض — يَستحق typed events.
- ordering غير مَضمون — قد يَكون priority queue أو vector clocks.
- duplication بين UI publish + data publish.

### 9.3 الـ open questions
- typed events (TypedDict per event)؟
- priority/ordered delivery؟
- cross-process event bus (server يُنشر، clients تَستجيب)؟
- event sourcing (replay events للـ debugging)؟

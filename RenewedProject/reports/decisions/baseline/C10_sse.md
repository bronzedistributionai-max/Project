# C10 — SSE Transport

## القَرار

**ابدأ بـ Starlette `StreamingResponse` المُتَضَمَّنَة في FastAPI** — لا dependency منفصلة.

| العنصر | القيمة |
|---------|--------|
| المكتبة | Starlette (transitive of FastAPI) |
| API | `from starlette.responses import StreamingResponse` |
| Media type | `text/event-stream` |
| Heartbeat | manual (timer-based يَستَخدِم `await asyncio.sleep(...)`) |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- Starlette (تَحت FastAPI) يَدعَم SSE via `StreamingResponse(generator, media_type='text/event-stream')`.
- لا حاجَة لـ مكتبة منفصلة ابتدائياً.
- Cross-Cutting §10.2 يَصِف «Serializes envelope to SSE-friendly JSON. Sends via HTTP/SSE stream» — يُمكِن تَنفيذه بـ `StreamingResponse` pure.
- تَجَنُّب dependency إِضافية إذا الميزات الـ core كافِيَة.

## Trigger للترقية إلى `sse-starlette`

إذا احتاج Phase 7 (Communication) إلى:
- Built-in heartbeat (ping every N seconds).
- `Last-Event-ID` parsing من client.
- Auto-reconnect logic معقد.
- `EventSource` server-side helpers.

وقتها → `sse-starlette>=2.1,<3.0` + توثيق في `decisions/new_findings/`.

## التَوصية النهائية

- ابدأ بـ Starlette pure.
- إذا ظَهَرَت الحاجَة لـ `sse-starlette` خلال Phase 7 → توثيق finding.

## Last-Event-ID Handling

```python
last_event_id = request.headers.get('Last-Event-ID')
# query DB أو in-memory cache للـ events منذ هذا الـ ID
# yield events بـ format:
# id: <event_id>\nevent: <type>\ndata: <json>\n\n
```

(Communication Blueprint line 394.)

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد ابتدائياً (Starlette pure) + قابل للترقية.

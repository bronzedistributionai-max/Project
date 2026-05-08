# C9 — uvicorn

## القَرار

**uvicorn[standard] 0.30+**

```toml
uvicorn = {version = ">=0.30,<1.0", extras = ["standard"]}
```

`<1.0` لأن uvicorn لم يَصِل لـ 1.0 بَعد.

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **uvicorn 0.30** (June 2024) دَعَم Python 3.13 + async features.
- `[standard]` extras يَزيد الأَداء على Linux/Mac (uvloop)، يَحمي على Windows (httptools fallback).

## الميزات المطلوبة

| الميزة | المرجع |
|---------|---------|
| in-process daemon thread | Communication Architecture line 117 |
| graceful shutdown | Communication Architecture line 113 (R5-6) |
| lifespan events للـ startup/shutdown | Lifecycle Blueprint §4 |
| Programmatic config (لا CLI) | لتشغيل كـ embedded server |
| TLS / SSL configuration | Communication §19.2 |
| WebSocket support (المستقبل) | extras يَضمَن websockets package |

## ملاحظة على Windows

- `uvloop` لا يَعمَل على Windows (Linux/Mac only) — `httptools` only يَكفي.
- `[standard]` extras يَتَعامَل مع هذا تلقائياً.

## Programmatic Usage (لا CLI)

```python
config = uvicorn.Config(app, host='127.0.0.1', port=8765)
server = uvicorn.Server(config)
# Run in daemon thread for in-process server
```

## ما هو ممنوع

- ❌ تَشغيل uvicorn عبر CLI command (`uvicorn app:app`) — يَجِب programmatic.
- ❌ uvicorn workers على Windows (multiprocessing limitations).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

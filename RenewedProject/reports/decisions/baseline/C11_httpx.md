# C11 — HTTP Client (httpx)

## القَرار

**httpx 0.27+**

```toml
httpx = ">=0.27,<1.0"
```

API style: sync + async في API واحد. `<1.0` لأن httpx لم يَصِل لـ 1.0 بَعد.

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- Communication blueprint line 1465 يَتَرَدَّد بَين `requests` و `httpx`: `# OR httpx for async`.
- httpx يَدعَم sync + async في نَفس API — يُسَهِّل ترقِية مستقبلية.
- httpx يَدعَم HTTP/2 native — مفيد للـ SSE transport.
- `requests 2.32` في maintenance mode منذ 2024، `urllib3` لا يَدعَم HTTP/2.
- `requests` لا يَدعَم async natively.

## الميزات المطلوبة

- TLS pinning عبر custom `httpx.HTTPTransport` (Communication blueprint line 2117 — يَحتاج re-design من `requests` إلى `httpx`).
- cookie jar handling.
- Streaming response support (لـ SSE consume on client side).
- Connection pooling.
- `Client` (sync) + `AsyncClient` (async) — same API.
- Timeout configuration (per-request + default).
- Retry hooks (لكن نَستَخدِم Reliability primitive، ليس httpx-internal).

## ما هو ممنوع

- ❌ `requests` library (legacy، لا async، urllib3-based).
- ❌ `aiohttp` (لا integrate نظيفاً مع sync code).
- ❌ `urllib` / `urllib3` direct (low-level، لا cookie jar).

## Cert Pinning Re-design

بَدَلاً من `requests.adapters.HTTPAdapter` subclass:
- استِخدام `httpx.HTTPTransport(verify=ssl_context)` مع custom `SSLContext`.
- أو `httpx.HTTPTransport` مع verify callback.

يَحتاج توثيق في Communication blueprint §19.2.

## CI Guards

```toml
# ruff custom rules
forbid `import requests` في `src/communication/`
forbid `import aiohttp`
```

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

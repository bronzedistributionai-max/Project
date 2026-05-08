# 01 — Manifest §7.1 Closure: FastAPI

## Manifest §7.1 Entry المُغلَق

«HTTP REST + FastAPI vs gRPC»

## القَرار النهائي

**FastAPI 0.110+** للـ HTTP transport في Communication layer.

```toml
fastapi = ">=0.110,<1.0"
```

تَفصيل تقني كامل في [../baseline/C8_fastapi.md](../baseline/C8_fastapi.md).

## التبرير الفني

- FastAPI 0.110 (Q1 2024) دَعَم Pydantic 2 stable + Python 3.13.
- يَتَكامَل بسلاسة مع Pydantic v2 (auto validation + OpenAPI generation).
- يَدعَم SSE via `StreamingResponse`.
- ecosystem واسِع + maintenance قَوي.

## البدائل المرفوضة

| البديل | السبب |
|---------|--------|
| Litestar | maintenance أَقَلّ، ecosystem أَصغَر، لا يَحلّ مُشكِلَة محدَّدَة |
| gRPC | overkill لـ desktop app، يَحتاج proto files، لا يَدعَم SSE natively |
| aiohttp | لا integrate مع Pydantic v2 بنَفس سَهولة FastAPI |
| Starlette pure | FastAPI يَبني عليه؛ FastAPI يُضيف Pydantic + OpenAPI free |
| Flask + Marshmallow | sync only، complex async story، Pydantic compat ضَعيف |

## المصدر

المستخدم — رسالة 2026-05-07 (baseline تفصيلي، المجموعة C-8).

## الأَثَر

- Communication blueprint يَستَخدِم FastAPI كـ canonical transport.
- All routes typed via Pydantic.
- OpenAPI 3.x auto-generation مُفَعَّل.
- SSE via Starlette `StreamingResponse` (per [C10](../baseline/C10_sse.md)).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: ✅ Manifest §7.1 entry مُغلَق.

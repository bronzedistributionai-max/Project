# C8 — FastAPI

## القَرار

**FastAPI 0.110+**

```toml
fastapi = ">=0.110,<1.0"
```

`<1.0` لأن FastAPI لم يَصِل لـ 1.0 بَعد.

## المصدر

المستخدم — رسالة 2026-05-07.

## Manifest §7.1 Closure

✅ يُغلِق Manifest §7.1 entry: «HTTP REST + FastAPI vs gRPC». تَفصيل في [../manifest_closures/01_fastapi_closure.md](../manifest_closures/01_fastapi_closure.md).

## التبرير الفني

- **FastAPI 0.110** (Q1 2024) دَعَم Pydantic 2 stable + Python 3.13.
- 0.110+ أضافت `Annotated[]` dependency injection patterns الحديثة.
- يَتَكامَل بسلاسة مع Pydantic v2 (auto validation + OpenAPI generation).
- يَدعَم SSE via `StreamingResponse`.

## الميزات المطلوبة

| الميزة | المرجع |
|---------|---------|
| Pydantic auto-validation للـ request/response | Communication Blueprint line 167 |
| OpenAPI 3.x auto-generation | Communication Blueprint line 970 |
| Dependency injection (`Depends()`, `Annotated`) | Communication Blueprint line 1802 |
| Path parameters typed | Communication Blueprint §6 |
| Query parameters typed | Communication Blueprint §6 |
| Body validation | Communication Blueprint line 167 |
| `StreamingResponse` for SSE | Cross-Cutting §10 |
| Middleware stack | Communication Blueprint §6 |
| Exception handlers | Communication Blueprint §20.1 |
| Custom response models | Communication Blueprint §7 |
| `APIRouter` for modular routing | Communication Blueprint §6 |

## ما هو ممنوع

- ❌ Routes بدون typed Pydantic schemas.
- ❌ raw `dict[str, Any]` request/response (must use Pydantic).
- ❌ `from fastapi` خارج Communication layer.
- ❌ blocking I/O في async route handlers.

## البدائل المرفوضة

| البديل | السبب |
|---------|--------|
| Litestar | maintenance أَقَلّ، ecosystem أَصغَر |
| gRPC | overkill لـ desktop app، يَحتاج proto files، لا SSE natively |
| aiohttp | لا integrate مع Pydantic v2 بنَفس سَهولة FastAPI |
| Starlette pure | FastAPI يَبني عليه؛ FastAPI يُضيف Pydantic + OpenAPI free |
| Flask + Marshmallow | sync only، complex async story، Pydantic compat ضَعيف |

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

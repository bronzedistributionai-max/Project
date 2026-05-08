# 📋 Manifest §7.1 Closures Index

> 4 closures لـ Manifest §7.1 "open implementation choices" تَمَّت عبر baseline 2026-05-07.

---

## القرارات (4)

| # | الملف | Manifest §7.1 entry | القرار | البديل المرفوض |
|---|--------|----------------------|---------|------------------|
| 01 | [01_fastapi_closure.md](01_fastapi_closure.md) | HTTP REST + FastAPI vs gRPC | FastAPI 0.110+ | gRPC، Litestar، aiohttp، Flask |
| 02 | [02_apscheduler_closure.md](02_apscheduler_closure.md) | APScheduler vs alternatives | APScheduler 3.x | Celery beat، 4.x beta، rq-scheduler |
| 03 | [03_sentry_closure.md](03_sentry_closure.md) | Sentry vs alternative | sentry-sdk 2.x | Glitchtip، OpenTelemetry، Rollbar |
| 04 | [04_msvcrt_closure.md](04_msvcrt_closure.md) | Single-instance lock | msvcrt (Windows-only) | filelock (مؤجَّل cross-platform) |

---

## الـ Closure Pattern

كل closure يَحوي:
1. **Manifest §7.1 entry** المُغلَق (نَصّ صَريح).
2. **القرار النهائي** + Pin.
3. **التبرير الفني** (مَع reference إلى future docs).
4. **البدائل المرفوضَة** + سَبَب الرفض.
5. **ربط بـ baseline file** الـ relevant.

---

> **آخر تحديث**: 2026-05-07.
> **الحالة**: 4/4 closures مُعتَمَدَة.

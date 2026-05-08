# 02 — Manifest §7.1 Closure: APScheduler

## Manifest §7.1 Entry المُغلَق

«APScheduler vs alternatives» + «APScheduler يَبقى».

## القَرار النهائي

**APScheduler 3.10+** للـ scheduling في Services & Jobs layer.

```toml
APScheduler = ">=3.10,<4.0"
```

تَفصيل تقني كامل في [../baseline/D12_apscheduler.md](../baseline/D12_apscheduler.md).

## التبرير الفني

- Services blueprint يَستَخدِم **APScheduler 3.x semantics** على نَحو واسع (`EVENT_JOB_MISSED`، `BackgroundScheduler`، `CronTrigger localzone=True`).
- APScheduler 4.x غَيَّر API جذرياً + لا يَزال غير stable.
- 3.x يَكفي لـ 10 jobs الـ topology (per blueprint §10).
- Port abstraction (`SchedulerPort`) يَسمَح بالتَبديل لاحِقاً.

## البدائل المرفوضة

| البديل | السبب |
|---------|--------|
| APScheduler 4.x | غير stable، API مُختَلِف، blueprint يَحتاج إعادة كتابة كاملة |
| Celery beat | overkill، يَحتاج Redis/RabbitMQ broker، تَعقيد deployment |
| custom asyncio scheduler | re-implementation لميزات APScheduler الموجودة |
| `rq-scheduler` | يَحتاج Redis، نَفس مُشكِلَة Celery |
| `schedule` library | لا cron syntax، لا persistence، لا event listeners |

## المصدر

المستخدم — رسالة 2026-05-07 (baseline تفصيلي، المجموعة D-12).

## الأَثَر

- Services blueprint يَستَخدِم APScheduler 3.x كـ canonical scheduler.
- Adapter location: `src/services/jobs/scheduler_adapter_apscheduler.py`.
- `from apscheduler` خارج الـ adapter = forbidden.
- 10 jobs declarative في `JobRegistry` (per [D12](../baseline/D12_apscheduler.md)).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: ✅ Manifest §7.1 entry مُغلَق.

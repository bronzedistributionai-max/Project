# D12 — APScheduler

## القَرار

**APScheduler 3.10+**

```toml
APScheduler = ">=3.10,<4.0"
```

| العنصر | القيمة |
|---------|--------|
| Major version | 3.x (NOT 4.x) |
| Adapter location | `src/services/jobs/scheduler_adapter_apscheduler.py` |

## المصدر

المستخدم — رسالة 2026-05-07.

## Manifest §7.1 Closure

✅ يُغلِق Manifest §7.1 entries: «APScheduler vs alternatives» + «APScheduler يَبقى». تَفصيل في [../manifest_closures/02_apscheduler_closure.md](../manifest_closures/02_apscheduler_closure.md).

## التبرير الفني

الـ blueprint يَستَخدِم **APScheduler 3.x semantics** على نَحو واسع:
- `EVENT_JOB_MISSED` (3.x event constant).
- `BackgroundScheduler` import path (`apscheduler.schedulers.background`).
- `CronTrigger('0 5 0 * * *', localzone=True)` (3.x signature).

**APScheduler 4.x غَيَّر API جذرياً** ولا يَزال غير stable:
- 4.x حَذَف `localzone=True` parameter.
- 4.x غَيَّر event names.
- 4.x غَيَّر `BackgroundScheduler` import path.

Port abstraction (`SchedulerPort`) في Services blueprint يَسمَح بالتَبديل لاحِقاً.

## الميزات المطلوبة

| الميزة | المرجع |
|---------|---------|
| `BackgroundScheduler` | Services Blueprint §10.14 line 2184 |
| `IntervalTrigger`, `CronTrigger`, `OneShotTrigger` | Services Blueprint §10.3 line 2055-2089 |
| `EVENT_JOB_MISSED` listener | Services Blueprint §10.14 line 2190 |
| `add_listener(callback, mask)` | Services Blueprint §10.14 |
| Sentry forwarding via exception listener | Cross-Cutting Architecture line 103 |
| `localzone=True` parameter | Services Blueprint line 2104 |
| `pause_job()`, `resume_job()` | Services blueprint shutdown drain |
| `remove_job()`, `remove_all_jobs()` | Services blueprint cleanup |

## Job Topology (9 jobs مَعروفة)

| Job | Trigger | Service Method |
|------|---------|------------------|
| check_cycle | `IntervalTrigger(N min)` | `NotificationCycleService.run_cycle` |
| midnight_reset | `CronTrigger('0 5 0 * * *')` | `NotificationCycleService.reset_daily` |
| auto_backup | `IntervalTrigger(6h)` | `MaintenanceService.run_auto_backup` |
| db_optimize | `IntervalTrigger(7d)` | `MaintenanceService.run_db_optimize` |
| history_cleanup | `IntervalTrigger(24h)` | `MaintenanceService.run_history_cleanup` |
| purge_deletions | `IntervalTrigger(24h)` | `MaintenanceService.run_purge_deletions` |
| disk_usage_check | `IntervalTrigger(24h)` | `MaintenanceService.run_disk_usage_check` |
| change_log_heartbeat | `IntervalTrigger(5min)` | `MaintenanceService.run_change_log_heartbeat` |
| staging_cleanup | `IntervalTrigger(24h)` | `MaintenanceService.run_staging_cleanup` |
| health_check | `IntervalTrigger(60min)` | `MaintenanceService.run_health_check` |

## ما هو ممنوع

- ❌ `from apscheduler` خارج `services/jobs/scheduler_adapter_apscheduler.py` (Services Blueprint line 2203).
- ❌ APScheduler 4.x (API breaking).
- ❌ Direct `BackgroundScheduler()` instantiation in business code.
- ❌ Adding/removing jobs at runtime — كلها declarative في `JobRegistry`.

## البدائل المرفوضة

| البديل | السبب |
|---------|--------|
| APScheduler 4.x | غير stable، API مُختَلِف، blueprint يَحتاج إعادة كتابة كاملة |
| Celery beat | overkill، يَحتاج Redis/RabbitMQ broker، تَعقيد deployment |
| custom asyncio scheduler | re-implementation لميزات APScheduler الموجودة |
| `rq-scheduler` | يَحتاج Redis، نَفس مُشكِلَة Celery |
| `schedule` library | لا cron syntax، لا persistence، لا event listeners |

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

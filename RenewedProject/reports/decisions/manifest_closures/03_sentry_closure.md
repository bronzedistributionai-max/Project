# 03 — Manifest §7.1 Closure: Sentry

## Manifest §7.1 Entry المُغلَق

«Sentry vs alternative».

## القَرار النهائي

**sentry-sdk 2.0+** للـ error reporting في Logging & Diagnostics layer.

```toml
sentry-sdk = ">=2.0,<3.0"
```

تَفصيل تقني كامل في [../baseline/F16_sentry.md](../baseline/F16_sentry.md).

## التبرير الفني

- sentry-sdk 2.0 (Apr 2024) أَعادَت كتابة الـ SDK مع async support + Python 3.13.
- 2.x stable + maintained.
- Logging blueprint يَستَخدِم `sentry_sdk` صَراحَةً في 6+ مَواضِع.

## البدائل المرفوضة

| البديل | السبب |
|---------|--------|
| Glitchtip | API compat ادعاء فقط، قد لا يَدعَم كل integrations |
| OpenTelemetry | focus على tracing/metrics، error reporting أَقَلّ تَطَوُّراً |
| self-hosted Sentry | deployment overhead overkill |
| Rollbar / Bugsnag | maintenance أَقَلّ، blueprint لا يَستَهدِفها |
| Custom error reporting | re-implementation لميزات SDK موجودة |

## المصدر

المستخدم — رسالة 2026-05-07 (baseline تفصيلي، المجموعة F-16).

## الأَثَر

- Logging blueprint يَستَخدِم sentry_sdk كـ canonical error reporting.
- Adapter location: `src/logging_diagnostics/external/sentry_adapter.py`.
- Module-level `sentry_sdk.init()` = forbidden (lazy init only).
- 6-layer PII scrub mandatory في `before_send` hook.
- per-install user salt 256-bit (F-27).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: ✅ Manifest §7.1 entry مُغلَق.

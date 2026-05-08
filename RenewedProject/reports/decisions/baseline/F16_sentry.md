# F16 — Sentry SDK

## القَرار

**sentry-sdk 2.0+**

```toml
sentry-sdk = ">=2.0,<3.0"
```

| العنصر | القيمة |
|---------|--------|
| Init pattern | lazy init (NO module-level `sentry_sdk.init()`) |
| Adapter location | `src/logging_diagnostics/external/sentry_adapter.py` |

## المصدر

المستخدم — رسالة 2026-05-07.

## Manifest §7.1 Closure

✅ يُغلِق Manifest §7.1 entry: «Sentry vs alternative». تَفصيل في [../manifest_closures/03_sentry_closure.md](../manifest_closures/03_sentry_closure.md).

## التبرير الفني

- **sentry-sdk 2.0** (Apr 2024) أَعادَت كتابة الـ SDK مع async support + Python 3.13.
- 2.x stable + maintained.
- pin `<3.0` يَحمي من breaking changes.
- Logging blueprint يَستَخدِم `sentry_sdk` صَراحَةً في 6+ مَواضِع.

## الميزات المطلوبة

| الميزة | المرجع |
|---------|---------|
| `sentry_sdk.init(dsn=..., before_send=..., release=...)` | Logging Blueprint line 2603 |
| `before_send` callback (PII scrub) | Logging Blueprint line 2603 — fundamental invariant |
| `sentry_sdk.integrations.logging.LoggingIntegration` | Logging Blueprint line 2607 |
| `sentry_sdk.set_user({'id': user_id})` | Logging Blueprint line 2626 |
| `sentry_sdk.push_scope()` context manager | Logging Blueprint line 2636 |
| `sentry_sdk.capture_exception(exc_info_tuple)` | Logging Blueprint line 2641 |
| `sentry_sdk.add_breadcrumb()` | للـ context |
| `sentry_sdk.flush(timeout)` | للـ shutdown |
| `release` parameter | للـ version tracking |
| `environment` parameter | لـ dev/staging/prod separation |

## Critical Invariants (Manifest §5)

- **6-layer PII scrub** في `before_send` hook.
- **per-install user salt** (F-27 — 32-byte).
- **opt-in only** (لا automatic capture بدون consent).

## ما هو ممنوع

- ❌ Module-level `sentry_sdk.init()` calls (Logging Blueprint line 2567 AST guard).
- ❌ `before_send=None` (PII scrub mandatory).
- ❌ Sending PII directly via `sentry_sdk.capture_message()` بدون scrub.
- ❌ Hardcoded DSN في source code (must come from Configuration).

## البدائل المرفوضة

| البديل | السبب |
|---------|--------|
| Glitchtip | API compat ادعاء فقط، قد لا يَدعَم كل integrations |
| OpenTelemetry | focus على tracing/metrics، error reporting أَقَلّ تَطَوُّراً |
| self-hosted Sentry | deployment overhead overkill |
| Rollbar / Bugsnag | maintenance أَقَلّ، blueprint لا يَستَهدِفها |
| Custom error reporting | re-implementation لميزات SDK موجودة |

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

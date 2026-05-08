# B7 — Pydantic Settings

## القَرار

**pydantic-settings 2.5+**

```toml
pydantic-settings = ">=2.5,<3.0"
```

Package separation: مُنفَصِل عن pydantic core في v2.

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **pydantic-settings 2.5+** يَدعَم Pydantic 2.9+ + Python 3.13.
- مَذكور في Configuration Blueprint §1 line 164: «Pydantic v2 typed models for config objects + Pydantic Settings for environment-aware loading + custom Registry layer».
- في Pydantic v2، `BaseSettings` انتَقَلَت إلى هذا الـ separate package.

## الميزات المطلوبة

- `BaseSettings` للـ environment config (Configuration Blueprint §4 line 208).
- `model_config = SettingsConfigDict(env_file='.env', env_prefix='APP_')`.
- Environment variable parsing مع typed validation.
- `.env` file support.
- Multi-source config (env + .env + defaults).

## Use Cases

- Server-side environment config (DB URL، secrets paths، Sentry DSN).
- CI/dev environment overrides.
- Test-specific config injection.

## القَرار التَكميلي

استِخدام `BaseSettings` فقط لـ **environment-driven config**، **NOT** business config.
Business config = `BaseModel` regular.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

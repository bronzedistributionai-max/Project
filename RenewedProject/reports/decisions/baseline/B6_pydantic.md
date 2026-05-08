# B6 — Pydantic

## القَرار

**Pydantic v2 (≥2.9)**

```toml
pydantic = ">=2.9,<3.0"
```

| العنصر | القيمة |
|---------|--------|
| API style | Pydantic v2 only |
| Pydantic-core | يَأتي تلقائياً (Rust binary، ~3MB) |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **Pydantic 2.9** (Sep 2024) أضاف Python 3.13 support الموَثوق.
- 2.10+ أضافت تَحسينات adapter API.
- `<3.0` يَحمي من Pydantic 3.x (لا يَوجد بَعد، لكن مستقبلي).
- Configuration Blueprint §4 line 202 يَقترِح `pydantic>=2.0,<3.0` لكن **2.9+ هو safer lower bound** لـ Python 3.13.

## الميزات المطلوبة

| الميزة | المرجع في future docs |
|---------|--------------------------|
| `BaseModel` | Cross-Cutting Blueprint §6.9 |
| `Field()` constraints | Configuration Blueprint §4 |
| `field_validator` decorator | Configuration Blueprint §4 |
| `model_validator` decorator | Configuration Blueprint §4 |
| `SecretStr` + `SecretBytes` | Configuration Blueprint §4.6 line 196 |
| `model_config = ConfigDict(...)` | Communication Blueprint line 1051 |
| `model_dump()`, `model_dump_json()` | Communication Blueprint line 972 |
| `frozen=True` for immutable DTOs | Cross-Cutting §5.1 |
| `TypeAdapter` for runtime validation | Configuration §4 |
| JSON Schema export | Configuration Blueprint §4 line 191 |
| `ValidationError` typed exception | Cross-Cutting §13.1 |
| Discriminated unions | للـ event payloads |
| Schema versioning via `schema_version: int` | Cross-Cutting §5.8 |

## ما هو ممنوع

- ❌ Pydantic v1 API patterns: `@validator`, `@root_validator`, `Config` class.
- ❌ `from pydantic.v1 import ...` (v1 compat layer).
- ❌ `from pydantic import BaseSettings` (انتَقَلَت إلى `pydantic-settings`).
- ❌ Mixing Pydantic + dataclass + attrs في DTOs نفسها.

## CI Guards

```toml
# ruff custom rules
forbid `@validator(`              # Pydantic v1
forbid `@root_validator(`         # Pydantic v1
forbid `class Config:` inside BaseModel subclasses
forbid `from pydantic.v1`
forbid `from pydantic import BaseSettings`  # use pydantic-settings
```

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

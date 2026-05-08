# A1 — Python

## القَرار

**Python 3.13**

```toml
requires-python = ">=3.13,<3.14"
```

CI matrix: Python 3.13 فقط ابتدائياً.

## المصدر

المستخدم — رسالة 2026-05-07.

## الميزات المطلوبة (من future docs)

| الميزة | المرجع |
|---------|---------|
| `StrEnum` (Python 3.11+) | Cross-Cutting Architecture §6.1 (33-event registry) |
| `from __future__ import annotations` | Logging Blueprint §8 |
| `Self` type | Cross-Cutting Blueprint §6 (Protocol contracts) |
| Generic syntax `class Foo[T]:` | Cross-Cutting Architecture §11.2 (`RetryResult[T]`) |
| Frozen dataclass | Cross-Cutting Architecture §5.1 |
| `match` statements | Phase 5 (Business Logic) |
| Better error messages + traceback enhancements | Python 3.13 native |

## ما هو ممنوع

- ❌ Python 3.11 (قديم).
- ❌ Python 3.12 (security-only mode).
- ❌ Python 3.10 وأقدم.
- ❌ Python 3.14 (latest، احتمال incompatibilities).
- ❌ Free-threaded build (PEP 703) — experimental in 3.13، ليس production-ready.

## CI Guard

pre-commit hook يَفحص `pyproject.toml` لمنع `python_implementation_threading_disabled=true` أو أَيّ free-threaded flags.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

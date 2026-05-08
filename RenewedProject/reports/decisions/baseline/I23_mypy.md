# I23 — mypy

## القَرار

**mypy 1.13+ (strict على core packages فقط)**

```toml
mypy = ">=1.13,<2.0"
```

| العنصر | القيمة |
|---------|--------|
| Strategy | strict على core packages، relaxed على tests |
| Config location | `[tool.mypy]` في `pyproject.toml` |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **mypy 1.13** (Q4 2024) دَعَم Python 3.13 type hints الجديدة.
- 1.x stable line.

## Strict على core packages

- `src/shared_primitives/` (Eventing + Reliability).
- `src/configuration/`.
- `src/database/`.

## Relaxed (مُؤَقَّتاً)

- legacy code (لو أُدمِجَ).
- compatibility shims.
- tests (mypy بـ relaxed config).

## Plugins موصى بها

- `pydantic.mypy` (built-in في Pydantic 2.9+).
- `sqlalchemy.ext.mypy.plugin` (في `sqlalchemy[mypy]`).

## Config مقتَرَح

```toml
[tool.mypy]
python_version = "3.13"
strict = false
plugins = ["pydantic.mypy", "sqlalchemy.ext.mypy.plugin"]

[[tool.mypy.overrides]]
module = ["src.shared_primitives.*", "src.configuration.*", "src.database.*"]
strict = true
disallow_any_explicit = true
warn_unused_ignores = true

[[tool.mypy.overrides]]
module = ["tests.*"]
disallow_untyped_defs = false
```

## ما هو ممنوع

- ❌ `# type: ignore` بدون تَعليق + سَبَب محدد.
- ❌ `Any` في public APIs (محصور في internal helpers).
- ❌ pyright / pyre / pytype كأَساس (mypy فقط).
- ❌ skipping type annotations في core packages.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

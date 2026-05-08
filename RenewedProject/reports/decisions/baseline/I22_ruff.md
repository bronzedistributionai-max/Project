# I22 — ruff

## القَرار

**ruff 0.6+ (lint + format)**

```toml
ruff = ">=0.6,<1.0"
```

| العنصر | القيمة |
|---------|--------|
| Config location | `[tool.ruff]` في `pyproject.toml` |
| Replaces | Flake8 + isort + Black + pylint (subset) |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **ruff 0.6** (Aug 2024) أضاف stable rule set + Python 3.13 support.
- Rust-based — سَريع جداً (10-100x من Flake8).
- pin `<1.0` لأن ruff لم يَصِل إلى 1.0 بَعد.

## Rules مُفَعَّلَة

| Rule set | الغَرَض |
|-----------|---------|
| E | pycodestyle errors |
| W | pycodestyle warnings |
| F | Pyflakes (unused imports، undefined names) |
| I | isort (import sorting) |
| B | flake8-bugbear (common bugs) |
| UP | pyupgrade (Python 3.13 syntax) |
| N | PEP8 naming conventions |
| C90 | mccabe complexity |
| S | flake8-bandit (security) |
| RUF | ruff-specific rules |
| ASYNC | async-specific issues |
| SIM | flake8-simplify |
| TID | flake8-tidy-imports |

## Config مقتَرَح

```toml
[tool.ruff]
target-version = "py313"
line-length = 100

[tool.ruff.lint]
select = ["E", "W", "F", "I", "B", "UP", "N", "C90", "S", "RUF", "ASYNC", "SIM", "TID"]
ignore = []

[tool.ruff.format]
# Black-compatible
quote-style = "single"
```

## Custom Rules (per CI Guards)

- forbid `from sqlalchemy.orm import Session`.
- forbid `import psycopg2`.
- forbid `from PyQt6` في non-UI layers.
- forbid `from apscheduler` خارج adapter.
- forbid `event_bus.publish` مع raw string.
- forbid `breaker = CircuitBreaker(...)` module-level.

## ما هو ممنوع

- ❌ Flake8 (مُستبدَل).
- ❌ isort standalone (مُدمَج في ruff).
- ❌ Black (مُستبدَل بـ `ruff format`).
- ❌ pylint كأَساس (overlap كبير، ruff أَسرع).
- ❌ autopep8 / yapf.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

# I20 — pytest

## القَرار

**pytest 8.3+**

```toml
pytest = ">=8.3,<9.0"
```

| العنصر | القيمة |
|---------|--------|
| Config location | `[tool.pytest.ini_options]` في `pyproject.toml` |
| Test directory | `tests/` |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **pytest 8.3** (June 2024) دَعَم Python 3.13.
- 8.x stable line.
- pin `<9.0` للحماية.

## Plugins موصى بها

| Plugin | Pin | Use case |
|---------|------|----------|
| `pytest-asyncio` | `>=0.23,<1.0` | اختبارات async (Communication SSE) |
| `pytest-cov` | `>=5,<7` | coverage reports |
| `pytest-mock` | `>=3.14,<4` | `mocker` fixture |
| `pytest-xdist` | `>=3.6,<4` | parallel test execution |
| `pytest-timeout` | `>=2.3,<3` | per-test timeout limits |

## Config مقتَرَح

```toml
[tool.pytest.ini_options]
minversion = "8.0"
testpaths = ["tests"]
addopts = "-ra --strict-markers --strict-config"
asyncio_mode = "strict"
markers = [
    "integration: integration tests (require running services)",
    "slow: slow tests (>1s)",
]
```

## ما هو ممنوع

- ❌ `unittest` (stdlib) كأَساس — pytest فقط.
- ❌ `nose` / `nose2` (deprecated).
- ❌ Auto-skip slow tests بدون CI gate.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

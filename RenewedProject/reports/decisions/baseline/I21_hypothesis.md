# I21 — Hypothesis

## القَرار

**Hypothesis 6.110+ (selective use)**

```toml
hypothesis = ">=6.110,<7.0"
```

| العنصر | القيمة |
|---------|--------|
| Strategy | **Selective** use (NOT every test) |
| Strategies location | `tests/_strategies/` |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **Hypothesis 6.110+** يَدعَم Python 3.13.
- 6.x stable line منذ 2017.
- pin `<7.0` للحماية.

## Selective Use — أَين يُستَخدَم

| المجال | السبب |
|---------|--------|
| Path/name validation | File Safety contract |
| Retry policies (backoff + jitter) | Reliability primitive |
| Timeout calculations (deadline arithmetic) | Reliability primitive |
| Event payload validation | Pydantic models |
| Idempotency keys (hash + uniqueness) | Cross-Cutting §7.7 |
| Failure classification (16-value enum) | Reliability primitive |
| Date/time/correlation IDs (format + parsing) | Cross-Cutting + BL |
| JSONB structural validation | Database Blueprint |

## أَين لا يُستَخدَم

- ❌ Unit tests بَسيطَة (single behavior).
- ❌ Integration tests (pytest fixtures كافِيَة).
- ❌ Smoke tests.
- ❌ UI rendering tests.

## Config مقتَرَح

```toml
[tool.hypothesis]
deadline = 500  # ms
suppress_health_check = ["function_scoped_fixture"]
```

## ما هو ممنوع

- ❌ Hypothesis لكل test (يُبطئ التطوير).
- ❌ random `data.draw(...)` بدون typed strategies.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي (selective).

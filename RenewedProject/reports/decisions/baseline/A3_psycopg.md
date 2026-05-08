# A3 — psycopg

## القَرار

**psycopg 3.2.x – 3.3.x**

```toml
psycopg = {version = ">=3.2,<3.4", extras = ["binary"]}
```

| العنصر | القيمة |
|---------|--------|
| Pin | `psycopg[binary]>=3.2,<3.4` |
| Driver name (connection string) | `postgresql+psycopg://` |
| Async support | متاح via `psycopg.AsyncConnection` |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **psycopg 3.2** (June 2024) أضاف Python 3.13 support موَثوق.
- **psycopg 3.3** (Aug 2024) أضاف pgbouncer compatibility + connection pooling fixes.
- `[binary]` extras: تُثَبَّت ثُنائيات pre-compiled بدون حاجة لـ libpq dev headers.

## الميزات المطلوبة

- `psycopg.AsyncConnection` — لـ async في Communication (إن احتيج).
- `psycopg.sql.Identifier`, `psycopg.sql.SQL` — للـ safe SQL composition.
- COPY FROM streams — للـ bulk import operations.
- Prepared statements تلقائياً.
- SQLAlchemy 2.0 dialect compatibility: `postgresql+psycopg://`.

## ما هو ممنوع

- ❌ `psycopg2` (legacy) — `import psycopg2` في `src/` يَجِب أن يَفشَل CI.
- ❌ `psycopg2-binary` (legacy).
- ❌ `aiopg` (legacy async PG driver).
- ❌ `asyncpg` (different driver، blueprint يَلتَزِم بـ psycopg).

## CI Guard

```toml
# ruff custom rule
forbid `import psycopg2` في `src/`
forbid `import asyncpg` في `src/`
forbid `import aiopg` في `src/`
```

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

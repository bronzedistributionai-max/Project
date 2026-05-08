# J25 — psycopg_pool (Optional)

## القَرار

**لا تَضَع `psycopg_pool` في baseline ابتدائياً. SQLAlchemy 2.0 يُدير connection pooling داخلياً.**

| العنصر | القيمة |
|---------|--------|
| الحالة | Optional — حسب الحاجَة |
| Pin (إذا اعتُمِد لاحِقاً) | `psycopg-pool = ">=3.2,<4.0"` |
| Trigger للإِضافَة | Database performance يَكشِف الحاجَة |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **SQLAlchemy 2.0** يَستَخدِم `QueuePool` افتراضياً في `Engine` — connection pooling مدمج.
- `psycopg_pool` useful فقط للـ raw psycopg usage (دون SQLAlchemy).
- Database future لا يَستَخدِم raw psycopg في business code (كل DB access via Repository contracts).

## التَوصية النهائية

- ابدأ بـ **SQLAlchemy 2.0 default pool**.
- مراقبة pool size + latency في Phase 4 (Database).
- إذا performance يَكشِف الحاجَة لـ external pool → أَضِف `psycopg_pool` في `decisions/new_findings/`.

## Configuration الافتراضي لـ SQLAlchemy

```python
engine = create_engine(
    db_url,
    pool_size=5,              # default
    max_overflow=10,          # default
    pool_timeout=30,          # default
    pool_pre_ping=True,       # detect stale connections
    pool_recycle=1800,        # 30 min
)
```

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Optional — مُؤَجَّل (يُضاف بـ new_finding).

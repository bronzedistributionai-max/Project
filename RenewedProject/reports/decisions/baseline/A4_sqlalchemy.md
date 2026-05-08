# A4 — SQLAlchemy

## القَرار

**SQLAlchemy 2.0.36+ Core (NOT ORM)**

```toml
sqlalchemy = ">=2.0.36,<2.1"
```

API style: **Core only** — NO ORM، NO Session.

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **SQLAlchemy 2.0.36** (Q4 2024) أضاف Python 3.13 support موَثوق.
- النُسَخ الأَقدم من 2.0.31 قد لا تَعمَل على Python 3.13.
- `<2.1` لأن 2.1 في beta وقت اتِّخاذ القرار.

## الميزات المطلوبة

- `sqlalchemy.select()`, `insert()`, `update()`, `delete()` — typed Core constructs.
- explicit `Connection` lifecycle (NO implicit Session).
- `postgresql+psycopg://` dialect.
- `func.jsonb_extract_path_text`, `func.jsonb_path_query` — Database Blueprint §10 line 166.
- typed Result rows.
- `Engine.begin()` + `Engine.connect()` patterns.
- Listener events for `before_commit` / `after_commit` post-commit hooks.

## ما هو ممنوع

- ❌ `from sqlalchemy.orm import Session`
- ❌ `from sqlalchemy.orm import sessionmaker`
- ❌ `from sqlalchemy.orm import relationship`
- ❌ `from sqlalchemy.orm import backref`
- ❌ `from sqlalchemy.orm import mapper`
- ❌ `declarative_base()` style models.
- ❌ SQLAlchemy 1.4 legacy API.
- ❌ SQLAlchemy 2.1 beta.

## CI Guards

```toml
# ruff custom rules
forbid `from sqlalchemy.orm import Session`
forbid `from sqlalchemy.orm import sessionmaker`
forbid `relationship`, `backref`, `mapper`

# mypy plugin
[tool.mypy.plugins]
plugins = ["sqlalchemy.ext.mypy.plugin"]
```

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

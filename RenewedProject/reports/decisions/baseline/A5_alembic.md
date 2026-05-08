# A5 — Alembic

## القَرار

**Alembic 1.14+**

```toml
alembic = ">=1.14,<2.0"
```

| العنصر | القيمة |
|---------|--------|
| Migration version table | `alembic_version` (managed by Alembic) |
| Migration runner | `alembic upgrade head` (manual، NOT auto-startup) |
| Configuration | `alembic.ini` + `env.py` في `src/database/migrations/` |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **Alembic 1.14** (Q4 2024) كانت أَوَّل نُسخة بدَعم SQLAlchemy 2.0 + Python 3.13 موَثوق.
- `<2.0` يَحمي من Alembic 2.x major (لا يَوجد بَعد).
- pin مَرِن لِقَبول patch + minor updates.

## الميزات المطلوبة

- `alembic_version` table (single source of authority للـ schema version).
- Transactional DDL (PostgreSQL native — لا workaround).
- `alembic upgrade head` للترقية اليَدوية.
- `alembic upgrade --sql` للـ offline verification (Database Blueprint §10).
- `alembic revision --autogenerate` مع manual review (Database Blueprint §11).
- Pre-migration backup hook قبل أَيّ DDL.

## القَواعد

- Migrations تُشَغَّل **يَدوياً من operator**، ليس auto-startup (per Database Blueprint §13.6).
- كل revision مُغَلَّفَة في PG transaction (DDL transactional).
- failure → automatic rollback (PostgreSQL يَفعَل ذلك natively).
- pre-migration hook يَتَحَقَّق من backup قبل أَيّ DDL.

## Startup Behaviour

- التطبيق عند bootstrap يُطابِق DB's `alembic_version` مع expected head revision في binary.
- mismatch → fail-loud at boot (Lifecycle aborts).
- لا auto-run migrations.

## ما هو ممنوع

- ❌ raw SQL migration files بدون Alembic.
- ❌ custom migration runner.
- ❌ hybrid Alembic + manual migrations.
- ❌ auto-migration على startup.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

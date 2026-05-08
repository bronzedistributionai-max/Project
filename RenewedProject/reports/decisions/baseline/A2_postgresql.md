# A2 — PostgreSQL

## القَرار

**PostgreSQL 16.x**

| العنصر | القيمة |
|---------|--------|
| Major version | 16 |
| Pin | `postgresql_server_major: 16.x` (في README + CI Docker image) |
| Docker image مقترح | `postgres:16-alpine` |
| Production deployment | server-local disk فقط، **NOT** SMB share |

## المصدر

المستخدم — رسالة 2026-05-07.

## الميزات المطلوبة (مع التحقق من إصدار PG)

| الميزة | متوفرة في PG | المرجع |
|---------|----------------|---------|
| JSONB data type + `jsonb_typeof` | ≥ 9.4 ✅ | Database Blueprint §10 |
| `jsonb_path_query` | ≥ 12 ✅ | Database Blueprint line 166 |
| `jsonb_path_ops` (GIN operator class) | ≥ 9.4 ✅ | Database Architecture §7.4 |
| Generated columns STORED | ≥ 12 ✅ | Database Blueprint §10.7 line 876 |
| Declarative partitioning | ≥ 10 ✅ | Database Architecture §7.5 |
| Streaming replication + PITR | ≥ 9.x ✅ | Database Architecture §6.2 line 183 |
| `pg_basebackup` | ≥ 9.1 ✅ | Database Blueprint §13 |
| Advisory locks | ≥ 9.x ✅ | Database Blueprint §10.13 |
| Isolation levels (SERIALIZABLE، REPEATABLE READ) | ≥ 9.x ✅ | Database Architecture §8.1 |
| Extension `pg_trgm` | ≥ 9.6 ✅ | Database Architecture §9.2 |
| `MERGE` statement | ≥ 15 ✅ | Database Blueprint §6.4 |

## ما PG 16 لا يَدعَمه (يَجِب عَدَم الافتراض)

- ❌ `JSON_TABLE` — أُضيف في PostgreSQL 17 (Sep 2024).
- ❌ `MERGE ... RETURNING` — أُضيف في PG 17.

## ما هو ممنوع

- ❌ PG 15 (إلا لأَسباب hosting).
- ❌ PG 17 / 18 (bleeding-edge — حتى تُختَبَر الـ environment كاملة).
- ❌ تشغيل PG على SMB share (anti-pattern من الكود القَديم).

## Extensions المطلوبة (CREATE EXTENSION في bootstrap migration)

- `pg_trgm` — substring search على Arabic + English.
- `pgcrypto` — للـ UUID/cryptographic ops إن لَزِمَ.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

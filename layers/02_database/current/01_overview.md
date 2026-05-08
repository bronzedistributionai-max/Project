# 01 — Database Layer: نظرة عامة

> **الهدف من هذا التقرير**: صورة كلية للطبقة قبل الدخول في التفاصيل.
> **القارئ يخرج منه** فاهماً: ما الذي تحويه الطبقة، كيف تترتّب مكوّناتها، ما هو القلب وما هو المحيط، وأين تتعقّد.

---

## 1. ما هو "Database Layer" في هذا المشروع؟

كل ما يخص **التخزين الدائم** للقضايا، الإعدادات، الحالات، السجلات، والـ metadata. كل البيانات تعيش داخل ملف SQLite واحد:

> `%LOCALAPPDATA%\TrademarkMonitor\data\app.db` (مرفقاً بـ `.db-wal` و `.db-shm`)

في وضع server، هذا الملف يقع على **مشاركة شبكة (SMB/UNC)** بحيث يصل إليه كل العملاء عبر RPC للسيرفر — وليس عبر SMB المباشر (هذه نقطة جوهرية تتكرر).

---

## 2. الطبقة كنموذج معماري حالي

```
┌────────────────────────────────────────────────────────────────┐
│                  Engine — modules/database.py                  │
│   (3,760 سطر — connection mgmt + schema + migrations + WAL +    │
│    crash recovery + FTS + rebuilds + atomic DDL)                │
└──────────────────────────┬─────────────────────────────────────┘
                           │ get_connection / atomic_ddl_transaction / fts_retry
                           ▼
┌────────────────────────────────────────────────────────────────┐
│                Repositories — modules/*_db.py                   │
│  ┌───────────┐ ┌─────────────┐ ┌──────────┐ ┌──────────┐        │
│  │ cases_db  │ │ settings_db │ │ status_db│ │ history  │  …    │
│  │  (2,404)  │ │   (684)     │ │  (306)   │ │  (766)   │        │
│  └───────────┘ └─────────────┘ └──────────┘ └──────────┘        │
│  ┌──────────────┐ ┌────────────┐                                 │
│  │ column_meta  │ │ mapping_db │                                 │
│  │   (1,155)    │ │   (102)    │                                 │
│  └──────────────┘ └────────────┘                                 │
└──────────────────────────┬─────────────────────────────────────┘
                           │ (direct imports)
                           ▼
┌────────────────────────────────────────────────────────────────┐
│             Consumers (خارج الطبقة لكن يعتمدون عليها)             │
│   main.py | scheduler | notifier | case_service | logic |      │
│   import_writer | import_validator | server/rpc_app | UI       │
└────────────────────────────────────────────────────────────────┘

         ┌────────────────────────────────────────────┐
         │   utils/write_lock.py — Concurrency Primitive│
         │   (RLock + try_acquire + WriteLockTimeout)   │
         │   يلفّ كل كتابة في النظام (process-wide).   │
         └────────────────────────────────────────────┘
```

---

## 3. مكوّنات الطبقة بالتفصيل

### 3.1 المحرّك (`modules/database.py`)

ملف وحيد مغلَّف بـ 8 مسؤوليات داخلية:

| المسؤولية الفرعية | الدوال/الكلاسات الرئيسية | يُفصَّل في |
|-------------------|---------------------------|-------------|
| Connection lifecycle | `_ConnectionWrapper`, `get_connection`, `close_all`, `reopen` | 02 |
| Threading model | `_cleanup_dead_connections`, owner-thread tagging | 03 |
| Timeouts | `_resolve_connection_timeout` | 04 |
| Schema versioning | `CURRENT_SCHEMA_VERSION = 24`, `initialize` | 05 |
| Atomic DDL | `atomic_ddl_transaction` context manager | 06 |
| PRAGMAs / WAL | journal_mode=WAL, synchronous=NORMAL, foreign_keys=ON, wal_autocheckpoint=200 | 07 |
| Full-text search | `is_fts_available`, `is_fts_error`, `fts_retry`, `rebuild_fts_index` | 08 + 09 |
| Crash recovery | `check_recovery_needed`, `_validate_sqlite_db_readable`, `restore_from_backup`, `_do_restore_from_backup`, `_restore_in_progress` flag | 10 |

### 3.2 Repositories (`modules/*_db.py`)

| الملف | الكيان | الأسطر | يُفصَّل في |
|-------|--------|--------|-------------|
| `cases_db.py` | `cases` (القضايا) | 2,404 | 11 |
| `settings_db.py` | `app_settings` + colors | 684 | 12 |
| `status_db.py` | `status_meta` | 306 | 13 |
| `history_db.py` | `case_history` + `activity_log` | 766 | 14 |
| `column_meta_db.py` | الأعمدة الديناميكية لكل scope | 1,155 | 15 |
| `mapping_db.py` | mapping persistence | 102 | 16 |

كل ملف يستورد `from modules.database import get_connection, ...` ويبني عليه.

### 3.3 Concurrency primitive (`utils/write_lock.py`)

`write_lock` = `threading.RLock` على مستوى العملية، مغلَّف بـ:
- `acquire()` / `release()` (كـ context manager `with write_lock:`)
- `try_acquire(timeout)` (للحالات التي تريد محاولة لا انتظاراً غير محدود)
- `WriteLockTimeout` exception
- Lock ordering chain موثَّق: `write_lock → cases_db._cycle_lock → cases_db._cache_lock → history_db._failure_lock → app_state._lock → database._lock`

يُفصَّل في 17.

---

## 4. الفلسفة المعمارية الحالية (كما هي مكتوبة، لا كما يجب أن تكون)

### 4.1 Engine first
كل Repos تعتمد على `database.get_connection()`. لا Repo يفتح `sqlite3.connect` بنفسه. هذا اتساق مفيد.

### 4.2 Single shared connection per thread
`threading.local()` يُعطي كل thread اتصاله الخاص. الـ connection يبقى حياً طوال عمر الـ thread.
- **سبب**: يتحمّل عشرات استدعاءات `get_connection()` في الثانية بدون فتح connections جديدة.
- **ثمن**: dead threads تترك connections في `_all_connections` set؛ يُعالَجَ بـ `_cleanup_dead_connections` كل 60 ثانية.

### 4.3 Thread-safe at the SQLite level (`check_same_thread=False`)
معلَّق بفهم: الكتابة موَرَّقة على `write_lock` العام، والقراءة per-thread. لذا `check_same_thread=False` آمن في هذا السياق.

> **دليل**: `database.py:604-621` (DB-09 FIX comment).

### 4.4 Process-wide single writer (`write_lock`)
رغم وجود WAL الذي يدعم كاتباً مع قراء متعددين، النظام يَفرِض كاتباً واحداً على مستوى العملية لتجنّب race conditions على cache invalidation.

### 4.5 Forward-only schema migrations
`initialize()` يقرأ `PRAGMA user_version`، ويطبّق migrations تصاعدياً (`if version < N:` blocks) حتى يصل إلى `CURRENT_SCHEMA_VERSION = 24`. لا توجد migrations نزولية.

### 4.6 Recovery-before-init pattern
في تسلسل الإقلاع، `check_recovery_needed()` تُستدعى **قبل** `initialize()`. السبب: لو تركنا `initialize` يفتح ملف فارغ، `_create_all_tables` سينشئ جداول فارغة فوقه ويختم الـ recovery signal للأبد.

### 4.7 Atomic DDL via isolation_level=None
الـ migrations التي تُعيد بناء جدول (rename → create → copy → drop) تُلَفّ في `atomic_ddl_transaction` الذي يُحوّل `isolation_level` إلى `None` (autocommit حقيقي) ثم `BEGIN IMMEDIATE` يدوياً — لأن Python `sqlite3` بـ default isolation_level يُصدر COMMIT ضمنياً قبل DDL.

### 4.8 WAL aggressive auto-checkpoint
`PRAGMA wal_autocheckpoint=200` (بدلاً من default 1000) — يُقلّل الفقد المحتمل عند force-kill.

---

## 5. ملاحظات مبكّرة على الترابط مع باقي الطبقات

(تفاصيل في تقريري 18 و 19 و 20)

- **Configuration**: Engine يقرأ `db_wal_size_limit_bytes` و `db_wal_autocheckpoint_pages` من `utils/app_config.py` عند فتح كل اتصال — تبعية معكوسة إلى Configuration & Identity.
- **Settings**: Engine يستدعي `settings_db.get_int` لحلّ timeouts — تبعية إلى Repository من داخل Engine. (دائرة محتملة، تُحلّ بـ re-entrancy guard `F-001`).
- **Event Bus**: `close_all` يَنشُر `DB_HEALTH_DEGRADED` عبر `event_bus` عند فشل WAL checkpoint — تبعية إلى Cross-cutting (event_bus).
- **Helpers**: `from utils.helpers import DB_PATH, BACKUPS_DIR` — تبعية إلى Shared Foundation.
- **Logger / Sentry**: استخدام مكثَّف للـ `logger`.
- **UI**: `ui/redesign/main_window.py` يستورد `cases_db, history_db, file_manager` مباشرة — **كسر حدود واضح** يُفصَّل في 20.

---

## 6. حجم الطبقة بالأرقام

| الجانب | القيمة |
|--------|--------|
| Engine LOC | 3,760 |
| Repositories LOC | 5,417 (مجموع) |
| write_lock LOC | 384 |
| **إجمالي LOC للطبقة** | **9,561** |
| عدد الـ markers (F-NNN, R-N, MAIN-NN, ...) | عشرات (يُحصَى في 22) |
| Schema version الحالي | **24** |
| عدد جداول CREATE TABLE في Engine | (يُحصَى في 05) |

---

## 7. ما يجعل هذه الطبقة معقّدة (لمحة سريعة قبل التفصيل)

1. **Single file engine بحجم 3,760 سطر** يخلط 8 مسؤوليات.
2. **Concurrency model مزدوج**: per-thread connection + process-wide write lock.
3. **Recursive call chain**: `get_connection` → `_resolve_connection_timeout` → `settings_db.get_int` → `get_connection` → guard re-entry.
4. **WAL on SMB**: ملف WAL على شبكة Windows = أداء قاسي + احتمال corruption أعلى.
5. **Migrations linear**: 24 إصدار، كل إصدار `if version < N:` block — أي خطأ ترتيب يكسر fresh installs.
6. **Recovery as separate phase**: لا يندمج في `initialize`، بل يجب أن يُستدعى قبله.
7. **FTS optional**: SQLite قد يفتقر للـ trigram tokenizer → fallback إلى LIKE.
8. **Connection wrapper بـ `__getattr__` delegation**: dunder methods تحتاج delegation صريح (مذكور في الكود `database.py:60-73`).

كل نقطة من هذه ستُفصَّل في تقاريرها المخصصة.

---

## 8. ما لا يحويه هذا التقرير

- تفاصيل أي دالة (الموضع: التقارير 02-16).
- Bugs الفعلية (21، 22).
- نقاط القوة والضعف (23، 24).
- التصميم المستقبلي (مكانه `02_database/future/`).

---

## 9. ترتيب القراءة الموصى به للتعمّق

من هذا التقرير:
- إذا تريد فهم **Engine** → 02 → 03 → 04 → 06 → 07.
- إذا تريد فهم **Schema/Migrations** → 05 → 06 → 09.
- إذا تريد فهم **Recovery** → 10.
- إذا تريد فهم **Repositories** → 11 ... 16.
- إذا تريد فهم **Concurrency** → 17.
- إذا تريد فهم **Bugs والنقاط الحرجة** → 21 → 22 → 24.

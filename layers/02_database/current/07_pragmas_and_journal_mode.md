# 07 — PRAGMAs و Journal Mode

> **النطاق**: ما الـ PRAGMAs المُعَيَّنة عند فتح كل اتصال؟ ما الـ journal mode؟ ما الـ tradeoffs؟
> **الملف**: `modules/database.py`.

---

## 1. الـ PRAGMAs المُعَيَّنة في كل اتصال جديد (database.py:622-645)

```python
_raw = sqlite3.connect(_db_path, timeout=timeout, check_same_thread=False)
_raw.row_factory = sqlite3.Row
_raw.execute('PRAGMA journal_mode=WAL')
_raw.execute('PRAGMA synchronous=NORMAL')
_raw.execute('PRAGMA foreign_keys=ON')
# قَيِم من app_config أو defaults
_raw.execute(f'PRAGMA journal_size_limit={_wal_size_cap}')
_raw.execute(f'PRAGMA wal_autocheckpoint={_wal_autocp_pages}')
```

### 1.1 ملخص

| PRAGMA | القيمة | السبب |
|--------|-------|-------|
| `journal_mode` | `WAL` | concurrent reads + write |
| `synchronous` | `NORMAL` | balance بين أداء وأمان (مع WAL) |
| `foreign_keys` | `ON` | تَفعيل FK enforcement (افتراضياً OFF في SQLite!) |
| `journal_size_limit` | `67_108_864` (64MB) | حد أعلى لحجم WAL |
| `wal_autocheckpoint` | `200` pages (~800KB) | يَجبر checkpoint عند 200 صفحة |

---

## 2. `journal_mode = WAL` (Write-Ahead Logging)

### 2.1 الفرق عن default journal mode

| Mode | السلوك |
|------|--------|
| `DELETE` (default) | Rollback journal بجانب الـ DB. Reader يَنتظر writer. |
| `WAL` | Writes تُكتَب أولاً إلى `.db-wal`. Readers يَقرؤون من الـ DB الرئيسي مباشرة. |

### 2.2 الفوائد

- **Concurrent reads + 1 writer**: قارئ يُمكنه القراءة بالتوازي مع كاتب.
- **أداء أفضل** على writes.
- **Atomic commits** بدون lock الـ readers.

### 2.3 العيوب على هذا المشروع

- **WAL على SMB share = خطر**: SMB لا يَدعم memory-mapped files بنفس الكفاءة. الـ WAL يَنمو ويَتقلَّص ببطء.
- **3 ملفات بدلاً من 1**: `app.db` + `app.db-wal` + `app.db-shm`. عند الـ backup/restore، يَجب التعامل مع كلها.
- **Crash recovery حساس**: لو force-kill، WAL قد يَكون inconsistent → SQLite يَتجاوزه ويُعيد إلى آخر checkpoint → فقد كل الكتابات منذ آخر checkpoint.

### 2.4 لماذا 200 pages للـ autocheckpoint؟

التعليق في `database.py:639-644`:

> "Production-grade (2026-04-17): aggressive auto-checkpoint so the WAL never grows large enough to cause a crash-recovery rollback on next startup. Default SQLite threshold is 1000 pages (~4 MB); we lower it to 200 pages (~800 KB) so an unexpected process kill loses at most a few hundred pending writes instead of 4+ MB worth. Cheap on modern SSDs (checkpoints run in ~1 ms); the trade-off is worth the safety."

**Trade-off**:
- 200 pages → checkpoint كل ~800KB → فقد قليل عند crash.
- لكن: checkpoints أكثر تكراراً → أداء أبطأ على writes (خاصة على SMB).

---

## 3. `synchronous = NORMAL`

### 3.1 الخيارات

| القيمة | السلوك |
|-------|--------|
| `OFF` | لا يَنتظر OS sync. الأسرع، الأقل أماناً. |
| `NORMAL` | sync عند checkpoint فقط (مع WAL). |
| `FULL` (default for non-WAL) | sync بعد كل commit. |

### 3.2 لماذا NORMAL مع WAL؟

- WAL + FULL = double sync (WAL flush + DB sync) — مكلف.
- WAL + NORMAL = sync فقط عند checkpoint — أسرع بكثير.
- مع `wal_autocheckpoint=200`، الـ checkpoint يَحدُث كل 200 page = 800KB ≈ مرة كل ثانية في كتابة كثيفة.

**الـ trade-off**: لو السيرفر يَموت بين checkpoints (أقل من 200 صفحة)، الـ writes تُفقَد. لكن `wal_autocheckpoint=200` يَحدّ هذا.

---

## 4. `foreign_keys = ON`

### 4.1 لماذا صريح؟

SQLite **افتراضياً** يُلغي FK enforcement (لا يَسعى وراء FK references). كل اتصال يَحتاج `PRAGMA foreign_keys=ON` ليَفرضها.

### 4.2 الأثر

- INSERT في child مع FK غير صالح → `IntegrityError`.
- DELETE في parent مع `ON DELETE SET NULL` → الـ child يُحدَّث.
- DELETE في parent مع `ON DELETE RESTRICT` → DELETE يَفشل لو هناك child يَستخدمه.

### 4.3 المخاطرة (Issue 004)

`atomic_ddl_transaction(foreign_keys_off=True)` يُعَطِّل FK مؤقتاً. لو فشل استعادتها (`PRAGMA foreign_keys=ON` exception)، الاتصال يَبقى مع FK=OFF — يُعَلَّم `_tainted=True` ويُستَبدَل.

---

## 5. `journal_size_limit = 67_108_864` (64MB)

حد أعلى مطلوب SQLite بحفظ الـ WAL تحته. لو الـ WAL يَتجاوز هذا، SQLite يُحاول truncate أكثر اجتهاداً.

### 5.1 لماذا 64MB؟

64MB يَكفي لـ ~16,000 page (4KB لكل صفحة). كتابة كثيفة جداً (آلاف INSERTs في batch واحد) قد تَتجاوز هذا.

### 5.2 قابل للتعديل من `app_config.json`

```python
_wal_size_cap = int(_ac.get("db_wal_size_limit_bytes", 67_108_864))
```

operators على روابط SMB بطيئة يُمكنهم رفع هذا (لتقليل عدد الـ checkpoints).

---

## 6. `row_factory = sqlite3.Row`

ليس PRAGMA لكن إعداد connection. يَجعَل الـ rows accessible بـ:
- `row[0]` (index)
- `row['col_name']` (key) ← مهم للـ readability
- `row.keys()` (list of column names)

---

## 7. PRAGMAs أخرى مُستَخدَمة في الكود (ليست في كل اتصال)

### 7.1 `PRAGMA quick_check` (database.py:1621)
يُستَدعى في `initialize()` لفحص integrity سريعاً.
- أسرع من `PRAGMA integrity_check`.
- يَتجاوز فحص index consistency.
- نتيجة: `'ok'` أو رسالة خطأ.

### 7.2 `PRAGMA integrity_check` (database.py:1043)
في `_validate_sqlite_db_readable` — استخدام أعمق قبل/بعد `restore_from_backup`.

### 7.3 `PRAGMA user_version` (database.py:1646)
لقراءة + تحديث schema version.
- يُكتَب: `conn.execute(f'PRAGMA user_version = {N}')` (في الـ migration blocks).

### 7.4 `PRAGMA wal_checkpoint(TRUNCATE)` (database.py:748)
في `close_all` — يُجبر checkpoint كامل + truncate الـ WAL إلى الصفر.
- يَعود tuple: `(busy, pages_log, pages_ckpt)`.
- `busy != 0` → كان هناك reader آخر، الـ TRUNCATE فشل.

### 7.5 `PRAGMA legacy_alter_table = ON/OFF` (database.py:327, 341)
في `atomic_ddl_transaction(foreign_keys_off=True)`. يَمنع `ALTER TABLE RENAME` من تحديث FK references في child tables.

### 7.6 `PRAGMA optimize` (database.py:3697)
في `optimize_database()`. يَحلّل table statistics ويُحَدّثها لو مفيد. لا يَرفع.

### 7.7 `PRAGMA table_info(table_name)`
في عدة دوال للحصول على columns الفعلية لجدول. يُستَخدَم بكثرة في:
- migrations conditional (lines 2057, 2288, 2336, 3393)
- `_has_cases_column`, `rebuild_unique_index`

### 7.8 `PRAGMA foreign_keys = OFF` (database.py:325)
داخل `atomic_ddl_transaction(foreign_keys_off=True)` فقط، يُستَعاد إلى ON في `finally`.

---

## 8. Trade-offs الإجمالية للـ PRAGMA stack

### 8.1 الإيجابيات
- WAL + NORMAL = أداء جيد على writes.
- `wal_autocheckpoint=200` = خسارة صغيرة عند crash.
- `foreign_keys=ON` = data integrity.
- `journal_size_limit=64MB` = حد قابل للتنبؤ.
- كل القيم قابلة للتعديل من config (`db_wal_size_limit_bytes`, `db_wal_autocheckpoint_pages`).

### 8.2 السلبيات على SMB
- WAL على SMB = file lock contention أعلى.
- aggressive checkpoint = round-trips أكثر إلى الشبكة.
- 3 ملفات بدل 1 = SMB metadata operations مضاعفة.

### 8.3 سلبية كل اتصال جديد يقرأ config
كل استدعاء `get_connection()` ينشئ اتصال جديد (لو لا يوجد thread-local) يُحاول قراءة `db_wal_size_limit_bytes` و `db_wal_autocheckpoint_pages` من `app_config`. هذا اعتماد عكسي + تكلفة I/O صغيرة.

---

## 9. الـ PRAGMAs غير المُستَخدَمة (ولكن قد تَستحق النظر)

> **هذا التقرير لا يُوصي بتغييرات** — لكن لاحظ غياب:

- `PRAGMA cache_size` — حجم الـ cache في memory (default 2000 pages = 8MB).
- `PRAGMA temp_store = MEMORY` — temp tables/indexes في RAM بدل القرص.
- `PRAGMA mmap_size` — memory-mapped I/O (لا يعمل جيداً على SMB).
- `PRAGMA case_sensitive_like` — حالياً LIKE case-insensitive (default).
- `PRAGMA secure_delete` — افتراضياً OFF؛ rows محذوفة قابلة للقراءة من الـ raw file.

---

## 10. خلاصة

- 5 PRAGMAs أساسية في كل اتصال: WAL، NORMAL، FK ON، size_limit 64MB، autocheckpoint 200.
- الـ stack مصمَّم لـ "production hardening" (2026-04-17) — أمان أعلى مع penalty أداء صغير.
- WAL على SMB = نقطة ضغط معروفة.
- `wal_autocheckpoint=200` = trade-off واعٍ بين أداء وأمان.
- بعض PRAGMAs قابلة للتعديل من `app_config.json`.
- اعتماد عكسي بسيط: Engine يقرأ من Config عند كل اتصال جديد.

# 21 — Known Issues — Active (لم تُحلّ بعد)

> **النطاق**: مشاكل معروفة ومُوثَّقة في الكود لكنها **حالياً موجودة**.
> **المصدر**: `KNOWN LIMITATION`، `TRIPWIRE`، `TODO`، `FIXME` markers في الكود.

---

## 1. KNOWN LIMITATIONs المُكتَشَفة

### 1.1 `settings_db.py:656` — Cache + Generation Limitation

```python
# --- KNOWN LIMITATION / TRIPWIRE ---------------------------------
# TRIPWIRE: ...
```

(يَحتاج قراءة لاحقة للسياق الكامل — السياق العام: cache invalidation race في حالات نادرة).

### 1.2 `scheduler.py:689` — F-014 Limitation

```python
# ─ KNOWN LIMITATION (F-014, 2026-04-22) ─
# TRIPWIRE FOR FUTURE WORK: if support reports noise from ...
```

scheduler.py لديها F-014 limitation موثق. (يَحتاج قراءة).

### 1.3 `api_client.py:1221, 1489` — KNOWN LIMITATIONs

api_client له 2 known limitations لكنه ليس في الـ Database layer مباشرة (هو في Communication layer).

---

## 2. مشاكل حالية مُسْتَنبَطة من التحليل المعماري

### 2.1 SQLite + WAL على SMB = أداء ضعيف + خطر corruption

**الأدلة**:
- WAL يَنمو ويَتقلَّص ببطء على SMB.
- file lock contention أعلى.
- `wal_autocheckpoint=200` aggressive لكنه مكلف على SMB (round-trips أكثر).
- F-005 fix كاملاً يَحاول معالجة WAL corruption بعد crashes.

**الحالة**: مَخفَّفة لكن ليست محلولة. الـ recovery dialog هو فقط mitigation.

---

### 2.2 Single global write_lock = bottleneck

**الأدلة**:
- كل write على DB يَمر بـ write_lock الـ global.
- لا concurrent writes حتى على tables مختلفة.
- `_quit_app` ينتظر write_lock حتى 30 ثانية.

**الحالة**: مقصود (foundation للـ one-process architecture)، لكنه **يَحدّ** الـ throughput.

---

### 2.3 Dynamic columns + ALTER TABLE = monolithic schema

**الأدلة**:
- `column_meta_db.add_column` يَفعَل `ALTER TABLE cases ADD COLUMN`.
- الأعمدة الديناميكية لا تَزيد `CURRENT_SCHEMA_VERSION`.
- Unique index، FTS triggers يَحتاجون rebuild.

**الحالة**: يَعمل، لكن ALTER TABLE على table كبير = lock ثقيل.

---

### 2.4 `_RemoteModule` proxy = هش

**الأدلة**:
- `api_client._RemoteModule` يَحلّ محل sys.modules.
- proxy watchdog `main.py:_verify_client_proxies_still_installed` كل 30 ثانية.
- لو proxy "vanishes" (نادر لكن ممكن) → fatal dialog.
- `from modules import cases_db` في كود سابق على install → يَحمل reference إلى real module.

**الحالة**: يَعمل، يَحتاج early install (قبل أي data import). الـ install مَعقَّد بسبب timing constraints.

---

### 2.5 Logic.py يَستورد cases_db (Domain ← Repository)

**الأدلة**: `modules/logic.py:42`.

**الحالة**: كسر حدود متَجَذَّر. يَمنع testing logic بمعزل عن DB.

---

### 2.6 UI تَصِل إلى Repos مباشرة (UI ← Repository، يَتجاوز Services)

**الأدلة**: 7+ ملفات UI تَستورد cases_db، history_db، column_meta_db.

**الحالة**: كسر حدود متَجَذَّر. يَجعَل client mode يَعتمد على monkey-patch.

---

### 2.7 import_writer يَتجاوز cases_db.insert_case (duplication)

**الأدلة**: `modules/import_writer.py:56` يَستورد primitives من database مباشرة، يَفعَل INSERT بدون cases_db.insert_case.

**الحالة**: متَعَمَّد للأداء، لكنه يُنشئ duplication. تَغييرات في validation logic قد تَفوت import.

---

### 2.8 Tests pin الـ ordering في restore_from_backup

**الأدلة**: `database.py:1366-1374` — 5 tests تَحفظ الـ ordering.

**الحالة**: متَعَمَّد، لكنه يَجعَل refactor `_do_restore_from_backup` صعباً.

---

### 2.9 الـ 3 acquisition paths لـ write_lock = footgun

**الأدلة**: `utils/write_lock.py:266-284` — `acquire`, `try_acquire`, `write_lock.acquire(timeout=)` لها semantics مختلفة.

**الحالة**: 4 callers موجودون يَستخدمون الـ legacy path. F-11 documentation حاول تَخفيف، لكن الـ inconsistency يَبقى.

---

### 2.10 Tests يَستخدم `:memory:` — لا تَكشف SMB issues

**الأدلة**: معظم tests في `tests/` تَستخدم `:memory:` أو `tmp_path`. لا integration tests على SMB.

**الحالة**: gap في الـ test coverage. Production يَتعرَّض لـ scenarios لا يَشهدها أي test.

---

### 2.11 Sentry post-init state غير مَفحوص

**الأدلة**: `main.py:_log_sentry_init_outcome` في log warning عن "failed→initialized transition".

**الحالة**: tripwire في الكود — لو يَتكرَّر، يَلزم SDK-state verification إضافي.

---

### 2.12 `_warned_invalid_deadline` ليس مُلَوَّن بـ scope

**الأدلة**: `cases_db.py:31`.

**الحالة**: لو case_id ينتمي إلى trademarks scope ثم نفس case_id موجود في law scope (مستحيل بسبب الـ ID شامل، لكن نظرياً)، الـ warning قد يُمَرَّر بشكل خاطئ.

---

### 2.13 history_db.cleanup_old_records قد يَفشل صامتاً

**الأدلة**: `history_db.py` — F-07 follow-up tracks consecutive skips.

**الحالة**: مَخفَّف بـ tracking + alert بعد 3 skips، لكن الـ root cause (writer hung طويلاً) لم يُحَلّ.

---

### 2.14 `optimize_database` لا يَفعَل VACUUM

**الأدلة**: `database.py:3683-3700` — comment يَذكر VACUUM لكن الـ implementation تَفعَل `PRAGMA optimize` فقط.

**الحالة**: DB قد يَنمو بسبب deletions غير مُسْتَرجَع. VACUUM غير مُجَدوَل.

---

### 2.15 الـ tracker للـ lock ordering opt-in

**الأدلة**: `utils/write_lock.py:69` — `_DEBUG_LOCKS` from env var.

**الحالة**: في production عاد ordering bugs قد لا تُكتَشَف. يَعتمد على tests CI لإكتشاف الـ bugs.

---

## 3. tripwires المُوثَّقة (مُتَوَقَّع تَفعيلها لاحقاً)

### 3.1 إذا تَكرَّرت Sentry "failed→initialized transitions" → أضف SDK-state verification.

### 3.2 إذا "support reports noise from F-014" → فحص أعمق لـ scheduler timing.

### 3.3 إذا "imports surface user-visible 'wrong date format'" → improve date detection.

### 3.4 إذا "support reports user-visible 'wrong column'" → improve column mapping.

---

## 4. الخلاصة

- 4 KNOWN LIMITATIONs موثَّقة في الـ Database/Concurrency layer.
- 11+ مشاكل مُسْتَنبَطة من التحليل (لم تُوصَف صراحة كـ KNOWN LIMITATION).
- 4 tripwires مُوثَّقة كَ "if X happens، do Y".
- معظم الـ issues مَخفَّفة (mitigations + alerts) لكن root causes تَبقى.
- gaps واضحة في الـ test coverage (لا SMB integration tests).
- بعض كسور الحدود (logic ← cases_db، UI ← Repos) متَجَذَّرة بعمق.

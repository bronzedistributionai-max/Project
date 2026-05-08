# 24 — Weaknesses (نقاط الضعف في الطبقة الحالية)

> **النطاق**: ما الذي **لا يَعمل بشكل جيد** أو يَحتاج إعادة نظر.
> **المنهج**: تَلخيص ما رأيناه في التقارير 01-22.
> **التحفظ**: لا اقتراحات تَنفيذية هنا — هذا توصيف فقط (`current/`).

---

## 1. SQLite + WAL على SMB Share

### 1.1 المشكلة
- WAL على شبكة Windows = أداء قاسي.
- file lock contention عالي.
- 3 ملفات بدلاً من 1 (`.db` + `.db-wal` + `.db-shm`).
- crash recovery حساس — `_count_backup_cases`، `restore_from_backup` كلها mitigation لـ WAL corruption.

### 1.2 الـ symptoms
- import كبير بطيء (يَستحوذ على lock).
- Stop-Process -Force يُلَوّث WAL.
- TRUNCATE قد يَفشل لو reader آخر (AV scanner).

### 1.3 الـ effort المُسْتَثْمَر
- F-005 fix (~400 سطر state machine).
- DB-13 (WAL checkpoint verification).
- DB-09 (`check_same_thread=False`).
- `wal_autocheckpoint=200` (aggressive).
- `check_recovery_needed` (recovery dialog).
- 5 tests لـ F-005.

كل هذا = **mitigation**، ليس حل.

---

## 2. Single global write_lock = bottleneck

### 2.1 المشكلة
كل write يَمر بـ lock واحد. لا concurrent writes حتى على tables غير مُتعارضة.

### 2.2 الـ symptoms
- import كبير (~10 ثوانٍ) يُجَمّد UI لو UI يَكتب.
- scheduler.cleanup يَنتظر write_lock حتى 120 ثانية، يَفشل بصمت لو writer hung.
- shutdown drain ينتظر حتى 30 ثانية.

### 2.3 الـ root cause
SQLite single-writer model + الـ choice "one-process architecture" = كاتب واحد global.

### 2.4 الـ trade-off
correctness (no race conditions) مقابل throughput.

---

## 3. Engine Monolithic (3,760 سطر)

### 3.1 المشكلة
`database.py` يَخلط 8 مسؤوليات:
- Connection lifecycle.
- Threading model.
- Timeouts.
- Schema versioning.
- Migrations (1,500+ سطر).
- Atomic DDL.
- FTS management.
- Crash recovery.

### 3.2 الأثر
- صعوبة قراءة + معرفة من أين تبدأ.
- شفرة F-NNN تُضاف لكن البنية لا تُعاد هيكلتها.
- اختبارات صعبة على دوال private.

### 3.3 mitigations جزئية
- markers F-NNN لتتبع.
- separation logical عبر sections في الكود (comments).

---

## 4. cases_db = "fat repository" (2,404 سطر)

### 4.1 المشكلة
يَخلط:
- CRUD primitives.
- Validation (يَجب يَكون في Domain).
- Computed fields (`days_remaining`، `deadline_status`).
- OCC (version tracking).
- FTS retry orchestration.
- Caching shims.

### 4.2 الأثر
- Domain logic يَعتمد على cases_db (logic.py imports cases_db) → كسر حدود.
- testing cases_db isolated صعب.
- replacement cases_db في future = إعادة كتابة كل الـ business rules.

---

## 5. UI → Repos مباشرة (يَتجاوز Services)

### 5.1 المشكلة
7+ ملفات UI تَستورد Repos مباشرة:
- `main_window.py:42` ← cases_db، history_db، file_manager، column_meta_db.
- `import_window.py` ← cases_db، column_meta_db، mapping_db.
- إلخ.

### 5.2 الأثر
- استبدال UI = إعادة كتابة كل DB calls.
- `client mode` يَعمل بـ monkey-patch (`_RemoteModule` يَحلّ محل sys.modules).
- `_install_rpc_proxies_if_client` يَجب أن يُنفَّذ قبل أي data import — timing constraint هش.

### 5.3 الـ root cause
لا Application Services layer واضحة بين UI و Repos.

---

## 6. `_RemoteModule` proxy = هش

### 6.1 المشكلة
- يَحلّ محل sys.modules ديناميكياً.
- `from modules import cases_db` قبل proxy install = real module reference.
- proxy watchdog كل 30 ثانية يَفحص.
- لو يَنزل، fatal dialog "Critical — Client Connection Lost".

### 6.2 الأثر
- timing constraint (proxy install قبل first import of modules).
- تَعقيدات في main.py حول proxy installation.
- testing معقَّد — pytest يَفعَل short-circuit للـ proxy install.

---

## 7. Domain ← Repository (logic.py)

### 7.1 المشكلة
`modules/logic.py:42` ← `from modules import cases_db, settings_db`.

### 7.2 الأثر
- Domain logic لا يُمكن اختباره بمعزل.
- changes في schema تَكسر logic.
- threshold caching shared بين logic و cases_db يَزيد الـ coupling.

---

## 8. ALTER TABLE من Repository (column_meta_db)

### 8.1 المشكلة
`column_meta_db.add_column` يَفعَل `ALTER TABLE cases ADD COLUMN`.

### 8.2 الأثر
- `CURRENT_SCHEMA_VERSION` لا يَزيد.
- migrations الـ formal لا تَعرف عن الأعمدة الديناميكية.
- ALTER TABLE على table كبير = lock ثقيل.
- rebuild_dynamic_indexes يَجب أن يُحَفَّز.

---

## 9. Engine ← Repository (settings_db)

### 9.1 المشكلة
`database._resolve_connection_timeout` يَستدعي `settings_db.get_int`. اعتماد عكسي بين Engine و Repository.

### 9.2 الـ mitigation
- lazy import.
- `_local.resolving_timeout` re-entrancy guard (F-001).

### 9.3 الأثر
الـ guard يَحلّ الـ recursion، لكنه يَخفي اعتماد دائري.

---

## 10. import_writer يَتجاوز cases_db

### 10.1 المشكلة
`modules/import_writer.py:56` ← يَستورد database primitives مباشرة، يَفعَل INSERT بدون cases_db.insert_case.

### 10.2 الأثر
- duplicates validation logic.
- لو cases_db.insert_case تَتغيَّر (مثلاً، تُضيف audit step)، import_writer قد لا يُحَدَّث.

### 10.3 السبب
الأداء — cases_db.insert_case overhead في import كبير.

---

## 11. الـ 3 acquisition paths لـ write_lock = footgun

### 11.1 المشكلة
- `acquire(timeout)` raises.
- `try_acquire(timeout)` returns bool.
- `write_lock.acquire(timeout=)` returns bool (legacy).

### 11.2 الأثر
- callers جدد قد يَستخدمون الـ legacy path → silent False bug.
- F-11 documentation حاول تَخفيف، لكن الـ inconsistency يَبقى.

### 11.3 الـ mitigation
- CI gate suggested (grep) — غير مَفروض حالياً.
- 4 callers يَستخدمون الـ legacy path تاريخياً.

---

## 12. lock chain يَمتد عبر طبقات

```
write_lock (utils)
  → cases_db._cycle_lock (modules)
  → cases_db._cache_lock (modules)
  → history_db._failure_lock (modules)
  → app_state._lock (utils)
  → database._lock (modules)
```

### 12.1 المشكلة
الـ ordering يَفترض اتفاق ضمني عبر طبقات. لو developer جديد لم يَقرأ contract، احتمال inversion.

### 12.2 الـ mitigation
- debug-mode tracker.
- pytest يَفعَل لكل run.
- production لا يَفعَله.

---

## 13. SMB upload staging تعقيد كبير (2,095 سطر في `utils/upload_staging.py`)

### 13.1 المشكلة
file uploads عبر SMB staging dance:
- mkdir → marker file → rename.
- يَتعامل مع SMB cold-handshake، AV scans، file locks.

### 13.2 الأثر
- 2,095 سطر للـ upload فقط.
- atomic ولكنه slow.
- failure modes كثيرة.

(هذه ليست في Database layer مباشرة، لكنها مرتبطة بسلاسلة WAL على SMB).

---

## 14. لا integration tests على SMB

### 14.1 المشكلة
معظم tests تَستخدم `:memory:` أو `tmp_path`. لا SMB integration tests.

### 14.2 الأثر
- production يَواجه scenarios لا يَختبرها أي test.
- changes في DB code قد لا تَكشف عن regressions في SMB.

---

## 15. Optimization غير شامل (`optimize_database`)

### 15.1 المشكلة
- يَفعَل `PRAGMA optimize` فقط.
- لا VACUUM (رغم أن comment يَذكره).
- DB يَنمو من deletions monotonic.

### 15.2 الأثر
- DB file ينمو مع الزمن.
- لا automated reclaim للـ space.

---

## 16. Forward-only migrations = no rollback

### 16.1 المشكلة
لا downgrade migrations. لو user يَرغَب بـ downgrade (مثلاً، الإصدار الجديد فيه bug)، يَجب يَستعيد من backup.

### 16.2 الأثر
- pre-migration backup هو الـ "downgrade strategy".
- لو backup تَلِف أيضاً، user عَلِق.

---

## 17. لا metrics + tracing

### 17.1 المشكلة
- logging موجود لكن غير structured.
- لا metrics على write_lock contention، RPC latency، queue depth.
- لا distributed tracing.

### 17.2 الأثر
- support يَعتمد على logs فقط للـ diagnostics.
- production performance issues صعبة الكشف.

---

## 18. Sentry initialization تعقيد

### 18.1 المشكلة
- 5+ outcomes موثَّقة (`already-enabled`، `deferred:no-config-yet`، `failed:...`، إلخ).
- post-init state غير مَفحوص.
- "failed→initialized transition" tripwire موثَّق لكن غير مُفَعَّل.

---

## 19. Tests بطيئة

### 19.1 المشكلة
- بعض tests تَنشئ DB حقيقي + write data + verify.
- لا parallel test execution (write_lock global).

---

## 20. Database layer = ~9,500 سطر

### 20.1 المشكلة
- إجمالي LOC هائل.
- صعوبة fresh contributors.
- مَخفَّفة بـ documentation كثيف.

---

## 21. Coupling Cross-Layer

### 21.1 المشكلة
- Engine يَعرف عن Configuration (app_config.get).
- Engine يَعرف عن Settings (get_int).
- Engine يَعرف عن event_bus.
- Repos تَعرف عن write_lock + event_bus + ContextVars.
- UI يَعرف عن Repos.
- Domain يَعرف عن Repos.

كل طبقة تَعرف عن طبقة أخرى. مفهوم "Lego" غائب.

---

## 22. Dynamic Schema = Edge cases

### 22.1 المشكلة
- column_meta-driven schema يَجعَل كل query يَحتاج essential mapping lookup.
- `_get_essential_mapping_safe` يَحتوي fallback إلى defaults.
- لو column_meta تَلِف، الـ system يَعمل بـ defaults — لكن behavior قد يَكون غير متوقع.

---

## 23. خلاصة نقاط الضعف

| الفئة | الأمثلة |
|-------|---------|
| Architecture | UI ← Repos، logic ← Repos، Engine ← Repos |
| Storage | SQLite + WAL على SMB، single-writer bottleneck |
| Code structure | database.py 3,760 سطر، cases_db.py 2,404 سطر |
| API design | 3 acquisition paths لـ write_lock، _RemoteModule هش |
| Migrations | forward-only، dynamic ALTER TABLE خارج migrations |
| Cross-cutting | lock chain يَمتد عبر طبقات، Engine يَعرف عن Config + event_bus |
| Observability | لا metrics/tracing، Sentry init معقَّد |
| Testing | لا SMB integration tests، slow due to write_lock global |
| Performance | bottleneck على write_lock، WAL على شبكة |
| Code duplication | import_writer يَتجاوز cases_db |

> **الفلسفة العامة**: قوة هائلة في hardening، لكن مشاكل هيكلية متَجَذِّرة من اختيارات قديمة (SQLite + SMB، single process، schema-as-data).

# 14 — Repository: history_db.py

> **النطاق**: تَسجيل وقراءة الـ audit log لكل تعديل على القضايا.
> **الملف**: `modules/history_db.py` — 766 سطر.
> **الـ tables**: `history_log` (audit) + `notification_log` (إشعارات).

---

## 1. ما يَفعَل

كل عملية INSERT/UPDATE/DELETE/IMPORT على cases تُسجَّل:
- من فعَل (changed_by).
- من أين (ip_address — F-R4-8).
- ماذا تَغيَّر (field_name، old_value، new_value).
- متى (changed_at).
- نوع العملية (change_type).

أيضاً يَتعقَّب الإشعارات المُرسَلة في `notification_log`.

---

## 2. الـ APIs الرئيسية

### 2.1 Write
```python
log(case_id, field_name, old_value, new_value, change_type, *,
    changed_by=None, ip_address=None, conn=None, in_transaction=False) -> None
log_batch_delete(...)
log_notification(case_id, action) -> None  # إلى notification_log
```

### 2.2 Read
```python
get_by_case(case_id) -> list[dict]
get_today() -> list[dict]
get_notified_today() -> list[dict]
get_all(order_by='changed_at', limit=500) -> list[dict]
```

### 2.3 Maintenance
```python
cleanup_old_records() -> None  # purge based on history_retention_days setting
```

---

## 3. ContextVars للـ User Identity (A.2 / R7-1)

```python
from contextvars import ContextVar
current_user: ContextVar[str] = ContextVar('current_user', default='User')
current_ip: ContextVar[str | None] = ContextVar('current_ip', default=None)
```

### 3.1 السبب

في server mode، RPC requests تَأتي من clients مختلفة. الـ FastAPI middleware يَقرأ:
- `X-Caller-User` header → يضع في `current_user`.
- `request.client.host` → يضع في `current_ip`.

ثم يَستدعي الـ data-layer functions. الـ `log()` يَقرأ هذين عند الكتابة.

### 3.2 ContextVar vs Global
ContextVar يَعزِل القيمة per request (لا تَتَسرَّب بين requests). آمن في async/threaded contexts.

### 3.3 R4-8: IP for trust model
الـ ip_address يُحفَظ في `history_log.ip_address`. NULL لـ server-mode local edits.

---

## 4. `log()` (line 66) — الدالة الرئيسية

### 4.1 لا يَرفع exception

التعليق `history_db.py:78-79`:
> "Does not raise an exception on failure — logs the error in logger only. This is intentional: an audit log failure must not prevent saving a case or importing."

> **الفلسفة**: audit log يَكَمل العملية الأصلية. لو فشل audit، الكتابة الأصلية تَستمر، نَعتني بالـ audit failure منفصلاً.

### 4.2 DB-03 FIX — Transactional mode

التعليق `history_db.py:97-100`:
> "DB-03 FIX (2026-04-17): added transactional mode. Previously every `log()` call acquired write_lock + a dedicated connection and commit()ed separately, so the audit row was a *sibling* commit rather than an atomic companion. Under concurrent writes ..."

السلوك الجديد:
- لو `conn` و `in_transaction=True`:
  - الـ INSERT يُضاف إلى transaction الـ caller.
  - الـ caller يَتحكَّم في commit/rollback.
  - الـ audit row + business row atomic.
- لو `conn=None`:
  - يَفتح اتصال جديد + write_lock + commit مستقل.
  - السلوك القديم (sibling commit).

---

## 5. Failure Tracking + Alerts

### 5.1 `_consecutive_failures: int = 0` (line 40)

كل فشل في `log()` يَزيد العداد. عند `_FAILURE_ALERT_THRESHOLD = 3` متتاليين:
- يُنشَر `Events.AUDIT_LOG_FAILURE` على event_bus.
- UI يَعرَض dialog: "audit logging is broken".

### 5.2 `_alert_shown: bool = False`

once-per-session — يَمنع spam alerts متكرر.

### 5.3 `_failure_lock` (line 39)

`threading.Lock` لـ thread-safety على العداد.

### 5.4 موقع `_failure_lock` في الـ chain

```
write_lock → cases_db._cycle_lock → cases_db._cache_lock 
          → history_db._failure_lock 
          → app_state._lock 
          → database._lock
```

`history_db._failure_lock` بعد الـ caches، قبل الـ app_state.

---

## 6. Cleanup (F-07 follow-up)

```python
_consecutive_cleanup_skips: int = 0
_CLEANUP_SKIP_ALERT_THRESHOLD: int = 3
```

`cleanup_old_records()` يَستخدم `try_acquire(timeout=120)` لـ write_lock. لو timeout (writer hung طويلاً):
- يَزيد `_consecutive_cleanup_skips`.
- بعد 3 skips متتاليين → ERROR + `DB_HEALTH_DEGRADED` event.
- يَكشف "soft leak" (history table never cleaned).

عند الـ cleanup الناجح، الـ counter reset.

### 6.1 الـ retention policy

من `settings_db.get_int('history_retention_days', default=365)`. الـ records الأقدم من ذلك تُحذَف.

---

## 7. SQL Injection Defense

```python
VALID_ORDER_FIELDS = {
    'changed_at': 'changed_at',
    'case_id': 'case_id',
    'id': 'id',
    'changed_by': 'changed_by',
    'field_name': 'field_name',
    'change_type': 'change_type'
}
```

`get_all(order_by='changed_at', ...)` — الـ `order_by` يُوَلَد بـ string interpolation (SQL `ORDER BY`)، لذا يَجب يَكون whitelisted. الـ dict يَفعَل ذلك.

---

## 8. ChangeType enum

من `utils/setting_keys.py`:
```python
class ChangeType:
    INSERT = 'INSERT'
    UPDATE = 'UPDATE'
    DELETE = 'DELETE'
    IMPORT = 'IMPORT'
    UNDELETE = 'UNDELETE'
    BATCH_DELETE = 'BATCH_DELETE'
    # ...
```

---

## 9. Notification log (separate table)

```sql
CREATE TABLE notification_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
    sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    action TEXT
)
```

`log_notification(case_id, action)` يُسجِّل كل إشعار مُرسَل.

`get_notified_today()` يُعطي الإشعارات المُرسَلة اليوم — للـ UI لعرضها.

---

## 10. ملاحظات على التصميم

### 10.1 Audit-as-a-companion
الـ audit row (مع DB-03 FIX) يَكون atomic مع الـ business row. failure semantics واضحة.

### 10.2 ContextVars = nice integration مع FastAPI
يَتجنّب passing `user/ip` كـ argument إلى كل دالة. مرن.

### 10.3 Failure tolerance
لا يَرفع → ضمان أن audit بطيء أو مكسور لا يَوقف الـ business operations.

### 10.4 Cleanup مع timeout = جيد
بدلاً من block على write_lock إلى الأبد، 120s timeout.

### 10.5 Tracking للـ skips = مهم
بدون cleanup tracking، history table قد ينمو إلى الأبد بصمت.

---

## 11. الخلاصة

- 766 سطر.
- 2 tables: history_log + notification_log.
- ContextVars لـ per-request identity (A.2, R7-1).
- DB-03 FIX: transactional mode للـ atomicity مع business row.
- لا يَرفع — failure tolerance.
- Failure alerting بعد 3 consecutive failures.
- Cleanup tracking مع F-07 follow-up.
- `_failure_lock` في الـ canonical lock chain.
- SQL injection defense عبر `VALID_ORDER_FIELDS` whitelist.

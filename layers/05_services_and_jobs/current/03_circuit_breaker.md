# 03 — Circuit Breaker (`circuit_breaker.py`)

> **ملاحظة الملكية**: `utils/circuit_breaker.py` (257 سطر) = **Reliability primitive (cross-cutting)**. مَلكيته الأساسية ليست Services & Jobs. حُلِّل هنا لأن scheduler يَستهلكه كـ primary use-case. القرار النهائي للـ ownership يُحسَم في `future/`.

## 1. الغرض

state machine يَحمي scheduler check_cycle من thundering-herd retries على repeated failures.

## 2. الفكرة الأساسية

3-state machine:
```
CLOSED ── 5 failures ──► OPEN ── 300s elapsed ──► HALF_OPEN ── success ──► CLOSED
                          ▲                                                    
                          └────────── failure ─────────────────────────────────
```

## 3. السلوكيات الفعلية

### 3.1 Public surface
```python
breaker = CircuitBreaker(
    max_failures=5,
    reset_after_seconds=300,
    on_open=callback,
    on_half_open=callback,
)

breaker.record_failure()
breaker.record_success()
breaker.reset()  # F-31b: distinct from record_success
breaker.try_reset() → bool
breaker.snapshot_and_try_reset() → tuple[bool, bool]  # H-3
breaker.is_open  # property
```

### 3.2 CB-01 invariant
**Required**: `count >= max ⇔ opened_at is not None`.
- Re-asserted على every state mutation (lines 87-95، 182-187، 238-240).
- Inside `_assert_invariant_locked` — DO NOT remove or move outside lock.

### 3.3 Dual-clock (Batch 07 / Snake.md 6.18)

```python
self._opened_at_monotonic = time.monotonic()
self._opened_at_wall = time.time()
```

VM suspend → `time.monotonic()` may freeze. wall-clock advances. checked together لـ resilience.

### 3.4 NTP backward step (analysis/004)

```python
elapsed = max(0.0, time.time() - opened_at_wall)
```

clamps to zero. backward step treated as "no decay".

### 3.5 H-3 atomic snapshot_and_try_reset (lines 217-247)

```python
def snapshot_and_try_reset():
    with self._lock:
        was_open = self._is_open_unlocked()
        if was_open and self._has_elapsed_unlocked():
            self._transition_to_half_open_unlocked()
        is_open_after = self._is_open_unlocked()
    return (was_open, is_open_after)
```

Pre-fix: separate `was_open` check + `try_reset` calls had TOCTOU window. concurrent record_failure could desync.

### 3.6 Callbacks fired outside lock
لـ منع deadlock لو callback يَستهلك locks أخرى (e.g., publish event).

### 3.7 F-31b distinct reset()
- `reset()` = hard state clear (lifecycle event، init).
- `record_success()` = operational recovery (cycle succeeded).

## 4. القواعد والضمانات

### 4.1 CB-01 invariant
**الضمان**: state always consistent.
**لو ضاع**: stuck OPEN forever.

### 4.2 Dual-clock resilience
**الضمان**: VM suspend لا يُجَمِّد breaker.
**لو ضاع**: 5-min cooldown becomes infinite.

### 4.3 NTP backward step clamp
**الضمان**: clock skew لا يُسَبِّب negative elapsed.

### 4.4 Callbacks outside lock
**الضمان**: لا deadlock مع callback subsystems.

### 4.5 H-3 atomic snapshot
**الضمان**: TOCTOU window مَحظور.

## 5. الـ Edge cases المُعالَجة

- VM suspend → dual-clock detects.
- NTP backward step → clamp.
- Concurrent record_failure during snapshot → H-3.
- Callback raises → outside lock (لا deadlock).
- Half-open → record_failure → back to OPEN.

## 6. التَعقيدات

- 257 سطر — clean.
- Pure threading + time + logging.
- Role model للـ standalone primitives.

## 7. كسور الحدود

- ZERO. Pure stdlib. **Role model**.

## 8. الدليل المختصر

**File**: `utils/circuit_breaker.py` (257 سطر).
**Markers**: CB-01، Batch 07 / Snake.md 6.18، analysis/004، F-31b، H-3.
**Defaults**: max_failures=5، reset_after_seconds=300.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- 3-state machine.
- 5-failure threshold + 300s cooldown (configurable).
- CB-01 invariant.
- Dual-clock resilience.
- NTP backward step clamp.
- H-3 atomic snapshot.
- Callbacks outside lock.

### 9.2 ما لا يَنتقل بشكله الحالي
- لا anti-pattern. الملف clean.
- شَكل integration مع scheduler قد يَتَغَيَّر.

### 9.3 ما هو غير مَحسوم
- شَكل الـ ownership: Reliability standalone primitive vs. embedded في Services.
- شَكل الـ integration (per-cycle vs per-resource vs per-tenant).
- هل يُدْعَم distributed circuit breaker لـ HA setup؟

> **Ownership Note**: `circuit_breaker.py` ليس مَملوكاً لـ Services & Jobs. هو cross-cutting reliability primitive. هذا التقرير يَوصِف استخدامه من زاوية scheduler، ليس مَلكيته.

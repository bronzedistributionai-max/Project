# H19 — Single-Instance Lock

## القَرار

**استِخدام `msvcrt` من Python stdlib — لا dependency خارجي.**

| العنصر | القيمة |
|---------|--------|
| المكتبة | `msvcrt` (Python stdlib) |
| Platform | Windows only |
| Lock file location | `%LOCALAPPDATA%/<app>/single_instance.lock` |
| Cross-platform abstraction | `LifecycleSingleInstanceLockProtocol` interface |

## المصدر

المستخدم — رسالة 2026-05-07.

## Manifest §7.1 Closure

✅ يُغلِق Manifest §7.1 entry: «Windows-only msvcrt» (مع acknowledgment أن cross-platform مُؤَجَّل). تَفصيل في [../manifest_closures/04_msvcrt_closure.md](../manifest_closures/04_msvcrt_closure.md).

## التبرير الفني

- Lifecycle architecture §31.10 line 3904 يَسمَح صَراحَةً بـ «Windows-only acceptable for initial».
- `msvcrt` في stdlib — لا dependency خارجي يَزيد الـ surface area.
- Lifecycle Blueprint line 494, 501 يَلتَزِم بـ `msvcrt` للـ Windows.
- المشروع desktop Windows-first — cross-platform مُؤَجَّل.

## الميزات المطلوبة

| الميزة | المرجع |
|---------|---------|
| `msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)` | Lifecycle Blueprint §14 |
| `msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)` | Lifecycle Blueprint cleanup |
| Stale-lock takeover detection | Lifecycle Blueprint MAIN-04 |
| Show-signal IPC (file-based) | Lifecycle Blueprint MAIN-04 |
| `atexit` cleanup | Lifecycle Blueprint Phase 0 |

## Future Cross-Platform Abstraction

```python
class LifecycleSingleInstanceLockProtocol:
    def acquire() -> bool: ...
    def release() -> None: ...
    def is_held() -> bool: ...
```

- Windows implementation: `msvcrt`.
- Linux/Mac implementation (مستقبلي): `fcntl` أَو `filelock` library.

## ما هو ممنوع

- ❌ `os.O_EXCL` فقط (لا يَحمي ضد crashed-with-stale-file).
- ❌ Lock files بدون stale-detection.
- ❌ Network shared lock files (SMB) — race condition.

## Future Migration Path (مُؤَجَّل)

إن دُعِم Linux/Mac → `filelock>=3.13,<4.0` cross-platform. API نفسه (Protocol-based) — adapter swap.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي (Windows فقط).

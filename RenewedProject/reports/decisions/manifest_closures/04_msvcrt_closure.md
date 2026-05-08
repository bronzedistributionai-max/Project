# 04 — Manifest §7.1 Closure: msvcrt (Single-Instance Lock)

## Manifest §7.1 Entry المُغلَق

«Windows-only msvcrt» (مع acknowledgment أن cross-platform مُؤَجَّل).

## القَرار النهائي

**`msvcrt` من Python stdlib — لا dependency خارجي.** Windows-only ابتدائياً.

تَفصيل تقني كامل في [../baseline/H19_single_instance_lock.md](../baseline/H19_single_instance_lock.md).

## التبرير الفني

- Lifecycle architecture §31.10 line 3904 يَسمَح صَراحَةً بـ «Windows-only acceptable for initial».
- `msvcrt` في stdlib — لا dependency خارجي يَزيد الـ surface area.
- المشروع desktop Windows-first.

## البدائل المرفوضة

| البديل | السبب |
|---------|--------|
| `filelock>=3.13` cross-platform | مُؤَجَّل لِما بَعد Windows-first MVP |
| `os.O_EXCL` فقط | لا يَحمي ضد crashed-with-stale-file |
| Lock files بدون stale-detection | race condition عند crashes |
| Network shared lock files (SMB) | race condition |

## المصدر

المستخدم — رسالة 2026-05-07 (baseline تفصيلي، المجموعة H-19).

## Future Migration Path (مُؤَجَّل)

إن دُعِم Linux/Mac:
- استبدال بـ `filelock>=3.13,<4.0` cross-platform.
- API نفسه (Protocol-based) — adapter swap.
- Protocol: `LifecycleSingleInstanceLockProtocol` يَحوي `acquire() / release() / is_held()`.

## الأَثَر

- Lifecycle blueprint يَستَخدِم `msvcrt` كـ canonical (Windows فقط).
- Lock file location: `%LOCALAPPDATA%/<app>/single_instance.lock`.
- Stale-lock takeover detection (MAIN-04).
- Show-signal IPC (file-based).
- `atexit` cleanup.

## Acknowledgment

cross-platform support مُعتَرَف به كـ pending future work — ليس blocker للمشروع Windows-first.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: ✅ Manifest §7.1 entry مُغلَق (Windows-first acknowledged).

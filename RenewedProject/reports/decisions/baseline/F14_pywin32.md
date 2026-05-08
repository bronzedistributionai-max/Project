# F14 — pywin32

## القَرار

**pywin32 306+ (Windows-only)**

```toml
pywin32 = {version = ">=306,<400", markers = "sys_platform == 'win32'"}
```

Platform marker: Windows only — يُتَجاهَل على Linux/Mac.

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **pywin32 306+** يَدعَم Python 3.13.
- `sys_platform == 'win32'` يَجعَلها optional لـ Linux/Mac (للمستقبل).
- pin `<400` يَحمي من breaking changes (pywin32 يُصدِر nightly).

## الميزات المطلوبة

| الميزة | المرجع |
|---------|---------|
| DPAPI access (`win32crypt.CryptProtectData` / `CryptUnprotectData`) | Configuration Blueprint §6 line 656 |
| Windows Registry access (`win32api.RegOpenKey` / `winreg`) | Configuration Blueprint §11 (HKCU\Run startup) |
| `win32event` / `win32api` للـ system signals | Lifecycle blueprint |
| `win32serviceutil` (NOT used per Lifecycle line 25) | excluded |

## ما هو ممنوع

- ❌ Windows Service implementation (Lifecycle Blueprint line 25: «NOT Windows Service implementation pywin32 / win32serviceutil»).
- ❌ `pywin32` import في cross-platform code paths (must be guarded by `if sys.platform == 'win32':`).

## Platform Fallback

- على Linux/Mac، `secret_store` Tier 2 (Fernet) يَصير primary — pywin32 لا يَلزَم.
- المشروع حالياً Windows-only (acknowledged in Manifest §7.1).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي (Windows فقط).

# F15 — cryptography

## القَرار

**cryptography 42+**

```toml
cryptography = ">=42,<50"
```

| العنصر | القيمة |
|---------|--------|
| Backend | OpenSSL (via cffi) |
| Toolchain | Rust required (precompiled wheels available) |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **cryptography 42** (Q1 2024) يَدعَم Python 3.13.
- 42+ يَحلّ Rust toolchain compatibility issues السابِقَة.
- pin upper bound `<50` مَرِن — cryptography يُصدِر major versions كل ~6 أَشهُر.

## الميزات المطلوبة

| الميزة | المرجع |
|---------|---------|
| Fernet (AES-128-CBC + HMAC-SHA256) | Configuration Blueprint §6.4 line 169 (Tier 2 fallback) |
| scrypt KDF | Configuration secret_store Tier 2 |
| TLS cert handling | Communication §19.2 line 71 |
| x509 certificate parsing | Communication TLS pinning |
| `hashes.SHA256` | Configuration cache integrity (F-027) |
| serialization PEM/DER load | Communication TLS cert loading |

## Use Cases

- `secret_store` Tier 2 (لـ non-Windows أَو missing pywin32).
- TLS cert fingerprint pinning verification.
- Per-install entropy generation (F-27 — 32-byte).
- SHA-256 cache integrity checks.

## ما هو ممنوع

- ❌ MD5 / SHA-1 للـ security purposes.
- ❌ DES / 3DES / RC4 (legacy ciphers).
- ❌ Custom cryptographic primitives (always use cryptography library).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

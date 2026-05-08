# I24 — pre-commit

## القَرار

**pre-commit 3.8+ (إِلزامي)**

```toml
pre-commit = ">=3.8,<5.0"
```

| العنصر | القيمة |
|---------|--------|
| Config | `.pre-commit-config.yaml` في root |
| Bypass | NEVER `--no-verify` بدون توثيق صَريح |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- **pre-commit 3.8** (Aug 2024) دَعَم Python 3.13.
- 3.x + 4.x stable.
- pin `<5.0` للحماية.

## Hooks الأَساسية (إِلزامية من اليوم الأَوَّل)

| Hook | الغَرَض | متى |
|------|---------|------|
| `ruff check` | lint | كل commit |
| `ruff format --check` | format verification | كل commit |
| `mypy` (core packages) | type checking | كل commit |
| `pytest` (targeted) | targeted tests | كل commit (الملفات المتغيرة) |
| `check-yaml` | YAML validation | كل commit |
| `check-added-large-files` | منع accidental large files | كل commit |
| `check-merge-conflict` | leftover conflict markers | كل commit |
| `detect-private-key` | accidental key leaks | كل commit |
| `end-of-file-fixer` | newline at EOF | كل commit |
| `trailing-whitespace` | clean whitespace | كل commit |

## Hooks لاحِقَة (تُضاف phase-by-phase)

| Hook | متى يُضاف |
|------|-------------|
| AST guard لـ raw event strings | بَعد Phase 1 (Cross-Cutting) |
| AST guard لـ `EventNames` usage | بَعد Phase 1 |
| AST guard لـ no `_RemoteModule` خارج compat | بَعد Phase 9 (Lifecycle) |
| AST guard لـ no `from PyQt6` في server code | بَعد Phase 9 |
| AST guard لـ no module-level globals | بَعد Phase 1 |
| AST guard لـ no module-level `breaker = CircuitBreaker(...)` | بَعد Phase 1 |

## Config مقتَرَح

```yaml
default_install_hook_types: [pre-commit, commit-msg]
fail_fast: false
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.6.0
    hooks:
      - id: ruff
      - id: ruff-format
  - repo: https://github.com/pre-commit/mirrors-mypy
    rev: v1.13.0
    hooks:
      - id: mypy
        files: ^src/(shared_primitives|configuration|database)/
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v5.0.0
    hooks:
      - id: check-yaml
      - id: check-added-large-files
      - id: check-merge-conflict
      - id: detect-private-key
      - id: end-of-file-fixer
      - id: trailing-whitespace
```

## ما هو ممنوع

- ❌ `git commit --no-verify` (bypass) — illegal بدون استثناء صَريح موَثَّق.
- ❌ pre-commit بدون hooks (placeholder فقط).
- ❌ tox / nox كَبَديل (pre-commit للـ pre-commit gate، tox/nox للـ CI الرئيسي).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: مُعتَمَد + إِلزامي.

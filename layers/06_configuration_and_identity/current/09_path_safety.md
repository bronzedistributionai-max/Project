# 09 — Path Safety (`path_safety.py`) — Touched-by

> **ملاحظة الملكية**: `utils/path_safety.py` (194 سطر) **ليس مَملوكاً لـ Configuration & Identity**. مَلكيته الأساسية = **cross-cutting File Safety primitive**. حُلِّل هنا لأن:
> - Configuration consumers (file_manager، upload_staging، import pipeline) يَستهلكونه.
> - Identity / Configuration boundaries تَلتمسه (حماية staging directories، attachment paths).
>
> القرار النهائي للـ ownership يُحسَم في `future/`.

## 1. الغرض

Containment + sanitization utilities قبل destructive filesystem ops (unlink/rename/replace). Single source of truth لـ rejecting:
- Windows device names (CON، PRN، AUX، NUL، COM1-9، LPT1-9).
- Path traversal (`..`).
- NUL bytes (`\x00`).
- NTFS Alternate Data Streams (`file.txt:hidden`).
- Trailing dots/spaces.

## 2. الفكرة الأساسية

### 2.1 Defence-in-depth gate
كل caller يَكتب لـ filesystem MUST pass `assert_inside` + `sanitize_user_filename` قبل operation.

### 2.2 Documented non-defense (line 46-64)
**Symlinked root TOCTOU**: لو attacker replaces parent of staging root مع NTFS junction، `assert_inside` resolves both عبر symlink → reaches attacker destination.
**Operator responsibility**: ACL parent of `cases_root` / `files_root` لا يَكون writable لـ untrusted accounts.

### 2.3 PATH-01 + M6 hardening
- **PATH-01**: `os.path.realpath()` collapses `..` + UNC variants (`\\?\UNC\server\share` vs `\\server\share`).
- **M6**: NFC normalization قبل character checks (prevent decomposed-form collisions على case-insensitive SMB).

## 3. السلوكيات الفعلية

### 3.1 Public surface

```python
def assert_inside(path: str | Path, root: str | Path) → Path:
    """Resolve path + verify under root. Raise PathEscapeError."""

def sanitize_user_filename(name: str, max_len=200) → str:
    """Normalize + harden filename. Raise UnsafeFilenameError."""

def is_safe_subfolder_name(name: str) → bool:
    """Validate single-segment subfolder name."""

class PathEscapeError(Exception): ...
class UnsafeFilenameError(Exception): ...
```

### 3.2 assert_inside flow (PATH-01)

```python
def assert_inside(path, root) → Path:
    """
    PATH-01: 
    - os.path.realpath() collapses .. across non-existent tails.
    - os.path.realpath() normalizes UNC variants على Windows.
    - Path.relative_to() raises ValueError لو path escapes root.
    
    Documented non-defense (lines 46-64):
    - Symlinked root: realpath follows symlink → reaches symlink target.
    - Operator MUST ACL parent.
    """
    path_resolved = Path(os.path.realpath(str(path)))
    root_resolved = Path(os.path.realpath(str(root)))
    
    try:
        path_resolved.relative_to(root_resolved)
    except ValueError:
        raise PathEscapeError(f"{path_resolved} not under {root_resolved}")
    
    return path_resolved
```

### 3.3 sanitize_user_filename flow

```python
WINDOWS_RESERVED = frozenset([
    'CON', 'PRN', 'AUX', 'NUL',
    *(f'COM{i}' for i in range(1, 10)),
    *(f'LPT{i}' for i in range(1, 10)),
])

def sanitize_user_filename(name, max_len=200) → str:
    """
    M6: NFC normalize FIRST (prevent decomposed-form collisions).
    Reject:
    - NUL byte / control chars.
    - Path separators (/ \).
    - NTFS ADS colon.
    - Windows reserved basenames.
    - Trailing dots / spaces.
    - Empty / whitespace-only.
    """
    if not name or not name.strip():
        raise UnsafeFilenameError("empty filename")
    
    # M6: NFC normalize
    normalized = unicodedata.normalize('NFC', name)
    
    # Reject control + NUL
    if any(ord(c) < 32 or c == '\x00' for c in normalized):
        raise UnsafeFilenameError("control char or NUL byte")
    
    # Reject path separators
    if '/' in normalized or '\\' in normalized:
        raise UnsafeFilenameError("path separator")
    
    # Reject NTFS ADS colon
    if ':' in normalized:
        raise UnsafeFilenameError("NTFS ADS colon")
    
    # Reject trailing dots/spaces
    if normalized.rstrip('.').rstrip(' ') != normalized.rstrip(' ').rstrip('.'):
        raise UnsafeFilenameError("trailing dots/spaces")
    
    # Reject Windows reserved basenames
    base = Path(normalized).stem.upper()
    if base in WINDOWS_RESERVED:
        raise UnsafeFilenameError(f"reserved name: {base}")
    
    # Length cap
    if len(normalized) > max_len:
        raise UnsafeFilenameError(f"too long: {len(normalized)} > {max_len}")
    
    return normalized
```

### 3.4 is_safe_subfolder_name (lines 175-194)

```python
_SUBFOLDER_PATTERN = re.compile(r'^[\w\-. ]{1,64}$', re.UNICODE)

def is_safe_subfolder_name(name: str) → bool:
    """Single-segment name. Allowlist: word chars + hyphen + dot + space."""
    if not name or '..' in name:
        return False
    if not _SUBFOLDER_PATTERN.match(name):
        return False
    base = name.upper()
    if base in WINDOWS_RESERVED:
        return False
    if name.endswith('.') or name.endswith(' '):
        return False
    return True
```

## 4. القواعد والضمانات

### 4.1 PATH-01 collapse + UNC normalize
**الضمان**: `..` traversal blocked. UNC variants normalized.
**لو ضاع**: directory escape attacks possible.

### 4.2 M6 NFC normalization
**الضمان**: decomposed-form collisions blocked على case-insensitive SMB.
**لو ضاع**: `é.txt` (e + combining acute) and `é.txt` (precomposed) treated as different.

### 4.3 Windows reserved name blocking
**الضمان**: CON/PRN/etc لا يُنشَأن.
**لو ضاع**: filesystem corruption / device redirection.

### 4.4 Trailing dots/spaces strip
**الضمان**: Windows truncation behaviors blocked.

### 4.5 NUL byte / control char rejection
**الضمان**: SQLite silent truncation + path display attacks blocked.

### 4.6 NTFS ADS colon rejection
**الضمان**: hidden alternate data streams blocked.

### 4.7 Length cap (default 200)
**الضمان**: eCryptfs / exFAT overflow blocked.

### 4.8 Documented non-defense: symlinked root
**Tripwire**: ACL parent (operator responsibility).
**KNOWN LIMITATION**: lines 46-64 docstring.

## 5. الـ Edge cases المُعالَجة

- Empty / whitespace-only → UnsafeFilenameError.
- Combining chars (U+0301) → NFC normalize → reserved-name check catches `é → CON.txt` decomposed.
- `Path.stem.lower()` extracts basename without extension → rejects `CON.txt` correctly.
- UNC paths `\\?\UNC\server\share` and `\\server\share` → realpath collapses both.
- Subfolder pattern uses `re.UNICODE` (default على str) → accepts legitimate non-ASCII filenames (Arabic، CJK).
- Symlinked root → operator-responsibility (documented).

## 6. التَعقيدات

- 194 سطر — small.
- Windows + Unix + UNC normalization edge cases.
- M6 NFC has runtime cost (acceptable).
- Symlinked root TOCTOU = documented limitation (operator burden).
- max_len=200 default may reject legitimate long filenames.

## 7. كسور الحدود

### 7.1 path_safety → no project imports
- pure stdlib (pathlib، re، unicodedata، os).
- **Role model**.

### 7.2 Consumed by:
- file_manager (Batch 08 / Snake.md 7.1+7.2).
- upload_staging (Batch 08 / Snake.md 7.3+7.4).
- import_window (filename validation).
- attachment processing.
- copy_logo / copy_attachment / copy_files.

### 7.3 Cross-cutting between Configuration و Services
- File Safety primitive used من Configuration consumers + Services pipeline.
- مَلكية: cross-cutting (لا Identity-specific و لا Service-specific).

## 8. الدليل المختصر

**File**: `utils/path_safety.py` (194 سطر).

**Public surface**: assert_inside, sanitize_user_filename, is_safe_subfolder_name, PathEscapeError, UnsafeFilenameError.

**Constants**: WINDOWS_RESERVED frozenset, _SUBFOLDER_PATTERN regex, max_len=200 default.

**Markers**: PATH-01، M6، Batch 08 / Snake.md 7.1+7.2+7.3+7.4 (consumed-by).

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- assert_inside containment (PATH-01).
- sanitize_user_filename validation:
  - NFC normalize (M6).
  - Reject control / NUL / path separator / ADS colon.
  - Reject Windows reserved basenames.
  - Reject trailing dots/spaces.
  - Length cap.
- is_safe_subfolder_name allowlist regex.
- Documented non-defense (symlinked root + operator ACL).

### 9.2 ما لا يَنتقل بشكله الحالي
- Hardcoded 200-char max_len.
- Hardcoded reserved name list.
- Hardcoded subfolder pattern regex.

### 9.3 ما هو غير مَحسوم
- شَكل الـ defence (function vs class vs decorator).
- شَكل الـ symlinked-root protection (operator ACL vs out-of-band whitelist vs runtime check).
- شَكل الـ cross-platform reserved name list (Windows-specific).

### 9.4 Ownership Note
path_safety **ليس مَملوكاً لـ Configuration & Identity**. مَلكيته:
- **cross-cutting File Safety primitive**.
- استخدامه في Configuration & Identity (paths في app_config) عَرَضي.
- استخدامه الأكبر في Services & Jobs (file_manager، upload_staging، import).

في `future/`، يَجِب أن يَكون primitive مُسْتَقِل (cross-cutting). الطبقات الأخرى تَلتزم بالـ contract لكن الملف لا يَعيش داخل layer واحد.

# 05 — scripts/audit_temporary_diagnostics.py — Process-Level Audit Gate

## 1. الغرض

تَوصيف `scripts/audit_temporary_diagnostics.py` — script مُستَقِل يَمسَح source tree + يَكتَشِف TEMPORARY/DEBUG/SPY markers + production print() calls. **fourth defence layer** بَعد F-01، env-gating fix، GOOD.md process recommendations.

## 2. الفكرة الأساسية

من قراءة فعلية للـ docstring (lines 3-41):

**F-01 R3 follow-up (audit 2026-04-19)**: SHOW-SPY block في main.py سُجِّلَ كـ "TEMPORARY" diagnostic + سَجَّل WARNING-level على every Show event. survived multiple PR reviews لأن:
- (a) marker كان free-form comment، ليس structural gate.
- (b) WARNING-level looked like normal code.
- (c) لا automated check.

By audit time، operators logs buried real warnings تحت SHOW-SPY noise.

This script = process-level safety net detect 3 patterns.

## 3. السلوكيات الفعلية (مع line numbers)

### 3.1 _TEMP_MARKERS tuple (lines 53-60)

من قراءة فعلية:
```
_TEMP_MARKERS = (
    'TEMPORARY',
    'DEBUG STUB',
    'TODO REMOVE',
    'REMOVE LATER',
    'DEBUG ONLY',
    'XXX',
)
```

### 3.2 _LOGGER_BAD_PATTERNS regex (lines 63-67)

من قراءة فعلية:
```
_LOGGER_BAD_PATTERNS = re.compile(
    r"logger\.(warning|error|critical)\s*\(\s*['\"]"
    r"[^'\"]*(SPY|DEBUG|TEMPORARY|TRACE|DUMP)\b",
    re.IGNORECASE,
)
```

يَلتَقِط `logger.warning("...DEBUG...")` على single line.

### 3.3 _PRINT_PATTERN regex (line 70)

```
_PRINT_PATTERN = re.compile(r"^\s*print\s*\(")
```

### 3.4 _NON_PROD_DIRS tuple (lines 71-79)

من قراءة فعلية:
```
_NON_PROD_DIRS = (
    'tests' + '/',
    'tests' + '\\',
    'scripts' + '/',
    'scripts' + '\\',
    '__pycache__',
    '.venv',
    '.pytest_cache',
)
```

`'tests' + '/'` بَدَلاً من `'tests/'` لـ آمان من self-flagging (الـ literal لا يُلتَقَط من Rule 1).

### 3.5 Finding dataclass (lines 82-97)

من قراءة فعلية:
```
@dataclass
class Finding:
    path: str
    line: int
    rule: str   # 'temp_marker' / 'logger_debug_msg' / 'print_in_production'
    snippet: str

    def to_dict(self) -> dict:
        return {...}
```

### 3.6 _is_non_production(rel_path) (lines 100-101)

```
def _is_non_production(rel_path: str) -> bool:
    return any(seg in rel_path for seg in _NON_PROD_DIRS)
```

### 3.7 _print_uses_stderr — multi-line lookahead (lines 104-120)

من قراءة فعلية:
```
def _print_uses_stderr(lines, start_idx, lookahead=8) -> bool:
    depth = 0
    for off in range(lookahead):
        idx = start_idx + off
        if idx >= len(lines):
            break
        line = lines[idx]
        if 'file=sys.stderr' in line or 'file=_sys.stderr' in line:
            return True
        depth += line.count('(') - line.count(')')
        if off > 0 and depth <= 0:
            break  # statement closed without finding stderr
    return False
```

**Multi-line aware**: `print(` opener قد يَحمِل `file=sys.stderr` على line بَعدها — lookahead 8 lines OR matching close-paren.

### 3.8 _scan_file(file_path, root) (lines 123-199)

من قراءة فعلية:

**Non-production check**:
```
rel = str(file_path.relative_to(root))
if _is_non_production(rel) and not rel.endswith('main.py'):
    non_prod = True
else:
    non_prod = False
```

**ملاحظة مُهِمَّة**: `not rel.endswith('main.py')` — main.py يُمسَح حتى لو nominally entry point. مَنطِقياً main.py = production code رغم أنه entry.

**Rule 1 — temp markers**:
- يُتَجاهَل لو `non_prod`.
- يُتَجاهَل لو line يَبدَأ بـ `#` أو `"""` (comments + docstrings).
- self-exemption عبر `'audit_temporary_diagnostics' in rel`.
- يَكتَشِف أي marker في الـ line.

**Rule 2 — logger bad patterns**:
- يُطَبَّق على كل ملف (بما فيها non-prod).
- self-exemption.

**Rule 3 — print في production**:
- يُتَجاهَل لو `non_prod`.
- multi-line stderr lookahead.
- **server/ + __main__ guard exception** (lines 184-191):
  ```
  if rel.startswith('server' + '/') or rel.startswith('server' + '\\'):
      if (
          "if __name__ == '__main__'" in text
          or 'if __name__ == "__main__"' in text
      ):
          continue
  ```
  — server/ files (مثل cutover_verify) مَع __main__ guard — يَفترِض script استخدام CLI.

### 3.9 scan_tree(root) (lines 202-211)

من قراءة فعلية:
```
def scan_tree(root) -> list[Finding]:
    out = []
    for py in root.rglob('*.py'):
        rel = str(py.relative_to(root))
        if rel.startswith(('.venv', '.pytest_cache', '__pycache__')):
            continue
        out.extend(_scan_file(py, root))
    return out
```

### 3.10 main(argv) — CLI (lines 214-271)

من قراءة فعلية، 3 modes:
- default → human-readable (lines 247-266).
- `--json` → JSON array (line 244).
- `--quiet` → exit code only (line 240).

**`--root` override** (lines 226-228) — يَستَطيع المُختَبِر يُغَيِّر source root.

**Default root** (line 236):
```
root = Path(__file__).resolve().parent.parent
```
أَي `Trademark/` (parent of scripts/).

**Exit codes** (lines 241، 245، 249، 267):
- `0` — clean.
- `1` — at least one finding.

**Last line** (line 271):
```
if __name__ == '__main__':
    raise SystemExit(main())
```

## 4. القواعد والضمانات

### 4.1 Pattern detection
**الضمان**: 3 known leak patterns مَكشوفَة.

**التَطبيق الحالي**: substring + regex matching.

### 4.2 CI integration
**الضمان**: PR لا يَمُرّ لو script يَفشَل.

**التَطبيق الحالي**: exit code 1 + `--json` + `--quiet`.

### 4.3 Production-only check
**الضمان**: tests/ + scripts/ + .venv/ معفون من Rule 1 و Rule 3 (Rule 2 = always).

**التَطبيق الحالي**: `_NON_PROD_DIRS` + `not rel.endswith('main.py')`.

### 4.4 main.py NOT exempt
**الضمان**: main.py يُمسَح حتى لو entry point.

**التَطبيق الحالي**: line 126 — explicit `not rel.endswith('main.py')`.

### 4.5 Self-exemption
**الضمان**: script نَفسه لا يُلَوَّن.

**التَطبيق الحالي**: substring `'audit_temporary_diagnostics' in rel` (lines 158، 169).

### 4.6 No silent ignore
**الضمان**: لا `# noqa: TEMPDIAG` escape hatch.

**التَطبيق الحالي**: deliberately omitted — documented في docstring lines 36-38.

### 4.7 No AST = cheap to maintain
**الضمان**: لا fragile AST upgrades.

**التَطبيق الحالي**: substring + regex فقط — documented lines 35.

### 4.8 Multi-line stderr lookahead
**الضمان**: legitimate `print(file=sys.stderr)` على multiple lines لا يُلَوَّن.

**التَطبيق الحالي**: 8-line lookahead + paren depth tracking.

### 4.9 Server CLI exemption
**الضمان**: server/ files مَع `__main__` guard (مثل cutover_verify) يُسمَح لها بـ print().

**التَطبيق الحالي**: heuristic match for `if __name__ == '__main__'` في الـ text.

## 5. الـ Edge cases المُعالَجة

من قراءة فعلية:

- **comment containing TEMPORARY** في docstring → Rule 1 يَتَجاهَل (`stripped.startswith('#') or stripped.startswith('"""')`).
- **logger marker في docstring** → Rule 2 يَلتَقِطه (always-on rule). على المُؤَلِّف توضيح في PR.
- **print() داخل tests/** → not flagged (excluded dir).
- **print() داخل scripts/** → not flagged.
- **print(file=sys.stderr)** with multi-line opener → not flagged (8-line lookahead).
- **self-reference** → file substring exempts.
- **server/cutover_verify with `__main__` guard** → print() allowed.
- **Multiline logger calls** → regex covers single-line — split logger calls قد تَهرُب [يحتاج تحقق].
- **f-string concatenation** → regex covers single string literal — split f-strings قد تَهرُب [يحتاج تحقق].
- **Unreadable file** → `_scan_file` returns empty (lines 137-138).
- **`__pycache__`** → excluded في scan_tree (line 209).
- **`.venv`، `.pytest_cache`** → excluded (line 209).

## 6. التَعقيدات

من قراءة فعلية:
- substring matching = false positives مُحتَمَلة (legitimate quoted "TEMPORARY" في user-facing message).
- multi-line lookahead heuristic — paren depth tracking.
- `'tests' + '/'` literal trick لتَجَنُّب self-flagging.
- enforcement requires CI integration — لو لم يُجرَى، script useless.
- self-exemption hardcoded by filename string.

## 7. كسور الحدود

من قراءة فعلية:

### 7.1 Lives in scripts/
صَريحاً audit tool، لا runtime feature.

### 7.2 No coupling to utils.logger
يَستَخدِم default Python logging behavior [يحتاج تحقق — لم أَرَ logging.basicConfig في الـ script. لكن argparse لا يَحتاج logger].

### 7.3 No dependency on utils.sentry_setup
محايد، لا قَرارات opt-in/opt-out.

### 7.4 Walks repo file tree directly
direct filesystem access (rglob).

### 7.5 server/ heuristic
لا formal contract — الـ heuristic يُمكِن أن يَخطَأ لو server/ files تَتَغَيَّر pattern.

## 8. الدَليل المُختَصَر

**File**: `scripts/audit_temporary_diagnostics.py` (272 سطر، قُرئ كاملاً).

**Public surface**:
- `main(argv=None) -> int` — entry point.
- `scan_tree(root) -> list[Finding]`.
- `_scan_file(file_path, root) -> list[Finding]`.
- CLI args: `--json`, `--quiet`, `--root`.

**Internal**:
- `Finding` dataclass.
- `_is_non_production(rel_path)`.
- `_print_uses_stderr(lines, start_idx, lookahead=8)`.

**Markers**:
- F-01 R3 (audit 2026-04-19) — header line 3.

**Patterns**:
- `_TEMP_MARKERS` tuple (6 items).
- `_LOGGER_BAD_PATTERNS` regex (5 keywords).
- `_PRINT_PATTERN` regex.

**Exclusions**:
- `_NON_PROD_DIRS` tuple (7 entries).
- Self-reference check.
- main.py NOT excluded.
- server/ + __main__ guard exemption للـ Rule 3.

**Exit codes**:
- `0` — clean.
- `1` — findings.

**Tests**: لا direct test لـ الـ script نَفسه [يحتاج تحقق].

## 9. مَلاحظات للمستقبل

### 9.1 ما يَنتَقِل سلوكياً
- process-level safety net for diagnostic markers.
- substring + regex detection.
- production-only enforcement.
- main.py NOT exempt.
- no-escape-hatch design (no `# noqa`).
- self-exemption.
- multi-line stderr lookahead.
- 3 modes (human، json، quiet).
- CI integration via exit code.

### 9.2 ما لا يَنتَقِل بشَكله الحالي

- hard-coded markers tuple.
- self-exemption by filename string substring.
- substring + regex (لو AST يُصبِح cheaper to maintain).
- `_NON_PROD_DIRS` literal (لو dir conventions تَتَغَيَّر).
- server/ `__main__` guard heuristic.
- 8-line lookahead constant.

### 9.3 ما هو غير مَحسوم

- شَكل audit في future (script حَسبه أم pre-commit hook أم CI integration؟).
- هل markers list يُوَسَّع (أَكثر من TEMPORARY/DEBUG/SPY؟).
- هل AST analysis يَستَحِق التَكلُفَة (multi-line logger + f-strings)؟
- هل integration test للـ script نَفسه يَدخُل scope؟
- هل audit يَنتَقِل إلى structured tooling (linter plugin، type checker rule)؟

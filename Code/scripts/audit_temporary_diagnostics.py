"""scripts/audit_temporary_diagnostics.py
============================================================================
F-01 R3 follow-up (audit 2026-04-19) — process-level safety net.

Background: the SHOW-SPY block in main.py was committed as a "TEMPORARY"
diagnostic that logged at WARNING on every Show event in production.
It survived multiple PR review rounds because (a) the marker was a
free-form comment, not a structural gate, (b) WARNING-level logging
made it look like normal code, and (c) no automated check ever flagged
it. By the time the audit caught it, every operator's log file had
weeks of SHOW-SPY noise burying real warnings.

This script is the audit's "fourth defence layer" (after F-01 itself,
the env-gating fix, and the GOOD.md process recommendations). It walks
the source tree once and reports any of:

    1. Comments containing TEMPORARY / DEBUG STUB / TODO REMOVE / XXX
       on the same line as Python code (not just in a docstring).
    2. ``logger.warning(...)`` or ``logger.error(...)`` calls whose
       message string contains DEBUG / SPY / TEMPORARY / TRACE markers.
    3. Calls to ``print(...)`` outside ``scripts/`` and ``tests/``
       (production code should use the logger).

Exit code:
  * 0 — no findings. Safe to ship.
  * 1 — at least one finding. CI should fail and require review.

Usage:

    python scripts/audit_temporary_diagnostics.py            # human-readable
    python scripts/audit_temporary_diagnostics.py --json     # CI integration
    python scripts/audit_temporary_diagnostics.py --quiet    # exit code only

Intentional non-features (so this script stays cheap to maintain):
  * No AST analysis — substring matching is faster and good enough.
  * No "ignore" comments — finding == fix it OR justify in PR review.
    Adding ``# noqa: TEMPDIAG`` would just create new noise to grep for
    in the next audit.
  * No config file — the markers are baked in. Edit this script to
    extend.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path

# ── Configuration ──────────────────────────────────────────────────────
# Markers that imply "this code is not meant to ship as-is".
_TEMP_MARKERS = (
    'TEMPORARY',
    'DEBUG STUB',
    'TODO REMOVE',
    'REMOVE LATER',
    'DEBUG ONLY',
    'XXX',
)

# Logger calls whose message hints at debug-tracing (the SHOW-SPY shape).
_LOGGER_BAD_PATTERNS = re.compile(
    r"logger\.(warning|error|critical)\s*\(\s*['\"]"
    r"[^'\"]*(SPY|DEBUG|TEMPORARY|TRACE|DUMP)\b",
    re.IGNORECASE,
)

# Production code (no print). Tests + scripts may print freely.
_PRINT_PATTERN = re.compile(r"^\s*print\s*\(")
_NON_PROD_DIRS = (
    'tests' + '/',
    'tests' + '\\',
    'scripts' + '/',
    'scripts' + '\\',
    '__pycache__',
    '.venv',
    '.pytest_cache',
)


@dataclass
class Finding:
    """One audit hit."""

    path: str
    line: int
    rule: str  # 'temp_marker' / 'logger_debug_msg' / 'print_in_production'
    snippet: str

    def to_dict(self) -> dict:
        return {
            'path': self.path,
            'line': self.line,
            'rule': self.rule,
            'snippet': self.snippet,
        }


def _is_non_production(rel_path: str) -> bool:
    return any(seg in rel_path for seg in _NON_PROD_DIRS)


def _print_uses_stderr(lines: list[str], start_idx: int, lookahead: int = 8) -> bool:
    """Multi-line aware: a ``print(`` opener may carry its
    ``file=sys.stderr`` on a later line. Look ahead until the matching
    close-paren or ``lookahead`` lines, whichever comes first.
    """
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


def _scan_file(file_path: Path, root: Path) -> list[Finding]:
    """Scan one file. Returns the list of findings (may be empty)."""
    rel = str(file_path.relative_to(root))
    if _is_non_production(rel) and not rel.endswith('main.py'):
        # Tests/scripts get a pass on print() and on temp markers,
        # because those paths legitimately host throwaway code. main.py
        # gets scanned even if it's nominally an "entry point".
        non_prod = True
    else:
        non_prod = False

    findings: list[Finding] = []
    try:
        text = file_path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return findings  # unreadable file — skip silently

    lines = text.splitlines()
    for lineno, line in enumerate(lines, start=1):
        # Rule 1 — TEMPORARY-style markers on a code line (not pure comment).
        # We accept comments-on-code-line as a finding because that is
        # exactly the SHOW-SPY shape that escaped review. Pure docstrings
        # / multi-line block comments are NOT flagged (they're prose).
        # Tests / scripts get a full pass: their docstrings legitimately
        # describe "temporary databases", "DEBUG STUB scenarios", etc.
        stripped = line.lstrip()
        if (
            not non_prod
            and not stripped.startswith('#')
            and not stripped.startswith('"""')
        ):
            for marker in _TEMP_MARKERS:
                if marker in line:
                    # Skip false positive: this audit script itself
                    # mentions the markers in its source.
                    if 'audit_temporary_diagnostics' in rel:
                        continue
                    findings.append(Finding(
                        path=rel, line=lineno,
                        rule='temp_marker',
                        snippet=line.rstrip()[:200],
                    ))
                    break

        # Rule 2 — logger.warning/error/critical with debug-tracing strings.
        if _LOGGER_BAD_PATTERNS.search(line):
            if 'audit_temporary_diagnostics' in rel:
                continue
            findings.append(Finding(
                path=rel, line=lineno,
                rule='logger_debug_msg',
                snippet=line.rstrip()[:200],
            ))

        # Rule 3 — print() in production code, with multi-line stderr
        # detection so legitimate "logger-is-down fallback" prints don't
        # spam the report.
        if not non_prod and _PRINT_PATTERN.match(line):
            if _print_uses_stderr(lines, lineno - 1):
                continue
            # Skip well-known CLI utilities under server/ that double as
            # operator scripts (cutover_verify is invoked manually).
            if rel.startswith('server' + '/') or rel.startswith('server' + '\\'):
                # Heuristic: a __main__ guard implies CLI use. Match
                # both quote styles since the convention isn't enforced.
                if (
                    "if __name__ == '__main__'" in text
                    or 'if __name__ == "__main__"' in text
                ):
                    continue
            findings.append(Finding(
                path=rel, line=lineno,
                rule='print_in_production',
                snippet=line.rstrip()[:200],
            ))

    return findings


def scan_tree(root: Path) -> list[Finding]:
    """Walk every .py file under ``root`` and collect findings."""
    out: list[Finding] = []
    for py in root.rglob('*.py'):
        # Skip vendored / venv directories outright.
        rel = str(py.relative_to(root))
        if rel.startswith(('.venv', '.pytest_cache', '__pycache__')):
            continue
        out.extend(_scan_file(py, root))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Audit Trademark/ for residual diagnostic code.',
    )
    parser.add_argument(
        '--json', action='store_true',
        help='Emit findings as a JSON array instead of human prose.',
    )
    parser.add_argument(
        '--quiet', action='store_true',
        help='Suppress all output. Exit code is the only signal.',
    )
    parser.add_argument(
        '--root', type=Path, default=None,
        help='Override the source root (default: this script\'s parent).',
    )
    args = parser.parse_args(argv)

    if args.root is not None:
        root = args.root.resolve()
    else:
        # Default: Trademark/ — the parent of scripts/.
        root = Path(__file__).resolve().parent.parent

    findings = scan_tree(root)

    if args.quiet:
        return 1 if findings else 0

    if args.json:
        print(json.dumps([f.to_dict() for f in findings], indent=2))
        return 1 if findings else 0

    if not findings:
        print(f'OK -- no temporary-diagnostic markers in {root}')
        return 0

    print(f'FOUND {len(findings)} potential diagnostic leftover(s) in {root}:')
    print()
    by_rule: dict[str, list[Finding]] = {}
    for f in findings:
        by_rule.setdefault(f.rule, []).append(f)
    for rule, items in sorted(by_rule.items()):
        # ASCII-only output so the script works on Windows cp1252
        # consoles (the default in fresh PowerShell sessions).
        print(f'-- {rule} ({len(items)} hit(s)) --')
        for f in items:
            print(f'  {f.path}:{f.line}: {f.snippet}')
        print()
    print(
        'Each hit needs ONE of: (a) deletion, (b) env-gating, '
        '(c) explicit justification in the PR review.'
    )
    return 1


if __name__ == '__main__':
    raise SystemExit(main())

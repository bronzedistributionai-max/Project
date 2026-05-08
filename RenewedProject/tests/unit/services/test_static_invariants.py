"""Phase 6 static-discipline invariants (Sub-phase 6d Step 18 + Phase 6 D-09).

Per Phase 6 ``02_decisions_log.md`` D-03 (forbidden patterns) +
D-05 (Services events use ``EventNames.X``) +
D-09 (canonical EventNames registration; AST-based enforcement) +
Acceptance Gate §1.10 (sub-package indexing) +
Master Roadmap §3.8 Principle-8.

These checks are unit-test enforced (run on every CI pass). They guard
the architectural invariants that ruff / mypy can't directly express.

Important: each check uses ``tokenize`` (for line scans) and ``ast`` (for
structural checks) to scan only **executable code**, NOT docstrings or
comments. The architectural commentary in docstrings (which often quotes
the forbidden patterns to explain them) is allowed.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

import pytest


@pytest.fixture(scope='module')
def services_dir() -> Path:
    return Path(__file__).resolve().parents[3] / 'src' / 'services'


@pytest.fixture(scope='module')
def services_test_dir() -> Path:
    return Path(__file__).resolve().parents[3] / 'tests' / 'unit' / 'services'


# ----------------------------------------------------------------- #
# Helper: extract executable-code lines (skip docstrings + comments)
# ----------------------------------------------------------------- #


def _extract_executable_lines(file_path: Path) -> list[tuple[int, str]]:
    """Return list of `(line_no, line_text)` for non-comment, non-docstring lines."""
    text = file_path.read_text(encoding='utf-8')
    skip_lines: set[int] = set()
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except tokenize.TokenizeError:
        return [(i + 1, line) for i, line in enumerate(text.splitlines())]

    prev_type = None
    for tok in tokens:
        if tok.type == tokenize.COMMENT or (
            tok.type == tokenize.STRING
            and prev_type
            in {
                None,
                tokenize.NEWLINE,
                tokenize.INDENT,
                tokenize.NL,
                tokenize.ENCODING,
            }
        ):
            for ln in range(tok.start[0], tok.end[0] + 1):
                skip_lines.add(ln)
        if tok.type not in {tokenize.NL, tokenize.COMMENT}:
            prev_type = tok.type

    out: list[tuple[int, str]] = []
    for i, line in enumerate(text.splitlines(), start=1):
        if i in skip_lines:
            continue
        out.append((i, line))
    return out


def _scan_for_pattern(
    services_dir: Path,
    pattern: re.Pattern[str],
    *,
    exclude_files: set[str] | None = None,
) -> list[tuple[str, int, str]]:
    """Scan all .py files in services_dir for `pattern` in executable lines."""
    exclude = exclude_files or set()
    violations: list[tuple[str, int, str]] = []
    for py_file in services_dir.rglob('*.py'):
        if py_file.name in exclude:
            continue
        for line_no, line in _extract_executable_lines(py_file):
            if pattern.search(line):
                violations.append((str(py_file), line_no, line.strip()))
    return violations


# ----------------------------------------------------------------- #
# Forbidden-pattern invariants (Phase 6 D-03 + D-04 + D-05)
# ----------------------------------------------------------------- #


class TestForbiddenPatterns:
    """All checks scan executable code only (docstrings + comments are
    allowed to mention these patterns for architectural commentary).
    """

    def test_apscheduler_isolated_to_single_adapter(self, services_dir: Path) -> None:
        pattern = re.compile(r'\bfrom apscheduler\b')
        violations = _scan_for_pattern(
            services_dir,
            pattern,
            exclude_files={'scheduler_adapter_apscheduler.py'},
        )
        assert violations == [], (
            f'Phase 6 D-03 violation: `from apscheduler` outside adapter: {violations}'
        )

    def test_no_pyqt6_imports_in_services(self, services_dir: Path) -> None:
        pattern = re.compile(r'\b(?:from PyQt6|import PyQt6)\b')
        violations = _scan_for_pattern(services_dir, pattern)
        assert violations == [], f'Phase 6 D-03 violation: PyQt6 import in services: {violations}'

    def test_no_rpc_app_imports(self, services_dir: Path) -> None:
        pattern = re.compile(r'\bfrom server import rpc_app\b')
        violations = _scan_for_pattern(services_dir, pattern)
        assert violations == []

    def test_no_tray_show_balloon_direct_calls(self, services_dir: Path) -> None:
        pattern = re.compile(r'\btray\.show_balloon\(')
        violations = _scan_for_pattern(services_dir, pattern)
        assert violations == []

    def test_no_module_level_circuit_breaker_globals(self, services_dir: Path) -> None:
        pattern = re.compile(r'^[a-zA-Z_]\w*\s*=\s*CircuitBreaker\(')
        violations = _scan_for_pattern(services_dir, pattern)
        assert violations == []

    def test_no_for_attempt_in_range_retry_pattern(self, services_dir: Path) -> None:
        pattern = re.compile(r'for\s+attempt\s+in\s+range\(')
        violations = _scan_for_pattern(services_dir, pattern)
        assert violations == []

    def test_no_bare_clock_calls_in_src(self, services_dir: Path) -> None:
        pattern = re.compile(r'\b(?:date\.today\(\)|datetime\.now\(\)|time\.time\(\))')
        violations = _scan_for_pattern(
            services_dir,
            pattern,
            exclude_files={'clock.py'},
        )
        assert violations == [], f'Phase 6 D-04 violation: bare clock call: {violations}'


# ----------------------------------------------------------------- #
# AST-based EventNames enforcement (Phase 6 D-05 + D-09)
# ----------------------------------------------------------------- #


def _extract_publish_calls(
    services_dir: Path,
) -> list[tuple[Path, ast.Call]]:
    """Walk every src/services/ .py file and yield Call nodes that look
    like ``self._events.publish(...)`` / ``self._event_publisher.publish(...)``
    / ``publisher.publish(...)`` / etc.

    A Call qualifies when its `.func` is `Attribute(attr='publish')` —
    we DON'T require the receiver name (allowing `publisher.publish`,
    `self._events.publish`, `bus.publish`, ...).
    """
    found: list[tuple[Path, ast.Call]] = []
    for py_file in services_dir.rglob('*.py'):
        if py_file.name == '__init__.py':
            continue
        try:
            tree = ast.parse(py_file.read_text(encoding='utf-8'))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == 'publish':
                found.append((py_file, node))
    return found


def _is_eventnames_attribute(node: ast.AST) -> bool:
    """True iff ``node`` is `EventNames.SOMETHING` attribute access."""
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == 'EventNames'
    )


class TestEventNamesEnforcement:
    """Phase 6 D-05 + D-09: every ``.publish(name, ...)`` call in
    ``src/services/`` MUST have its first positional arg as
    ``EventNames.X`` (Attribute access on the ``EventNames`` class).
    String literals or local-class constants are forbidden.
    """

    # Files that legitimately call .publish(...) with a non-EventNames first
    # arg — these are wrappers that take the event name as a parameter and
    # forward it. They're authorized because their callers MUST pass
    # EventNames.X (verified at the call site).
    _ALLOWED_FORWARDING_FILES: frozenset[str] = frozenset(
        {
            # Add wrapper files here if any are ever introduced.
        }
    )

    def test_every_publish_call_uses_eventnames_attribute(self, services_dir: Path) -> None:
        violations: list[tuple[str, int, str]] = []
        for py_file, call in _extract_publish_calls(services_dir):
            if py_file.name in self._ALLOWED_FORWARDING_FILES:
                continue
            if not call.args:
                # publish() with no positional args — could be using kwarg
                # `name=`. Check that.
                kw_name = next((kw for kw in call.keywords if kw.arg == 'name'), None)
                if kw_name is None:
                    continue  # nothing to check
                first_arg: ast.AST = kw_name.value
            else:
                first_arg = call.args[0]

            if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                violations.append(
                    (
                        str(py_file),
                        call.lineno,
                        f'raw string literal {first_arg.value!r}',
                    )
                )
            elif _is_eventnames_attribute(first_arg):
                continue  # OK — EventNames.X
            elif isinstance(first_arg, ast.Name):
                # Variable reference. Allowed only if the variable is a
                # parameter typed `str` and the function is a known wrapper —
                # but for Phase 6 strict, we require EventNames.X directly.
                violations.append(
                    (
                        str(py_file),
                        call.lineno,
                        f'variable {first_arg.id!r} (must be EventNames.X)',
                    )
                )
            elif isinstance(first_arg, ast.Attribute):
                # e.g. `_CaseEvents.CASES_ADDED` — not EventNames.X.
                root = first_arg
                while isinstance(root.value, ast.Attribute):
                    root = root.value
                root_name = root.value.id if isinstance(root.value, ast.Name) else '?'
                violations.append(
                    (
                        str(py_file),
                        call.lineno,
                        f'attribute access on {root_name!r} (must be EventNames.X)',
                    )
                )
            else:
                # Other forms (subscript / call result / etc.) — fail closed.
                violations.append(
                    (
                        str(py_file),
                        call.lineno,
                        f'unexpected first-arg AST node: {type(first_arg).__name__}',
                    )
                )
        assert violations == [], (
            'Phase 6 D-05 + D-09: every Service publish() call MUST use '
            'EventNames.X as the first arg. Violations:\n'
            + '\n'.join(f'  {v[0]}:{v[1]} — {v[2]}' for v in violations)
        )

    def test_no_local_event_constant_classes(self, services_dir: Path) -> None:
        """Phase 6 D-09: local ``_XEvents`` inner classes containing event
        name string literals are forbidden — services MUST use
        ``EventNames.X`` directly.
        """
        violations: list[tuple[str, int, str]] = []
        for py_file in services_dir.rglob('*.py'):
            try:
                tree = ast.parse(py_file.read_text(encoding='utf-8'))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                # Match any class with a name like `_XEvents` whose body has
                # str-literal class attribute assignments.
                if not (node.name.startswith('_') and node.name.endswith('Events')):
                    continue
                # Check the body for `NAME = '...'` string-literal assignments.
                has_event_strings = any(
                    isinstance(stmt, ast.Assign)
                    and any(isinstance(t, ast.Name) for t in stmt.targets)
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)
                    for stmt in node.body
                )
                if has_event_strings:
                    violations.append(
                        (
                            str(py_file),
                            node.lineno,
                            f'local event-constants class {node.name!r}',
                        )
                    )
        assert violations == [], (
            'Phase 6 D-09 violation: local _XEvents classes are forbidden. '
            'Use EventNames.X directly. Violations:\n'
            + '\n'.join(f'  {v[0]}:{v[1]} — {v[2]}' for v in violations)
        )


# ----------------------------------------------------------------- #
# Sub-package layout invariants (Phase 6 D-02 + Gate §1.10 + Principle-8)
# ----------------------------------------------------------------- #


class TestSubPackageLayout:
    """Per Acceptance Gate §1.10 + Master Roadmap §3.8 Principle-8 +
    Policy-02 + Phase 6 D-02 (extended by D-09 with `eventing` sub-package).
    """

    EXPECTED_SUBPACKAGES = (
        'application',
        'contracts',
        'dead_letter',
        'eventing',  # Added in Phase 6 D-09 (canonical event registration).
        'export',
        'files',
        'identity',
        'import_pipeline',
        'jobs',
        'notifications',
        'policies',
        'results',
        'workers',
    )

    def test_no_flat_modules_at_services_top_level(self, services_dir: Path) -> None:
        flat = [
            p.name
            for p in services_dir.iterdir()
            if p.is_file() and p.suffix == '.py' and p.name != '__init__.py'
        ]
        assert flat == [], (
            f'Phase 6 D-02 / Principle-8: flat .py modules at services/ top level forbidden: {flat}'
        )

    def test_all_expected_subpackages_present(self, services_dir: Path) -> None:
        present = sorted(
            p.name for p in services_dir.iterdir() if p.is_dir() and p.name != '__pycache__'
        )
        for sp in self.EXPECTED_SUBPACKAGES:
            assert sp in present, f'Missing sub-package: {sp}'

    def test_each_subpackage_has_init(self, services_dir: Path) -> None:
        for sp in self.EXPECTED_SUBPACKAGES:
            init = services_dir / sp / '__init__.py'
            assert init.exists(), f'Missing __init__.py in {sp}'

    def test_tests_mirror_src_layout(self, services_dir: Path, services_test_dir: Path) -> None:
        """Per Gate §1.10 — tests MUST mirror src sub-package layout."""
        src_dirs = {
            p.name for p in services_dir.iterdir() if p.is_dir() and p.name != '__pycache__'
        }
        test_dirs = {
            p.name for p in services_test_dir.iterdir() if p.is_dir() and p.name != '__pycache__'
        }
        missing_in_tests = src_dirs - test_dirs
        assert missing_in_tests == set(), (
            f'Gate §1.10: src sub-packages missing in tests/: {missing_in_tests}'
        )

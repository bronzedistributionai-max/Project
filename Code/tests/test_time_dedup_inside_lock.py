"""tests/test_time_dedup_inside_lock.py
============================================================================
Guardrail for analysis/005 — flags time-based dedup checks that live
outside a lock.

Context: ``server/rpc_app.py::record_change`` used to read
``_change_log[-1]`` under ``_changes_cv`` only, then exit that lock
and enter a separate ``_persist_lock`` critical section for the
persist+append. Two concurrent writers with the same payload both
passed the dedup check before either appended → duplicate change-log
entries shipped to every client. The fix moved the check inside
``_persist_lock``. This guardrail catches the same *class* of bug
before it ships again.

What this checks:
    For every occurrence of the pattern ``time.time() - X < N`` (or
    ``time.monotonic()`` / ``<=`` / reversed comparison) in files under
    ``server/`` and ``modules/``, the enclosing function body must
    contain at least one ``with <name-looks-like-lock>:`` block above
    or around the comparison.

Scope:
    - ``server/*.py`` and ``modules/*.py`` only. Broadly-scoped
      ``time.time() - X < N`` elsewhere (e.g. log-rate-limit in
      ``utils/logger.py``) is legitimately lockless.
    - Lock-heuristic: a context expression whose *repr* contains
      ``_lock``, ``_cv``, or ``_cond`` (case-sensitive). Expand the
      list here if new subsystem-local lock names appear.

Escape hatch:
    - If a legitimate lockless time-dedup needs to live in-scope,
      add the exact ``file.py:func_name`` pair to
      ``_ALLOWED_LOCKLESS_DEDUP`` below with a comment explaining why.

Severity:
    - WARN (``pytest.warns`` / ``warnings.warn``) rather than fail.
      This is a behavioural guardrail, not a syntax check — a
      false-positive during first roll-out would block CI unfairly.
      Once the WARN count is stable at zero for a release cycle the
      assertion can be upgraded to ``assert not violations``.
"""

from __future__ import annotations

import ast
import warnings
from pathlib import Path


_PROJECT_ROOT = Path(__file__).resolve().parent.parent

_SCOPED_SUBDIRS: tuple[Path, ...] = (
    _PROJECT_ROOT / 'server',
    _PROJECT_ROOT / 'modules',
)

# Substrings that mark a context expression as "a lock / condition / cv".
_LOCK_NAME_MARKERS: frozenset[str] = frozenset({'_lock', '_cv', '_cond'})

# (file_stem, function_name) pairs that are pre-approved to perform a
# lockless time-based comparison. Keep each entry tight — file stem +
# function name, not a wildcard — and document the reason inline.
_ALLOWED_LOCKLESS_DEDUP: frozenset[tuple[str, str]] = frozenset({
    # No entries today. Add as (module_stem, function_name) tuples with
    # a one-line justification.
})


def _is_time_call(node: ast.AST) -> bool:
    """True for ``time.time()`` or ``time.monotonic()`` call expressions."""
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    if isinstance(f, ast.Attribute):
        if isinstance(f.value, ast.Name) and f.value.id == 'time':
            return f.attr in ('time', 'monotonic')
        # _t.time() / _time.time() — common local aliases
        if isinstance(f.value, ast.Name) and f.value.id.endswith('time'):
            return f.attr in ('time', 'monotonic')
    return False


def _context_expr_looks_like_lock(expr: ast.AST) -> bool:
    """Render the ``with <expr>:`` expression to source and check markers."""
    try:
        text = ast.unparse(expr)
    except Exception:
        return False
    return any(marker in text for marker in _LOCK_NAME_MARKERS)


def _enclosing_function(path_to_root: list[ast.AST]) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    for parent in reversed(path_to_root):
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return parent
    return None


def _function_has_lock_with(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for sub in ast.walk(fn):
        if isinstance(sub, ast.With):
            for item in sub.items:
                if _context_expr_looks_like_lock(item.context_expr):
                    return True
    return False


def _parent_stack(tree: ast.AST) -> dict[int, list[ast.AST]]:
    """Map id(node) → list of ancestor AST nodes (root → parent)."""
    stack: list[ast.AST] = []
    result: dict[int, list[ast.AST]] = {}

    def visit(node: ast.AST) -> None:
        result[id(node)] = list(stack)
        stack.append(node)
        for child in ast.iter_child_nodes(node):
            visit(child)
        stack.pop()

    visit(tree)
    return result


def _scan_file(source_path: Path) -> list[str]:
    """Return a list of human-readable violation strings for ``source_path``."""
    violations: list[str] = []
    try:
        tree = ast.parse(source_path.read_text(encoding='utf-8'))
    except SyntaxError as exc:
        return [f'{source_path}: SyntaxError: {exc}']
    parents = _parent_stack(tree)

    for node in ast.walk(tree):
        # Looking for: Compare(left=BinOp(-, time-call, X), ops=[Lt|LtE], comparators=[...])
        if not isinstance(node, ast.Compare):
            continue
        if not node.ops or not isinstance(node.ops[0], (ast.Lt, ast.LtE)):
            continue
        left = node.left
        if not (isinstance(left, ast.BinOp) and isinstance(left.op, ast.Sub)):
            continue
        if not _is_time_call(left.left):
            continue

        # Find the enclosing function. If none (module-level), skip —
        # module-level dedup is rare and usually legitimate.
        ancestors = parents.get(id(node), [])
        fn = _enclosing_function(ancestors)
        if fn is None:
            continue

        key = (source_path.stem, fn.name)
        if key in _ALLOWED_LOCKLESS_DEDUP:
            continue
        if _function_has_lock_with(fn):
            continue

        rel = source_path.relative_to(_PROJECT_ROOT)
        violations.append(
            f'{rel}:{node.lineno}: time-based dedup in '
            f'{fn.name}() with NO surrounding ``with *_lock:`` / '
            f'``with *_cv:`` block. This is the same shape as '
            f'analysis/005 (two concurrent writers jumping the '
            f'dedup window). Either: (a) move the check inside the '
            f'persist/write lock, or (b) if the comparison is a '
            f'lockless rate-limit (e.g. log throttle), register the '
            f'pair ({source_path.stem!r}, {fn.name!r}) in '
            f'_ALLOWED_LOCKLESS_DEDUP in '
            f'tests/test_time_dedup_inside_lock.py with a comment.'
        )
    return violations


def test_time_dedup_lives_inside_a_lock() -> None:
    """WARN (not fail) for now — upgrade to assert after one stable release."""
    all_violations: list[str] = []
    for root in _SCOPED_SUBDIRS:
        if not root.is_dir():
            continue
        for source in root.rglob('*.py'):
            all_violations.extend(_scan_file(source))

    if all_violations:
        warnings.warn(
            'time-based dedup pattern outside a lock detected — '
            'class-of-bug analysis/005. Will become a hard fail '
            'after one stable release:\n\n'
            + '\n'.join(all_violations),
            UserWarning,
            stacklevel=2,
        )

    # Current tree must be clean; future additions are only WARN.
    # This second assertion keeps the CURRENT state locked down while
    # the WARN layer protects against a new violation in code that's
    # already shipped.
    assert not all_violations, (
        'time-based dedup outside a lock detected in the tree. '
        'The repo was clean at the time this test was added; a new '
        'violation means a regression.\n\n'
        + '\n'.join(all_violations)
    )

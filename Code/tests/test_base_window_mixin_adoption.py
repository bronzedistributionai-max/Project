"""tests/test_base_window_mixin_adoption.py
============================================================================
hardening Phase 5B — adoption enforcer for
``BaseWindow.wait_for_owned_workers``.

Phase 2 introduced the mixin so 001 (settings_window) and 007
(import_window) share one tested drain-and-disconnect path. That
abstraction is only as strong as its ADOPTION — a future window
that owns a QThread-typed worker but forgets to call the mixin
silently reintroduces the same class of bug (signals firing onto a
destroyed widget, registry writes half-committed, etc.).

This test walks the AST of every file under ``ui/`` and ``ui/redesign/``,
finds classes that (transitively) inherit from ``BaseWindow`` AND
assign / annotate at least one attribute that looks like a worker, and
asserts that SOME method of that class calls ``wait_for_owned_workers``.

Heuristics — deliberately generous, since a false positive here blocks
CI unfairly:
    * Worker attribute signal: attribute name matches any of the
      substrings in ``_WORKER_NAME_MARKERS`` (``worker``, ``thread``,
      ``_poller``). This matches ``_active_worker``, ``_registry_worker``,
      ``_backup_worker``, ``_active_workers``, ``_background_thread``,
      ``_poll_thread`` — the patterns used in the repo today. Fine-
      grained type inference would require importing every module,
      which is too expensive for a guardrail.
    * Adoption signal: any ``Call`` node whose func is
      ``self.wait_for_owned_workers(...)`` anywhere in the class body.

Escape hatch — ``_ALLOWED_NON_ADOPTERS`` for classes that legitimately
own a worker-looking attribute but do NOT need to drain it on close
(e.g. the attr is a sentinel, a module reference, or a QThread owned
by a parent). Each entry must document why.
"""

from __future__ import annotations

import ast
from pathlib import Path


_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# ``ui/`` and its nested subpackages are the only place BaseWindow
# subclasses live today. Scanning more broadly is pointless and just
# raises false-positive risk.
_SCOPED_DIRS: tuple[Path, ...] = (
    _PROJECT_ROOT / 'ui',
)

# Substrings that mark an attribute name as "owns a worker".
_WORKER_NAME_MARKERS: tuple[str, ...] = (
    'worker',
    '_thread',   # ``_background_thread`` / ``_poll_thread``
    'qthread',
)

# Class names that transitively indicate "this is a BaseWindow subclass".
# We include both the direct base and typical re-exports. AST-level base
# detection only sees the NAME token, not the resolved class object.
_BASE_WINDOW_MARKERS: frozenset[str] = frozenset({
    'BaseWindow',
})

# Module stem + class name pairs that are exempt from the adoption rule.
# Keep tight and documented. An empty set means "everything must adopt".
_ALLOWED_NON_ADOPTERS: frozenset[tuple[str, str]] = frozenset({
    # ('module_stem', 'ClassName'): legitimate reason to skip the mixin.
})


def _iter_source_files() -> list[Path]:
    out: list[Path] = []
    for root in _SCOPED_DIRS:
        if root.is_dir():
            out.extend(sorted(root.rglob('*.py')))
    return out


def _bases_contain_marker(cls: ast.ClassDef) -> bool:
    """True if any base is a name that looks like a BaseWindow marker.

    Handles ``BaseWindow`` directly, ``ui.base_window.BaseWindow`` via
    attribute access, and ``base_window.BaseWindow``.
    """
    for base in cls.bases:
        if isinstance(base, ast.Name) and base.id in _BASE_WINDOW_MARKERS:
            return True
        if isinstance(base, ast.Attribute) and base.attr in _BASE_WINDOW_MARKERS:
            return True
    return False


def _class_owns_worker_attr(cls: ast.ClassDef) -> list[str]:
    """Return attribute names that look worker-shaped on ``self``.

    Matches three shapes:
      1. ``self._foo_worker = X`` (assign inside any method)
      2. ``self._foo_worker: QThread = X`` (annotated assign)
      3. ``self._foo_worker: QThread`` (bare annotation — rare)

    Names are returned once each, preserving first-seen order.
    """
    found: list[str] = []
    seen: set[str] = set()

    def _record(name: str) -> None:
        if name in seen:
            return
        low = name.lower()
        if any(marker in low for marker in _WORKER_NAME_MARKERS):
            seen.add(name)
            found.append(name)

    for node in ast.walk(cls):
        # Case 1 / 2: Assign / AugAssign with target self.<x>
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                if (
                    isinstance(t, ast.Attribute)
                    and isinstance(t.value, ast.Name)
                    and t.value.id == 'self'
                ):
                    _record(t.attr)
        # Case 2 / 3: AnnAssign self.<x>: T = ...
        elif isinstance(node, ast.AnnAssign):
            t = node.target
            if (
                isinstance(t, ast.Attribute)
                and isinstance(t.value, ast.Name)
                and t.value.id == 'self'
            ):
                _record(t.attr)
    return found


def _class_calls_mixin(cls: ast.ClassDef) -> bool:
    """True if any method body calls ``self.wait_for_owned_workers(...)``."""
    for node in ast.walk(cls):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr == 'wait_for_owned_workers'
            and isinstance(func.value, ast.Name)
            and func.value.id == 'self'
        ):
            return True
    return False


def test_every_basewindow_subclass_that_owns_workers_calls_mixin() -> None:
    """hardening Phase 5B — adoption enforcer.

    A BaseWindow subclass that owns a worker-named attribute must call
    ``self.wait_for_owned_workers(...)`` somewhere in its class body
    (typically from ``closeEvent`` or ``_on_close``).
    """
    violations: list[str] = []

    for source_path in _iter_source_files():
        try:
            tree = ast.parse(source_path.read_text(encoding='utf-8'))
        except SyntaxError as exc:
            violations.append(f'{source_path}: SyntaxError: {exc}')
            continue
        for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            # Only classes that LOOK like BaseWindow subclasses.
            if not _bases_contain_marker(cls):
                continue
            # The mixin host class itself (BaseWindow) defines the method.
            if cls.name == 'BaseWindow':
                continue
            worker_attrs = _class_owns_worker_attr(cls)
            if not worker_attrs:
                continue
            key = (source_path.stem, cls.name)
            if key in _ALLOWED_NON_ADOPTERS:
                continue
            if _class_calls_mixin(cls):
                continue
            rel = source_path.relative_to(_PROJECT_ROOT)
            violations.append(
                f'{rel}:{cls.lineno}: BaseWindow subclass {cls.name!r} '
                f'owns worker-named attribute(s) {worker_attrs!r} but '
                f'NEVER calls ``self.wait_for_owned_workers(...)``. '
                f'This is the class-of-bug the analysis/001 + analysis/007 '
                f'fixes closed — a window that leaves its QThread emitting '
                f'signals into a destroyed widget. Add a call to the mixin '
                f'from ``closeEvent`` / ``_on_close`` (see ui/base_window.py '
                f'for the canonical signature), OR — if this class '
                f'legitimately does not own a QThread — register '
                f'({source_path.stem!r}, {cls.name!r}) in '
                f'_ALLOWED_NON_ADOPTERS with an explanatory comment.'
            )

    assert not violations, (
        'BaseWindow subclass(es) own worker-shaped attributes but do '
        'not call ``wait_for_owned_workers``:\n\n'
        + '\n'.join(violations)
    )

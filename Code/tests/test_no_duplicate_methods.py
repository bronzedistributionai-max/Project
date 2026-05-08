"""tests/test_no_duplicate_methods.py
============================================================================
Guardrail for analysis/001 — prevents a duplicate method inside a class
from ever re-entering the production tree.

Context: ``ui/settings_window.py`` shipped two ``def closeEvent`` inside
``SettingsWindow``. Python silently keeps the SECOND one and discards the
first — no ``SyntaxError``, no ``DeprecationWarning``, no pyflakes output
(the repo had no F811 lint rule active). The first definition — the
UI-15 worker-wait fix from 2026-04-17 — became dead code the moment it
landed. We caught it only because this audit pass grepped for
``def closeEvent``.

This test walks every production ``.py`` file (excluding vendor, tests,
build outputs, and generated caches), parses it with ``ast``, and
asserts that no ``ClassDef`` defines the same method twice. The check
is zero-dependency, runs in a fraction of a second, and fails loudly
with ``file:line: method-name`` so the offending definition is obvious
in CI output.

Why a test instead of a linter:
    - Zero new dependency to install.
    - Piggy-backs on the ``pytest`` run that CI already performs.
    - Can be ``noqa``-whitelisted per class via a module-level constant
      if a legitimate reason ever arises (none currently exists).
"""

from __future__ import annotations

import ast
import os
from pathlib import Path


_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Directories that are not our source code.
_EXCLUDED_DIRS: frozenset[str] = frozenset({
    'tests',
    'scripts',
    'build',
    'dist',
    '__pycache__',
    '.claude',
    '.pytest_cache',
    '.venv',
    'venv',
    'analysis',
})

# Per-class whitelist for intentional overloads (none today — document
# each entry with a comment explaining why the repeat is legal).
_ALLOWED_DUPLICATES: dict[str, set[str]] = {
    # 'module.path:ClassName': {'method_name_ok_to_repeat', ...}
}


def _iter_source_files(root: Path):
    """Yield every production ``.py`` file under ``root``."""
    for dirpath, dirnames, filenames in os.walk(root):
        # Prune excluded directories in-place so os.walk does not descend.
        dirnames[:] = [d for d in dirnames if d not in _EXCLUDED_DIRS]
        for fn in filenames:
            if fn.endswith('.py'):
                yield Path(dirpath) / fn


def _find_duplicate_methods(tree: ast.AST, source_path: Path):
    """Return a list of ``(class_name, method_name, line_no)`` duplicates."""
    violations: list[tuple[str, str, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        seen: dict[str, int] = {}
        for item in node.body:
            # Method defs (sync + async) — not property overloads, not
            # nested classes.
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = item.name
                # Skip ``@overload``-decorated stubs (typing) which legitimately
                # repeat the same name for type-checker consumption.
                if any(
                    (isinstance(d, ast.Name) and d.id == 'overload')
                    or (isinstance(d, ast.Attribute) and d.attr == 'overload')
                    for d in item.decorator_list
                ):
                    continue
                # Skip ``@property`` setters / deleters which repeat the
                # property name by design: ``@<name>.setter``, ``@<name>.deleter``.
                if any(
                    isinstance(d, ast.Attribute) and d.attr in ('setter', 'deleter', 'getter')
                    for d in item.decorator_list
                ):
                    continue
                allow_key = f'{source_path.stem}:{node.name}'
                if name in _ALLOWED_DUPLICATES.get(allow_key, set()):
                    continue
                if name in seen:
                    violations.append((node.name, name, item.lineno))
                else:
                    seen[name] = item.lineno
    return violations


def test_no_duplicate_methods_in_any_class() -> None:
    """F811 guardrail — analysis/001."""
    all_violations: list[str] = []
    for source_path in _iter_source_files(_PROJECT_ROOT):
        try:
            tree = ast.parse(source_path.read_text(encoding='utf-8'))
        except SyntaxError as exc:
            all_violations.append(f'{source_path}: SyntaxError: {exc}')
            continue
        for class_name, method_name, line_no in _find_duplicate_methods(
            tree, source_path,
        ):
            rel = source_path.relative_to(_PROJECT_ROOT)
            all_violations.append(
                f'{rel}:{line_no}: duplicate method '
                f'{class_name}.{method_name}() — the first definition is '
                f'SILENTLY DISCARDED by Python. If a repeat is intentional, '
                f'add it to _ALLOWED_DUPLICATES in '
                f'tests/test_no_duplicate_methods.py with a comment '
                f'explaining why.'
            )

    assert not all_violations, (
        'Duplicate method definitions detected — these are the same '
        'shape as analysis/001 (``SettingsWindow.closeEvent`` shipped '
        'dead code). Fix by deleting or renaming the extra definition:\n\n'
        + '\n'.join(all_violations)
    )

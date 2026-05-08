"""tests/test_change_listener_wiring_CF1.py
============================================================================
CF-1 regression test: verify main.py actually wires
``change_listener.start()`` and ``change_listener.stop()`` into the
production lifecycle paths.

Pre-fix: ``change_listener.start()`` was never called from production
code. The /changes long-poll → event_bus → UI pipeline existed but
was DEAD. Multi-client deployments silently desynced.

Post-fix: start() in ``_setup_background()`` (client branch),
stop() in ``_quit_app()`` (client branch).

This test pins those wirings via static AST inspection so a future
refactor that drops either call surfaces immediately as a test
failure rather than as a silent multi-client regression in
production.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest


def _main_py_source() -> str:
    main_py = (
        Path(__file__).parent.parent / 'main.py'
    )
    return main_py.read_text(encoding='utf-8')


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f'function {name} not found in main.py')


def _function_calls_change_listener(
    func: ast.FunctionDef, method: str,
) -> bool:
    """True iff ``func`` body contains a call like
    ``change_listener.<method>()`` anywhere (including nested blocks).
    """
    for node in ast.walk(func):
        if isinstance(node, ast.Call):
            target = node.func
            if (
                isinstance(target, ast.Attribute)
                and target.attr == method
                and isinstance(target.value, ast.Name)
                and target.value.id == 'change_listener'
            ):
                return True
    return False


@pytest.fixture(scope='module')
def main_tree() -> ast.Module:
    return ast.parse(_main_py_source())


def test_setup_background_calls_change_listener_start(main_tree):
    """CF-1: production startup path MUST start the change_listener."""
    func = _find_function(main_tree, '_setup_background')
    assert _function_calls_change_listener(func, 'start'), (
        'CF-1 regression: main._setup_background() does not call '
        'change_listener.start(). The /changes long-poll → event_bus → '
        'UI pipeline is dead — multi-client deployments will silently '
        'desync. See audit_findings/BUGS_FOUND_change_listener_*.md '
        'and the cross-flow audit for context.'
    )


def test_quit_app_calls_change_listener_stop(main_tree):
    """CF-1: production shutdown path MUST stop the change_listener
    cooperatively so the listener thread exits cleanly before RPC
    teardown."""
    func = _find_function(main_tree, '_quit_app')
    assert _function_calls_change_listener(func, 'stop'), (
        'CF-1 regression: main._quit_app() does not call '
        'change_listener.stop(). The daemon thread will be killed by '
        'process exit instead of cooperative shutdown — bad UX, '
        'inconsistent with other modules (api_client.signal_shutdown, '
        'scheduler.stop, etc.).'
    )


def test_change_listener_start_is_inside_client_branch(main_tree):
    """CF-1: change_listener.start() MUST be guarded by
    ``APP_ROLE == 'client'`` — server / standalone modes do not have
    a remote /changes endpoint to poll."""
    func = _find_function(main_tree, '_setup_background')
    # Walk the AST, find the change_listener.start() call, then walk
    # its parent chain to verify it lives inside an If whose test
    # references APP_ROLE.
    parent_map: dict = {}
    for node in ast.walk(func):
        for child in ast.iter_child_nodes(node):
            parent_map[id(child)] = node

    start_call = None
    for node in ast.walk(func):
        if isinstance(node, ast.Call):
            t = node.func
            if (isinstance(t, ast.Attribute) and t.attr == 'start'
                    and isinstance(t.value, ast.Name)
                    and t.value.id == 'change_listener'):
                start_call = node
                break
    assert start_call is not None, 'start() call not found in _setup_background'

    # Walk up parents looking for an `if APP_ROLE == 'client'` guard.
    cursor = parent_map.get(id(start_call))
    found_client_guard = False
    while cursor is not None:
        if isinstance(cursor, ast.If):
            # Check if test is `APP_ROLE == 'client'`
            test = cursor.test
            if isinstance(test, ast.Compare):
                left = test.left
                if (isinstance(left, ast.Name) and left.id == 'APP_ROLE'
                        and any(isinstance(c, ast.Constant) and c.value == 'client'
                                for c in test.comparators)):
                    found_client_guard = True
                    break
        cursor = parent_map.get(id(cursor))

    assert found_client_guard, (
        'CF-1 regression: change_listener.start() is not inside an '
        '``if APP_ROLE == "client":`` block. The listener has no '
        'meaning outside client mode — running it on the server PC '
        'would be a self-poll loop.'
    )


def test_change_listener_stop_is_inside_client_branch(main_tree):
    """CF-1: change_listener.stop() MUST be guarded by
    ``APP_ROLE == 'client'`` to mirror the start guard."""
    func = _find_function(main_tree, '_quit_app')
    parent_map: dict = {}
    for node in ast.walk(func):
        for child in ast.iter_child_nodes(node):
            parent_map[id(child)] = node

    stop_call = None
    for node in ast.walk(func):
        if isinstance(node, ast.Call):
            t = node.func
            if (isinstance(t, ast.Attribute) and t.attr == 'stop'
                    and isinstance(t.value, ast.Name)
                    and t.value.id == 'change_listener'):
                stop_call = node
                break
    assert stop_call is not None, 'stop() call not found in _quit_app'

    cursor = parent_map.get(id(stop_call))
    found_client_guard = False
    while cursor is not None:
        if isinstance(cursor, ast.If):
            test = cursor.test
            if isinstance(test, ast.Compare):
                left = test.left
                if (isinstance(left, ast.Name) and left.id == 'APP_ROLE'
                        and any(isinstance(c, ast.Constant) and c.value == 'client'
                                for c in test.comparators)):
                    found_client_guard = True
                    break
        cursor = parent_map.get(id(cursor))

    assert found_client_guard, (
        'CF-1 regression: change_listener.stop() is not inside an '
        '``if APP_ROLE == "client":`` block.'
    )

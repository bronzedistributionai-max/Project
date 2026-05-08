"""Tests for ``configuration.firstrun.FirstRunFlow`` state machine."""

from __future__ import annotations

import pytest

from configuration.errors import ConfigError
from configuration.firstrun import FirstRunFlow, FirstRunState
from configuration.models import LocalMachineConfig
from configuration.role import Role, get_default_role_profile_registry
from configuration.stores import LocalMachineConfigStore

# -------------------------------------------------------------------- #
# Detection
# -------------------------------------------------------------------- #


def test_detect_state_missing_file_returns_not_started(tmp_path):
    store = LocalMachineConfigStore(tmp_path / 'local_config.json')
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
    )
    assert flow.detect_state() is FirstRunState.NOT_STARTED


def test_detect_state_completed_file_returns_completed(tmp_path):
    store = LocalMachineConfigStore(tmp_path / 'local_config.json')
    cfg = LocalMachineConfig(role=Role.STANDALONE, first_run_completed=True)
    store.save(cfg)
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
    )
    assert flow.detect_state() is FirstRunState.COMPLETED


def test_detect_state_partial_file_returns_not_started(tmp_path):
    store = LocalMachineConfigStore(tmp_path / 'local_config.json')
    cfg = LocalMachineConfig(role=Role.SERVER, first_run_completed=False)
    store.save(cfg)
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
    )
    assert flow.detect_state() is FirstRunState.NOT_STARTED


def test_detect_state_corrupt_file_returns_not_started(tmp_path):
    """Corrupt file → re-trigger first-run."""
    path = tmp_path / 'local_config.json'
    path.write_text('{ corrupt json', encoding='utf-8')
    store = LocalMachineConfigStore(path)
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
    )
    assert flow.detect_state() is FirstRunState.NOT_STARTED


# -------------------------------------------------------------------- #
# Begin / submit / complete happy path
# -------------------------------------------------------------------- #


def test_begin_then_submit_then_completed(tmp_path):
    store = LocalMachineConfigStore(tmp_path / 'local_config.json')
    secrets_persisted: dict[str, str] = {}
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
        secret_setter=lambda key, value: secrets_persisted.update({key: value}),
    )
    assert flow.detect_state() is FirstRunState.NOT_STARTED
    flow.begin()
    assert flow.state is FirstRunState.IN_PROGRESS

    cfg = LocalMachineConfig(role=Role.STANDALONE, database_host='db.local')
    flow.submit(
        cfg,
        secrets_to_persist={'database.password': 's3cret-pw-32+chars-xxxxxxxxxxxxx'},
    )
    assert flow.state is FirstRunState.COMPLETED
    assert secrets_persisted == {'database.password': 's3cret-pw-32+chars-xxxxxxxxxxxxx'}

    # Saved file has first_run_completed=True.
    saved = store.load()
    assert saved.first_run_completed is True


def test_begin_invalid_state_transition_raises(tmp_path):
    store = LocalMachineConfigStore(tmp_path / 'local_config.json')
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
    )
    flow.begin()
    with pytest.raises(ConfigError):
        flow.begin()  # already IN_PROGRESS


# -------------------------------------------------------------------- #
# Cancellation
# -------------------------------------------------------------------- #


def test_cancel_from_in_progress(tmp_path):
    store = LocalMachineConfigStore(tmp_path / 'local_config.json')
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
    )
    flow.begin()
    flow.cancel()
    assert flow.state is FirstRunState.CANCELLED
    # No config persisted.
    assert not store.exists


def test_cancel_from_invalid_state_raises(tmp_path):
    store = LocalMachineConfigStore(tmp_path / 'local_config.json')
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
    )
    with pytest.raises(ConfigError):
        flow.cancel()  # NOT_STARTED → cannot cancel


# -------------------------------------------------------------------- #
# Failure path + reset_for_retry
# -------------------------------------------------------------------- #


def test_submit_validation_failure_transitions_to_failed(tmp_path):
    """Server role missing required server.bind_host → validation fails."""
    store = LocalMachineConfigStore(tmp_path / 'local_config.json')
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
    )
    flow.begin()
    cfg = LocalMachineConfig(
        role=Role.SERVER,
        server_bind_host=None,  # missing required
        server_bind_port=None,
    )
    with pytest.raises(ConfigError):
        flow.submit(cfg)
    assert flow.state is FirstRunState.FAILED


def test_reset_for_retry_from_failed(tmp_path):
    store = LocalMachineConfigStore(tmp_path / 'local_config.json')
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
    )
    flow.begin()
    cfg = LocalMachineConfig(role=Role.SERVER, server_bind_host=None, server_bind_port=None)
    with pytest.raises(ConfigError):
        flow.submit(cfg)
    assert flow.state is FirstRunState.FAILED

    flow.reset_for_retry()
    assert flow.state is FirstRunState.NOT_STARTED


def test_reset_for_retry_from_invalid_state_raises(tmp_path):
    store = LocalMachineConfigStore(tmp_path / 'local_config.json')
    flow = FirstRunFlow(
        store=store,
        role_profile_registry=get_default_role_profile_registry(),
    )
    with pytest.raises(ConfigError):
        flow.reset_for_retry()  # NOT_STARTED → cannot reset


# -------------------------------------------------------------------- #
# No late-wizard restart (MAIN-11 retired)
# -------------------------------------------------------------------- #


def test_no_subprocess_restart_in_flow():
    """Per Phase 2 D-24: the flow MUST NOT call os.execvp / subprocess /
    sys.modules monkey-patch. This test parses the module's AST to verify
    no forbidden function calls exist (docstrings allowed).
    """
    import ast
    import inspect

    import configuration.firstrun.first_run_flow as ffr

    tree = ast.parse(inspect.getsource(ffr))

    forbidden_attr_calls = {
        ('os', 'execvp'),
        ('os', 'execv'),
        ('os', 'execve'),
        ('subprocess', 'Popen'),
        ('subprocess', 'run'),
        ('subprocess', 'call'),
    }

    findings: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            target = node.func
            if isinstance(target.value, ast.Name):
                pair = (target.value.id, target.attr)
                if pair in forbidden_attr_calls:
                    findings.append(f'{pair[0]}.{pair[1]}()')
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute):
            attr = node.value
            if (
                isinstance(attr.value, ast.Name)
                and attr.value.id == 'sys'
                and attr.attr == 'modules'
            ):
                findings.append('sys.modules[...]')

    assert not findings, f'forbidden subprocess/restart/sys.modules patterns: {findings}'

"""2026-04-24 — post-audit invariant tests.

Elevates four implicit rules (one per F-class this audit exposed)
into executable invariants. Each instance-level regression test for
F-015 / F-023 / F-024 / F-026 protects one scenario; the invariants
below protect the CLASS — a new mutator / new RPC surface / new
attachment channel / new role-change path added under a different
name can no longer silently violate the same rule.

Invariants enforced here:

    1. F-026 class: every RPC-callable function that acquires
       ``write_lock`` is classified as a WRITE in ``server/rpc_app``.
    2. F-015 class: ``column_meta_db.set_essential_role`` is the
       only function that mutates ``essential_role`` to a non-NULL
       value, and it calls ``rebuild_dynamic_indexes``.
    3. F-023 class: every file-path kwarg the server reads through
       ``case_service.{create,update}_case`` is staged by
       ``api_client._stage_file_specs`` and restored by
       ``api_client._restore_file_specs``.
    4. F-024 class: the ``api_client.call`` finally-block cleanup
       policy matches a documented exception-classification matrix.
    5. F-002 class: every registered config-writer refuses to
       overwrite a malformed existing target — the destructive
       "read → fallback-to-empty → overwrite" composition is
       fail-closed at the write boundary.
    6. FB class (cache → stale → overwrite): every registered
       cache-owning module has a documented invalidation contract,
       and every writer that mutates the underlying state either
       invokes the invalidator, bumps the generation counter, or
       is on an explicit "safe to skip" allowlist.

A failing invariant is BY DESIGN a signal that the invariant (not
the code) needs revision: add the new function to the approved
list, extend the stager, extend the matrix. The tests fail loud on
silent drift.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ═══════════════════════════════════════════════════════════════════════
# Shared helpers
# ═══════════════════════════════════════════════════════════════════════

def _defined_in(module, name: str, obj) -> bool:
    """True iff ``obj`` is defined in ``module`` (not re-imported)."""
    try:
        return getattr(obj, '__module__', None) == module.__name__
    except Exception:
        return False


def _safe_source(obj) -> str | None:
    try:
        return inspect.getsource(obj)
    except (OSError, TypeError):
        return None


# ─── File-backed source readers ────────────────────────────────────────
# ``inspect.getsource(module_or_attr)`` is the natural way to get source,
# BUT it's vulnerable to test pollution: if an earlier test in the
# session replaces ``sys.modules['modules.column_meta_db']`` with a
# client-mode proxy object (or patches individual attributes to _proxy
# wrappers), ``inspect.getsource`` returns the PROXY's source — not the
# real function. The F-015 invariant regressed silently in the full
# suite for exactly this reason: ``inspect.getsource(column_meta_db
# .set_essential_role)`` returned ``def _proxy(*args, **kwargs): ...``
# and the string check for 'rebuild_dynamic_indexes' failed.
#
# These helpers bypass ``sys.modules`` entirely and read the ``.py``
# file from disk. Invariants that read source MUST go through here.

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _module_file_source(dotted_path: str) -> str:
    """Return the on-disk source of a module given its dotted path
    (e.g. ``'modules.column_meta_db'``). Independent of ``sys.modules``,
    so test pollution (client-mode proxy swaps, monkey-patched module
    attributes) cannot corrupt the result."""
    rel = Path(*dotted_path.split('.')).with_suffix('.py')
    file_path = _REPO_ROOT / rel
    if not file_path.is_file():
        pkg_init = (_REPO_ROOT / Path(*dotted_path.split('.')) / '__init__.py')
        if pkg_init.is_file():
            file_path = pkg_init
        else:
            raise FileNotFoundError(
                f'Could not locate source file for {dotted_path!r}; '
                f'tried {file_path} and {pkg_init}.'
            )
    return file_path.read_text(encoding='utf-8')


def _function_source_from_file(dotted_path: str, fn_name: str) -> str:
    """Return the source text of a single function, read from the
    on-disk module file. Matches top-level ``def``/``async def`` nodes;
    nested functions with the same name won't collide because we use
    the top-level body of the module's AST.

    Raises ``LookupError`` if the function isn't found on disk — a
    genuinely broken invariant should fail loudly, not silently pass."""
    src = _module_file_source(dotted_path)
    tree = ast.parse(src)
    lines = src.splitlines()
    for node in tree.body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == fn_name
        ):
            start = node.lineno - 1
            end = node.end_lineno
            return '\n'.join(lines[start:end])
    raise LookupError(
        f'Function {fn_name!r} not found at top level of {dotted_path!r}. '
        f'If it was renamed or nested, update the invariant.'
    )


# ═══════════════════════════════════════════════════════════════════════
# INVARIANT 1 — F-026 class
#
# Rule: every function on the RPC allowlist union that acquires
# ``write_lock`` must be in ``server.rpc_app.WRITE_FUNCTIONS``. The
# dispatcher's fast-fail / ImportBusy / write-gate logic keys off
# this classification (rpc_app.py line ~2022); a misclassified
# mutator bypasses the gate and can hang behind a long import until
# the client times out — the exact F-026 failure mode.
# ═══════════════════════════════════════════════════════════════════════

def _uses_write_lock_directly_on_disk(module_dotted: str, fn_name: str) -> bool:
    """AST-level check: the top-level function ``fn_name`` in
    ``module_dotted`` (read from disk, immune to sys.modules swaps)
    contains ``with write_lock:`` in its body.

    Returns False if the function isn't found — a missing function is
    a registry-drift issue, not a classification violation.
    """
    try:
        src = _module_file_source(module_dotted)
    except FileNotFoundError:
        return False
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return False

    target = None
    for node in tree.body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == fn_name
        ):
            target = node
            break
    if target is None:
        return False

    for node in ast.walk(target):
        if isinstance(node, ast.With):
            for item in node.items:
                ctx = item.context_expr
                if isinstance(ctx, ast.Name) and ctx.id == 'write_lock':
                    return True
    return False


def _top_level_function_names(module_dotted: str) -> set[str]:
    """Return the names of top-level ``def``/``async def`` in the
    source file on disk — bypasses ``sys.modules`` attribute patches."""
    try:
        src = _module_file_source(module_dotted)
    except FileNotFoundError:
        return set()
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return set()
    return {
        node.name for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _rpc_callable(rpc_app, module_name: str, fn_name: str) -> bool:
    reads = rpc_app.READ_FUNCTIONS.get(module_name, set())
    writes = rpc_app.WRITE_FUNCTIONS.get(module_name, set())
    return fn_name in reads or fn_name in writes


def _classified_write(rpc_app, module_name: str, fn_name: str) -> bool:
    return fn_name in rpc_app.WRITE_FUNCTIONS.get(module_name, set())


def test_invariant_F026_every_rpc_callable_write_locked_function_is_classified_write():
    """F-026 class invariant: the dispatcher keys the write-gate on
    ``is_write_function``. Any RPC-callable function that internally
    acquires ``write_lock`` must sit in WRITE_FUNCTIONS so the gate
    engages. This test walks every whitelisted module, finds
    functions with ``with write_lock:`` at the AST level, and
    reports any that are exposed as reads instead of writes.

    Would have caught F-026 pre-fix: ``undelete_case``,
    ``undelete_cases_batch``, ``purge_old_deletions`` were all in
    ``READ_FUNCTIONS["cases_db"]`` despite each containing
    ``with write_lock:`` + ``BEGIN IMMEDIATE`` + ``UPDATE`` /
    ``DELETE``.
    """
    from server import rpc_app

    violations: list[str] = []
    for module_name in rpc_app.WHITELISTED_MODULES:
        dotted = f'modules.{module_name}'
        # Enumerate functions from the file on disk — the runtime module
        # may have proxies swapped in by client-mode tests, which would
        # silently under-report violations (proxies don't acquire
        # ``write_lock``, so ``_uses_write_lock_directly`` would say No).
        fn_names = _top_level_function_names(dotted)
        for fn_name in fn_names:
            # Private helpers are not on the allowlist by convention —
            # skip them. (The two curated exceptions, _invalidate_cache
            # and _refresh_thresholds_cache, do not take write_lock.)
            if fn_name.startswith('_'):
                continue
            if not _rpc_callable(rpc_app, module_name, fn_name):
                continue
            if _uses_write_lock_directly_on_disk(dotted, fn_name):
                if not _classified_write(rpc_app, module_name, fn_name):
                    violations.append(f'{module_name}.{fn_name}')

    assert not violations, (
        'F-026 invariant broken: the following RPC-callable functions '
        'acquire write_lock but are classified as READS. The dispatcher '
        'will skip the ImportBusy fast-fail for them and they can block '
        "on write_lock behind a long import until the client's 60 s "
        'DEFAULT_TIMEOUT. Move each to WRITE_FUNCTIONS in '
        'server/rpc_app.py:\n  - '
        + '\n  - '.join(sorted(violations))
    )


# ═══════════════════════════════════════════════════════════════════════
# INVARIANT 2 — F-015 class
#
# Rule: the ONLY function in ``column_meta_db`` that writes a
# non-NULL value to ``essential_role`` is ``set_essential_role``,
# and it calls ``rebuild_dynamic_indexes``. Any new role-writing
# function must either delegate to ``set_essential_role`` OR be
# explicitly added to the approved set AND invoke the rebuild — in
# which case the test fails and forces the developer to update
# _APPROVED_ROLE_WRITERS here, which is a legitimate signal that
# the invariant needs revision.
# ═══════════════════════════════════════════════════════════════════════

# The functions permitted to write a non-NULL value to ``essential_role``.
# Adding to this set is OK but requires the reviewer to confirm the
# new function also calls rebuild_dynamic_indexes (or equivalent).
_APPROVED_ESSENTIAL_ROLE_WRITERS: frozenset[str] = frozenset({
    'set_essential_role',
})


# Pattern 1: ``SET essential_role = <non-NULL>``
# Negative lookahead excludes ``SET essential_role = NULL`` which is a
# legitimate clear (no role in effect, no rebuild needed).
_SET_ROLE_NONNULL = re.compile(
    r'SET\s+essential_role\s*=\s*(?!NULL\b)\S',
    re.IGNORECASE,
)

# Pattern 2: ``INSERT INTO column_meta (..., essential_role, ...)`` whose
# VALUES clause does NOT contain NULL. The F-015 pre-fix bug matched
# this pattern — the role column was parameterized with the incoming
# role, bypassing the rebuild. Post-fix the value is hardcoded NULL
# so the VALUES clause explicitly contains the string 'NULL'.
#
# The ``[\s\'\"]*`` fragments tolerate Python adjacent-string-literal
# concatenation artifacts like ``') '\n        'VALUES`` — the Python
# source contains quote characters between the column-list close-paren
# and the VALUES keyword, even though at runtime the string is a
# single contiguous SQL statement.
_INSERT_ROLE_NONNULL = re.compile(
    r'INSERT\s+INTO\s+column_meta[^)]*essential_role[^)]*\)'
    r'[\s\'\"]*VALUES[\s\'\"]*\(([^)]*)\)',
    re.IGNORECASE | re.DOTALL,
)


def test_invariant_F015_only_approved_functions_write_non_null_essential_role():
    """F-015 class invariant: role changes must funnel through
    ``set_essential_role`` so ``rebuild_dynamic_indexes`` runs.

    Would have caught F-015 pre-fix: ``_add_column_locked`` had
    ``INSERT INTO column_meta(..., essential_role, ...) VALUES(..., ?, ...)``
    where the role parameter was the caller-supplied value — a
    non-NULL write path that bypassed rebuild_dynamic_indexes. The
    INSERT regex would match and VALUES-contains-NULL would be
    False, adding ``_add_column_locked`` to violators.
    """
    # Read from disk, not ``inspect.getsource(column_meta_db)``: a
    # client-mode test earlier in the session can swap the module for
    # a proxy object, at which point ``inspect.getsource`` either
    # raises TypeError (proxy isn't a module) or returns proxy source.
    src = _module_file_source('modules.column_meta_db')
    tree = ast.parse(src)
    src_lines = src.splitlines()

    def fn_body_source(node: ast.AST) -> str:
        # Inclusive line range covers decorators+def+body.
        start = node.lineno - 1  # type: ignore[attr-defined]
        end = node.end_lineno  # type: ignore[attr-defined]
        return '\n'.join(src_lines[start:end])

    violators: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = fn_body_source(node)

        if _SET_ROLE_NONNULL.search(body):
            violators.add(node.name)
            continue

        for m in _INSERT_ROLE_NONNULL.finditer(body):
            values_clause = m.group(1)
            # A literal 'NULL' anywhere in VALUES is our "explicitly
            # clearing" signal. The F-015 pre-fix VALUES had no NULL.
            if not re.search(r'\bNULL\b', values_clause, re.IGNORECASE):
                violators.add(node.name)
                break

    unapproved = violators - _APPROVED_ESSENTIAL_ROLE_WRITERS
    assert not unapproved, (
        'F-015 invariant broken: the following column_meta_db functions '
        'write a non-NULL value to essential_role but are not in the '
        f'approved writer set {sorted(_APPROVED_ESSENTIAL_ROLE_WRITERS)}. '
        'Either delegate the role change to set_essential_role (so '
        'rebuild_dynamic_indexes runs) OR add the function to '
        '_APPROVED_ESSENTIAL_ROLE_WRITERS in this test AND ensure the '
        'new function calls rebuild_dynamic_indexes internally:\n  - '
        + '\n  - '.join(sorted(unapproved))
    )


def test_invariant_F015_set_essential_role_calls_rebuild_dynamic_indexes():
    """Companion to the invariant above: the one approved writer
    MUST call ``rebuild_dynamic_indexes``. Otherwise the entire
    funnel is pointless."""
    # Read from the source file, not the runtime attribute — client-
    # mode tests replace module attrs with ``_proxy`` wrappers whose
    # source is ``def _proxy(*args, **kwargs): ...`` and has no trace
    # of rebuild_dynamic_indexes. Observed in full-suite runs: this
    # exact invariant regressed silently because the proxy's source
    # contained neither 'rebuild_dynamic_indexes' nor the real body.
    src = _function_source_from_file(
        'modules.column_meta_db', 'set_essential_role',
    )
    assert 'rebuild_dynamic_indexes' in src, (
        'F-015 invariant broken: set_essential_role no longer calls '
        'rebuild_dynamic_indexes. Every role change now silently skips '
        'the index rebuild — F-015 has regressed at the source.'
    )


# ═══════════════════════════════════════════════════════════════════════
# INVARIANT 3 — F-023 class
#
# Rule: every kwarg of ``case_service.{create,update}_case`` that
# can carry client-local file paths is (a) staged by
# ``api_client._stage_file_specs`` before _post_rpc, and (b)
# restored by ``api_client._restore_file_specs`` after.
#
# Concrete list today: ``file_specs`` + ``general_files``. Adding a
# third path-carrying kwarg requires updating this list AND the
# stager/restorer; the tests force the three-way consistency.
# ═══════════════════════════════════════════════════════════════════════

_PATH_CARRYING_KWARGS: frozenset[str] = frozenset({
    'file_specs',
    'general_files',
})


def test_invariant_F023_stage_file_specs_handles_every_path_carrying_kwarg():
    """F-023 class invariant: the stager walks every kwarg that can
    carry a client-local path. Pre-fix ``_stage_file_specs`` only
    read ``kwargs['file_specs']`` — ``general_files`` went to the
    server as raw ``C:\\Users\\...\\X`` paths and failed on the
    server's own disk. This test asserts every registered
    path-carrying kwarg appears in the stager's source.
    """
    src = _function_source_from_file(
        'modules.api_client', '_stage_file_specs',
    )
    for kw in _PATH_CARRYING_KWARGS:
        assert f'kwargs.get("{kw}")' in src or f"kwargs.get('{kw}')" in src, (
            f'F-023 invariant broken: _stage_file_specs does not read '
            f'kwargs[{kw!r}]. A client-local path in that kwarg will '
            f'reach the server as a raw path and fail. Extend the '
            f'stager to cover this channel.'
        )


def test_invariant_F023_restore_file_specs_handles_every_path_carrying_kwarg():
    """F-023 companion: the restorer must reverse the mutation on
    every channel the stager touches, otherwise the caller's
    kwargs outlive the call holding server-local paths.
    """
    src = _function_source_from_file(
        'modules.api_client', '_restore_file_specs',
    )
    for kw in _PATH_CARRYING_KWARGS:
        assert f'kwargs.get("{kw}")' in src or f"kwargs.get('{kw}')" in src, (
            f'F-023 invariant broken: _restore_file_specs does not '
            f'reverse the mutation on kwargs[{kw!r}]. The caller\'s '
            f'object will keep the server-local path after the call.'
        )


def test_invariant_F023_case_service_signatures_match_path_kwargs():
    """Forces the three-way consistency: every kwarg in the audited
    list MUST be a real parameter of both create_case AND update_case.
    If someone renames a kwarg in case_service without updating this
    list, the test fires; if someone adds a new path-carrying kwarg
    without adding it here, invariants 3a/3b fire."""
    from modules import case_service

    for fn in (case_service.create_case, case_service.update_case):
        sig = inspect.signature(fn)
        for kw in _PATH_CARRYING_KWARGS:
            assert kw in sig.parameters, (
                f'F-023 invariant broken: {kw!r} is in '
                f'_PATH_CARRYING_KWARGS but is not a parameter of '
                f'{fn.__qualname__}. Either rename the constant or '
                f'restore the kwarg in the service signature.'
            )


# ═══════════════════════════════════════════════════════════════════════
# INVARIANT 4 — F-024 class (+ F-022 interaction)
#
# Rule: the exception-classification matrix inside ``api_client.call``
# is documented below and tested end-to-end. Any future change to
# the finally block must keep the matrix satisfied — the test
# parametrises every row.
#
#    Failure class                     cleanup   cancel_import
#    ─────────────────────────────────────────────────────────
#    success / error-envelope         YES       NO (_rpc_completed)
#    pre-send transport error         YES       YES (if session)
#    post-send transport error        NO        YES (if session)
#    non-RequestException exception   YES       YES (if session)
#
# Tests split into two parametrizations: one for
# case_service.create_case (no session → only cleanup branch),
# one for import_writer.write (session present → both branches).
# ═══════════════════════════════════════════════════════════════════════

@pytest.fixture
def _matrix_fixture(monkeypatch):
    """Common stubs for the policy matrix. Records call order so
    each row can assert cleanup, cancel, and their ordering."""
    from modules import api_client

    events: list[str] = []
    fake_sid = 'SID-MATRIX'
    pairs = [('C:/client/f.pdf', 'STAGED::C:/client/f.pdf')]

    def _fake_stage(kwargs):
        specs = kwargs.get('file_specs') or []
        for spec in specs:
            spec.src_path = pairs[0][1]
        gf = kwargs.get('general_files')
        if gf:
            for i in range(len(gf)):
                gf[i] = pairs[0][1]
        return list(pairs) if (specs or gf) else []

    def _fake_cleanup(received_pairs):
        if received_pairs:
            events.append('cleanup')

    def _fake_restore(*a, **k):
        pass

    def _fake_start(kwargs):
        kwargs['__session_id__'] = fake_sid
        events.append('start')
        return {'sid': fake_sid, 'stop_flag': None, 'thread': None}

    def _fake_stop(handle):
        events.append('stop')

    def _fake_cancel(sid):
        events.append('cancel')
        return True

    monkeypatch.setattr(api_client, '_stage_file_specs', _fake_stage)
    monkeypatch.setattr(api_client, '_cleanup_staged', _fake_cleanup)
    monkeypatch.setattr(api_client, '_restore_file_specs', _fake_restore)
    monkeypatch.setattr(api_client, '_start_import_session', _fake_start)
    monkeypatch.setattr(api_client, '_stop_import_session', _fake_stop)
    monkeypatch.setattr(api_client, 'cancel_import', _fake_cancel)
    monkeypatch.setattr(api_client, '_dispatch_enabled', True)
    monkeypatch.setattr(api_client, '_maybe_inject_scope', lambda *a, **k: None)
    monkeypatch.setattr(api_client, '_maybe_inject_query_limit', lambda *a, **k: None)

    return SimpleNamespace(api_client=api_client, events=events, fake_sid=fake_sid)


# ── Case service matrix (no session → cancel_import never fires) ──────

_CASE_SERVICE_MATRIX = [
    # (label, raises, expect_cleanup)
    ('success',             None,                                               True),
    ('pre_send_connect_timeout',   requests.ConnectTimeout('timed out'),        True),
    ('pre_send_refused',    requests.ConnectionError('connection refused'),     True),
    ('post_send_read_timeout',     requests.ReadTimeout('read timed out'),      False),
    ('post_send_reset',     requests.ConnectionError('Connection reset by peer'), False),
    ('non_transport_runtime',      RuntimeError('unexpected server-side error'), True),
]


@pytest.mark.parametrize('label,raises,expect_cleanup', _CASE_SERVICE_MATRIX)
def test_invariant_F024_case_service_cleanup_matrix(
    _matrix_fixture, label, raises, expect_cleanup,
):
    """F-024 invariant: cleanup fires unless post-send transport
    failure. For case_service (no import session) cancel_import
    never fires regardless of outcome."""
    ns = _matrix_fixture

    def _post_rpc_fake(payload, timeout, *, qualified=None, **kw):
        if raises is None:
            return {'result': {'case_id': 1, 'version': 1}}
        raise raises

    with patch.object(ns.api_client, '_post_rpc', side_effect=_post_rpc_fake):
        # SimpleNamespace spec so _fake_stage mutates its src_path.
        specs = [SimpleNamespace(src_path='C:/client/f.pdf', kind='attachment')]
        if raises is None:
            ns.api_client.call(
                'case_service', 'create_case',
                fields={'mark_text': 'X'},
                file_specs=specs,
            )
        else:
            with pytest.raises(type(raises)):
                ns.api_client.call(
                    'case_service', 'create_case',
                    fields={'mark_text': 'X'},
                    file_specs=specs,
                )

    if expect_cleanup:
        assert 'cleanup' in ns.events, (
            f'F-024 invariant broken for {label!r}: cleanup did NOT run '
            f'but the matrix says it should. Events: {ns.events}'
        )
    else:
        assert 'cleanup' not in ns.events, (
            f'F-024 invariant broken for {label!r}: cleanup RAN but the '
            f'matrix says it should be skipped (staged file is racing a '
            f'possibly in-flight server copy). Events: {ns.events}'
        )
    # case_service calls never start a session → no cancel_import.
    assert 'cancel' not in ns.events, (
        f'F-024 invariant broken for {label!r}: cancel_import fired '
        f'on a case_service call (no session reserved). Events: {ns.events}'
    )


# ── Import writer matrix (session → cancel_import fires on failure) ──
#
# Note: ``import_writer.write`` does NOT accept ``file_specs`` or
# ``general_files`` — it streams a pre-built ImportReport. The
# ``_stage_file_specs`` proxy is keyed on
# ``{"case_service.create_case", "case_service.update_case"}`` and
# never runs for import_writer. So this matrix validates the F-022
# cancel policy only; the F-024 cleanup policy is exercised by the
# case_service matrix above.

_IMPORT_WRITER_CANCEL_MATRIX = [
    # (label, raises, expect_cancel)
    ('success',                     None,                                                  False),
    ('pre_send_connect_timeout',    requests.ConnectTimeout('timed out'),                  True),
    ('pre_send_refused',            requests.ConnectionError('connection refused'),        True),
    ('post_send_read_timeout',      requests.ReadTimeout('read timed out'),                True),
    ('post_send_reset',             requests.ConnectionError('Connection reset by peer'),  True),
    ('non_transport_runtime',       RuntimeError('unexpected server-side error'),          True),
]


@pytest.mark.parametrize(
    'label,raises,expect_cancel', _IMPORT_WRITER_CANCEL_MATRIX,
)
def test_invariant_F022_import_writer_cancel_matrix(
    _matrix_fixture, label, raises, expect_cancel,
):
    """F-022 invariant matrix for ``import_writer.write``: the
    finally block fires a best-effort cancel_import when
    ``_rpc_completed`` is False. On the success path the server
    handler already completed — no cancel.

    This matrix is separate from the case_service cleanup matrix
    above because import_writer doesn't accept file_specs and its
    staging path is a no-op; the cleanup policy only matters for
    case_service saves."""
    ns = _matrix_fixture

    def _post_rpc_fake(payload, timeout, *, qualified=None, **kw):
        if raises is None:
            return {'result': {'inserted': 0}}
        raise raises

    with patch.object(ns.api_client, '_post_rpc', side_effect=_post_rpc_fake):
        if raises is None:
            ns.api_client.call(
                'import_writer', 'write',
                report=SimpleNamespace(new=[], duplicate=[]),
                on_duplicate='skip', scope='trademarks',
            )
        else:
            with pytest.raises(type(raises)):
                ns.api_client.call(
                    'import_writer', 'write',
                    report=SimpleNamespace(new=[], duplicate=[]),
                    on_duplicate='skip', scope='trademarks',
                )

    if expect_cancel:
        assert 'cancel' in ns.events, (
            f'F-022 invariant broken for {label!r}: cancel_import did '
            f'NOT fire. The server-side import may continue until the '
            f'60 s abandonment sweep. Events: {ns.events}'
        )
        # Order: cancel BEFORE stop.
        assert ns.events.index('cancel') < ns.events.index('stop'), (
            f'F-022 invariant broken for {label!r}: cancel fired AFTER '
            f'stop. The local poller is gone by then. Events: {ns.events}'
        )
    else:
        assert 'cancel' not in ns.events, (
            f'F-022 invariant broken for {label!r}: cancel_import fired '
            f'on a path where the server handler already completed. '
            f'Events: {ns.events}'
        )


# ═══════════════════════════════════════════════════════════════════════
# INVARIANT 5 — F-002 class
#
# Rule: every registered disk-backed-config WRITER must refuse to
# overwrite a malformed existing target. The destructive composition
# is "read file → on parse failure fall back to {} → merge updates →
# replace file atomically". Each layer looks defensive in isolation;
# together they destroy user configuration on the next write tick
# after any corruption.
#
# This invariant is REGISTRY-based. Adding a new config file + writer
# requires registering it here; the test then mechanically proves the
# writer is fail-closed on both (a) unparseable JSON and (b) non-dict
# root. If an existing writer is accidentally changed to silent-
# recovery semantics, the test fires.
#
# Today's registry: two entries. Tomorrow's additions register here.
# ═══════════════════════════════════════════════════════════════════════

# Each row: (label, module path, writer-callable name, expected-
# exception-type name, how-to-invoke-with-minimal-args).
#
# ``writer`` is called after seeding the config path with malformed
# content; the assertion is that it raises ``expected_exc`` AND leaves
# the malformed bytes untouched on disk.
_CONFIG_WRITER_REGISTRY = [
    (
        'app_config.update_atomic',
        'utils.app_config',
        'update_atomic',
        'CONFIG_PATH',
        'ConfigError',
        lambda mod: mod.update_atomic(
            {'tls_fingerprint': 'aa:bb'}, skip_token_reencrypt=True,
        ),
    ),
    (
        'local_settings.set',
        'utils.local_settings',
        'set',
        'PATH',
        'LocalSettingsError',
        lambda mod: mod.set('theme', 'light'),
    ),
]


@pytest.mark.parametrize(
    'label,module_name,writer_name,path_attr,exc_name,invoke',
    _CONFIG_WRITER_REGISTRY,
)
def test_invariant_F002_config_writer_refuses_malformed_target(
    label, module_name, writer_name, path_attr, exc_name, invoke,
    monkeypatch, tmp_path,
):
    """F-002 class invariant: registered config writers must raise
    rather than silently overwrite a malformed existing target.

    Would have caught:
      * F-002 pre-fix ``app_config.update_atomic`` (wrote 3-key TLS
        file over malformed config losing role/token/host).
      * F-002-class pre-fix ``local_settings.set`` (overwrote
        multi-key preferences file with a one-key dict).

    Each row independently proves (a) raise, (b) original preserved.
    """
    mod = importlib.import_module(module_name)
    # Existence-check the writer by name so a future rename surfaces
    # here rather than inside the more opaque ``invoke`` closure.
    assert callable(getattr(mod, writer_name, None)), (
        f'{module_name}.{writer_name} missing or not callable — '
        f'registry is out of sync.'
    )

    # Redirect the module's canonical path at a temp file.
    cfg_path = tmp_path / 'cfg.json'
    monkeypatch.setattr(mod, path_attr, cfg_path)
    # Reset any module-level cache so the fresh redirect is honoured.
    for reset_name in ('invalidate_cache', 'reset_for_tests'):
        reset = getattr(mod, reset_name, None)
        if callable(reset):
            reset()

    malformed = '{ this is not parseable json'
    cfg_path.write_text(malformed, encoding='utf-8')

    exc_cls = getattr(mod, exc_name, None)
    assert exc_cls is not None, (
        f'{module_name}.{exc_name} not found — registry is out of sync '
        f'with the module.'
    )

    with pytest.raises(exc_cls):
        invoke(mod)

    preserved = cfg_path.read_text(encoding='utf-8')
    assert preserved == malformed, (
        f'F-002 invariant broken for {label!r}: malformed content was '
        f'overwritten by the writer. This is the exact destructive '
        f'composition F-002 named.\n'
        f'Original: {malformed!r}\nOn-disk: {preserved!r}'
    )


def test_invariant_F002_registry_covers_every_known_config_writer():
    """Companion guard: the registry above must cover every module
    whose role is "persist a disk-backed JSON config". Today that's
    two modules — ``utils.app_config`` and ``utils.local_settings``.
    If a third module is added with the same shape (e.g. a future
    ``utils.per_user_prefs``), this test is the forcing function to
    register it in the invariant so the F-002 class cannot reappear
    under a new name.

    The heuristic flags any file under ``utils/`` that declares a
    module-level ``PATH`` / ``CONFIG_PATH`` pointing at a ``.json``
    file AND defines a writer function. False positives are OK —
    they force the reviewer to either add the module to the registry
    or annotate why it's exempt.
    """
    # utils/ is a namespace package on this project (no __init__.py),
    # so we can't rely on ``_utils_pkg.__file__`` — walk the directory
    # directly from the repo root.
    utils_dir = Path(__file__).resolve().parents[1] / 'utils'
    registered = {row[1] for row in _CONFIG_WRITER_REGISTRY}

    # Intentional exemptions — modules that have a PATH/CONFIG_PATH
    # but are NOT read-modify-write config writers (pure readers,
    # path helpers, etc.). Add a short rationale when exempting.
    _EXEMPT = {
        'utils.helpers',   # Path constants only; no JSON I/O.
        'utils.logger',    # Log file path; writers rotate, not merge.
    }

    # Detection is tightened against post-audit critique: the previous
    # version only matched ``os.replace`` / ``write_text`` and would
    # miss a plain ``open(PATH, "w"); json.dump(...)`` writer. Now we
    # walk the AST for three write shapes:
    #   1. os.replace(tmp, target)
    #   2. path.write_text(...)
    #   3. open(..., "w")  — any mode containing 'w' (covers 'w', 'wt',
    #      'wb', 'w+').
    # Any module that has BOTH a module-level PATH/CONFIG_PATH pointing
    # at a .json file AND at least one of these write shapes is treated
    # as a config writer and must be registered or exempted.
    def _module_has_write_shape(tree: ast.AST) -> bool:
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            # os.replace(...)
            if (isinstance(fn, ast.Attribute) and fn.attr == 'replace'
                    and isinstance(fn.value, ast.Name) and fn.value.id == 'os'):
                return True
            # <path>.write_text(...)
            if isinstance(fn, ast.Attribute) and fn.attr == 'write_text':
                return True
            # open(path, "w")
            if ((isinstance(fn, ast.Name) and fn.id == 'open')
                    or (isinstance(fn, ast.Attribute) and fn.attr == 'open')):
                # Look for a string arg containing 'w' (mode).
                for arg in list(node.args) + [kw.value for kw in node.keywords]:
                    if (isinstance(arg, ast.Constant)
                            and isinstance(arg.value, str)
                            and 'w' in arg.value):
                        return True
        return False

    candidates: set[str] = set()
    for py_path in utils_dir.glob('*.py'):
        if py_path.name.startswith('_'):
            continue
        text = py_path.read_text(encoding='utf-8', errors='ignore')
        # Look for the shape: module-level PATH/CONFIG_PATH pointing at .json
        has_json_path = re.search(
            r'^(PATH|CONFIG_PATH)\s*[:=].*\.json',
            text, re.MULTILINE,
        )
        if not has_json_path:
            continue
        try:
            tree = ast.parse(text, filename=str(py_path))
        except SyntaxError:
            continue
        if not _module_has_write_shape(tree):
            continue
        mod_name = f'utils.{py_path.stem}'
        if mod_name in _EXEMPT:
            continue
        candidates.add(mod_name)

    unregistered = candidates - registered
    assert not unregistered, (
        'F-002 invariant: modules look like disk-backed JSON config '
        'writers but are not in _CONFIG_WRITER_REGISTRY. Either (a) '
        'register them so the fail-closed contract is enforced, or '
        '(b) add them to _EXEMPT with a short rationale:\n  - '
        + '\n  - '.join(sorted(unregistered))
    )


# ═══════════════════════════════════════════════════════════════════════
# INVARIANT 6 — FB class (cache → stale → overwrite)
#
# Rule: every module that owns a mutation-prone cache must document
# its invalidation contract. The Pattern B hunt surfaced two bugs:
#
#   * FB-001 — ``settings_db.insert_defaults`` didn't invalidate the
#     settings cache. A reader that queried a key before seeding
#     landed a ``None`` in the cache; after seeding, the DB had the
#     real default but the cache kept serving ``None``.
#
#   * FB-002 — ``file_manager.delete_case_folder`` deleted the
#     folder without invalidating the ``_known_case_folders`` cache.
#     Latent today (SQLite AUTOINCREMENT never reuses case_ids) but
#     would trip any future id-reuse path.
#
# This invariant is registry-based. Each entry pins:
#   1. The owning module
#   2. The cache's invalidator function name
#   3. The set of writer function names that MUST call the invalidator
#      (directly OR transitively via a delegation chain)
# ═══════════════════════════════════════════════════════════════════════

# Each row: (label, module_path, invalidator_name, writer_names).
# The test asserts that every writer either mentions the invalidator
# in its source OR delegates to a function that does.
_CACHE_WRITER_REGISTRY = [
    (
        'settings_db',
        'modules.settings_db',
        '_invalidate_cache',
        {'set_value', 'set_many', 'upsert', 'restore_defaults',
         'insert_defaults'},
    ),
    (
        'column_meta_db',
        'modules.column_meta_db',
        '_invalidate_cache',
        {
            # Public API:
            'add_column', 'rename_column', 'delete_column',
            'delete_non_essential_columns', 'set_essential_role',
            'reorder_columns', 'update_column_type', 'set_visibility',
            'refresh_cache',
            # Internals that write directly:
            '_add_column_locked', '_delete_column_locked',
        },
    ),
    (
        'file_manager',
        'modules.file_manager',
        'invalidate_case_folder_cache',
        {'delete_case_folder'},
    ),
]


@pytest.mark.parametrize(
    'label,module_name,invalidator,writer_names',
    _CACHE_WRITER_REGISTRY,
)
def test_invariant_FB_every_cache_writer_invalidates(
    label, module_name, invalidator, writer_names,
):
    """FB class invariant: every writer to a cached-state module must
    either (a) call the invalidator directly, or (b) delegate to a
    function within the same module that does.

    Would have caught FB-001 pre-fix (``insert_defaults`` didn't
    reference ``_invalidate_cache``) and FB-002 pre-fix
    (``delete_case_folder`` didn't reference
    ``invalidate_case_folder_cache``)."""
    # Read source from disk so client-mode proxy swaps in sys.modules
    # (observed to poison other inspect-based invariants during the
    # full-suite run) cannot mask violations here.
    mod_src = _module_file_source(module_name)
    tree = ast.parse(mod_src)

    # Build a map of function name → AST node so the delegation check
    # can look at real ``ast.Call`` targets instead of substring
    # matches. Earlier iterations of this invariant fell for a
    # false-positive where a function's docstring mentioned a sibling
    # writer by name — substring match then "proved" delegation that
    # wasn't happening.
    fn_nodes: dict[str, ast.AST] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_nodes[node.name] = node

    def _calls_named(outer: ast.AST, callee_name: str) -> bool:
        """True iff ``outer`` contains a call to a function identified
        exactly by ``callee_name``. Matches both bare ``foo(...)`` and
        ``self.foo(...)`` / ``mod.foo(...)`` attribute access."""
        for sub in ast.walk(outer):
            if not isinstance(sub, ast.Call):
                continue
            fn = sub.func
            if isinstance(fn, ast.Name) and fn.id == callee_name:
                return True
            if isinstance(fn, ast.Attribute) and fn.attr == callee_name:
                return True
        return False

    def _invokes_invalidator(outer: ast.AST) -> bool:
        """Direct call to the invalidator inside ``outer``'s body."""
        return _calls_named(outer, invalidator)

    violators: list[str] = []
    for name in writer_names:
        assert name in fn_nodes, (
            f'{module_name}.{name} not found — registry is out of sync.'
        )
        own_node = fn_nodes[name]
        if _invokes_invalidator(own_node):
            continue
        # Delegation: the writer must actually CALL a sibling function
        # (AST-level), and that sibling must itself invoke the
        # invalidator. Transitive-chain detection is limited to two
        # hops; deeper chains are intentional scope — maintainers
        # should keep the invalidation within one delegation step.
        delegates = False
        for other_name, other_node in fn_nodes.items():
            if other_name == name:
                continue
            if _calls_named(own_node, other_name) and _invokes_invalidator(other_node):
                delegates = True
                break
        if not delegates:
            violators.append(f'{module_name}.{name}')

    assert not violators, (
        f'FB invariant broken for {label!r}: the following writers do '
        f'not invoke ``{invalidator}`` — directly or via a one-hop '
        f'delegation to a sibling that does — so a cached value can '
        f'go stale silently after they mutate the underlying state:'
        f'\n  - ' + '\n  - '.join(sorted(violators))
    )


def test_invariant_FB_settings_db_insert_defaults_is_registered():
    """Specific guard for FB-001: ``settings_db.insert_defaults`` MUST
    be in the cache-writer registry with ``_invalidate_cache`` as its
    invalidator. Pre-fix it was silently missing; the cache-coverage
    parametrization catches that but this explicit assertion makes
    FB-001 visible in test output as its own named guard."""
    found = False
    for _label, module, _inv, writers in _CACHE_WRITER_REGISTRY:
        if module == 'modules.settings_db' and 'insert_defaults' in writers:
            found = True
            break
    assert found, (
        'FB-001 would regress: settings_db.insert_defaults is not '
        'registered as a cache writer. If it has been renamed or '
        'restructured, update _CACHE_WRITER_REGISTRY.'
    )

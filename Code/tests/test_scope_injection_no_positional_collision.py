"""2026-04-23 — regression tests for scope-aware RPC call injection.

Root cause of ``server error (correlation id a86ee5da96cc)`` on client
imports: ``_maybe_inject_scope`` only inspected ``kwargs`` for an
existing ``scope`` — never ``args``. When a caller passed scope
positionally, e.g. ::

    column_meta_db.get_user_columns(target_scope)

the proxy added ``kwargs["scope"]`` on top of the positional arg and
the server-side dispatch (``func(*args, **kwargs)``) raised
``TypeError: get_user_columns() got multiple values for argument
'scope'``. The dispatcher masks unknown exceptions as a generic
``server error (correlation id ...)`` which surfaces to the UI as
"Could not process the file data ... unsupported format" — a
particularly misleading message for a .xlsx file.

These tests pin:
  1. positional scope does NOT get re-injected (the actual bug),
  2. the happy paths still inject (fix is not over-broad),
  3. the positional-index registry matches the real function
     signatures (drift guard — a future refactor that moves ``scope``
     across the ``*`` boundary or reorders params must update the
     registry or this suite trips).
"""

from __future__ import annotations

import inspect
import importlib

import pytest

from modules import api_client


# ── Fixture: stub the active scope without touching real settings ──────

@pytest.fixture
def stub_active_scope(monkeypatch):
    """Return ``'fake_active'`` from ``app_state.get_active_scope()``.

    ``_maybe_inject_scope`` does a lazy ``from utils import app_state``
    inside the function, but monkeypatching the module attribute is
    visible to all later imports because Python caches modules in
    ``sys.modules``.
    """
    from utils import app_state
    monkeypatch.setattr(app_state, 'get_active_scope', lambda: 'fake_active')


# ── The 2026-04-23 bug: positional scope collision ────────────────────

class TestMaybeInjectScopeSkipsWhenPositional:
    """If scope is already in args, injecting it again as a kwarg
    triggers ``TypeError: got multiple values for argument 'scope'``
    on the server."""

    def test_get_user_columns_positional_does_not_inject(self, stub_active_scope):
        """The exact call that produced correlation id a86ee5da96cc.

        ``import_window.py:1261`` does ::

            column_meta_db.get_user_columns(_target_scope_local)

        Before the fix, the proxy injected ``kwargs['scope']`` on top
        of ``args[0]`` and the server rejected the call."""
        args = ('trademarks',)
        kwargs: dict = {}
        api_client._maybe_inject_scope(
            'column_meta_db.get_user_columns', args, kwargs,
        )
        assert 'scope' not in kwargs, (
            'Injecting scope as kwarg when args[0] already carries it '
            "causes 'got multiple values for argument scope' server-side. "
            f'kwargs={kwargs!r}'
        )

    def test_get_essential_mapping_positional_does_not_inject(self, stub_active_scope):
        """Same bug class, second function that surfaced it in the
        same 2026-04-23 log (correlation 13ac1f48a758 /
        7fe7e3ad2187)."""
        args = ('law',)
        kwargs: dict = {}
        api_client._maybe_inject_scope(
            'column_meta_db.get_essential_mapping', args, kwargs,
        )
        assert 'scope' not in kwargs

    @pytest.mark.parametrize('qualified,positional_args', [
        # scope at index 0 — single positional = scope
        ('column_meta_db.get_all', ('trademarks',)),
        ('column_meta_db.get_user_columns', ('trademarks',)),
        ('column_meta_db.get_essential_mapping', ('trademarks',)),
        ('column_meta_db.get_allowed_fields', ('trademarks',)),
        ('column_meta_db.delete_non_essential_columns', ('trademarks',)),
        ('column_meta_db.refresh_cache', ('trademarks',)),
        # scope at index 1 — two positionals, last = scope
        ('column_meta_db.get_column_for_role', ('status', 'trademarks')),
        ('column_meta_db.get_column_for_role_safe', ('status', 'trademarks')),
        ('column_meta_db.delete_column', ('country', 'trademarks')),
        ('column_meta_db.reorder_columns', (['a', 'b'], 'trademarks')),
        # scope at index 2 — three positionals, last = scope
        ('column_meta_db.rename_column', ('country', 'Country', 'trademarks')),
        ('column_meta_db.set_essential_role', ('country', 'country_role', 'trademarks')),
        ('column_meta_db.update_column_type', ('country', 'text', 'trademarks')),
        ('column_meta_db.set_visibility', ('country', True, 'trademarks')),
        # scope at index 3
        ('column_meta_db.ensure_column_exists',
         ('country', 'Country', 'text', 'trademarks')),
        # scope at index 4
        ('column_meta_db.add_column',
         ('Country', 'text', 'country', None, 'trademarks')),
    ])
    def test_any_scope_aware_function_safe_when_scope_positional(
        self, stub_active_scope, qualified, positional_args,
    ):
        """Broad coverage: every SCOPE_AWARE_FUNCTIONS entry whose scope
        is ``POSITIONAL_OR_KEYWORD`` must skip injection when the caller
        has filled the scope slot positionally. Catches the next
        call-site that does the same positional thing."""
        kwargs: dict = {}
        api_client._maybe_inject_scope(qualified, positional_args, kwargs)
        assert 'scope' not in kwargs, (
            f'{qualified}: positional args {positional_args} filled '
            f'the scope slot at index '
            f'{api_client.SCOPE_AWARE_FUNCTIONS[qualified]}, but the '
            f'injector still added kwargs["scope"]. This reproduces '
            f'the 2026-04-23 bug for this function.'
        )


# ── Regression guard: the fix must not break the happy path ───────────

class TestMaybeInjectScopeStillInjectsWhenSafe:

    def test_no_args_no_kwarg_injects_from_active_scope(self, stub_active_scope):
        kwargs: dict = {}
        api_client._maybe_inject_scope(
            'column_meta_db.get_user_columns', (), kwargs,
        )
        assert kwargs.get('scope') == 'fake_active'

    def test_explicit_kwarg_wins_over_injection(self, stub_active_scope):
        kwargs = {'scope': 'explicit'}
        api_client._maybe_inject_scope(
            'column_meta_db.get_user_columns', (), kwargs,
        )
        assert kwargs['scope'] == 'explicit'

    def test_kwarg_only_function_still_injected(self, stub_active_scope):
        """``cases_db.get_filtered`` declares ``(filters, *, scope=None, ...)``.
        scope is KEYWORD_ONLY so positional args (the filters dict) cannot
        collide with it. Injection must still happen."""
        kwargs: dict = {}
        api_client._maybe_inject_scope(
            'cases_db.get_filtered', ({'country': 'AE'},), kwargs,
        )
        assert kwargs.get('scope') == 'fake_active'

    def test_positional_role_arg_still_injects_scope_at_index_1(
        self, stub_active_scope,
    ):
        """``get_column_for_role(role, scope=None)`` — one positional
        (role) does NOT cover index 1 where scope lives, so injection
        must proceed."""
        kwargs: dict = {}
        api_client._maybe_inject_scope(
            'column_meta_db.get_column_for_role', ('status',), kwargs,
        )
        assert kwargs.get('scope') == 'fake_active'

    def test_scope_is_none_in_kwargs_is_overridden(self, stub_active_scope):
        """The pre-fix guard ``if kwargs['scope'] is not None`` stays —
        callers that pass scope=None explicitly still get the active
        scope injected (backward-compat with existing callers)."""
        kwargs = {'scope': None}
        api_client._maybe_inject_scope(
            'column_meta_db.get_user_columns', (), kwargs,
        )
        assert kwargs.get('scope') == 'fake_active'


# ── Non-scope-aware functions must be untouched ────────────────────────

class TestNotScopeAwareFunctionsUnaffected:

    def test_status_db_get_all_never_injected(self, stub_active_scope):
        kwargs: dict = {}
        api_client._maybe_inject_scope('status_db.get_all', (), kwargs)
        assert 'scope' not in kwargs

    def test_unknown_function_never_injected(self, stub_active_scope):
        kwargs: dict = {}
        api_client._maybe_inject_scope(
            'nonexistent_module.nonexistent_func', ('x', 'y'), kwargs,
        )
        assert 'scope' not in kwargs


# ── Meta-test: the registry must match reality ────────────────────────

class TestScopeAwareRegistryMatchesSignatures:
    """For every entry in SCOPE_AWARE_FUNCTIONS, verify:
       * the function actually exists in its declared module,
       * the registry's positional index matches the real signature.

    Catches drift where a refactor reorders parameters, moves ``scope``
    across the ``*`` boundary, or renames ``scope`` — any of which would
    silently re-introduce the positional-collision bug (or a new variant
    of it) for the moved function without anyone noticing until a
    client trips it in production.
    """

    @pytest.mark.parametrize(
        'qualified,declared_pos',
        sorted(api_client.SCOPE_AWARE_FUNCTIONS.items()),
    )
    def test_scope_position_matches_signature(self, qualified, declared_pos):
        module_name, func_name = qualified.split('.', 1)
        mod = importlib.import_module(f'modules.{module_name}')
        func = getattr(mod, func_name, None)
        assert func is not None, (
            f'{qualified}: listed in SCOPE_AWARE_FUNCTIONS but the '
            f'function does not exist in modules.{module_name}. Remove '
            f'the dead entry or restore the function.'
        )
        sig = inspect.signature(func)
        params = list(sig.parameters.values())
        scope_param = None
        scope_idx = None
        for i, p in enumerate(params):
            if p.name == 'scope':
                scope_param = p
                scope_idx = i
                break
        assert scope_param is not None, (
            f'{qualified}: declared scope-aware but the function has '
            f'no "scope" parameter.'
        )
        if scope_param.kind == inspect.Parameter.KEYWORD_ONLY:
            assert declared_pos is None, (
                f'{qualified}: registry says scope is at positional '
                f'index {declared_pos}, but the signature has scope as '
                f'KEYWORD_ONLY (after "*"). Change the registry entry '
                f'to None.'
            )
        elif scope_param.kind == inspect.Parameter.POSITIONAL_OR_KEYWORD:
            assert declared_pos == scope_idx, (
                f'{qualified}: registry says scope_pos={declared_pos} '
                f'but the real signature has scope at index {scope_idx}. '
                f'Update the registry to match, or make scope '
                f'keyword-only by adding a "*" before it.'
            )
        else:
            pytest.fail(
                f'{qualified}: scope parameter has unexpected kind '
                f'{scope_param.kind!r}; the registry cannot express it.'
            )

"""Patch 1 (#23): Sentry integration — unit tests.

Tests DO NOT call the real Sentry backend. They verify:
    1. initialize() with empty DSN is a no-op
    2. _scrub_event removes sensitive keys
    3. _scrub_event drops request body
    4. _scrub_event cleans breadcrumbs
    5. _hash_user is deterministic + short + non-reversible
    6. capture_exception does not raise when disabled
"""

from __future__ import annotations

import pytest

from utils import sentry_setup


@pytest.fixture(autouse=True)
def reset_sentry_state():
    """Every test starts with the module disabled."""
    sentry_setup._enabled = False
    yield
    sentry_setup._enabled = False


def test_initialize_empty_dsn_is_noop():
    sentry_setup.initialize(dsn='', release='1.0', environment='test')
    assert sentry_setup.is_enabled() is False


def test_scrub_event_redacts_sensitive_extras():
    event = {
        'extra': {
            'mark_text': 'Secret Brand',
            'client_name': 'Acme LLC',
            'benign_field': 'keep me',
        },
    }
    cleaned = sentry_setup._scrub_event(event, hint={})
    assert cleaned['extra']['mark_text'] == '[redacted]'
    assert cleaned['extra']['client_name'] == '[redacted]'
    assert cleaned['extra']['benign_field'] == 'keep me'


def test_scrub_event_drops_request_body():
    event = {
        'request': {
            'data': 'whole case payload',
            'query_string': 'q=secret',
            'url': '/rpc',
        },
    }
    cleaned = sentry_setup._scrub_event(event, hint={})
    assert 'data' not in cleaned['request']
    assert 'query_string' not in cleaned['request']
    assert cleaned['request']['url'] == '/rpc'


def test_scrub_event_cleans_breadcrumbs():
    event = {
        'breadcrumbs': {
            'values': [
                {'data': {'mark_text': 'X', 'step': 'save'}},
                {'data': {'agent_name': 'Y'}},
            ],
        },
    }
    cleaned = sentry_setup._scrub_event(event, hint={})
    crumbs = cleaned['breadcrumbs']['values']
    assert crumbs[0]['data']['mark_text'] == '[redacted]'
    assert crumbs[0]['data']['step'] == 'save'
    assert crumbs[1]['data']['agent_name'] == '[redacted]'


def test_hash_user_is_deterministic_and_opaque():
    a = sentry_setup._hash_user('alice')
    b = sentry_setup._hash_user('alice')
    c = sentry_setup._hash_user('bob')
    assert a == b            # deterministic
    assert a != c            # distinguishes users
    assert len(a) == 16      # truncated
    assert 'alice' not in a  # not reversible


def test_capture_exception_when_disabled_is_silent():
    # Must not raise even though Sentry is not initialized.
    sentry_setup.capture_exception(RuntimeError('boom'))
    sentry_setup.capture_exception(ValueError('x'), context_key='value')

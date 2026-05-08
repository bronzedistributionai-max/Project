"""Hypothesis property tests for ``logging_diagnostics.redaction``.

Per Phase 3 §6.1 acceptance: «Hypothesis tests for redaction patterns +
correlation ID generation».
"""

from __future__ import annotations

import string

from hypothesis import given
from hypothesis import strategies as st

from logging_diagnostics.redaction import (
    REDACTED_PLACEHOLDER,
    apply_secret_patterns,
    create_redactor,
    scrub_envelope,
    scrub_event,
    scrub_free_text,
)

_ASCII_ALNUM = string.ascii_letters + string.digits + '_-'


@given(secret=st.text(alphabet=_ASCII_ALNUM, min_size=8, max_size=64))
def test_password_kv_always_scrubbed(secret: str) -> None:
    """No matter the secret string, ``password=<value>`` is redacted."""
    text = f'password={secret}'
    scrubbed = apply_secret_patterns(text)
    # The replacement preserves the prefix; placeholder appears at least once.
    assert REDACTED_PLACEHOLDER in scrubbed
    # The original secret never survives.
    if len(secret) >= 4:  # only secrets ≥ 4 chars are matched per the regex
        assert secret not in scrubbed


@given(text=st.text())
def test_apply_secret_patterns_idempotent(text: str) -> None:
    """``apply(apply(x)) == apply(x)``."""
    once = apply_secret_patterns(text)
    twice = apply_secret_patterns(once)
    assert once == twice


@given(text=st.text())
def test_scrub_free_text_idempotent(text: str) -> None:
    """``scrub(scrub(x)) == scrub(x)``."""
    once = scrub_free_text(text)
    twice = scrub_free_text(once)
    assert once == twice


@given(
    keys=st.lists(
        st.sampled_from(['password', 'token', 'api_key', 'name']),
        min_size=0,
        max_size=10,
    ),
    values=st.lists(st.text(min_size=1, max_size=20), min_size=0, max_size=10),
)
def test_envelope_scrub_drops_forbidden_keys(keys: list[str], values: list[str]) -> None:
    """Every forbidden key in a dict gets replaced by ``<redacted>``."""
    n = min(len(keys), len(values))
    payload = dict(zip(keys[:n], values[:n], strict=True))
    result = scrub_envelope(payload)
    assert isinstance(result, dict)
    for key in result:
        if key in {'password', 'token', 'api_key'}:
            assert result[key] == REDACTED_PLACEHOLDER


@given(
    message=st.text(),
    payload=st.dictionaries(st.text(min_size=1, max_size=20), st.text(max_size=20), max_size=10),
)
def test_redactor_scrub_message_is_string(message: str, payload: dict[str, str]) -> None:
    r = create_redactor()
    assert isinstance(r.scrub_message(message), str)
    assert isinstance(r.scrub_payload(payload), dict)


@given(
    headers=st.dictionaries(
        st.sampled_from(['Authorization', 'Cookie', 'X-Api-Key', 'Accept']),
        st.text(min_size=1, max_size=30),
        max_size=4,
    ),
)
def test_sentry_scrub_redacts_authorization_class_headers(headers: dict[str, str]) -> None:
    event = {'request': {'headers': dict(headers)}}
    scrubbed = scrub_event(event)
    out_headers = scrubbed['request']['headers']
    for key in headers:
        if key.lower() in {'authorization', 'cookie', 'x-api-key', 'x-auth-token'}:
            assert out_headers[key] == '<redacted>'

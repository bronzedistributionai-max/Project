"""Tests for ``shared_primitives.correlation`` (UUID4 generators + Context)."""

from __future__ import annotations

import re

import pytest
from hypothesis import given, settings

from shared_primitives.correlation import (
    CorrelationContext,
    generate_correlation_id,
    generate_event_id,
    generate_job_id,
    generate_request_id,
)
from tests._strategies.shared_primitives import uuid4_hex_strategy

UUID4_HEX_PATTERN = re.compile(r'^[0-9a-f]{32}$')


# -------------------------------------------------------------------- #
# ID generator format
# -------------------------------------------------------------------- #


@pytest.mark.parametrize(
    'generator',
    [
        generate_correlation_id,
        generate_event_id,
        generate_request_id,
        generate_job_id,
    ],
)
def test_id_generator_returns_32_lowercase_hex(generator):
    """Every generator returns 32-char lowercase hex (UUID4.hex)."""
    value = generator()
    assert UUID4_HEX_PATTERN.match(value), f'Expected 32 lowercase hex chars; got {value!r}'


def test_id_generators_produce_unique_values():
    """Two consecutive calls produce different IDs."""
    a = generate_correlation_id()
    b = generate_correlation_id()
    assert a != b, 'Two consecutive correlation_ids should differ'


@settings(max_examples=50)
@given(uuid4_hex_strategy())
def test_uuid4_hex_strategy_format(value: str) -> None:
    """Hypothesis strategy round-trip: every UUID4 hex matches the pattern."""
    assert UUID4_HEX_PATTERN.match(value)


# -------------------------------------------------------------------- #
# CorrelationContext immutability + defaults
# -------------------------------------------------------------------- #


def test_correlation_context_minimal_construction():
    ctx = CorrelationContext(correlation_id=generate_correlation_id())
    assert ctx.correlation_id is not None
    assert ctx.request_id is None
    assert ctx.job_id is None
    assert ctx.user_hash is None
    assert ctx.scope is None


def test_correlation_context_full_construction():
    ctx = CorrelationContext(
        correlation_id='cid',
        request_id='rid',
        job_id='jid',
        user_hash='uhash',
        scope='tenant_a',
    )
    assert ctx.correlation_id == 'cid'
    assert ctx.request_id == 'rid'
    assert ctx.job_id == 'jid'
    assert ctx.user_hash == 'uhash'
    assert ctx.scope == 'tenant_a'


def test_correlation_context_is_frozen():
    ctx = CorrelationContext(correlation_id='cid')
    with pytest.raises((AttributeError, TypeError)):
        ctx.correlation_id = 'other'  # type: ignore[misc]

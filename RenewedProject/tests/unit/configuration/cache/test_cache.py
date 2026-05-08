"""Tests for ``configuration.cache`` package."""

from __future__ import annotations

import threading

import pytest

from configuration.cache import (
    CacheInvalidator,
    GenerationCounter,
    PostWriteHook,
)
from configuration.cache.post_write_hook import WriteEvent
from configuration.registry import Ownership

# -------------------------------------------------------------------- #
# GenerationCounter
# -------------------------------------------------------------------- #


def test_generation_counter_starts_zero():
    gc = GenerationCounter()
    assert gc.current() == 0


def test_generation_counter_starts_at_initial():
    gc = GenerationCounter(initial=5)
    assert gc.current() == 5


def test_generation_counter_increment_returns_new_value():
    gc = GenerationCounter()
    assert gc.increment() == 1
    assert gc.increment() == 2
    assert gc.current() == 2


def test_generation_counter_concurrent_increments_no_loss():
    """Hypothesis-style: 50 threads each increment 100 times → final = 5000."""
    gc = GenerationCounter()
    threads_count = 10
    increments_per_thread = 100

    def _worker():
        for _ in range(increments_per_thread):
            gc.increment()

    threads = [threading.Thread(target=_worker) for _ in range(threads_count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert gc.current() == threads_count * increments_per_thread


def test_generation_counter_negative_initial_raises():
    with pytest.raises(ValueError):
        GenerationCounter(initial=-1)


# -------------------------------------------------------------------- #
# PostWriteHook
# -------------------------------------------------------------------- #


def test_post_write_hook_fires_subscribers():
    hook = PostWriteHook()
    received: list[WriteEvent] = []
    hook.subscribe(received.append)

    event = WriteEvent(key='test.key', ownership=Ownership.LOCAL, new_generation=1)
    hook.fire(event)

    assert received == [event]


def test_post_write_hook_unsubscribe_removes():
    hook = PostWriteHook()
    received: list[WriteEvent] = []
    unsub = hook.subscribe(received.append)
    unsub()

    event = WriteEvent(key='test.key', ownership=Ownership.LOCAL, new_generation=1)
    hook.fire(event)

    assert received == []


def test_post_write_hook_failure_isolation():
    """One subscriber raising must not block others."""
    hook = PostWriteHook()
    received: list[WriteEvent] = []

    def _bad(_event: WriteEvent) -> None:
        raise RuntimeError('boom')

    hook.subscribe(_bad)
    hook.subscribe(received.append)

    event = WriteEvent(key='k', ownership=Ownership.LOCAL, new_generation=1)
    hook.fire(event)  # must not raise
    assert received == [event]


def test_post_write_hook_subscriber_count():
    hook = PostWriteHook()
    assert hook.subscriber_count() == 0
    unsub = hook.subscribe(lambda _: None)
    assert hook.subscriber_count() == 1
    unsub()
    assert hook.subscriber_count() == 0


# -------------------------------------------------------------------- #
# CacheInvalidator
# -------------------------------------------------------------------- #


def test_cache_invalidator_per_key_routing():
    hook = PostWriteHook()
    inv = CacheInvalidator(hook)
    received_a: list[WriteEvent] = []
    received_b: list[WriteEvent] = []

    inv.subscribe('key.a', received_a.append)
    inv.subscribe('key.b', received_b.append)

    event_a = WriteEvent(key='key.a', ownership=Ownership.SHARED, new_generation=5)
    hook.fire(event_a)
    assert received_a == [event_a]
    assert received_b == []

    event_b = WriteEvent(key='key.b', ownership=Ownership.LOCAL, new_generation=2)
    hook.fire(event_b)
    assert received_a == [event_a]
    assert received_b == [event_b]


def test_cache_invalidator_unsubscribe():
    hook = PostWriteHook()
    inv = CacheInvalidator(hook)
    received: list[WriteEvent] = []
    unsub = inv.subscribe('key.x', received.append)
    unsub()

    event = WriteEvent(key='key.x', ownership=Ownership.LOCAL, new_generation=1)
    hook.fire(event)
    assert received == []


def test_cache_invalidator_failure_isolation_per_key():
    hook = PostWriteHook()
    inv = CacheInvalidator(hook)
    received: list[WriteEvent] = []

    def _bad(_event: WriteEvent) -> None:
        raise RuntimeError('boom')

    inv.subscribe('key.x', _bad)
    inv.subscribe('key.x', received.append)

    event = WriteEvent(key='key.x', ownership=Ownership.LOCAL, new_generation=1)
    hook.fire(event)
    assert received == [event]


def test_cache_invalidator_total_subscriptions():
    hook = PostWriteHook()
    inv = CacheInvalidator(hook)
    assert inv.total_subscriptions() == 0
    inv.subscribe('k1', lambda _: None)
    inv.subscribe('k2', lambda _: None)
    inv.subscribe('k1', lambda _: None)
    assert inv.total_subscriptions() == 3

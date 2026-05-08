"""utils/write_lock.py
============================================================================
Single shared in-process write lock (A.1, A.4, F-9).

Both the FastAPI RPC dispatcher AND the scheduler import this same module-
level `write_lock` object so that all SQLite writes are serialized through
exactly one critical section. This is the foundation of the one-process
architecture: it makes the cross-process write trap impossible.

Lock ordering contract (F-6 — binding):
    write_lock → cases_db._cycle_lock → cases_db._cache_lock
              → history_db._failure_lock → app_state._lock
              → database._lock

No code path may acquire these locks in inverse order.

────────────────────────────────────────────────────────────────────────────
Subsystem-local lock orders (must NOT interleave with the contract above)
────────────────────────────────────────────────────────────────────────────
analysis/006 (2026-04-18): the SRV-04 fix introduced two new module-level
locks in ``server/rpc_app.py`` (``_persist_lock`` and ``_changes_cv`` /
``_changes_lock``) for the change-log persist-then-append critical section.
They live in their own subsystem and have their own internal ordering:

    rpc_app._persist_lock → rpc_app._changes_cv (== _changes_lock)

Rules a future engineer MUST follow:
    1. No code OUTSIDE ``server/rpc_app.py`` may take ``_persist_lock``.
    2. No code holding ANY lock from the canonical contract above may
       take ``_persist_lock``. The change-log critical section is
       self-contained — it allocates a seq, persists, and appends.
       Reaching for a database lock from inside it would create a
       transitive ordering inversion the moment a writer thread is
       mid-``record_change``.
    3. ``current_change_seq`` and ``record_change`` already use the
       documented order (``_persist_lock`` outer, ``_changes_cv`` inner)
       — copy that pattern for any new caller.

If a future feature needs to read change-log state while holding
``write_lock``, do NOT inline-acquire ``_persist_lock``: snapshot the
needed value via ``current_change_seq`` BEFORE taking ``write_lock``.
"""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from functools import wraps
from typing import Callable, Iterator, TypeVar

# ═════════════════════════════════════════════════════════════════════════
# hardening Phase 3 — lock-ordering tracker (env-gated, zero prod cost)
# ═════════════════════════════════════════════════════════════════════════
# Analysis/006 documented the contract above; this tracker ENFORCES it in
# debug runs. When ``TRADEM_DEBUG_LOCKS=1`` (set by ``conftest.py`` for
# every pytest run), acquiring a tracked lock validates against the held-
# set for the current thread and raises AssertionError on violation.
#
# When the env var is unset (production default) the tracker short-circuits
# to a plain RLock/Lock acquire — no dict lookups, no per-thread storage.
# ═════════════════════════════════════════════════════════════════════════

# Mutable so ``conftest.py`` can toggle it AFTER this module has been
# imported (the env check at import time is best-effort — pytest may not
# have exported ``TRADEM_DEBUG_LOCKS`` yet when the first test module
# transitively imports us). Call ``enable_debug_locks(True)`` from a
# session-scoped fixture to activate for the whole test run.
_DEBUG_LOCKS: bool = os.environ.get('TRADEM_DEBUG_LOCKS') == '1'


def enable_debug_locks(enabled: bool = True) -> None:
    """Toggle the lock-ordering tracker at runtime.

    Production callers never invoke this — the env-var check at import
    time is enough. ``conftest.py`` calls it at session start so every
    pytest run exercises the validator regardless of whether the env
    var was set before pytest started.
    """
    global _DEBUG_LOCKS
    _DEBUG_LOCKS = bool(enabled)


def is_debug_locks_enabled() -> bool:
    """Test-only helper: probe the current tracker state."""
    return _DEBUG_LOCKS

# Canonical chain ordering. Index N must be acquired BEFORE index N+k for any
# k>0; the inverse is forbidden. Same-index re-entry is allowed because the
# underlying primitive is usually RLock.
_CHAIN_ORDER: tuple[str, ...] = (
    'write_lock',
    'cases_db._cycle_lock',
    'cases_db._cache_lock',
    'history_db._failure_lock',
    'app_state._lock',
    'database._lock',
)

# Isolated subsystems — may never overlap with the chain (or with each other)
# except for the named allowed-partners. Keep entries tight and documented.
_ISOLATED_SUBSYSTEMS: dict[str, frozenset[str]] = {
    # rpc_app change-log critical section. ``_persist_lock`` wraps
    # ``_changes_cv`` (== ``_changes_lock``) at the two call sites in
    # ``record_change`` and ``current_change_seq``. Nothing else may be
    # held when acquiring ``_persist_lock``.
    'rpc_app._persist_lock': frozenset({
        'rpc_app._changes_lock', 'rpc_app._changes_cv',
    }),
}

# Per-thread held-lock counts. Reentrant acquires bump the counter; release
# decrements it. Only first acquire (count 0 → 1) runs the ordering check;
# releases clean up the entry when the count returns to zero.
_held: threading.local = threading.local()


def _held_counts() -> dict[str, int]:
    """Return the per-thread held-lock counter dict (lazy-initialised)."""
    c = getattr(_held, 'counts', None)
    if c is None:
        c = {}
        _held.counts = c
    return c


def _validate_acquire(new_name: str) -> None:
    """Raise AssertionError if the ``new_name`` acquisition violates the
    canonical order OR the isolation rules of a subsystem lock.

    Called ONLY from tracked locks, and ONLY when ``_DEBUG_LOCKS`` is True.
    """
    counts = _held_counts()
    # Same-lock re-entry is always allowed (RLock semantics).
    held_others = [n for n, c in counts.items() if c > 0 and n != new_name]
    if not held_others:
        return

    # Case A — acquiring an isolated lock while any other lock is held.
    if new_name in _ISOLATED_SUBSYSTEMS:
        allowed = _ISOLATED_SUBSYSTEMS[new_name]
        forbidden = [n for n in held_others if n not in allowed]
        if forbidden:
            raise AssertionError(
                f'Lock-order violation: cannot acquire isolated subsystem '
                f'lock {new_name!r} while holding {forbidden!r}. '
                f'Allowed partners: {sorted(allowed)!r}. '
                f'See analysis/006 and utils/write_lock.py docstring.'
            )
        return

    # Case B — holding an isolated lock, acquiring anything outside its partners.
    for held_name in held_others:
        if held_name in _ISOLATED_SUBSYSTEMS:
            allowed = _ISOLATED_SUBSYSTEMS[held_name]
            if new_name not in allowed:
                raise AssertionError(
                    f'Lock-order violation: holding isolated lock '
                    f'{held_name!r}, cannot acquire {new_name!r} '
                    f'(not in allowed-partners {sorted(allowed)!r}). '
                    f'See analysis/006.'
                )

    # Case C — both in the canonical chain; new index must be >= every held index.
    if new_name in _CHAIN_ORDER:
        new_idx = _CHAIN_ORDER.index(new_name)
        for held_name in held_others:
            if held_name in _CHAIN_ORDER:
                held_idx = _CHAIN_ORDER.index(held_name)
                if held_idx > new_idx:
                    raise AssertionError(
                        f'Lock-order inversion: holding {held_name!r} '
                        f'(chain idx {held_idx}), attempted to acquire '
                        f'{new_name!r} (chain idx {new_idx}). Canonical '
                        f'order: {" → ".join(_CHAIN_ORDER)}'
                    )


class _TrackedLock:
    """Lock/RLock wrapper that enforces the contract in debug mode.

    Duck-compatible with ``threading.Lock`` / ``threading.RLock`` for the
    methods this project actually uses: ``acquire``, ``release``,
    ``__enter__``, ``__exit__``, and ``_is_owned`` (used by
    ``threading.Condition`` to support ``wait()``).

    Production cost when ``TRADEM_DEBUG_LOCKS`` is unset: a single module-
    global bool check per acquire/release. No dict lookups, no per-thread
    state mutation. Not measurable in any benchmark.
    """

    __slots__ = ('_name', '_inner')

    def __init__(self, name: str, *, reentrant: bool = True) -> None:
        self._name = name
        self._inner = threading.RLock() if reentrant else threading.Lock()

    # Transparent threading.Lock/RLock API -----------------------------------
    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        # Validate BEFORE acquiring so a violation never leaves the
        # underlying primitive held.
        if _DEBUG_LOCKS:
            _validate_acquire(self._name)
        # ``threading.RLock.acquire`` accepts (blocking, timeout). Pass both
        # positionally to match the C implementation's signature exactly.
        ok = self._inner.acquire(blocking, timeout)
        if _DEBUG_LOCKS and ok:
            counts = _held_counts()
            counts[self._name] = counts.get(self._name, 0) + 1
        return ok

    def release(self) -> None:
        # Decrement BEFORE release so a concurrent acquirer on another thread
        # does not observe our name in held-counts after the primitive is free.
        # (The counts dict is threading-local, so this is for correctness on
        # THIS thread — not for cross-thread visibility.)
        if _DEBUG_LOCKS:
            counts = _held_counts()
            if self._name in counts:
                counts[self._name] -= 1
                if counts[self._name] <= 0:
                    del counts[self._name]
        self._inner.release()

    def __enter__(self) -> '_TrackedLock':
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()

    def _is_owned(self) -> bool:  # noqa: D401 — threading.Condition API
        """Hook required by ``threading.Condition`` for ``wait()``."""
        return self._inner._is_owned()  # type: ignore[attr-defined]

    def locked(self) -> bool:
        """Optional probe for debug / test code; delegates to the inner lock."""
        fn = getattr(self._inner, 'locked', None)
        return bool(fn()) if callable(fn) else False


def track(name: str, *, reentrant: bool = True) -> _TrackedLock:
    """Factory: create a new tracked lock with the given contract name.

    Use this from modules that own subsystem-local locks so the ordering
    invariant is enforced in debug mode. Example::

        # server/rpc_app.py
        from utils.write_lock import track
        _persist_lock = track('rpc_app._persist_lock', reentrant=False)

    The ``name`` MUST match an entry in either ``_CHAIN_ORDER`` or
    ``_ISOLATED_SUBSYSTEMS``; untracked names would silently pass every
    validation. A failing lookup here — rather than at acquire-time — would
    surface the typo early, but we do not validate to keep the factory
    permissive for tests that introduce ad-hoc lock names.
    """
    return _TrackedLock(name, reentrant=reentrant)


# The canonical write_lock — instantiated through the tracker so its
# acquisitions participate in debug-mode ordering checks. Downstream
# callers continue to use ``with write_lock:`` / ``write_lock.acquire()``
# unchanged — the wrapper is API-compatible with ``threading.RLock``.
#
# ⚠️ F-11 PATCH WARNING (2026-04-19) — API surface inconsistency:
# After the F-10/F-11 fixes the module exposes THREE acquisition paths
# with DIFFERENT failure semantics. Footgun for new callers:
#
#   acquire(timeout=N)            → RAISES WriteLockTimeout on timeout.
#   try_acquire(timeout=N)        → YIELDS False on timeout (boolean).
#   write_lock.acquire(timeout=N) → RETURNS False on timeout (legacy).
#
# The 4 known direct callers (server/launcher.py:686, server/rpc_app.py
# ×2, modules/history_db.py:622) all check the boolean correctly. New
# code MUST prefer ``acquire`` (raising) or ``try_acquire`` (boolean,
# explicit). NEVER add a new ``write_lock.acquire(timeout=...)`` direct
# call without auditing the contract — the silent-False footgun is
# exactly what F-11 was meant to close.
#
# CI gate suggestion (run in pre-commit / pre-merge):
#     grep -rn 'write_lock\.acquire(timeout' Trademark/ \
#          | grep -v -E 'launcher\.py:686|rpc_app\.py:179[05]|history_db\.py:622'
#     # any output → reject the PR.
write_lock: _TrackedLock = track('write_lock', reentrant=True)

F = TypeVar("F", bound=Callable)


class WriteLockTimeout(TimeoutError):
    """Raised by ``acquire(timeout=...)`` when the lock could not be obtained.

    F-11 fix (2026-04-19) — pre-fix ``acquire(timeout=...)`` yielded
    ``False`` on failure. That meant any caller that forgot the
    ``if not got:`` check silently performed an unsynchronised write.
    Raising forces the caller to handle the case explicitly via
    ``try/except``. Callers that genuinely want a boolean MUST switch
    to ``try_acquire(timeout=...)``.

    Subclass of ``TimeoutError`` so generic ``except TimeoutError:``
    handlers (rare but possible) still catch it.
    """


@contextmanager
def acquire(timeout: float | None = None) -> Iterator[None]:
    """Context manager acquiring the shared write lock.

    F-10 fix (2026-04-19): the ``acquire()`` call lives INSIDE the
    ``try`` so a ``KeyboardInterrupt`` arriving between the acquire
    return and the ``try`` entry cannot leak the lock forever. The
    ``got`` flag tracks whether we actually own the lock so the
    ``finally`` releases only when appropriate.

    F-11 fix (2026-04-19): when ``timeout`` is provided and the lock is
    NOT obtained, this function raises :class:`WriteLockTimeout` instead
    of yielding ``False``. The previous yield-False behaviour silently
    let callers proceed without holding the lock when they forgot the
    ``if not got:`` check. Use :func:`try_acquire` for the boolean variant.

    Backward-compat note: the YIELDED VALUE is now ``None`` (was: ``bool``).
    Callers using ``with acquire(timeout=N) as got:`` and reading ``got``
    will get ``None`` on success (truthy/falsy semantic broken). The single
    internal caller (``main.py:1486``) was migrated to ``try_acquire`` as
    part of P2; external callers (if any) get a loud ``WriteLockTimeout``
    on the first timeout, which surfaces the breakage immediately rather
    than silently corrupting data.
    """
    got = False
    try:
        if timeout is None:
            write_lock.acquire()
            got = True
        else:
            got = write_lock.acquire(timeout=timeout)
            if not got:
                raise WriteLockTimeout(
                    f'write_lock not acquired within {timeout}s — '
                    f'use try_acquire() if a boolean is desired.'
                )
        yield
    finally:
        if got:
            write_lock.release()


@contextmanager
def try_acquire(timeout: float = 0.0) -> Iterator[bool]:
    """Non-throwing variant of :func:`acquire` for callers that need a
    boolean result (e.g. shutdown drain, "best effort" writers).

    F-11 fix companion (2026-04-19): kept separate from :func:`acquire`
    so the boolean semantic is OPT-IN. Yields ``True`` on success,
    ``False`` on timeout. Caller MUST check the value before performing
    any write.

    Example::

        with try_acquire(timeout=5.0) as got:
            if not got:
                logger.warning('lock busy — skipping')
                return
            # ... write code that requires the lock ...

    F-10-style structural safety: the ``acquire()`` call lives inside
    the ``try`` block; a ``KeyboardInterrupt`` between acquire and the
    yield cannot leak the lock.
    """
    got = False
    try:
        got = write_lock.acquire(timeout=timeout)
        yield got
    finally:
        if got:
            write_lock.release()


def with_write_lock(func: F) -> F:
    """Decorator: acquire `write_lock` for the entire call."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        with write_lock:
            return func(*args, **kwargs)
    return wrapper  # type: ignore[return-value]

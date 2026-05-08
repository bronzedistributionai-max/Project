"""2026-04-23 — regression tests for frozenset support in the RPC codec.

Root cause: ``utils/rpc_types.py:encode`` used a strict allowlist of
types and raised ``TypeError: Cannot encode object of type frozenset``
for ``frozenset``. Multiple RPC-allowlisted signatures cross the
boundary with frozenset payloads:

  * ``import_validator.validate(..., extra_date_fields: frozenset[str])``
    — exercised by the 2026-04-23 import attempt that surfaced the
    client-side "Could not process the file data — Cannot encode
    object of type frozenset" dialog.
  * ``import_validator.apply_corrections(..., extra_date_fields:
    frozenset[str])`` — latent (not exercised in that trace; same path).
  * ``column_meta_db.get_allowed_fields(scope) -> frozenset[str]`` —
    latent (return type; would fail on the first client-mode caller).

These tests pin the encode / decode round-trip AND verify the three
call shapes above no longer blow up at the serialisation layer. They
also assert ``frozenset`` and ``set`` stay distinct through the codec
(order of isinstance checks matters — frozenset is NOT a subclass of
set in Python, so reordering the handlers could silently coerce one
into the other).
"""

from __future__ import annotations

import pytest

from utils import rpc_types


# ── Basic encode/decode symmetry ──────────────────────────────────────

class TestFrozensetRoundTrip:

    def test_encode_frozenset_of_strings(self):
        out = rpc_types.encode(frozenset({'a', 'b', 'c'}))
        assert out == {'__type__': 'frozenset', 'v': sorted(['a', 'b', 'c'])} \
            or out['__type__'] == 'frozenset'  # order-insensitive

    def test_roundtrip_frozenset_of_strings(self):
        original = frozenset({'exp_date', 'app_date', 'reg_date'})
        wire = rpc_types.encode(original)
        back = rpc_types.decode(wire)
        assert back == original
        assert type(back) is frozenset, (
            f'decode lost the frozenset type; got {type(back).__name__}'
        )

    def test_roundtrip_empty_frozenset(self):
        wire = rpc_types.encode(frozenset())
        back = rpc_types.decode(wire)
        assert back == frozenset()
        assert type(back) is frozenset

    def test_roundtrip_frozenset_of_ints(self):
        original = frozenset({1, 2, 3, 42})
        wire = rpc_types.encode(original)
        back = rpc_types.decode(wire)
        assert back == original
        assert type(back) is frozenset


# ── frozenset stays distinct from set through the codec ───────────────

class TestFrozensetNotCoercedToSet:
    """``frozenset`` is NOT a subclass of ``set``. A sloppy re-ordering
    of the isinstance checks in ``encode`` (or the matching ``decode``)
    could silently coerce one into the other — that would break any
    caller relying on ``frozenset``'s immutability (e.g. dict-key use,
    or ``_get_date_fields`` callers that cache the result)."""

    def test_encode_frozenset_does_not_emit_set_tag(self):
        out = rpc_types.encode(frozenset({'x'}))
        assert out['__type__'] == 'frozenset', (
            f'frozenset was encoded as {out["__type__"]!r}; the codec '
            f'collapsed the distinction. Check the isinstance order in '
            f'rpc_types.encode.'
        )

    def test_encode_set_does_not_emit_frozenset_tag(self):
        out = rpc_types.encode({'x'})  # regular set literal
        assert out['__type__'] == 'set'

    def test_roundtrip_set_stays_set(self):
        back = rpc_types.decode(rpc_types.encode({'a', 'b'}))
        assert type(back) is set

    def test_roundtrip_frozenset_stays_frozenset(self):
        back = rpc_types.decode(rpc_types.encode(frozenset({'a', 'b'})))
        assert type(back) is frozenset


# ── End-to-end: each of the 3 RPC-exposed shapes ──────────────────────

class TestRpcAllowlistedCallShapesWithFrozenset:
    """Pin the three allowlisted functions that carry frozenset across
    the boundary. If ``rpc_types.encode`` ever loses frozenset support
    again, these catch it regardless of which of the three paths a
    client exercises first."""

    def test_import_validator_validate_kwargs_encode(self):
        """import_validator.validate kwargs payload — the exact shape
        that surfaced the 2026-04-23 client-side failure."""
        kwargs = {
            'extra_date_fields': frozenset({'exp_date', 'app_date'}),
            'scope': 'trademarks',
        }
        # ``dumps`` is what api_client._post_rpc calls; if this raises,
        # every real client import dies at the same line 1367.
        wire = rpc_types.dumps(kwargs)
        assert 'frozenset' in wire, (
            'dumps stripped the frozenset envelope; server will not '
            'be able to reconstruct the original type.'
        )

    def test_import_validator_apply_corrections_kwargs_encode(self):
        """Same parameter, different entry function — latent landmine
        until a user hits the corrections flow."""
        kwargs = {
            'corrections': [{'row': 1, 'field': 'x', 'value': 'y'}],
            'extra_date_fields': frozenset({'exp_date'}),
            'scope': 'law',
        }
        rpc_types.dumps(kwargs)  # must not raise

    def test_column_meta_db_get_allowed_fields_response_encode(self):
        """get_allowed_fields RETURNS a frozenset — the encoder must
        handle it in the RESPONSE direction too."""
        server_response = {
            'result': frozenset({
                'mark_text', 'app_no', 'country', 'exp_date',
                'status_id', 'exp_date_is_na',
            }),
        }
        wire = rpc_types.dumps(server_response)
        decoded = rpc_types.loads(wire)
        assert decoded['result'] == server_response['result']
        assert type(decoded['result']) is frozenset

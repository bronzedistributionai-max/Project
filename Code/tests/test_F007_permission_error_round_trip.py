"""F-007 (audit fix): PermissionError round-trips through rpc_types.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
``server/rpc_app._SAFE_EXCEPTION_CLASSES`` includes ``PermissionError``
because the dispatcher INTENTIONALLY forwards typed permission
denials for RPC deny-list, allowlist, staging-boundary, and
session-ownership rejects. Clients are expected to branch on
``isinstance(exc, PermissionError)`` to distinguish "you can't do
that" from "the server crashed".

Pre-fix, ``utils/rpc_types._build_exception_registry`` did not
include ``PermissionError``. ``decode_exception`` therefore fell
through to ``RuntimeError(f"PermissionError: {msg}")`` and every
client-side branch that checked the exception class saw a generic
runtime fault instead of the typed denial. The cross-layer contract
was inconsistent.

Post-fix invariant: encode_exception(PermissionError(...)) →
decode_exception → PermissionError, message preserved.
"""

from __future__ import annotations

from utils import rpc_types


def test_F007_permission_error_round_trip_preserves_class():
    """Round-trip a server-side PermissionError through the encoder
    and decoder. The decoded exception MUST still be a PermissionError,
    not a downgraded RuntimeError."""
    original = PermissionError("RPC method denied: cases_db.atomic_reset_notified")
    envelope = rpc_types.encode_exception(original)

    decoded = rpc_types.decode_exception(envelope)
    assert isinstance(decoded, PermissionError), (
        f"F-007 REGRESSION: decode_exception returned "
        f"{type(decoded).__name__} instead of PermissionError. "
        f"The class downgrade silently breaks every client-side "
        f"isinstance(exc, PermissionError) check."
    )
    assert "denied" in str(decoded), (
        "F-007: decoded exception lost the original message"
    )


def test_F007_authentication_error_round_trip_preserves_class():
    """AuthenticationError is on the registry even though the
    dispatcher does not currently safe-forward it — proving the
    round-trip works now means a future refactor that adds it to
    the safe-forward set will not silently regress to RuntimeError."""
    from utils.exceptions import AuthenticationError
    original = AuthenticationError("HTTP 401: bad token")
    envelope = rpc_types.encode_exception(original)
    decoded = rpc_types.decode_exception(envelope)
    assert isinstance(decoded, AuthenticationError), (
        f"F-007: AuthenticationError did not round-trip — got {type(decoded).__name__}"
    )


def test_F007_rpc_error_round_trip_preserves_class():
    """Same coverage for RPCError, the third class api_client produces
    locally for HTTP 401/403/503 responses."""
    from utils.exceptions import RPCError
    original = RPCError("server returned HTTP 503: token not configured")
    envelope = rpc_types.encode_exception(original)
    decoded = rpc_types.decode_exception(envelope)
    assert isinstance(decoded, RPCError)


def test_F007_unknown_class_still_falls_back_to_runtime_error():
    """Sanity: registering PermissionError must NOT remove the
    fallback for genuinely-unknown classes — those still come back
    as RuntimeError so a future server adds a class without breaking
    older clients."""
    envelope = {
        "__type__": "Exception",
        "class": "DefinitelyNotARealExceptionClass",
        "msg": "synthetic",
    }
    decoded = rpc_types.decode_exception(envelope)
    assert isinstance(decoded, RuntimeError)
    assert "DefinitelyNotARealExceptionClass" in str(decoded)

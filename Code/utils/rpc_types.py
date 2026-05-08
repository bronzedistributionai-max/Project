"""utils/rpc_types.py
============================================================================
Shared dataclass registry + JSON encoder/decoder used by both the FastAPI
RPC server and the client-side api_client proxy.

R2-2 / F-1 / F-7: the five dataclasses must have a SINGLE class identity
shared by client and server. To avoid breaking the existing codebase mid-
migration, this module re-exports the canonical classes from their
original modules. Both `from modules.case_service import FileSpec` and
`from utils.rpc_types import FileSpec` resolve to the same class object.

Encodes:
    - datetime, date              → ISO strings tagged with __type__
    - set, tuple                  → list tagged with __type__
    - Decimal                     → string tagged with __type__
    - bytes                       → base64 tagged with __type__
    - registered dataclasses      → {"__type__": name, "data": {...}}
    - exceptions (registered)     → {"__type__": "Exception", ...}

Decoder reverses everything via the type tag.
"""

from __future__ import annotations

import base64
import dataclasses
import datetime as _dt
import enum as _enum
import json
from decimal import Decimal
from typing import Any

# ── Re-exports for class-identity guarantee (R2-2) ──────────────────────
from modules.case_service import FileSpec, SaveResult  # noqa: F401
from modules.import_writer import WriteResult  # noqa: F401
from modules.import_validator import ImportReport, WarningItem  # noqa: F401

# ── Dataclass registry ───────────────────────────────────────────────────
DATACLASS_REGISTRY: dict[str, type] = {
    "FileSpec": FileSpec,
    "SaveResult": SaveResult,
    "WriteResult": WriteResult,
    "ImportReport": ImportReport,
    "WarningItem": WarningItem,
}


# ── Enum registry (Bug-fix 2026-04-16) ──────────────────────────────────
# Enums carried inside RPC payloads (today: only ``DeadlineStatus`` in
# every case row returned by ``cases_db.get_all_with_status``) are
# encoded by their ``.value``; the decoder consults this registry to
# reconstruct the original enum member when both client and server agree
# on the class. A missing class name degrades gracefully to the raw
# string value so a newer server returning an unknown enum doesn't crash
# an older client — the UI layer still gets something equality-comparable.
from utils.deadline_status import DeadlineStatus as _DeadlineStatus

ENUM_REGISTRY: dict[str, type] = {
    "DeadlineStatus": _DeadlineStatus,
}


# ── Exception registry (F-8 exception transport) ────────────────────────
def _build_exception_registry() -> dict[str, type]:
    from utils import exceptions as _exc
    from modules.import_writer import ImportFailedError

    reg: dict[str, type] = {
        "AppError": _exc.AppError,
        "DatabaseError": _exc.DatabaseError,
        "SchedulerError": _exc.SchedulerError,
        "UserVisibleValueError": _exc.UserVisibleValueError,
        "ImportValidationError": _exc.ImportValidationError,
        "ImportFailedError": ImportFailedError,
        "ValueError": ValueError,
        "TypeError": TypeError,
        "KeyError": KeyError,
        "RuntimeError": RuntimeError,
        # F-007 (audit fix): the server safe-forwards typed
        # ``PermissionError`` envelopes for every RPC deny-list,
        # allowlist, staging-boundary, and session-ownership reject
        # (``server/rpc_app._SAFE_EXCEPTION_CLASSES``). Pre-fix the
        # registry omitted ``PermissionError`` so ``decode_exception``
        # fell through to ``RuntimeError(f"PermissionError: {msg}")``,
        # collapsing every typed denial into a generic server-fault
        # exception. Application/UI code that wanted to branch on
        # permission denial vs other failures could not — the cross-
        # layer contract was inconsistent.
        #
        # ``AuthenticationError`` and ``RPCError`` are also added even
        # though the audited dispatcher does not currently safe-forward
        # them — both classes are produced LOCALLY by ``modules/api_client``
        # for HTTP 401/403/503 responses, and registering them now
        # means a future refactor that adds them to the server's
        # safe-forward list inherits a working round-trip with no
        # client-side change required.
        "PermissionError": PermissionError,
        "AuthenticationError": _exc.AuthenticationError,
        "RPCError": _exc.RPCError,
    }
    # OptimisticLockError + RecordDeletedError if present
    for name in ("OptimisticLockError", "RecordDeletedError"):
        if hasattr(_exc, name):
            reg[name] = getattr(_exc, name)
    return reg


_EXCEPTION_REGISTRY: dict[str, type] | None = None


def exception_registry() -> dict[str, type]:
    global _EXCEPTION_REGISTRY
    if _EXCEPTION_REGISTRY is None:
        _EXCEPTION_REGISTRY = _build_exception_registry()
    return _EXCEPTION_REGISTRY


# ── Encoder ──────────────────────────────────────────────────────────────
def encode(obj: Any) -> Any:
    """Convert any Python value into a JSON-safe structure."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, _dt.datetime):
        return {"__type__": "datetime", "v": obj.isoformat()}
    if isinstance(obj, _dt.date):
        return {"__type__": "date", "v": obj.isoformat()}
    if isinstance(obj, Decimal):
        return {"__type__": "Decimal", "v": str(obj)}
    if isinstance(obj, bytes):
        return {"__type__": "bytes", "v": base64.b64encode(obj).decode("ascii")}
    if isinstance(obj, set):
        return {"__type__": "set", "v": [encode(x) for x in obj]}
    # frozenset: handled BEFORE set would apply (frozenset is NOT a subclass
    # of set). 2026-04-23 fix: multiple RPC-allowlisted signatures pass
    # frozenset across the boundary (``import_validator.validate`` /
    # ``apply_corrections`` take ``extra_date_fields: frozenset[str]``;
    # ``column_meta_db.get_allowed_fields`` returns ``frozenset[str]``).
    # Without this handler, those calls surface a generic "server error"
    # or "Cannot encode object of type frozenset" client-side dialog on
    # the first real import that exercises the path.
    if isinstance(obj, frozenset):
        return {"__type__": "frozenset", "v": [encode(x) for x in obj]}
    if isinstance(obj, tuple):
        return {"__type__": "tuple", "v": [encode(x) for x in obj]}
    # Enum support (Bug-fix 2026-04-16): ``cases_db.get_all_with_status``
    # returns dicts containing a ``DeadlineStatus`` enum value per row.
    # Without this branch the encoder raised ``TypeError: Cannot encode
    # object of type DeadlineStatus`` on EVERY client-mode call that
    # loaded cases, which surfaced to the user as a generic "Could not
    # load cases / server error (correlation id ...)" dialog — the
    # underlying traceback was only visible in the server's rpc.log.
    #
    # We encode by the enum's string ``value`` (not ``name``) so both
    # legacy string-based comparisons (``row['deadline_status'] ==
    # 'danger'``) and round-trip enum reconstruction keep working. The
    # decoder looks up the enum class in ``ENUM_REGISTRY`` and restores
    # the member when both sides know the type; unknown enums fall back
    # to the raw string.
    if isinstance(obj, _enum.Enum):
        return {
            "__type__": "enum",
            "cls": type(obj).__name__,
            "v": obj.value,
        }
    if isinstance(obj, dict):
        return {k: encode(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [encode(x) for x in obj]
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        name = type(obj).__name__
        if name in DATACLASS_REGISTRY:
            data = {f.name: encode(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
            return {"__type__": name, "data": data}
    raise TypeError(f"Cannot encode object of type {type(obj).__name__}")


def decode(obj: Any) -> Any:
    """Reverse `encode`."""
    # --- KNOWN LIMITATION: __type__ handling is intentionally minimal and explicit ---
    #
    # The generic decode() function recognizes a small set of protocol-level
    # __type__ markers (including "Exception") to avoid false "unknown type"
    # warnings. However, it does NOT materialize or validate these types beyond
    # preserving the envelope structure.
    #
    # This means:
    # - Type symmetry (encode/decode) is guaranteed for known protocol types.
    # - Behavioral correctness (for example reconstructing Exception objects)
    #   is delegated to higher layers such as decode_exception().
    # - No schema validation is performed here; field-level correctness is not
    #   enforced by the generic transport decoder.
    #
    # Rationale:
    # Keeping decode() transport-focused avoids mixing data decoding with
    # control-flow semantics (for example raising exceptions), and prevents
    # over-coupling the codec layer to application behavior.
    #
    # --- TRIPWIRE FOR FUTURE WORK ---
    #
    # If logs begin to show "unknown __type__" warnings for types that are
    # intentionally introduced by the server (that is, not bugs or corruption),
    # the protocol has evolved without updating the decoder's known-type
    # handling.
    #
    # Action if tripped:
    # - Add the new __type__ to decode() as a recognized envelope WITHOUT
    #   automatic materialization, OR
    # - Re-evaluate whether a more explicit protocol registry or schema
    #   validation layer is warranted.
    #
    # Do NOT silence the warning without updating this contract; it signals
    # real protocol drift.
    if isinstance(obj, list):
        return [decode(x) for x in obj]
    if isinstance(obj, dict):
        t = obj.get("__type__")
        if t is None:
            return {k: decode(v) for k, v in obj.items()}
        if t == "datetime":
            return _dt.datetime.fromisoformat(obj["v"])
        if t == "date":
            return _dt.date.fromisoformat(obj["v"])
        if t == "Decimal":
            return Decimal(obj["v"])
        if t == "bytes":
            return base64.b64decode(obj["v"].encode("ascii"))
        if t == "set":
            return {decode(x) for x in obj["v"]}
        if t == "frozenset":
            return frozenset(decode(x) for x in obj["v"])
        if t == "tuple":
            return tuple(decode(x) for x in obj["v"])
        if t == "Exception":
            # Recognized protocol envelope; materialization intentionally
            # deferred to decode_exception().
            # Exception envelopes are part of the stable RPC contract:
            # ``encode_exception`` emits them, and callers that own the
            # control-flow decision (for example api_client) explicitly
            # hand them to ``decode_exception`` later. They are NOT
            # unknown-version payloads, so do not warn here.
            #
            # We intentionally preserve the dict shape instead of
            # materializing an exception object inside generic ``decode``.
            # A top-level RPC body such as {"error": {...}} must remain a
            # JSON-like mapping until the caller decides whether to raise,
            # log, cache, or inspect the structured error payload.
            return {k: decode(v) for k, v in obj.items()}
        if t == "enum":
            cls_name = obj.get("cls", "")
            raw_value = obj.get("v")
            cls = ENUM_REGISTRY.get(cls_name)
            if cls is not None:
                try:
                    return cls(raw_value)
                except (ValueError, KeyError):
                    # Server sent a value this client's enum doesn't know
                    # (version skew). Preserve the raw value so the UI can
                    # still render *something* — better than dropping the row.
                    import logging as _logging
                    _logging.getLogger(__name__).warning(
                        'rpc_types.decode: enum value %r not in %s — '
                        'returning raw value', raw_value, cls_name,
                    )
                    return raw_value
            # Unknown enum class → fall back to raw value
            return raw_value
        if t in DATACLASS_REGISTRY:
            cls = DATACLASS_REGISTRY[t]
            data = {k: decode(v) for k, v in obj["data"].items()}
            return cls(**data)
        # F-003 audit fix: unknown type tag — preserve __type__ so callers
        # can detect the mismatch. The previous code stripped __type__ which
        # silently lost data during version-mismatched RPC exchanges.
        import logging as _logging
        _logging.getLogger(__name__).warning(
            'rpc_types.decode: unknown __type__=%r — returning raw dict. '
            'This usually means the server is running a newer version.', t,
        )
        return {k: decode(v) for k, v in obj.items()}
    return obj


# SRV-05 FIX (2026-04-17): keyword-only attributes that custom exceptions
# carry (OptimisticLockError.post_network_error, RecordDeletedError.soft_deleted,
# ImportValidationError.row/reason, AuthenticationError.remote_class).
# The previous encoder only serialised ``exc.args`` — these attrs were
# dropped on the wire, causing the UI to miss branches keyed on them
# (e.g. "your previous save may have succeeded" dialog never appeared
# after OCC conflict post-network-error).
_EXCEPTION_EXTRA_ATTRS = (
    "post_network_error",
    "changed_by",
    "changed_at",
    "soft_deleted",
    "remote_class",
    "row",
    "reason",
)


def encode_exception(exc: BaseException) -> dict[str, Any]:
    """Serialize an exception for transport. Used by the RPC server.

    SRV-05 FIX: in addition to ``args``, capture documented
    keyword-only attributes (see ``_EXCEPTION_EXTRA_ATTRS``) so the UI
    can branch on them after round-tripping through the RPC layer.
    """
    extra: dict[str, Any] = {}
    for key in _EXCEPTION_EXTRA_ATTRS:
        if hasattr(exc, key):
            val = getattr(exc, key)
            if _safe_encodable(val):
                extra[key] = encode(val)
    return {
        "__type__": "Exception",
        "class": type(exc).__name__,
        "message": str(exc),
        "args": [encode(a) for a in exc.args if _safe_encodable(a)],
        "extra": extra,
    }


def _safe_encodable(value: Any) -> bool:
    try:
        encode(value)
        return True
    except TypeError:
        return False


def decode_exception(payload: dict[str, Any]) -> BaseException:
    """Reconstruct an exception from `encode_exception` output.

    SRV-05 FIX: rebuild richer exceptions (ImportValidationError with
    row+reason, OCC errors with post_network_error flag, etc.) by
    consulting the ``extra`` dict and setattr-ing the keyword-only
    attributes onto the reconstructed instance.
    """
    name = payload.get("class", "Exception")
    msg = payload.get("message", "")
    cls = exception_registry().get(name)
    if cls is None:
        return RuntimeError(f"{name}: {msg}")
    extra = payload.get("extra") or {}
    # Normalise extras via decode so nested datetime/Decimal survive.
    try:
        decoded_extra: dict[str, Any] = {k: decode(v) for k, v in extra.items()}
    except Exception:
        decoded_extra = {}

    exc: BaseException | None = None
    # Special constructor signatures.
    try:
        if name == "ImportValidationError" and "row" in decoded_extra and "reason" in decoded_extra:
            exc = cls(row=int(decoded_extra["row"]), reason=str(decoded_extra["reason"]))
    except Exception:
        exc = None

    if exc is None:
        try:
            if cls.__init__ is object.__init__:
                exc = cls()
            else:
                exc = cls(msg)
        except TypeError:
            try:
                args = [decode(a) for a in payload.get("args", [])]
                exc = cls(*args)
            except Exception:
                return RuntimeError(f"{name}: {msg}")

    # Attach the remaining keyword-only attributes — best-effort: silently
    # skip anything the target class forbids (e.g. __slots__ without the slot).
    for k, v in decoded_extra.items():
        try:
            setattr(exc, k, v)
        except (AttributeError, TypeError):
            pass
    return exc


# ── JSON helpers ─────────────────────────────────────────────────────────
def dumps(obj: Any) -> str:
    """Serialize ``obj`` to a JSON string for RPC transport.

    ``allow_nan=False`` is load-bearing: Python's stdlib json accepts
    ``NaN`` / ``Infinity`` / ``-Infinity`` by default — strictly
    non-standard JSON — and the receiving end faithfully reconstructs
    them. NaN then poisons every downstream equality check because
    ``float('nan') == float('nan')`` is ``False``. A single division
    by zero in a statistics helper would silently travel over the
    wire and break conditional logic on the client (e.g. a deadline
    threshold comparison that never matches, so no notification
    fires). Failing loudly at the serializer catches the bug at the
    source rather than letting it simmer in the data flow.
    """
    return json.dumps(encode(obj), ensure_ascii=False, allow_nan=False)


def loads(text: str) -> Any:
    """Deserialize an RPC JSON string.

    Note: the stdlib ``json.loads`` still accepts non-standard
    literals like ``NaN`` and ``Infinity`` from a peer. Enforcing
    rejection on the read side is the peer's responsibility (see
    ``dumps``); tightening ``loads`` as well would break during a
    rolling upgrade where an old server is still emitting them.
    """
    return decode(json.loads(text))

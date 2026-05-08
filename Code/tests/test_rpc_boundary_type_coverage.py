"""2026-04-23 — Build-time tripwire over the RPC serialization boundary.

Why this exists
---------------

The RPC codec (``utils/rpc_types.py::encode``) is a strict allowlist:
unknown types raise ``TypeError: Cannot encode object of type X`` at
the moment a call hits the wire. Three production incidents in 2026
shared this class of bug:

  * ``DeadlineStatus`` enum leaked from ``cases_db.get_all_with_status``.
  * ``numpy.int64`` / ``numpy.float64`` leaked from ``excel_importer.read_file``.
  * ``frozenset[str]`` leaked from ``import_validator.validate`` and
    ``column_meta_db.get_allowed_fields``.

Each was discovered by a user seeing "Could not process the file
data …" in a dialog. By then the damage (broken import, stuck
user) was already done.

What this file pins
-------------------

Every function on the RPC allowlist (``server.rpc_app.READ_FUNCTIONS``
∪ ``WRITE_FUNCTIONS``) is inspected for its parameter + return type
annotations. Each terminal type reached by recursive unwrapping of
generic containers (``list[X]``, ``dict[K, V]``, ``X | Y``,
``Optional[X]``, ``set[X]``, ``frozenset[X]``, ``tuple[X, ...]``) is
checked against the encoder's supported-type set. Every dataclass
registered in ``utils.rpc_types.DATACLASS_REGISTRY`` gets the same
treatment on its fields.

If the test fails:

  1. Locate the function / field the failure message points to.
  2. Decide: (a) add encoder support in ``utils/rpc_types.py``, OR
     (b) normalise the value at the source before it reaches the
     boundary (see ``excel_importer._clean_value`` for the numpy
     precedent), OR (c) if the annotation is imprecise — e.g. ``str |
     Path`` where clients always pass ``str`` — narrow the annotation
     to the encoder-safe type.

The test does NOT run anything; it reads annotations only. It is
cheap enough to run on every CI invocation.
"""

from __future__ import annotations

import dataclasses
import datetime
import enum
import importlib
import inspect
import pathlib
import types
import typing
from decimal import Decimal

import pytest

from server import rpc_app
from utils import rpc_types


# ── What the encoder currently supports (terminal leaves only) ─────────

_ENCODER_SUPPORTED_TERMINALS: frozenset[type] = frozenset({
    # Primitives handled at encode() line 100 (isinstance tuple).
    type(None),
    bool, int, float, str,
    # stdlib datetime types (encode line 102-105)
    datetime.datetime,
    datetime.date,
    # Decimal + bytes (encode line 106-109)
    Decimal,
    bytes,
    # Container types — elements checked recursively, the containers
    # themselves are always encoder-safe.
    set, frozenset, tuple, dict, list,
})

# Any ``type`` object NOT in _ENCODER_SUPPORTED_TERMINALS is accepted
# if it is:
#   * a subclass of enum.Enum (encode line 128 handles this via
#     isinstance check; ENUM_REGISTRY is only used by the decoder).
#   * a dataclass REGISTERED in rpc_types.DATACLASS_REGISTRY.
# Everything else is a gap.


# ── Documented safe exceptions ────────────────────────────────────────

# Parameter names that NEVER reach the encoder for a given qualified
# function because the client-side proxy intercepts them before the
# RPC payload is built. See ``modules/api_client.py::_start_import_session``
# lines 1729-1730 for the canonical precedent.
_EXEMPT_PARAMS: dict[str, frozenset[str]] = {
    "import_writer.write": frozenset({"progress_callback", "cancel_event"}),
}


# Types that appear in annotations today but are narrowed to a
# supported type before crossing the RPC boundary. Document them
# here with a rationale; a future change that re-introduces one of
# these types over RPC (e.g. returning a Path from a new function)
# will still be caught because the narrowing is by convention,
# not by structural enforcement.
#
# Keep this list SHORT. The moment it grows beyond a handful of
# entries, treat it as a signal that the boundary's annotation
# hygiene is drifting and narrow the offending annotations instead.
_SAFE_BY_CLIENT_NARROWING: frozenset[type] = frozenset({
    # excel_importer.read_file / get_sheet_names / get_headers, and
    # excel_exporter.export_cases all annotate their path param as
    # ``str | Path``. The client always sends ``str`` (post-staging
    # through upload_staging.stage_promote which returns str).
    # A stricter fix would narrow the annotation; deferred because
    # the same signature is also called locally in standalone mode
    # with a Path, and widening there costs ergonomics without a
    # safety win (standalone mode never serialises).
    pathlib.Path,
    # ``pathlib.PurePath`` is an ancestor; unused in practice but
    # listed for completeness so subclasses don't trip the test.
    pathlib.PurePath,
})


# ── Helpers ────────────────────────────────────────────────────────────

def _enumerate_allowlist() -> list[tuple[str, str]]:
    """All (module, function) pairs exposed on the RPC surface."""
    out: set[tuple[str, str]] = set()
    for mod, funcs in rpc_app.READ_FUNCTIONS.items():
        for fn in funcs:
            out.add((mod, fn))
    for mod, funcs in rpc_app.WRITE_FUNCTIONS.items():
        for fn in funcs:
            out.add((mod, fn))
    return sorted(out)


def _is_registered_dataclass(tp: type) -> bool:
    return any(tp is reg for reg in rpc_types.DATACLASS_REGISTRY.values())


def _is_enum_subclass(tp: object) -> bool:
    return isinstance(tp, type) and issubclass(tp, enum.Enum)


def _terminal_is_supported(tp: object) -> bool:
    """True if ``tp`` is directly encoder-safe (not counting recursion)."""
    if tp is typing.Any:
        # ``Any`` is a contract opt-out — the annotator accepted
        # responsibility. We don't flag.
        return True
    if isinstance(tp, typing.TypeVar):
        # TypeVars cannot be inspected statically; treat as Any.
        return True
    if not isinstance(tp, type):
        return False
    if tp in _ENCODER_SUPPORTED_TERMINALS:
        return True
    if tp in _SAFE_BY_CLIENT_NARROWING:
        return True
    if _is_enum_subclass(tp):
        return True
    if _is_registered_dataclass(tp):
        return True
    return False


def _walk_unsupported(tp: object) -> list[object]:
    """Descend into a type annotation and collect every terminal
    that the encoder cannot handle. Understands ``list[X]``,
    ``dict[K, V]``, ``tuple[X, ...]``, ``set[X]``, ``frozenset[X]``,
    ``Optional[X]``, ``Union[...]``, ``X | Y``. Callable / other
    generics are reported as single terminals (the caller decides
    if an exemption applies).
    """
    origin = typing.get_origin(tp)
    args = typing.get_args(tp)

    # Union and PEP 604 ``X | Y``
    if origin in (typing.Union, types.UnionType):
        bad: list[object] = []
        for a in args:
            bad.extend(_walk_unsupported(a))
        return bad

    # Generic container — treat container as supported (list/dict/
    # set/tuple/frozenset) but walk element types.
    if origin is not None:
        container_supported = origin in _ENCODER_SUPPORTED_TERMINALS or (
            # typing.List/Dict aliases in rare Py <3.9 code.
            isinstance(origin, type) and origin in _ENCODER_SUPPORTED_TERMINALS
        )
        if not container_supported:
            # e.g. Callable, Iterable, Sequence (abstract), NamedTuple —
            # not natively encodable.
            return [tp]
        bad = []
        for a in args:
            if a is Ellipsis:
                continue
            bad.extend(_walk_unsupported(a))
        return bad

    # Terminal
    if _terminal_is_supported(tp):
        return []
    return [tp]


def _format_unsupported(items: list[object]) -> str:
    parts: list[str] = []
    for it in items:
        if isinstance(it, type):
            parts.append(f'{it.__module__}.{it.__qualname__}')
        else:
            parts.append(repr(it))
    return ', '.join(parts)


def _resolve_function(module_name: str, func_name: str):
    mod = importlib.import_module(f'modules.{module_name}')
    return getattr(mod, func_name, None)


# ── TIER 1 — every allowlisted function's signature ────────────────────

@pytest.mark.parametrize(
    'module_name,func_name',
    _enumerate_allowlist(),
)
def test_rpc_function_annotations_are_encoder_safe(module_name, func_name):
    """Every parameter and return annotation of every RPC-exposed
    function must resolve to encoder-supported terminal types.

    If this fails: either add encoder support in utils/rpc_types.py,
    normalise at the source before the call (see excel_importer
    _clean_value for the numpy precedent), OR narrow the annotation
    so it no longer admits the unsupported type.
    """
    func = _resolve_function(module_name, func_name)
    if func is None:
        pytest.skip(
            f'{module_name}.{func_name}: function not found in '
            f'modules.{module_name}. Dead allowlist entry — should '
            f'be removed from server/rpc_app.py READ/WRITE_FUNCTIONS.'
        )

    qualified = f'{module_name}.{func_name}'
    exempt_params = _EXEMPT_PARAMS.get(qualified, frozenset())

    try:
        hints = typing.get_type_hints(func, include_extras=False)
    except Exception as exc:
        pytest.fail(
            f'{qualified}: could not resolve annotations '
            f'({type(exc).__name__}: {exc}). Forward references '
            f'or missing imports in the function signature?'
        )

    sig = inspect.signature(func)
    failures: list[str] = []

    for param_name, param in sig.parameters.items():
        if param_name in exempt_params:
            continue
        if param_name not in hints:
            # No annotation — we don't enforce; match is by
            # convention. Move on.
            continue
        bad = _walk_unsupported(hints[param_name])
        if bad:
            failures.append(
                f'  param {param_name!r}: {_format_unsupported(bad)}'
            )

    if 'return' in hints:
        bad = _walk_unsupported(hints['return'])
        if bad:
            failures.append(
                f'  return: {_format_unsupported(bad)}'
            )

    assert not failures, (
        f'{qualified}: annotations include types the encoder does '
        f'not support. This is the exact class of bug that caused the '
        f'2026-04-23 production incidents (DeadlineStatus, numpy, '
        f'frozenset). Either add encoder support, normalise at the '
        f'source, or narrow the annotation.\n'
        + '\n'.join(failures)
    )


# ── TIER 2 — registered dataclass fields ──────────────────────────────

@pytest.mark.parametrize(
    'dc_name',
    sorted(rpc_types.DATACLASS_REGISTRY),
)
def test_registered_dataclass_fields_are_encoder_safe(dc_name):
    """Every field of every dataclass in DATACLASS_REGISTRY must
    resolve to encoder-supported terminal types. The encoder
    recurses into dataclass fields at encode time (``_build_exception
    _registry`` line 141), so an unsupported field type breaks the
    entire round-trip.
    """
    cls = rpc_types.DATACLASS_REGISTRY[dc_name]
    assert dataclasses.is_dataclass(cls), (
        f'{dc_name} is in DATACLASS_REGISTRY but is not a dataclass.'
    )

    try:
        hints = typing.get_type_hints(cls)
    except Exception as exc:
        pytest.fail(
            f'{dc_name}: could not resolve field annotations '
            f'({type(exc).__name__}: {exc}).'
        )

    failures: list[str] = []
    for field in dataclasses.fields(cls):
        if field.name not in hints:
            continue
        bad = _walk_unsupported(hints[field.name])
        if bad:
            failures.append(
                f'  field {field.name!r}: {_format_unsupported(bad)}'
            )

    assert not failures, (
        f'Dataclass {dc_name}: fields include types the encoder '
        f'cannot handle. Either add encoder support or change the '
        f'field type to a supported one.\n'
        + '\n'.join(failures)
    )


# ── TIER 3 — smoke round-trip over the supported-type set ────────────

class TestEncoderRoundTripSmoke:
    """One sample per supported terminal type, encode→decode, verify
    equality. Catches silent drift between the encoder and decoder
    (e.g. if someone adds a new __type__ to encode without the
    matching decode branch)."""

    def test_primitives_round_trip(self):
        for sample in [None, True, False, 0, 1, -1, 0.0, 1.5, '', 'hello']:
            assert rpc_types.decode(rpc_types.encode(sample)) == sample

    def test_stdlib_types_round_trip(self):
        dt = datetime.datetime(2026, 4, 23, 15, 52, 4)
        d = datetime.date(2026, 4, 23)
        dec = Decimal('12.345')
        b = b'binary\x00bytes'
        for sample in [dt, d, dec, b]:
            assert rpc_types.decode(rpc_types.encode(sample)) == sample

    def test_containers_round_trip(self):
        s = {1, 'a', 3.14}
        fs = frozenset({'x', 'y'})
        tp = (1, 'two', 3.0)
        d = {'a': 1, 'b': [2, {'c': 3}]}
        lst = [1, 'two', {'three': 3}]
        for sample in [s, fs, tp, d, lst]:
            back = rpc_types.decode(rpc_types.encode(sample))
            assert back == sample
            assert type(back) is type(sample), (
                f'container type drifted: {type(sample).__name__} → '
                f'{type(back).__name__} — the encoder or decoder lost '
                f'type information.'
            )

    def test_enum_round_trip(self):
        from utils.deadline_status import DeadlineStatus
        for member in DeadlineStatus:
            back = rpc_types.decode(rpc_types.encode(member))
            assert back == member
            assert type(back) is DeadlineStatus

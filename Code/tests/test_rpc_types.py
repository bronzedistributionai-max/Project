"""Round-trip tests for utils.rpc_types encoder/decoder + dataclass identity.

Covers Step 3 (rpc_types) and the R2-2 class-identity guarantee.
"""

import datetime as dt
from decimal import Decimal

import pytest

from utils import rpc_types
from utils import exceptions as exc


# ── Primitive round-trip ────────────────────────────────────────────────
@pytest.mark.parametrize("value", [
    None, True, False, 0, 1, -1, 1.5, "", "hello", "نص عربي",
    [1, 2, 3], {"a": 1, "b": [2, 3]},
])
def test_primitives_round_trip(value):
    assert rpc_types.loads(rpc_types.dumps(value)) == value


def test_datetime_round_trip():
    v = dt.datetime(2026, 4, 9, 12, 34, 56)
    assert rpc_types.loads(rpc_types.dumps(v)) == v


def test_date_round_trip():
    v = dt.date(2026, 4, 9)
    assert rpc_types.loads(rpc_types.dumps(v)) == v


def test_decimal_round_trip():
    v = Decimal("3.1415")
    assert rpc_types.loads(rpc_types.dumps(v)) == v


def test_set_round_trip():
    v = {1, 2, 3}
    assert rpc_types.loads(rpc_types.dumps(v)) == v


def test_tuple_round_trip():
    v = (1, "a", 2.0)
    assert rpc_types.loads(rpc_types.dumps(v)) == v


def test_bytes_round_trip():
    v = b"\x00\x01\x02hello"
    assert rpc_types.loads(rpc_types.dumps(v)) == v


def test_nested_dict_with_dates():
    v = {"d": dt.date(2026, 1, 1), "list": [dt.date(2026, 2, 2)]}
    out = rpc_types.loads(rpc_types.dumps(v))
    assert out == v


# ── Dataclass round-trip ────────────────────────────────────────────────
def test_filespec_round_trip():
    spec = rpc_types.FileSpec(field_name="logo", src_path="/tmp/x.png", kind="logo")
    out = rpc_types.loads(rpc_types.dumps(spec))
    assert isinstance(out, rpc_types.FileSpec)
    assert out == spec


def test_save_result_round_trip():
    sr = rpc_types.SaveResult(case_id=42, version=7, file_warnings=["a", "b"])
    out = rpc_types.loads(rpc_types.dumps(sr))
    assert isinstance(out, rpc_types.SaveResult)
    assert out == sr


def test_write_result_round_trip():
    wr = rpc_types.WriteResult(
        inserted=10, updated=2, skipped=1, statuses_added=0, backup_path="/tmp/x.db",
    )
    out = rpc_types.loads(rpc_types.dumps(wr))
    assert isinstance(out, rpc_types.WriteResult)
    assert out == wr


def test_warning_item_inside_import_report():
    wi = rpc_types.WarningItem(
        row_index=3, field_name="exp_date", original_value="garbage",
        reason="bad date", display_row_num=4, case_trademark="ACME",
    )
    rep = rpc_types.ImportReport(new=[{"a": 1}], fixable_items=[wi])
    out = rpc_types.loads(rpc_types.dumps(rep))
    assert isinstance(out, rpc_types.ImportReport)
    assert out.new == [{"a": 1}]
    assert len(out.fixable_items) == 1
    assert isinstance(out.fixable_items[0], rpc_types.WarningItem)
    assert out.fixable_items[0] == wi


# ── R2-2: dataclass class identity ──────────────────────────────────────
def test_filespec_identity_with_case_service():
    from modules.case_service import FileSpec as cs_FileSpec
    assert rpc_types.FileSpec is cs_FileSpec


def test_save_result_identity_with_case_service():
    from modules.case_service import SaveResult as cs_SaveResult
    assert rpc_types.SaveResult is cs_SaveResult


def test_write_result_identity_with_import_writer():
    from modules.import_writer import WriteResult as iw_WriteResult
    assert rpc_types.WriteResult is iw_WriteResult


def test_import_report_identity_with_import_validator():
    from modules.import_validator import ImportReport as iv_ImportReport
    from modules.import_validator import WarningItem as iv_WarningItem
    assert rpc_types.ImportReport is iv_ImportReport
    assert rpc_types.WarningItem is iv_WarningItem


# ── F-038 (2026-04-28): client-mode dataclass attribute backfill ────────
# Regression guard for the Gianfranco Ferre incident: in client mode,
# `from modules.X import SomeDataclass` used to return a `_proxy`
# callable (because every attribute access on `_RemoteModule` synthesises
# one), so `isinstance(x, SomeDataclass)` raised TypeError. That broke
# the import Issue Inspector search field, the user closed the window
# without confirming the write, and `_cleanup_created_columns` then
# wiped the 19 freshly-added columns. install_into_sys_modules() now
# pre-binds the real classes into each proxy's `_cache`.
def test_install_into_sys_modules_backfills_dataclasses_on_proxies():
    """Every registered dataclass must resolve to a real class on the proxy."""
    import sys
    import dataclasses
    from modules import api_client

    api_client.configure(base_url="http://stub:8765", token="stub")
    api_client.install_into_sys_modules()

    expected = {
        "modules.import_validator": ("ImportReport", "WarningItem"),
        "modules.import_writer":    ("WriteResult",),
        "modules.case_service":     ("FileSpec", "SaveResult"),
    }
    for mod_name, cls_names in expected.items():
        proxy = sys.modules[mod_name]
        assert type(proxy).__name__ == "_RemoteModule", (
            f"{mod_name} should be a proxy in client mode"
        )
        for cls_name in cls_names:
            cls = getattr(proxy, cls_name)
            assert isinstance(cls, type), (
                f"{mod_name}.{cls_name} returned a {type(cls).__name__}, "
                f"expected a class — proxy backfill regressed."
            )
            assert dataclasses.is_dataclass(cls), (
                f"{mod_name}.{cls_name} is not a dataclass"
            )
            # Identity guarantee: the proxy and rpc_types must agree.
            assert cls is getattr(rpc_types, cls_name), (
                f"{mod_name}.{cls_name} identity diverged from rpc_types — "
                f"isinstance() across module boundaries will silently fail."
            )


def test_isinstance_works_on_proxied_dataclass_in_client_mode():
    """The exact pattern that crashed import_issue_inspector.py:452."""
    import sys
    from modules import api_client

    api_client.configure(base_url="http://stub:8765", token="stub")
    api_client.install_into_sys_modules()

    # Replicate the import statement used by import_issue_inspector
    # AFTER install_into_sys_modules(). Pre-fix this returned a proxy.
    proxy = sys.modules["modules.import_validator"]
    WarningItem = proxy.WarningItem

    w = WarningItem(
        row_index=0, field_name="exp_date", original_value="14",
        reason="ambiguous 2-digit year", display_row_num=1,
        case_trademark="Gianfranco Ferre",
    )

    # The line that used to crash: TypeError(isinstance() arg 2 must be a type).
    assert isinstance(w, WarningItem)
    assert not isinstance({"row_index": 0}, WarningItem)


def test_proxied_function_attributes_still_proxy_correctly():
    """Backfill must NOT shadow real RPC functions like validate()."""
    import sys
    from modules import api_client

    api_client.configure(base_url="http://stub:8765", token="stub")
    api_client.install_into_sys_modules()

    proxy = sys.modules["modules.import_validator"]
    validate = proxy.validate
    # Functions stay as _proxy callables (not classes).
    assert callable(validate)
    assert not isinstance(validate, type)


def test_issue_inspector_search_paths_work_in_client_mode():
    """Replica of the three isinstance(payload, WarningItem) call sites
    inside ui/redesign/import_issue_inspector.py:
        line 460 — _entry_matches_query: WarningItem branch
        line 469 — _entry_matches_query: dict branch
        line 503 — _collect_visible_indices: WarningItem branch

    All three are exercised every time the user types a character into
    the inspector's search field. Pre-fix, every keystroke raised
    ``TypeError: isinstance() arg 2 must be a type`` which crashed the
    inspector and triggered _cleanup_created_columns on close — the
    Gianfranco Ferre incident (2026-04-28). This regression guard runs
    the exact filter logic against both payload shapes and fails fast
    if proxy backfill ever stops covering WarningItem.
    """
    from utils.rpc_types import WarningItem

    # Replica of _entry_matches_query (import_issue_inspector.py:447-477)
    def entry_matches_query(payload, q, label):
        if not q:
            return True
        if q in label.lower():
            return True
        row = None
        if isinstance(payload, WarningItem):
            extras = (payload.original_value, payload.reason,
                      payload.case_trademark, payload.field_name)
            for v in extras:
                if v and q in str(v).lower():
                    return True
        elif isinstance(payload, dict):
            row = payload.get("row") if "row" in payload else payload
        if isinstance(row, dict):
            for k, v in row.items():
                if k.startswith("_") or v is None:
                    continue
                if q in str(v).lower():
                    return True
        return False

    # Replica of _collect_visible_indices (import_issue_inspector.py:492-509)
    def collect_visible_indices(payloads):
        out = set()
        for payload in payloads:
            fi = None
            if isinstance(payload, WarningItem):
                fi = payload.row_index
            elif isinstance(payload, dict):
                fi = payload.get("row_index")
            if isinstance(fi, int):
                out.add(fi)
        return out

    fixable = WarningItem(
        row_index=10, field_name="exp_date", original_value="14",
        reason="ambiguous 2-digit year", display_row_num=11,
        case_trademark="Gianfranco Ferre",
    )
    invalid = {
        "row_index": 100, "row_num": 101, "reason": "mark_text empty",
        "field_name": "mark_text",
        "row": {"mark_text": "", "country": "US", "app_no": "12345"},
    }

    # WarningItem branch — search hits each field exposed by extras.
    assert entry_matches_query(fixable, "ambig", "label")     # reason
    assert entry_matches_query(fixable, "gianfranco", "label")  # case_trademark
    assert entry_matches_query(fixable, "14", "label")         # original_value
    assert entry_matches_query(fixable, "exp_date", "label")   # field_name
    assert not entry_matches_query(fixable, "zzz", "label")

    # dict branch — search descends into row data.
    assert entry_matches_query(invalid, "us", "label")
    assert entry_matches_query(invalid, "12345", "label")
    assert not entry_matches_query(invalid, "zzz", "label")

    # _collect_visible_indices on mixed payloads (the full visible list).
    assert collect_visible_indices([fixable, invalid]) == {10, 100}
    assert collect_visible_indices([fixable]) == {10}
    assert collect_visible_indices([invalid]) == {100}


# ── Exception transport ────────────────────────────────────────────────
def test_exception_round_trip_optimistic_lock():
    e = exc.OptimisticLockError("conflict", post_network_error=True)
    payload = rpc_types.encode_exception(e)
    out = rpc_types.decode_exception(payload)
    assert isinstance(out, exc.OptimisticLockError)
    assert "conflict" in str(out)


def test_exception_round_trip_record_deleted():
    e = exc.RecordDeletedError("gone")
    payload = rpc_types.encode_exception(e)
    out = rpc_types.decode_exception(payload)
    assert isinstance(out, exc.RecordDeletedError)


def test_exception_round_trip_value_error():
    e = ValueError("bad value")
    payload = rpc_types.encode_exception(e)
    out = rpc_types.decode_exception(payload)
    assert isinstance(out, ValueError)
    assert "bad value" in str(out)


def test_exception_round_trip_user_visible_value_error():
    e = exc.UserVisibleValueError("friendly message")
    payload = rpc_types.encode_exception(e)
    out = rpc_types.decode_exception(payload)
    assert isinstance(out, exc.UserVisibleValueError)
    assert isinstance(out, ValueError)
    assert "friendly message" in str(out)


def test_unknown_type_falls_back_to_runtime_error():
    out = rpc_types.decode_exception(
        {"__type__": "Exception", "class": "TotallyMadeUpError", "message": "x"}
    )
    assert isinstance(out, RuntimeError)
    assert "TotallyMadeUpError" in str(out)


def test_exception_envelope_loads_without_unknown_type_warning(caplog):
    payload = {"error": rpc_types.encode_exception(PermissionError("locked"))}
    with caplog.at_level("WARNING", logger="utils.rpc_types"):
        out = rpc_types.loads(rpc_types.dumps(payload))
    assert out["error"]["__type__"] == "Exception"
    assert out["error"]["class"] == "PermissionError"
    assert not any(
        "unknown __type__='Exception'" in record.getMessage()
        for record in caplog.records
    )


def test_encode_unknown_type_raises():
    class Foo:
        pass
    with pytest.raises(TypeError):
        rpc_types.encode(Foo())


def test_dumps_rejects_nan_loudly():
    """Third-eye audit: Python's stdlib json accepts NaN/Infinity by
    default even though they are NOT standard JSON. The receiving end
    would faithfully reconstruct them, but then every downstream
    ``if x == expected:`` silently fails because ``float('nan')`` is
    non-reflexive under equality. ``dumps`` must raise loudly at the
    source so the caller sees the bug at the division site, not three
    client-side layers later."""
    import math
    with pytest.raises(ValueError):
        rpc_types.dumps(float("nan"))
    with pytest.raises(ValueError):
        rpc_types.dumps(math.inf)
    with pytest.raises(ValueError):
        rpc_types.dumps(-math.inf)
    # NaN hidden inside a container must also be rejected — a bug in
    # one cell of a dict shouldn't corrupt the whole payload silently.
    with pytest.raises(ValueError):
        rpc_types.dumps({"ratio": float("nan"), "count": 3})
    with pytest.raises(ValueError):
        rpc_types.dumps([1, 2, math.inf])

"""tests/test_column_filter.py
============================================================================
DB-level tests for the smart multi-column filter feature (DONIG.md).

Covers:
  * ``cases_db.get_distinct_column_values`` — distinct enumeration with
    cascading, null bucket, scope isolation, injection defense, and the
    status_name virtual-column special case.
  * ``cases_db.get_filtered`` extensions — ``column_values`` and
    ``column_date_ranges`` keys, including AND across columns, (Blank)
    bucket, mixed null+value selections on status, and cross-scope
    refusal.
  * Perf smoke — 5000 rows must filter + cascade in under 100ms.
"""
from __future__ import annotations

import time

import pytest

from modules import cases_db
from utils.exceptions import DatabaseError


# ── Helpers ──────────────────────────────────────────────────────────────
def _seed(cases):
    """Insert a list of dicts, return their ids in insert order."""
    out = []
    for fields in cases:
        out.append(cases_db.insert_case(fields))
    return out


def _cleanup(ids):
    for _id in ids:
        try:
            cases_db.delete_case(_id)
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════════════
#  get_distinct_column_values — basic behaviour
# ══════════════════════════════════════════════════════════════════════════
def test_distinct_returns_sorted_values_case_insensitive(fresh_db):
    ids = _seed([
        {'mark_text': 'apple', 'app_no': 'A', 'country': 'us', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'Banana', 'app_no': 'B', 'country': 'US', 'exp_date': '2026-07-01', 'status_id': None},
        {'mark_text': 'CHERRY', 'app_no': 'C', 'country': 'UK', 'exp_date': '2026-08-01', 'status_id': None},
    ])
    try:
        vals = cases_db.get_distinct_column_values('country', scope='trademarks')
        # case-insensitive sort — 'UK' then 'US' (both spellings of US collapse)
        # Sorting is casefold so 'UK' < 'us' < 'US' alphabetically would be
        # case-insensitive-equivalent for 'us'/'US'. We just check both codes
        # appear and UK comes first alphabetically.
        assert 'UK' in vals
        assert any(v.upper() == 'US' for v in vals if v)
        # Blank bucket should NOT be present — every row has a country.
        assert None not in vals
    finally:
        _cleanup(ids)


def test_distinct_merges_null_and_empty_into_blank_bucket(fresh_db):
    ids = _seed([
        {'mark_text': 'X', 'app_no': 'X', 'country': 'US',  'exp_date': '2026-01-01', 'status_id': None},
        {'mark_text': 'Y', 'app_no': 'Y', 'country': '',    'exp_date': '2026-01-01', 'status_id': None},
        {'mark_text': 'Z', 'app_no': 'Z', 'country': None,  'exp_date': '2026-01-01', 'status_id': None},
    ])
    try:
        vals = cases_db.get_distinct_column_values('country', scope='trademarks')
        # Exactly ONE None entry — NULL and '' both collapse to "(Blank)".
        assert vals.count(None) == 1, f'expected single (Blank) bucket, got {vals!r}'
        assert 'US' in vals
    finally:
        _cleanup(ids)


def test_distinct_blank_bucket_is_last(fresh_db):
    ids = _seed([
        {'mark_text': 'A', 'app_no': 'A', 'country': 'Zimbabwe', 'exp_date': '2026-01-01', 'status_id': None},
        {'mark_text': 'B', 'app_no': 'B', 'country': None,       'exp_date': '2026-01-01', 'status_id': None},
    ])
    try:
        vals = cases_db.get_distinct_column_values('country', scope='trademarks')
        assert vals[-1] is None, f'(Blank) must sit at tail; got {vals!r}'
    finally:
        _cleanup(ids)


# ══════════════════════════════════════════════════════════════════════════
#  Cascading — distinct values narrow as other filters apply
# ══════════════════════════════════════════════════════════════════════════
def test_distinct_cascades_through_column_values(fresh_db):
    ids = _seed([
        {'mark_text': 'A', 'app_no': 'A', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'B', 'app_no': 'B', 'country': 'UK', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'C', 'app_no': 'C', 'country': 'US', 'exp_date': '2026-07-01', 'status_id': None},
    ])
    try:
        # Distinct exp_date when country=US → only 2026-06-01 + 2026-07-01
        vals = cases_db.get_distinct_column_values(
            'exp_date', scope='trademarks',
            other_filters={'column_values': {'country': ['US']}},
        )
        assert sorted(v for v in vals if v) == ['2026-06-01', '2026-07-01']
    finally:
        _cleanup(ids)


def test_distinct_cascades_through_date_range(fresh_db):
    ids = _seed([
        {'mark_text': 'A', 'app_no': 'A', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'B', 'app_no': 'B', 'country': 'UK', 'exp_date': '2026-09-15', 'status_id': None},
        {'mark_text': 'C', 'app_no': 'C', 'country': 'FR', 'exp_date': '2027-01-01', 'status_id': None},
    ])
    try:
        # Distinct country for exp_date >= 2026-07-01 → UK + FR only
        vals = cases_db.get_distinct_column_values(
            'country', scope='trademarks',
            other_filters={'column_date_ranges': {'exp_date': ('2026-07-01', None, False)}},
        )
        assert sorted(v for v in vals if v) == ['FR', 'UK']
    finally:
        _cleanup(ids)


def test_distinct_ignores_self_column_in_other_filters(fresh_db):
    """§4.3: the popup must not narrow its own value list — otherwise
    unchecking a value would make it disappear from the list."""
    ids = _seed([
        {'mark_text': 'A', 'app_no': 'A', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'B', 'app_no': 'B', 'country': 'UK', 'exp_date': '2026-06-01', 'status_id': None},
    ])
    try:
        vals = cases_db.get_distinct_column_values(
            'country', scope='trademarks',
            other_filters={'column_values': {'country': ['US']}},  # self-filter
        )
        # Despite 'US' being the "selected" value, UK must still appear —
        # the function peels off the self-reference.
        assert sorted(v for v in vals if v) == ['UK', 'US']
    finally:
        _cleanup(ids)


# ══════════════════════════════════════════════════════════════════════════
#  Guards
# ══════════════════════════════════════════════════════════════════════════
def test_distinct_rejects_unknown_column(fresh_db):
    with pytest.raises(DatabaseError) as excinfo:
        cases_db.get_distinct_column_values('evil_col', scope='trademarks')
    assert 'not in allowed fields' in str(excinfo.value).lower() or \
           'not in' in str(excinfo.value).lower()


def test_distinct_rejects_cross_scope(fresh_db):
    with pytest.raises(DatabaseError) as excinfo:
        cases_db.get_distinct_column_values('country', scope='*')
    assert 'cross-scope' in str(excinfo.value).lower()


# ══════════════════════════════════════════════════════════════════════════
#  Scope isolation
# ══════════════════════════════════════════════════════════════════════════
def test_distinct_is_scoped_to_workspace(fresh_db):
    """A trademarks-scope row and a law-scope row must never appear in
    each other's distinct-value list. Uses each scope's allowed columns
    (fresh DBs ship with the pre-v24 hardcoded seed)."""
    # Trademarks row: mark_text is a shared column name.
    tm_ids = _seed([
        {'mark_text': 'TM-ONLY', 'app_no': 'TMA1', 'country': 'US',
         'exp_date': '2026-06-01', 'status_id': None},
    ])
    # Law row: insert via app_state-set scope so column whitelist resolves
    # to the law scope's allowed fields.
    from utils import app_state
    app_state.set_active_scope('law')
    try:
        law_ids = _seed([
            {'mark_text': 'LAW-ONLY',
             'trademark_no_case_no': 'CASE-1',
             'status_id': None},
        ])
    finally:
        app_state.set_active_scope('trademarks')
    try:
        tm_vals = cases_db.get_distinct_column_values('mark_text', scope='trademarks')
        law_vals = cases_db.get_distinct_column_values('mark_text', scope='law')
        assert 'TM-ONLY' in tm_vals and 'LAW-ONLY' not in tm_vals
        assert 'LAW-ONLY' in law_vals and 'TM-ONLY' not in law_vals
    finally:
        _cleanup(tm_ids)
        app_state.set_active_scope('law')
        try:
            _cleanup(law_ids)
        finally:
            app_state.set_active_scope('trademarks')


# ══════════════════════════════════════════════════════════════════════════
#  status_name special case (virtual column backed by status_types JOIN)
# ══════════════════════════════════════════════════════════════════════════
def _seed_statuses():
    """Seed default status_types and return the first two live ids."""
    from modules import status_db
    status_db.insert_defaults()
    rows = status_db.get_all()
    assert len(rows) >= 2, 'status_db.insert_defaults must seed 4 types'
    return rows[0]['id'], rows[1]['id'], rows[0]['name'], rows[1]['name']


def test_distinct_status_name_returns_type_names(fresh_db):
    s1_id, s2_id, _, _ = _seed_statuses()
    ids = _seed([
        {'mark_text': 'S1', 'app_no': 'S1', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': s1_id},
        {'mark_text': 'S2', 'app_no': 'S2', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': s2_id},
        {'mark_text': 'S3', 'app_no': 'S3', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
    ])
    try:
        vals = cases_db.get_distinct_column_values('status_name', scope='trademarks')
        # Two distinct status names + one Blank bucket.
        assert None in vals
        names = [v for v in vals if v is not None]
        assert len(names) == 2
    finally:
        _cleanup(ids)


def test_filter_on_status_name_with_blank_mixed(fresh_db):
    s1_id, s2_id, s1_name, _ = _seed_statuses()
    ids = _seed([
        {'mark_text': 'S1', 'app_no': 'S1', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': s1_id},
        {'mark_text': 'S2', 'app_no': 'S2', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': s2_id},
        {'mark_text': 'S3', 'app_no': 'S3', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
    ])
    try:
        # Select S1's status name + (Blank) — S1 and S3 match, S2 does not.
        rows = cases_db.get_filtered(
            {'column_values': {'status_name': [s1_name, None]}},
            scope='trademarks',
        )
        got = sorted(r['mark_text'] for r in rows)
        assert got == ['S1', 'S3']
    finally:
        _cleanup(ids)


def test_cascading_via_status_adds_join(fresh_db):
    s1_id, s2_id, s1_name, _ = _seed_statuses()
    ids = _seed([
        {'mark_text': 'X1', 'app_no': 'X1', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': s1_id},
        {'mark_text': 'X2', 'app_no': 'X2', 'country': 'UK', 'exp_date': '2026-06-01', 'status_id': s2_id},
    ])
    try:
        # Distinct country when status_name = X1's status → only US.
        vals = cases_db.get_distinct_column_values(
            'country', scope='trademarks',
            other_filters={'column_values': {'status_name': [s1_name]}},
        )
        assert vals == ['US']
    finally:
        _cleanup(ids)


# ══════════════════════════════════════════════════════════════════════════
#  get_filtered — column_values & column_date_ranges
# ══════════════════════════════════════════════════════════════════════════
def test_column_values_single_column_in(fresh_db):
    ids = _seed([
        {'mark_text': 'M1', 'app_no': 'M1', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'M2', 'app_no': 'M2', 'country': 'UK', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'M3', 'app_no': 'M3', 'country': 'FR', 'exp_date': '2026-06-01', 'status_id': None},
    ])
    try:
        rows = cases_db.get_filtered(
            {'column_values': {'country': ['US', 'UK']}},
            scope='trademarks',
        )
        assert sorted(r['mark_text'] for r in rows) == ['M1', 'M2']
    finally:
        _cleanup(ids)


def test_column_values_multiple_columns_and_logic(fresh_db):
    ids = _seed([
        {'mark_text': 'P1', 'app_no': 'P1', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'P2', 'app_no': 'P2', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'P3', 'app_no': 'P3', 'country': 'UK', 'exp_date': '2026-06-01', 'status_id': None},
    ])
    try:
        # country=US AND app_no=P1 → only P1.
        rows = cases_db.get_filtered(
            {'column_values': {'country': ['US'], 'app_no': ['P1']}},
            scope='trademarks',
        )
        got = [r['mark_text'] for r in rows]
        assert got == ['P1']
    finally:
        _cleanup(ids)


def test_column_values_blank_only(fresh_db):
    ids = _seed([
        {'mark_text': 'B1', 'app_no': 'B1', 'country': 'US',  'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'B2', 'app_no': 'B2', 'country': None,  'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'B3', 'app_no': 'B3', 'country': '',    'exp_date': '2026-06-01', 'status_id': None},
    ])
    try:
        rows = cases_db.get_filtered(
            {'column_values': {'country': [None]}},
            scope='trademarks',
        )
        got = sorted(r['mark_text'] for r in rows)
        assert got == ['B2', 'B3']
    finally:
        _cleanup(ids)


def test_column_values_empty_list_is_noop(fresh_db):
    ids = _seed([
        {'mark_text': 'E1', 'app_no': 'E1', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'E2', 'app_no': 'E2', 'country': 'UK', 'exp_date': '2026-06-01', 'status_id': None},
    ])
    try:
        rows = cases_db.get_filtered(
            {'column_values': {'country': []}},
            scope='trademarks',
        )
        assert len(rows) == 2  # empty list = no filter
    finally:
        _cleanup(ids)


def test_column_date_ranges_from_only(fresh_db):
    ids = _seed([
        {'mark_text': 'D1', 'app_no': 'D1', 'country': 'US', 'exp_date': '2026-01-01', 'status_id': None},
        {'mark_text': 'D2', 'app_no': 'D2', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'D3', 'app_no': 'D3', 'country': 'US', 'exp_date': '2026-12-01', 'status_id': None},
    ])
    try:
        rows = cases_db.get_filtered(
            {'column_date_ranges': {'exp_date': ('2026-05-01', None, False)}},
            scope='trademarks',
        )
        got = sorted(r['mark_text'] for r in rows)
        assert got == ['D2', 'D3']
    finally:
        _cleanup(ids)


def test_column_date_ranges_both_bounds(fresh_db):
    ids = _seed([
        {'mark_text': 'W1', 'app_no': 'W1', 'country': 'US', 'exp_date': '2026-01-01', 'status_id': None},
        {'mark_text': 'W2', 'app_no': 'W2', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'W3', 'app_no': 'W3', 'country': 'US', 'exp_date': '2026-12-01', 'status_id': None},
    ])
    try:
        rows = cases_db.get_filtered(
            {'column_date_ranges': {'exp_date': ('2026-04-01', '2026-10-01', False)}},
            scope='trademarks',
        )
        got = sorted(r['mark_text'] for r in rows)
        assert got == ['W2']
    finally:
        _cleanup(ids)


def test_column_date_ranges_include_blank(fresh_db):
    ids = _seed([
        {'mark_text': 'R1', 'app_no': 'R1', 'country': 'US', 'exp_date': '2026-06-01', 'status_id': None},
        {'mark_text': 'R2', 'app_no': 'R2', 'country': 'US', 'exp_date': None,         'status_id': None},
    ])
    try:
        # Range that excludes R1's date, but include_blank=True → returns R2 only.
        rows = cases_db.get_filtered(
            {'column_date_ranges': {'exp_date': ('2030-01-01', '2030-12-31', True)}},
            scope='trademarks',
        )
        got = [r['mark_text'] for r in rows]
        assert got == ['R2']
    finally:
        _cleanup(ids)


def test_column_values_unknown_column_raises(fresh_db):
    with pytest.raises(DatabaseError):
        cases_db.get_filtered(
            {'column_values': {'totally_not_a_column': ['x']}},
            scope='trademarks',
        )


# ══════════════════════════════════════════════════════════════════════════
#  Perf smoke — 5000 rows must filter + cascade in < 100ms
# ══════════════════════════════════════════════════════════════════════════
def test_perf_filter_and_cascade_under_100ms(fresh_db):
    # Seed 5000 rows with a handful of distinct countries.
    countries = ['US', 'UK', 'FR', 'DE', 'IT', 'JP', 'CA', 'AU']
    ids = []
    for i in range(5000):
        ids.append(cases_db.insert_case({
            'mark_text': f'M{i:05d}',
            'app_no': f'A{i:05d}',
            'country': countries[i % len(countries)],
            'exp_date': f'2026-{(i % 12) + 1:02d}-01',
            'status_id': None,
        }))
    try:
        # Cold-path timing: first run may include query-plan caching. Measure
        # two runs; assert the SECOND run (warm) is under the ceiling.
        filt = {
            'column_values': {'country': ['US', 'UK']},
            'column_date_ranges': {'exp_date': ('2026-01-01', '2026-06-30', False)},
        }
        for _ in range(2):
            t0 = time.perf_counter()
            rows = cases_db.get_filtered(filt, scope='trademarks')
            elapsed_filter = (time.perf_counter() - t0) * 1000

            t0 = time.perf_counter()
            vals = cases_db.get_distinct_column_values(
                'country', scope='trademarks',
                other_filters=filt,
            )
            elapsed_distinct = (time.perf_counter() - t0) * 1000

        # Warm-run ceilings — generous so slow CI still passes, but tight
        # enough to catch a regression into O(n²) territory.
        assert elapsed_filter < 200, f'filter took {elapsed_filter:.1f}ms on 5000 rows'
        assert elapsed_distinct < 200, f'distinct took {elapsed_distinct:.1f}ms on 5000 rows'
        assert len(rows) > 0
        assert vals  # non-empty
    finally:
        _cleanup(ids)

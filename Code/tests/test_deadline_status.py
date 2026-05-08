"""Tests for utils.deadline_status — classify() and DeadlineStatus enum.

Priority 3: classify() is used everywhere (cases_db, logic, notifier, colors).
"""

import pytest

from utils.deadline_status import DeadlineStatus, classify


# ── Standard classification ───────────────────────────────────────────

@pytest.mark.parametrize('days, is_na, danger, alert, expected', [
    # N/A — always NA regardless of days
    (None, True,  30, 90, DeadlineStatus.NA),
    (0,    True,  30, 90, DeadlineStatus.NA),
    (100,  True,  30, 90, DeadlineStatus.NA),
    (-5,   True,  30, 90, DeadlineStatus.NA),

    # days is None (no deadline, not NA) → NA
    (None, False, 30, 90, DeadlineStatus.NA),

    # Expired — negative days
    (-1,   False, 30, 90, DeadlineStatus.EXPIRED),
    (-100, False, 30, 90, DeadlineStatus.EXPIRED),

    # Danger — 0 <= days <= danger_threshold
    (0,    False, 30, 90, DeadlineStatus.DANGER),
    (1,    False, 30, 90, DeadlineStatus.DANGER),
    (30,   False, 30, 90, DeadlineStatus.DANGER),

    # Warning — danger < days <= alert
    (31,   False, 30, 90, DeadlineStatus.WARNING),
    (60,   False, 30, 90, DeadlineStatus.WARNING),
    (90,   False, 30, 90, DeadlineStatus.WARNING),

    # Safe — days > alert
    (91,   False, 30, 90, DeadlineStatus.SAFE),
    (365,  False, 30, 90, DeadlineStatus.SAFE),
])
def test_classify_standard(days, is_na, danger, alert, expected):
    assert classify(days, is_na, danger, alert) == expected


# ── Boundary values ───────────────────────────────────────────────────

def test_classify_boundary_danger_equals_zero():
    """danger_threshold=0 means only expired cases are DANGER."""
    assert classify(0, False, 0, 90) == DeadlineStatus.DANGER
    assert classify(1, False, 0, 90) == DeadlineStatus.WARNING


def test_classify_boundary_alert_equals_danger():
    """When alert == danger, guard adjusts danger to alert-1 so WARNING is reachable."""
    # danger is auto-adjusted from 30 to 29, so days=30 is WARNING (30 <= 30)
    assert classify(30, False, 30, 30) == DeadlineStatus.WARNING
    assert classify(31, False, 30, 30) == DeadlineStatus.SAFE
    # days=29 is still DANGER (29 <= 29, adjusted danger)
    assert classify(29, False, 30, 30) == DeadlineStatus.DANGER


def test_classify_very_large_days():
    assert classify(99999, False, 30, 90) == DeadlineStatus.SAFE


def test_classify_day_zero_is_danger_not_expired():
    """Day 0 (today is deadline) should be DANGER, not EXPIRED."""
    assert classify(0, False, 30, 90) == DeadlineStatus.DANGER

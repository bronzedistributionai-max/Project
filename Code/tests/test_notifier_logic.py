"""
tests/test_notifier_logic.py — Unit tests for notifier._get_status_text (pure logic, no CTk).
"""

import os
import sys

sys.path.insert(0, os.path.abspath('.'))

import pytest
from modules.notifier import _get_status_text
from utils.deadline_status import DeadlineStatus


@pytest.mark.parametrize('status, days, expected', [
    (DeadlineStatus.EXPIRED, -3,   'Expired — 3 days ago'),
    (DeadlineStatus.EXPIRED, None, 'Expired'),
    (DeadlineStatus.DANGER,  5,    'Danger — 5 days remaining'),
    (DeadlineStatus.DANGER,  -2,   'Expired — 2 days ago'),
    (DeadlineStatus.WARNING, 30,   'Warning — 30 days remaining'),
    (DeadlineStatus.SAFE,    120,  'Safe — 120 days remaining'),
    (DeadlineStatus.NA,      None, 'N/A'),
    (None,                   None, 'N/A'),
])
def test_get_status_text(status, days, expected):
    assert _get_status_text(status, days) == expected

import os
import sys

# Setup mock for helpers and database path
sys.path.insert(0, os.path.abspath('.'))

from modules.notifier import _get_status_text
from utils.deadline_status import DeadlineStatus

test_cases = [
    # (status, days, expected_output)
    (DeadlineStatus.EXPIRED, -3, 'Expired — 3 days ago'),
    (DeadlineStatus.EXPIRED, None, 'Expired'),
    (DeadlineStatus.DANGER, 5, 'Danger — 5 days remaining'),
    (DeadlineStatus.DANGER, -2, 'Expired — 2 days ago'),
    (DeadlineStatus.WARNING, 30, 'Warning — 30 days remaining'),
    (DeadlineStatus.SAFE, 120, 'Safe — 120 days remaining'),
    (DeadlineStatus.NA, None, 'N/A'),
    (None, None, 'N/A')
]

print("Testing _get_status_text...")
all_passed = True
for status, days, expected in test_cases:
    result = _get_status_text(status, days)
    if result == expected:
        print(f"  [PASS] status={status}, days={days} -> '{result}'")
    else:
        print(f"  [FAIL] status={status}, days={days} -> Got '{result}', Expected '{expected}'")
        all_passed = False

if all_passed:
    print("All tests passed!")
else:
    print("Some tests failed.")

import os
import sys

# Setup
sys.path.insert(0, os.path.abspath('.'))

from modules import database
from modules import history_db

database.initialize()
print("Testing history_db.get_all parameter validation...")

try:
    print("Testing valid parameter 'changed_by'...")
    rows = history_db.get_all(order_by='changed_by', limit=1)
    print("SUCCESS")
except Exception as e:
    print(f"FAILED with Exception: {type(e).__name__} - {e}")

try:
    print("Testing invalid parameter 'SELECT * FROM cases'...")
    rows = history_db.get_all(order_by='SELECT * FROM cases', limit=1)
    print("FAILED. Expected a ValueError but got results.")
except ValueError as e:
    print(f"SUCCESS properly prevented SQL injection: {e}")
except Exception as e:
    print(f"FAILED with unexpected Exception: {type(e).__name__} - {e}")


import os
import sys

# Setup mock for helpers and database path
sys.path.insert(0, os.path.abspath('.'))

import sqlite3
from modules import database
from modules import import_writer
from utils.setting_keys import ChangeType

database.initialize()
conn = database.get_connection()

# Mock cache
cache = {}

# Test cases
test_rows = [
    {'_unmatched_status_name': 'Good Status 123'},
    {'_unmatched_status_name': 'Dirty Status!@#'},
    {'_unmatched_status_name': 'a' * 150},
    {'_unmatched_status_name': '  Padded Status  '},
]

print("Starting _resolve_status_id test")
for row in test_rows:
    print(f"Testing: '{row['_unmatched_status_name']}'")
    try:
        new_id = import_writer._resolve_status_id(row, cache, conn)
        if new_id:
            print(f"  -> Inserted with ID: {new_id}")
        else:
            print(f"  -> Rejected.")
    except Exception as e:
        print(f"  -> Exception: {e}")

# We don't commit to keep the DB clean
conn.rollback()
print("Done.")

import os
import sys

sys.path.insert(0, os.path.abspath('.'))

from modules import database
from modules import cases_db

database.initialize()
print("Testing get_filtered with multiple status names...")

cases = cases_db.get_filtered({'status_names': ['Expired', 'Danger']})
print(f"Number of cases with 'Expired' or 'Danger' statuses: {len(cases)}")

cases = cases_db.get_filtered({'status_names': ['ThisStatusDoesNotExist1234']})
print(f"Number of cases with non-existent status: {len(cases)}")

if len(cases) == 0:
    print("SUCCESS: Filtering correctly returns an empty list.")
else:
    print("FAILED: Expected empty list but got results!")

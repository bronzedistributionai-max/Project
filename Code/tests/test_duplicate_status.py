import os
import sys

sys.path.insert(0, os.path.abspath('.'))

import sqlite3
from modules import database
from modules import status_db
from utils.exceptions import DatabaseError

database.initialize()

print("Testing status_db duplicate name on update...")
try:
    # We rely on some defaults existing or add two new ones
    id1 = status_db.add("TestStatusOneX")
    id2 = status_db.add("TestStatusTwoY")
    
    print(f"Added statuses: {id1}='TestStatusOneX', {id2}='TestStatusTwoY'")
    
    print("Attempting to rename TestStatusTwoY to TestStatusOneX...")
    try:
        status_db.update(id2, name="TestStatusOneX")
        print("FAIL: Renaming succeeded but should have failed!")
    except DatabaseError as e:
        print(f"SUCCESS: Caught expected DatabaseError: {e}")
        
    print("Attempting to rename to empty string...")
    try:
        status_db.update(id2, name="   ")
        print("FAIL: Empty string succeeded but should have failed!")
    except DatabaseError as e:
        print(f"SUCCESS: Caught expected DatabaseError for empty string: {e}")

finally:
    # Cleanup
    conn = database.get_connection()
    conn.execute("DELETE FROM status_types WHERE name IN ('TestStatusOneX', 'TestStatusTwoY')")
    conn.commit()
    print("Cleanup done.")

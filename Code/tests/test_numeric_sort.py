import os
import sys

sys.path.insert(0, os.path.abspath('.'))

print("Testing _on_sort_column logic...")

# Mocking the sort key logic from main_window.py
NUMERIC_COLUMNS = {'id', 'status_id', 'days_remaining'}

def get_sort_key_func(col: str, sort_reverse: bool):
    def sort_key(pair):
        value = pair[1].get(col)
        is_numeric = col in NUMERIC_COLUMNS or isinstance(value, (int, float))
        if value is None or str(value).strip() == '':
            if is_numeric:
                return float('inf') if not sort_reverse else float('-inf')
            else:
                return '\uffff' if not sort_reverse else ''

        if is_numeric:
            try:
                return float(value)
            except (ValueError, TypeError):
                return float('inf') if not sort_reverse else float('-inf')

        return str(value).lower()
    return sort_key

cases = {
    'item1': {'id': 10, 'days_remaining': 10, 'mark_text': 'Zeta'},
    'item2': {'id': 2, 'days_remaining': 2, 'mark_text': 'Alpha'},
    'item3': {'id': 100, 'days_remaining': -5, 'mark_text': 'Beta'},
    'item4': {'id': 1, 'days_remaining': None, 'mark_text': None},
}

items = list(cases.items())

print("\n--- Ascending Numeric ---")
items.sort(key=get_sort_key_func('days_remaining', False), reverse=False)
for item_id, case in items:
    print(f"ID: {case.get('id')} | Days: {case.get('days_remaining')}")

print("\n--- Descending Numeric ---")
items.sort(key=get_sort_key_func('days_remaining', True), reverse=True)
for item_id, case in items:
    print(f"ID: {case.get('id')} | Days: {case.get('days_remaining')}")

print("\n--- Ascending String ---")
items.sort(key=get_sort_key_func('mark_text', False), reverse=False)
for item_id, case in items:
    print(f"ID: {case.get('id')} | TM: {case.get('mark_text')}")

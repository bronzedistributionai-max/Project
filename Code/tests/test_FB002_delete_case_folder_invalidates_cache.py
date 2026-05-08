"""2026-04-24 — Pattern B finding FB-002 (latent class).

The cache-staleness pattern hunt also surfaced
``file_manager.delete_case_folder`` as a latent case:

    1. ``get_case_folder(case_id)`` caches ``(root, case_id)`` after a
       successful ``mkdir``.
    2. ``delete_case_folder(case_id)`` ``shutil.rmtree``'s the folder
       but does NOT invalidate the cache entry.
    3. A later ``get_case_folder(case_id)`` is a cache hit → returns
       the path WITHOUT mkdir → downstream I/O fails because the
       directory is gone.

Latent today because SQLite AUTOINCREMENT never reuses ``case_id``
values, so no caller queries a deleted-then-reused id. But (a) a
future schema change that reuses ids would trip the trap, and (b)
tests that manually reuse case_ids already do. The fix — one line:
``invalidate_case_folder_cache(case_id)`` on successful delete —
keeps the cache consistent with reality at negligible cost.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def fresh_root(monkeypatch, tmp_path):
    """Point CASE_FILES_DIR at a clean temp dir and clear the cache."""
    from modules import file_manager
    from utils import files_root

    monkeypatch.setattr(files_root, 'get', lambda: tmp_path)
    file_manager._known_case_folders.clear()
    yield tmp_path
    file_manager._known_case_folders.clear()


def test_FB002_delete_case_folder_invalidates_known_folders_cache(fresh_root):
    """FB-002 regression: after delete_case_folder, the cached
    'folder exists' entry for that case_id must be removed so a
    subsequent get_case_folder re-mkdir's."""
    from modules import file_manager

    # Create a folder (populates the cache).
    folder = file_manager.get_case_folder(999)
    assert folder.exists()
    assert any(k[1] == 999 for k in file_manager._known_case_folders), (
        'test precondition: cache should contain the freshly-mkdir\'d case_id'
    )

    # Delete the folder.
    ok = file_manager.delete_case_folder(999)
    assert ok is True
    assert not folder.exists()

    # Cache entry gone.
    assert not any(k[1] == 999 for k in file_manager._known_case_folders), (
        f'FB-002 regression: delete_case_folder did not invalidate the '
        f'cache entry for case_id=999. Cache: '
        f'{file_manager._known_case_folders}'
    )


def test_FB002_subsequent_get_case_folder_remkdirs_after_delete(fresh_root):
    """End-to-end: after delete + a new get_case_folder for the same
    case_id, the folder exists again — mkdir ran because the cache
    didn't short-circuit it."""
    from modules import file_manager

    folder1 = file_manager.get_case_folder(999)
    assert folder1.exists()
    file_manager.delete_case_folder(999)
    assert not folder1.exists()

    # Same case_id reused (simulating a future schema that reuses ids
    # OR a test that manually reuses).
    folder2 = file_manager.get_case_folder(999)
    assert folder2.exists(), (
        'FB-002 regression: get_case_folder served a stale cache hit '
        'and did not re-mkdir. The returned path points at a directory '
        'that no longer exists on disk.'
    )

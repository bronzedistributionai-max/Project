"""Tests for modules.file_manager — file copy, delete, logo, listing.

Uses tmp_path + monkeypatch to redirect CASE_FILES_DIR to an isolated temp folder.
No real database or GUI needed.
"""

import pytest
from pathlib import Path

from modules import file_manager


@pytest.fixture
def case_dir(tmp_path, monkeypatch):
    """Redirect CASE_FILES_DIR to a temp folder for isolation."""
    fake_dir = tmp_path / 'case_files'
    fake_dir.mkdir()
    monkeypatch.setattr(file_manager, 'CASE_FILES_DIR', fake_dir)
    return fake_dir


def _make_file(directory: Path, name: str, content: str = 'data') -> Path:
    """Helper: create a small file in the given directory."""
    f = directory / name
    f.write_text(content, encoding='utf-8')
    return f


# ══════════════════════════════════════════════════════════════════════════
#  get_case_folder
# ══════════════════════════════════════════════════════════════════════════

class TestGetCaseFolder:
    def test_creates_folder(self, case_dir):
        folder = file_manager.get_case_folder(1)
        assert folder.exists()
        assert folder.name == '1'

    def test_returns_same_path_twice(self, case_dir):
        f1 = file_manager.get_case_folder(42)
        f2 = file_manager.get_case_folder(42)
        assert f1 == f2


# ══════════════════════════════════════════════════════════════════════════
#  copy_files
# ══════════════════════════════════════════════════════════════════════════

class TestCopyFiles:
    def test_copy_single_file(self, case_dir, tmp_path):
        src = _make_file(tmp_path, 'doc.pdf', 'pdf content')
        success, errors = file_manager.copy_files(1, [str(src)])
        assert success == 1
        assert errors == []
        assert (case_dir / '1' / 'doc.pdf').exists()

    def test_original_not_moved(self, case_dir, tmp_path):
        src = _make_file(tmp_path, 'keep.txt', 'original')
        file_manager.copy_files(1, [str(src)])
        assert src.exists(), 'Original file should still exist (copy, not move)'

    def test_copy_multiple_files(self, case_dir, tmp_path):
        f1 = _make_file(tmp_path, 'a.txt')
        f2 = _make_file(tmp_path, 'b.txt')
        success, errors = file_manager.copy_files(1, [str(f1), str(f2)])
        assert success == 2
        assert errors == []

    def test_nonexistent_file_error(self, case_dir):
        success, errors = file_manager.copy_files(1, ['/no/such/file.txt'])
        assert success == 0
        assert len(errors) == 1
        assert 'Not found' in errors[0]

    def test_duplicate_name_gets_suffix(self, case_dir, tmp_path):
        src = _make_file(tmp_path, 'dup.txt', 'v1')
        file_manager.copy_files(1, [str(src)])
        # Overwrite source content to verify the copy is distinct
        src.write_text('v2', encoding='utf-8')
        file_manager.copy_files(1, [str(src)])

        folder = case_dir / '1'
        assert (folder / 'dup.txt').exists()
        assert (folder / 'dup_1.txt').exists()

    def test_triple_duplicate(self, case_dir, tmp_path):
        src = _make_file(tmp_path, 'rep.txt', 'data')
        for _ in range(3):
            file_manager.copy_files(1, [str(src)])
        folder = case_dir / '1'
        assert (folder / 'rep.txt').exists()
        assert (folder / 'rep_1.txt').exists()
        assert (folder / 'rep_2.txt').exists()

    def test_empty_list(self, case_dir):
        success, errors = file_manager.copy_files(1, [])
        assert success == 0
        assert errors == []

    def test_mixed_valid_and_invalid(self, case_dir, tmp_path):
        good = _make_file(tmp_path, 'good.txt')
        success, errors = file_manager.copy_files(1, [str(good), '/bad/path.txt'])
        assert success == 1
        assert len(errors) == 1


# ══════════════════════════════════════════════════════════════════════════
#  delete_case_folder
# ══════════════════════════════════════════════════════════════════════════

class TestDeleteCaseFolder:
    def test_delete_existing_folder(self, case_dir, tmp_path):
        src = _make_file(tmp_path, 'f.txt')
        file_manager.copy_files(1, [str(src)])
        assert (case_dir / '1').exists()

        result = file_manager.delete_case_folder(1)
        assert result is True
        assert not (case_dir / '1').exists()

    def test_delete_nonexistent_returns_true(self, case_dir):
        result = file_manager.delete_case_folder(9999)
        assert result is True


# ══════════════════════════════════════════════════════════════════════════
#  copy_logo / get_logo_path
# ══════════════════════════════════════════════════════════════════════════

class TestLogo:
    def test_copy_logo_success(self, case_dir, tmp_path):
        logo = _make_file(tmp_path, 'brand.png', 'image data')
        result = file_manager.copy_logo(1, str(logo))
        assert result == 'brand.png'

        logo_path = file_manager.get_logo_path(1)
        assert logo_path is not None
        assert logo_path.name == 'brand.png'

    def test_copy_logo_replaces_old(self, case_dir, tmp_path):
        old = _make_file(tmp_path, 'old.png', 'old')
        new = _make_file(tmp_path, 'new.png', 'new')

        file_manager.copy_logo(1, str(old))
        file_manager.copy_logo(1, str(new))

        logo_path = file_manager.get_logo_path(1)
        assert logo_path.name == 'new.png'

        # Only one file should exist in logo folder
        logo_folder = case_dir / '1' / 'logo'
        files = [f for f in logo_folder.iterdir() if f.is_file()]
        assert len(files) == 1

    def test_copy_logo_nonexistent_returns_none(self, case_dir):
        result = file_manager.copy_logo(1, '/no/such/image.png')
        assert result is None

    def test_get_logo_path_no_logo(self, case_dir):
        assert file_manager.get_logo_path(999) is None

    def test_get_logo_path_empty_logo_folder(self, case_dir):
        logo_folder = case_dir / '1' / 'logo'
        logo_folder.mkdir(parents=True)
        assert file_manager.get_logo_path(1) is None


# ══════════════════════════════════════════════════════════════════════════
#  list_files
# ══════════════════════════════════════════════════════════════════════════

class TestListFiles:
    def test_no_folder_returns_empty(self, case_dir):
        assert file_manager.list_files(999) == []

    def test_lists_only_files(self, case_dir, tmp_path):
        src = _make_file(tmp_path, 'a.txt')
        file_manager.copy_files(1, [str(src)])
        # Also create logo subfolder (should be excluded)
        logo = _make_file(tmp_path, 'logo.png')
        file_manager.copy_logo(1, str(logo))

        files = file_manager.list_files(1)
        names = [f.name for f in files]
        assert 'a.txt' in names
        assert 'logo' not in names  # directory excluded

    def test_sorted_output(self, case_dir, tmp_path):
        for name in ['c.txt', 'a.txt', 'b.txt']:
            f = _make_file(tmp_path, name, name)
            file_manager.copy_files(1, [str(f)])

        files = file_manager.list_files(1)
        names = [f.name for f in files]
        assert names == sorted(names)


# ══════════════════════════════════════════════════════════════════════════
#  get_file_count
# ══════════════════════════════════════════════════════════════════════════

class TestGetFileCount:
    def test_no_folder_returns_zero(self, case_dir):
        assert file_manager.get_file_count(999) == 0

    def test_counts_files_not_dirs(self, case_dir, tmp_path):
        for name in ['x.txt', 'y.txt']:
            f = _make_file(tmp_path, name)
            file_manager.copy_files(1, [str(f)])
        # Add logo (creates a subdirectory)
        logo = _make_file(tmp_path, 'logo.png')
        file_manager.copy_logo(1, str(logo))

        assert file_manager.get_file_count(1) == 2


# ══════════════════════════════════════════════════════════════════════════
#  get_folder_size / check_folder_size_warning
# ══════════════════════════════════════════════════════════════════════════

class TestFolderSize:
    def test_empty_folder_size_zero(self, case_dir):
        assert file_manager.get_folder_size(999) == 0

    def test_size_matches_content(self, case_dir, tmp_path):
        content = 'A' * 1000
        src = _make_file(tmp_path, 'big.txt', content)
        file_manager.copy_files(1, [str(src)])
        size = file_manager.get_folder_size(1)
        assert size >= 1000

    def test_no_warning_under_limit(self, case_dir, tmp_path):
        src = _make_file(tmp_path, 'small.txt', 'tiny')
        file_manager.copy_files(1, [str(src)])
        assert file_manager.check_folder_size_warning(1) is None

    def test_warning_over_limit(self, case_dir, tmp_path, monkeypatch):
        # Lower the limit to 10 bytes for testing
        monkeypatch.setattr(file_manager, '_MAX_FOLDER_SIZE_BYTES', 10)
        src = _make_file(tmp_path, 'big.txt', 'A' * 100)
        file_manager.copy_files(1, [str(src)])
        warning = file_manager.check_folder_size_warning(1)
        assert warning is not None
        assert 'Case #1' in warning

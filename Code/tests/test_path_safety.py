"""Tests for utils.path_safety.assert_inside (SEC-04)."""

from __future__ import annotations

from pathlib import Path

import pytest

from utils.path_safety import PathEscapeError, assert_inside


def test_child_path_passes(tmp_path: Path) -> None:
    p = tmp_path / 'sub' / 'file.txt'
    result = assert_inside(p, tmp_path)
    assert result == p.resolve()


def test_root_itself_passes(tmp_path: Path) -> None:
    assert assert_inside(tmp_path, tmp_path) == tmp_path.resolve()


def test_sibling_escape_rejected(tmp_path: Path) -> None:
    sibling = tmp_path.parent / 'evil.txt'
    with pytest.raises(PathEscapeError):
        assert_inside(sibling, tmp_path)


def test_dotdot_escape_rejected(tmp_path: Path) -> None:
    crafted = tmp_path / '..' / '..' / 'etc' / 'passwd'
    with pytest.raises(PathEscapeError):
        assert_inside(crafted, tmp_path)


def test_string_inputs_accepted(tmp_path: Path) -> None:
    p = str(tmp_path / 'a.txt')
    result = assert_inside(p, str(tmp_path))
    assert isinstance(result, Path)

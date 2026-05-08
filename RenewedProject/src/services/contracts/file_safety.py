"""``FileSafetyPort`` Protocol projection (Phase 6 Step 2).

Per Services & Jobs Implementation Blueprint §28 Step 2 + Architecture §9
(FileService) + §10 (UploadStagingService — TW-03 3-layer defense).

``FileService`` and ``UploadStagingService`` need filesystem operations
that are platform-aware (Windows ACL handling, atomic rename, safe path
joining). The concrete implementation lives in Phase 9 / Cross-Cutting
``shared_primitives.file_safety`` (or similar) and is wired by Lifecycle.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class FileSafetyPort(Protocol):
    """Domain-level file safety surface.

    Per Services & Jobs Architecture §9 + §10.

    Methods:

    - ``ensure_inside(path, root)``: refuses to escape ``root``
      (path-traversal defense — TW-03 layer 2).
    - ``atomic_write(path, content)``: write-temp-then-rename for crash
      safety.
    - ``safe_remove(path)``: remove a file, no-op if absent.
    - ``safe_rename(src, dst)``: atomic rename across same-volume; fall
      back to copy+delete if cross-volume (Windows constraint).
    """

    def ensure_inside(self, path: Path, root: Path) -> None:
        """Raise ``ValueError`` if ``path`` is not inside ``root``."""
        ...

    def atomic_write(self, path: Path, content: bytes) -> None: ...

    def safe_remove(self, path: Path) -> None: ...

    def safe_rename(self, src: Path, dst: Path) -> None: ...

    def is_safe_path(self, path: Path, root: Path) -> bool:
        """Pure-function variant of ``ensure_inside``; returns boolean."""
        ...


__all__ = ['FileSafetyPort']

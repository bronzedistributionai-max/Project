"""Path-containment helpers used before destructive filesystem operations.

Every call site that does ``unlink`` / ``rename`` / ``replace`` on a path
derived from user input, settings, or concatenation should first route the
path through :func:`assert_inside` so that a crafted input can never reach
outside the intended root directory.

Batch 08 / Snake.md 7.1+7.2: also exposes ``sanitize_user_filename`` and
``is_safe_subfolder_name`` so every attachment-copy path can reject
Windows-reserved device names, NUL bytes, trailing dots/spaces, and
path separators BEFORE a crafted ``src.name`` reaches
``shutil.copy2(src, folder / src.name)``. The previous defence was
piecemeal — this module is now the single source of truth.
"""

from __future__ import annotations

import re
from pathlib import Path


class PathEscapeError(ValueError):
    """Raised when a resolved path escapes its allowed root."""


def assert_inside(path: str | Path, root: str | Path) -> Path:
    """Return ``path`` resolved, guaranteed to live under ``root``.

    PATH-01 FIX (2026-04-17), clarified 2026-04-18: hardened against
    two escape vectors that ``pathlib.Path.resolve()`` alone does NOT
    cover. **The symlinked-root vector is NOT one of them** — see the
    explicit note below.

    * **Non-existent components.** ``strict=False`` leaves dangling
      segments unresolved. An attacker who can hand us a crafted
      path like ``root/existing/../../../escape`` still exits the
      root logically. We force ``os.path.realpath`` which always
      collapses ``..`` even for non-existent tails.

    * **Windows UNC prefix variants.** ``\\\\?\\UNC\\server\\share``
      and ``\\\\server\\share`` address the same volume but compare
      unequal as strings after ``resolve``. We route both sides
      through ``os.path.realpath`` which normalises the long-path
      prefix on Windows Python 3.8+.

    **Symlinked root is NOT defended against.** Both ``path`` and
    ``root`` are resolved through ``os.path.realpath``, so a
    symlinked ``root`` becomes the *symlink target* on both sides
    and the containment check passes against that target. If an
    attacker who controls the parent directory of the configured
    ``cases_root``/``files_root`` replaces it with a symlink (NTFS
    junction) pointing elsewhere, every subsequent file operation
    will land at the attacker-chosen destination.

    **Operator responsibility:** the parent directory of any path
    passed as ``root`` here must not be writable by untrusted
    accounts. The default deployment keeps the data under
    ``%LOCALAPPDATA%\\TrademarkMonitor`` which is user-scoped and
    satisfies this requirement. Custom deployments onto shared
    drives must enforce the ACL out-of-band.

    (A previous revision of this docstring claimed a whitelist-of-
    parents defense. That defense was never implemented; the claim
    was removed to keep the contract honest.)

    Raises:
        PathEscapeError: if the resolved path is not a descendant of root.
    """
    import os
    # Path.resolve handles most cases; follow up with os.path.realpath
    # to collapse any residual ``..`` segments across non-existent tails
    # and to normalise UNC prefix variants on Windows.
    p = Path(os.path.realpath(str(Path(path).resolve(strict=False))))
    r = Path(os.path.realpath(str(Path(root).resolve(strict=False))))
    try:
        p.relative_to(r)
    except ValueError as exc:
        raise PathEscapeError(
            f'Path escape: {p} is not inside allowed root {r}'
        ) from exc
    return p


# Windows reserved basenames (case-insensitive). Creating a file called
# ``CON`` or ``LPT1`` breaks Windows — Explorer cannot open the parent
# folder. Enforced regardless of platform so a Windows user browsing a
# Linux SMB share can't end up with an unusable copy of the attachment.
_WINDOWS_RESERVED_BASENAMES: frozenset[str] = frozenset({
    'con', 'prn', 'aux', 'nul',
    'com1', 'com2', 'com3', 'com4', 'com5', 'com6', 'com7', 'com8', 'com9',
    'lpt1', 'lpt2', 'lpt3', 'lpt4', 'lpt5', 'lpt6', 'lpt7', 'lpt8', 'lpt9',
})

# Characters forbidden in filenames across all our supported platforms
# (Windows is the strictest). Colon catches NTFS alternate data streams.
_BAD_FILENAME_CHARS = re.compile(r'[\x00-\x1f/\\:*?"<>|]')


class UnsafeFilenameError(ValueError):
    """Raised when ``sanitize_user_filename`` refuses to accept a name."""


def sanitize_user_filename(name: str, *, max_len: int = 200) -> str:
    """Return ``name`` normalized if safe; raise ``UnsafeFilenameError`` otherwise.

    Batch 08 / Snake.md 7.1+7.2: a shared gate between user-controlled
    ``src.name`` values and filesystem calls. Every ``copy_files`` /
    ``copy_logo`` / ``copy_attachment`` path runs incoming names
    through here. Tight by design:

    * rejects NUL, control chars, path separators, ADS colons
    * rejects Windows reserved device basenames (CON, PRN, ...)
    * rejects names ending in '.' or whitespace (Explorer can't
      delete those; they also bypass case-folding in some drivers)
    * rejects empty names after trimming
    * caps length at ``max_len`` to prevent filesystem-specific
      overflow on eCryptfs / exFAT
    * **normalises to NFC** (M6 hardening) — macOS / HFS+ / some
      clipboards hand off the decomposed form ``café`` (=``cafe`` +
      U+0301 COMBINING ACUTE ACCENT, 5 code points) while Windows
      writes in composed form ``café`` (=U+00E9, 4 code points).
      Without normalisation the two filenames look identical on
      screen but hash to different bytes → collision-free on a
      case-insensitive SMB share until one side pastes both, then
      one silently overwrites the other. NFC is the canonical form
      across every OS we target.

    Accepts: Arabic, Latin, accented, digits, spaces, hyphens,
    underscores, parentheses, plus/equals, ampersands — anything a
    legitimate user actually puts in a filename.
    """
    if not isinstance(name, str):
        raise UnsafeFilenameError(
            f'Filename must be str, got {type(name).__name__}'
        )
    # NFC first. Normalising BEFORE the character-set checks means a
    # decomposed name whose composed form violates the reserved-device
    # list is still caught (e.g. an NFD sequence that composes to ``CON``),
    # and the length cap sees the user-visible character count rather
    # than an inflated code-point count that would reject legitimate
    # names on clipboard-decomposed input.
    import unicodedata
    name = unicodedata.normalize('NFC', name)
    if not name or not name.strip():
        raise UnsafeFilenameError('Filename is empty')
    if _BAD_FILENAME_CHARS.search(name):
        raise UnsafeFilenameError(
            f'Filename contains forbidden characters: {name!r}'
        )
    # Trailing dot or whitespace breaks Explorer delete + case-folding.
    stripped = name.rstrip('. \t\r\n')
    if stripped != name:
        raise UnsafeFilenameError(
            f'Filename has trailing dot/whitespace: {name!r}'
        )
    stem = Path(name).stem.lower()
    if stem in _WINDOWS_RESERVED_BASENAMES:
        raise UnsafeFilenameError(
            f'Filename uses a reserved device name: {name!r}'
        )
    if len(name) > max_len:
        raise UnsafeFilenameError(
            f'Filename exceeds {max_len} chars ({len(name)})'
        )
    return name


# Allowlist for subfolder names. Letters + digits + a tight set of
# separators; explicitly excludes ':' (ADS), '/' and '\' (traversal),
# and NUL. Matches European accented + Arabic-script characters via
# the Unicode word class under re.UNICODE (default on str patterns).
_SAFE_SUBFOLDER_PATTERN = re.compile(r'^[\w\-. ]{1,64}$', re.UNICODE)


def is_safe_subfolder_name(name: str) -> bool:
    """Return True if ``name`` is a valid single-segment subfolder.

    Batch 08 / Snake.md 7.2: used by ``copy_attachment(subfolder=...)``
    and any other caller that takes a subfolder name from settings /
    import data. Rejects '..', NUL, ADS, path separators — the full
    attack surface in a single regex. Also rejects the Windows
    reserved basenames via a secondary check.
    """
    if not name or not isinstance(name, str):
        return False
    if not _SAFE_SUBFOLDER_PATTERN.fullmatch(name):
        return False
    if name in {'.', '..'}:
        return False
    if name.rstrip('. \t\r\n') != name:
        return False
    if name.lower() in _WINDOWS_RESERVED_BASENAMES:
        return False
    return True

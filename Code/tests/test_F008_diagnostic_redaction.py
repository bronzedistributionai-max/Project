r"""2026-04-24 — regression tests for AUDIT finding F-008.

F-008: ``utils.diagnostic.fetch()`` + ``_redact_payload()`` exist
specifically so that every absolute path in a diagnostic payload is
replaced with a token (``{USERPROFILE}`` / ``{LOCALAPPDATA}`` /
``{BASE_DIR}``) before the user shares the report. The settings
window's ``_on_diagnostic_report`` action BUILDS THE REPORT
MANUALLY — string-joining ``BASE_DIR`` / ``DB_PATH`` / ``BACKUPS_DIR``
and appending the tail of ``app.log`` verbatim — then saves the
file to disk and shows it in a dialog. The redaction layer never
runs, so the saved report routinely contains the Windows username
embedded in ``C:\Users\<name>\...`` paths (and whatever paths leak
into log lines).

The fix:
  * New public ``utils.diagnostic.redact_text(text) -> str`` helper,
    reusing the same redaction map ``_redact_payload`` already owns.
  * ``ui.settings_window._on_diagnostic_report`` passes the assembled
    report through ``redact_text`` before writing and displaying it.

These tests pin both halves of the fix.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── Unit tests for the new redact_text helper ─────────────────────────

def test_redact_text_masks_localappdata(monkeypatch, tmp_path):
    from utils import diagnostic

    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    sample = f'Path: {tmp_path}\\TrademarkMonitor\\data\\app.db'
    out = diagnostic.redact_text(sample)
    assert str(tmp_path) not in out
    # ``BASE_DIR`` lives under ``LOCALAPPDATA`` in this app, and the
    # redaction map sorts longest-first. So a path beneath BASE_DIR may
    # legitimately redact to ``{BASE_DIR}`` instead of the broader
    # ``{LOCALAPPDATA}`` token. Either outcome is correct as long as the
    # raw path is gone.
    assert '{LOCALAPPDATA}' in out or '{BASE_DIR}' in out


def test_redact_text_masks_userprofile(monkeypatch, tmp_path):
    from utils import diagnostic

    monkeypatch.setenv('USERPROFILE', str(tmp_path))
    # Clear LOCALAPPDATA so only USERPROFILE is in the map (otherwise
    # LOCALAPPDATA may subsume USERPROFILE on the host and the test
    # becomes tied to the dev env).
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    sample = f'Desktop path: {tmp_path}\\Desktop\\share.xlsx'
    out = diagnostic.redact_text(sample)
    assert str(tmp_path) not in out
    assert '{USERPROFILE}' in out


def test_redact_text_masks_base_dir(monkeypatch, tmp_path):
    from utils import diagnostic, helpers

    monkeypatch.setattr(helpers, 'BASE_DIR', tmp_path)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    monkeypatch.delenv('USERPROFILE', raising=False)
    sample = f'Base Dir: {tmp_path}'
    out = diagnostic.redact_text(sample)
    assert str(tmp_path) not in out
    assert '{BASE_DIR}' in out


def test_redact_text_is_idempotent(monkeypatch, tmp_path):
    """Calling redact_text twice on the same input must not break or
    double-replace anything — pre-redacted tokens survive unchanged."""
    from utils import diagnostic

    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    sample = f'Path: {tmp_path}\\app.db'
    once = diagnostic.redact_text(sample)
    twice = diagnostic.redact_text(once)
    assert once == twice


def test_redact_text_case_insensitive(monkeypatch, tmp_path):
    """Windows paths come in mixed case. The redactor must match
    ``C:\\Users\\Foo`` and ``c:\\users\\foo`` to the same entry."""
    from utils import diagnostic

    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    # Use the monkeypatched path in a lowered form (simulating log
    # strings that some sources lowercase).
    lowered = str(tmp_path).lower()
    sample = f'Opened file at {lowered}\\app.log'
    out = diagnostic.redact_text(sample)
    # Either form of the prefix should be gone.
    assert str(tmp_path).lower() not in out.lower()


def test_redact_text_handles_multiline_log_tail(monkeypatch, tmp_path):
    """The settings-window report appends the tail of app.log as
    plain text — each log line may reference paths. A single call to
    redact_text must handle every occurrence across line breaks."""
    from utils import diagnostic

    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    lines = [
        f'[INFO] opened {tmp_path}\\data\\app.db',
        f'[WARN] rotated log at {tmp_path}\\TrademarkMonitor\\logs\\app.log',
        f'[ERROR] import failed reading {tmp_path}\\_staging\\f.xlsx',
    ]
    report = '\n'.join(lines)
    out = diagnostic.redact_text(report)
    assert str(tmp_path) not in out
    # Each line should now name the token at least once.
    assert out.count('{LOCALAPPDATA}') >= 3


def test_redact_text_no_map_returns_input_unchanged(monkeypatch):
    """Edge case: when no redaction entries resolve (all env vars
    absent, BASE_DIR unavailable), the function must still return a
    string without crashing — the caller expects a string back."""
    from utils import diagnostic

    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    monkeypatch.delenv('APPDATA', raising=False)
    monkeypatch.delenv('USERPROFILE', raising=False)
    monkeypatch.delenv('HOME', raising=False)
    # BASE_DIR may still contribute, but the helper must not raise.
    sample = 'Plain text with no paths'
    out = diagnostic.redact_text(sample)
    assert isinstance(out, str)


def test_redact_text_accepts_non_string_gracefully():
    """Defence: a caller that passes a non-str (None, number) should
    get the input back rather than an AttributeError."""
    from utils import diagnostic

    assert diagnostic.redact_text(None) is None
    assert diagnostic.redact_text(42) == 42


# ── AST source-guard: the settings window must route through redact_text ─

def test_settings_window_diagnostic_report_invokes_redact_text():
    """F-008 regression: ``_on_diagnostic_report`` in the settings
    window MUST route its assembled text through
    ``utils.diagnostic.redact_text`` (or equivalent) before writing to
    disk or displaying. We inspect the method via AST so pytest doesn't
    need a QApplication."""
    src_path = (
        Path(__file__).resolve().parents[1] / 'ui' / 'settings_window.py'
    )
    tree = ast.parse(src_path.read_text(encoding='utf-8'), filename=str(src_path))

    target: ast.FunctionDef | None = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == '_on_diagnostic_report':
                target = node  # type: ignore[assignment]
                break
    assert target is not None, (
        '_on_diagnostic_report not found in settings_window.py'
    )

    invocations: list[str] = []
    for sub in ast.walk(target):
        if isinstance(sub, ast.Call):
            fn = sub.func
            # Match ``redact_text(...)`` and ``diagnostic.redact_text(...)``.
            if isinstance(fn, ast.Name) and fn.id == 'redact_text':
                invocations.append(f'line {sub.lineno}')
            elif isinstance(fn, ast.Attribute) and fn.attr == 'redact_text':
                invocations.append(f'line {sub.lineno}')

    assert invocations, (
        'F-008 regression: _on_diagnostic_report does NOT call '
        'redact_text. The saved diagnostic report will leak raw '
        'user-profile paths and log lines. Either call '
        'utils.diagnostic.redact_text(report_text) before writing '
        'the file, or route through utils.diagnostic.fetch() + a '
        'shared formatter.'
    )

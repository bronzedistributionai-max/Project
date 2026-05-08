"""tests/test_ui_frozen.py — enforce the ui/ freeze rule.

`ui/` is split between shared infra (stays) and legacy screens (migrate to
`ui/redesign/`). New screens MUST go into `ui/redesign/`, never into `ui/`
top-level. This test fails the moment someone adds a new `.py` file at the
`ui/` top-level, forcing the decision into code review before it lands.

See ui/README.md for the rule and its motivation.
"""
from pathlib import Path


# Files approved to live at ui/*.py top-level.
# - Infra: base_window, theme, dialog_service, common_actions, undo_toast
# - Legacy screens pending migration to ui/redesign/
#
# If you're migrating a screen OUT of this list, delete its entry.
# If you're adding a NEW screen, do NOT add it here — create it under
# ui/redesign/ instead. See ui/README.md.
_ALLOWED = frozenset({
    "base_window.py",
    "common_actions.py",
    "dialog_service.py",
    "first_run_dialog.py",
    "history_window.py",
    "settings_window.py",
    "status_manager.py",
    "theme.py",
    "undo_toast.py",
    "README.md",
})


def test_ui_top_level_is_frozen() -> None:
    ui_dir = Path(__file__).resolve().parent.parent / "ui"
    actual = {
        p.name
        for p in ui_dir.iterdir()
        if p.is_file() and not p.name.startswith(("__", "."))
    }
    unexpected = actual - _ALLOWED
    missing = _ALLOWED - actual - {"README.md"}

    assert not unexpected, (
        f"New file(s) added to ui/ top-level: {sorted(unexpected)}. "
        "ui/ is frozen for new screens — put them in ui/redesign/ instead. "
        "If this is a legitimate migration change, update the allowlist in "
        "tests/test_ui_frozen.py. See ui/README.md."
    )
    assert not missing, (
        f"Expected ui/ file(s) removed without updating allowlist: {sorted(missing)}. "
        "If this is an intentional migration, update tests/test_ui_frozen.py."
    )

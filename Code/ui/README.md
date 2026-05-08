# ui/ — Legacy zone + shared infra

**Status:** Frozen for new screens. Half-migrated from legacy → `ui/redesign/`.

## Rules

1. **`ui/redesign/` is the home for every new or redesigned screen.** New dialogs, new windows, new popups go there.
2. **`ui/*.py` top-level is frozen.** Do not add new files. The allowed list is enforced by `tests/test_ui_frozen.py` — adding a file fails the suite.
3. **Legacy screens migrate opportunistically.** When you touch a screen in `ui/` for a feature or bug, move it into `ui/redesign/` as part of the change. No big-bang rewrite.

## What's actually in this folder

**Shared infra (stays here, framework-agnostic):**
- `base_window.py` — lifecycle + event-bus cleanup; every dialog inherits.
- `theme.py` — QSS tokens for legacy screens. Will be deleted once all screens migrate.
- `dialog_service.py` — error/success dialog façade used by `main.py`.
- `common_actions.py` — shared delete action (hosts `confirm_and_delete`, `confirm_and_delete_many`).
- `undo_toast.py` — small reusable widget.

**Legacy screens (to migrate, not delete):**
- `record_form.py`, `detail_window.py`, `history_window.py`, `import_window.py`, `import_issue_inspector.py`, `settings_window.py`, `status_manager.py`, `first_run_dialog.py`

## Naming convention for `ui/redesign/`

- New screen classes end in `Window`, `Dialog`, or `Popup`.
- New non-screen reusables (widgets, helpers) are named by their role, not by screen.
- See `ui/redesign/filter_popup.py` for the canonical pattern.

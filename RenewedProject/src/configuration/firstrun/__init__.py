"""First-run flow state machine — no late-wizard restart (MAIN-11 retired).

Per Configuration Blueprint §14.

The state machine drives the first-run wizard without `os.execvp` /
`subprocess restart` / `_RemoteModule` sys.modules monkey-patch
anti-pattern from current `MAIN-11`.
"""

from __future__ import annotations

from configuration.firstrun.first_run_flow import FirstRunFlow
from configuration.firstrun.first_run_state import FirstRunState

__all__ = [
    'FirstRunFlow',
    'FirstRunState',
]

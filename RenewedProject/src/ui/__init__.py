"""UI layer (Layer 01) package skeleton.

Phase 0 placeholder. Implementation in Phase 8 per
`reports/roadmap/phases/phase_08_ui.md`.

Source-of-Truth:
- `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §4.7` (messages → UI/i18n),
  §4.10 (notifier 4-way: UI render side), §4.16 (tray UI surface).
- `layers/01_ui/future/00_*.md` (architecture).
- `layers/01_ui/future/01_*.md §28.2` (steps 0-22; 23-25 N/A in rewrite).

Responsibility (per `layers/00_INITIAL_LAYER_MAP.md §1`):
- PyQt6 widgets + windows + dialogs (per E13 baseline).
- Gateway pattern (StandaloneGateway + ClientGateway).
- Theme tokens (visual byte-equivalent preservation per §22 visual rule).
- Tray (UI surface owner per Manifest §4.16).
- Sub-screens: cases / history / settings / first-run / import / export.
- NotificationDisplayAdapter (UI side of Services NotificationDispatcher port).
- EventSubscription wiring (consumes Cross-Cutting EventSubscriber + MainThreadDispatcher).

CRITICAL constraints (per architecture §27.1):
- PyQt6 = canonical (NO replacement allowed).
- ZERO `from PyQt6` in `ui/state/`, `ui/actions/`, `ui/contracts/` (Qt-independent).
- ZERO Repository imports in UI (Manifest §6 anti-pattern).
- MainWindow shell = LAST step (depends on all sub-screens).
- NotificationDialog uses QDialog (NOT BaseWindow — §15.8 D-IMPL-14 tripwire).
"""

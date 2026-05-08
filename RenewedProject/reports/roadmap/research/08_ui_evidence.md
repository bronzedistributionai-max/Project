# 08 — UI Evidence

## المصدر

`layers/01_ui/future/01_ui_implementation_blueprint.md` — **§28 Migration Sequencing** (lines 4445-4488).

## §28.2 Step Order — 26 Steps (verbatim)

| Step | Component | Visual change? | Source line |
|------|-----------|----------------|-------------|
| 0 | Build static check infrastructure | No | 4462 |
| 1 | Create `ui/contracts/`, `ui/state/`, `ui/actions/` skeletons | No | 4463 |
| 2 | Define `UiServiceGateway` Protocol + MockGateway test fixture | No | 4464 |
| 3 | Implement `StandaloneGateway` (delegates to existing Application Services that already exist OR scaffolds) | No | 4465 |
| 4 | Implement `ClientGateway` skeleton (delegates to ApiClient — **may raise NotImplementedError until Communication §10 lands**) | No | 4466 |
| 5 | Build base infrastructure: `ui/windows/base/{base_window, dialog_service, subscription_tracker, window_close_mixin}.py` | No | 4467 |
| 6 | Move `tray.py` from `modules/` to `ui/tray/`. Update imports. | No | 4468 |
| 7 | Consolidate theme tokens into `ui/theme/tokens.py` + `ui/theme/styles.py` | Token byte-equivalent (no visual change) | 4469 |
| 8 | Migrate UndoToast + DialogService (clean components first) | No (preserve visual identity) | 4470 |
| 9 | Migrate StatusManager (smaller scope) | No | 4471 |
| 10 | Migrate HistoryWindow | No (pagination is gated visual change — separate step) | 4472 |
| 11 | Migrate FilterPopup + SidebarDrawer | No | 4473 |
| 12 | Migrate TableWidget / TableCard (cell-edit OCC prompt is gated visual change) | Visual identity preserved | 4474 |
| 13 | Migrate CasesScreen (composes table + sidebar + filter) | No | 4475 |
| 14 | Migrate RecordForm | No | 4476 |
| 15 | Migrate SettingsWindow | No | 4477 |
| 16 | Migrate FirstRunDialog | No | 4478 |
| 17 | Migrate NotificationDisplayAdapter (UI side of Services port) | No | 4479 |
| 18 | Implement NotificationDisplayCoordinator (§14.8.B client/server flow) — only if cross-process flow ready | Banner only if §14.8.C deferred | 4480 |
| 19 | Migrate ImportIssueInspector | No | 4481 |
| 20 | Migrate ImportWindow | No | 4482 |
| 21 | Migrate ExportDialog | No | 4483 |
| 22 | Migrate MainWindow shell (last; depends on all sub-screens) | No | 4484 |
| 23 | Wire `compatibility/legacy_remote_module.py` removal gate; verify zero references outside `compatibility/` | No | 4485 |
| 24 | Delete `compatibility/` (gate met) | No | 4486 |
| 25 | Decommission old `theme.py` + `redesign/styles.py` | No | 4487 |

## Critical Observation: Step 4 ClientGateway flexibility

**Verbatim line 4466**: «Implement `ClientGateway` skeleton (delegates to ApiClient — may raise NotImplementedError until Communication §10 lands)».

→ UI core (steps 1-3 + 5-22) يُمكِن البَدء بَعد Phase 6 (Services). فقط ClientGateway concretes تَحتاج Phase 7.

## استخلاص للـ Roadmap

- **Phase 8 = UI** = **Steps 0-22**.
- **Steps 23-25 N/A** (rewrite-from-scratch per II-09):
  - Step 23 (`compatibility/legacy_remote_module.py` removal gate) — لا `_RemoteModule` legacy في `src/`.
  - Step 24 (Delete `compatibility/`) — لا compatibility folder.
  - Step 25 (Decommission old `theme.py`) — لا old theme.
- **`ui/redesign/` migration root**: per `§28.3` blueprint — في rewrite-from-scratch، البِنيَة مباشرة في `ui/` بدون `redesign/` فاصل.

## القَرارات المَدعومَة بهذا الـ Evidence

1. **Phase 8 = UI Steps 0-22**.
2. **Phase 8 يَعتَمِد على Phase 6 (Services)** — Step 3 (StandaloneGateway) consumes Application Services.
3. **Phase 8 ClientGateway concretes تَحتاج Phase 7** — Step 4 يُمكِن stubbing بـ NotImplementedError.
4. **Steps 23-25 N/A** (per II-09 — rewrite-from-scratch).
5. **MainWindow shell = Step 22 (last)** (per blueprint).
6. **Visual preservation rule** — Step 7 byte-equivalent، Step 12 visual identity preserved.

## تاريخ القراءَة

2026-05-07 — Read lines 4458-4488 (verbatim).

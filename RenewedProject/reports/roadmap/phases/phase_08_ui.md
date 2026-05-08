# Phase 8 — UI

> Source: `01_ui/future/01_ui_implementation_blueprint.md §28.2` — steps 0-22 (steps 23-25 N/A in rewrite).

---

## 1. Goal

كِتابَة UI: PyQt6 windows + Gateway pattern (StandaloneGateway + ClientGateway) + theme tokens + tray + sub-screens + MainWindow shell + NotificationDisplayAdapter + EventSubscription wiring.

---

## 2. Source Citation

- **Primary**: `01_ui/future/01_ui_implementation_blueprint.md §28.2` (lines 4458-4488) — 26 steps total، Phase 8 = steps 0-22.
- **Architecture**: `01_ui/future/00_ui_future_architecture.md` — full architecture.
- **Manifest**: §4.7 (messages → UI/i18n), §4.10 (notifier 4-way: UI render side), §4.16 (tray UI surface).
- **Baseline**: `decisions/baseline/E13_pyqt6.md`.

---

## 3. Coding-Time Dependencies

**Phase 1, Phase 2, Phase 6** (+ Phase 7 stubs).

- Phase 1: `EventSubscriber` Protocol + `MainThreadDispatcher` Protocol + `Subscription` handle.
- Phase 2: `IdentityContext` + `RoleProfile` + `SettingsPolicy` Protocol.
- Phase 6: Application Service interfaces (CaseQueryService, CaseApplicationService, etc.) + NotificationDispatcher port.
- **Phase 7 (optional initially)**: ClientGateway can stub `NotImplementedError` until Communication §10 lands (per `§28.2 step 4` line 4466).

> UI core (steps 0-3 + 5-22) يُمكِن البَدء بَعد Phase 6. Step 4 (ClientGateway) يُمكِن stubbing for parallel work.

---

## 4. Deliverables

| Component | File | Source Step |
|-----------|------|-------------|
| Static check infrastructure | (CI rules, per Phase 0 + Phase 1 baseline) | Step 0 |
| `ui/contracts/` + `ui/state/` + `ui/actions/` skeletons | `src/ui/contracts/*` + `state/*` + `actions/*` | Step 1 |
| `UiServiceGateway` Protocol + MockGateway test fixture | `src/ui/contracts/gateway.py` + `tests/ui/_fixtures/mock_gateway.py` | Step 2 |
| `StandaloneGateway` (delegates to Application Services) | `src/ui/gateways/standalone_gateway.py` | Step 3 |
| `ClientGateway` skeleton (NotImplementedError until Phase 7) | `src/ui/gateways/client_gateway.py` | Step 4 |
| Base infrastructure (BaseWindow, DialogService, etc.) | `src/ui/windows/base/{base_window, dialog_service, subscription_tracker, window_close_mixin}.py` | Step 5 |
| Move `tray.py` to `ui/tray/` | `src/ui/tray/tray_display.py` | Step 6 |
| Theme tokens consolidation | `src/ui/theme/tokens.py` + `styles.py` | Step 7 |
| UndoToast + DialogService | `src/ui/components/undo_toast.py` + `services/dialog_service.py` | Step 8 |
| StatusManager | `src/ui/managers/status_manager.py` | Step 9 |
| HistoryWindow | `src/ui/windows/history_window.py` | Step 10 |
| FilterPopup + SidebarDrawer | `src/ui/components/filter_popup.py` + `sidebar_drawer.py` | Step 11 |
| TableWidget / TableCard | `src/ui/components/table_widget.py` + `table_card.py` | Step 12 |
| CasesScreen | `src/ui/screens/cases_screen.py` | Step 13 |
| RecordForm | `src/ui/components/record_form.py` | Step 14 |
| SettingsWindow | `src/ui/windows/settings_window.py` | Step 15 |
| FirstRunDialog | `src/ui/dialogs/first_run_dialog.py` | Step 16 |
| NotificationDisplayAdapter (UI side of Services port) | `src/ui/adapters/notification_display.py` | Step 17 |
| NotificationDisplayCoordinator (cross-process) | `src/ui/coordinators/notification_display_coordinator.py` | Step 18 (conditional on Phase 7 SSE ready) |
| ImportIssueInspector | `src/ui/components/import_issue_inspector.py` | Step 19 |
| ImportWindow | `src/ui/windows/import_window.py` | Step 20 |
| ExportDialog | `src/ui/dialogs/export_dialog.py` | Step 21 |
| MainWindow shell (last) | `src/ui/windows/main_window.py` | Step 22 |

> **Steps 23-25 N/A** (rewrite-from-scratch per II-09):
> - Step 23 (`compatibility/legacy_remote_module.py` removal) — لا `_RemoteModule` legacy في `src/`.
> - Step 24 (Delete `compatibility/`) — لا compatibility folder.
> - Step 25 (Decommission old `theme.py`) — لا old theme.

> **`ui/redesign/` migration root**: per blueprint frozen-UI pattern (per `§28.3`). في rewrite، البِنيَة مباشرة في `ui/` بدون `redesign/` فاصل (per implicit inference — `redesign/` was a migration shim).

---

## 5. Steps

per `01_ui/future/01_*.md §28.2`:

| Step | Component | Citation |
|------|-----------|----------|
| 0 | Build static check infrastructure | line 4462 |
| 1 | Create `ui/contracts/`, `ui/state/`, `ui/actions/` skeletons | line 4463 |
| 2 | Define `UiServiceGateway` Protocol + MockGateway | line 4464 |
| 3 | Implement `StandaloneGateway` | line 4465 |
| 4 | Implement `ClientGateway` skeleton (may raise NotImplementedError until Communication §10 lands) | line 4466 |
| 5 | Build base infrastructure | line 4467 |
| 6 | Move `tray.py` from `modules/` to `ui/tray/` | line 4468 |
| 7 | Consolidate theme tokens | line 4469 |
| 8 | Migrate UndoToast + DialogService | line 4470 |
| 9 | Migrate StatusManager | line 4471 |
| 10 | Migrate HistoryWindow | line 4472 |
| 11 | Migrate FilterPopup + SidebarDrawer | line 4473 |
| 12 | Migrate TableWidget / TableCard | line 4474 |
| 13 | Migrate CasesScreen | line 4475 |
| 14 | Migrate RecordForm | line 4476 |
| 15 | Migrate SettingsWindow | line 4477 |
| 16 | Migrate FirstRunDialog | line 4478 |
| 17 | Migrate NotificationDisplayAdapter | line 4479 |
| 18 | Implement NotificationDisplayCoordinator (conditional on §14.8.B ready) | line 4480 |
| 19 | Migrate ImportIssueInspector | line 4481 |
| 20 | Migrate ImportWindow | line 4482 |
| 21 | Migrate ExportDialog | line 4483 |
| 22 | Migrate MainWindow shell (last) | line 4484 |
| 23 | **N/A** (compatibility/legacy_remote_module removal — per II-09) | line 4485 |
| 24 | **N/A** (Delete compatibility — per II-09) | line 4486 |
| 25 | **N/A** (Decommission old theme.py — per II-09) | line 4487 |

> **Note on "Migrate"**: في rewrite-from-scratch، "Migrate" = "Implement fresh" (لا copy-paste). Component name preserved، code جَديد.

---

## 6. Acceptance Criteria

per `01_ui/future/01_*.md §10-23` per-component acceptance + `§28.2` per-step "Visual change?" column:

### 6.1 Visual Preservation

- [ ] Same notification modal appearance (per `00_*.md §14.9`).
- [ ] Same tray icon + balloon appearance.
- [ ] Same dialog buttons / labels / actions.
- [ ] Theme tokens byte-equivalent (no visual change per Step 7).

### 6.2 Architecture Compliance

- [ ] Gateway pattern: UI calls Application Services only via Gateway (per `01_*.md §13`).
- [ ] No `from PyQt6` in `ui/state/`, `ui/actions/`, `ui/contracts/` (per `§29.3` + Architecture §8.10 + §29.3).
- [ ] No Repository imports in UI (per `01_ui/future/00_*.md §27.1` + Manifest §6 anti-pattern).
- [ ] EventSubscription via injected `EventSubscriber` Protocol + `MainThreadDispatcher`.
- [ ] NotificationDialog uses `QDialog` (NOT `BaseWindow`) per `§15.8` D-IMPL-14 tripwire.

### 6.3 Cross-Process Notification Flow (§14.8.B)

- [ ] If Communication SSE ready (Phase 7 complete): cross-process flow §14.8.B implemented.
- [ ] If Communication SSE NOT ready: deferred behavior §14.8.C with explicit user-visible banner (per `§28.2 step 18`).
- [ ] Server-side never imports PyQt6 (per `§14.4 + §14.10`).

### 6.4 Test Coverage

- [ ] MockGateway-based unit tests for screens.
- [ ] Visual regression manual checklist (per `§22.8 + §27.11`).
- [ ] Thread safety tests (PyQt6 QMetaObject.invokeMethod marshalling).

---

## 7. Tripwires

| Tripwire | Mitigation in Phase 8 |
|----------|------------------------|
| **TW-09** (anti-patterns) | Static checks: forbid PyQt6 في state/actions/contracts, forbid Repository imports في UI, forbid direct event_bus subscribe. |

---

## 8. Risks

| Risk | Mitigation in Phase 8 |
|------|------------------------|
| **R-02** (PyQt6 thread marshalling) | `QtMainThreadDispatcher` (Cross-Cutting §25.2 step 10 — implemented هنا في Phase 8). destroyed-widget guard. integration tests for thread safety. |
| **R-11** (User-facing regression) | Visual preservation rule + screenshot comparison + per-screen acceptance. |

---

## 9. Static Checks / CI

### 9.1 New Static Checks

per `01_ui/future/01_*.md §29` Forbidden Patterns table (line 4269-4272):

- Forbid `from PyQt6` في `services/` package (UI/Services boundary).
- Forbid `from PyQt6` في `ui/state/` (state is Qt-independent).
- Forbid `from PyQt6` في `ui/actions/` (actions are Qt-independent).
- Forbid `from PyQt6` في `ui/contracts/` (contracts are Qt-independent).
- Forbid Repository imports in UI (per Manifest §6).
- Forbid direct `event_bus` subscribe (use `EventSubscriber` from Phase 1).

### 9.2 PyQt6 Pin Compliance

- PyQt6 usage يَلتَزِم بـ `decisions/baseline/E13_pyqt6.md`.

---

## 10. Phase Completion Gate

- [ ] §6 Acceptance Criteria كلها ✅.
- [ ] Universal Quality Gates §1.1-1.9.
- [ ] phase report مَكتوب في `reports/execution/phase_08_ui_completion.md`.
- [ ] Cross-Cutting §25.2 Step 10 (`QtMainThreadDispatcher`) implemented.
- [ ] Cross-Cutting §25.2 Step 23 (UI event subscription hooks) implemented.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Phase 8 spec مَكتوبَة. تَنفيذ بَعد Phase 6 completion (Phase 7 needed for ClientGateway concretes).

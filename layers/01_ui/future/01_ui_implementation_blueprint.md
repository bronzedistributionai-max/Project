# 01 — UI Implementation Blueprint

> **هذا الملف ليس architecture. ليس visual redesign. ليس Services design ولا Communication design ولا Lifecycle design ولا Database / BL design.**
> **هَدَفه الوحيد**: تَحويل الـ approved UI Future Architecture (`layers/01_ui/future/00_ui_future_architecture.md`) إلى **pre-coding blueprint** قابِل للتَنفيذ بِخُطُوات صَغيرَة وقابِلَة للقِياس — مع الحِفاظ المُطلَق على Visual Preservation Rule (§2 من الـ architecture) كَقاعِدَة أَساسية غير قابِلَة للنِقاش.

---

## 1. Purpose / Scope

### 1.1 What this file is

Pre-coding implementation blueprint for the UI layer. Converts the 32 architectural decisions in `00_ui_future_architecture.md` into:
- Concrete **target** UI package layout (§3.1 describes the **final** shape after the migration completes — see §3.6 for the migration root rule below).
- Concrete Protocol shapes (Gateway, presentation state, actions, adapters).
- Concrete migration steps from the current 7-monolith / `_RemoteModule`-based UI.
- Concrete static-check + test surface that gates each step.
- Concrete acceptance criteria per component.

**Target tree vs. migration root (mandatory clarification)**:
- §3.1 describes the **target final package shape** after the migration completes.
- During migration, because of the **frozen `ui/` discipline** (per the project's `ui/` freeze rule + `tests/test_ui_frozen.py` allowlist), all NEW code lands under `ui/redesign/<package>/` mirroring the §3.1 tree.
- After the migration completes AND all removal gates fire (per §3.5 + §26.6 + §28.2 Steps 23–25), `ui/redesign/` may be promoted to the final shape under `ui/` OR retained as the new tree — that **cutover decision is deferred** and is NOT made by this blueprint.
- New code MUST NOT land directly inside the legacy frozen `ui/` modules except via explicit `tests/test_ui_frozen.py` allowlist updates AND explicit user approval (per §28.3).
- There is **no contradiction** between the target tree (§3.1) and the migration root (§3.6) — §3.1 is the destination; §3.6 is the rule for getting there.

### 1.2 What this file is NOT

- ❌ NOT actual Python code (this file MUST NOT be runnable; sketches use indented blocks for shape only).
- ❌ NOT a visual redesign or theme rework.
- ❌ NOT a redesign of any other layer's contracts. All cross-layer references quote the approved future docs.
- ❌ NOT a re-decision of UI architecture. Architecture decisions are quoted from `00_ui_future_architecture.md`; this file only translates them into implementation shape.
- ❌ NOT a replacement of `current/` documentation. `current/` is preserved historical record; this is forward-looking.

### 1.3 Single file scope

This is **one file** that lives at:
```
layers/01_ui/future/01_ui_implementation_blueprint.md
```

It MUST NOT modify:
- Any file under `current/`.
- Any other file under `future/` except this one.
- Any source file under `Code/modules/`, `Code/utils/`, `Code/server/`, `Code/ui/`, `Code/ui/redesign/`.

### 1.4 Audience

- UI implementation engineers who will write the new `ui/` package.
- Reviewers verifying UI work stays inside the architecture.
- Cross-layer reviewers (Services & Jobs, Communication, Configuration, Database) verifying the UI consumes the contracts they own correctly.

### 1.5 Relationship to approved layer futures

This blueprint **consumes** the following approved future contracts and MUST NOT redefine them:

| Approved future | Consumed by this blueprint as |
|-----------------|-------------------------------|
| `00_FUTURE_OWNERSHIP_MANIFEST.md` | Source of truth for §4.1 audit, §4.3 R5-4 split, §4.7 i18n / theme alignment, §4.10 notifier 4-way, §4.16 tray UI surface ownership decisions |
| `00_FUTURE_ARCHITECTURE_RULES.md` | Source of truth for forbidden direct calls + Single-Owner Rule + Closed by Default boundary rule |
| `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` | Source of EventPublisher / EventSubscriber / EventInstance / main-thread marshaller contracts (§5-§7) + Reliability primitive event surface (§11-§17) |
| `02_database/future/*` | Source of typed DTOs (CaseDTO etc.) — UI consumes via Gateway only |
| `03_business_logic/future/*` | Source of BL function signatures — UI NEVER calls; consumed via Application Services |
| `04_communication/future/00 + 01` | Source of ApiClient + EventStreamClient + IdentityContext + auth + pairing contracts |
| `05_services_and_jobs/future/00 + 01` | Source of Application Service surfaces + NotificationDispatcher port + CancelToken + ProgressCallback |
| `06_configuration_and_identity/future/00 + 01` | Source of ConfigStore + SecretProvider + RoleProfile + SettingsView contract |
| `01_ui/future/00_ui_future_architecture.md` | THIS blueprint's source of truth — every section here cites architecture sections by number |

### 1.6 Visual Preservation Rule restated

> Per architecture §2: **The current visual appearance of the application is preserved exactly.** This blueprint MUST NOT introduce visual changes. Any visual change requires SEPARATE explicit user approval with screenshots before/after.

Every per-component blueprint section in this file repeats a "Visual preservation (mandatory)" subsection citing architecture §2 + §22.

### 1.7 Approval gate

This blueprint is a **proposal**. It MUST NOT be acted on (no code written, no files moved, no tests added) until the user explicitly approves via the chat interface. See §33 Acceptance & Approval Gate.

### 1.8 Out of scope (explicit non-goals)

- ❌ Code commits.
- ❌ Modification of `current/`.
- ❌ Modification of any approved future file other than this one.
- ❌ Decisions about other layers' internals.
- ❌ Theme / color / layout / wording changes.
- ❌ Replacing PyQt6 (architecture §27.1).
- ❌ Offline writes (architecture §19.16, §27.10).
- ❌ Multi-server HA (architecture §32.6).
- ❌ Generated client SDK from OpenAPI (architecture §30.7 — handwritten Gateway for first impl).

---

## 2. Mandatory Cross-References to the Architecture

This blueprint cites the architecture by section number. Reviewers MUST cross-check each citation against `00_ui_future_architecture.md`. Citations are not paraphrases — the architecture text is authoritative.

### 2.1 Section-by-section anchor map

| Architecture § | Blueprint § |
|----------------|-------------|
| §2 Visual Preservation Rule | §8 Visual Preservation Blueprint + every per-component section |
| §3 Current Lessons (strengths to preserve, weaknesses to remove, historical bugs) | §9 BaseWindow / DialogService blueprint + per-component sections + §29 Forbidden Implementation Patterns |
| §4 Future UI Responsibility (4.1–4.21) | §3 Module Layout + per-component blueprints (§10–§23) |
| §5 Out of Scope (5.1–5.8) | §29 Forbidden Implementation Patterns + §26 Static / CI Enforcement |
| §6 Server / Client / Standalone topology | §5 ClientGateway + §6 StandaloneGateway + §28 Migration Sequencing |
| §7 UiServiceGateway architecture | §4 UiServiceGateway Blueprint |
| §8 Presentation State Architecture | §7 Presentation State + Actions Blueprint |
| §9 Main Window architecture | §10 MainWindow Split Blueprint |
| §10 Table / Search / Filter | §11 Cases / Table / Filter Blueprint |
| §11 Record Form / Case Editing | §12 RecordForm / OCC Blueprint |
| §12 Import Workflow | §13 Import Workflow Blueprint |
| §13 Export Workflow | §14 Export Workflow Blueprint |
| §14 Notification / Tray / Dialog (incl. §14.8.A/B/C topology paths) | §15 Notification / Tray / Dialog Blueprint |
| §15 Undo / Soft Delete / Restore | §16 Undo / Soft Delete / Restore Blueprint |
| §16 Settings UI | §17 Settings UI Blueprint |
| §17 History / Audit / Status | §18 History / Audit / Status Blueprint |
| §18 First Run / Pairing / Server Setup | §19 FirstRun / Pairing Blueprint |
| §19 Error / Conflict / Offline | §22 Error / Conflict / Offline Blueprint |
| §20 Eventing / SSE / Refresh | §20 Eventing / SSE / Refresh Blueprint |
| §21 Threading / Workers / Progress / Cancellation | §21 Threading / Progress / Cancellation Blueprint |
| §22 Theme / Styles / Visual Tokens | §23 Theme / Styles Blueprint |
| §23 UI Boundary with Services / Communication | §25 UI Boundary Mapping table |
| §24 Component Ownership Decisions | §24 Component Migration Matrix |
| §25 Anti-patterns Avoided | §29 Forbidden Implementation Patterns |
| §26 Required Behavioral Guarantees | §27 Testing Blueprint |
| §27 Technology / Representation Decisions | §30 Decisions Made |
| §28 Testing Blueprint (architecture's high-level testing list) | §27 Testing Blueprint (this file's expanded test surface) |
| §29 Static / CI Enforcement | §26 Static / CI Enforcement |
| §30 Open Questions | §31 Open Questions |
| §31 Review Notes Before Coding | §32 Review Notes Before Coding |
| §32 Closure | §33 Acceptance & Approval Gate + §34 Closure |

### 2.2 Mandatory cross-references to other future files

| Other future § | Used in blueprint § |
|----------------|---------------------|
| Cross-Cutting Primitives §5 (EventPublisher / EventSubscriber Protocol surface) | §4.10, §7.5, §15.5, §20 |
| Cross-Cutting Primitives §5.5 (main-thread marshaller) | §9.4, §15.4, §20.3, §21.5 |
| Cross-Cutting Primitives §5.11 (event_id + idempotency) | §20.6 |
| Cross-Cutting Primitives §5.17 (destroyed-widget guard) | §9.4, §20.5 |
| Cross-Cutting Primitives §6 (EventInstance / EventDescriptor) | §4.10, §20.4 |
| Cross-Cutting Primitives §11–§17 (Reliability primitive event surface) | §15.5, §20.4, §22.5 |
| Cross-Cutting Primitives §22 (CancelToken + ProgressCallback contracts) | §21.3, §21.4 |
| Services & Jobs future §6 (Application Services thin orchestration) | §6.4 (StandaloneGateway delegation), §11.4, §12.6, §13.5, §14.5 |
| Services & Jobs future §6.6 (NotificationCycleService composition) | §15.6 |
| Services & Jobs future §9 (NotificationDispatcher port + NotificationDisplayAdapter port shape) | §15.4, §15.7 |
| Services & Jobs future §9.11 (audit_writer.write_notification_action contract) | §15.4 |
| Services & Jobs future §10 (DeadLetterService) | §22.13 (admin UI if exposed) |
| Services & Jobs future §11.9 (BackupRequiredError) | §13.7 |
| Services & Jobs future §11.10 (Cancel = ROLLBACK) | §13.10 |
| Services & Jobs future §11.15 (Application Service publishes import.* events) | §13.12 |
| Services & Jobs future §12 (ExportApplicationService) | §14 |
| Services & Jobs future §22 (CancelToken / ProgressCallback) | §21 |
| Communication future §10 (ApiClient typed methods) | §5.4 |
| Communication future §10.13 (RPC_DISABLED / RPC_ENABLED events) | §22.7 |
| Communication future §11 (auth + token rotation) | §17.6, §19.5 |
| Communication future §11.5 (cert pinning fail-closed) | §22.6 |
| Communication future §11.10 (IdentityContext explicit, ContextVar restricted) | §4.5, §5.5, §6.5 |
| Communication future §14 (SSE event delivery) | §20.2 |
| Communication future §15 (full_resync) | §20.7, §22.10 |
| Communication future §17 (file upload / download) | §12.5, §14.4 |
| Communication future §19 (EventStreamClient) | §20.2 |
| Communication future §21 (offline / degraded — fail-closed for mutations) | §22.10 |
| Communication future §22 (pairing) | §19 |
| Communication future §27.6 (ContextVar discipline) | §26.5 |
| Communication future §31.4 (handwritten ApiClient first impl) | §1.8 |
| Configuration future §6 (ConfigStore + SecretProvider) | §17.4 |
| Configuration future §11 (IdentityContext shape) | §4.5 |
| Configuration future §16 (settings generation counter) | §17.6 |
| Configuration future RoleProfile | §6.2 |
| Database future (typed DTOs only; no UI access) | §11.2, §29.1 |
| BL future (BL pure deterministic — UI NEVER calls) | §29.1 |

### 2.3 Cross-reference discipline

- Every per-component blueprint subsection cites at least one architecture section AND one cross-layer future section.
- If a citation is missing, the section is incomplete and CANNOT pass review.
- If a citation contradicts the cited file, this blueprint is wrong (citations are not paraphrases — read the source).

### 2.4 Manifest decisions consumed

| Manifest § | Used in blueprint § |
|------------|---------------------|
| §4.1 audit ownership (per-row audit; HistoryRepository) | §18 |
| §4.3 R5-4 lifecycle / boot ordering split | §28 (migration sequencing acknowledges Lifecycle owns boot order) |
| §4.7 i18n / theme alignment (single token source of truth) | §23 |
| §4.10 NotificationDispatcher 4-way split (BL / Services / UI / Communication) | §15 |
| §4.16 tray = UI surface (move from `modules/` to `ui/`) | §3.4, §15.3, §24 |

---

## 3. UI Module / Package Layout

> **Per architecture §4 Future UI Responsibility + §9.3 split monolith approach + §31.11 no new layer / folder.**
>
> **Visual preservation note**: package reshuffle MUST NOT touch theme tokens, QSS files, or visual identity. Per architecture §2, this section reorganizes Python imports and module ownership ONLY.

### 3.1 Top-level UI tree (target shape)

> **This tree is the target final shape. During migration, mirror it under `ui/redesign/` as defined in §3.6.**

```
Code/ui/
├── __init__.py                          # Package entrypoint (lazy imports as today)
├── contracts/
│   ├── __init__.py
│   ├── ui_service_gateway.py            # UiServiceGateway Protocol (per architecture §7)
│   ├── identity_context.py              # IdentityContext alias re-export (NOT a new definition; defined in Configuration §11)
│   └── presentation.py                  # Common presentation primitives (ErrorDisplay, ConnectionStatus enum, OccConflict)
├── adapters/
│   ├── __init__.py
│   ├── client_gateway.py                # ClientGateway implementation (wraps Communication ApiClient; per arch §7.2)
│   ├── standalone_gateway.py            # StandaloneGateway implementation (wraps Application Services; per arch §7.3)
│   ├── notification_display.py          # NotificationDisplayAdapter implementation (UI side of Services §9 port)
│   ├── notification_display_coordinator.py  # Client-side coordinator for §14.8.B cross-process flow
│   ├── progress_marshaller.py           # ProgressCallback wrapper marshalling to UI thread (per arch §27.6)
│   └── event_subscription.py            # Subscription handle bridging Eventing primitive ↔ widgets
├── state/
│   ├── __init__.py
│   ├── shell_state.py                   # MainWindowState (active scope, connection status, banner)
│   ├── cases_state.py                   # CasesScreenState (per arch §8.3)
│   ├── record_form_state.py             # RecordFormState (per arch §11.2)
│   ├── import_state.py                  # ImportWizardState (per arch §13)
│   ├── export_state.py                  # ExportDialogState
│   ├── settings_state.py                # SettingsScreenState (per arch §16)
│   ├── history_state.py                 # HistoryScreenState (per arch §17)
│   ├── status_state.py                  # StatusManagerState
│   ├── first_run_state.py               # FirstRunWizardState (per arch §18)
│   └── notification_display_state.py    # State for the active notification modal (singleton sentinel state)
├── actions/
│   ├── __init__.py
│   ├── shell_actions.py                 # MainWindowActions (scope switch, manual cycle trigger via Gateway)
│   ├── cases_actions.py                 # CasesScreenActions (per arch §8.4)
│   ├── record_form_actions.py           # RecordFormActions (load, save, OCC reload)
│   ├── import_actions.py                # ImportWizardActions (analyze, commit, cancel)
│   ├── export_actions.py                # ExportDialogActions
│   ├── settings_actions.py              # SettingsScreenActions
│   ├── history_actions.py               # HistoryScreenActions
│   ├── status_actions.py                # StatusManagerActions
│   ├── first_run_actions.py             # FirstRunWizardActions (pair, verify cert)
│   └── notification_display_actions.py  # Adapter-internal actions (action logging, modal lifecycle)
├── windows/
│   ├── __init__.py
│   ├── base/
│   │   ├── __init__.py
│   │   ├── base_window.py               # BaseWindow contract (preserved per arch §4.4 + current §2.1)
│   │   ├── dialog_service.py            # Thread-safe modal helper (preserved per current 03)
│   │   ├── window_close_mixin.py        # Bounded worker drain mixin (preserved per current §2.4)
│   │   └── subscription_tracker.py      # Counter-based pause + auto-unsubscribe per arch §20.10
│   ├── main_window/
│   │   ├── __init__.py
│   │   ├── main_window.py               # Shell only (≤ 500 lines target; ≤ 800 lines failure per arch §29.2)
│   │   ├── main_window_layout.py        # Static layout composition extracted out
│   │   ├── connection_status_indicator.py
│   │   ├── stat_cards/
│   │   │   ├── stat_cards_widget.py     # Extracted from inline _StatCard (per arch §9.3)
│   │   │   └── stat_cards_view.py
│   │   └── background/
│   │       └── background_widget.py     # Extracted from inline _BackgroundWidget (per arch §9.3)
│   ├── cases_screen/
│   │   ├── __init__.py
│   │   ├── cases_screen.py              # Composes table + sidebar + toolbar
│   │   ├── table_widget.py              # TableCard / paintEvent preserved (per arch §10.1)
│   │   ├── table_card.py                # Custom card render
│   │   ├── filter_popup.py              # Cascading filter (preserved per arch §10.8)
│   │   ├── sidebar_drawer.py            # Drawer slide animation preserved
│   │   └── inline_edit_overlay.py       # Cell editing race solution (per arch §10.14)
│   ├── record_form/
│   │   ├── __init__.py
│   │   ├── record_form.py               # Form shell
│   │   ├── field_widgets.py             # Typed field rendering
│   │   ├── attachment_panel.py          # File attach UI
│   │   └── occ_conflict_dialog.py       # OCC visible conflict (per arch §11.5)
│   ├── import_window/
│   │   ├── __init__.py
│   │   ├── import_window.py             # Wizard shell
│   │   ├── analyze_step.py
│   │   ├── mapping_step.py
│   │   ├── inspector/
│   │   │   ├── import_issue_inspector.py
│   │   │   └── correction_panel.py
│   │   └── progress_step.py
│   ├── export_dialog/
│   │   ├── __init__.py
│   │   ├── export_dialog.py
│   │   └── progress_dialog.py
│   ├── settings_window/
│   │   ├── __init__.py
│   │   ├── settings_window.py
│   │   ├── dynamic_field_factory.py     # Builds widget per SettingDescriptor.type (per arch §16.2)
│   │   └── secret_input_panel.py        # Masked input + rotate flow (per arch §16.6)
│   ├── history_window/
│   │   ├── __init__.py
│   │   ├── history_window.py
│   │   └── history_pagination.py
│   ├── status_manager/
│   │   ├── __init__.py
│   │   └── status_manager_window.py
│   ├── first_run/
│   │   ├── __init__.py
│   │   ├── first_run_dialog.py
│   │   ├── role_select_step.py
│   │   ├── pairing_step.py
│   │   ├── cert_verify_step.py
│   │   └── lan_discovery_panel.py
│   ├── detail_window/
│   │   ├── __init__.py
│   │   └── detail_window.py             # Preserved as-is per arch §24.1 row "DetailWindow"
│   ├── notification_dialog/
│   │   ├── __init__.py
│   │   ├── notification_dialog.py       # QDialog (NOT BaseWindow — per arch §14.3 tripwire)
│   │   └── notification_dialog_view.py
│   └── undo_toast/
│       ├── __init__.py
│       └── undo_toast.py                # Self-managed lifecycle (preserved per current 06 + arch §15.3)
├── tray/
│   ├── __init__.py
│   ├── tray.py                          # MOVED from modules/tray.py per Manifest §4.16 + arch §14.2
│   ├── tray_state.py
│   └── tray_event_subscriber.py
├── theme/
│   ├── __init__.py
│   ├── tokens.py                        # Single source of truth (consolidated per arch §22.2)
│   ├── styles.py                        # QSS templates referencing tokens
│   └── qss/
│       ├── light.qss
│       └── dark.qss
├── components/                          # Reusable visual building blocks (NOT screen-specific)
│   ├── __init__.py
│   ├── card.py
│   ├── pill.py
│   ├── action_button.py
│   ├── progress_bar.py
│   ├── error_banner.py
│   └── loading_indicator.py
└── compatibility/                       # Migration-only; removal-gate enforced
    ├── __init__.py
    ├── legacy_remote_module.py          # _RemoteModule shim (per Communication §11.2 — REMOVAL GATE)
    └── legacy_proxy_install.py          # sys.modules install for legacy windows during migration
```

### 3.2 Naming conventions

- **State modules** (`ui/state/*`): Pure Python. ZERO PyQt imports. Name = `<screen_or_workflow>_state.py`. Class name = `<Screen>State` (singular, no suffix).
- **Actions modules** (`ui/actions/*`): Pure Python. ZERO PyQt imports. Name = `<screen_or_workflow>_actions.py`. Class name = `<Screen>Actions`.
- **Windows / screens** (`ui/windows/*`): PyQt6 widgets allowed. Class name = `<Screen>Screen` or `<Screen>Window` or `<Screen>Dialog` per Qt convention.
- **Adapters** (`ui/adapters/*`): UI-side implementations of ports defined elsewhere. Name = `<port>_adapter.py` or `<port>_<role>.py`.
- **Contracts** (`ui/contracts/*`): UI-facing Protocols. Name = `<concept>.py`.
- **Theme** (`ui/theme/*`): single source of visual truth (per arch §22).

### 3.3 Naming rule for monolith descendants

Architecture §9.3 + §29.2 require ≤ 500 lines warning / ≤ 800 lines failure per file. The split rule is:

- **Shell** = window class composing children. Names: `main_window.py`, `cases_screen.py`, `record_form.py`, `import_window.py`, `settings_window.py`, `history_window.py`, `first_run_dialog.py`. Each ≤ 500 lines.
- **Children** = extracted child widgets. Each ≤ 300 lines.
- **State** = pure dataclass. ≤ 200 lines per state module.
- **Actions** = methods that mutate state via Gateway. ≤ 400 lines per actions module (split into multiple if larger).

If a window's shell exceeds 500 lines after extraction, the migration step is incomplete; revisit child boundaries.

### 3.4 Tray relocation

Per architecture §4.12 + §14.2 + Manifest §4.16:
- Source: `Code/modules/tray.py` (current location).
- Target: `Code/ui/tray/tray.py`.
- Migration: copy → modify imports → swap call-sites → delete original (per §28 migration sequencing).
- Visual identity preserved (icon, balloon, menu items per arch §14.9).

### 3.5 Compatibility folder removal gate

Per architecture §31.3 + Communication §11.2:
- `ui/compatibility/legacy_remote_module.py` and `ui/compatibility/legacy_proxy_install.py` exist ONLY for migration.
- They MUST be deleted once the new ApiClient + UiServiceGateway flow is wired AND every UI screen uses Gateway only.
- Removal gate condition: zero `_RemoteModule` references outside `compatibility/` AND zero `sys.modules['modules.` mutations outside `compatibility/`.
- Removal gate verification: see §26.1 forbidden patterns.

### 3.6 What about `ui/redesign/`?

Per the user's stored memory: `ui/` is frozen; new screens go to `ui/redesign/` (enforced by `tests/test_ui_frozen.py` allowlist).

This blueprint refers to the **target architectural shape** of the UI package after the migration completes. During migration:
- New code (per this blueprint) lands in `ui/redesign/<package>` mirroring the §3.1 tree.
- Existing `ui/` modules remain frozen and are consumed via legacy paths until their replacement screens are wired.
- Per §28 migration sequencing, individual screens are cut over from `ui/` to `ui/redesign/` one at a time; the `tests/test_ui_frozen.py` allowlist is updated only when a migration step lands.

The trees in §3.1 use `ui/` for readability — when implemented, every path is rooted under `ui/redesign/` until the migration is complete. The naming and shape are unchanged.

### 3.7 Forbidden in module layout

- ❌ A new top-level layer outside `01_ui/` (per architecture §31.11).
- ❌ A `ui/services/` or `ui/business_logic/` folder (UI does NOT own these — architecture §5.1, §5.4).
- ❌ A `ui/database/` folder (UI does NOT own DB — architecture §5.2).
- ❌ A `ui/eventing/` folder (Cross-Cutting Primitives owns — architecture §5.8).
- ❌ A `ui/communication/` folder (Communication owns transport — architecture §5.3).
- ❌ Theme files outside `ui/theme/` (architecture §22.3).
- ❌ Inline custom widgets inside main_window monolith (architecture §9.7 + §3.3 above).
- ❌ Sub-packages under `ui/` that import `from PyQt6` if they are state / actions / contracts (architecture §8.10 + §29.3).

### 3.8 Acceptance for module layout

- [ ] Target tree (§3.1) committed as part of this blueprint approval (no source code yet — just the tree).
- [ ] Static check: `ui/state/` files have zero `from PyQt6` imports (architecture §8.10).
- [ ] Static check: `ui/actions/` files have zero `from PyQt6` imports (architecture §29.3).
- [ ] Static check: `ui/contracts/` files have zero PyQt imports.
- [ ] Static check: every file ≤ 500 lines (warning) / ≤ 800 lines (failure) per architecture §29.2.
- [ ] Static check: zero new top-level packages outside `ui/`.
- [ ] Static check: `ui/compatibility/` exists only with removal-gate annotation; CI fails build if compatibility files referenced after gate condition met.
- [ ] Visual preservation: tree reshuffle does NOT change tokens or QSS; verified via `git diff -- '*.qss' 'theme.py'` showing zero functional changes.

---

## 4. UiServiceGateway Blueprint

> **Cross-references**: architecture §7 (UiServiceGateway architecture), §6 (topology), §27.3 (Protocol-typed boundary). Communication future §10 (ApiClient surface), §11.10 (IdentityContext), Services & Jobs future §6 (Application Services), §22 (CancelToken / ProgressCallback). Configuration future §11 (IdentityContext shape).

### 4.1 Location

```
ui/contracts/ui_service_gateway.py
```

Single Protocol module. ZERO PyQt imports. ZERO concrete repository / Application Service / ApiClient imports — ONLY type aliases for the inputs / results / exceptions defined elsewhere.

### 4.2 Protocol shape (conceptual)

The full Protocol surface is given in architecture §7.1. This blueprint adds implementation discipline rules that must hold for both `ClientGateway` (§5) and `StandaloneGateway` (§6).

```
class UiServiceGateway(Protocol):
    """
    UI-facing boundary. Both ClientGateway and StandaloneGateway implement this.

    All methods:
      - accept frozen dataclass DTO inputs (NEVER raw dicts).
      - return frozen dataclass DTO results (NEVER raw dicts).
      - accept explicit IdentityContext parameter (NEVER read ContextVars for identity).
      - raise typed ServiceError subclasses (mapped to UI presentation per arch §19.1).
      - long-running ops accept optional CancelToken + ProgressCallback (per Services & Jobs §22).

    The Protocol surface is fixed; new methods require updating BOTH implementations
    + integration tests on BOTH sides + this blueprint's §25 boundary mapping.
    """

    # ── Cases ──────────────────────────────────────────────
    def create_case(self, input: CreateCaseInput, context: IdentityContext) -> CreateCaseResult: ...
    def update_case(self, input: UpdateCaseInput, context: IdentityContext) -> UpdateCaseResult: ...
    def soft_delete_case(self, case_id: int, context: IdentityContext) -> DeleteResult: ...
    def restore_case(self, case_id: int, context: IdentityContext) -> RestoreResult: ...
    def get_case_detail(self, case_id: int, context: IdentityContext) -> CaseDetail: ...
    def list_cases(self, filter: CaseFilter, context: IdentityContext) -> CaseListResult: ...
    def search_cases(self, query: SearchQuery, context: IdentityContext) -> SearchResult: ...
    def find_duplicates_for_form(
        self, key: DedupKey, context: IdentityContext
    ) -> tuple[CaseDTO, ...]: ...

    # ── Import ─────────────────────────────────────────────
    def analyze_import(
        self, input: ImportAnalyzeInput, context: IdentityContext
    ) -> ImportReport: ...
    def commit_import(
        self,
        report: ImportReport,
        options: ImportOptions,
        context: IdentityContext,
        cancel: CancelToken | None = None,
        progress: ProgressCallback | None = None,
    ) -> ImportResult: ...

    # ── Export ─────────────────────────────────────────────
    def export_excel(
        self,
        input: ExportExcelInput,
        context: IdentityContext,
        cancel: CancelToken | None = None,
        progress: ProgressCallback | None = None,
    ) -> ExportResult: ...
    def export_ical(
        self,
        input: ExportIcalInput,
        context: IdentityContext,
        cancel: CancelToken | None = None,
        progress: ProgressCallback | None = None,
    ) -> ExportResult: ...

    # ── Notification cycle (manual) ────────────────────────
    def run_manual_cycle(self, context: IdentityContext) -> CycleResult: ...
    # Per Architecture §7.1 (RCG-005 / F-020 reconciliation): Architecture now declares
    # report_notification_delivery on the Gateway Protocol; this Blueprint mirrors it.
    # Client-side only; standalone returns success directly (delivery is local).
    def report_notification_delivery(
        self, request_id: str, result: NotificationDeliveryResult, context: IdentityContext
    ) -> None: ...

    # ── Jobs ───────────────────────────────────────────────
    def get_job_status(self, job_id: str, context: IdentityContext) -> JobStatus: ...
    def cancel_job(self, job_id: str, context: IdentityContext) -> None: ...

    # ── Files ──────────────────────────────────────────────
    # Case attachment download — strict `case_id: int` per Architecture §7.1
    # (RCG-005 / F-021 reconciliation: the earlier draft `case_id: int | None` is REMOVED
    # because nullable case_id hid export-vs-attachment intent. Export results use the
    # separate `download_export` method below).
    def upload_file(
        self, local_path: str, context: IdentityContext
    ) -> StagedPath: ...
    def download_file(
        self, case_id: int, filename: str, context: IdentityContext
    ) -> bytes: ...
    # Export result download — separate method per Architecture §7.1 (RCG-005 / F-021).
    # Export results are NOT attached to a case_id; ExportApplicationService produces
    # the artifact; UI requests the bytes by export_id. Communication maps to its
    # export-download endpoint.
    def download_export(
        self, export_id: str, context: IdentityContext
    ) -> bytes: ...

    # ── Settings (read; mutation admin-only — see §17) ─────
    def get_settings_view(self, context: IdentityContext) -> SettingsView: ...
    def update_settings(
        self, update: SettingsUpdate, context: IdentityContext
    ) -> SettingsView: ...

    # ── History ────────────────────────────────────────────
    def list_history(
        self, filter: HistoryFilter, context: IdentityContext
    ) -> HistoryListResult: ...

    # ── Status manager ─────────────────────────────────────
    def list_statuses(self, context: IdentityContext) -> tuple[StatusOption, ...]: ...
    def create_status(
        self, input: StatusCreateInput, context: IdentityContext
    ) -> StatusOption: ...
    def delete_status(
        self, status_id: int, context: IdentityContext
    ) -> DeleteResult: ...

    # ── Dead-letter / admin (if exposed) ──────────────────
    def inspect_dead_letter(self, context: IdentityContext) -> DeadLetterListResult: ...
    def force_retry_dead_letter(
        self, case_id: int, context: IdentityContext
    ) -> RetryResult: ...

    # ── Auth / pairing ─────────────────────────────────────
    def pair_with_server(self, invite_uri: str) -> PairResult: ...
    # Per Architecture §7.1 (RCG-005 / F-020 reconciliation): Architecture now declares
    # discover_servers on the Gateway Protocol; this Blueprint mirrors it. UI requests;
    # Communication owns LAN discovery transport (UDP per Communication §3.20 + §22.1).
    # Standalone-mode StandaloneGateway raises OperationNotSupportedInStandaloneError
    # (no remote server to discover when running in single process).
    def discover_servers(self) -> tuple[ServerInfo, ...]: ...
    def get_connection_status(self) -> ConnectionStatus: ...

    # ── Events ─────────────────────────────────────────────
    def subscribe_events(
        self,
        descriptors: tuple[str, ...] | None = None,
        owner: object | None = None,
    ) -> EventSubscription: ...

    # ── Lifecycle ──────────────────────────────────────────
    def close(self) -> None: ...
```

### 4.3 Method group ownership matrix

| Group | Architecture § | Owner of underlying behavior |
|-------|----------------|-----------------------------|
| Cases (CRUD + queries) | §10, §11, §15 | Services & Jobs `CaseApplicationService` + `CaseQueryService` (consumed via Application Service in standalone; via ApiClient in client) |
| Import | §12 | Services & Jobs `ImportApplicationService` |
| Export | §13 | Services & Jobs `ExportApplicationService` |
| Notification cycle | §14 | Services & Jobs `NotificationCycleService` |
| Jobs | §21 | Services & Jobs WorkerPool (per Services §22) |
| Files | §11.6, §12.5, §14.4 | Services & Jobs `UploadStagingService` + Communication transport |
| Settings | §16 | Configuration `ConfigStore` + `SecretProvider` (via Application Service that wraps them) |
| History | §17 | Database `HistoryRepository` (via Application Service `HistoryQueryService`) |
| Status manager | §17.3 | Database `StatusRepository` (via Application Service) |
| Dead-letter | §17, §22.13 | Services & Jobs `DeadLetterService` |
| Auth / pairing | §18 | Communication `pairing` + `auth` modules |
| Events | §20 | Cross-Cutting Primitives Eventing primitive (via injected `EventSubscriber`) |

### 4.4 IdentityContext discipline

Per architecture §7.6 + §31.4 + Communication §11.10 corrected:

- Every method except `pair_with_server`, `discover_servers`, `get_connection_status`, `subscribe_events`, `close` accepts `context: IdentityContext` as last positional argument.
- The four exempt methods are pre-authentication / transport-level / lifecycle calls; they MUST NOT carry IdentityContext (no authenticated user yet).
- UI screens construct `IdentityContext` once per user-initiated request boundary and reuse for all sub-calls.
- UI screens do NOT read ContextVars for identity / scope / authorization decisions.
- Concrete shape of `IdentityContext` is owned by Configuration §11; UI re-exports the alias from `ui/contracts/identity_context.py` to avoid `from configuration import IdentityContext` litter in screens.

### 4.5 Typed input / output discipline

- All `*Input` / `*Result` / `*View` types are **frozen dataclasses** (NOT raw dicts; NOT mutable).
- Definitions live in **Services & Jobs** future (when defining input / output shape for Application Service surface) or in **Communication** future (when defining wire schema).
- UI re-exports them via `ui/contracts/presentation.py` for ergonomic imports inside screens.
- UI MUST NOT define its own copies of these DTOs.

### 4.6 Long-running operation contract

Per architecture §7.10 + §21 + Services & Jobs §22:

- Long-running methods (`commit_import`, `export_excel`, `export_ical`, `run_manual_cycle`, `find_duplicates_for_form` if large search): accept `cancel: CancelToken | None` + `progress: ProgressCallback | None`.
- The **Protocol** signature uses `CancelToken` and `ProgressCallback` types from `services/contracts/cancel_token.py` and `services/contracts/progress_callback.py` (per Services & Jobs §22.1, §22.2).
- The UI passes UI-thread-safe wrappers:
  - `CancelToken` is thread-safe by contract; UI just calls `request()`.
  - `ProgressCallback` is wrapped via `ui/adapters/progress_marshaller.py` so the UI's binding code runs on the Qt main thread (per architecture §27.6).

### 4.7 Error mapping discipline

Per architecture §19.1 + §7.9:

- Both implementations propagate **typed `ServiceError` subclasses** to UI screens.
- Screens consume per the §19.1 mapping table (this blueprint's §22).
- Implementations MAY (but are NOT required to) catch and re-raise as UI-friendly subclasses (e.g., `UiAuthenticationError extends AuthenticationError`); the architecture allows this but does NOT mandate it.
- Implementations MUST NOT swallow errors silently.
- Implementations MUST NOT raise raw `Exception` or untyped `RuntimeError` (architecture §29.1 forbidden pattern).

### 4.8 Event subscription contract

Per architecture §7.11 + §20:

```
@dataclass
class EventSubscription:
    """Subscription handle returned by gateway.subscribe_events.

    Owner-tracked: when the owner is destroyed (per BaseWindow tracking),
    the subscription auto-releases via the Eventing primitive's WeakRef + identity-based cleanup.
    """
    descriptors: tuple[str, ...]
    owner_id: int
    release: Callable[[], None]   # explicit release for test or non-BaseWindow callers
```

Implementations:
- `ClientGateway.subscribe_events` wraps Communication's `EventStreamClient` (SSE) PLUS a local `EventSubscriber` (Eventing primitive) — see §5.7.
- `StandaloneGateway.subscribe_events` wraps the local `EventSubscriber` only (events come from Application Services post-commit).

Both implementations marshal subscriber callbacks to the Qt main thread via the Eventing primitive's main-thread adapter (Cross-Cutting Primitives §5.5).

### 4.9 Method addition rule

Adding a new method to `UiServiceGateway`:

1. Add to the Protocol in `ui/contracts/ui_service_gateway.py`.
2. Implement in `ClientGateway` (delegating to ApiClient method that must already exist in Communication §10).
3. Implement in `StandaloneGateway` (delegating to Application Service method that must already exist in Services & Jobs §6).
4. Update §25 UI Boundary Mapping table.
5. Add static check + integration test for both modes.
6. Update architecture §7.1 if the addition is architectural rather than mechanical (architecture amendment requires its own approval).

### 4.10 Forbidden in UiServiceGateway

- ❌ Methods returning raw dicts (use frozen dataclass DTOs).
- ❌ Methods that require ContextVar reads (use explicit `IdentityContext`).
- ❌ Methods exposing repository handles, raw connections, raw transactions, or raw cursors.
- ❌ Methods exposing BL function references (`business_logic.X` direct).
- ❌ Methods exposing raw `event_bus` / `EventInstance` factory access.
- ❌ Methods returning `Any` or `object` for top-level result types.
- ❌ Synchronous methods that internally `time.sleep(N)` blockingly (architecture §29.1 forbidden in UI thread).

### 4.11 Acceptance for UiServiceGateway

- [ ] Protocol committed at `ui/contracts/ui_service_gateway.py` with method surface in §4.2.
- [ ] Each method's input / result type imported from Services & Jobs / Communication / Configuration future modules — NEVER redefined in UI.
- [ ] Static check: zero `from modules.cases_db` (or any repository) in the contract module.
- [ ] Static check: zero `from PyQt6` in the contract module.
- [ ] Static check: zero `from utils.event_bus` in the contract module.
- [ ] Test: contract-level conformance test that ensures both implementations expose every Protocol method.
- [ ] Test: passing `IdentityContext` is mandatory on every non-exempt method (typing test + runtime guard if needed).
- [ ] Test: Protocol is structural-typed (`@runtime_checkable`) so duck-typed `MockGateway` works in UI tests.

---

## 5. ClientGateway Blueprint

> **Cross-references**: architecture §6.1 (client mode), §7.2 (client implementation), §10–§22 (per-action pattern). Communication future §10 (ApiClient), §14 (SSE), §11 (auth + token rotation), §15 (full_resync), §17 (file upload / download), §19 (EventStreamClient), §22 (pairing).

### 5.1 Location

```
ui/adapters/client_gateway.py
```

### 5.2 Construction

`ClientGateway` is constructed by Lifecycle composition root when `RoleProfile.role == 'client'`. Per architecture §7.13:

```
class ClientGateway:
    """
    Wraps Communication ApiClient + EventStreamClient.

    All Gateway methods delegate one-to-one to ApiClient methods (typed Pydantic over HTTP),
    OR call out to Communication discovery / pairing helpers for pre-auth flows.

    Threading: ApiClient owns its own HTTP threads. Gateway methods are
    synchronous from the UI's perspective (UI screens call from worker threads when
    long-running, or accept synchronous return for short calls). Progress callbacks
    invoked by ApiClient are wrapped in ui/adapters/progress_marshaller.py to marshal
    onto the Qt main thread.
    """

    def __init__(
        self,
        api_client: ApiClient,                # Communication-owned, per Communication §10
        event_stream_client: EventStreamClient,  # Communication-owned, per Communication §19
        local_event_subscriber: EventSubscriber, # Cross-Cutting Primitives §5
        progress_marshaller_factory: Callable[[ProgressCallback | None], ProgressCallback | None],
        config_store_view: ConfigStoreView,    # for client-side per-PC opt-out checks (R3-6)
    ):
        self._api = api_client
        self._stream = event_stream_client
        self._events = local_event_subscriber
        self._wrap_progress = progress_marshaller_factory
        self._config = config_store_view
```

### 5.3 Per-method delegation

Each Gateway method:
1. Wraps `progress` via `progress_marshaller_factory` (if provided).
2. Calls the corresponding `ApiClient` method with input + context (+ wrapped progress + cancel).
3. Returns the typed result OR raises the typed `ServiceError` subclass that ApiClient mapped from the wire error per Communication §20.

Example (mutating call):
```
def create_case(self, input: CreateCaseInput, context: IdentityContext) -> CreateCaseResult:
    return self._api.create_case(input=input, context=context)
```

Example (long-running with progress):
```
def commit_import(
    self, report, options, context, cancel=None, progress=None,
) -> ImportResult:
    wrapped_progress = self._wrap_progress(progress)
    return self._api.commit_import(
        report=report, options=options, context=context,
        cancel=cancel, progress=wrapped_progress,
    )
```

### 5.4 ApiClient method requirement

Every `UiServiceGateway` method has a corresponding `ApiClient` method with matching typed input / result / error mapping. If a Gateway method does NOT have a matching `ApiClient` method:
- The Gateway method is **incomplete** for client mode.
- ClientGateway raises `NotImplementedError` (typed, NOT raw) with a clear message pointing to the missing Communication contract.
- This is an **architecture violation**, not a runtime fallback — the migration plan must add the missing ApiClient method (Communication §10) before the Gateway method ships.

### 5.5 IdentityContext propagation

Per Communication §11.10 (corrected):
- ClientGateway passes the explicit `IdentityContext` to `ApiClient`.
- ApiClient serializes the context into typed request headers (NOT into ContextVars at the wire boundary; ContextVars are reserved for the Communication request middleware on the SERVER side per Communication §11.10).
- The client side does NOT mutate ContextVars based on the context.

### 5.6 Token rotation handling

Per Communication §11 + §11.5:
- ApiClient internally handles 401 → token refresh per its own contract.
- On `AuthenticationError` exit (refresh exhausted): ClientGateway propagates to UI; UI shows re-auth prompt per architecture §19.4.
- Cert mismatch → `CertificateMismatchError` propagated; UI shows fail-closed dialog per architecture §19.6.
- ClientGateway does NOT auto-trust on cert mismatch (architecture §19.20 forbidden).

### 5.7 Event subscription wiring

Per architecture §20.2 + Communication §14 / §19:

```
def subscribe_events(self, descriptors=None, owner=None) -> EventSubscription:
    # Step 1: ensure EventStreamClient is connected (idempotent — Communication §19 owns retry).
    self._stream.ensure_connected()
    # Step 2: register a local subscriber on the Eventing primitive — EventStreamClient
    # republishes received SSE events into the local EventPublisher per Communication §19.
    return self._events.subscribe(descriptors=descriptors, owner=owner)
```

The local `EventSubscriber` is the **same** primitive whether SSE re-publishes events (client mode) or Application Services publish events (standalone mode) — per architecture §20.2 + §27.4.

### 5.8 Pre-auth methods

`pair_with_server`, `discover_servers`, `get_connection_status`:
- Do NOT carry `IdentityContext` (per §4.4 above).
- Delegate to Communication's `pairing` / `discovery` / `connection_status` modules (Communication §22 / §10.13).
- Available before any user authentication.

### 5.9 close() semantics

```
def close(self):
    self._stream.close()  # closes SSE
    self._api.close()     # closes HTTP session
```

Idempotent. Called by Lifecycle on shutdown.

### 5.10 Forbidden in ClientGateway

- ❌ Direct `from modules.cases_db` or any repository import (architecture §6.1).
- ❌ Direct `from server import rpc_app` (Communication is the boundary).
- ❌ `_RemoteModule` / `sys.modules` mutation (Communication §11.2).
- ❌ Direct `requests` / `urllib3` / `http.client` calls (Communication owns transport).
- ❌ Direct PostgreSQL connection (architecture §6.1).
- ❌ Custom retry loops (Reliability owned by Cross-Cutting Primitives — Communication uses it; Gateway just propagates).
- ❌ Reading ContextVars for authorization decisions.
- ❌ Catching `ServiceError` and silently returning a default.

### 5.11 Acceptance for ClientGateway

- [ ] Class committed at `ui/adapters/client_gateway.py`.
- [ ] Every UiServiceGateway method has a delegating implementation.
- [ ] Static check: zero repository / database imports.
- [ ] Static check: zero `_RemoteModule` references.
- [ ] Static check: zero `sys.modules['modules.` mutations.
- [ ] Test (mock ApiClient): each Gateway method calls the right ApiClient method with the right inputs.
- [ ] Test (mock ApiClient): on `AuthenticationError` from ApiClient, Gateway propagates without modification.
- [ ] Test (mock ApiClient): on `CertificateMismatchError`, Gateway propagates fail-closed (no auto-trust).
- [ ] Test (real ApiClient against test server): `subscribe_events` returns subscription that receives published events on the UI thread.
- [ ] Test: `close()` is idempotent.
- [ ] Test: pre-auth methods (`pair_with_server`, `discover_servers`, `get_connection_status`) work without `IdentityContext`.

---

## 6. StandaloneGateway Blueprint

> **Cross-references**: architecture §6.2 (standalone mode), §7.3 (standalone implementation). Services & Jobs future §6 (Application Services), §22 (CancelToken / ProgressCallback). Cross-Cutting Primitives §5 (Eventing).

### 6.1 Location

```
ui/adapters/standalone_gateway.py
```

### 6.2 Construction

`StandaloneGateway` is constructed by Lifecycle composition root when `RoleProfile.role == 'standalone'`. Per architecture §7.13:

```
class StandaloneGateway:
    """
    Wraps Application Services directly (in-process).

    All Gateway methods delegate one-to-one to the corresponding Application Service method.
    Application Services compose Repository + BL + PolicyProvider per Services & Jobs §6.

    Threading: Application Services run on the calling thread for fast ops, or use Services
    WorkerPool for long-running ops (per Services & Jobs §22). Progress callbacks invoked by
    Application Services / WorkerPool are wrapped in ui/adapters/progress_marshaller.py to
    marshal onto the Qt main thread.
    """

    def __init__(
        self,
        case_application_service: CaseApplicationService,
        case_query_service: CaseQueryService,
        import_application_service: ImportApplicationService,
        export_application_service: ExportApplicationService,
        notification_cycle_service: NotificationCycleService,
        notification_delivery_service: NotificationDeliveryService,  # standalone marks delivered locally
        maintenance_service: MaintenanceService,
        dead_letter_service: DeadLetterService,
        upload_staging_service: UploadStagingService,
        history_query_service: HistoryQueryService,
        status_application_service: StatusApplicationService,
        settings_application_service: SettingsApplicationService,
        job_status_service: JobStatusService,
        local_event_subscriber: EventSubscriber,
        progress_marshaller_factory: Callable[[ProgressCallback | None], ProgressCallback | None],
        connection_status: ConnectionStatusProvider,  # always 'standalone-local' status; no transport
    ):
        ...
```

### 6.3 Per-method delegation

Each Gateway method:
1. Wraps `progress` via `progress_marshaller_factory` (if provided).
2. Calls the corresponding Application Service method with typed input + context (+ wrapped progress + cancel).
3. Returns the typed result OR propagates the typed `ServiceError` subclass (Application Services raise typed errors per Services & Jobs §6.5).

Example (CRUD):
```
def create_case(self, input, context) -> CreateCaseResult:
    return self._case_app.create_case(input=input, context=context)
```

Example (long-running with progress):
```
def commit_import(
    self, report, options, context, cancel=None, progress=None,
) -> ImportResult:
    wrapped_progress = self._wrap_progress(progress)
    return self._import_app.commit_import(
        report=report, options=options, context=context,
        cancel=cancel, progress=wrapped_progress,
    )
```

### 6.4 Application Service method requirement

Every `UiServiceGateway` method has a corresponding **Application Service** method (Services & Jobs §6). If an Application Service method does NOT exist:
- The Gateway method is **incomplete** for standalone mode.
- StandaloneGateway raises `NotImplementedError` (typed) with clear message pointing to the missing Services & Jobs contract.
- This is an architecture violation; the migration plan must add the missing Application Service method before the Gateway method ships.

### 6.5 IdentityContext propagation

Per Communication §11.10 (corrected) + Configuration §11:
- StandaloneGateway passes the explicit `IdentityContext` to Application Services.
- Application Services pass it through to the Database transaction context (so audit rows carry the identity per Manifest §4.1).
- StandaloneGateway does NOT read ContextVars (those are reserved for Logging correlation only per Communication §27.6).

### 6.6 No transport / auth complexity

In standalone mode:
- No HTTP, no SSE, no token rotation, no cert pinning.
- `pair_with_server`, `discover_servers` raise `OperationNotSupportedInStandaloneError` (typed).
- `get_connection_status` returns `ConnectionStatus(role='standalone', state='LOCAL')` always.
- `report_notification_delivery` is a no-op (delivery is local; success was already recorded by the dispatcher inline).

### 6.7 Event subscription wiring

Per architecture §20.2 (standalone branch):

```
def subscribe_events(self, descriptors=None, owner=None) -> EventSubscription:
    return self._events.subscribe(descriptors=descriptors, owner=owner)
```

Application Services publish events post-commit per Services & Jobs §6.7 / §11.15. The local Eventing primitive marshals subscriber callbacks to the Qt main thread (Cross-Cutting Primitives §5.5).

### 6.8 close() semantics

```
def close(self):
    # Application Services are owned by Lifecycle composition root, NOT the Gateway.
    # Gateway just releases its own subscriptions / handles.
    pass  # nothing to close
```

Application Services lifecycle is owned by Lifecycle/future, NOT by the Gateway. The Gateway holds references but does not own shutdown.

### 6.9 Visual + behavioral parity with ClientGateway

Per architecture §6.4 (mode-independent UI code path) + §7.4 + §28.x acceptance criteria:
- Same UI screen test passes against both `StandaloneGateway` and `ClientGateway`.
- Differences are confined to:
  - Pre-auth methods (`pair_with_server`, `discover_servers` raise in standalone).
  - Internal job-submission semantics (standalone may run synchronously; client may submit a remote `job_id` and poll internally before returning the same typed result surface to screens).
  - Connection status (standalone always LOCAL).
- Both ALWAYS preserve typed input / output, IdentityContext, error mapping.

### 6.10 Forbidden in StandaloneGateway

- ❌ Direct `from modules.cases_db` or any repository import (use Application Service).
- ❌ Direct `from business_logic.X` calls (Application Service composes).
- ❌ Direct `database.X(...)` calls (Application Service composes via DatabaseSession).
- ❌ `_RemoteModule` references (legacy proxy mechanism — REMOVED in standalone).
- ❌ Reading ContextVars for authorization.
- ❌ Catching `ServiceError` and silently returning default.

### 6.11 Acceptance for StandaloneGateway

- [ ] Class committed at `ui/adapters/standalone_gateway.py`.
- [ ] Every UiServiceGateway method has a delegating implementation.
- [ ] Static check: zero repository / BL direct imports in the class.
- [ ] Static check: zero `_RemoteModule` references.
- [ ] Test (mock Application Services): each Gateway method calls the right Application Service method with the right inputs.
- [ ] Test: `pair_with_server` raises `OperationNotSupportedInStandaloneError`.
- [ ] Test: `get_connection_status` returns LOCAL state.
- [ ] Test: `subscribe_events` receives events published by Application Services on the UI thread.
- [ ] Test (parity): a UI smoke test that drives a CasesScreen produces identical observable behavior whether wired to StandaloneGateway or ClientGateway-with-fakes (the architecture §28.4 client / standalone integration smoke).

---

## 7. Presentation State + Actions Blueprint

> **Cross-references**: architecture §8 (presentation state architecture), §27.2 (representation), §27.7 (widgets stay visual), §27.9 (subscription lifecycle), §29.3 (boundary import enforcement: state / actions zero PyQt). Cross-Cutting Primitives §5.5 (main-thread marshaller).

### 7.1 Pattern recap

Per architecture §8:
- Per-screen `<Screen>State` dataclass — pure Python, ZERO PyQt imports.
- Per-screen `<Screen>Actions` class — methods that mutate state via Gateway calls; ZERO PyQt imports.
- Widget observes state and renders.

Architecture §8.8 explicitly says: NOT MVVM, NOT MVI, NOT Redux. Just **explicit separation**.

This blueprint specifies the implementation discipline for that separation.

### 7.2 State module shape

```
# ui/state/cases_state.py
from dataclasses import dataclass, field
from typing import FrozenSet, Tuple
# NOTE: zero PyQt imports.
# DTO imports come from Services / Database future contracts (re-exported via ui/contracts/presentation.py).
from ui.contracts.presentation import (
    CaseDTO, CaseFilter, ConnectionStatus, ErrorDisplay,
)


@dataclass
class CasesScreenState:
    """Presentation state for CasesScreen.

    Pure Python. Zero PyQt. Mutated only via CasesScreenActions methods.
    Widgets observe and re-render; mutation is single-owner (Actions class).
    """
    rows: Tuple[CaseDTO, ...] = ()
    filter: CaseFilter = field(default_factory=CaseFilter)
    sort: Tuple[str, ...] = ()
    selection: FrozenSet[int] = frozenset()
    is_loading: bool = False
    error: ErrorDisplay | None = None
    connection_state: ConnectionStatus = ConnectionStatus.UNKNOWN
    pagination_cursor: str | None = None
    # NOT included:
    # - Widget references (they live on the widget side).
    # - Mutex / lock primitives (state mutation is single-owner per §7.4).
    # - Thread / pool references (Services own).
    # - Cached SQL results (data fetched via Gateway).
```

Discipline:
- Use `@dataclass` (mutable for action-driven mutation) NOT `@dataclass(frozen=True)` for top-level state — fields like `rows`, `filter`, `selection` ARE replaced wholesale (immutable references; mutation = re-assignment).
- DO use `frozenset` / `tuple` for collection fields so callers cannot mutate in place (Python language guard).
- DO use `field(default_factory=...)` for mutable default values to avoid shared mutable defaults.
- DO NOT include callbacks, signals, or PyQt types.

### 7.3 Actions module shape

```
# ui/actions/cases_actions.py
from typing import Callable
# NOTE: zero PyQt imports.
from ui.contracts.ui_service_gateway import UiServiceGateway
from ui.contracts.identity_context import IdentityContext
from ui.state.cases_state import CasesScreenState
from ui.contracts.presentation import CaseFilter, DeleteResult


class CasesScreenActions:
    """Drives CasesScreenState mutations via Gateway calls.

    Methods MAY run on worker threads (e.g., long Gateway calls); state mutation
    after the call MUST happen on the UI thread. Implementation strategy: actions
    submit work via the Gateway; result delivery is wrapped via the
    main-thread dispatcher injected at construction.

    Actions DO NOT directly invoke UI widget methods; they mutate state and
    optionally fire a state-change notification (`on_state_changed`) the widget
    observes. The widget re-renders from state.
    """

    def __init__(
        self,
        gateway: UiServiceGateway,
        state: CasesScreenState,
        context: IdentityContext,
        on_state_changed: Callable[[], None],
        on_main_thread: Callable[[Callable[[], None]], None],
    ):
        self._gateway = gateway
        self._state = state
        self._context = context
        self._notify = on_state_changed
        self._main = on_main_thread

    def request_refresh(self) -> None:
        # Synchronous mutation marking is_loading + result fetch via Gateway.
        # In standalone mode, Gateway returns synchronously from CaseQueryService.
        # In client mode, Gateway makes HTTP request — caller (widget) decides
        # whether to invoke from worker thread or accept blocking call (for tests).
        self._state.is_loading = True
        self._notify()
        try:
            result = self._gateway.list_cases(filter=self._state.filter, context=self._context)
            self._state.rows = tuple(result.cases)
            self._state.pagination_cursor = result.next_cursor
            self._state.error = None
        except Exception as e:
            self._state.error = self._classify_error(e)
        finally:
            self._state.is_loading = False
            self._notify()

    def apply_filter(self, new_filter: CaseFilter) -> None:
        self._state.filter = new_filter
        self.request_refresh()

    def select_row(self, case_id: int) -> None:
        self._state.selection = self._state.selection | {case_id}
        self._notify()

    def request_delete_selected(self) -> tuple[DeleteResult, ...]:
        # Confirmation dialog rendered by the widget; widget calls this only after Yes.
        results: list[DeleteResult] = []
        for case_id in self._state.selection:
            results.append(self._gateway.soft_delete_case(case_id, self._context))
        # No request_refresh here — cases.soft_deleted event drives refresh
        # via the per §20 event subscription wiring. Local immediate refresh
        # is acceptable too; both are idempotent.
        return tuple(results)

    def _classify_error(self, e: Exception) -> ErrorDisplay:
        # Maps typed ServiceError to UI-friendly ErrorDisplay per §22.1.
        ...
```

Discipline:
- Actions method names use **imperative** form (`request_refresh`, `apply_filter`, `select_row`, `submit_form`). NOT widget event names (no `on_clicked` etc. — those live on the widget).
- One state mutation per public method (small, testable units).
- After mutation: call `self._notify()` so observers re-render.
- Long-running Gateway calls (commit_import, export) accept `cancel` + `progress` from the widget and pass through to Gateway.

### 7.4 Single-owner mutation rule

Per architecture §8.10 forbidden + §27.7 widgets stay visual:
- State is mutated **only** via Actions methods (single-owner).
- Widgets read state but do NOT mutate it directly.
- Background workers (e.g., progress callbacks) submit mutation onto the UI thread via `on_main_thread` callback — they do NOT mutate state from worker threads.
- This single-owner rule is enforced by:
  - Convention (state field setters are not exposed via public API; only Actions methods).
  - Static check (per §26.1 forbidden patterns: any `state.field = X` assignment in widget files fails CI).
  - Test (state mutation outside Actions in any test scenario fails).

### 7.5 Main-thread dispatch wiring

Per architecture §8.6 + §21.7 + Cross-Cutting Primitives §5.5:
- Actions are constructed with `on_main_thread: Callable[[Callable[[], None]], None]` injected.
- The injected callable is the Eventing primitive's main-thread marshaller (NOT a custom UI utility).
- Widgets / windows pass `eventing_primitive.main_thread_marshaller.invoke_later` (or equivalent named entry point) at construction.
- Long-running actions invoke worker work directly; the result-delivery callback wraps via `self._main(lambda: <state mutation + notify>)`.

### 7.6 Observer wiring

State change notification is a single callable:
- `on_state_changed: Callable[[], None]` injected at Actions construction.
- Default implementation: widget binds to its own `_render_from_state()` method.
- For multi-observer scenarios (rare in this app): widget owns the multiplex (NOT actions).

### 7.7 IdentityContext capture

Per architecture §7.6 + §31.4:
- Actions are constructed with `context: IdentityContext`.
- The widget builds `IdentityContext` once when the screen is opened (using `getpass.getuser()`, current scope from MainWindowState, request_id per call) and passes it.
- Actions do NOT rebuild `IdentityContext` per method call (capture once, reuse for the screen's lifetime; per-call `request_id` may rotate per the Communication §11.10 contract).
- For request-id-per-call rotation: Actions clone `context` via `context.with_new_request_id()` before each Gateway call. The clone is local to the call.

### 7.8 Per-screen state map

| Screen | State module | Actions module | Architecture § |
|--------|--------------|----------------|----------------|
| MainWindow shell | `ui/state/shell_state.py` | `ui/actions/shell_actions.py` | §9 |
| Cases | `ui/state/cases_state.py` | `ui/actions/cases_actions.py` | §10 |
| RecordForm | `ui/state/record_form_state.py` | `ui/actions/record_form_actions.py` | §11 |
| Import wizard | `ui/state/import_state.py` | `ui/actions/import_actions.py` | §12 |
| Export | `ui/state/export_state.py` | `ui/actions/export_actions.py` | §13 |
| Settings | `ui/state/settings_state.py` | `ui/actions/settings_actions.py` | §16 |
| History | `ui/state/history_state.py` | `ui/actions/history_actions.py` | §17 |
| Status manager | `ui/state/status_state.py` | `ui/actions/status_actions.py` | §17.3 |
| FirstRun wizard | `ui/state/first_run_state.py` | `ui/actions/first_run_actions.py` | §18 |
| NotificationDisplay | `ui/state/notification_display_state.py` | `ui/actions/notification_display_actions.py` | §14 |

### 7.9 Detailed state shapes

#### 7.9.1 MainWindowState (shell_state.py)
```
@dataclass
class MainWindowState:
    active_scope: str | None = None   # current workspace selection — UI-side state per arch §5.5 corrected
    connection_state: ConnectionStatus = ConnectionStatus.UNKNOWN
    db_health_state: DbHealthState = DbHealthState.OK
    circuit_breaker_state: CircuitBreakerState = CircuitBreakerState.CLOSED
    current_role: Role = Role.UNKNOWN
    banner: BannerMessage | None = None  # for §15.7 §22.10 banners
```

#### 7.9.2 CasesScreenState
Per §7.2 above. Plus: `pagination_cursor: str | None`.

#### 7.9.3 RecordFormState (record_form_state.py)
Per architecture §11.2:
```
@dataclass
class RecordFormState:
    case_id: int | None = None              # None for create
    fields: dict[str, object] = field(default_factory=dict)
    file_specs: tuple[FileSpec, ...] = ()
    general_files: tuple[str, ...] = ()
    original_version: int | None = None     # for OCC
    dirty_fields: frozenset[str] = frozenset()
    is_loading: bool = False
    error: ErrorDisplay | None = None
    occ_conflict: OccConflict | None = None
    duplicates: tuple[CaseDTO, ...] = ()    # per §11 find_duplicates_for_form
    column_meta_snapshot: ColumnMetaSnapshot | None = None  # for dynamic field rendering
```

#### 7.9.4 ImportWizardState (import_state.py)
Per architecture §12:
```
@dataclass
class ImportWizardState:
    step: ImportStep = ImportStep.SELECT_FILE
    selected_path: str | None = None
    staged_path: StagedPath | None = None     # after upload_file
    column_mapping: dict[str, str] = field(default_factory=dict)
    analyze_input: ImportAnalyzeInput | None = None
    report: ImportReport | None = None
    fixable_corrections: dict[str, str] = field(default_factory=dict)
    options: ImportOptions = field(default_factory=ImportOptions)
    is_committing: bool = False
    progress: float = 0.0
    progress_message: str = ''
    cancel_requested: bool = False
    result: ImportResult | None = None
    error: ErrorDisplay | None = None
    backup_path: str | None = None  # surfaced from result for user reference
```

#### 7.9.5 ExportDialogState (export_state.py)
```
@dataclass
class ExportDialogState:
    export_type: ExportType = ExportType.EXCEL
    filter: CaseFilter = field(default_factory=CaseFilter)
    save_path: str | None = None
    is_running: bool = False
    progress: float = 0.0
    cancel_requested: bool = False
    export_id: str | None = None   # client-mode artifact reference from export completion / status
    result: ExportResult | None = None
    error: ErrorDisplay | None = None
```

#### 7.9.6 SettingsScreenState (settings_state.py)
Per architecture §16:
```
@dataclass
class SettingsScreenState:
    view: SettingsView | None = None     # full typed view from Gateway
    pending_updates: dict[str, object] = field(default_factory=dict)
    secret_rotation_in_progress: bool = False
    is_loading: bool = False
    error: ErrorDisplay | None = None
    generation: int = 0  # per Configuration §16 generation counter
```

#### 7.9.7 HistoryScreenState (history_state.py)
Per architecture §17:
```
@dataclass
class HistoryScreenState:
    rows: tuple[HistoryRow, ...] = ()
    filter: HistoryFilter = field(default_factory=HistoryFilter)
    page: int = 0
    page_size: int = 100
    total_count: int | None = None
    is_loading: bool = False
    error: ErrorDisplay | None = None
```

#### 7.9.8 StatusManagerState (status_state.py)
Per architecture §17.3:
```
@dataclass
class StatusManagerState:
    statuses: tuple[StatusOption, ...] = ()
    is_loading: bool = False
    fk_block_error: FkProtectedError | None = None  # for clear "X cases use this status" message
    error: ErrorDisplay | None = None
```

#### 7.9.9 FirstRunWizardState (first_run_state.py)
Per architecture §18:
```
@dataclass
class FirstRunWizardState:
    step: FirstRunStep = FirstRunStep.WELCOME
    selected_role: Role | None = None
    server_url: str | None = None
    invite_uri: str | None = None
    discovered_servers: tuple[ServerInfo, ...] = ()
    pair_result: PairResult | None = None
    cert_fingerprint_short: str | None = None
    cert_fingerprint_full: str | None = None
    cert_user_confirmed: bool = False
    error: ErrorDisplay | None = None
    role_changed: bool = False  # for restart prompt per current §1.10
```

#### 7.9.10 NotificationDisplayState (notification_display_state.py)
For the active notification modal (singleton sentinel preserved per F-001 + NTF-02):
```
@dataclass
class NotificationDisplayState:
    request_id: str | None = None
    cases: tuple[CaseNotificationItem, ...] = ()
    is_visible: bool = False
    last_action: NotificationAction | None = None
    delivery_reported: bool = False  # for §15.7 client-side report
```

### 7.10 Forbidden in state / actions

- ❌ `from PyQt6` in any state or actions module (architecture §8.10 + §29.3).
- ❌ Direct Repository / Database / BL imports in state or actions (architecture §8.10).
- ❌ `event_bus.publish` direct in state or actions (use Gateway-injected EventPublisher if needed; typically Application Services publish, NOT UI).
- ❌ `time.sleep(N)` blocking call in actions (architecture §29.1).
- ❌ Module-level state singletons (per-screen instance state).
- ❌ Hidden mutation from worker threads without main-thread marshalling (architecture §8.10).
- ❌ Two-way data binding frameworks (NOT MVVM — architecture §8.8).
- ❌ Reducer pattern enforcement (NOT MVI — architecture §8.8).

### 7.11 Acceptance for presentation state + actions

- [ ] Per-screen state file committed under `ui/state/<screen>_state.py`.
- [ ] Per-screen actions file committed under `ui/actions/<screen>_actions.py`.
- [ ] Static check: `ui/state/` files have zero `from PyQt6` imports.
- [ ] Static check: `ui/actions/` files have zero `from PyQt6` imports.
- [ ] Static check: `ui/state/` files have zero `from modules.cases_db` (or any repository) imports.
- [ ] Static check: `ui/actions/` files have zero `from modules.cases_db` (or any repository) imports.
- [ ] Static check: `ui/state/` files have zero `from utils.event_bus` imports.
- [ ] Test: `CasesScreenActions.apply_filter` mutates state without touching Qt (runs under `pytest -p no:qt`).
- [ ] Test: `RecordFormActions.save` calls `gateway.update_case` with correct context + input shape.
- [ ] Test: state mutation outside Actions class fails the static check (or runtime guard).
- [ ] Test: long-running action invokes `progress` callback wrapped to UI thread.

---

## 8. Visual Preservation Blueprint

> **Cross-references**: architecture §2 (Visual Preservation Rule — non-negotiable), §22 (theme / styles preserved), §27.11 (manual visual regression checklist), §29.4 (visual change detection).
>
> **MANDATORY STATEMENT**: This blueprint MUST NOT change visuals. Any visual change requires SEPARATE explicit user approval with screenshots before/after. Per architecture §2.5, "Architecture work that incidentally changes visuals = rejected" — this blueprint inherits the same rule for implementation work.

### 8.1 Visual identity inventory

The following visual elements are preserved exactly (architecture §2.2):

| Visual element | Preservation requirement | Source of truth |
|----------------|--------------------------|-----------------|
| Color palette | Glassmorphism Light aesthetic | `ui/theme/tokens.py` (consolidated from `theme.py` + `redesign/styles.py` per §22.2) |
| Theme tokens | Same values byte-equivalent OR semantically equivalent | `ui/theme/tokens.py` |
| Window visual style (rounded corners, drop shadows, glassmorphic backgrounds) | Same | Window QSS in `ui/theme/qss/light.qss` |
| TableCard appearance | Same custom rendering (`paintEvent` + `QRadialGradient`) | `ui/windows/cases_screen/table_card.py` |
| Sidebar drawer slide animation | Same | `ui/windows/cases_screen/sidebar_drawer.py` |
| FilterPopup look | Same cascading appearance | `ui/windows/cases_screen/filter_popup.py` |
| UndoToast | Same visual + position + timing | `ui/windows/undo_toast/undo_toast.py` |
| Dialog style | Same QMessageBox / QDialog appearance | `ui/windows/base/dialog_service.py` |
| Button styles (primary / secondary / destructive) | Same | `ui/components/action_button.py` + theme tokens |
| Spacing / layout direction | Same where practical (no overhaul) | per-screen QSS + `ui/theme/styles.py` |
| Tray icon + tooltip + balloon | Same | `ui/tray/tray.py` |
| Import wizard step flow + button placement + progress | Same | `ui/windows/import_window/*` |
| ImportIssueInspector column-by-column UX | Same | `ui/windows/import_window/inspector/*` |
| RecordForm field grouping + tab order + attachment area | Same | `ui/windows/record_form/*` |
| Notification modal display style | Same | `ui/windows/notification_dialog/notification_dialog.py` |
| Settings dynamic-generation visual + grouping | Same | `ui/windows/settings_window/*` |
| History read-only table + filtering + pagination | Same (pagination preserved or added per §17.7) | `ui/windows/history_window/*` |
| StatusManager color-pill display + delete confirmation | Same | `ui/windows/status_manager/*` |
| FirstRun wizard flow visual identity | Same (refinements per Lifecycle/UI/future allowed) | `ui/windows/first_run/*` |
| User workflow click-paths | Same — no re-ordering of steps | per-screen action bindings |

### 8.2 Per-screen manual visual regression checklist

The implementation team MUST produce screenshots BEFORE the migration starts and AFTER each migration step lands. Visual deviation = blocking issue. Checklist commits live in `layers/01_ui/future/visual_regression_checklist/` (this folder is created by the implementation team; it is NOT part of this blueprint).

Per-screen checks (each requires "before" + "after" screenshot pair):
1. **MainWindow**:
   - Window frame (corners, shadows).
   - Sidebar drawer closed state.
   - Sidebar drawer open state (animation curve preserved).
   - Stat cards row (visual identity, colors, gradient).
   - Background gradient.
   - Toolbar layout.
   - Connection status indicator (Connected / Reconnecting / Disconnected pixel-equivalent).
   - DB health banner (when shown).
2. **CasesScreen / TableWidget / TableCard**:
   - Empty state.
   - Single-row state.
   - Multi-row state.
   - Selection highlight (single + multi).
   - Hover state.
   - Scrolling (no jank).
   - FilterPopup cascading interaction (3 states).
   - Search box debounce visual feel.
3. **RecordForm (create + edit)**:
   - Create form (empty).
   - Edit form (loaded from existing case).
   - Field validation hints (required, format).
   - Dirty indicator.
   - Save button enable/disable transitions.
   - File attachment area (empty + with files).
   - OCC conflict modal (visible "Edited externally" message).
4. **ImportWindow (wizard)**:
   - File select step.
   - Column mapping step.
   - Analyze result display.
   - ImportIssueInspector (single issue + multi issue).
   - Date confirmation prompt (F-039).
   - Pre-import backup status display.
   - Commit progress.
   - Cancel mid-import.
   - Final result display.
5. **ExportDialog**:
   - Export type selector.
   - Save location dialog.
   - Progress bar.
   - Completion display.
6. **NotificationDialog**:
   - Modal appearance.
   - Multi-case list.
   - Action buttons (acknowledge / dismiss / view details).
7. **Tray**:
   - Normal icon state.
   - Warning icon state (db_health_degraded).
   - Critical icon state (circuit_breaker_opened).
   - Disconnected icon state (`EventNames.COMMUNICATION_CONNECTION_LOST` — canonical name; replaces legacy `RPC_DISABLED` per Cross-Cutting Blueprint §7.4 line 817).
   - Tray menu items.
   - Balloon notifications.
8. **UndoToast**:
   - Single delete toast.
   - Multi-delete coalesced toast (per §15.9 improvement).
   - Auto-dismiss timing (10s).
   - Position consistent with current.
9. **Settings**:
   - Local settings section.
   - Shared settings section.
   - Secret input (masked + rotate button).
   - Validation errors inline.
   - Save behavior.
10. **History**:
    - Single-page state.
    - Pagination controls.
    - Filter state.
    - Empty state.
11. **StatusManager**:
    - Status list.
    - Add status form.
    - FK-blocked delete dialog with clear message.
12. **FirstRunDialog**:
    - Welcome step.
    - Role selection.
    - Server URL input.
    - LAN discovery list.
    - Pairing token paste.
    - Cert fingerprint verification.
    - Role change → restart prompt (when applicable).
13. **DetailWindow** (non-modal):
    - Content rendering preserved.
    - Non-modal behavior preserved.
14. **DialogService** (used everywhere):
    - QMessageBox style preserved.
    - Liveness guards preserved (sip.isdeleted absorption).

### 8.3 Theme token consolidation discipline

Per architecture §22.2:
- `theme.py` (current location at module root) and `redesign/styles.py` are consolidated into `ui/theme/tokens.py`.
- Every value MUST be byte-equivalent OR semantically equivalent (same color / same px / same ms).
- A diff tool (committed in CI) compares `tokens.py` values against `theme.py` + `redesign/styles.py` baselines:
  - Identical → pass.
  - Semantically equivalent (e.g., `#FFFFFF` → `rgb(255, 255, 255)`) → pass with reviewer note.
  - Different value → CI failure unless approved as a visual change with screenshots.
- After consolidation, `theme.py` and `redesign/styles.py` may be deleted (per §28 migration sequencing).

### 8.4 QSS discipline

Per architecture §22.3 + §29.1 forbidden:
- All QSS templates in `ui/theme/styles.py` (Python templates) and `ui/theme/qss/` (`.qss` files).
- Inline `setStyleSheet(...)` allowed ONLY inside the theme/styles modules — every other call site fails CI.
- New `setStyleSheet(...)` outside theme modules requires explicit approval + screenshots.

### 8.5 Hardcoded color discipline

Per architecture §29.1:
- No hardcoded color values (hex `#XXXXXX`, `rgb(...)`, `rgba(...)`, named CSS colors) outside `ui/theme/tokens.py`.
- CI grep enforces.
- Component files reference token names: `tokens.PRIMARY_COLOR` (not literal hex).

### 8.6 Animation curve / duration discipline

Per architecture §22.1:
- Animation curves and durations preserved from current.
- Constants live in `ui/theme/tokens.py` (e.g., `SIDEBAR_SLIDE_DURATION_MS = 250`).
- Components reference the constants (no literal magic numbers).
- Any change requires explicit approval + screenshots.

### 8.7 Workflow click-path discipline

Per architecture §2.2 last row:
- User click sequence is preserved (no step reordering).
- Architectural reorganization (split monoliths into shell + state + actions) does NOT change which buttons appear in what order or what they trigger.
- The migration matrix (§24) explicitly notes click-path preservation per component.

### 8.8 Visual change request gate

If during implementation a developer needs to change a visual element (e.g., add a loading spinner per architecture §10.8 improvement opportunity), they MUST:
1. **Stop**.
2. Document the proposed change with screenshots before/after.
3. Open a separate request titled "Visual change: <element>" pointing to architecture §2.5 + this §8.8.
4. Obtain explicit user approval.
5. Land the visual change as its own commit, separated from architectural work.

Per architecture §2.5: "Architecture work that incidentally changes visuals = rejected." This blueprint extends the same gate to implementation.

### 8.9 Visual change carve-outs explicitly allowed by architecture

The following are NOT visual changes (allowed without separate approval):
- Per architecture §2.3: internal class structure splits.
- Per architecture §2.3: introducing typed presentation-state objects (no rendering change).
- Per architecture §2.3: introducing service facades / Gateway (no rendering change).
- Per architecture §2.3: moving `tray.py` from `modules/` to `ui/` (file move; visual identity preserved).
- Per architecture §2.3: consolidating `theme.py` + `redesign/styles.py` (token values preserved).
- Per architecture §2.3: replacing `_RemoteModule` with ApiClient + Gateway (no rendering change).
- Per architecture §2.3: thread-safe presentation-state binding patterns (no rendering change).
- Per architecture §2.3: typed Eventing primitive contracts (no rendering change).

The following ARE visual changes (require separate approval per §8.8):
- Adding loading indicators to FilterPopup (architecture §10.8 mentions improvement opportunity — gated).
- Improving UndoToast queue/dedup (architecture §15.9 mentions improvement — gated).
- Adding pagination to HistoryWindow (architecture §17.1 mentions improvement — gated).
- Refining FirstRunDialog (architecture §18.13 mentions refinements — gated).
- Adding spinner to long-running actions.
- Any color / shape / animation / wording change.

### 8.10 Acceptance for visual preservation

- [ ] Manual visual regression checklist (§8.2) committed before any migration step.
- [ ] Per-screen "before" screenshots committed.
- [ ] After each migration step: corresponding "after" screenshot committed; reviewer compares and approves.
- [ ] CI: `tokens.py` diff against `theme.py` + `redesign/styles.py` baselines passes (byte-equivalent or semantically equivalent only).
- [ ] CI: zero `setStyleSheet(...)` outside `ui/theme/`.
- [ ] CI: zero hardcoded color values outside `ui/theme/tokens.py`.
- [ ] CI: zero new `theme_*` or `style_*` files committed without approval marker.
- [ ] User confirmation: "did anything look or feel different?" → no.

---

## 9. BaseWindow / DialogService / Cleanup Blueprint

> **Cross-references**: architecture §3.1 (strengths to preserve — BaseWindow contract, dialog_service, theme), §4.4 (window lifecycle), §20.10 (unsubscribe on close), §21.5 (bounded drain), §27.7 (widgets stay visual). current §2.1 (BaseWindow) + current 03 (dialog_service). Cross-Cutting Primitives §5 (Eventing), §5.5 (main-thread marshaller), §5.17 (destroyed-widget guard).

### 9.1 BaseWindow contract preservation

Per architecture §4.4 + current §2.1:
- Auto subscribe / unsubscribe on event subscriptions.
- Counter-based pause (NOT boolean) to preserve correctness across re-entry.
- Deterministic cleanup order on close.
- `WA_DeleteOnClose=True` set at construction.
- Try / finally cleanup ensures release even on exception.

### 9.2 BaseWindow shape

```
# ui/windows/base/base_window.py
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMainWindow
# Plus injected dependencies (ABI primitives).

class BaseWindow(QMainWindow):
    """
    Mandatory base for every long-lived window in the app.

    Preserved from current §2.1:
      - WA_DeleteOnClose so C++ object is freed deterministically on close.
      - Subscription tracker auto-unsubscribes on close (counter-based pause).
      - Destroyed-widget liveness guards (sip.isdeleted absorbed at Eventing adapter level).
      - Worker drain mixin: bounded wait_for_owned_workers before C++ destruction.
      - Try / finally cleanup order even on exception.

    Notification dialog uses QDialog (NOT BaseWindow) per §14.3 tripwire — this base is
    for top-level windows / screens.
    """

    def __init__(self, gateway, event_subscriber_factory, dialog_service):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._subscriptions: list[EventSubscription] = []
        self._owned_workers: list[QThread] = []
        self._gateway = gateway
        self._dialog = dialog_service
        self._subscribe_factory = event_subscriber_factory
        self._is_closing = False
        self._pause_counter = 0

    def subscribe(self, descriptors, owner=None):
        sub = self._subscribe_factory.subscribe(descriptors=descriptors, owner=owner or self)
        self._subscriptions.append(sub)
        return sub

    def pause_subscriptions(self):
        self._pause_counter += 1
        # Pass through to subscription tracker (counter-based; multiple pauses safe)
        ...

    def resume_subscriptions(self):
        if self._pause_counter > 0:
            self._pause_counter -= 1
        ...

    def add_owned_worker(self, worker: QThread):
        self._owned_workers.append(worker)

    def closeEvent(self, event):
        if self._is_closing:
            return
        self._is_closing = True
        try:
            # 1. Drain owned workers (bounded; per §21.5).
            self._drain_workers(timeout_ms=10_000)
        finally:
            # 2. Release subscriptions (auto-cleanup).
            try:
                for sub in self._subscriptions:
                    sub.release()
            finally:
                # 3. Allow super().closeEvent (which destroys C++ object given WA_DeleteOnClose).
                super().closeEvent(event)

    def _drain_workers(self, timeout_ms: int):
        # Implementation: Qt's QThread.quit() + QThread.wait(timeout).
        # Bounded: log WARN if any worker exceeds; never QThread.terminate (per §21.6).
        ...
```

### 9.3 DialogService preservation

Per architecture §3.1 + current 03:
- Thread-safe modal display.
- Liveness guards (`sip.isdeleted` + RuntimeError absorption).
- Main-thread routing (always invoke from UI thread; submit if called from worker).

```
# ui/windows/base/dialog_service.py
class DialogService:
    """Thread-safe modal helper preserved from current 03."""

    def __init__(self, main_thread_invoker: Callable[[Callable[[], None]], None]):
        self._invoke_main = main_thread_invoker

    def confirm_destructive(self, parent, title, message, default=DefaultButton.NO) -> bool:
        # Per §15.2 destructive default = No.
        # Per Snake.md 5.5: Yes / No explicit; Enter / Space safe.
        ...

    def info(self, parent, title, message) -> None: ...
    def warning(self, parent, title, message) -> None: ...
    def error(self, parent, title, message, correlation_id: str | None = None) -> None: ...

    def _show_safely(self, dialog_factory: Callable[[], QDialog]) -> object:
        # If called from worker thread: invoke on main thread.
        # If parent is destroyed (sip.isdeleted): absorb + log DEBUG; do NOT raise.
        ...
```

### 9.4 Subscription tracker

Per architecture §20.10 + current 21:
- WeakRef cleanup preserved (current 21 + F-11 identity-based).
- Lambda rejection preserved (Cross-Cutting §5.3).
- Local-function WARN preserved (F-004).
- Bound-method-of-local-class WARN preserved (EVT-02).
- Counter-based pause (NOT boolean) preserved.

```
# ui/windows/base/subscription_tracker.py
class SubscriptionTracker:
    """
    Tracks active subscriptions per BaseWindow instance.

    Preserved invariants:
      - WeakRef-based ownership (current 21 + F-11).
      - Lambda subscribers rejected (Cross-Cutting §5.3).
      - Local-function subscribers warned (F-004).
      - Bound-method-of-local-class subscribers warned (EVT-02).
      - Counter-based pause (NOT boolean) preserves correctness across re-entry.
    """
    ...
```

### 9.5 Window close mixin

Per architecture §21.5 + current §2.4:
```
# ui/windows/base/window_close_mixin.py
class BoundedWorkerDrainMixin:
    """
    Provides wait_for_owned_workers with bounded timeout.

    Per current §2.4 + Cross-Cutting §22.4:
      - 10s default drain timeout.
      - Per-window override possible.
      - After timeout: log WARN; daemon thread fallback.
      - NEVER QThread.terminate (Snake.md 5.7 + architecture §21.6).
    """
    ...
```

### 9.6 Destroyed widget safety

Per architecture §20.9 + Cross-Cutting Primitives §5.17:
- Eventing primitive's main-thread adapter performs `_safe_dispatch` destroyed-widget guard.
- Subscriber callbacks may be invoked when widget already destroyed — guard catches `RuntimeError` from C++ object access, silent skip + DEBUG log.
- UI subscribers do NOT need to explicitly check `sip.isdeleted` (adapter handles).
- This allows BaseWindow.closeEvent to release subscriptions in any order without race.

### 9.7 Forbidden in BaseWindow / DialogService

- ❌ Removing `WA_DeleteOnClose=True` (current §2.1 invariant).
- ❌ Boolean pause flag instead of counter (current §2.1 + F-11 / EVT-02 fixes).
- ❌ `QThread.terminate()` in cleanup (architecture §21.6).
- ❌ Destructive confirmation default = Yes (Snake.md 5.5; architecture §15.2).
- ❌ Inline `try: ... except RuntimeError: pass` overuse — guards live at Eventing adapter level (architecture §3.2 weakness; §20.9 corrected).
- ❌ DialogService showing modal from worker thread without main-thread invoke (current 03 invariant).
- ❌ Subscription tracker swapping to strong refs (loses WeakRef cleanup).

### 9.8 Acceptance for BaseWindow / DialogService / Cleanup

- [ ] BaseWindow committed at `ui/windows/base/base_window.py`.
- [ ] DialogService committed at `ui/windows/base/dialog_service.py`.
- [ ] SubscriptionTracker committed at `ui/windows/base/subscription_tracker.py`.
- [ ] BoundedWorkerDrainMixin committed at `ui/windows/base/window_close_mixin.py`.
- [ ] Test: window close → all subscriptions released; counter pause test passes.
- [ ] Test: subscribed widget destroyed mid-dispatch → silent skip; no crash (Cross-Cutting §5.17 acceptance).
- [ ] Test: destructive confirm default = No; Enter / Space safe (Snake.md 5.5 acceptance).
- [ ] Test: BaseWindow.closeEvent drains workers within 10s (Snake.md 5.7 acceptance).
- [ ] Test: BaseWindow re-close (idempotent) does not crash.
- [ ] Test: DialogService called from worker thread routes to main thread.

---

## 10. MainWindow Split Blueprint

> **Cross-references**: architecture §9 (main window architecture), §9.3 (split monolith), §9.7 (forbidden), §9.8 (acceptance), §22 (theme preservation). current 11 (main_window).

### 10.1 Current state (what we are migrating from)

`Code/ui/main_window.py` — 2,891 lines, monolithic. Embeds:
- `_BackgroundWidget` — custom-painted background.
- `_StatCard` — inline stat card class.
- Toolbar / sidebar / search / scope-switch / refresh logic.
- Direct `cases_db` / `history_db` / etc. imports (architecture §3.2 weakness #1).
- Direct `database.X(...)` calls (architecture §3.2 weakness).
- Direct `event_bus.publish(...)` calls (architecture §20 forbidden).
- `_RemoteModule` proxy plumbing for client mode (architecture §3.2 weakness #4).

### 10.2 Target state (what we are migrating to)

```
ui/windows/main_window/
  __init__.py
  main_window.py                # ≤ 500 lines (warning), ≤ 800 (failure)
  main_window_layout.py         # Static composition (toolbar / sidebar slots / status area)
  connection_status_indicator.py
  stat_cards/
    __init__.py
    stat_cards_widget.py        # Extracted from _StatCard
    stat_cards_view.py          # Read-only render from CasesScreenState's status fields
  background/
    __init__.py
    background_widget.py        # Extracted from _BackgroundWidget
```

State + actions:
```
ui/state/shell_state.py         # MainWindowState
ui/actions/shell_actions.py     # MainWindowActions
```

### 10.3 MainWindow shell responsibilities (post-split)

Per architecture §9.1:
- **Navigation shell**: window frame, menu bar, sidebar drawer slot, status area.
- **Composition**: hosts `CasesScreen` (table area), `SidebarDrawer`, `StatCardsWidget`, `ConnectionStatusIndicator`.
- **Toolbar / actions**: delegates to `MainWindowActions` which calls Gateway.
- **Status subscriptions**: subscribes (per Cross-Cutting §3.3 + §7.4.1 — uses `EventNames.X` symbolic constants, NEVER raw string literals at call sites) to: `EventNames.COMMUNICATION_CONNECTION_LOST` (canonical lowercase `'communication.connection.lost'` — replaces legacy `'RPC_DISABLED'` per Cross-Cutting Blueprint §7.4 line 817 mapping note); `EventNames.COMMUNICATION_CONNECTION_RESTORED` (replaces legacy `'RPC_ENABLED'` per §7.4 line 818); `EventNames.CIRCUIT_BREAKER_OPENED` / `EventNames.CIRCUIT_BREAKER_CLOSED`; `EventNames.DB_HEALTH_DEGRADED`.
- **Selected row state**: NOT here — lives on `CasesScreenState`.
- **Refresh behavior**: triggered by events OR user action; delegated to `CasesScreenActions`.

### 10.4 What MainWindow does NOT do (post-split)

Per architecture §9.2:
- ❌ Database queries (delegates to Gateway).
- ❌ BL decisions (delegates via Gateway).
- ❌ Service orchestration beyond Gateway calls.
- ❌ Schema mutation.
- ❌ Engine lifecycle.
- ❌ Direct Repository imports.
- ❌ Direct `event_bus.publish(...)` calls.
- ❌ Inline `_StatCard` / `_BackgroundWidget` definitions.

### 10.5 Construction wiring

```
# In Lifecycle composition root (NOT in this blueprint — Lifecycle owns boot order):
gateway = ClientGateway(...) or StandaloneGateway(...)
event_subscriber = local_eventing_primitive.subscriber_factory(...)
dialog_service = DialogService(main_thread_invoker=eventing_primitive.invoke_later)
identity_context = IdentityContext(actor=getpass.getuser(), actor_kind=ActorKind.USER, source=IdentitySource.local_ui, ...)  # canonical fields per Configuration §6.4.1 (Batch 7); legacy `user=` / `ContextSource.UI` REMOVED (Batch 10 / NEW-001)

main_window_state = MainWindowState()
main_window_actions = MainWindowActions(
    gateway=gateway,
    state=main_window_state,
    context=identity_context,
    on_state_changed=lambda: main_window.render_from_state(),
    on_main_thread=eventing_primitive.invoke_later,
)
main_window = MainWindow(
    state=main_window_state,
    actions=main_window_actions,
    gateway=gateway,
    event_subscriber_factory=event_subscriber,
    dialog_service=dialog_service,
    cases_screen=CasesScreen(gateway=gateway, ...),
    sidebar_drawer=SidebarDrawer(...),
    stat_cards_widget=StatCardsWidget(...),
    connection_status_indicator=ConnectionStatusIndicator(state=main_window_state),
    background_widget=BackgroundWidget(),
)
main_window.show()
```

### 10.6 Event subscriptions

MainWindow subscribes (via injected `event_subscriber_factory`):
- `cases.added` / `cases.updated` / `cases.restored` / `cases.soft_deleted` → CasesScreen handles refresh; MainWindow updates stat counts indirectly via state.
- `EventNames.COMMUNICATION_CONNECTION_LOST` / `EventNames.COMMUNICATION_CONNECTION_RESTORED` (canonical names per Cross-Cutting §7.4 mapping notes — replace legacy `'RPC_DISABLED'` / `'RPC_ENABLED'`) → updates `MainWindowState.connection_state` → re-render connection indicator + enable/disable mutation buttons (per architecture §19.18).
- `EventNames.CIRCUIT_BREAKER_OPENED` / `EventNames.CIRCUIT_BREAKER_CLOSED` → updates `MainWindowState.circuit_breaker_state` → tray icon updates via tray subscription, banner updates here.
- `EventNames.DB_HEALTH_DEGRADED` → updates `MainWindowState.db_health_state` → banner update.
- `settings.changed` → triggers settings refresh on settings window if open (delegated to settings actions).
- `cycle.completed` → updates stat indicators (cycle status pill).

All subscriptions auto-unsubscribe on `MainWindow.closeEvent` per BaseWindow contract.

### 10.7 Visual preservation

Per architecture §9.5 + §2:
- Same window shape / corners / shadows.
- Same sidebar drawer animation curve + duration.
- Same stat cards visual identity (color, layout).
- Same background gradient.
- Same toolbar layout.
- Same status indicator position / appearance.
- Search / filter UX preserved (search box position + behavior per §9.6).

### 10.8 Migration step order

1. Create `ui/windows/main_window/` folder + empty target files.
2. Create `ui/state/shell_state.py` + `ui/actions/shell_actions.py` (pure Python; no PyQt).
3. Extract `_StatCard` class → `ui/windows/main_window/stat_cards/stat_cards_widget.py`.
4. Extract `_BackgroundWidget` class → `ui/windows/main_window/background/background_widget.py`.
5. Extract toolbar / sidebar layout composition → `ui/windows/main_window/main_window_layout.py`.
6. Extract connection status indicator → `ui/windows/main_window/connection_status_indicator.py`.
7. Replace direct `cases_db` / `history_db` / etc. calls with `MainWindowActions` → Gateway calls.
8. Replace direct `event_bus.publish` with subscriber wiring (no UI publish in shell).
9. Replace direct `database.X` calls with Gateway.
10. Replace `_RemoteModule` plumbing with Gateway wiring (per §28 migration sequencing).
11. Update `tests/test_ui_frozen.py` allowlist to include the new paths.
12. Visual regression checklist comparison (per §8.2).

Each step is its own commit with passing tests + visual screenshot diff.

### 10.9 Forbidden in MainWindow

Per architecture §9.7:
- ❌ `from modules import cases_db / history_db / ...`.
- ❌ `database.X(...)` direct calls.
- ❌ `event_bus.publish(...)` direct.
- ❌ Inline `_StatCard` / `_BackgroundWidget` definitions.
- ❌ Multi-step workflow orchestration (delegate to actions / Gateway).
- ❌ Reading ContextVars for active scope authority (active scope is UI-side state).

### 10.10 Acceptance for MainWindow split

Per architecture §9.8:
- [ ] `main_window.py` ≤ 500 lines (warning) / ≤ 800 (failure).
- [ ] Visual regression: pixel-equivalent before/after refactor (per §8.2 checklist).
- [ ] Static check: zero Repository / database / event_bus / `_RemoteModule` imports.
- [ ] Test: scope switch action calls Gateway with correct scope.
- [ ] Test: connection status indicator updates on `EventNames.COMMUNICATION_CONNECTION_LOST` / `EventNames.COMMUNICATION_CONNECTION_RESTORED` events (canonical names per Cross-Cutting §7.4 — replace legacy `'RPC_DISABLED'` / `'RPC_ENABLED'`).
- [ ] Test: circuit breaker state updates on `EventNames.CIRCUIT_BREAKER_OPENED` / `EventNames.CIRCUIT_BREAKER_CLOSED` events.
- [ ] Test: db_health banner appears on `EventNames.DB_HEALTH_DEGRADED` event.

---

## 11. Cases / Table / Filter Blueprint

> **Cross-references**: architecture §10 (table / search / filter), §10.14 (cell editing race), §15.6 (CASE_RESTORED ≠ CASE_ADDED), §20.5 (event-to-refresh policy), §27.8 (typed DTOs). current 12 (table_widget) + current 18 (filter_popup).

### 11.1 Current state

- `Code/ui/table_widget.py` — 1,879 lines, monolithic.
- `Code/ui/filter_popup.py` — cascading filter; loading indicator missing (architecture §10.8 improvement).
- Direct `cases_db.get_filtered(...)` calls; bypasses Gateway.
- Inline cell editing without OCC reload prompt on concurrent update (architecture §10.14).

### 11.2 Target state

```
ui/windows/cases_screen/
  __init__.py
  cases_screen.py             # Composes table + sidebar + toolbar
  table_widget.py             # TableCard / paintEvent preserved
  table_card.py               # Custom card render
  filter_popup.py             # Cascading filter
  sidebar_drawer.py           # Drawer slide animation
  inline_edit_overlay.py      # Cell edit + OCC prompt
```

### 11.3 Typed CaseDTO consumed (NOT raw rows)

Per architecture §10.2:
```
@dataclass(frozen=True)
class CaseDTO:
    case_id: int
    scope: str
    columns: dict[str, object]      # dynamic per column_meta_snapshot
    status: DeadlineStatus           # from BL via CaseQueryService
    days_remaining: int | None       # from BL
    version: int                     # for OCC display + edit
```

`CaseDTO` is defined in **Database** future / **Services & Jobs** future (Application Service surface). UI re-exports via `ui/contracts/presentation.py`. UI does NOT redefine.

### 11.4 No repository direct query

Per architecture §10.3:
- TableWidget receives DTOs via `gateway.list_cases(filter, context) → CaseListResult`.
- Sort / filter / search applied at backend (Gateway → Application Service → Repository).
- No `from modules import cases_db` in any of the cases_screen files.

### 11.5 Filter state

Per architecture §10.4:
```
@dataclass(frozen=True)
class CaseFilter:
    scope: str | None = None
    status_filter: tuple[DeadlineStatus, ...] = ()
    search_text: str = ''
    column_filters: tuple[ColumnFilter, ...] = ()
    date_range: DateRange | None = None
```

`CasesScreenState.filter` holds a `CaseFilter` instance. Mutating filter = constructing new `CaseFilter` and assigning (immutable inputs, replace state field).

### 11.6 Search state

Per architecture §10.5:
- `search_text` is part of `CaseFilter`.
- UI debounces (visual concern, NOT business concern): typing waits 300ms before triggering `actions.apply_filter(new_filter)`.
- Debouncer lives in widget (visual feel); the action invocation is undebounced.

### 11.7 Server-side filtering

Per architecture §10.6:
- Filtering is server-side via Gateway → Application Service → Repository.
- Standalone mode: same boundary; CaseQueryService applies filter at Repository.
- Client mode: Gateway → ApiClient → server.
- Exception (architecture §10.6 last paragraph): small in-memory filtering for already-loaded UI state (e.g., quick selection toggle) — NOT a domain filter.

### 11.8 Cascading FilterPopup

Per architecture §10.8:
- Distinct values per column fetched via dedicated Gateway method (TBD per architecture; currently `gateway.list_cases` with selector — to be specified by Application Service / API).
- Cascading: selecting status filter updates available date ranges (server-side query OR pre-computed).
- Loading indicator improvement (architecture §10.8) is a **visual change** → gated per §8.8.

### 11.9 FTS / trigram search

Per architecture §10.9:
- `gateway.search_cases(query, context) → SearchResult`.
- UI displays results in same TableCard format.

### 11.10 Empty / error / loading states

Per architecture §10.10:
- `state.is_loading: bool` → loading spinner widget visible.
- `state.error: ErrorDisplay | None` → error banner (per §22 mapping).
- Empty `state.rows = ()` → "No cases found" empty state widget.

### 11.11 Event-driven refresh

Per architecture §10.11 + §20.5:
- Subscribe to `cases.added` / `cases.updated` / `cases.restored` / `cases.soft_deleted` via `gateway.subscribe_events(descriptors=(...,), owner=cases_screen)`.
- On event: `actions.request_refresh()`.
- Debounce: coalesce multiple events within 500ms (architecture §10.11 + §20.6 — implementation owns the timer).

### 11.12 CASE_RESTORED ≠ CASE_ADDED handling

Per architecture §15.6 + current §2.9 + error.md #27:
- `cases.added` event → state.rows is updated by re-fetching OR by inserting the new row.
- `cases.restored` event → state.rows updated by re-fetching (server is authoritative); UI does NOT treat as new insert.
- Both events trigger `actions.request_refresh()`; the refresh fetches authoritative state from Gateway. This avoids duplicate-row UI bugs.

### 11.13 Cell editing race solution

Per architecture §10.14 + current §4.2:
- `inline_edit_overlay.py`:
  - During edit mode for row R: subscribe to `cases.updated` filtered by case_id == R; if event arrives:
    - Show non-modal banner: "Row updated externally; reload?" with options [Reload | Discard external | Cancel].
    - Reload: `actions.reload_row(case_id=R)` re-fetches DTO; if user has unsaved edits, prompt to save first.
    - Discard external: keep editing; on save, OCC will fail — handled per RecordForm OCC.
- During edit mode: pause refresh for that row only (per architecture §10.14).
- On save: refresh after.

### 11.14 No hidden DB calls

Per architecture §10.12:
- Static check: zero Repository imports in `ui/windows/cases_screen/*`.
- Static check: zero `database.X` calls.

### 11.15 Visual preservation

Per architecture §10.13 + §2:
- TableCard pixel-equivalent (paintEvent + QRadialGradient preserved).
- Row content layout preserved.
- Column header style preserved.
- Selection highlight preserved.
- Empty state visual preserved.

### 11.16 Pagination handling

Per architecture §10.4 (pagination_cursor):
- `gateway.list_cases(filter=CaseFilter(...), context=...)` returns `CaseListResult(cases=..., next_cursor=...)`.
- `state.pagination_cursor` holds the next cursor.
- Lazy load on scroll: when scroll near bottom, `actions.load_next_page()` invokes `gateway.list_cases(filter=..., cursor=state.pagination_cursor, context=...)`.

### 11.17 Forbidden in Cases / Table / Filter

- ❌ `from modules import cases_db / column_meta_db / mapping_db` (use Gateway).
- ❌ Direct `event_bus.publish(...)` calls.
- ❌ Inline cell save calling `cases_db.update` directly (use Gateway).
- ❌ Re-implementing BL `classify` / `parse_date` for status display (CaseQueryService enriches; UI displays).
- ❌ Hardcoding column names (use `column_meta_snapshot` from CaseDTO).

### 11.18 Acceptance for Cases / Table / Filter

Per architecture §10.15:
- [ ] Visual regression: TableCard pixel-equivalent before/after (per §8.2).
- [ ] Static check: zero Repository imports in `ui/windows/cases_screen/*`.
- [ ] Static check: zero `event_bus.publish` direct.
- [ ] Test: `actions.apply_filter` → `gateway.list_cases` called with new filter.
- [ ] Test: `cases.added` event → `actions.request_refresh()` called.
- [ ] Test: cell edit + concurrent `cases.updated` event → user prompted to reload (no silent loss).
- [ ] Test: `cases.restored` event → row re-displayed (NOT duplicate insert; re-fetch authoritative state).
- [ ] Test: pagination via cursor returns next page.
- [ ] Test: 1000 `cases.added` events → debounced into single refresh (per §20.6 acceptance).

---

## 12. RecordForm / OCC Blueprint

> **Cross-references**: architecture §11 (record form / case editing), §11.5 (OCC conflict presentation), §11.13 (form NOT rebuilt on COLUMNS_CHANGED — to address), §15.6 (CASE_RESTORED ≠ CASE_ADDED). current 13 (record_form). BL future (validate_case_row, parse_date, compute_dedup_key — UI NEVER calls). Services & Jobs §6.3 (CaseApplicationService). current §1.3 (OCC visible conflict).

### 12.1 Current state

`Code/ui/record_form.py` — 1,176 lines, monolithic. Direct `cases_db` / `case_service` / `column_meta_db` / `file_manager` / `history_db` imports (architecture §11.12 forbidden). Validation logic duplicated in UI (architecture §3.2 weakness).

### 12.2 Target state

```
ui/windows/record_form/
  __init__.py
  record_form.py             # Form shell ≤ 500 lines
  field_widgets.py           # Typed field rendering per column_meta type
  attachment_panel.py        # File attach UI
  occ_conflict_dialog.py     # OCC visible conflict dialog
```

State + actions:
```
ui/state/record_form_state.py
ui/actions/record_form_actions.py
```

### 12.3 RecordFormState (recap from §7.9.3)

Per architecture §11.2:
- `case_id: int | None` — None for create.
- `fields: dict[str, object]` — column_name → value.
- `file_specs: tuple[FileSpec, ...]` — staged files.
- `general_files: tuple[str, ...]` — general attachments.
- `original_version: int | None` — for OCC version sentinel.
- `dirty_fields: frozenset[str]` — per-field tracking.
- `is_loading: bool`.
- `error: ErrorDisplay | None`.
- `occ_conflict: OccConflict | None` — for §11.5 visible display.
- `duplicates: tuple[CaseDTO, ...]` — for find_duplicates_for_form display.
- `column_meta_snapshot: ColumnMetaSnapshot | None` — for dynamic field rendering.

### 12.4 Validation layering (mandatory)

Per architecture §11.3 + §11.4:

| Layer | Validates | Owner | UI role |
|-------|-----------|-------|---------|
| **UI** | Input completeness / format hints (required fields, format pattern) | UI screen | Hint only — visual UX |
| **Domain (BL)** | Date parsing rules, dedup semantics, status validation, CLI-07 auto-clear | `BL.validate_case_row` (called by Application Service) | Final word; UI displays errors |
| **Storage (Database)** | Foreign keys, unique constraints, OCC version | Repository | Final word; UI displays errors |

**UI validation is HINT only** — UI does NOT decide whether the date is valid (BL parses; returns parsed date OR error).

### 12.5 File attachment flow

Per architecture §11.6 + Communication §17:
- File picker (`QFileDialog`) on the widget side.
- Multiple attachment support preserved.
- Upload via `gateway.upload_file(local_path, context) → StagedPath`.
- Returns `StagedPath` reference.
- `RecordFormActions.add_file(local_path)` invokes upload + appends `StagedPath` to `state.file_specs`.
- On save: `gateway.create_case(input=CreateCaseInput(..., files=state.file_specs), context)`.

### 12.6 Save flow

```
class RecordFormActions:
    def save(self) -> None:
        if not self._has_required_fields():
            self._state.error = ErrorDisplay(scope='form', code='REQUIRED_FIELD_MISSING')
            self._notify()
            return
        try:
            if self._state.case_id is None:
                input_dto = CreateCaseInput(
                    fields=self._state.fields,
                    files=self._state.file_specs,
                    general_files=self._state.general_files,
                )
                result = self._gateway.create_case(input_dto, self._context)
                self._state.case_id = result.case_id
                self._state.original_version = result.version
            else:
                input_dto = UpdateCaseInput(
                    case_id=self._state.case_id,
                    fields=self._state.fields,
                    files=self._state.file_specs,
                    general_files=self._state.general_files,
                    expected_version=self._state.original_version,
                )
                result = self._gateway.update_case(input_dto, self._context)
                self._state.original_version = result.version
            self._state.dirty_fields = frozenset()
            self._state.error = None
            # No event publishing here — Application Service publishes post-commit.
        except VersionConflictError as occ:
            self._state.occ_conflict = OccConflict(
                their_version=occ.actual_version,
                our_version=self._state.original_version,
                their_diff=occ.diff,
            )
        except ServiceInputInvalidError as e:
            self._state.error = ErrorDisplay(
                scope='form', code='VALIDATION', field_errors=e.field_errors,
            )
        except Exception as e:
            self._state.error = self._classify_error(e)
        finally:
            self._notify()
```

### 12.7 OCC visible conflict

Per architecture §11.5 + current §1.3:
- On `VersionConflictError`: state.occ_conflict populated.
- Widget renders OCC conflict dialog (`occ_conflict_dialog.py`):
  - Visible "Edited externally" message.
  - "Reload" button → `actions.reload_form()` → re-fetches via `gateway.get_case_detail(case_id, context)`.
  - "Discard my changes" → `actions.cancel_form()` → state cleared.
  - **No silent overwrite**.
- `actions.reload_form()`:
  - Calls `gateway.get_case_detail`.
  - Replaces `state.fields`, `state.original_version`.
  - Clears `state.occ_conflict`.
  - User re-applies edits (or discards).

### 12.8 Dirty state

Per architecture §11.8:
- `state.dirty_fields` tracks per-field changes.
- Used for:
  - Cancel confirmation (if dirty, prompt before close per §11.7).
  - Save button enable/disable.
  - Field-level visual indicator (preserved per current).
- Field setters in widget call `actions.set_field(name, value)` which updates `state.fields[name]` AND adds name to `state.dirty_fields`.

### 12.9 Confirmation dialogs

Per architecture §11.9 + §15.2:
- Destructive default = No.
- Yes / No explicit.
- Enter / Space safe (default action is safe).
- Use `DialogService.confirm_destructive(...)`.

### 12.10 Error display

Per architecture §11.10:
- Field-level errors: inline next to field (read from `state.error.field_errors`).
- Form-level errors: error banner at top of form.
- Service errors: per architecture §19.1 mapping (this blueprint §22).

### 12.11 Schema change during form open

Per architecture §11.13 + current §4.4:
- `record_form` subscribes to `column_meta.changed` / `settings.changed` events.
- On event: prompt user "Schema changed. Save your work and reopen form? [Save & Reopen | Continue with stale form]".
- Preserves user work; surfaces schema drift.

### 12.12 Find duplicates for form

Per architecture §7.1 (find_duplicates_for_form):
- As user types essential fields (trademark_name + app_no + country), debounce → call `gateway.find_duplicates_for_form(key=DedupKey(...), context) → tuple[CaseDTO, ...]`.
- Display duplicates in side panel.
- BL.compute_dedup_key owns the key composition (UI does NOT compute).

### 12.13 Per-changed-field audit

Per architecture §11.14 + current §1.4:
- 3 fields changed → 3 audit rows.
- Owned by Application Service via Database (architecture §11.14 acceptance).
- UI does NOT write audit rows directly (architecture §11.12 forbidden).

### 12.14 Visual preservation

Per architecture §11.11 + §2:
- Same form layout + field grouping + tab order + attachment area.
- OCC dialog visual preserved.
- Field error inline display preserved.

### 12.15 Forbidden in record form

Per architecture §11.12:
- ❌ `from modules import cases_db` (use Gateway).
- ❌ `from modules import file_manager` (use Gateway upload).
- ❌ `from modules import case_service` direct (use Gateway).
- ❌ `from modules import column_meta_db` (use Gateway / receive ColumnMetaSnapshot).
- ❌ `business_logic.X` direct calls (BL composed by Application Service).
- ❌ `history_db.log` direct (Application Service writes audit).
- ❌ `event_bus.publish` direct (Application Service publishes via post-commit hook).
- ❌ Silent overwrite on OCC conflict.

### 12.16 Acceptance for record form

Per architecture §11.14:
- [ ] Visual regression: form pixel-equivalent before/after refactor (per §8.2).
- [ ] Static check: zero Repository / BL / database direct imports.
- [ ] Test: OCC conflict on save → visible message + reload option (no silent overwrite).
- [ ] Test: dirty cancel → confirmation prompt.
- [ ] Test: file attach → Gateway upload called; StagedPath in FileSpec.
- [ ] Test: COLUMNS_CHANGED event → user prompted (no silent stale form).
- [ ] Test: per-changed-field audit (3 fields → 3 audit rows verified at Database via Application Service integration test).
- [ ] Test: find_duplicates_for_form populates side panel as user types.

---

## 13. Import Workflow Blueprint

> **Cross-references**: architecture §12 (import workflow), §12.7 (F-039 date confirmation), §12.9 (pre-import backup), §12.11 (cancellation = ROLLBACK), §12.14 (event refresh), §12.17 (preserved markers F-038/F-039/CR-01/F-017). current 14 (import_window) + current 15 (import_issue_inspector). Services & Jobs future §11 (ImportApplicationService) + §22 (CancelToken / ProgressCallback). BL future (validate_case_row, compute_dedup_key, parse_date — UI NEVER calls). Communication future §17 (file upload).

### 13.1 Current state

- `Code/ui/import_window.py` — 2,537 lines, monolithic.
- `Code/ui/import_issue_inspector.py` — 1,403 lines, monolithic.
- Direct `import_validator` / `excel_importer` / `import_writer` / `column_meta_db` imports.
- F-039 / F-017 / CR-01 / F-038 invariants preserved at current/ but coupled to UI implementation.

### 13.2 Target state

```
ui/windows/import_window/
  __init__.py
  import_window.py            # Wizard shell ≤ 500 lines
  analyze_step.py
  mapping_step.py
  inspector/
    __init__.py
    import_issue_inspector.py
    correction_panel.py
  progress_step.py
```

State + actions:
```
ui/state/import_state.py
ui/actions/import_actions.py
```

### 13.3 ImportWizardState (recap from §7.9.4)

Per architecture §12:
- `step: ImportStep` — wizard step enum.
- `selected_path`, `staged_path`.
- `column_mapping: dict[str, str]`.
- `analyze_input: ImportAnalyzeInput | None`.
- `report: ImportReport | None` — typed return from `gateway.analyze_import`.
- `fixable_corrections: dict[str, str]`.
- `options: ImportOptions`.
- `is_committing`, `progress`, `progress_message`, `cancel_requested`.
- `result: ImportResult | None`.
- `error: ErrorDisplay | None`.
- `backup_path: str | None` — surfaced from result for user reference.

### 13.4 Wizard step flow

Per architecture §12.1 visual preservation:
- Step 1: Select file (`QFileDialog`).
- Step 2: Upload / staging (`gateway.upload_file`).
- Step 3: Column mapping UI.
- Step 4: Analyze (`gateway.analyze_import`).
- Step 5: Inspector (if `report.fixable_items` non-empty).
- Step 6: Confirm options (atomic mode, CLI-07 auto-clear, etc.).
- Step 7: Commit (`gateway.commit_import` with cancel + progress).
- Step 8: Result display (success / failure / cancelled).

### 13.5 Upload / staging flow

Per architecture §12.3 + Communication §17:
- `actions.upload_file()`:
  - Calls `gateway.upload_file(local_path, context) → StagedPath`.
  - In client mode: file uploaded over HTTP multipart to server staging area.
  - In standalone mode: same Gateway call returns local path (Application Service may skip staging or hand back the local path directly).
  - Updates `state.staged_path`.

### 13.6 Column mapping UI

Per architecture §12.4:
- Detected columns from parsed file (server-side parse via `gateway.analyze_import`).
- Map to canonical roles (essential roles: trademark_name, app_no, country, deadline).
- Display column_meta snapshot (server-provided via `ColumnMetaSnapshot` in `ImportAnalyzeInput`).
- UI does NOT mutate column_meta (architecture §12.15 forbidden).

### 13.7 Analyze flow

Per architecture §12.5 + Services & Jobs §11.4:
```
class ImportWizardActions:
    def analyze(self) -> None:
        analyze_input = ImportAnalyzeInput(
            staged_path=self._state.staged_path,
            column_mapping=self._state.column_mapping,
            options=self._state.options,
        )
        try:
            self._state.is_loading = True
            self._notify()
            report = self._gateway.analyze_import(analyze_input, self._context)
            self._state.report = report
            self._state.analyze_input = analyze_input
            self._state.error = None
        except BackupRequiredError as e:
            # Per Services & Jobs §11.9: backup must be available before analyze.
            self._state.error = ErrorDisplay(
                scope='import', code='BACKUP_REQUIRED',
                message='Backup unavailable; check disk space',
            )
        except StaleSnapshotError as e:
            # Per architecture §12.16: schema changed during analysis.
            self._state.error = ErrorDisplay(
                scope='import', code='STALE_SNAPSHOT',
                message='Schema changed during analysis; please re-analyze',
            )
        except Exception as e:
            self._state.error = self._classify_error(e)
        finally:
            self._state.is_loading = False
            self._notify()
```

### 13.8 ImportIssueInspector

Per architecture §12.6 + current 15:
- Column-by-column issue presentation.
- Multi-correction flow (architecture §24.1 row "ImportIssueInspector": multi-correction undo missing — improvement gated per §8.8).
- "Apply correction" button per row → updates `state.fixable_corrections[row_id] = corrected_value`.
- "Skip" / "Edit" actions.
- "Confirm dates" (F-039) → adds `confirmed_dates=True` to `state.options` → re-analyze.

### 13.9 F-039 date confirmation

Per architecture §12.7 + current §2.12:
- BL.validate_case_row detects suspicious date (median_year < 1970).
- ValidationResult includes `fixable_items` with `code='SUSPICIOUS_DATE'`.
- ImportIssueInspector displays for user confirmation.
- User clicks "Confirm dates" → re-analyze with confirmation flag.

### 13.10 Pre-import backup

Per architecture §12.9 + Services & Jobs §11.9:
- Pre-import backup is **mandatory** at Application Service / Database level.
- If backup fails: `BackupRequiredError` → UI displays "Backup unavailable; check disk space" + abort (per §13.7 above).
- UI shows backup status (e.g., "Pre-import backup created at ...path...") in result display from `ImportResult.backup_path` (architecture §12.13).

### 13.11 Commit flow with cancel + progress

Per architecture §12.10 + §12.11 + Services & Jobs §11.10 + §22:
```
class ImportWizardActions:
    def commit(self) -> None:
        cancel_token = CancelToken()
        self._cancel_token = cancel_token

        def on_progress(units_done: int, total: int, message: str):
            # Wrapped to UI thread by progress_marshaller (§4.6).
            self._state.progress = units_done / total if total else 0.0
            self._state.progress_message = message
            self._notify()

        try:
            self._state.is_committing = True
            self._state.progress = 0.0
            self._state.cancel_requested = False
            self._notify()
            result = self._gateway.commit_import(
                report=self._state.report,
                options=self._state.options,
                context=self._context,
                cancel=cancel_token,
                progress=on_progress,
            )
            self._state.result = result
            self._state.backup_path = result.backup_path
            self._state.error = None
        except CancellationError:
            # Per §12.11: Cancel = ROLLBACK; ImportResult is (0,0,0,0).
            self._state.result = ImportResult.cancelled()
        except ImportFailedError as e:
            self._state.error = ErrorDisplay(
                scope='import', code='IMPORT_FAILED',
                message=str(e), correlation_id=e.correlation_id,
            )
            self._state.backup_path = e.backup_path  # surface for user reference
        except Exception as e:
            self._state.error = self._classify_error(e)
        finally:
            self._state.is_committing = False
            self._notify()

    def request_cancel(self) -> None:
        self._state.cancel_requested = True
        if self._cancel_token is not None:
            self._cancel_token.request()
        self._notify()
```

### 13.12 Event refresh after import

Per architecture §12.14 + Services & Jobs §11.15:
- `import.completed` event published by Application Service (per Services & Jobs §11.15 — solves caller-publishes KNOWN LIMITATION).
- UI subscribes via Gateway events.
- Triggers main_window table refresh (CasesScreen subscribes; ImportWizard subscribes to close itself).

### 13.13 UI does NOT own import logic (mandatory)

Per architecture §12.15:
- ❌ UI does NOT validate import rows (BL.validate_case_row owns).
- ❌ UI does NOT compute duplicate keys (BL.compute_dedup_key owns).
- ❌ UI does NOT decide atomic transaction boundaries (Database transaction contract owns).
- ❌ UI does NOT execute pre-import backup (Database contract owns; Application Service requests).
- ❌ UI does NOT mutate column_meta (REMOVED — Application Service / Configuration governs).

### 13.14 What UI displays / blocks / continues

Per architecture §12.16:

| Service result | UI display | Behavior |
|----------------|------------|----------|
| `fixable_items` present | Inspector | Block; show inspector |
| `errors` (blocking) | Error banner | Block; show error |
| `warnings` (informational) | Warning banner | Allow continue |
| Backup failure | Error modal | Block; show abort message |
| Generation mismatch | Error modal | Block; prompt re-analyze |
| Cancel | "Cancelled" indicator | Refresh table (no rows added) |
| Success | Result panel | Refresh table; offer "Import another file" |

### 13.15 Preserved markers

Per architecture §12.17:
- **F-038** (cross-mode dataclass): `ImportReport` / `WriteResult` / `FileSpec` / `SaveResult` imported from `rpc_types` (preserved current behavior — applies to legacy `_RemoteModule` migration shim only; new ApiClient uses typed Pydantic schemas).
- **F-039** (user-confirmed dates): preserved at BL + UI inspector.
- **CR-01** (atomic import): preserved at Database transaction; UI displays guarantee.
- **F-017** (atomic snapshot): preserved at Application Service; UI displays generation mismatch as re-analyze prompt.

### 13.16 Visual preservation

Per architecture §12.18 + §2:
- Wizard step flow preserved.
- ImportIssueInspector column-by-column presentation preserved.
- Progress bar style preserved.
- Result panel layout preserved.

### 13.17 Forbidden in import workflow UI

Per architecture §12.19:
- ❌ `from modules import import_writer / import_validator / excel_importer` direct.
- ❌ `from modules import column_meta_db` for ALTER TABLE operations.
- ❌ `business_logic.X` direct validation calls.
- ❌ Inline backup file write.
- ❌ Inline transaction control (`BEGIN IMMEDIATE` etc.).
- ❌ UI deciding to skip backup or override generation guard.

### 13.18 Acceptance for import workflow

Per architecture §12.20:
- [ ] Visual regression: wizard + inspector pixel-equivalent before/after (per §8.2).
- [ ] Static check: zero `import_writer` / `import_validator` / `excel_importer` direct imports in UI.
- [ ] Static check: zero `column_meta_db.add_column` in UI.
- [ ] Test: analyze with fixable_items → inspector displayed.
- [ ] Test: F-039 suspicious date → user confirmation prompt.
- [ ] Test: commit cancel → ROLLBACK + (0,0,0,0) display.
- [ ] Test: import.completed event → table refreshed.
- [ ] Test: backup failure → abort with user-facing message.
- [ ] Test: generation mismatch → re-analyze prompt.
- [ ] Test: F-038 import dataclass cross-mode (legacy `_RemoteModule` shim still works during migration).

---

## 14. Export Workflow Blueprint

> **Cross-references**: architecture §13 (export workflow), §13.6 (formula injection at formatter), §13.8 (Application Service owns generation). Services & Jobs future §12 (ExportApplicationService). Communication future §17 (file download). current Excel export defenses (Snake.md 7.24 + ASC-01 + F-014).

### 14.1 Current state

Direct `excel_exporter` / `ical_exporter` imports + inline file write. Formula injection prevention exists (current §1.10 + Snake.md 7.24) but is duplicated across UI / formatter.

### 14.2 Target state

```
ui/windows/export_dialog/
  __init__.py
  export_dialog.py            # ≤ 500 lines
  progress_dialog.py          # Reusable progress UI
```

State + actions:
```
ui/state/export_state.py
ui/actions/export_actions.py
```

### 14.3 ExportDialogState (recap from §7.9.5)

```
@dataclass
class ExportDialogState:
    export_type: ExportType = ExportType.EXCEL
    filter: CaseFilter = field(default_factory=CaseFilter)
    save_path: str | None = None
    is_running: bool = False
    progress: float = 0.0
    cancel_requested: bool = False
    export_id: str | None = None   # client-mode artifact reference from export completion / status
    result: ExportResult | None = None
    error: ErrorDisplay | None = None
```

### 14.4 Save location selection

Per architecture §13.4:
- Before submitting the export request: UI prompts for save location (`QFileDialog`).
- For client mode: export completion / status flow stores `export_id` in state; UI downloads bytes via `gateway.download_export(export_id=self._state.export_id, context=self._context) → bytes`; UI writes those bytes to the already chosen path.
- For standalone mode: file path returned from `ExportResult` directly (Application Service writes to user-chosen path passed in `ExportExcelInput.target_path`).

The export type input includes the user-chosen target path:
```
@dataclass(frozen=True)
class ExportExcelInput:
    filter: CaseFilter
    target_path: str            # user-chosen
    options: ExportExcelOptions
```

### 14.5 Export flow

```
class ExportDialogActions:
    def request_export(self, save_path: str) -> None:
        cancel_token = CancelToken()
        self._cancel_token = cancel_token

        def on_progress(units_done: int, total: int, message: str):
            self._state.progress = units_done / total if total else 0.0
            self._notify()

        try:
            self._state.is_running = True
            self._state.cancel_requested = False
            self._state.save_path = save_path
            self._notify()

            input_dto = ExportExcelInput(
                filter=self._state.filter,
                target_path=save_path,
                options=ExportExcelOptions(...),
            )
            result = self._gateway.export_excel(
                input=input_dto,
                context=self._context,
                cancel=cancel_token,
                progress=on_progress,
            )
            self._state.result = result
            self._state.error = None
        except CancellationError:
            self._state.result = ExportResult.cancelled()
        except Exception as e:
            self._state.error = self._classify_error(e)
        finally:
            self._state.is_running = False
            self._notify()

    def request_cancel(self) -> None:
        self._state.cancel_requested = True
        if self._cancel_token is not None:
            self._cancel_token.request()
        self._notify()
```

Client-mode note:
- The remote export path MAY submit a job and observe completion/status under the Gateway / ApiClient boundary.
- Once that completion/status flow yields `export_id`, `ExportDialogActions` stores it in `state.export_id` for the later `download_export(...)` step described in §14.4 / §14.9.

### 14.6 Cancellation semantics

Per architecture §13.3:
- `cancel.request()` → Application Service cancels at next batch boundary.
- Partial file deleted (Application Service / Database owns; UI does not write or delete files).
- UI displays "Cancelled".

### 14.7 Formula injection defense (NOT UI's responsibility)

Per architecture §13.6 + current Excel export defenses:
- Formula injection prevention is at Excel formatter (Services & Jobs §12.4).
- UI displays nothing special; export result is safe.
- UI does NOT validate cell values for formula characters (architecture §13.10 forbidden).

### 14.8 Completion display

Per architecture §13.5:
- Success: "Exported to {path}" + "Open file" button (uses `os.startfile` or platform equivalent).
- Error: typed error message + correlation_id from `ExportResult`.

### 14.9 No file-write logic in UI

Per architecture §13.7 + §13.8:
- UI: open `QFileDialog`; receive user-chosen path; pass to Gateway.
- Backend: generates the export artifact and either writes it directly to the target path (standalone mode) or exposes it through the Gateway download flow (client mode).
- UI does NOT generate or transform export content itself.
- For client mode: when `gateway.download_export` returns bytes, UI writes the bytes to the user-chosen path. This is a thin write at the transport edge — NOT export business logic.

### 14.10 Visual preservation

Per architecture §13.9 + §2:
- Export dialog visual identity preserved.
- Progress bar style preserved.

### 14.11 Forbidden in export UI

Per architecture §13.10:
- ❌ `from modules import excel_exporter / ical_exporter` direct.
- ❌ Direct file write of export content (`open(path, 'w').write(...)`) — except the thin client-mode bytes-to-path write at §14.9.
- ❌ BL classification calls in UI export code.

### 14.12 Acceptance for export

Per architecture §13.11:
- [ ] Visual regression: export dialog pixel-equivalent (per §8.2).
- [ ] Static check: zero `excel_exporter` / `ical_exporter` direct imports in UI.
- [ ] Test: export Excel → Gateway called; result returned.
- [ ] Test: client-mode export completion / status yields `export_id`; UI stores it and calls `gateway.download_export(export_id, context)` before writing bytes to disk.
- [ ] Test: export download does NOT call `gateway.download_file(...)`.
- [ ] Test: case attachment download continues to use `gateway.download_file(case_id, filename, context)`.
- [ ] Static check: zero active `gateway.download_file(case_id=None, ...)` / `download_file(case_id=None, ...)` UI examples outside explicit historical resolution notes / audit history.
- [ ] Static check: zero active nullable `case_id` Gateway download contract (`case_id: int | None`, `Optional[int]`, sentinel case IDs) in the export download flow.
- [ ] Test: cancel mid-export → "Cancelled" displayed; partial file removed by backend.
- [ ] Test: round-trip — export then re-import → no data loss.
- [ ] Test: formula injection sample input → output sanitized (Application Service tests; UI just displays).

---

## 15. Notification / Tray / Dialog Blueprint

> **Cross-references**: architecture §14 (Notification / Tray / Dialog), §14.1 (NotificationDisplayAdapter), §14.2 (tray adapter), §14.3 (modal notification), §14.4 (no Services importing PyQt), §14.5 (UI owns visual display only), §14.6 (Services owns dispatch orchestration), §14.7 (BL owns notification decision), **§14.8 topology-specific dispatch flow** (§14.8.A standalone, §14.8.B client/server, §14.8.C deferred behavior), §14.10 forbidden, §14.11 acceptance. Manifest §4.10 NotificationDispatcher 4-way split + §4.16 tray UI surface. Services & Jobs future §6.6 (NotificationCycleService composition) + §9 (NotificationDispatcher port + NotificationDisplayAdapter port shape) + §9.11 (audit_writer.write_notification_action contract) + §10 (DeadLetterService). BL future §9 (decide_notification). Communication future §14 (SSE event delivery) + §19 (EventStreamClient).

### 15.1 Mandatory topology statement

Per architecture §14.8: the dispatch path differs by runtime topology. Both paths preserve the same ownership rules:
- **BL decides eligibility** (architecture §14.7).
- **Services orchestrates the cycle and dispatch** (architecture §14.6).
- **UI owns visual display only** (architecture §14.5).
- **Communication transports cross-process events** (architecture §14.8.B).
- **Services NEVER imports PyQt / tray / QMessageBox / UI widgets** (architecture §14.4 + §14.10).

### 15.2 Current state

- `Code/modules/notifier.py` — current notification implementation, currently in `modules/` and imports PyQt (architecture §3.2 weakness).
- `Code/modules/tray.py` — current tray implementation, currently in `modules/` (Manifest §4.16 says it should be in `ui/`).
- Current dispatch is in-process (no client/server visual notification flow).
- F-001 (singleton sentinel), NTF-02 (finished.connect ordering), CLI-13 (rollback), R3-6 (per-PC opt-out), F-006 (per-row scope), LO-7 (view_details guard), G-7 (main-thread enforcement), BaseWindow tripwire — all preserved current behaviors.

### 15.3 Target state

```
ui/adapters/
  notification_display.py                # NotificationDisplayAdapter (UI side of Services §9 port)
  notification_display_coordinator.py    # Client-side coordinator for §14.8.B cross-process flow

ui/windows/notification_dialog/
  __init__.py
  notification_dialog.py                 # QDialog (NOT BaseWindow — §14.3 tripwire)
  notification_dialog_view.py

ui/tray/                                 # MOVED from modules/tray.py per Manifest §4.16
  __init__.py
  tray.py
  tray_state.py
  tray_event_subscriber.py
```

State + actions:
```
ui/state/notification_display_state.py
ui/actions/notification_display_actions.py
```

### 15.4 NotificationDisplayAdapter (UI implements port)

Per architecture §14.1 + Services & Jobs §9.2 + Manifest §4.10:

```
# ui/adapters/notification_display.py
# NOTE: this is the only PyQt6-importing module that depends on Services dispatch contracts.
# Per architecture §14 invocation path:
#   - standalone: Services dispatcher invokes the local UI adapter directly (same process).
#   - client/server: server publishes notification.display_requested event;
#     Communication transports to client; client UI's NotificationDisplayCoordinator
#     invokes ITS OWN local adapter on the UI thread.

from PyQt6.QtCore import QObject
from services.contracts.notification_display import (  # Protocol defined by Services
    NotificationDisplayAdapter as NotificationDisplayAdapterProtocol,
    CaseNotificationItem,
    ModalDisplayResult,
    BalloonResult,
    SystemNotificationResult,
)
from services.contracts.audit_writer import AuditWriter  # Services-owned (per §9.11)
from configuration.contracts.config_store import ConfigStoreView  # Configuration-owned

class NotificationDisplayAdapter:
    """
    UI implementation of services.contracts.notification_display.NotificationDisplayAdapter.

    Invocation:
      - In-process invocation (standalone OR client UI subscriber).
      - Always called on the Qt main thread (G-7); the adapter MAY assert this and
        marshal if invoked off-thread, but it is the caller's responsibility per §14.8.

    Singleton sentinel preserved (F-001 + NTF-02 + CLI-13).
    """

    def __init__(
        self,
        dialog_factory: Callable[[], NotificationDialog],
        balloon_provider: TrayBalloonProvider,
        audit_writer: AuditWriter,
        config_store: ConfigStoreView,
        main_thread_invoker: Callable[[Callable[[], None]], None],
    ):
        self._dialog_factory = dialog_factory
        self._balloon = balloon_provider
        self._audit = audit_writer
        self._config = config_store
        self._invoke_main = main_thread_invoker
        self._active_dialog: NotificationDialog | None = None  # F-001 singleton sentinel

    def show_modal(
        self, cases: tuple[CaseNotificationItem, ...], request_id: str | None = None,
    ) -> ModalDisplayResult:
        if not self._on_main_thread():
            return self._invoke_main_and_wait(lambda: self.show_modal(cases, request_id))
        if not self._config.get_bool('notifications_enabled_on_this_pc', default=True):
            # Per R3-6: per-PC opt-out → adapter declines; case treated as delivered.
            return ModalDisplayResult(delivered=True, action=NotificationAction.OPTED_OUT)
        if self._active_dialog is not None:
            # F-001 singleton sentinel: do NOT open second modal; queue or merge.
            return self._merge_into_active(cases)
        dialog = self._dialog_factory()
        # NTF-02 ordering: connect finished BEFORE show.
        # CLI-13: action logging BEFORE close.
        dialog.action_taken.connect(
            lambda action: self._record_action_then_close(dialog, cases, action),
        )
        dialog.finished.connect(lambda: self._on_dialog_closed(dialog))
        self._active_dialog = dialog
        dialog.show_cases(cases)  # show after connections per NTF-02
        # Modal blocks until closed; result returned via the close handler.
        ...

    def show_tray_balloon(self, title: str, body: str) -> BalloonResult:
        if not self._on_main_thread():
            return self._invoke_main_and_wait(lambda: self.show_tray_balloon(title, body))
        return self._balloon.show(title, body)

    def show_system_notification(self, title: str, body: str) -> SystemNotificationResult:
        # Future enhancement; for now delegates to balloon.
        ...

    def _record_action_then_close(self, dialog, cases, action):
        # Per Services & Jobs §9.11: audit_writer.write_notification_action.
        for case in cases:
            self._audit.write_notification_action(
                case_id=case.case_id, action=action, request_id=getattr(dialog, 'request_id', None),
            )
        dialog.close()

    def _on_dialog_closed(self, dialog):
        if self._active_dialog is dialog:
            self._active_dialog = None
```

This adapter is the **only** PyQt6-importing UI module that depends on Services dispatch contracts (architecture §14.1 last paragraph).

### 15.5 NotificationDisplayCoordinator (client-side, §14.8.B)

For client/server mode where the server publishes `notification.display_requested` and the client UI must dispatch to the local adapter:

```
# ui/adapters/notification_display_coordinator.py
class NotificationDisplayCoordinator:
    """
    Client-side coordinator for §14.8.B cross-process notification flow.

    Subscribes to `notification.display_requested` event via injected EventSubscriber
    (which is wired through the Eventing primitive — main-thread marshalling preserved).
    On receipt: enforces client-side per-PC opt-out, scope filter, then invokes the
    local NotificationDisplayAdapter. Reports delivery result back to server via Gateway.
    """

    def __init__(
        self,
        gateway: UiServiceGateway,
        local_adapter: NotificationDisplayAdapter,
        config_store: ConfigStoreView,
        event_subscriber: EventSubscriber,
        identity_context_factory: Callable[[], IdentityContext],
    ):
        self._gateway = gateway
        self._adapter = local_adapter
        self._config = config_store
        self._events = event_subscriber
        self._make_context = identity_context_factory
        self._subscription = self._events.subscribe(
            descriptors=('notification.display_requested',),
            handler=self._on_display_requested,
        )

    def _on_display_requested(self, event: EventInstance):
        # Already on UI thread (Eventing primitive marshals).
        request_id = event.payload['request_id']
        cases = tuple(CaseNotificationItem.from_dict(c) for c in event.payload['cases'])
        target_scope = event.payload.get('target_scope')

        # Client-side per-PC opt-out (R3-6 enforced client-side per §14.8.B).
        if not self._config.get_bool('notifications_enabled_on_this_pc', default=True):
            self._report_delivery(request_id, NotificationDeliveryResult.OPTED_OUT)
            return

        # Client-side scope filter (only display if relevant to this client's active workspace).
        if target_scope is not None and not self._matches_active_scope(target_scope):
            self._report_delivery(request_id, NotificationDeliveryResult.SCOPE_FILTERED)
            return

        # Invoke local adapter (which is the same UI adapter as standalone).
        result = self._adapter.show_modal(cases=cases, request_id=request_id)
        self._report_delivery(
            request_id,
            NotificationDeliveryResult.DELIVERED if result.delivered else NotificationDeliveryResult.FAILED,
        )

    def _report_delivery(self, request_id: str, result: NotificationDeliveryResult):
        # Per architecture §14.8.B: client confirms delivery to server; server marks delivered
        # OR routes to dead-letter via the same BL.classify_dead_letter + DeadLetterService path.
        try:
            self._gateway.report_notification_delivery(
                request_id=request_id, result=result, context=self._make_context(),
            )
        except CommunicationUnavailableError:
            # Server unreachable at the moment of confirmation; the server's mark-notified
            # state is independent (case is "notified at system level"); the dispatcher
            # already marked-notified before publishing the event. The client's report is
            # best-effort; on next reconnect, the SSE replay (Communication §15) ensures
            # consistency.
            pass

    def _matches_active_scope(self, scope: str) -> bool:
        # UI active workspace match; scope is UI-side state (architecture §5.5 corrected).
        ...
```

### 15.6 Topology-specific flow

#### 15.6.1 §14.8.A Standalone mode

Per architecture §14.8.A:
```
NotificationCycleService.run_cycle (in-process)
  → BL.classify(...) + BL.decide_notification(...)            [BL eligibility]
  → CasesRepository.mark_notified_batch(...)                  [via Application Service]
  → NotificationDispatcher.dispatch(NotificationRequest)      [Services orchestration]
      → NotificationDisplayAdapter.show_modal(...)            [in-process UI adapter; UI thread]
        ↳ implemented in ui/adapters/notification_display.py
  → on dispatch failure → BL.classify_dead_letter(...) → DeadLetterService.enqueue(...)
```

The dispatcher's *delegation target* in standalone is the local NotificationDisplayAdapter (UI's implementation living in the same process). Adapter execution is marshalled to the Qt main thread (G-7) by the adapter implementation itself.

All current preserved markers (F-001, NTF-02, CLI-13, R3-6, F-006, LO-7, BaseWindow tripwire) preserved at the adapter (per architecture §14.3).

#### 15.6.2 §14.8.B Client/server mode

Per architecture §14.8.B:
```
[Server]
NotificationCycleService.run_cycle
  → BL.classify(...) + BL.decide_notification(...)
  → CasesRepository.mark_notified_batch(...)
  → NotificationDispatcher.dispatch(NotificationRequest)
      → NotificationEventEmitter (server-side adapter implementing Dispatcher port)
        publishes event_publisher.publish_after_commit(
            event = NOTIFICATION_DISPLAY_REQUESTED_EVENT(
                cases=[...display-ready DTOs, scope-resolved per F-006...],
                request_id=<uuid>,
                target_scope=<scope>,
            ),
            commit_hook=...,
        )
  → on dispatch failure → BL.classify_dead_letter(...) → DeadLetterService.enqueue(...)

         [Communication transport: SSE — per Cross-Cutting Eventing + Communication §14]
                                ↓

[Client]
EventStreamClient receives event over SSE (Communication §19)
  → publishes locally via injected EventPublisher (Cross-Cutting §5)
  → NotificationDisplayCoordinator subscribes (this blueprint §15.5)
      → consults Configuration: per-PC opt-out (R3-6)
      → consults Configuration: client active workspace / role filter
      → invokes the LOCAL CLIENT-SIDE NotificationDisplayAdapter.show_modal(...)
            ↳ same ui/adapters/notification_display.py as standalone
      → reports delivery back to server via Gateway:
            gateway.report_notification_delivery(request_id, result, context)
              → server-side Application Service marks delivered OR routes to dead-letter
                via the SAME BL.classify_dead_letter + DeadLetterService path
```

**Key constraints in client/server mode** (architecture §14.8.B):
- Server-side Services **MUST NOT** call any UI NotificationDisplayAdapter directly.
- Server-side Services **MUST NOT** import PyQt / tray / QMessageBox.
- The server-side `NotificationEventEmitter` is a **Services-side adapter** that publishes an event — zero UI dependency.
- The client UI subscriber (`NotificationDisplayCoordinator`) is the only place that knows about the local NotificationDisplayAdapter on the client side.
- Per-PC opt-out (R3-6) is enforced client-side.
- F-006 per-row scope resolution is performed server-side BEFORE event publication.
- Delivery confirmation flows back to the server so the dead-letter mechanism treats client-mode delivery the same as local dispatch.

#### 15.6.3 §14.8.C Deferred behavior

Per architecture §14.8.C: if §14.8.B is NOT implemented in the first release, client/server mode adopts an explicit, safe, user-visible deferred behavior — never silent failure:

1. **Server-side Services**: continues NotificationCycleService normally. The server-side dispatcher uses a `DeferredNotificationDisplayDispatcher` that:
   - Does NOT call any UI adapter (no UI exists on server).
   - Does NOT crash, raise, or fail silently.
   - Records the unsent visual notification (e.g., per-case "pending visual notification" indicator OR audit log entry).
   - Returns `DispatchResult(success=True, delivery_target=DEFERRED_CROSS_PROCESS)` so the cycle proceeds.
   - Mark-notified status preserved (case "notified at system level"; only visual display deferred).

2. **Client UI**:
   - `MainWindowState.banner` populated with explicit, persistent, dismissible message: "Visual notifications via server are not yet supported in client mode — please run a manual check or use standalone mode for live alerts".
   - The client may still poll for due / overdue cases via `gateway.list_cases(filter=..., context=...)` and surface a non-modal indicator.

3. **Documentation**:
   - Deferred state documented in user-facing release notes.
   - Open Question §31 entry tracks the implementation requirement.

4. **Forbidden under deferred behavior** (architecture §14.8.C item 4):
   - ❌ Server-side dispatch silently raising exceptions that bubble up as cycle failures.
   - ❌ Server-side adapter trying to import PyQt / tray as a "fallback".
   - ❌ Client UI silently missing notifications without any user-visible indication.

### 15.7 Tray adapter

Per architecture §14.2 + §14.10 + Manifest §4.16:
- `tray.py` MOVED from `modules/` to `ui/tray/tray.py`.
- Subscribes to events (per Cross-Cutting §3.3 + §7.4.1 — uses `EventNames.X` symbolic constants, NEVER raw string literals at call sites): `EventNames.CIRCUIT_BREAKER_OPENED` / `EventNames.CIRCUIT_BREAKER_CLOSED`, `EventNames.DB_HEALTH_DEGRADED`, `EventNames.COMMUNICATION_CONNECTION_LOST` (replaces legacy `'RPC_DISABLED'` per Cross-Cutting Blueprint §7.4 line 817), `EventNames.COMMUNICATION_CONNECTION_RESTORED` (replaces legacy `'RPC_ENABLED'` per §7.4 line 818).
- Updates tray icon state (normal / warning / critical / disconnected).
- Tray menu actions delegate to MainWindow / Gateway.

```
# ui/tray/tray.py
class TrayDisplay(QObject):
    def __init__(
        self,
        gateway: UiServiceGateway,
        event_subscriber: EventSubscriber,
        main_window_provider: Callable[[], QWidget | None],
        identity_context_factory: Callable[[], IdentityContext],
    ):
        ...
        self._subscriptions = (
            # Per Cross-Cutting §3.3 + §7.4.1: symbolic constants, never raw string literals at call sites.
            event_subscriber.subscribe((EventNames.CIRCUIT_BREAKER_OPENED,), self._on_breaker_opened),
            event_subscriber.subscribe((EventNames.CIRCUIT_BREAKER_CLOSED,), self._on_breaker_closed),
            event_subscriber.subscribe((EventNames.DB_HEALTH_DEGRADED,), self._on_db_degraded),
            # COMMUNICATION_CONNECTION_LOST is canonical name; replaces legacy 'RPC_DISABLED' per §7.4 line 817.
            event_subscriber.subscribe((EventNames.COMMUNICATION_CONNECTION_LOST,), self._on_rpc_disabled),
            # COMMUNICATION_CONNECTION_RESTORED is canonical name; replaces legacy 'RPC_ENABLED' per §7.4 line 818.
            event_subscriber.subscribe((EventNames.COMMUNICATION_CONNECTION_RESTORED,), self._on_rpc_enabled),
        )

    def _on_breaker_opened(self, event):
        self._set_state(TrayIconState.CRITICAL)

    def _on_breaker_closed(self, event):
        self._set_state(TrayIconState.NORMAL)
    # ... similarly for other states
```

### 15.8 Modal notification (NotificationDialog)

Per architecture §14.3 + current 04 + 31 §2.1:
- `notification_dialog.py` extends `QDialog`, **NOT BaseWindow** (tripwire preserved).
- Singleton sentinel preserved at the adapter level (F-001 + NTF-02 + CLI-13).
- Main-thread enforcement (G-7) at adapter level.
- Per-PC opt-out (R3-6) at adapter level (consults ConfigStore).
- Per-row scope resolution (F-006) — adapter receives scope-resolved DTOs; does NOT resolve scope itself (server-side / Application Service owns).
- BaseWindow inheritance forbidden.
- Action logging before close (CLI-13) via injected `audit_writer.write_notification_action` (Services & Jobs §9.11).

### 15.9 Visual preservation

Per architecture §14.9 + §2:
- Notification modal appearance preserved.
- Tray icon appearance preserved.
- Tray balloon appearance preserved.
- Dialog buttons / labels / actions preserved.

### 15.10 Forbidden in notification / tray / dialog

Per architecture §14.10:
- ❌ Services importing PyQt6 / QtWidgets / QMessageBox / QDialog / tray / any UI widget — in either standalone or client/server mode.
- ❌ Server-side Services calling any `NotificationDisplayAdapter` directly in client/server mode.
- ❌ UI deciding notification eligibility (BL owns).
- ❌ UI calling Repository.mark_notified directly (Application Service owns).
- ❌ Direct `notifier.show` outside NotificationDisplayAdapter implementation.
- ❌ `tray.show_balloon` direct calls in Services (Services publishes events; UI tray subscribes).
- ❌ Tray adapter calling Repository / BL.
- ❌ Silent failure of visual notification in client/server mode if cross-process flow not implemented.
- ❌ Server-side adapter falling back to "import tray for emergency display".
- ❌ Client UI marking a case notified directly (delivery confirmation flows back to server).

### 15.11 Acceptance for notification / tray / dialog

Per architecture §14.11:

#### Common (both modes)
- [ ] Visual regression: notification modal + tray pixel-equivalent before/after (per §8.2).
- [ ] Static check: zero PyQt6 / QtWidgets / QMessageBox / QDialog / tray imports in `services/` package (only NotificationDisplayAdapter implementation in `ui/` is the exception).
- [ ] Static check: zero `notifier.show` / `tray.show_balloon` direct calls in `services/`.
- [ ] Static check: `tray.py` located in `ui/tray/` (NOT `modules/`).
- [ ] Test: action logging happens before window close (CLI-13 preserved).
- [ ] Test: BaseWindow inheritance forbidden in NotificationDialog (tripwire preserved).
- [ ] Test: tray icon updates on `EventNames.CIRCUIT_BREAKER_OPENED` event (canonical symbolic constant per Cross-Cutting §3.3 + §7.4.1).

#### Standalone mode (§14.8.A)
- [ ] Test: NotificationCycleService.run_cycle → dispatcher.dispatch → **local in-process** UI NotificationDisplayAdapter.show_modal called on UI thread.
- [ ] Test: per-PC opt-out → adapter declines; case treated as delivered (no dead-letter).
- [ ] Test: dispatch failure → BL.classify_dead_letter → DeadLetterService.enqueue.

#### Client/server mode (§14.8.B — when implemented)
- [ ] Test: server-side NotificationCycleService.run_cycle → server dispatcher publishes `notification.display_requested` → SSE → client UI subscriber → local NotificationDisplayAdapter on UI thread.
- [ ] Test: server-side process has zero UI / PyQt imports at runtime.
- [ ] Test: server-side dispatcher uses `NotificationEventEmitter` (event publication) — NOT a UI adapter.
- [ ] Test: per-PC opt-out enforced **client-side**.
- [ ] Test: client delivery success / failure reported back to server; server marks delivered OR routes to dead-letter via SAME BL classification path.
- [ ] Test: client offline at moment of notification → cross-process event queued in change_log → on reconnect, client receives via SSE replay → client UI displays.
- [ ] Test: F-006 per-row scope resolution server-side; event payload carries display-ready DTOs; client UI never resolves scope.

#### Deferred behavior (§14.8.C — when §14.8.B not yet implemented)
- [ ] Test: server-side dispatcher is `DeferredNotificationDisplayDispatcher`; returns `DispatchResult(success=True, delivery_target=DEFERRED_CROSS_PROCESS)`.
- [ ] Test: cycle proceeds without exception; mark-notified preserved.
- [ ] Test: client UI displays explicit, persistent, dismissible banner per §15.6.3.
- [ ] Test: zero silent failure (no missing user-visible indication).
- [ ] Test: server-side process still has zero UI / PyQt imports under deferred behavior.
- [ ] Open Question §31 entry tracks implementation requirement for §14.8.B flow.

---

## 16. Undo / Soft Delete / Restore Blueprint

> **Cross-references**: architecture §15 (undo / soft delete / restore), §15.6 (CASE_RESTORED ≠ CASE_ADDED), §15.9 (UndoToast queue / dedup), §15.10 (bulk all-or-nothing). current 06 (UndoToast) + Snake.md 5.3 / 5.5. Services & Jobs future §6.3 (CaseApplicationService).

### 16.1 Current state

- `Code/ui/undo_toast.py` — current implementation (clean per current 06).
- `common_actions.py` — destructive default = No (current 05).
- Toast overlap on multi-delete (architecture §15.9 improvement opportunity).

### 16.2 Target state

```
ui/windows/undo_toast/
  __init__.py
  undo_toast.py             # Self-managed lifecycle preserved
```

UndoToast actions extracted into shared toast queue (in `ui/components/` or inline at `ui/actions/shell_actions.py`).

### 16.3 Soft delete flow

Per architecture §15.1 + Snake.md 5.5:
```
class ShellActions:
    def soft_delete_selected(self, case_ids: tuple[int, ...]) -> None:
        confirmed = self._dialog.confirm_destructive(
            parent=self._main_window,
            title='Delete cases?',
            message=f'Delete {len(case_ids)} case(s)?',
            default=DefaultButton.NO,
        )
        if not confirmed:
            return
        try:
            results = []
            for case_id in case_ids:
                results.append(self._gateway.soft_delete_case(case_id, self._context))
            self._show_undo_toast(case_ids, results)
        except Exception as e:
            self._state.error = self._classify_error(e)
            self._notify()
            self._main_window.show_error_banner(self._state.error)

    def _show_undo_toast(self, case_ids, results):
        # Per §15.9 (improvement gated): if multiple deletes within 2s, coalesce.
        ...
```

### 16.4 Confirmation default = No

Per architecture §15.2 + Snake.md 5.5:
- `DialogService.confirm_destructive` defaults to No.
- Yes / No buttons explicit.
- Default focus on No.
- Enter / Space safe.

### 16.5 UndoToast display

Per architecture §15.3 + current 06:
- After successful soft delete: UndoToast displayed.
- 10-second auto-dismiss timer (preserved).
- "Undo" button → `gateway.restore_case(case_id, context)`.
- Self-managed lifecycle (F-033 + Snake.md 5.3 — survives parent close safely).
- Visual identity preserved exactly.

### 16.6 Restore action

Per architecture §15.4:
- `gateway.restore_case(case_id, context) → RestoreResult`.
- Application Service: undeletes tombstone, writes audit, publishes `cases.restored` event post-commit.
- UI: subscribes to `cases.restored` → table re-displays case (re-fetch authoritative state per §11.12).

### 16.7 30-day recovery window display

Per architecture §15.5:
- Some screens (history / admin) may show "X days remaining before purge" indicator.
- Read from `RetentionPolicy.soft_delete_days` via Gateway (Configuration / Services owns; UI consumes).

### 16.8 CASE_RESTORED ≠ CASE_ADDED distinction

Per architecture §15.6 + current §2.9 + error.md #27 (mandatory):
- `cases.restored` and `cases.added` are DISTINCT events.
- UI subscribers handle differently:
  - `cases.added`: insert new row OR refresh table.
  - `cases.restored`: re-display existing row that was hidden (refresh authoritative state).
- Prevents duplicate-row UI bugs.

### 16.9 Event refresh

Per architecture §15.7:
- `cases.soft_deleted` → row removed from table (CasesScreen subscriber).
- `cases.restored` → row re-displayed.
- `cases.added` → new row inserted.
- `cases.updated` → row updated in place.

### 16.10 Failure handling

Per architecture §15.8:
- Soft delete failure → `ServiceError`; UI displays error; row remains.
- Restore failure → `ServiceError`; UI displays error; row remains hidden.
- Audit failure → Application Service rolls back; UI displays "operation failed; please retry" (BUG-02 / BUG-03 preserved).

### 16.11 UndoToast queue / dedup

Per architecture §15.9 (improvement opportunity — gated visual change per §8.8):
- Toast queue with max 1 visible.
- Successive toasts coalesce: "3 cases deleted [Undo all]".
- Dedup window: 2 seconds.
- This improvement requires explicit user approval before landing visually.

### 16.12 Bulk operations all-or-nothing

Per architecture §15.10 + current §1.6:
- Bulk delete = atomic at Application Service / Database (`delete_cases_batch`).
- UI displays "X cases deleted" OR "Failed; no changes made" (no partial).

### 16.13 Visual preservation

Per architecture §15.14 + §2:
- UndoToast position + style + animation preserved.
- Confirmation dialog buttons + layout preserved.

### 16.14 Forbidden in undo / soft delete / restore UI

Per architecture §15.15:
- ❌ Direct `cases_db.soft_delete` / `cases_db.undelete` (use Gateway).
- ❌ Direct `history_db.log` for delete (Application Service / Database writes audit).
- ❌ Direct `event_bus.publish('cases.soft_deleted', ...)` (Application Service publishes via post-commit hook).
- ❌ UI swallowing audit failures (Application Service raises; UI displays).
- ❌ Default = Yes on destructive confirmation.

### 16.15 Acceptance for undo / soft delete / restore

Per architecture §15.16:
- [ ] Visual regression: confirmation dialog + UndoToast pixel-equivalent before/after (per §8.2).
- [ ] Test: destructive default = No (Enter/Space → safe).
- [ ] Test: soft delete → toast displayed → Undo button works.
- [ ] Test: bulk delete atomic (all-or-nothing display).
- [ ] Test: cases.restored event → row re-displayed (NOT duplicate insert; re-fetch authoritative state).
- [ ] Test: audit failure → operation rolled back; UI displays error (BUG-02 / BUG-03 preserved).

---

## 17. Settings UI Blueprint

> **Cross-references**: architecture §16 (settings UI), §16.4 (local / shared / secret split), §16.5 (no raw `settings_db` reads), §16.6 (secret handling). Configuration future §6 (ConfigStore + SecretProvider) + §16 (settings generation counter). Manifest §4.7 (i18n / theme alignment).

### 17.1 Current state

- `Code/ui/settings_window.py` — 1,484 lines.
- Direct `settings_db` / `app_config` / `setting_keys` / `local_settings` / `secret_store` imports (architecture §16.11 forbidden).
- Direct `database.X(...)` calls including `database.close_all()` / `database.restore_from_backup()` (architecture §16.11 forbidden).
- Direct `column_meta_db.add_column` schema mutation (architecture §16.11 forbidden).

### 17.2 Target state

```
ui/windows/settings_window/
  __init__.py
  settings_window.py            # ≤ 500 lines
  dynamic_field_factory.py      # Builds widget per SettingDescriptor.type
  secret_input_panel.py         # Masked input + rotate flow
```

State + actions:
```
ui/state/settings_state.py
ui/actions/settings_actions.py
```

### 17.3 SettingsScreenState (recap from §7.9.6)

```
@dataclass
class SettingsScreenState:
    view: SettingsView | None = None
    pending_updates: dict[str, object] = field(default_factory=dict)
    secret_rotation_in_progress: bool = False
    is_loading: bool = False
    error: ErrorDisplay | None = None
    generation: int = 0
```

### 17.4 Typed settings metadata

Per architecture §16.3 + Configuration future §6:
```
class SettingsView:
    sections: tuple[SettingsSection, ...]

class SettingsSection:
    title: str
    settings: tuple[SettingDescriptor, ...]

class SettingDescriptor:
    key: str
    label: str
    description: str
    value: object        # current value (DECRYPTED for non-secret; MASKED for secret)
    type: SettingType    # TEXT / NUMBER / BOOLEAN / DROPDOWN / FILE_PATH / SECRET
    is_admin_only: bool
    is_secret: bool
    range: ValueRange | None
    default: object
```

`SettingsView` is owned by Configuration; UI receives via `gateway.get_settings_view(context)` and re-exports the type via `ui/contracts/presentation.py`. UI does NOT redefine.

### 17.5 Local / shared / secret split

Per architecture §16.4:
- **Local** (per-machine): theme, font size, window geometry.
- **Shared** (DB-backed): thresholds, retention, alert preferences.
- **Secret** (SecretProvider): tokens, cert fingerprints (display masked / fingerprint preview only).

UI displays each split appropriately:
- Local: editable always.
- Shared: editable per role (admin only for some).
- Secret: never displays raw value; "Rotate" button invokes SecretProvider via Gateway.

### 17.6 Secret input panel

Per architecture §16.6:
- UI never sees raw token / password.
- "Update token" → opens secure input dialog (masked).
- On submit: `gateway.update_settings(SettingsUpdate(token=new_value), context)` (admin-only).
- Backend: SecretProvider stores encrypted; UI never receives plaintext back.
- Token rotation: dedicated action via Gateway → triggers Configuration / Communication flow.

### 17.7 Settings refresh on event

Per architecture §16.8 + Configuration future §16:
- Settings have generation counter.
- UI subscribes to `settings.changed` event.
- On event: `actions.refresh_view()` → re-fetches via `gateway.get_settings_view(context)`.

### 17.8 Engine maintenance

Per architecture §16.11 + §23.1 last row:
- Direct `database.close_all()` / `database.restore_from_backup()` REMOVED from UI.
- Maintenance operations exposed through specific Application Service Gateway methods OR removed from UI entirely (architecture §25).
- If exposed: e.g., `gateway.run_backup_maintenance(context)`, `gateway.run_restore_maintenance(input, context)`.
- If removed: surface only via admin CLI (Open Question §31.5).

### 17.9 Visual preservation

Per architecture §16.10 + §2:
- Settings window appearance preserved.
- Dynamic generation behavior preserved.

### 17.10 Forbidden in settings UI

Per architecture §16.11:
- ❌ Direct `from utils import app_config / settings_db / setting_keys / local_settings / secret_store`.
- ❌ Direct `database.X` calls.
- ❌ `database.close_all()` / `database.restore_from_backup()` direct.
- ❌ `column_meta_db.add_column` direct.
- ❌ Displaying raw secret values.

### 17.11 Acceptance for settings UI

Per architecture §16.12:
- [ ] Visual regression: settings window pixel-equivalent (per §8.2).
- [ ] Static check: zero `from utils import app_config / settings_db / ...` in settings UI.
- [ ] Static check: zero `database.X` direct calls in settings UI.
- [ ] Static check: zero `column_meta_db.add_column` in settings UI.
- [ ] Test: `settings.changed` event → UI refreshes view.
- [ ] Test: secret input never displays raw value.
- [ ] Test: admin-only settings require admin role (Application Service enforces; UI hides for non-admin).
- [ ] Test: dynamic generation creates correct widgets per SettingDescriptor type.

---

## 18. History / Audit / Status Blueprint

> **Cross-references**: architecture §17 (history / audit / status), §17.7 (pagination), §17.9 (read-only history). current 08 (history_window) + current 09 (status_manager). Manifest §4.1 (audit ownership). Database future (HistoryRepository / StatusRepository).

### 18.1 Current state

- `Code/ui/history_window.py` — clean read-only viewer (current 08).
- `Code/ui/status_manager.py` — clean FK-protected delete (current 09).
- Direct `history_db` / `status_db` imports — to be removed.
- Pagination missing (architecture §17.1 improvement).

### 18.2 Target state

```
ui/windows/history_window/
  __init__.py
  history_window.py             # ≤ 500 lines
  history_pagination.py         # Pagination controls

ui/windows/status_manager/
  __init__.py
  status_manager_window.py      # ≤ 500 lines
```

State + actions:
```
ui/state/history_state.py
ui/actions/history_actions.py
ui/state/status_state.py
ui/actions/status_actions.py
```

### 18.3 History window as read-only viewer

Per architecture §17.1 + §17.9:
- Display audit log (history of changes per case).
- Read-only — UI does NOT modify audit rows.
- Pagination preserved or added (improvement gated per §8.8 since adds visual elements).

### 18.4 Audit display

Per architecture §17.2 + Manifest §4.1:
- Per-row: timestamp, actor, action, scope, changed fields.
- Audit data via `gateway.list_history(filter, context) → HistoryListResult`.
- Application Service queries Database HistoryRepository.

### 18.5 Pagination

Per architecture §17.7:
- `gateway.list_history(filter=HistoryFilter(limit, offset), context)`.
- Limits: default 100, max 1000 per page.
- Search: by date range, actor, action type.
- HistoryScreenState tracks `page`, `page_size`, `total_count`.

### 18.6 Status manager

Per architecture §17.3 + current 09:
- Display all status types (e.g., "Active", "Pending", "Expired", custom user statuses).
- FK-protected delete: Application Service checks usage; if any case uses status → block delete with clear message.
- Add status: `gateway.create_status(input, context) → StatusOption`.
- Delete status: `gateway.delete_status(status_id, context) → DeleteResult` (FK-protected).

### 18.7 FK-protected delete UX

Per architecture §17.4 + §17.10:
- Application Service / BL enforces FK protection.
- UI displays "Cannot delete: N cases use this status. Reassign first." when blocked.
- "Show affected cases" button (links to filter on CasesScreen).
- Reassign workflow (current = manual; potential future enhancement).
- UI does NOT bypass.

### 18.8 Display gaps / open questions

Per architecture §17.8 + current §4.15 + §8.2:
- IP address column (v19 schema): may not be displayed currently — verify in implementation.
- History older than retention (purged) → display "Older history beyond retention window" message.

### 18.9 Visual preservation

Per architecture §17.11 + §2:
- History + status manager appearance preserved.
- Pagination controls (if added) require explicit visual approval per §8.8.

### 18.10 Forbidden in history / status UI

Per architecture §17.12:
- ❌ `from modules import history_db / status_db` direct.
- ❌ Direct `database.X` queries.
- ❌ Audit row mutation (read-only).
- ❌ Bypassing FK protection.

### 18.11 Acceptance for history / audit / status

Per architecture §17.13:
- [ ] Visual regression: history + status windows pixel-equivalent (per §8.2).
- [ ] Static check: zero `from modules import history_db / status_db` in UI.
- [ ] Test: history pagination works.
- [ ] Test: FK-blocked status delete → clear message + no deletion.
- [ ] Test: read-only history (no edit / delete on audit rows).

---

## 19. FirstRun / Pairing / Server Setup Blueprint

> **Cross-references**: architecture §18 (first run / pairing / server setup), §18.4 (cert fingerprint verification), §18.5 (invite link handling), §18.7 (unsafe state display), §18.12 (F-012 SMB invariant). current 10 (first_run_dialog). Communication future §11 (auth + token rotation), §11.5 (cert pinning), §22 (pairing). Configuration future §6 (RoleProfile + SecretProvider).

### 19.1 Current state

- `Code/ui/first_run_dialog.py` — 1,117 lines.
- Direct `app_config` + Communication primitives (TLS, urllib3, UDP socket) imports — to be removed.
- F-012 SMB invariant enforced (current §2.10) — preserve.

### 19.2 Target state

```
ui/windows/first_run/
  __init__.py
  first_run_dialog.py           # Wizard shell ≤ 500 lines
  role_select_step.py
  pairing_step.py
  cert_verify_step.py
  lan_discovery_panel.py
```

State + actions:
```
ui/state/first_run_state.py
ui/actions/first_run_actions.py
```

### 19.3 FirstRunWizardState (recap from §7.9.9)

```
@dataclass
class FirstRunWizardState:
    step: FirstRunStep = FirstRunStep.WELCOME
    selected_role: Role | None = None
    server_url: str | None = None
    invite_uri: str | None = None
    discovered_servers: tuple[ServerInfo, ...] = ()
    pair_result: PairResult | None = None
    cert_fingerprint_short: str | None = None
    cert_fingerprint_full: str | None = None
    cert_user_confirmed: bool = False
    error: ErrorDisplay | None = None
    role_changed: bool = False
```

### 19.4 Mode selection

Per architecture §18.2:
- Radio button selection: standalone / server / client.
- Server / client require additional steps.
- Standalone proceeds directly.

### 19.5 Server URL + pairing token

Per architecture §18.3:
- "Discover server" button → triggers `gateway.discover_servers() → tuple[ServerInfo, ...]`.
- OR "Enter URL manually" input.
- Pairing token field (paste invite URI OR scan QR).

### 19.6 LAN discovery

Per architecture §18.6 + Communication future §22 / discovery:
- `actions.start_discovery()` → `gateway.discover_servers()` (no IdentityContext — pre-auth).
- Display discovered servers in list.
- User selects server → proceeds to pairing.

### 19.7 Cert fingerprint display / verification

Per architecture §18.4 + Communication future §11.5:
- After pairing: display server cert fingerprint (first 16 chars).
- "Verify" button → expand to full fingerprint.
- User confirms fingerprint matches server admin's expectation.
- On confirmation: `state.cert_user_confirmed = True`; advance step.
- Backend (Communication) stores fingerprint via SecretProvider.

### 19.8 Invite link handling

Per architecture §18.5 + Communication future §22:
- Pairing URI format: `tradem://v1/?h=...&p=...&t=...&f=...&u=...&s=...&l=...&v=...&e=...&g=...&c=...`.
- UI parses URI via `gateway.pair_with_server(invite_uri) → PairResult`.
- Backend (Communication) verifies HMAC + CRC + Expiry + Rate-limit (preserved).
- Backend stores token + fingerprint via SecretProvider.

### 19.9 Unsafe state display

Per architecture §18.7:
- F-26 plaintext HTTP attempted on non-loopback → "Insecure connection refused" displayed.
- F-12 SMB path injection attempt → "Untrusted host; refusing UNC path" displayed.
- TLS fingerprint mismatch → "Server cert changed; verify with admin" displayed.

### 19.10 No secrets persistence by UI

Per architecture §18.8:
- UI NEVER persists secrets directly.
- Token / cert fingerprint stored via SecretProvider (Configuration).
- UI invokes Gateway methods that delegate storage to backend.

### 19.11 No Communication implementation inside UI

Per architecture §18.9 + §18.14:
- UI does NOT implement HTTP / SSE / TLS handshake.
- UI does NOT directly use UDP sockets for discovery.
- UI consumes Gateway methods only.

### 19.12 No Lifecycle boot order decision inside UI

Per architecture §18.10:
- UI does NOT decide when wizard runs (Lifecycle owns).
- Lifecycle invokes `wizard.show_if_first_run()` at appropriate boot step.
- After wizard: Lifecycle restarts components if role changed (preserved current restart prompt).

### 19.13 Ownership clarifications

Per architecture §18.11:

| Concern | Owner |
|---------|-------|
| Stored role / profile / secrets | Configuration (RoleProfile + SecretProvider) |
| Pairing transport / protocol | Communication (security/pairing.py) |
| LAN discovery transport | Communication (discovery/lan_discovery.py) |
| Wizard presentation | UI (FirstRunDialog) |
| When setup runs | Lifecycle/future |
| TLS cert generation (server-side) | Communication (security/cert_pinning_server.py) |
| Cert fingerprint storage | Configuration (via app_config) |

### 19.14 F-012 SMB security invariant

Per architecture §18.12 + current §2.10:
- UNC paths only from validated host (server's actual hostname/IP, NOT arbitrary user input).
- Discovery hostname is informational; F-012 fix ensures SMB share path uses validated host.
- UI displays validated host; user cannot inject arbitrary UNC.

### 19.15 Visual preservation

Per architecture §18.13 + §2:
- First-run dialog appearance preserved.
- Refinements per Lifecycle/UI/future allowed (gated per §8.8) but identity preserved.

### 19.16 Forbidden in first-run UI

Per architecture §18.14:
- ❌ Direct `secret_store` writes.
- ❌ Direct TLS handshake / urllib3 / requests calls.
- ❌ Direct UDP socket operations.
- ❌ Hardcoded server URL or token in UI code.
- ❌ Skipping cert fingerprint verification.

### 19.17 Acceptance for first-run / pairing

Per architecture §18.15:
- [ ] Visual regression: wizard pixel-equivalent (per §8.2; refinements approved separately).
- [ ] Static check: zero direct `from utils import secret_store` in wizard.
- [ ] Static check: zero direct TLS / HTTP / UDP imports in wizard.
- [ ] Test: pairing URI verification succeeds; token + fingerprint stored via SecretProvider.
- [ ] Test: TLS fingerprint mismatch → wizard surfaces error; no auto-trust.
- [ ] Test: F-012 SMB invariant preserved (UNC paths from validated host only).
- [ ] Test: role change → restart prompt displayed.

---

## 20. Eventing / SSE / Refresh Blueprint

> **Cross-references**: architecture §20 (eventing / SSE / refresh), §20.5 (event-to-refresh policy), §20.9 (destroyed widget safety), §20.10 (unsubscribe on close), §20.11 (no memory leaks). Cross-Cutting Primitives §5 (Eventing primitive), §5.5 (main-thread marshaller), §5.11 (event_id + idempotency), §5.17 (destroyed-widget guard), §6 (EventInstance / EventDescriptor). Communication future §14 (SSE), §15 (full_resync), §19 (EventStreamClient). current §2.1 BaseWindow + current 21 (event_bus_integration).

### 20.1 UI subscribes via injected EventSubscriber

Per architecture §20.1 + Cross-Cutting Primitives §5:
- UI receives `EventSubscriber` injected via Gateway.
- Subscribes via Gateway: `subscription = gateway.subscribe_events(descriptors=(...,), owner=self)`.
- Subscription auto-released on owner close per BaseWindow cleanup.

### 20.2 Communication client receives SSE and re-publishes locally

Per architecture §20.2 + Communication future §19:
- In client mode: `EventStreamClient` subscribes to server's SSE stream.
- On received SSE event: parses + constructs `EventInstance` + publishes locally via injected `EventPublisher.publish(event)`.
- Local subscribers (UI, etc.) receive synchronously on main thread (Eventing primitive marshalls).
- In standalone mode: events published directly by Application Services; UI subscribes via local Eventing primitive.

### 20.3 UI reacts on main thread

Per architecture §20.3 + Cross-Cutting Primitives §5.5 + Manifest §5:
- Eventing primitive's main-thread marshaller (preserved current `_MainThreadMarshaller` behavior — F-01) ensures subscribers invoked on Qt main thread.
- UI subscribers safely mutate widgets.
- Worker-thread publishers (e.g., SSE receiver thread) are auto-marshalled.

### 20.4 No direct event_bus.publish in UI

Per architecture §20.4 + §5.5 forbidden:
- ❌ `from utils import event_bus; event_bus.publish(...)` direct in UI widgets.
- ✅ Inject `EventPublisher` via Gateway (UI may publish UI-specific events via approved adapter).

In practice, UI rarely publishes events — Application Services publish post-commit per Services & Jobs §6.7. UI publish is reserved for UI-internal coordination (rare).

### 20.5 Event-to-refresh policy

Per architecture §20.5:

| Event | UI reaction |
|-------|-------------|
| `cases.added` | Insert row in table (or refresh authoritative state) |
| `cases.updated` | Update row in place (or refresh) |
| `cases.restored` | Re-display row (NOT new insert; preserves §16.8) |
| `cases.soft_deleted` | Remove row from table |
| `import.completed` | Refresh table; close import wizard |
| `import.failed` | Display error; keep wizard open |
| `import.cancelled` | Display cancelled; close wizard |
| `cycle.completed` | Update status indicator |
| `notification.dispatched` | (NotificationDisplayAdapter handled separately per §15) |
| `notification.display_requested` | (Client-side: NotificationDisplayCoordinator handles per §15.5) |
| `EventNames.CIRCUIT_BREAKER_OPENED` (canonical `'circuit_breaker.opened'`) | Update tray icon + connection status |
| `EventNames.CIRCUIT_BREAKER_CLOSED` (canonical `'circuit_breaker.closed'`) | Update tray icon + connection status |
| `EventNames.DB_HEALTH_DEGRADED` (canonical `'db.health_degraded'`) | Display alert banner |
| `settings.changed` | Refresh settings view (if open); refresh PolicyProvider downstream |
| `token.rotated` | Re-auth flow (if connection broken) |
| `cache.invalidation_requested` | Invalidate UI caches (per descriptor) |
| `EventNames.COMMUNICATION_CONNECTION_LOST` (canonical `'communication.connection.lost'`; replaces legacy `'RPC_DISABLED'` per Cross-Cutting Blueprint §7.4 line 817) | Update connection status; disable mutation buttons |
| `EventNames.COMMUNICATION_CONNECTION_RESTORED` (canonical `'communication.connection.restored'`; replaces legacy `'RPC_ENABLED'` per §7.4 line 818) | Update connection status; re-enable mutations |
| `full_resync` | Invalidate caches + re-fetch state per §22.10 |

### 20.6 Debounce / coalesce strategy

Per architecture §20.6:
- For high-frequency events (e.g., bulk import publishes 1000 `cases.added` events): UI debounces refresh — collect events for 500ms window; trigger single refresh.
- Per-screen configurable.
- Implementation: subscriber maintains a Qt `QTimer` (single-shot, restarts on each event; fires after 500ms idle).
- Improvement opportunity per current §6.2 (event ordering) — gated visual behavior change per §8.8 if tuning is needed.

### 20.7 Duplicate event handling

Per architecture §20.7 + Cross-Cutting Primitives §5.11 / §7.7:
- `event_id` unique per published instance.
- Subscriber-side dedup via `idempotency_key` if duplicate delivery possible (cross-process).
- For most UI subscribers: idempotent (refresh is idempotent).

### 20.8 Full resync handling

Per architecture §20.8 + §22.10 + Communication §15:
- `full_resync` SSE event → invalidate caches + re-fetch state.
- Per-screen: `actions.request_refresh()` triggered.

### 20.9 Destroyed widget safety

Per architecture §20.9 + Cross-Cutting Primitives §5.17:
- Eventing primitive's main-thread adapter performs `_safe_dispatch` destroyed-widget guard.
- Subscriber callback may be called when widget already destroyed — guard catches RuntimeError, silent skip + DEBUG log.
- UI subscribers do NOT need to explicitly check `sip.isdeleted` (adapter handles).

### 20.10 Unsubscribe on close

Per architecture §20.10 + current §2.1 BaseWindow:
- BaseWindow tracks subscriptions; auto-unsubscribes on close.
- Try / finally ensures cleanup even on exception.
- Counter-based pause (NOT boolean) to preserve correctness across re-entry.

### 20.11 No memory leaks

Per architecture §20.11 + current 21:
- WeakRef cleanup preserved (current 21 + F-11 identity-based).
- Lambda rejection preserved (Cross-Cutting §5.3).
- Local-function WARN preserved (F-004).
- Bound-method-of-local-class WARN preserved (EVT-02).

### 20.12 Visual preservation

Per architecture §20.12 + §2:
- Refresh behavior preserved — same visual update timing and feel.

### 20.13 Forbidden in eventing / SSE / refresh

Per architecture §20.13:
- ❌ `from utils import event_bus; event_bus.publish(...)` direct in UI.
- ❌ `from utils import event_bus; event_bus.subscribe(...)` direct (use injected EventSubscriber via Gateway).
- ❌ Subscribers running long blocking work on main thread (submit to WorkerPool via Gateway if needed).
- ❌ Subscribers mutating Database directly (use Gateway / Application Service).
- ❌ Subscribers re-publishing events (UI doesn't own domain events).

### 20.14 Acceptance for eventing / SSE / refresh

Per architecture §20.14:
- [ ] Static check: zero `from utils import event_bus` in UI widgets / screens.
- [ ] Static check: zero `event_bus.publish(` direct in UI.
- [ ] Test: event dispatch → main-thread subscriber invoked.
- [ ] Test: subscribed widget destroyed mid-dispatch → silent skip; no crash.
- [ ] Test: BaseWindow close → subscriptions auto-released.
- [ ] Test: bulk events (1000 cases.added) → debounced into single refresh.
- [ ] Test: `full_resync` event → all subscribed screens re-fetch state.
- [ ] Test: lambda subscriber rejected (Cross-Cutting §5.3 preserved).

---

## 21. Threading / Progress / Cancellation Blueprint

> **Cross-references**: architecture §21 (threading / workers / progress / cancellation), §21.1 (no long work on UI thread), §21.5 (bounded drain), §21.6 (no terminate), §21.11 (long-running flow without UI freeze). current §2.2 + §2.4. Cross-Cutting Primitives §5.5 (main-thread marshaller), §22 (CancelToken / ProgressCallback). Services & Jobs future §22 (CancelToken / ProgressCallback contracts).

### 21.1 UI does NOT run long work on UI thread

Per architecture §21.1 + current §2.2:
- All long-running work (DB queries, file I/O, network requests) runs OFF the Qt main thread.
- UI thread reserved for rendering + input handling.

### 21.2 Long jobs run in Services / Communication worker boundaries

Per architecture §21.2:
- Standalone mode: Application Service uses Services WorkerPool (per Services & Jobs §22).
- Client mode: Communication's ApiClient runs HTTP requests in its own threads.
- UI consumes results via Gateway (synchronous return from UI's perspective — Gateway internally manages threading).

### 21.3 Progress callback wrapping

Per architecture §21.3 + §27.6:

```
# ui/adapters/progress_marshaller.py
class ProgressMarshaller:
    """
    Wraps a ProgressCallback so backend invocations marshal to the Qt main thread
    before invoking the UI's actual callback.

    Backend (Application Service / WorkerPool / ApiClient) invokes the wrapped callback
    on its worker thread; the wrapper schedules the UI's callback via the Eventing primitive's
    main-thread invoker (Cross-Cutting Primitives §5.5).
    """

    def __init__(self, main_thread_invoker: Callable[[Callable[[], None]], None]):
        self._invoke_main = main_thread_invoker

    def wrap(self, ui_callback: ProgressCallback | None) -> ProgressCallback | None:
        if ui_callback is None:
            return None

        def wrapped(units_done: int, total: int, message: str = ''):
            self._invoke_main(lambda: ui_callback(units_done, total, message))

        return wrapped
```

`progress_marshaller_factory` is constructed by Lifecycle and passed to both Gateway implementations (per §5.2 + §6.2).

### 21.4 Cancellation requests

Per architecture §21.4 + Services & Jobs §22:
- UI creates `CancelToken` (Protocol from Services & Jobs §22.1).
- User clicks "Cancel" → `cancel.request()`.
- Gateway forwards to Application Service / ApiClient.
- Job exits at next checkpoint; ROLLBACK semantics owned by Application Service.

### 21.5 Bounded drain

Per architecture §21.5 + current §2.4 + Cross-Cutting Primitives §22.4:
- BaseWindow `wait_for_owned_workers` mixin.
- Bounded drain on close: 10s default; per-window override.
- After timeout: log WARN; daemon thread fallback.

### 21.6 No terminate

Per architecture §21.6 + current §2.4 + Cross-Cutting Primitives §22.5:
- NEVER `QThread.terminate()` (corrupts SQLite WAL).
- Always cooperative cancellation via CancelToken.

### 21.7 Main-thread marshalling

Per architecture §21.7 + Cross-Cutting Primitives §5.5 + current §2.2:
- All UI mutations marshalled to main thread via Eventing primitive's adapter.
- Worker-thread direct widget mutation = forbidden (architecture §29.1).

### 21.8 Destroyed widget safety

Per §20.9 above. Cross-cutting reference.

### 21.9 Modal / non-modal behavior

Per architecture §21.9 + current 16 (detail_window):
- Modal: Confirmations, error dialogs, settings save.
- Non-modal: detail_window, undo toast, status indicators.
- Preserved per existing UX.

### 21.10 Progress dialog behavior

Per architecture §21.10:
- Modal progress for blocking operations (import commit).
- Non-modal progress widget for background operations (export).
- Cancel button always present.

### 21.11 Long-running flow without UI freeze

Per architecture §21.11 + current §4.11:
- Cancel signals → returns immediately (cooperative).
- UI shows "Cancelling..." indicator.
- Job thread completes ROLLBACK + returns; UI refreshes.
- No blocking on UI thread.

### 21.12 Forbidden in threading / workers

Per architecture §21.12:
- ❌ Worker thread direct widget mutation (use Eventing primitive marshaller via injected EventPublisher).
- ❌ `QThread.terminate()` (use cancellation tokens).
- ❌ Long blocking work in event handlers (submit to WorkerPool via Gateway).
- ❌ Custom retry loops in UI (use Reliability via Communication / Services).
- ❌ Direct `time.sleep(N)` blocking calls in UI (non-blocking timers if needed).

### 21.13 Acceptance for threading / workers

Per architecture §21.13:
- [ ] Static check: zero `QThread.terminate()` calls.
- [ ] Static check: zero `time.sleep(N)` blocking calls in UI thread.
- [ ] Static check: zero `for attempt in range(...)` retry loops in UI.
- [ ] Test: long-running import → UI remains responsive (cancel button works, status visible).
- [ ] Test: BaseWindow close → workers drain within 10s.
- [ ] Test: worker thread direct widget mutation → static check fails (or test catches via thread assertion).

---

## 22. Error / Conflict / Offline Blueprint

> **Cross-references**: architecture §19 (error / conflict / offline), §19.1 (error mapping table), §19.6 (cert mismatch fail-closed), §19.16 (no offline writes), §19.18 (connection state indicator). Communication future §11 (auth) + §11.5 (cert pinning) + §15 (full_resync) + §21 (offline / degraded).

### 22.1 Error mapping table (UI implementation discipline)

Per architecture §19.1, every typed `ServiceError` subclass has a UI presentation. The table below restates architecture §19.1 with implementation hooks:

| Service error | UI presentation | Implementation surface |
|---------------|-----------------|------------------------|
| `ServiceInputInvalidError` | Field-level errors inline + form-level banner | `state.error.field_errors` populated; widget renders per-field error |
| `VersionConflictError` (OCC) | "Edited externally" + Reload / Discard options | `state.occ_conflict` populated; OCC dialog rendered (per §12.7) |
| `CaseNotFoundError` | "Case not found" message | DialogService.error |
| `RestoreWindowExpiredError` | "Restore window expired" message | DialogService.error |
| `AuthenticationError` | Re-auth prompt; "Please reconnect" | DialogService.warning + connection state update |
| `AuthorizationDeniedError` | "You don't have permission" | DialogService.warning |
| `BackupRequiredError` | "Backup unavailable; check disk space" + abort import | `state.error` with code='BACKUP_REQUIRED' (per §13.7) |
| `StaleSnapshotError` | "Schema changed; please re-analyze" | `state.error` with code='STALE_SNAPSHOT' (per §13.7) |
| `ImportFailedError` | "Import failed" + backup path + "Show details" | `state.error` + `state.backup_path` (per §13.11) |
| `CancellationError` | "Cancelled" message | `state.result = ImportResult.cancelled()` (per §13.11) |
| `DatabaseUnavailableError` | "Service degraded; please retry" + Retry-After honored | DialogService.warning + connection-lost-style indicator (mirrors `EventNames.COMMUNICATION_CONNECTION_LOST` UX; canonical name replaces legacy `'RPC_DISABLED'` per Cross-Cutting Blueprint §7.4 line 817) |
| `RetryBudgetExhaustedError` | "Operation failed after retries; please retry later" | DialogService.error |
| `CircuitOpenError` | "Service temporarily unavailable; please wait" | DialogService.warning |
| `TimeoutExhaustedError` | "Operation took too long" | DialogService.error |
| `RateLimitExceededError` | "Too many requests; please wait" + Retry-After | DialogService.warning |
| `BodyTooLargeError` | "File too large; use streaming endpoint" | DialogService.error |
| `JsonPathologyError` | "Request malformed" | DialogService.error |
| `EpochMismatchError` | Triggers full_resync (silent to user; UI re-fetches state) | per §22.10 |
| `CertificateMismatchError` | "Server cert changed; verify trust before continuing" — fail-closed | DialogService.error (modal); no auto-trust |
| `CommunicationUnavailableError` | "Server unreachable" | Connection status indicator + read-only mode |
| `JobNotFoundError` | "Job not found" | DialogService.warning |
| `ServerInitError` | "Server starting" — wait + retry | DialogService.info |
| `UnknownError` | "Internal error; contact support with correlation_id" | DialogService.error + correlation_id |

### 22.2 Validation errors

Per architecture §19.2:
- Inline field errors next to invalid field.
- Form-level banner summarizing.
- Submit button disabled while errors present.

### 22.3 Authorization errors

Per architecture §19.3:
- "You don't have permission" message.
- Hide / disable UI elements for unauthorized actions (proactive — read role from RoleProfile via Configuration).
- On 403 from backend: display message + log via Logging.

### 22.4 Authentication errors

Per architecture §19.4 + §19.5:
- "Please re-authenticate" prompt.
- Re-pair / re-enter token flow (FirstRunDialog re-opens for client mode).
- Event stream loop stops (preserved Batch 06 / Snake.md 3.13).

### 22.5 Token expired

Same as authentication error per architecture §19.5.

### 22.6 Certificate mismatch

Per architecture §19.6 + Communication §11.5 / §21.3:
- Fail-closed.
- "Server cert changed" modal.
- "Verify with admin" + "Re-pair" options.
- NO silent fallback (architecture §19.20 forbidden).

### 22.7 Server unavailable

Per architecture §19.7 + Communication §10.13:
- `EventNames.COMMUNICATION_CONNECTION_LOST` event (canonical lowercase `'communication.connection.lost'`; replaces legacy `'RPC_DISABLED'` per Cross-Cutting Blueprint §7.4 line 817) published by ApiClient.
- UI subscribes; displays "Server unreachable" indicator + alert banner.
- Mutation buttons disabled (read-only mode).

### 22.8 Communication timeout

Per architecture §19.8 + Cross-Cutting §12.1:
- Idempotent operations: Reliability retries.
- Non-idempotent: Reliability does NOT retry; UI displays timeout error.

### 22.9 OCC conflict

Per §12.7 above.

### 22.10 Full resync

Per architecture §19.14 + Communication §15:
- `full_resync` SSE event → UI invalidates caches + refetches authoritative state.
- Per-screen: clear local DTOs + call `gateway.list_X(filter, context)` for re-fetch.

### 22.11 Degraded mode / offline indicator

Per architecture §19.15 + §6 + Communication §21:
- Connection status indicator visible (per §10.6 MainWindow subscriptions).
- Read-only mode banner.
- Mutation buttons disabled.
- Reads cached briefly; invalidated on reconnect via events.

### 22.12 No offline writes

Per architecture §19.16 + Communication §21.7:
- All mutations require server.
- Fail-closed for mutations when disconnected.
- UI displays clear "Offline; mutations disabled" indicator.

### 22.13 Mutation fail-closed

Per architecture §19.17:
- ApiClient request fails with `CommunicationUnavailableError`.
- UI catches; displays error; user clicks "Retry" when reconnected.
- No mutation queue.

### 22.14 Connection state indicator

Per architecture §19.18:
- Status bar indicator: Connected (green) / Reconnecting (yellow) / Disconnected (red).
- Subscribed (via `EventNames.X` symbolic constants per Cross-Cutting §3.3 + §7.4.1) to `EventNames.COMMUNICATION_CONNECTION_LOST` (replaces legacy `'RPC_DISABLED'` per §7.4 line 817) / `EventNames.COMMUNICATION_CONNECTION_RESTORED` (replaces legacy `'RPC_ENABLED'` per §7.4 line 818) events.
- Subscribed to `EventNames.CIRCUIT_BREAKER_OPENED` / `EventNames.CIRCUIT_BREAKER_CLOSED` events.

### 22.15 Dead-letter / admin errors

Per architecture §19.13 + §17.x:
- Dead-letter inspect → display per-entry with retry button (admin UI if exposed).
- Manual retry → `gateway.force_retry_dead_letter(case_id, context)`.

### 22.16 Visual preservation

Per architecture §19.19 + §2:
- Error messages + connection indicators preserved (or improved per user approval per §8.8).

### 22.17 Forbidden in error / conflict / offline

Per architecture §19.20:
- ❌ Silent error swallowing.
- ❌ Auto-retry on `AuthenticationError` / `VersionConflictError` (deterministic; no retry).
- ❌ Auto-trust on `CertificateMismatchError` (fail-closed).
- ❌ Offline mutation queue (NOT first-impl).
- ❌ Generic error message hiding details (always include correlation_id for support).

### 22.18 Acceptance for error / conflict / offline

Per architecture §19.21:
- [ ] Per typed error in §22.1 table: integration test verifying UI presentation.
- [ ] Test: server unreachable → `EventNames.COMMUNICATION_CONNECTION_LOST` event (canonical name; replaces legacy `'RPC_DISABLED'` per §7.4 line 817) → UI shows "Disconnected" + mutations disabled.
- [ ] Test: cert mismatch → "Server cert changed" modal; no auto-trust.
- [ ] Test: token expired → re-auth prompt; event stream stops.
- [ ] Test: OCC conflict → "Edited externally" + reload option.
- [ ] Test: `full_resync` event → caches invalidated; state re-fetched.
- [ ] Test: mutation while disconnected → fail-closed (no offline queue).

---

## 23. Theme / Styles Blueprint

> **Cross-references**: architecture §22 (theme / styles / visual tokens), §22.2 (theme tokens consolidation), §22.4 (per-machine persistence), §29.4 (visual change detection). Configuration future (local_settings for per-machine theme persistence). Manifest §4.7 (i18n / theme alignment).

### 23.1 Current state

- `Code/ui/theme.py` — token definitions.
- `Code/ui/redesign/styles.py` — token definitions (duplicate per architecture §3.7 + §22.2).
- `.qss` files alongside.
- Inline `setStyleSheet(...)` calls in some windows duplicate `.qss` files.

### 23.2 Target state

```
ui/theme/
  __init__.py
  tokens.py                # Single source of truth (consolidated)
  styles.py                # QSS templates referencing tokens
  qss/
    light.qss
    dark.qss
```

### 23.3 Theme tokens preserved

Per architecture §22.1 + §22.2:
- Theme palette identical (colors, opacity, gradients).
- Shape tokens identical (corner radius, padding, spacing).
- Font tokens identical.
- Animation curves / durations identical.

### 23.4 Theme tokens consolidation

Per architecture §22.2:
- `theme.py` + `redesign/styles.py` consolidated into `ui/theme/tokens.py`.
- All values byte-equivalent OR semantically-equivalent.
- A diff tool (committed in CI) compares baselines (per §8.3).
- After consolidation, original files deleted (per §28 migration sequencing).

### 23.5 Styles ownership

Per architecture §22.3:
- `ui/theme/tokens.py`: design tokens (colors, sizes, durations).
- `ui/theme/styles.py`: QSS templates referencing tokens.
- `ui/theme/qss/`: `.qss` files for light + dark themes.

### 23.6 Per-machine visual preference persistence

Per architecture §22.4 + §16.4 + Configuration future:
- Theme selection (light / dark): per-machine (NOT shared via DB).
- Stored via Configuration's `local_settings` mechanism (Configuration owns; UI consumes via Gateway).

### 23.7 No visual redesign

Per architecture §22.5 + §2.5:
- Any visual change requires SEPARATE explicit user approval (per §8.8).

### 23.8 No new design system

Per architecture §22.6:
- No Material Design adoption.
- No Fluent Design adoption.
- No new framework theme (e.g., qt-material).
- Current Glassmorphism Light aesthetic preserved.

### 23.9 Components reuse same styles

Per architecture §22.7:
- Extracted components (StatCardsWidget, BackgroundWidget, etc.) import from `ui/theme/tokens.py`.
- QSS templates reused.
- No inline `setStyleSheet(...)` divergence (single source of truth).

### 23.10 Acceptance for theme / styles

Per architecture §22.8:
- [ ] Visual regression: per-screen pixel-equivalent before/after refactor (per §8.2).
- [ ] Static check: zero hardcoded color values outside `ui/theme/tokens.py`.
- [ ] Static check: zero new `setStyleSheet(...)` calls outside theme/styles modules.
- [ ] Static check: no new theme files created without explicit approval.
- [ ] Test: theme selection persisted per-machine (NOT in shared DB).
- [ ] Manual visual checklist: every major screen looks identical to current.

---

## 24. Component Migration Matrix

> **Cross-references**: architecture §24 (component ownership decisions), §3.2 (weaknesses to remove), §3.3 (historical bugs to remember).

### 24.1 Per-component migration status

| Component | Current location / state | Future location | Migration steps | Risk | Acceptance |
|-----------|--------------------------|-----------------|-----------------|------|------------|
| **MainWindow** | `Code/ui/main_window.py` (2,891 lines) | `ui/windows/main_window/main_window.py` (≤ 500) + extracted children | Extract `_StatCard` → `stat_cards/`. Extract `_BackgroundWidget` → `background/`. Extract layout composition. Replace direct repo / database / event_bus calls with Gateway via shell_actions. Replace `_RemoteModule` plumbing with Gateway. | Re-monolithization | Static ≤ 500 lines warning; visual regression preserved; static check zero forbidden imports |
| **TableWidget / TableCard** | `Code/ui/table_widget.py` (1,879 lines) | `ui/windows/cases_screen/{table_widget.py, table_card.py, ...}` | Visual preserved (paintEvent + QRadialGradient). Data via Gateway. State via CasesScreenState. Cell-edit OCC prompt added. | Cell editing race | Visual regression; cell edit + concurrent update event → reload prompt |
| **RecordForm** | `Code/ui/record_form.py` (1,176 lines) | `ui/windows/record_form/` | Visual preserved. Data via Gateway. Validation via BL through Application Service. OCC visible. | Validation duplication | Static check zero Repository / BL imports; OCC test passes |
| **ImportWindow** | `Code/ui/import_window.py` (2,537 lines) | `ui/windows/import_window/` | Visual preserved. Orchestration via ImportApplicationService through Gateway. | Atomicity assumed by UI | Static check zero `import_writer` / `import_validator` imports; F-039 / F-017 / CR-01 tests pass |
| **ImportIssueInspector** | `Code/ui/import_issue_inspector.py` (1,403 lines) | `ui/windows/import_window/inspector/` | Visual preserved. Data via Gateway (ImportReport.fixable_items). | Multi-correction undo missing (current §4.7) | Visual regression; multi-correction flow tested |
| **DetailWindow** | Clean (current 16) | `ui/windows/detail_window/` | Preserve as-is; consume CaseDetail via Gateway. | Low | Visual regression |
| **Sidebar (SidebarDrawer)** | Current 17 | `ui/windows/cases_screen/sidebar_drawer.py` | Preserve visual + behavior; data via MainWindow state. | Low | Visual regression |
| **FilterPopup** | Current 18 | `ui/windows/cases_screen/filter_popup.py` | Preserve visual; distinct values via Gateway query. | Slow query no spinner | Visual regression; loading indicator added (gated visual change) |
| **UndoToast** | Current 06 (clean) | `ui/windows/undo_toast/undo_toast.py` | Preserve as-is; queue / dedup improvement (gated visual change). | Toast overlap | Visual regression; queue dedup test (after gated approval) |
| **DialogService** | Current 03 (clean) | `ui/windows/base/dialog_service.py` | Preserve as-is. | Low | Liveness guard test |
| **Theme / Styles** | Two files (`theme.py` + `redesign/styles.py`) | `ui/theme/tokens.py` + `ui/theme/styles.py` + `ui/theme/qss/` | Consolidate. Values byte-equivalent. | Visual divergence | Visual regression; static check on color usage |
| **Tray** | `Code/modules/tray.py` | `ui/tray/tray.py` (per Manifest §4.16) | Move file. Update imports. Subscribe to events via Gateway. | None (file move) | Visual regression; tray location verified by static check |
| **SettingsWindow** | `Code/ui/settings_window.py` (1,484 lines) | `ui/windows/settings_window/` | Visual preserved. Data via Gateway SettingsView. Secret inputs via SecretProvider boundary. | Engine lifecycle moved | Static check zero direct config imports; secret input test |
| **HistoryWindow** | Current 08 (clean read-only) | `ui/windows/history_window/` | Preserve. Data via Gateway. Pagination added (gated visual change). | Pagination missing | Visual regression; pagination test (after gated approval) |
| **StatusManager** | Current 09 (clean) | `ui/windows/status_manager/` | Preserve. Data via Gateway. FK protection via Application Service. | None | Visual regression; FK delete test |
| **FirstRunDialog** | Current 10 (1,117 lines) | `ui/windows/first_run/` | Visual preserved. Storage via Gateway → SecretProvider. Pairing via Communication. F-012 SMB invariant preserved. | Refactor risk | Visual regression; pairing test; F-012 test |
| **Event subscriptions** | Direct `event_bus` imports | Inject `EventSubscriber` via Gateway; auto-unsubscribe on close (BaseWindow) | Replace direct `event_bus` calls with `gateway.subscribe_events`. | Memory leaks | No memory leak test; subscription auto-release test |
| **Worker / progress UI** | BaseWindow `wait_for_owned_workers` mixin | Preserved; cancel via CancelToken; bounded drain | Wire CancelToken. Wire ProgressMarshaller. | Worker leak | Bounded drain test; cancel test |
| **NotificationDisplayAdapter** | `Code/modules/notifier.py` in Services-side; imports PyQt | UI implements port; Services dispatcher invokes; zero PyQt in Services | Move PyQt-importing code to `ui/adapters/notification_display.py`. Services dispatcher becomes a port consumer. | Adapter contract drift | Static check zero PyQt in `services/`; notification test |
| **NotificationDisplayCoordinator** | NEW for §14.8.B client/server flow | `ui/adapters/notification_display_coordinator.py` | Subscribe to `notification.display_requested`. Invoke local adapter. Report delivery via Gateway. | Cross-process flow not implemented | §14.8.C deferred behavior banner (gated visual change); §14.8.B tests |
| **UiServiceGateway** | NEW (per architecture §7) | `ui/contracts/ui_service_gateway.py` + `ui/adapters/{client_gateway, standalone_gateway}.py` | Define Protocol. Implement both. | Gateway sprawl (god object) | Per-method coverage; mode-swap test |
| **Presentation state objects** | None (state in widgets) | `ui/state/<screen>_state.py` + `ui/actions/<screen>_actions.py` | Define per-screen state + actions modules. | Coupling regression | Test outside Qt |
| **Compatibility shim** | NEW (migration only) | `ui/compatibility/legacy_remote_module.py` + `ui/compatibility/legacy_proxy_install.py` | Implement minimal shim during migration. | Permanent legacy retention | Removal-gate static check; per Communication §11.2 |

### 24.2 Acceptance for component migration

Per architecture §24.2:
- [ ] Per row in §24.1: documented ownership + visual regression + static check test.
- [ ] Per §3 module layout: components grouped per package.
- [ ] No partial migration: each component completes both code-move AND test-coverage in the same step.

---

## 25. UI Boundary Mapping (Action → Gateway → Backend)

> **Cross-references**: architecture §23 (UI boundary with Services / Communication), §23.1 (per-action mapping table), §23.2 (forbidden direct dependencies). Services & Jobs future §6 (Application Services). Communication future §10 (ApiClient).

### 25.1 Per-action mapping table

This table is the implementation surface of architecture §23.1. Each row is a UI action that MUST be implementable end-to-end via Gateway only.

| UI action | UI component | Gateway method | Client mode backend | Standalone backend | Result / event | Forbidden direct dependency |
|-----------|--------------|----------------|---------------------|---------------------|----------------|------------------------------|
| Create case | RecordForm submit | `gateway.create_case(input, context)` | `ApiClient.create_case` → server `/api/v1/cases` POST → `CaseApplicationService.create_case` | `CaseApplicationService.create_case` | `CreateCaseResult` + `cases.added` post-commit | `from modules import cases_db / case_service` |
| Update case | RecordForm submit | `gateway.update_case(input, context)` | `ApiClient.update_case` | `CaseApplicationService.update_case` | `UpdateCaseResult` + `cases.updated` | Same |
| Delete / Restore case | TableWidget right-click + UndoToast | `gateway.soft_delete_case` / `gateway.restore_case` | `ApiClient` | `CaseApplicationService` | `DeleteResult` / `RestoreResult` + `cases.soft_deleted` / `cases.restored` | `cases_db.soft_delete` direct |
| List / Search cases | CasesScreen / TableWidget refresh | `gateway.list_cases` / `gateway.search_cases` | `ApiClient.list_cases` → server `/api/v1/cases` GET | `CaseQueryService.list_cases` | `CaseListResult` (typed DTOs with status enriched by BL) | `cases_db.get_filtered(...)` direct |
| Find duplicates for form | RecordForm typing | `gateway.find_duplicates_for_form(key, context)` | `ApiClient.find_duplicates_for_form` | `CaseQueryService.find_duplicates_for_form` | `tuple[CaseDTO, ...]` | BL.compute_dedup_key direct |
| Import analyze | ImportWindow | `gateway.analyze_import(input, context)` | `ApiClient.analyze_import` → server `/api/v1/import/analyze` | `ImportApplicationService.analyze_import` | `ImportReport` (with fixable_items + warnings) | `from modules import import_validator / excel_importer` |
| Import commit | ImportWindow commit button | `gateway.commit_import(report, options, context, cancel, progress)` | `ApiClient.commit_import` → server `/api/v1/import/commit` (returns job_id) → poll status | `ImportApplicationService.commit_import` (sync with progress) | `ImportResult` + `import.completed` post-commit | `from modules import import_writer; import_writer.write(...)` |
| Export | ExportDialog | `gateway.export_excel` / `gateway.export_ical` | `ApiClient.export_X` → server (returns job_id) → download result | `ExportApplicationService.export_X` (sync) | `ExportResult` + `export.completed` event | `from modules import excel_exporter / ical_exporter` |
| Run notification cycle | MainWindow manual trigger | `gateway.run_manual_cycle(context)` | `ApiClient.run_manual_cycle` → server `/api/v1/cycle/run` | `NotificationCycleService.run_manual_cycle` | `CycleResult` + `cycle.completed` | `from modules import logic; logic.run_check_cycle(...)` |
| Report notification delivery (client only) | NotificationDisplayCoordinator | `gateway.report_notification_delivery(request_id, result, context)` | `ApiClient.report_notification_delivery` | (no-op; dispatcher already marked delivered) | `None` | UI marking delivered directly |
| View history | HistoryWindow | `gateway.list_history(filter, context)` | `ApiClient.list_history` | `HistoryQueryService.list_history` | `HistoryListResult` | `from modules import history_db` |
| Manage status | StatusManagerWindow | `gateway.list_statuses` / `create_status` / `delete_status` | Same | Same | `StatusOption` + status events | `from modules import status_db` |
| Settings read / update | SettingsWindow | `gateway.get_settings_view` / `gateway.update_settings` | Same | Same | `SettingsView` + `settings.changed` post-commit | `from utils import app_config / settings_db / setting_keys` |
| Upload / download attachment | RecordForm file picker / detail view | `gateway.upload_file` / `gateway.download_file` | `ApiClient.upload_file` (multipart) / `ApiClient.download_file` | `UploadStagingService.stage_for_upload` / FileService download | `StagedPath` / file bytes | `from modules import file_manager / upload_staging` |
| Cancel job | ProgressDialog cancel button | `gateway.cancel_job(job_id, context)` | `ApiClient.cancel_job` → server `/api/v1/jobs/{id}/cancel` | WorkerPool cancel via Application Service | `CancelResult` | `QThread.terminate()` |
| Refresh table | MainWindow refresh button OR auto-refresh on event | `gateway.list_cases(filter, context)` | Same as List cases | Same | Same | Same |
| Show notification (in-process) | NotificationDisplayAdapter (UI implements) | (called by NotificationDispatcher port via Services dispatcher) | Standalone: NotificationCycleService → Dispatcher → NotificationDisplayAdapter (UI). Client/server: server publishes event → client coordinator → local adapter | Same standalone | `NotificationDispatchResult` | Services importing PyQt; direct `notifier.show` from outside adapter |
| Handle SSE case update | TableWidget event subscriber | (subscribed via `gateway.subscribe_events`) | Communication EventStreamClient → local Eventing → UI subscriber | Local Eventing primitive | UI calls `actions.request_refresh()` per event | `from utils import event_bus; event_bus.publish` direct |
| Handle token expired | ApiClient auth → `AuthenticationError` | (Gateway propagates `AuthenticationError`) | ApiClient stops loop; UI shows re-auth prompt | (N/A — standalone has no auth flow) | UI re-auth flow | UI bypassing auth check |
| Schema mutation (admin only) | (REMOVED from UI flows; admin operation) | (NOT exposed via Gateway by default; admin tool only) | (N/A — admin out-of-band) | (N/A) | (N/A) | `column_meta_db.add_column / set_essential_role / delete_column` from UI |
| Engine maintenance (backup / restore) | (Maintenance via SettingsWindow → admin button OR removed) | `gateway.X_maintenance(...)` (specific methods if exposed) → Application Service | Same | `MaintenanceService.X` | Per-operation result + events | `database.close_all()` / `database.restore_from_backup()` direct |
| LAN discover | FirstRunDialog discovery panel | `gateway.discover_servers()` | Communication's discovery module | (N/A; raises in standalone) | `tuple[ServerInfo, ...]` | UDP socket direct |
| Pair with server | FirstRunDialog pairing step | `gateway.pair_with_server(invite_uri)` | Communication's pairing module | (N/A; raises in standalone) | `PairResult` | URI parse direct in UI |

### 25.2 Forbidden direct dependencies (consolidated, restated from architecture §23.2)

UI MUST NOT import:
- ❌ `modules.cases_db` / `modules.history_db` / `modules.column_meta_db` / `modules.settings_db` / `modules.status_db` / `modules.mapping_db` (any Repository).
- ❌ `modules.case_service` / `modules.import_writer` / `modules.import_validator` / `modules.excel_importer` / `modules.excel_exporter` / `modules.ical_exporter` (use Gateway).
- ❌ `modules.file_manager` / `modules.upload_staging` (use Gateway).
- ❌ `modules.database` (Engine — use Gateway).
- ❌ `modules.logic` (BL — use Gateway).
- ❌ `business_logic.X` direct (use Gateway).
- ❌ `server.rpc_app` (Communication is the boundary).
- ❌ `utils.app_config` / `utils.settings_db` / `utils.setting_keys` / `utils.local_settings` / `utils.secret_store` (Configuration owns; UI consumes via Gateway / SettingsView).
- ❌ `utils.event_bus` direct calls (use injected `EventPublisher` / `EventSubscriber` via Gateway).
- ❌ `utils.circuit_breaker` (Reliability primitive owns; UI subscribes to events).
- ❌ `_RemoteModule` instances OR sys.modules manipulation.

### 25.3 Acceptance for UI boundary

Per architecture §23.3:
- [ ] Per §25.1 mapping table: each UI action has corresponding Gateway method + integration test on both modes.
- [ ] Static check: zero direct Repository / BL / Database / Configuration / event_bus / Reliability imports in UI.
- [ ] Test: same UI action produces same outcome in client + standalone modes (Gateway swap).

---

## 26. Static / CI Enforcement Blueprint

> **Cross-references**: architecture §29 (static / CI enforcement), §29.1 (forbidden patterns), §29.2 (module size), §29.3 (boundary import enforcement), §29.4 (visual change detection), §29.5 (ContextVar discipline). Communication future §27.6 (ContextVar discipline cross-reference).

### 26.1 Forbidden patterns (CI greps fail build)

Per architecture §29.1, the following patterns MUST fail CI when found in any UI module:

| Pattern | Where | Reason | Tool |
|---------|-------|--------|------|
| `from modules import cases_db` | Any UI module | Repository import | ruff custom rule + grep |
| `from modules import history_db` | Any UI module | Same | Same |
| `from modules import column_meta_db` | Any UI module | Same | Same |
| `from modules import settings_db` | Any UI module | Same | Same |
| `from modules import status_db` | Any UI module | Same | Same |
| `from modules import mapping_db` | Any UI module | Same | Same |
| `from modules import file_manager` | Any UI module | Same; use Gateway | Same |
| `from modules import upload_staging` | Any UI module | Same | Same |
| `from modules import case_service` | Any UI module | Use Gateway | Same |
| `from modules import import_writer / import_validator / excel_importer / excel_exporter / ical_exporter` | Any UI module | Use Gateway | Same |
| `from modules import logic` | Any UI module | BL via Gateway / Application Service | Same |
| `from modules.database` | Any UI module | Engine direct; use Gateway | Same |
| `database.get_connection()` | Any UI module | Same | grep |
| `database.close_all()` / `database.restore_from_backup()` / `database.reopen()` | Any UI module | Engine lifecycle moved out of UI | grep |
| `column_meta_db.add_column / set_essential_role / delete_column` | Any UI module | Schema mutation REMOVED from UI | grep |
| `business_logic.X` direct call | Any UI module | BL composed by Application Service | grep + AST |
| `from server import rpc_app` | Any UI module | Communication is the boundary | grep |
| `class _RemoteModule:` | Any UI module | Manifest §6 anti-pattern; allowed only in `compatibility/legacy_remote_module.py` | grep + path allowlist |
| `sys.modules['modules.` | Any UI module | sys.modules mutation; allowed only in `compatibility/legacy_proxy_install.py` | grep + path allowlist |
| `from utils import app_config` | Any UI module | Configuration boundary | grep |
| `from utils import settings_db` | Any UI module | Configuration boundary | grep |
| `from utils import setting_keys` | Any UI module | Configuration boundary | grep |
| `from utils import local_settings` | Any UI module | Configuration boundary | grep |
| `from utils import secret_store` | Any UI module | SecretProvider boundary | grep |
| `from utils import event_bus` direct call | UI widgets / screens | Use injected EventPublisher / EventSubscriber via Gateway | grep |
| `event_bus.publish('` raw string | UI widgets | Use typed Eventing primitive | grep |
| `from utils import circuit_breaker` direct | UI | Reliability primitive boundary | grep |
| `for attempt in range(` retry loops | UI | Reliability primitive boundary | AST |
| `time.sleep(N)` blocking call | UI thread | Non-blocking timers if needed | AST |
| `QThread.terminate()` | UI | Cancellation tokens (cooperative) | grep |
| `from PyQt6` in `services/` package | Services & Jobs modules | UI / Services boundary | grep |
| `from PyQt6` in `ui/state/` | UI state modules | State is Qt-independent | grep |
| `from PyQt6` in `ui/actions/` | UI actions modules | Actions are Qt-independent | grep |
| `from PyQt6` in `ui/contracts/` | UI contracts | Contracts are Qt-independent | grep |
| Worker thread direct widget mutation | UI | Use Eventing primitive marshaller | runtime check (test asserts) |
| New `theme_*` / `style_*` files | UI | Visual changes require approval | path allowlist |
| `setStyleSheet(...)` outside theme/styles modules | UI | Single source of truth for QSS | AST + path allowlist |
| Hardcoded color values outside `ui/theme/tokens.py` | UI | Theme tokens source of truth | regex |

### 26.2 Module size enforcement

Per architecture §29.2:
- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Forces decomposition (replaces 7 monolithic windows ~12,500 lines).
- Implementation: `ruff` configured with `max-lines` per-file, OR a custom CI script.

### 26.3 Boundary import enforcement

Per architecture §29.3:
- `ui/screens/*` does NOT import `modules/` (Repository) directly.
- `ui/widgets/*` does NOT import Application Service directly (use injected Gateway).
- `ui/state/*` does NOT import PyQt6 (state is Qt-independent).
- `ui/actions/*` does NOT import PyQt6 (actions are Qt-independent).
- `services/*` does NOT import `ui/` or PyQt6.
- Implementation: `import-linter` config OR custom AST checker.

### 26.4 Visual change detection

Per architecture §29.4:
- CI checks: no new theme files committed without approval marker.
- CI checks: no `setStyleSheet(...)` calls outside theme/styles modules.
- CI checks: no hardcoded color hex values outside `ui/theme/tokens.py`.
- Manual checklist: visual regression screenshots reviewed before merge.

### 26.5 ContextVar discipline

Per architecture §29.5 + Communication future §27.6:
- ContextVar **writes** restricted to Communication boundary middleware + Logging adapter.
- ContextVar **reads** outside boundary middleware + Logging adapter ⇒ flagged migration-only with required removal-gate annotation.
- UI uses explicit `IdentityContext` parameter (NEVER reads ContextVars for identity / authorization decisions).

### 26.6 Compatibility shim removal gate

Per §3.5 above:
- `ui/compatibility/` files MUST be deleted once the new ApiClient + UiServiceGateway flow is wired AND every UI screen uses Gateway only.
- CI runs `removal-gate-check`:
  - If any non-`compatibility/` file references `_RemoteModule` or `sys.modules['modules.`: build fails.
  - If `compatibility/` exists AND condition above is met: build emits a removal warning; merge requires explicit acknowledgment.

### 26.7 Implementation order

1. Build the static check infrastructure FIRST (architecture §28.3).
2. Each new UI module passes static checks before its tests.
3. Static checks added per migration step prevent regression.

### 26.8 Acceptance for static / CI enforcement

Per architecture §29.6:
- [ ] All §26.1 forbidden patterns covered by ruff custom rules + import-linter config + custom AST checker.
- [ ] CI fails build on any forbidden pattern.
- [ ] Module size warnings + failures enforced.
- [ ] Visual change detection active.
- [ ] Cross-package import graph enforced.
- [ ] Compatibility shim removal gate enforced.

---

## 27. Testing Blueprint

> **Cross-references**: architecture §28 (testing blueprint), §28.1 (test categories), §28.2 (test infrastructure), §28.3 (test order). Plus per-component acceptance tests (each §10–§23 above lists tests).

### 27.1 Test categories

Per architecture §28.1:

| Category | Description | Where |
|----------|-------------|-------|
| **Unit** | Pure state / actions logic outside Qt | `tests/unit/ui/` |
| **UI smoke** | Window opens + closes + renders expected widgets | `tests/ui_smoke/` |
| **Visual regression / manual checklist** | Per-screen pixel comparison before/after | `tests/visual_regression_checklist/` (manual) |
| **Contract tests with UiServiceGateway fake** | Same screen test against MockGateway proves Gateway interface stable | `tests/contract/ui/` |
| **Eventing tests** | Subscribe + publish + receive + unsubscribe on close | `tests/eventing/ui/` |
| **Threading tests** | Worker drain, cancel, no-terminate, marshalling | `tests/threading/ui/` |
| **Failure-injection** | Destroyed widget, server unreachable, cert mismatch, token expired | `tests/failure_injection/ui/` |
| **Client / server integration smoke** | Both modes pass same UI smoke tests | `tests/integration/ui/` |

### 27.2 Test infrastructure

Per architecture §28.2:
- **MockGateway** (test-only `UiServiceGateway` implementation): records calls, returns configurable results.
- **FakeEventPublisher / FakeEventSubscriber**: records + replays events.
- **TestClockProvider** + **Test cancel/progress callbacks**.
- **Visual regression checklist**: manual screenshots committed in repo for comparison.

```
# tests/contract/ui/mock_gateway.py
class MockGateway:
    """Test-only UiServiceGateway implementation."""

    def __init__(self):
        self.create_case_calls: list[tuple[CreateCaseInput, IdentityContext]] = []
        self.list_cases_result: CaseListResult = CaseListResult.empty()
        # ... per method

    def create_case(self, input, context) -> CreateCaseResult:
        self.create_case_calls.append((input, context))
        return CreateCaseResult(...)
    # ... per method
```

### 27.3 Test order recommendation

Per architecture §28.3:
1. Static / CI checks first (cheapest; prevent boundary violations).
2. Unit tests for state / actions (Qt-independent).
3. Contract tests for Gateway implementations.
4. UI smoke tests (window + widget rendering).
5. Visual regression manual checklist (before/after refactor).
6. Integration tests with MockGateway (full screen flows).
7. Eventing + threading tests.
8. Failure-injection tests.
9. End-to-end client + standalone smoke tests.

### 27.4 Per-guarantee test matrix

Per architecture §28 (high-level table):

| Guarantee | Test Type | What it proves |
|-----------|-----------|----------------|
| No repository imports in UI | Static / CI grep | Architectural boundary enforced |
| No database imports in UI | Static / CI grep | Same |
| No `_RemoteModule` use | Static / CI grep | Manifest §6 anti-pattern eliminated |
| No raw config / secret imports in UI | Static / CI grep | Configuration boundary enforced |
| No BL direct imports in UI | Static / CI grep | BL boundary enforced |
| No `event_bus` direct imports in widgets | Static / CI grep | Eventing primitive boundary |
| MainWindow renders same structure | UI smoke + visual regression | Visual preservation |
| Theme tokens unchanged | Token byte-equivalence test | Visual preservation |
| TableWidget visual behavior preserved | Visual regression checklist | Visual preservation |
| RecordForm OCC conflict display | Integration | OCC visible (current §1.3 preserved) |
| Destructive delete default = No | Unit (dialog test) | Snake.md 5.5 preserved |
| UndoToast restore action | Integration | Restore via Gateway works |
| ImportIssueInspector behavior | Integration | Inspector UX preserved |
| Import progress / cancel | Integration + concurrency | Long-running non-blocking |
| Notification display adapter main-thread | Integration | F-001 + G-7 preserved at adapter |
| Event unsubscribe on close | Integration | BaseWindow auto-cleanup |
| Destroyed widget event ignored safely | Failure-injection | _safe_dispatch guard preserved |
| SSE event refresh coalesced | Concurrency | Debounce per §20.6 |
| Server unavailable UI state | Integration | `EventNames.COMMUNICATION_CONNECTION_LOST` event handling (canonical name; replaces legacy `'RPC_DISABLED'` per Cross-Cutting Blueprint §7.4 line 817) |
| Token expired UI state | Integration | Re-auth prompt |
| Cert mismatch UI state | Integration + security | Fail-closed; no auto-trust |
| Settings dynamic generation | UI smoke | Per Configuration metadata |
| History read-only | UI smoke | No edit / delete on audit rows |
| Status FK delete protection | Integration | Application Service blocks; UI displays |
| Bulk operations atomic display | Integration | All-or-nothing UX |
| CASE_RESTORED ≠ CASE_ADDED | Integration | Distinct event handling |
| F-039 suspicious date | Integration | User confirmation prompt |
| F-017 schema change during import | Integration | Re-analyze prompt |
| F-012 SMB invariant | Security | Validated host only |
| NotificationDisplayAdapter implements port | Contract | Services dispatch via port |
| UiServiceGateway: same UI works on both backends | Contract | Mode-independent code path |
| Worker drain bounded, no terminate | Concurrency | Snake.md 5.7 preserved |
| Audit failure → rollback display | Integration | BUG-02 / BUG-03 preserved |
| Per-machine theme | Integration | NOT shared via DB |
| First-run role change restart prompt | Integration | Preserved |
| Long-running import does NOT block UI thread | Concurrency | Cancel button responsive |

### 27.5 Acceptance for testing blueprint

- [ ] Test categories §27.1 each have at least one test file scaffolded.
- [ ] MockGateway committed at `tests/contract/ui/mock_gateway.py`.
- [ ] Per-guarantee test matrix (§27.4) tracked as a checklist; each row has at least one passing test before its corresponding migration step lands.
- [ ] CI runs static checks first (§27.3 step 1); failure short-circuits the rest of the pipeline.

---

## 28. Migration Sequencing

> **Cross-references**: architecture §32.6 (coding can start after Blueprint approval); §32.6 blocked features list. Manifest §4.3 R5-4 (lifecycle / boot ordering). Communication future §11.2 (legacy `_RemoteModule` shim with removal gate). user's stored memory: ui/ frozen, ui/redesign/ for new screens.

### 28.1 Migration principles

1. **One screen at a time**. Don't try to refactor the entire UI in one commit.
2. **Visual preservation per step**. Each step ends with a visual regression checklist comparison; deviation = revert.
3. **Static checks per step**. Each step adds CI rules for the migrated component; later steps inherit enforcement.
4. **Tests per step**. Per-component acceptance tests (§§10–23) pass before next step starts.
5. **Backing implementation continuity**. Per architecture §31.9: legacy paths gated behind removal markers; new code uses Gateway.
6. **Removal gates**. Per Communication §11.2 + §3.5 above: `compatibility/` retired once condition met.

### 28.2 Step order (high-level)

| Step | Component / change | Depends on | Visual change? |
|------|--------------------|------------|----------------|
| 0 | Build static check infrastructure | none | No |
| 1 | Create `ui/contracts/`, `ui/state/`, `ui/actions/` skeletons | Step 0 | No |
| 2 | Define `UiServiceGateway` Protocol + MockGateway test fixture | Step 1 | No |
| 3 | Implement `StandaloneGateway` (delegates to existing Application Services that already exist OR scaffolds) | Step 2 + Services future Application Service surface | No |
| 4 | Implement `ClientGateway` skeleton (delegates to ApiClient — may raise NotImplementedError until Communication §10 lands) | Step 2 + Communication future ApiClient | No |
| 5 | Build base infrastructure: `ui/windows/base/{base_window, dialog_service, subscription_tracker, window_close_mixin}.py` | Step 1 | No |
| 6 | Move `tray.py` from `modules/` to `ui/tray/`. Update imports. | Step 5 | No |
| 7 | Consolidate theme tokens into `ui/theme/tokens.py` + `ui/theme/styles.py` | Step 1 | Token byte-equivalent (no visual change) |
| 8 | Migrate UndoToast + DialogService (clean components first) | Steps 5 + 7 | No (preserve visual identity) |
| 9 | Migrate StatusManager (smaller scope) | Steps 3 + 5 + 7 | No |
| 10 | Migrate HistoryWindow | Steps 3 + 5 + 7 | No (pagination is gated visual change — separate step) |
| 11 | Migrate FilterPopup + SidebarDrawer | Steps 3 + 5 + 7 | No |
| 12 | Migrate TableWidget / TableCard (cell-edit OCC prompt is gated visual change) | Steps 3 + 5 + 7 + 11 | Visual identity preserved |
| 13 | Migrate CasesScreen (composes table + sidebar + filter) | Step 12 | No |
| 14 | Migrate RecordForm | Steps 3 + 5 + 7 + 13 | No |
| 15 | Migrate SettingsWindow | Steps 3 + 5 + 7 | No |
| 16 | Migrate FirstRunDialog | Steps 3 + 4 + 5 + 7 + Communication future pairing module | No |
| 17 | Migrate NotificationDisplayAdapter (UI side of Services port) | Steps 3 + 5 + 7 + Services future §9 port | No |
| 18 | Implement NotificationDisplayCoordinator (§14.8.B client/server flow) — only if cross-process flow ready | Step 17 + Communication future §14 SSE + Services & Jobs future §6.6 NotificationCycleService cross-process emitter | Banner only if §14.8.C deferred (gated visual change) |
| 19 | Migrate ImportIssueInspector | Steps 3 + 5 + 7 | No |
| 20 | Migrate ImportWindow | Steps 3 + 5 + 7 + 19 + Services future ImportApplicationService | No |
| 21 | Migrate ExportDialog | Steps 3 + 5 + 7 + Services future ExportApplicationService | No |
| 22 | Migrate MainWindow shell (last; depends on all sub-screens) | Steps 8–21 | No |
| 23 | Wire `compatibility/legacy_remote_module.py` removal gate; verify zero references outside `compatibility/` | Step 22 | No |
| 24 | Delete `compatibility/` (gate met) | Step 23 | No |
| 25 | Decommission old `theme.py` + `redesign/styles.py` | Step 7 + all migrations using new theme | No |

Each step is its own commit (or sequence of commits) with passing CI.

### 28.3 Frozen `ui/` discipline

Per user's stored memory (`project_trademark_ui_freeze.md`): `ui/` is frozen; new code goes to `ui/redesign/`. Migration steps:
- Step 1 onwards: new modules created under `ui/redesign/<package>/` mirroring the §3.1 tree shape.
- `tests/test_ui_frozen.py` allowlist updated PER STEP to add the new files (one allowlist update per migration step commit).
- Old `ui/<file>.py` files remain frozen until their replacement is wired AND visual regression passes.
- Once a screen is fully migrated, the old `ui/<file>.py` is deleted in the same commit that updates the allowlist to drop it.

When this blueprint says `ui/state/` etc., the actual implementation path during migration is `ui/redesign/state/` until the migration completes. The architectural shape and discipline are unchanged.

### 28.4 Cross-process notification flow timing

Per architecture §14.8.B / §14.8.C + Open Question §31:
- **First release** (this implementation cycle): if §14.8.B cross-process flow is NOT implemented, the deferred behavior (§14.8.C) is REQUIRED.
- The deferred banner is the user-visible indicator (gated visual change requiring explicit approval per §8.8).
- Open Question §31.x tracks the implementation requirement for §14.8.B.

### 28.5 Lifecycle ordering

Per Manifest §4.3 R5-4 + architecture §31.8:
- UI does NOT decide boot ordering.
- Lifecycle (separate future) decides when to construct Gateway / open MainWindow / run wizard.
- This blueprint defines the construction *shape* (per §10.5); Lifecycle decides *when*.

### 28.6 Backing implementation continuity

Per architecture §31.9 + §32.6:
- Coding can start after Blueprint approval for **local / single-process scope** using Gateway with backing implementation continuity.
- Current `cases_db` etc. can remain in-process for standalone mode initially via `StandaloneGateway` adapter that delegates to **transitional Application Services** — these Application Services may, during migration, internally call existing repository functions; that's a Services & Jobs concern, NOT a UI one.
- Once Services & Jobs Application Services ship, `StandaloneGateway` delegation paths become single-line.

### 28.7 Blocked features

Per architecture §32.6:
- Cross-process eventing beyond legacy `change_listener` (waits Communication SSE implementation).
- Long-running async job status API (waits Communication §16 implementation).
- Offline writes (out of scope for first impl).
- Multi-server HA (out of scope).

### 28.8 Migration acceptance

- [ ] Each step lands as its own commit with passing CI.
- [ ] `tests/test_ui_frozen.py` allowlist updated per step.
- [ ] Visual regression checklist (§8.2) compared per step.
- [ ] Static checks for the migrated component active before the step lands.
- [ ] Per-component acceptance tests (§§10–23) pass before next step starts.
- [ ] Compatibility shim retired (Step 24) after removal gate condition met.

---

## 29. Forbidden Implementation Patterns

> **Cross-references**: architecture §3.2 (weaknesses to remove), §5 (out of scope), §25 (anti-patterns avoided), §29.1 (forbidden patterns), per-component "Forbidden in X" subsections.
>
> This section consolidates every forbidden pattern across the blueprint into a single reference. CI rules MUST cover this list.

### 29.1 Cross-layer boundary violations

- ❌ UI imports `from modules import cases_db / history_db / column_meta_db / settings_db / status_db / mapping_db` (any Repository).
- ❌ UI imports `from modules import case_service / import_writer / import_validator / excel_importer / excel_exporter / ical_exporter`.
- ❌ UI imports `from modules import file_manager / upload_staging`.
- ❌ UI imports `from modules import logic` (BL).
- ❌ UI imports `from modules.database` (Engine).
- ❌ UI calls `database.get_connection()`, `database.close_all()`, `database.restore_from_backup()`, `database.reopen()`.
- ❌ UI calls `column_meta_db.add_column / set_essential_role / delete_column` (schema mutation).
- ❌ UI calls `business_logic.X(...)` directly (BL via Application Service).
- ❌ UI imports `from server import rpc_app` (Communication is the boundary).
- ❌ UI imports `from utils import app_config / settings_db / setting_keys / local_settings / secret_store` (Configuration boundary).
- ❌ UI imports `from utils import event_bus` directly (use Gateway-injected EventPublisher / EventSubscriber).
- ❌ UI imports `from utils import circuit_breaker` directly (Reliability primitive boundary).

### 29.2 Legacy proxy / migration anti-patterns

- ❌ `class _RemoteModule:` outside `ui/compatibility/legacy_remote_module.py`.
- ❌ `sys.modules['modules.X'] = ...` mutation outside `ui/compatibility/legacy_proxy_install.py`.
- ❌ Per-screen `if client_mode: use_proxy() else: use_repo_direct()` conditional (Gateway eliminates).

### 29.3 PyQt boundary violations

- ❌ `from PyQt6` in `services/` package (Services boundary — architecture §14.4).
- ❌ `from PyQt6` in `ui/state/` (state Qt-independent — architecture §8.10).
- ❌ `from PyQt6` in `ui/actions/` (actions Qt-independent — architecture §29.3).
- ❌ `from PyQt6` in `ui/contracts/` (contracts Qt-independent).

### 29.4 Threading / cancellation violations

- ❌ `QThread.terminate()` (Snake.md 5.7 + architecture §21.6).
- ❌ Worker thread direct widget mutation (use Eventing primitive marshaller — architecture §21.7).
- ❌ Long blocking work in event handlers (submit to WorkerPool via Gateway).
- ❌ Custom retry loops (`for attempt in range(...)`) in UI (use Reliability via Communication / Services).
- ❌ Direct `time.sleep(N)` blocking calls in UI thread (non-blocking timers if needed).
- ❌ Removing `WA_DeleteOnClose=True` (current §2.1 invariant).
- ❌ Boolean pause flag instead of counter (current §2.1 + F-11 / EVT-02 fixes).

### 29.5 Data-layer violations

- ❌ UI writing audit rows directly (`history_db.log` — architecture §11.12).
- ❌ UI mutating column_meta (architecture §12.15).
- ❌ UI deciding atomic transaction boundaries (Database transaction contract owns).
- ❌ UI executing pre-import backup (Database / Application Service owns).
- ❌ UI calling Repository.mark_notified directly (Application Service owns — architecture §14.5).

### 29.6 Eventing violations

- ❌ `event_bus.publish('` raw string in UI widgets (architecture §20.4).
- ❌ Subscribers mutating Database directly (use Gateway / Application Service).
- ❌ Subscribers re-publishing events (UI doesn't own domain events).
- ❌ Subscribers running long blocking work on main thread (submit to WorkerPool via Gateway).
- ❌ Lambda subscriber registration (Cross-Cutting §5.3 + current 21).

### 29.7 Error-handling violations

- ❌ Silent error swallowing.
- ❌ Auto-retry on `AuthenticationError` / `VersionConflictError` (deterministic; no retry — architecture §19.20).
- ❌ Auto-trust on `CertificateMismatchError` (fail-closed — architecture §19.6).
- ❌ Generic error message hiding details (always include correlation_id for support — architecture §19.20).
- ❌ Catching `ServiceError` and silently returning a default (architecture §4.7 + §29.7).
- ❌ `try: ... except RuntimeError: pass` overuse (architecture §3.2 weakness; guards live at Eventing adapter level — architecture §20.9).

### 29.8 Notification / dispatch violations

- ❌ Services importing PyQt6 / QtWidgets / QMessageBox / QDialog / tray / any UI widget — in either standalone or client/server mode (architecture §14.4 + §14.10).
- ❌ Server-side Services calling any `NotificationDisplayAdapter` directly in client/server mode (architecture §14.8.B + §14.10).
- ❌ UI deciding notification eligibility (BL owns — architecture §14.7).
- ❌ Direct `notifier.show` outside NotificationDisplayAdapter implementation (architecture §14.10).
- ❌ `tray.show_balloon` direct calls in Services (architecture §14.10).
- ❌ Tray adapter calling Repository / BL (architecture §14.10).
- ❌ Silent failure of visual notification in client/server mode if cross-process flow not implemented (architecture §14.8.C).
- ❌ Server-side adapter falling back to "import tray for emergency display" (architecture §14.10).
- ❌ Client UI marking a case notified directly (architecture §14.10 — delivery confirmation flows back to server).
- ❌ NotificationDialog inheriting BaseWindow (tripwire — architecture §14.3 + current 04 + 31 §2.1).

### 29.9 Visual / theme violations

- ❌ New `theme_*` / `style_*` files without explicit approval.
- ❌ `setStyleSheet(...)` outside theme/styles modules (architecture §29.1).
- ❌ Hardcoded color values outside `ui/theme/tokens.py` (architecture §29.1).
- ❌ Visual change introduced without separate approval (architecture §2.5 + §8.8).
- ❌ Layout overhaul / step reordering without approval (architecture §2.4).

### 29.10 Identity / context violations

- ❌ Reading ContextVars for identity / scope / authorization decisions in UI (architecture §31.4 + Communication §11.10 corrected).
- ❌ Reading ContextVars in `ui/actions/*` (architecture §29.5).
- ❌ Hardcoded server URL or token in UI code (architecture §18.14).

### 29.11 State management violations

- ❌ `from PyQt6` in state objects (architecture §8.10).
- ❌ Direct Repository / BL / Database calls in state objects (architecture §8.10).
- ❌ Direct `event_bus.publish` from state objects (architecture §8.10).
- ❌ Module-level state singletons (per-screen instance state — architecture §8.10).
- ❌ Hidden mutation from worker threads without main-thread marshalling (architecture §8.10).
- ❌ State mutation outside Actions class (single-owner rule — §7.4 above).
- ❌ Two-way data binding frameworks (NOT MVVM — architecture §8.8).
- ❌ Reducer pattern enforcement (NOT MVI — architecture §8.8).

### 29.12 Module-size / structure violations

- ❌ Per-file > 800 lines (CI failure — architecture §29.2).
- ❌ Inline custom widgets inside main_window monolith (architecture §9.7).
- ❌ Sub-packages under `ui/` that import `from PyQt6` if they are state / actions / contracts (architecture §8.10 + §29.3).
- ❌ A new top-level layer outside `01_ui/` (architecture §31.11).

### 29.13 Configuration / settings violations

- ❌ Direct `from utils import app_config / settings_db / setting_keys / local_settings / secret_store` (architecture §16.11).
- ❌ Direct `database.X` calls in settings UI (architecture §16.11).
- ❌ `database.close_all()` / `database.restore_from_backup()` direct in settings UI (architecture §16.11).
- ❌ Displaying raw secret values (architecture §16.11).

### 29.14 Acceptance for forbidden implementation patterns

- [ ] Each entry above mapped to a CI rule (§26.1).
- [ ] Each entry has at least one test that demonstrates the rule fires when violated.
- [ ] Each entry's rationale traceable to architecture / current/ historical lessons (cross-reference present).

---

## 30. Decisions Made

> **Cross-references**: architecture §27 (technology / representation decisions), §32.2 (decisions made — final). This section restates and adds implementation-specific decisions made by this blueprint.

### 30.1 Decisions inherited from architecture (restated)

#### Visual preservation
1. ✅ **Visual appearance preserved exactly** (architecture §2). Glassmorphism Light identity + theme tokens + window shapes + custom rendering preserved.
2. ✅ **Visual change requires SEPARATE explicit user approval** — implementation work alone does NOT change visuals.
3. ✅ **Theme consolidation** allowed (single source of truth in `ui/theme/tokens.py`); values byte-equivalent.
4. ✅ **PyQt6 / Qt remains** as toolkit (architecture §27.1).

#### UI ownership
5. ✅ **UI owns**: visual presentation + interaction + visual state + window lifecycle + dialogs + form / table / filter UI + import wizard / inspector + export progress + notification display adapter + tray adapter + undo / restore + OCC presentation + error display + progress / cancel UI + offline indicators + local visual preferences + event-to-UI-state reaction + main-thread marshalling for UI updates + presentation state.
6. ✅ **UI does NOT own**: business rules + database access + service orchestration + transport + secrets + settings semantics + Lifecycle + Logging + Eventing / Reliability primitive implementations.

#### Topology + Gateway
7. ✅ **Server / Client / Standalone topology**: UI behavior consistent across modes via single `UiServiceGateway` boundary.
8. ✅ **`UiServiceGateway`** is a Protocol with `ClientGateway` (wraps ApiClient) + `StandaloneGateway` (wraps Application Services directly).
9. ✅ **Same UI screen code path** in client + standalone modes (Gateway swap).
10. ✅ **Client never connects to PostgreSQL**.
11. ✅ **No `_RemoteModule`** as future architecture (migration-only with removal gate).
12. ✅ **No `sys.modules` proxy mutation**.

#### Presentation state
13. ✅ **Explicit per-screen state objects + actions modules**. NOT MVVM / MVI / Redux specifically.
14. ✅ **Widgets stay visual** — render + capture input only.
15. ✅ **Typed DTOs** consumed from Gateway (NOT raw dicts).

#### Window split
16. ✅ **Main window split** into shell + presentation state + extracted child components; ≤ 500 lines per file warning, ≤ 800 lines failure.
17. ✅ **Window monoliths split** into shell + state + actions + child components per major screen.
18. ✅ **`tray.py` moved** from `modules/` to `ui/tray/`.

#### Critical workflows
19. ✅ **OCC visible conflict** preserved at RecordForm.
20. ✅ **Destructive default = No** preserved.
21. ✅ **UndoToast restore** preserved + queue / dedup improvement (gated visual change).
22. ✅ **Import wizard / inspector** preserved visually; data via Gateway; F-017 / F-038 / F-039 / CR-01 markers preserved.
23. ✅ **Pre-import backup visible / blocking** display preserved.
24. ✅ **CASE_RESTORED ≠ CASE_ADDED** distinction preserved.
25. ✅ **Soft delete + Undo + 30-day window** preserved.
26. ✅ **Bulk operations all-or-nothing** preserved.

#### Notification / Eventing
27. ✅ **NotificationDisplayAdapter**: UI implements port; Services dispatches via port; zero PyQt in `services/`.
28. ✅ **§14.8 topology-specific dispatch flow**: §14.8.A standalone direct, §14.8.B client/server via SSE, §14.8.C deferred behavior with explicit user-visible banner.
29. ✅ **Eventing primitive** consumed via injected `EventSubscriber` through Gateway; main-thread marshalling preserved.
30. ✅ **SSE event refresh**: subscribed via Gateway; debounced for high-frequency events.
31. ✅ **Full resync**: invalidates UI caches + re-fetches state.

#### Threading + Reliability
32. ✅ **No long work on UI thread**; Gateway internally manages threading.
33. ✅ **Cancellation via CancelToken**; cooperative; no `QThread.terminate()`.
34. ✅ **Bounded worker drain** preserved (BaseWindow `wait_for_owned_workers` mixin).
35. ✅ **Reliability** consumed via Communication / Services boundary; no UI-side custom retry / breaker.

#### IdentityContext
36. ✅ **Explicit `IdentityContext`** parameter on every Gateway call.
37. ✅ **No ContextVar authority** for business / authorization / scope / audit decisions in UI.

#### Settings / History / First-Run
38. ✅ **Settings** dynamic generation preserved; data via Gateway SettingsView; secrets never exposed raw.
39. ✅ **History** read-only viewer; data via Gateway.
40. ✅ **Status manager** FK-protected delete preserved.
41. ✅ **First-run wizard** visual preserved; storage via SecretProvider; pairing via Communication; F-012 SMB invariant preserved.

### 30.2 Implementation-specific decisions added by this blueprint

#### D-IMPL-01: New code under `ui/redesign/` during migration
Per §3.6 + §28.3: per the user's `ui/` freeze rule, new code lands in `ui/redesign/<package>/` mirroring the §3.1 tree. The architectural shape and discipline are unchanged. The `tests/test_ui_frozen.py` allowlist is updated per migration step.

#### D-IMPL-02: ProgressMarshaller wrapper module
Per §21.3: a dedicated `ui/adapters/progress_marshaller.py` wraps `ProgressCallback` for UI-thread delivery. Both Gateway implementations consume the wrapper factory.

#### D-IMPL-03: NotificationDisplayCoordinator separated from NotificationDisplayAdapter
Per §15.5: the coordinator (subscribes to `notification.display_requested` event) is a separate module from the adapter (renders the modal). The coordinator is needed only in client/server mode (§14.8.B); in standalone mode, NotificationDispatcher directly invokes the adapter (§14.8.A).

#### D-IMPL-04: SubscriptionTracker as a dedicated module
Per §9.4: subscription tracking + counter-based pause + WeakRef cleanup live in a dedicated `ui/windows/base/subscription_tracker.py`, NOT inline on BaseWindow.

#### D-IMPL-05: Per-screen state + actions naming convention fixed
Per §3.2: `<screen>_state.py` + `<screen>_actions.py` — fixed naming so static checks can identify state / actions vs widgets vs adapters by path.

#### D-IMPL-06: IdentityContext type re-exported via `ui/contracts/identity_context.py`
Per §4.4: ergonomic re-export so screens import `from ui.contracts.identity_context import IdentityContext` instead of the Configuration package path. The actual definition still lives in Configuration §11.

#### D-IMPL-07: DTO re-exports via `ui/contracts/presentation.py`
Per §4.5: ergonomic re-exports of CaseDTO / CaseFilter / SettingsView / etc. UI does NOT redefine these types.

#### D-IMPL-08: Pre-auth Gateway methods exempt from IdentityContext
Per §4.4: `pair_with_server`, `discover_servers`, `get_connection_status`, `subscribe_events`, `close` do NOT carry IdentityContext. All other methods MUST.

#### D-IMPL-09: ClientGateway raises NotImplementedError for unimplemented Communication methods
Per §5.4: incomplete ApiClient method ⇒ `ClientGateway` method raises typed `NotImplementedError` with explicit message; this is an architecture violation, NOT a runtime fallback.

#### D-IMPL-10: StandaloneGateway raises NotImplementedError for unimplemented Application Service methods
Per §6.4: same pattern as D-IMPL-09 for standalone mode.

#### D-IMPL-11: StandaloneGateway raises OperationNotSupportedInStandaloneError for pre-auth methods
Per §6.6: `pair_with_server`, `discover_servers` are not applicable in standalone; raise typed error.

#### D-IMPL-12: Single-owner state mutation rule
Per §7.4: state mutated only via Actions methods. Widgets read state but never mutate. Static check enforces.

#### D-IMPL-13: Visual change gate restated for implementation
Per §8.8: implementation work that incidentally changes visuals = rejected. Same rule as architecture §2.5 applied to implementation step commits.

#### D-IMPL-14: NotificationDialog uses QDialog (NOT BaseWindow)
Per §15.8: tripwire preserved from current 04 + 31 §2.1. NotificationDialog MUST inherit QDialog directly, NOT BaseWindow.

#### D-IMPL-15: Compatibility folder removal gate condition
Per §3.5 + §26.6: gate condition = zero `_RemoteModule` references outside `compatibility/` AND zero `sys.modules['modules.` mutations outside `compatibility/`. CI emits removal warning when condition met.

#### D-IMPL-16: Per-step migration commits with allowlist update
Per §28.2 + §28.3: each migration step is its own commit (or sequence of commits) with passing CI; `tests/test_ui_frozen.py` allowlist updated per step.

#### D-IMPL-17: Cross-process notification deferred banner is gated visual change
Per §15.6.3 + §28.4: if §14.8.B not implemented in first release, the deferred banner is a gated visual change requiring explicit approval per §8.8. The banner text is fixed by architecture §14.8.C; only its appearance integration into MainWindowState is implementation work.

#### D-IMPL-18: ImportIssueInspector multi-correction undo improvement is gated
Per §13.8 + architecture §24.1 (ImportIssueInspector row): multi-correction undo missing currently — improvement is gated visual change per §8.8.

#### D-IMPL-19: HistoryWindow pagination improvement is gated
Per §18.3 + architecture §24.1 (HistoryWindow row): pagination missing currently — improvement is gated visual change per §8.8.

#### D-IMPL-20: FilterPopup loading indicator improvement is gated
Per §11.8 + architecture §10.8: loading indicator improvement is gated visual change per §8.8.

#### D-IMPL-21: UndoToast queue / dedup improvement is gated
Per §16.11 + architecture §15.9: queue / dedup improvement is gated visual change per §8.8.

#### D-IMPL-22: FirstRunDialog refinements per Lifecycle/UI/future are gated
Per §19.15 + architecture §18.13: any refinements beyond visual identity preservation are gated per §8.8.

### 30.3 Decisions left open (per §31)

See §31 for open questions explicitly NOT decided in this blueprint.

---

## 31. Open Questions

> **Cross-references**: architecture §30 (open questions), §32.3 (decisions left open). This section restates the open questions from architecture §30 and may add implementation-specific open questions that emerged.

### 31.1 Architecture-level open questions (restated)

#### 31.1.1 Exact presentation pattern name
**Why not decidable now**: §7 (this blueprint) chose explicit per-screen state + actions (NOT MVVM / MVC / MVI specifically). Implementation may benefit from a specific pattern label later.

**What resolves**: implementation experience reveals pain points; team preference.

**Blocks coding?**: NO — explicit state + actions sufficient.

**Owner**: UI implementation team.

#### 31.1.2 Whether server mode has minimal tray / status UI
**Why not decidable now**: architecture §6.3 leaves optional operational UI for server. Operator preference unknown.

**What resolves**: operator feedback; production deployment requirements.

**Blocks coding?**: NO — server mode default is headless.

**Owner**: Operations + UI.

#### 31.1.3 Visual regression testing tooling
**Why not decidable now**: architecture §22.8 + §27.11 specify manual checklist for first impl. Automated visual regression (e.g., `pytest-qt` + image diff, Selenium) may help but adds infrastructure.

**What resolves**: regression frequency in production; CI capacity.

**Blocks coding?**: NO — manual checklist sufficient initially.

**Owner**: UI testing.

#### 31.1.4 Exact offline / degraded UX copy
**Why not decidable now**: architecture §19.18 + §19.7 specify connection status indicator + read-only banner. Exact wording / icons / colors require UX review.

**What resolves**: UX team review; user testing.

**Blocks coding?**: NO — placeholder copy sufficient initially. Final copy is a gated visual change per §8.8.

**Owner**: UX + UI.

#### 31.1.5 Whether settings mutation is exposed to clients
**Why not decidable now**: architecture §16.6 settings update is admin-only. Whether admin operation is exposed via client UI vs CLI vs separate admin tool open.

**What resolves**: admin workflow review.

**Blocks coding?**: NO — admin operation can be CLI-only initially.

**Owner**: Configuration + UI.

#### 31.1.6 How much of FirstRunDialog changes after Lifecycle / future
**Why not decidable now**: architecture §18.13 preserves visual identity; refinements per Lifecycle / UI / future possible. Lifecycle / future architecture not yet designed.

**What resolves**: Lifecycle / future design; first-run flow review.

**Blocks coding?**: NO — current FirstRunDialog flow can be preserved with Gateway substitution; refinements deferred (gated per §8.8).

**Owner**: Lifecycle + UI.

#### 31.1.7 Whether UI generated from OpenAPI client or handwritten Gateway
**Why not decidable now**: architecture §27.3 + Communication §31.4 chose handwritten typed Gateway / ApiClient for first impl. Generated client SDK (from OpenAPI) deferred.

**What resolves**: Gateway maintenance burden; tooling maturity.

**Blocks coding?**: NO — handwritten Gateway acceptable.

**Owner**: UI + Communication.

#### 31.1.8 Tray ownership final location
**Why not decidable now**: architecture §14.2 + Manifest §4.16: tray = UI surface; should be `ui/tray/tray.py` (not `modules/tray.py`). Move is straightforward but timing depends on migration sequence.

**What resolves**: implementation step sequencing (per §28 above this is Step 6).

**Blocks coding?**: NO — move is mechanical; can happen per the sequencing.

**Owner**: UI implementation.

### 31.2 Implementation-specific open questions

#### 31.2.1 §14.8.B cross-process notification flow first-release implementation
**Why not decidable now**: architecture §14.8.B (server publishes `notification.display_requested` → SSE → client UI subscriber → local adapter → delivery confirmation back to server) requires Communication SSE + Services & Jobs cross-process emitter + UI coordinator. Whether this lands in the first release or whether the §14.8.C deferred behavior is shipped first depends on Communication / Services & Jobs sequencing.

**What resolves**: Communication SSE landing + Services & Jobs cross-process emitter landing.

**Blocks coding?**: NO — deferred behavior (§14.8.C) is the explicit safe default per architecture §14.8.C. The deferred banner is a gated visual change per §8.8 that can land in the first release.

**Owner**: UI + Services & Jobs + Communication.

**Tracker**: This open question explicitly tracks the architecture §14.8.B implementation requirement, per architecture §14.8.C item 3 ("Open Question §30 entry tracks the implementation requirement").

#### 31.2.2 Per-screen debounce window tuning
**Why not decidable now**: §20.6 + architecture §10.11 specify a 500ms debounce default for high-frequency event coalescing. Optimal value depends on observed event volume in production.

**What resolves**: production telemetry on event throughput.

**Blocks coding?**: NO — 500ms default is acceptable initial value.

**Owner**: UI + Logging (telemetry).

#### 31.2.3 Application Service surface delta
**Why not decidable now**: this blueprint enumerates UiServiceGateway methods (§4.2) assuming corresponding Application Service methods exist (per Services & Jobs future §6). If a Gateway method requires a new Application Service method that hasn't shipped yet, the StandaloneGateway implementation raises typed NotImplementedError per D-IMPL-10.

**What resolves**: per-method audit between UiServiceGateway (§4.2) and Services & Jobs Application Service surface; missing methods scheduled into Services & Jobs implementation work.

**Blocks coding?**: PARTIAL — the Gateway can be implemented with placeholders; the corresponding screens are blocked until the Application Service method exists.

**Owner**: UI + Services & Jobs.

#### 31.2.4 ApiClient surface delta
**Why not decidable now**: similar to 31.2.3, but for ClientGateway against Communication's ApiClient. Some UiServiceGateway methods (`run_manual_cycle`, `report_notification_delivery`, `force_retry_dead_letter`) may need new ApiClient methods.

**What resolves**: per-method audit between UiServiceGateway (§4.2) and Communication's ApiClient surface (Communication future §10).

**Blocks coding?**: PARTIAL (same as 31.2.3, for client mode).

**Owner**: UI + Communication.

#### 31.2.5 MockGateway shape evolution
**Why not decidable now**: §27.2 specifies `MockGateway` for tests. Whether to autogen from the Protocol (e.g., `unittest.mock.create_autospec(UiServiceGateway)`) vs hand-rolled. Autogen reduces drift but loses test ergonomics for asserting method calls; hand-rolled is more readable but drifts.

**What resolves**: test author preference.

**Blocks coding?**: NO — both options work; choose per test ergonomics.

**Owner**: UI testing.

#### 31.2.6 Removal-gate timing for `compatibility/`
**Why not decidable now**: §28.2 Step 24 deletes `compatibility/` after the gate condition is met. The exact migration step at which the condition is met depends on whether ALL screens are migrated before MainWindow shell.

**What resolves**: migration progress (§28.2).

**Blocks coding?**: NO — the gate condition is mechanical; CI enforces.

**Owner**: UI implementation.

#### 31.2.7 Per-screen scope filter for cross-process notifications
**Why not decidable now**: §15.5 NotificationDisplayCoordinator includes a `_matches_active_scope(target_scope)` filter. Exact filter semantics (active workspace match? user role match? both?) depend on multi-tenancy decisions in Services & Jobs.

**What resolves**: Services & Jobs decision on `target_scope` payload semantics.

**Blocks coding?**: NO — initial implementation can ignore scope filter (always display); refinement is incremental.

**Owner**: Services & Jobs + UI.

### 31.3 Acceptance for open questions

- [ ] All architecture-level open questions (§31.1) tracked.
- [ ] All implementation-specific open questions (§31.2) tracked.
- [ ] None block coding except as explicitly noted (PARTIAL).

---

## 32. Review Notes Before Coding

> **Cross-references**: architecture §31 (review notes before coding), §31.1–§31.11.

### 32.1 No visual redesign

Per architecture §31.1 + §2 + §22 + this blueprint §8:
- Keep current colors / shapes / layout identity unless user EXPLICITLY approves change.
- Implementation work alone does NOT justify visual changes.
- Visual change requires SEPARATE approval with screenshots before/after.

### 32.2 UI uses Gateway only

Per architecture §31.2 + §7 + §23 + this blueprint §4–§6 + §25:
- NO direct Database / Repository / BL imports in UI.
- ALL data ops through `UiServiceGateway`.
- Static check enforces (this blueprint §26.1).

### 32.3 No `_RemoteModule`

Per architecture §31.3 + §10.2 + Communication future §11.2 + this blueprint §3.5 + §26.6:
- UI must NOT depend on `sys.modules` proxy behavior.
- Migration shim contained in `ui/compatibility/legacy_remote_module.py` with removal gate.
- New code uses typed Gateway only.

### 32.4 IdentityContext explicit

Per architecture §31.4 + §7.6 + §11 + Communication §11.10 corrected + this blueprint §4.4 + §7.7:
- NO hidden ContextVar authority for business / authorization / scope / audit decisions.
- UI passes explicit `IdentityContext` to every Gateway call.
- ContextVars for Communication boundary / Logging correlation only (migration-scope).

### 32.5 Events main-thread only

Per architecture §31.5 + §20 + §21.7 + this blueprint §20.3 + §21.7:
- SSE / Eventing updates MUST marshal to UI thread via Eventing primitive's adapter.
- Worker thread direct widget mutation = forbidden.

### 32.6 Services never import UI

Per architecture §31.6 + §14.4 + Services & Jobs future §9.3 + this blueprint §15:
- NotificationDisplayAdapter is a UI-side adapter implementation.
- Services dispatcher uses port; UI implements.
- ZERO `from PyQt6` in `services/`.

### 32.7 Import guarantees displayed, not owned

Per architecture §31.7 + §12.15 + §26 + this blueprint §13.13:
- UI respects atomicity / backup / validation results from Service.
- UI does NOT implement them.
- Pre-import backup, F-017 generation guard, CR-01 atomicity, F-018 tombstone race — all owned at Database / Application Service level.

### 32.8 Lifecycle remains separate

Per architecture §31.8 + §5 + Lifecycle/future + this blueprint §28.5:
- UI states boot / shutdown needs.
- Lifecycle decides ordering.
- UI does NOT implement Lifecycle decisions.

### 32.9 Backing implementation continuity

Per architecture §31.9 + §32.6 + this blueprint §28.6:
- Current `ui/` modules remain frozen during migration.
- Legacy paths (direct Repository imports) gated behind removal markers in `compatibility/`.
- New code uses Gateway + state + actions pattern.

### 32.10 Marker convention

Per architecture §31.10 + Manifest §8 + this blueprint §30.2:
- New UI markers use `UI-NN` prefix.
- Implementation-specific decisions in this blueprint use `D-IMPL-NN` prefix (per §30.2).
- Historical markers in current/ NOT modified.

### 32.11 No new layer / folder

Per architecture §31.11 + this blueprint §3.7:
- UI module organized internally per §3.1 module layout.
- No new top-level layer beyond `01_ui/`.
- During migration: new code under `ui/redesign/<package>/` (per user's stored memory + §3.6).

### 32.12 Visual preservation cannot be smuggled

Per architecture §2.5 + this blueprint §8.8:
- Visual changes require SEPARATE explicit user approval.
- Implementation-incidental visual changes = rejected.
- Gated improvements (e.g., FilterPopup loading indicator, UndoToast dedup, HistoryWindow pagination, ImportIssueInspector multi-correction undo, FirstRunDialog refinements, deferred-notification banner) are tracked but require approval before landing.

### 32.13 Topology consistency

Per architecture §6 + §14.8 + this blueprint §15.6:
- Same UI screen code path in client + standalone modes (Gateway swap).
- §14.8.A standalone direct dispatch.
- §14.8.B client/server cross-process via SSE.
- §14.8.C deferred behavior with explicit user-visible banner if §14.8.B not yet implemented.
- Server mode is headless by default.

### 32.14 Removal gate discipline

Per architecture §31.3 + Communication §11.2 + this blueprint §3.5 + §26.6 + §28.2 Step 23–24:
- `compatibility/` is migration-only.
- CI enforces removal gate condition.
- Step 23: verify zero references outside `compatibility/`.
- Step 24: delete `compatibility/`.

### 32.15 Static checks first

Per architecture §28.3 + this blueprint §26.7 + §27.3:
- Build static check infrastructure FIRST (Step 0 in §28.2).
- Each new UI module passes static checks before its tests.
- Static checks added per migration step prevent regression.

### 32.16 Acceptance for review notes before coding

- [ ] All review notes (§32.1–§32.15) reviewed by UI implementation team before any code lands.
- [ ] Review notes referenced in PR templates / code review checklists.

---

## 33. Acceptance & Approval Gate

> **This blueprint is a proposal. It MUST NOT be acted on (no code written, no files moved, no tests added) until the user explicitly approves via the chat interface.**

### 33.1 Approval scope

Approval of this blueprint signals:
1. The architectural translation in §3–§23 is correct (reviewer verifies citations against the architecture).
2. The migration sequencing in §28 is acceptable.
3. The static / CI enforcement plan in §26 is acceptable.
4. The testing blueprint in §27 is acceptable.
5. The decisions made in §30 are accepted (including D-IMPL-01 through D-IMPL-22).
6. The open questions in §31 are accepted as not blocking initial coding.

### 33.2 Approval does NOT signal

- Approval to land code without further review (each migration step requires its own PR review per §28).
- Approval to change visuals (every visual change requires SEPARATE explicit approval per §8.8).
- Approval to extend the Gateway Protocol surface (additions require their own architecture amendment per §4.9).
- Approval to skip removal gates (per §32.14).

### 33.3 What happens after approval

After explicit user approval ("نعم اعتمد" / "approved" / equivalent), the implementation team may:
1. Begin Step 0 (build static check infrastructure) per §28.2.
2. Begin Step 1 (create skeletons under `ui/redesign/`) per §28.2.
3. Proceed sequentially through Steps 2–25.
4. Each step is its own commit (or sequence of commits) with passing CI.
5. Per-step visual regression checklist comparison per §8.2.
6. Per-step `tests/test_ui_frozen.py` allowlist update per §28.3.

### 33.4 What blocks approval

If any of the following are true, this blueprint should NOT be approved:
- A reviewer finds a citation in §2.1 / §2.2 that contradicts the architecture file (citations must be exact).
- The migration sequencing in §28 lands a step before its dependencies (verify dependency order).
- Any forbidden pattern in §29 lacks a CI rule in §26.
- Any architecture §28 acceptance test lacks a corresponding entry in §27.4.
- The Visual Preservation Rule (§8) is not respected (e.g., a visual change is smuggled into a non-gated section).

### 33.5 Approval format

Explicit approval text (suggested):
> "أَعتَمِد UI Implementation Blueprint."
> OR: "Approved."
> OR: User confirms with equivalent text via the chat interface.

Explicit ContextVars / corrections / amendment requests received before approval should be addressed in a small revision before final approval (per the conversation pattern).

### 33.6 Acceptance for §33

- [ ] User reviews this blueprint section by section.
- [ ] User raises any corrections / clarifications / amendments before approval.
- [ ] User explicitly approves OR explicitly rejects with reasoning.
- [ ] Implementation does NOT begin until explicit approval is received.

---

## 34. Closure

### 34.1 Status

This UI Implementation Blueprint is **ready for review**.

### 34.2 What this blueprint produced

- Concrete UI module / package layout (§3) tied to the architecture's responsibility map.
- UiServiceGateway Protocol shape + ClientGateway + StandaloneGateway implementation discipline (§4–§6).
- Per-screen presentation state + actions pattern with single-owner mutation rule (§7).
- Visual Preservation Rule restated for implementation work, with a per-screen manual visual regression checklist + visual change gate (§8).
- BaseWindow / DialogService / SubscriptionTracker / WindowCloseMixin preservation discipline (§9).
- Per-component implementation blueprints for MainWindow (§10), Cases / Table / Filter (§11), RecordForm / OCC (§12), Import (§13), Export (§14), Notification / Tray / Dialog including §14.8.A/B/C topology paths (§15), Undo / Soft Delete / Restore (§16), Settings (§17), History / Status (§18), FirstRun / Pairing (§19), Eventing / SSE / Refresh (§20), Threading / Progress / Cancellation (§21), Error / Conflict / Offline (§22), Theme / Styles (§23).
- Component Migration Matrix (§24) mapping each current/ component to its future location with risk + acceptance.
- UI Boundary Mapping (§25) per UI action → Gateway method → backend.
- Static / CI Enforcement plan (§26) covering every forbidden pattern in the architecture + this blueprint.
- Testing Blueprint (§27) with categories + infrastructure + ordering + per-guarantee matrix.
- Migration Sequencing (§28) of 26 incremental steps from Step 0 (static check infra) to Step 25 (decommission old theme files).
- Forbidden Implementation Patterns (§29) consolidated.
- Decisions Made (§30) restating architectural decisions + adding 22 D-IMPL-NN implementation-specific decisions.
- Open Questions (§31) restating architectural opens + adding 7 implementation-specific opens.
- Review Notes Before Coding (§32) restating architecture §31 with this blueprint's hooks.
- Acceptance & Approval Gate (§33).

### 34.3 What this blueprint did NOT do

- ❌ Wrote NO code.
- ❌ Did NOT modify any file under `current/`.
- ❌ Did NOT modify any other future file.
- ❌ Did NOT change visuals.
- ❌ Did NOT make architectural decisions beyond the approved architecture (architecture §32).
- ❌ Did NOT define BL / Database / Communication / Services / Configuration / Lifecycle / Logging internals.
- ❌ Did NOT decide Lifecycle boot ordering or service composition order.

### 34.4 Mandatory cross-references restated

Per architecture §32.5:

**To architecture sections**:
- §2 visual preservation (non-negotiable).
- §6 topology (server/client/standalone).
- §7 UiServiceGateway (mandatory boundary).
- §8 presentation state (per-screen state + actions).
- §9 main window split.
- §10–§13 per-screen architecture (table / form / import / export).
- §14 NotificationDisplayAdapter (UI implements port) including §14.8.A/B/C.
- §15 undo / soft delete / restore.
- §16–§18 settings / history / first-run.
- §19 error / conflict / offline.
- §20–§21 eventing / threading.
- §22 theme / styles preserved.
- §23–§24 boundary tables.
- §25 anti-patterns.
- §26 behavioral guarantees.
- §29 static checks.

**To other future files**:
- Cross-Cutting Primitives §5–§7 (Eventing) + §11–§17 (Reliability).
- Services & Jobs future §6 (Application Services consumed via Gateway).
- Services & Jobs future §9 (NotificationDisplayAdapter port to implement).
- Services & Jobs future §10 (DeadLetterService — admin UI if exposed).
- Services & Jobs future §22 (CancelToken + ProgressCallback contracts).
- Communication future §10 (ApiClient consumed by ClientGateway).
- Communication future §14 (SSE event subscription).
- Communication future §11 (auth) + §22 (pairing).
- Communication future §11.10 (IdentityContext explicit; ContextVar discipline).
- BL future (BL pure deterministic — UI never calls).
- Configuration future §6 (ConfigStore + SecretProvider via SettingsView).
- Configuration future §11 (IdentityContext shape).
- Database future (typed DTOs only; no UI access).

### 34.5 What can be done after this blueprint's approval

**YES** — for local / single-process scope using Gateway with backing implementation continuity:
- Step 0 (static check infrastructure).
- Step 1 (skeletons).
- Step 2 (UiServiceGateway Protocol + MockGateway).
- Step 3 (StandaloneGateway delegating to existing-or-scaffolded Application Services).
- Step 4 (ClientGateway skeleton).
- Step 5 (base infrastructure).
- Step 6 (tray relocation).
- Step 7 (theme consolidation).
- Step 8 onwards (per-screen migrations).

**Blocked features** (per architecture §32.6):
- Cross-process eventing beyond legacy `change_listener` (waits Communication SSE — §14.8.B).
- Long-running async job status API (waits Communication §16).
- Offline writes (out of scope).
- Multi-server HA (out of scope).

### 34.6 الخاتمَة الرَسمية

> **هذا الملف يَحوِّل approved UI Future Architecture إلى implementation blueprint قابِل للتَنفيذ بِخُطُوات صَغيرَة وقابِلَة للقِياس مع الحِفاظ المُطلَق على Visual Preservation Rule كَقاعِدَة أَساسية غير قابِلَة للنِقاش.**
>
> **هو ليس code. ليس visual redesign. ليس Services / Communication / Lifecycle / Database / BL / Configuration / Logging design.**
>
> **بَعد اعتِمادك، يَجوز بَدء Step 0 (static check infrastructure) ثُمَّ Step 1 (skeletons) ثُمَّ Steps 2–25 بالتَرتيب المُحَدَّد في §28.2.**
>
> **VISUAL PRESERVATION RULE هي القاعِدَة الأَساسية: كل تَغيير في الـ visuals يَتَطَلَّب اعتِماد مُنفَصِل صَريح من المُستَخدِم — حتى لو كان الـ "improvement opportunity" مَذكور في architecture (FilterPopup spinner, UndoToast dedup, HistoryWindow pagination, ImportIssueInspector multi-correction undo, FirstRunDialog refinements, deferred-notification banner).**
>
> **Removal gate discipline: `ui/compatibility/` يُحذَف فُور تَحَقُّق الشَرط (per Communication §11.2 + §3.5 + §26.6 + §28.2 Step 23–24).**
>
> **Single-owner state mutation rule: حالَة الـ screen تُعَدَّل فَقَط من خِلال Actions class (per §7.4).**
>
> **§14.8 topology-specific dispatch flow: standalone direct (§14.8.A) / client-server SSE (§14.8.B) / deferred behavior with explicit user-visible banner (§14.8.C) — Services NEVER imports PyQt في أَيّ topology.**

**هذا الملف لا يَفتَح implementation. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء Step 0.**

---

## RCG-002 / RCG-005 UI Governance + Gateway Resolution Notes

> **Batch 4 reconciliation** (UI governance + Gateway contract drift). This section records how findings F-010 / F-020 / F-021 / F-022 from `layers/00_cross_reference_audit.md` were resolved without changing application code, tests, current/ reports, governance files outside the targeted Manifest §4.7 + §4.16 entries, or non-UI future files.

### F-010 Resolution

**Problem**: UI Architecture cited Manifest §4.7 (i18n / messages) and §4.16 (tray) as approved decisions for two binding moves: (a) relocate `tray.py` from `modules/` to `ui/`, (b) consolidate `theme.py` + `redesign/styles.py` token sources. Both Manifest entries closed with "نِهائي؟ — يحتاج تأكيد". Per Manifest §10.4 + Architecture Rules §6, needs-confirmation entries cannot be cited as approved without prior Manifest amendment. The audit (RCG-002 / F-010) flagged this as a governance violation.

**Root cause**: when the UI Architecture was drafted, the underlying ownership splits in Manifest §4.7 + §4.16 were already strong enough to act on (UI owns tray surface; Lifecycle owns shutdown contract; Services publishes events; UI owns display-message catalog with horizontal aspects), but the Manifest's "نِهائي؟" cell still recorded an open question (whether to spin up a standalone i18n service; whether to physically move `tray.py`). The UI Architecture authors treated the splits as approved — which they materially are — but the Manifest had not been formally confirmed.

**Options considered**:
1. Defer UI architecture moves until Manifest confirmed in a separate governance cycle. **Rejected** — splits are already strong; deferring blocks UI architecture finalization unnecessarily.
2. Confirm Manifest §4.7 + §4.16 with explicit splits + close the open questions ("UI-owned i18n vs standalone service" → UI-owned; "physical tray.py move" → approved). **Chosen.**
3. Hybrid: confirm tray split but defer i18n service question. **Rejected** — the i18n catalog has no separate-service evidence; keeping it open delays UI architecture for no reason.

**Chosen decision**: Manifest §4.7 + §4.16 confirmed with explicit splits (Batch 4 — RCG-002 / F-010, 2026-05-05).
- **§4.7 closed**: UI owns display-message catalog; NO standalone i18n service is created in the future architecture; Configuration / Communication / Services raise typed errors with `error.code` (never raw Arabic text); UI maps codes to Arabic via the catalog. Theme-token consolidation is **structural-only** (single source of truth in UI-owned `ui/theme/`); visual appearance MUST NOT change per UI Architecture §1.1 + §2.4.
- **§4.16 closed**: UI owns tray visual surface + cleanup mechanics + balloon throttle + thread-safe icon swap; Lifecycle owns shutdown-request contract + tray-coordinated teardown ordering; Services publishes typed status events via Eventing (never calls tray directly per Manifest §6 anti-pattern + Cross-Cutting Eventing §10). The physical file move (`modules/tray.py` → `ui/tray.py`) is **approved** as part of the UI layer's "location reflects responsibility" discipline. Tray visual appearance preserved exactly per UI Architecture §1.1 + §2.4.

**Why this decision**: (1) the splits are already evidence-strong — every consumer cross-reference (UI subscribes; Lifecycle teardown; Services publishes events) is documented in approved layer futures; (2) leaving Manifest entries as "needs confirmation" while UI Architecture cites them as approved is the exact governance violation flagged; (3) confirming the splits closes the UI-side dependency on Manifest amendment; (4) the closure preserves the visual-appearance invariant (no theme/color/font changes — "structural-only consolidation").

**Files / sections changed**:
- `00_FUTURE_OWNERSHIP_MANIFEST.md` §4.7 — "Owner المُقتَرَح مَبدئياً" → "Owner المُحَدَّد (نِهائي)"; "نِهائي؟ يحتاج تأكيد" → "مُؤَكَّد (Batch 4)" with explicit ownership-split body.
- `00_FUTURE_OWNERSHIP_MANIFEST.md` §4.16 — same pattern; physical file move approved; visual preservation noted.
- `01_ui/future/00_ui_future_architecture.md` — no wording change required (Architecture's existing citations of §4.7 + §4.16 are now valid).

**Cross-layer impact**: Manifest source of truth confirmed; UI Architecture's existing wording is now consistent with confirmed Manifest entries. No Communication / Services / Configuration / Lifecycle / Logging / Database changes required.

**Verification**: grep for "يحتاج تأكيد" across §4.7 + §4.16 returns zero hits in those entries. Manifest §4.7 + §4.16 status now reads "مُؤَكَّد (Batch 4)".

**Residual risk**: none — the splits were already evidence-strong; this batch formalizes them.

### F-020 Resolution

**Problem**: UI Blueprint §4.2 added two Gateway methods that did NOT appear in UI Architecture §7.1's Gateway Protocol surface:
- `discover_servers(self) -> tuple[ServerInfo, ...]`
- `report_notification_delivery(self, request_id: str, result: NotificationDeliveryResult, context: IdentityContext) -> None`

Per UI Blueprint §4.9 own rule, adding architectural Gateway methods requires updating Architecture §7.1 first. The audit (RCG-005 / F-020) flagged this as Architecture-vs-Blueprint drift.

**Root cause**: when the UI Blueprint was drafted, two genuine UI-facing operations emerged from the §14.8 notification topology + first-run pairing flow — `report_notification_delivery` for client-mode delivery confirmation per §14.8.B, and `discover_servers` for the FirstRunDialog discovery panel UX. Both methods are legitimately Gateway-surface concerns (UI requests a backend operation; Communication transports). The Blueprint added them where they were needed but did not back-fill the Architecture surface.

**Options considered (per finding)**:

For `discover_servers`:
1. Add to UI Architecture Gateway Protocol. **Chosen** — discovery is a user-facing pairing UX operation; UI requests, Communication owns transport (UDP per Communication §3.20 + §22.1).
2. Remove from Blueprint Gateway Protocol; route discovery through first-run flow without Gateway. **Rejected** — would force first-run UI to import Communication directly, violating §3 forbidden direct calls; FirstRunDialog should consume Gateway like every other UI screen.
3. Keep as ClientGateway-private. **Rejected** — UI screen code (FirstRunDialog) should be Gateway-mode-independent; Standalone mode raises typed `OperationNotSupportedInStandaloneError` (already documented in Blueprint §4.5).

For `report_notification_delivery`:
1. Add to UI Architecture Gateway Protocol. **Chosen** — client-mode delivery confirmation is a UI→server operation per §14.8.B; UI owns local display result; Communication transports the confirmation; Services owns server-side cycle decision.
2. Remove from Blueprint; handle via NotificationDisplayAdapter alone. **Rejected** — adapter is a local UI port; the cross-process confirmation has to flow through Gateway (UI requests) → Communication (transports) → server-side NotificationCycleService.
3. Move to NotificationDisplayAdapter contract. **Rejected** — adapter is for local display; cross-process confirmation is a separate concern.

**Chosen decision**: both methods added to UI Architecture §7.1 Gateway Protocol with explicit ownership clarifications:
- `discover_servers(self) -> tuple[ServerInfo, ...]` — UI requests; Communication owns LAN discovery transport; UI does NOT implement UDP discovery; standalone-mode StandaloneGateway raises typed `OperationNotSupportedInStandaloneError` (no remote server to discover).
- `report_notification_delivery(self, request_id, result, context) -> None` — client-mode only; standalone returns success directly (delivery is local; dispatcher already marked delivered); cross-process path: UI's `NotificationDisplayCoordinator` invokes Gateway → ApiClient → server-side NotificationCycleService.

**Why this decision**: (1) Architecture should declare every Gateway surface method that screens consume; (2) screens stay mode-independent; (3) standalone-mode behavior is explicit (typed error or no-op); (4) Communication boundary is preserved (UI does not implement transport).

**Files / sections changed**:
- `01_ui/future/00_ui_future_architecture.md` §7.1 — added `report_notification_delivery` under "Notification cycle (manual)"; added `discover_servers` under "Auth / pairing"; both with cross-reference to §14.8.B / Communication §3.20 + §22.1; both with standalone-mode behavior documented.
- `01_ui/future/01_ui_implementation_blueprint.md` §4.2 — Blueprint comments next to both methods updated to indicate they now match Architecture §7.1 (RCG-005 / F-020 reconciliation note inline).

**Cross-layer impact**: Communication's existing LAN discovery transport (per §22.1) + notification delivery endpoint (per §14.8.B mapping) are unchanged — the Gateway methods delegate to them as already designed.

**Verification**: grep confirms `discover_servers` and `report_notification_delivery` present in BOTH `00_ui_future_architecture.md` and `01_ui_implementation_blueprint.md`. Method-addition rule (Blueprint §4.9) satisfied.

**Residual risk**: none — both methods were already consumed by Blueprint code paths (FirstRunDialog discovery, NotificationDisplayCoordinator); Architecture now declares them.

### F-021 Resolution

**Problem**: UI Architecture §7.1 declared `download_file(self, case_id: int, filename: str, context: IdentityContext) -> bytes` (mandatory `case_id`). UI Blueprint §4.2 declared `download_file(self, case_id: int | None, filename: str, context: IdentityContext) -> bytes` (nullable `case_id`). The Blueprint widened the type to support export downloads via `case_id=None`. The audit (RCG-005 / F-021) flagged this as a Protocol contract change.

**Root cause**: the Blueprint authors needed an export-result download path (export results are not attached to a case). Rather than adding a separate method, they overloaded `download_file` by making `case_id` nullable. This hid intent (a `case_id=None` call could mean "export download" or "missing case_id by mistake").

**Options considered**:
1. Keep `download_file(case_id: int, ...)` strict + add separate `download_export(export_id: str, ...)`. **Chosen** — clean separation; intent is explicit; type system enforces correctness.
2. Adopt a typed `FileRef` discriminated union (`FileRef.case_attachment(case_id, filename)` / `FileRef.export_result(export_id)`) + single `download_file(file_ref, context)`. **Rejected** — adds a new typed-data hierarchy for two cases; the separate-method form is simpler and equally type-safe.
3. Keep `case_id: int | None` with documentation. **Rejected** — nullable hides intent; static analysis cannot distinguish "export download" from "missing case_id"; UI screen code becomes harder to read.

**Chosen decision**: Architecture §7.1 + Blueprint §4.2 both declare:
- `download_file(self, case_id: int, filename: str, context: IdentityContext) -> bytes` — case attachment download only; `case_id` is mandatory `int`.
- `download_export(self, export_id: str, context: IdentityContext) -> bytes` — export result download only; `export_id` is the artifact reference yielded by the client-mode export completion/status flow.

**Why this decision**: (1) explicit method names are testable + greppable + readable; (2) type system rejects `download_file(case_id=None)` by default; (3) Communication maps each method to a distinct endpoint (case attachment vs export download), so the wire-level boundary matches the Gateway boundary; (4) ExportApplicationService produces export artifacts indexed by `export_id` per Services & Jobs Application Service contract — symmetrical with the export creation flow.

**Files / sections changed**:
- `01_ui/future/00_ui_future_architecture.md` §7.1 — `download_file` signature kept strict (`case_id: int`); `download_export(export_id: str, context: IdentityContext) -> bytes` added in the Files section with explicit RCG-005 / F-021 reconciliation note.
- `01_ui/future/01_ui_implementation_blueprint.md` §4.2 — `download_file` signature changed back to `case_id: int` (was `case_id: int | None`); `download_export(export_id: str, context: IdentityContext) -> bytes` added; reconciliation comment inline.

**Cross-layer impact**: Communication maps `download_file` to its case-attachment download endpoint; maps `download_export` to its export-download endpoint. Existing Communication blueprint paragraphs that referenced `download_file(case_id=None)` for export (if any in §14.4) should be aligned in a follow-up Communication batch — out-of-scope for Batch 4.

**Verification**: grep confirms `case_id: int | None` REMOVED from Blueprint §4.2's `download_file` signature; `download_export` declared in BOTH Architecture §7.1 and Blueprint §4.2. Type system + readability win.

**Residual risk** / follow-up: Communication blueprint may have inline references that read "for client mode: file downloaded via `gateway.download_file(case_id=None, filename=export_filename, context)`" or equivalent; those should be migrated to `gateway.download_export(export_id, context)` in a follow-up Communication batch.

### F-022 Resolution

**Problem**: UI Architecture §31.11 said "No new layer / folder. UI module organized internally per §4 module layout. No new top-level layer beyond `01_ui/`." UI Blueprint §3.6 + §28.3 introduced `ui/redesign/` as the migration root for ALL new UI code during the migration period. The audit (RCG-005 / F-022) flagged this as direct Architecture-vs-Blueprint contradiction.

**Root cause**: the project has a frozen-`ui/` discipline (per `tests/test_ui_frozen.py` allowlist); legacy `ui/` modules cannot be modified in place; new code must land under `ui/redesign/<package>/`. The Architecture's "No new layer / folder" wording was meant to forbid creating a new top-level layer (e.g., `Code/ui_v2/` or `Code/presentation/`), not to forbid a temporary migration subroot under `Code/ui/`. The Blueprint correctly identified the migration constraint but did not amend the Architecture wording, leaving an apparent contradiction.

**Options considered**:
1. Amend UI Architecture §31.11 to explicitly allow `ui/redesign/` as a temporary migration root inside the UI layer with removal/cutover gate. **Chosen.**
2. Remove `ui/redesign/` from Blueprint; place new code only in target paths with explicit allowlist updates. **Rejected** — the project's frozen-`ui/` discipline is real and already enforced; removing the migration root would break `tests/test_ui_frozen.py`.
3. Rename `ui/redesign/` to `ui/next/` or `ui/_future/` (because "redesign" might suggest visual changes). **Rejected** — current code already uses `ui/redesign/`; renaming would require a code-side migration outside the scope of this batch; the visual-preservation rule (§1.1 + §2.4) is explicit so the name does not actually imply visual change.

**Chosen decision**: UI Architecture §31.11 amended (Batch 4 — RCG-005 / F-022, 2026-05-05) to:
- Preserve the substantive rule: no new top-level layer outside `Code/ui/`; no architectural folder that changes ownership or splits the UI layer.
- Explicitly allow `ui/redesign/` as a **temporary migration workspace inside** the UI layer (NOT a new architectural layer; mirrors the target §4 module layout during migration).
- Document the removal/cutover gate: all migration steps complete + all static checks pass + visual preservation validated + `tests/test_ui_frozen.py` allowlist updated; at cutover, either promote in-place (legacy modules retired; redesign/ paths flattened back to `ui/`) or retain as the new tree shape.
- Reaffirm visual-preservation discipline applies inside `ui/redesign/` (no color/font/spacing/theme changes; structural reorganization only).
- Forbidden expansion enumerated (no `ui/redesign/services/`, no `ui/redesign/database/`, no `ui/redesign/eventing/`, etc.).

**Why this decision**: (1) the project's frozen-`ui/` discipline is real (per the user's stored memory `project_trademark_ui_freeze.md`) and already enforced by `tests/test_ui_frozen.py`; (2) the Architecture wording was meant to forbid new top-level layers, not migration subroots — the amendment makes that intent explicit; (3) the removal/cutover gate ensures `ui/redesign/` does not become a permanent dual-tree; (4) visual-preservation discipline is preserved inside the migration root.

**Files / sections changed**:
- `01_ui/future/00_ui_future_architecture.md` §31.11 — full rewrite making the migration-root discipline explicit; substance of "No new layer / folder" preserved (no new top-level layer outside `ui/`).
- `01_ui/future/01_ui_implementation_blueprint.md` §3.6 + §28 — no wording change required; existing Blueprint text now matches Architecture §31.11's amended wording.

**Cross-layer impact**: none — `ui/redesign/` is internal to the UI layer; no other layer references the UI package layout.

**Verification**: Architecture §31.11 now explicitly authorizes `ui/redesign/` as a removal-gated migration root; Blueprint §3.6 cross-references match.

**Residual risk**: cutover decision (promote in-place vs retain as new tree) is deferred per §31.11; this is appropriate because the cutover path depends on migration completion telemetry.

---

### Validation searches performed

```
grep -n 'يحتاج تأكيد' 00_FUTURE_OWNERSHIP_MANIFEST.md
  → Manifest §4.7 + §4.16 no longer contain "يحتاج تأكيد" status; replaced with "مُؤَكَّد (Batch 4)".

grep -n 'discover_servers\|report_notification_delivery' 01_ui/future/00_ui_future_architecture.md 01_ui/future/01_ui_implementation_blueprint.md
  → Both methods present in BOTH Architecture §7.1 and Blueprint §4.2. Blueprint comments cross-reference Architecture per §4.9 method-addition rule.

grep -n 'download_file\|download_export\|case_id: int | None' 01_ui/future/00_ui_future_architecture.md 01_ui/future/01_ui_implementation_blueprint.md
  → download_file: case_id: int (strict) in BOTH files.
  → download_export: declared in BOTH files.
  → case_id: int | None: REMOVED from Blueprint §4.2 download_file signature; only legacy/historical references remain (none active).

grep -n 'ui/redesign\|No new layer\|No new folder\|No new top-level layer' 01_ui/future/00_ui_future_architecture.md 01_ui/future/01_ui_implementation_blueprint.md
  → Architecture §31.11 explicitly allows ui/redesign/ as removal-gated migration root.
  → Blueprint §3.6 + §28 references match Architecture §31.11's amended wording.
  → "No new top-level layer" preserved as substantive rule; "No new layer / folder" superseded by §31.11's amended wording.
```

### Follow-up dependencies (out-of-scope for Batch 4)

1. **Communication Blueprint** may have inline references to `gateway.download_file(case_id=None, ...)` for export downloads; these should be migrated to `gateway.download_export(export_id, ...)` in a follow-up batch. The Gateway contract is now canonical; the Communication-side wire mapping is the only thing that may need updating.
2. **Communication Blueprint** acceptance tests for the export-download endpoint may need a row added for the `download_export` Gateway method's mapping.
3. **No other layer** is impacted — Manifest §4.7 + §4.16 confirmations close consumer-side dependencies.

These follow-ups are dependencies on consumer-side cleanup; they do not block the canonical contract declared by Batch 4.

---

## Batch 5.1 UI Export Download Inline Examples Cleanup Notes

### UI Export Download Inline Example Cleanup

**Problem**:
- UI Gateway Protocol sections were already canonical after Batch 4, but active inline export-flow examples in UI Architecture §13.4 and UI Blueprint §14.4 still used `gateway.download_file(case_id=None, ...)`.

**Root cause**:
- Batch 4 fixed the formal Gateway contract first, while some narrative export examples kept the older overload pattern.
- Batch 5 then aligned Communication, which made the remaining UI inline examples the last stale consumer-facing references.

**Chosen decision**:
- Apply the already-approved split everywhere in active UI examples:
  - case attachments use `download_file(case_id: int, filename, context)`.
  - export results use `download_export(export_id, context)`.
- Client-mode export flow now explicitly receives / stores `export_id` from export completion or status before downloading bytes.

**Files / sections changed**:
- `layers/01_ui/future/00_ui_future_architecture.md`
  - §13.4 save location selection
  - §13.7 save location / write responsibility
  - §13.11 acceptance for export
- `layers/01_ui/future/01_ui_implementation_blueprint.md`
  - §14.3 ExportDialogState
  - §14.4 save location selection
  - §14.9 no file-write logic in UI
  - §14.12 acceptance for export

**Cross-layer impact**:
- **UI**: active export examples now match the canonical Gateway contract with no nullable `case_id` usage.
- **Communication**: no Communication change; UI examples now reflect Batch 5's explicit `download_export(export_id)` mapping.
- **Services & Jobs**: no ownership change; export results remain Communication-mediated artifacts owned by `ExportApplicationService`, while case attachments remain separate.

**Verification**:
- Confirmed active UI export examples now use `gateway.download_export(export_id, context)`.
- Confirmed no active UI example uses `gateway.download_file(case_id=None, ...)`.
- Historical mentions of the old nullable pattern remain only inside Batch 4 / Batch 5 / Batch 5.1 resolution notes and audit history.

**Residual risk**:
- None functional. The old nullable wording remains only in historical resolution/audit sections by design.

---

**End of RCG-002 / RCG-005 UI Governance + Gateway Resolution Notes.**

---

## Batch 10 — Communication + UI IdentityContext Field Migration Resolution Notes

**Status**: Resolved by Batch 10 on 2026-05-06.

**Files modified**:
- `layers/04_communication/future/00_communication_future_architecture.md` — §3.8 line 335 rewritten with canonical fields.
- `layers/01_ui/future/01_ui_implementation_blueprint.md` — §10.5 line 1804 rewritten with canonical fields.
- `layers/00_cross_reference_audit.md` — Batch 10 status section added.

**Finding addressed**: NEW-001 — `IdentityContext(user=...)` legacy field naming actively used in Communication Architecture §3.8 and UI Implementation Blueprint §10.5, contradicting the canonical `IdentityContext(actor=..., actor_kind=ActorKind.USER, ...)` shape declared by Configuration future §6.4.1 (Batch 7) and consumed by Services & Jobs future §6.2 + §7.5 (Batch 8).

**Resolution summary**:
1. **Communication Architecture §3.8 line 335**: Pseudo-code example rewritten from `IdentityContext(user=..., ip=..., scope=..., source='rpc', request_id=...)` to `IdentityContext(actor=..., actor_kind=ActorKind.USER, ip=..., scope=..., source=IdentitySource.rpc, request_id=..., correlation_id=...)`. Added explanatory note covering RPC_CALLER / API_TOKEN paths, `correlation_id` requirement, and explicit removal of legacy field naming.
2. **UI Implementation Blueprint §10.5 line 1804**: Construction wiring example rewritten from `IdentityContext(user=getpass.getuser(), source=ContextSource.UI, ...)` to `IdentityContext(actor=getpass.getuser(), actor_kind=ActorKind.USER, source=IdentitySource.local_ui, ...)`. Inline annotation added citing Configuration §6.4.1 + Batch 10 closure.

**Verification** (greps run after edits):
- `grep -n "IdentityContext(user=" layers/04_communication/future/*.md layers/01_ui/future/01_ui_implementation_blueprint.md` → zero active matches in the two Batch 10 allowed-files; only Resolution Notes / forbidden-pattern callouts remain.
- `grep -n "IdentityContext(actor=" layers/04_communication/future/00_communication_future_architecture.md` → canonical form present in §3.8 line 335.
- `grep -n "IdentityContext(actor=" layers/01_ui/future/01_ui_implementation_blueprint.md` → canonical form present in §10.5 line 1804.
- `grep -n "IdentitySource.rpc\|IdentitySource.local_ui" layers/04_communication/future/00_communication_future_architecture.md layers/01_ui/future/01_ui_implementation_blueprint.md` → canonical enum form (NOT string literal `'rpc'` / `ContextSource.UI`).

**Remaining follow-ups** (out-of-scope for Batch 10; tracked for future batches):
1. **UI Architecture (`layers/01_ui/future/00_ui_future_architecture.md`)** lines 706-714 (§7.6 Identity context construction example) still uses the legacy `IdentityContext(user=getpass.getuser(), ip='127.0.0.1', scope=..., source=ContextSource.UI, request_id=uuid4().hex)` form. UI Architecture was NOT in the allowed-files list for Batch 10. This is a NEW sub-finding (NEW-001-extension) discovered during Batch 10 execution. Recommended action: a separate batch with allowed-file `layers/01_ui/future/00_ui_future_architecture.md` to migrate this third occurrence.
2. **Services & Jobs Architecture line 2566** declares an internal `ContextSource` enum (`'ui' | 'rpc' | 'internal_job'`) as a Services-internal type. This is NOT the canonical `IdentitySource` enum; investigation needed to confirm whether it is a legacy duplicate (should be removed in favor of `IdentitySource`) or an intentionally-distinct Services-internal classification. Recommended action: clarification batch.

**Residual risk**: none for the two Batch 10 allowed-files. The two follow-ups above are tracked for separate batches; they do NOT invalidate Batch 10's canonical-field-migration intent.

---

**End of Batch 10 — Communication + UI IdentityContext Field Migration Resolution Notes.**

---

**End of UI Implementation Blueprint (§34).**






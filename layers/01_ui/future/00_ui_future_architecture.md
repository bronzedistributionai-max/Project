# 00 — UI Future Architecture

> **هذا الملف ليس implementation. ليس visual redesign. ليس theme جَديد. ليس Services design ولا Communication design ولا Lifecycle design.**
> هَدَفه الوحيد: **حسم UI ownership + boundaries + presentation state + service / API consumption + event handling + threading + workflows + visual preservation + acceptance criteria** قَبل أَيّ implementation step.

---

## 1. Purpose

`current/` كَشَفَ أن طبقة UI الحالية:
- 7 windows monolithic (~12,500 سطر مُجَمَّعة): main_window 2,891 + import_window 2,537 + table_widget 1,879 + settings_window 1,484 + import_issue_inspector 1,403 + record_form 1,176 + first_run_dialog 1,117.
- تَستورد 7+ repositories مُباشَرَة (`cases_db`, `history_db`, `column_meta_db`, `settings_db`, `status_db`, `mapping_db`, `file_manager`).
- تَستورد BL مُباشَرَة لِبَعض القَرارات (validation duplication عَبر 3 طَبَقات).
- تَعتمِد على `_RemoteModule` + `sys.modules` monkey-patching لـ client mode (timing-fragile).
- تَملِك صَلاحيات schema mutation (`column_meta_db.add_column` ⇒ ALTER TABLE) من UI flows.
- تَلمِس Engine lifecycle (`database.close_all()`, `database.restore_from_backup()`).
- تَكتُب history_log مُباشَرَة (duplicate audit بَعد DB-05 fix).
- تَملِك ضَمانات load-bearing لا يَجوز فَقدها (BaseWindow contract، deterministic cleanup، destructive default=No، Undo / soft delete، OCC visible conflict، import issue inspector، F-012 SMB invariant، F-017 / F-038 / F-039 markers، per-machine theme).

هذا الملف يَحسِم:
1. **Visual Preservation Rule** — appearance الحالية مَحفوظَة (لا redesign).
2. **UI ownership** (presentation + interaction + visual state) vs out-of-scope (rules / storage / orchestration / transport / secrets).
3. **Server / Client / Standalone topology** — UI behavior مُتَّسِق عَبر modes.
4. **UiServiceGateway** — UI-facing boundary يَخفي local-vs-remote backend.
5. **Presentation state architecture** — testable state objects خَلف الـ widgets.
6. **Main Window / Table / Form / Import / Export / Notification / Tray / Settings / History / First-Run** boundaries.
7. **Eventing / SSE / refresh** consumption via approved primitives.
8. **Threading / progress / cancellation** non-blocking.
9. **Anti-patterns avoided** + **acceptance criteria** قابِلَة للاختبار.

**ما لا يَفعَله هذا الملف**:
- ❌ لا يَكتُب كود.
- ❌ لا يَكتُب implementation blueprint.
- ❌ لا يُغَيِّر أَيّ visual element (colors / shapes / theme tokens / window style / table card / button / sidebar / dialog / undo toast / filter popup).
- ❌ لا يُصَمِّم Lifecycle / Communication / Services / Database / BL / Logging internals.
- ❌ لا يَنسَخ تَنفيذ `current/` كقَرار.
- ❌ لا يَفرِض pattern name (MVVM / MVC / MVI) بدون contract واضح.

---

## 2. Visual Preservation Rule

> **هذا قِسم إِلزامي. عَدَم احترام هذا القِسم = رَفض الـ Architecture.**

### 2.1 Mandatory statement

**The current visual appearance of the application is preserved exactly.** This Future Architecture re-organizes internal structure (boundaries, ownership, separation of concerns, testability) **WITHOUT** changing what the user sees.

### 2.2 Specifically preserved (non-negotiable)

| Visual element | Preserved as-is |
|----------------|-----------------|
| Color palette | Same (Glassmorphism Light aesthetic — current preserved per current §5.3) |
| Theme tokens | Same `theme.py` + `redesign/styles.py` token values (consolidation allowed; semantics preserved) |
| Window visual style | Same (rounded corners, drop shadows, glassmorphic backgrounds) |
| Table / TableCard appearance | Same custom rendering (`paintEvent` + `QRadialGradient`) |
| Sidebar visual style | Same drawer slide animation + visual hierarchy |
| Filter popup appearance | Same cascading FilterPopup look |
| Undo toast appearance | Same UndoToast visual + position + timing |
| Dialog style | Same QMessageBox / QDialog appearance |
| Button styles | Same primary / secondary / destructive button visuals |
| Spacing / layout direction | Same (where practical — no layout overhaul) |
| Tray user-facing behavior | Same tray icon + tooltip + balloon notifications |
| Import wizard UX | Same step flow + button placement + progress display |
| Import issue inspector | Same column-by-column issue presentation + correction UX |
| Record form layout | Same field grouping + tab order + attachment area |
| Notification modal | Same display style + button labels + action wiring |
| Settings window | Same dynamic-generation visual + grouping |
| History window | Same read-only table + filtering + pagination (where present) |
| Status manager | Same color-pill display + delete confirmation |
| First-run dialog | Same wizard flow visual (refinements per Lifecycle/UI/future possible — but identity preserved) |
| Workflows | Same user click-paths (no re-ordering of steps) |

### 2.3 What future UI architecture MAY change (internals only)

- Internal class structure (split monoliths into shell + presentation state + child components).
- Introduce typed presentation-state objects / view-model-like adapters behind widgets.
- Introduce service facades (UiServiceGateway).
- Move `tray.py` from `modules/` to `ui/` (location reflects responsibility — Manifest §4.16).
- Consolidate `theme.py` + `redesign/styles.py` token sources (single source of truth — Manifest §4.7 i18n / theme alignment).
- Replace `_RemoteModule` proxy with explicit ApiClient + UiServiceGateway (per Communication future §10).
- Introduce thread-safe presentation-state binding patterns.
- Migrate event subscription to typed Eventing primitive contracts.

### 2.4 What future UI architecture MUST NOT change

- Theme colors, font sizes, spacing scale.
- Component visual identity (button / card / dialog / toast appearance).
- Window shapes / corners / shadows.
- Animation curves / durations (where they affect perceived feel).
- User workflow click-paths.
- Sound / notification feedback.
- Language / wording (separate Localization concern).
- Anything visible to the user without explicit user approval.

### 2.5 Visual change requires separate explicit approval

> **Any visual change requires SEPARATE user approval. It MUST NOT be smuggled into architecture work.**
>
> If during implementation a developer wants to change a color / shape / animation / layout, they MUST:
> 1. Stop.
> 2. Document the proposed change with screenshots before/after.
> 3. Obtain explicit user approval.
> 4. THEN proceed.
>
> Architecture work that incidentally changes visuals = rejected.

### 2.6 Acceptance for visual preservation

- [ ] Visual regression checklist (manual screenshots per major screen) compares pre-refactor vs post-refactor — no visible difference.
- [ ] Theme token values byte-equal (or semantically equivalent if consolidated).
- [ ] User testing: "did anything look or feel different?" → no.
- [ ] Static check: no new `theme_*` or `style_*` files added without explicit approval.
- [ ] Static check: no new `setStyleSheet(...)` calls outside the existing theme/styles modules.

---

## 3. Current Lessons

> **مَصدَر**: `current/` 31 preservation summary + 26 boundary violations + 30 weaknesses + 02 base_window + 11 main_window + 12 table_widget + 13 record_form + 14 import_window + 21 event_bus_integration + 22 data_layer_consumption + 23 qt_lifecycle_threading + 29 strengths.

### 3.1 Strengths to preserve

#### Foundations
- **BaseWindow contract** (current §2.1): auto subscribe / unsubscribe + counter-based pause + deterministic cleanup order + `WA_DeleteOnClose=True`.
- **dialog_service** (current 03): thread-safe modal display + `sip.isdeleted` liveness guards + main-thread routing.
- **theme + per-machine persistence** (current 04): glassmorphic tokens + local persistence (NOT shared via DB).
- **common_actions** (current 05): destructive default = No; lock around critical section only (F-36); audit-failure rollback (BUG-02 / BUG-03).
- **UndoToast self-managed lifecycle** (current 06): auto-dismiss timer + parent-cleanup safe; F-033 + Snake.md 5.3 pattern.

#### Secondary windows
- **settings_window** dynamic generation from `column_meta` (current 07).
- **history_window** read-only viewer (current 08).
- **status_manager** FK-protected delete (current 09).
- **first_run_dialog** wizard behavior with role-change restart prompt + F-012 SMB invariant (current 10).

#### Core windows / main flow
- **main_window** orchestration: scope switch, table refresh, sidebar, search, status indicators, tray integration (current 11).
- **TableWidget / TableCard** custom rendering (current 12).
- **record_form** OCC visible conflict + per-changed-field audit + dirty state tracking (current 13).
- **import_window** workflow + analyze → confirm → commit + pre-import backup visibility (current 14).
- **import_issue_inspector** column-by-column issue UX + multi-correction flow (current 15).
- **detail_window** non-modal behavior + clean caller-passes-data pattern (current 16).
- **sidebar** drawer slide behavior (current 17).
- **filter_popup** cascading filter + distinct-values query (current 18).

#### System integration
- **tray** typed callbacks (HI-6 TypedDict); main-thread display (current 20).
- **event_bus** integration: WeakRef cleanup + main-thread marshalling (F-01) + lambda rejection + F-004 strong-ref + EVT-02 + identity-based cleanup F-11 (current 21).

#### Behavioral cross-cutting
- **Thread-safety pattern** (current §2.2): all UI mutations on main thread; background workers marshalled via `QTimer.singleShot(0, ...)`.
- **Liveness guards** (current §2.3): `sip.isdeleted` + RuntimeError absorption.
- **Worker drain bounded, no force-kill** (current §2.4): `wait_for_owned_workers` mixin; no `terminate()`.
- **Lock guards critical section only** (current §2.5): F-36 — modal dialog OUTSIDE lock + timeout retry.
- **Audit failure → rollback** (current §2.6): delete / undelete with audit failure rolls back the operation (BUG-02 / BUG-03).
- **Decoupling via event_bus** (current §2.7): UI does not know about data writers.
- **Server-side event publishing post-commit** (current §2.8 + 2026-04-23): data layer owns post-commit events.
- **CASE_RESTORED ≠ CASE_ADDED** (current §2.9 + error.md #27): distinct events prevent duplicate-row UI bugs.

#### User-facing behaviors (preserved)
- **Soft delete + Undo window** (30-day retention, 10s toast, attachments preserved until hard purge).
- **Destructive confirmation safety** (Yes | No explicit, default = No, Enter / Space safe).
- **OCC visible conflict** ("Edited externally" message; no silent overwrite).
- **Read-only mode under outage** (circuit breaker open → toolbar disabled, alert banner).
- **Per-changed-field audit** (3 fields changed → 3 audit rows).
- **Bulk operations all-or-nothing** (atomic delete / update / import — no partial).
- **Dynamic columns per scope** (table / form / filter built from column_meta).
- **Per-machine theme** (no shared DB propagation).
- **Pre-import backup mandatory** (failure → abort).
- **First-run wizard re-openable** (role change → restart prompt).

### 3.2 Weaknesses to remove

#### Coupling violations (highest severity)
- **UI → Repository direct imports** (7+ files): main_window, record_form, common_actions, settings_window, history_window, status_manager, import_window, filter_popup all import `cases_db / history_db / column_meta_db / settings_db / status_db / mapping_db / file_manager` directly.
- **UI → Database engine lifecycle**: `database.close_all()`, `database.restore_from_backup()`, `database.reopen()` from settings_window.
- **UI → Schema mutation**: `column_meta_db.add_column(...)` (ALTER TABLE!) + `set_essential_role` + `delete_column` from import_window + settings_window.
- **UI relies on `_RemoteModule`**: timing-sensitive `sys.modules` monkey-patch; F-038 dataclass workaround needed.
- **UI writes history_log directly**: redundant with DB-05 fix.
- **UI bypasses case_service**: record_form goes directly to `cases_db` for inline edits.
- **UI consumes BL directly for some validation**: duplicate validation across 3 layers (UI / repo / DB).

#### Code structure issues
- **Window monoliths**: 7 files > 1,100 lines (~12,500 lines total).
- **No MVVM / presentation-state separation**: view + state + behavior all in one class.
- **Inline custom widgets** (`_BackgroundWidget`, `_StatCard`) in main_window — not reusable.
- **Lazy imports inconsistent** — some top-level, some inside functions.
- **Duplicate validation** across UI / repo / DB.
- **Inline QSS** duplicates `.qss` files.
- **Two design token files** (`theme.py` + `redesign/styles.py`).

#### Cross-cutting issues
- **`tray.py` in `modules/`** (Manifest §4.16: tray = UI surface).
- **Direct `event_bus.publish` from widgets** (without typed boundary).
- **Hidden `app_state` global access** (active_scope ContextVar read by UI).
- **Direct `settings_db` / `app_config` reads** (not Configuration future contract).
- **`try: ... except RuntimeError: pass` overuse** (hides bugs).
- **No automated UI tests** (manual Qt testing only).
- **No metrics / observability on UI performance**.

### 3.3 Historical bugs to remember

- **OCC silent overwrite prevention** — record_form prevents stale-version commits silently overwriting concurrent edits (current §1.3).
- **Destructive default = No** (Snake.md 5.5) — accidental delete prevented.
- **Worker drain / no terminate** (Snake.md 5.7) — leaked locks prevented.
- **F-012 SMB invariant** — UNC paths from validated host only; first-run wizard surfaces.
- **F-017 atomic snapshot** — `(mapping, generation)` captured atomically in import.
- **F-038 import dataclass cross-mode** — dataclasses imported from `rpc_types` to prevent client-mode proxy callable confusion.
- **F-039 user-confirmed date detection** — `median_year < 1970` = suspicious; user approval required.
- **CASE_RESTORED distinction** (error.md #27) — restored events distinct from added events to prevent duplicate-row UI bugs.
- **Lock guards critical section only** (F-36) — modal dialog OUTSIDE lock; timeout retry instead of `blocking=False`.
- **Shutdown / destroyed widget event handling** — `WA_DeleteOnClose` + ME-1 + sip.isdeleted guards.
- **Event marshalling to main thread** (F-01 audit-fix) — `_MainThreadMarshaller` parented to root.
- **F-033 + Snake.md 5.3 toast survives parent** — UndoToast QTimer protected against dead C++ object.
- **2026-04-23 duplicate event publishing fix** — `cases_db.batch_update_field` + `delete_cases_batch` publish from data layer; UI removed its publish (some paths still publish — open issue).

---

## 4. Future UI Responsibility

UI **يَملِك** في future:

### 4.1 Visual presentation
- All rendering via PyQt6 widgets (preserved current toolkit per §27.1).
- All visual styling via theme tokens + QSS (preserved current values per §22).
- Custom-rendered components (TableCard, sidebar drawer, undo toast) preserved.

### 4.2 User input capture
- Form input collection.
- Button click / key press / context menu handling.
- File picker / save dialog.
- Drag-and-drop handling (where present).

### 4.3 User navigation
- Window opening / closing.
- Tab / page transitions.
- Wizard step navigation.
- Modal lifecycle (open / accept / reject / cancel).

### 4.4 Window lifecycle
- Window construction / show / hide / close (BaseWindow contract preserved).
- Deterministic cleanup on close (`WA_DeleteOnClose=True` + try / finally).
- Subscription unsubscribe on close.
- Worker drain on close (bounded, no terminate).

### 4.5 Dialogs and confirmation UI
- Yes / No / Cancel confirmations (default = safe).
- Error dialogs (display only — no business decisions).
- Information / warning dialogs.
- Modal dialog stacking (preserved Snake.md 5.16 GUI fast path).

### 4.6 Table display
- Row rendering from typed DTO.
- Column display from typed metadata snapshot.
- Filtering / sorting (display side; data fetched via Gateway).
- Selection state.
- Inline edit UX (where present).

### 4.7 Forms
- Field rendering from typed metadata.
- Field state (dirty, valid, error).
- Submit / cancel.
- File attachment UI.
- OCC conflict display (visible "Edited externally" message).

### 4.8 Filters
- Cascading filter popup (FilterPopup).
- Filter state (multi-select, range, search).
- Distinct-values display from Gateway query.

### 4.9 Import wizard / inspector presentation
- File selection.
- Column mapping UI.
- Analyze result display.
- ImportIssueInspector: column-by-column issue UX.
- Date confirmation (F-039 preserved).
- Pre-import backup status display (read from Service result).
- Commit progress + cancel UI.

### 4.10 Export / progress presentation
- Export request UI.
- Progress display.
- Cancellation UI.
- Save location selection.
- Completion / error display.

### 4.11 Notification display adapter
- `NotificationDisplayAdapter` implementation (per Services & Jobs future §9 + Manifest §4.10): UI implements port; Services dispatches via port.
- Modal notification window display.
- Singleton sentinel + finished.connect ordering preserved at adapter level (F-001 + NTF-02 + CLI-13).
- Main-thread enforcement (G-7).
- Per-PC opt-out check (R3-6).

### 4.12 Tray display adapter
- Tray icon display (moved from `modules/tray.py` to `ui/tray.py` per Manifest §4.16 + current §4.12).
- Tray balloon notifications.
- Tray menu actions.
- Subscribes to events (CIRCUIT_BREAKER_OPENED / CLOSED / DB_HEALTH_DEGRADED) for icon state.

### 4.13 Undo / restore user interaction
- UndoToast display (preserved appearance).
- Undo button click → call Gateway restore.
- Toast auto-dismiss timer.
- Toast queue / dedup / stacking (improvement opportunity per current §4.5).

### 4.14 OCC conflict presentation
- "Edited externally" message on stale version.
- Re-load + re-edit option.
- No silent overwrite (preserved invariant).

### 4.15 Error display
- Validation errors (field-level).
- Authentication / authorization errors.
- Connection errors.
- Service errors (typed → user-friendly message via UI / i18n catalog per Manifest §4.7).

### 4.16 Progress / cancel UI
- Progress dialog or inline progress widget.
- Cancel button → CancelToken request.
- Indeterminate vs determinate progress.

### 4.17 Offline / degraded status display
- Connection status indicator (RPC_DISABLED / RPC_ENABLED events subscribed).
- Read-only mode banner when disconnected.
- Mutation buttons disabled.

### 4.18 Local visual preferences presentation
- Theme selection (per-machine, NOT shared).
- Font size adjustment (where present).
- Window geometry persistence (per-machine).
- UI consumes Configuration contract for storage — NEVER raw `local_settings` / `app_config` reads.

### 4.19 Event-to-UI-state reaction
- Subscribe to `cases.added` / `cases.updated` / `cases.restored` / `cases.soft_deleted` for table refresh.
- Subscribe to `import.completed` / `import.failed` for wizard finish display.
- Subscribe to `cycle.completed` for status indicator.
- Subscribe to `circuit_breaker.*` for connection status.
- Subscribe to `db.health_degraded` for alert banner.
- Subscribe to `settings.changed` for live settings refresh.

### 4.20 Main-thread marshalling for UI updates
- `NotificationDisplayAdapter` + UI event subscribers marshall via Eventing primitive's main-thread adapter.
- UI never mutates widgets from worker threads.
- `_safe_dispatch` destroyed-widget guard preserved at adapter level.

### 4.21 UI presentation state
- Per-screen / per-workflow presentation-state objects (per §8).
- Testable outside widgets.
- Bound to widgets via main-thread updates.

> **القاعدة الأَساسية**: UI يَملِك **presentation + interaction + visual state coordination**، وليس business rules / database access / service orchestration / transport / secrets / background job execution.

---

## 5. Out of Scope

UI **لا يَملِك** في future:

### 5.1 Business Logic territory
- ❌ Deadline classification (BL.classify owns).
- ❌ Notification eligibility / decision rules (BL.decide_notification owns).
- ❌ Date parsing / domain date semantics (BL.parse_date owns).
- ❌ Import row validation (BL.validate_case_row owns).
- ❌ Dedup key construction (BL.compute_dedup_key owns).
- ❌ Status name validation (BL owns).
- ❌ Dead-letter classification (BL.classify_dead_letter owns).
- ❌ Any business rule, threshold semantic, or domain decision.

### 5.2 Database storage territory
- ❌ SQL strings.
- ❌ Repository implementations.
- ❌ Direct `from modules import cases_db / history_db / column_meta_db / ...` — REMOVED from UI.
- ❌ `database.get_connection()` calls.
- ❌ Transaction mechanics (BEGIN / COMMIT / ROLLBACK).
- ❌ Schema mutation (ALTER TABLE via `column_meta_db.add_column`) — REMOVED from UI flows.
- ❌ Audit row writes (`history_db.log` direct) — REMOVED from UI.
- ❌ OCC implementation (Database / Application Service owns; UI displays conflict).
- ❌ Engine lifecycle (`database.close_all()` / `database.restore_from_backup()` / `database.reopen()`) — REMOVED from UI.
- ❌ Direct PostgreSQL connection (per Communication §5.5 + Database future): client mode NEVER connects to DB.

### 5.3 Communication transport territory
- ❌ HTTP / SSE implementation (Communication owns transport).
- ❌ ApiClient internals (Communication's `client/api_client.py` owns; UI consumes via Gateway).
- ❌ Token verification logic.
- ❌ TLS / cert pinning implementation (Communication owns; UI shows status).
- ❌ Pairing / invite codec (Communication owns; UI shows wizard).
- ❌ LAN discovery transport.
- ❌ `_RemoteModule` / `sys.modules` mutation (per Communication §10.2 + §11.2 — REMOVED).
- ❌ Direct `from server import rpc_app` (Communication is the server boundary).
- ❌ Direct `event_bus.publish` from widgets (use injected `EventPublisher` via UI adapter).

### 5.4 Services orchestration territory
- ❌ Application Service implementation (Services & Jobs future §6 owns).
- ❌ Use-case orchestration (Application Service composes BL + Repository).
- ❌ Long-running job execution (Services WorkerPool owns).
- ❌ Scheduler job execution.
- ❌ Background job execution.
- ❌ File staging lifecycle (Services UploadStagingService orchestrates).
- ❌ Notification cycle orchestration (NotificationCycleService owns).
- ❌ Dead-letter queue lifecycle (DeadLetterService owns).
- ❌ Maintenance jobs (MaintenanceService owns).
- ❌ Notification dispatch orchestration (Services owns; UI implements display adapter).

### 5.5 Configuration & Identity territory
- ❌ Settings meaning / defaults / ranges (Configuration owns).
- ❌ Settings storage (`settings_db` direct read REMOVED — use Configuration `ConfigStore` contract).
- ❌ Direct `from utils import app_config / settings_db / setting_keys / local_settings / secret_store` — REMOVED.
- ❌ Secret storage (SecretProvider owns; UI never sees raw secrets).
- ❌ Token at-rest encryption.
- ❌ Role determination (RoleProfile owns; UI consumes for display).
- ❌ ContextVar reads as authoritative source for business / authorization / scope / audit decisions (per Communication §11.10 corrected): UI receives explicit `IdentityContext` (or scope from current UI active workspace selection — UI-side state, NOT identity authority).

### 5.6 Lifecycle territory
- ❌ Process boot ordering (Lifecycle owns).
- ❌ Process shutdown ordering (Lifecycle owns; UI declares stop hooks).
- ❌ Mode resolution (Configuration RoleProfile + Lifecycle composition).
- ❌ Single-instance enforcement.
- ❌ OS startup integration.

### 5.7 Logging & Diagnostics territory
- ❌ Logging infrastructure (Logging owns sinks + formatters).
- ❌ Sentry initialization (Logging owns).
- ❌ Diagnostic payload schema (Logging owns).
- ❌ Metrics collection (Logging owns; UI may DISPLAY status from events).

### 5.8 Cross-cutting primitives
- ❌ Eventing primitive implementation (Cross-Cutting Primitives owns).
- ❌ Reliability primitive implementation (Cross-Cutting Primitives owns).
- ❌ File Safety primitive implementation (Shared Foundation owns).
- ❌ Custom retry loops in UI (use Reliability via Communication / Services boundary).
- ❌ UI-owned circuit breaker (Reliability primitive owns; UI subscribes to events).

> **القاعدة**: UI يَطلُب هذه القُدرات عبر contracts (UiServiceGateway + injected EventSubscriber); لا يَملِك semantics ولا implementation.

---

## 6. Server / Client / Standalone UI Model

> **هذا قِسم إِلزامي. UI behavior مُتَّسِق عَبر runtime topology — code path واحد عَبر modes.**

### 6.1 Client mode

**Process responsibilities**:
- UI runs on desktop client.
- UI calls **typed ApiClient** OR **UiServiceGateway** (which wraps ApiClient).
- UI **NEVER** imports repositories.
- UI **NEVER** connects to PostgreSQL.
- UI subscribes to SSE / events via Communication client `EventStreamClient`.
- UI handles disconnected / server unavailable / cert mismatch / token expired states (per §19).

**What client UI does NOT do**:
- ❌ Connect directly to PostgreSQL.
- ❌ Hold DB credentials.
- ❌ Run mutating server jobs.
- ❌ Import repositories OR BL modules expecting domain decisions.

**Configuration source**: RoleProfile reports `role='client'` ⇒ Lifecycle starts client-side components only ⇒ UiServiceGateway constructed with ApiClient backend.

### 6.2 Standalone mode

**Process responsibilities**:
- UI runs in same process as Application Services + Database + scheduler.
- UI calls Application Services **in-process** through the **same UiServiceGateway** facade.
- Same UI code path as client mode.
- No `_RemoteModule`.
- No UI → DB direct imports.
- No UI → BL direct imports.

**Boundary preservation in standalone**:
- UI still calls Application Services through Gateway (NOT Repository directly).
- Application Services still consume Repository / BL / PolicyProvider per their contract.
- BL still pure deterministic.

**Configuration source**: RoleProfile reports `role='standalone'` ⇒ Lifecycle starts everything in one process ⇒ UiServiceGateway constructed with direct Application Service backend (NOT ApiClient).

### 6.3 Server mode

**Process responsibilities**:
- Server is **headless by default** (no UI rendering).
- If any operational status UI exists (e.g., minimal tray indicator on the server PC), it is **optional operational UI**, NOT core server logic.
- UI/future MUST NOT force the server to render full desktop UI.

**Optional operational UI on server**:
- Minimal tray icon showing server status.
- Diagnostic / health display (operator-facing).
- These are OPTIONAL and may be omitted entirely without breaking server operation.

**Configuration source**: RoleProfile reports `role='server'` ⇒ Lifecycle starts server components ⇒ UiServiceGateway NOT constructed (no UI consumer).

### 6.4 Mode-independent UI code path (decision)

**Decision (final)**: UI consumes a **mode-independent UiServiceGateway facade** so screens do not know whether the backend is local Application Services or remote ApiClient.

**Rationale**:
- Eliminates conditional logic per mode in screens.
- Enables same testing strategy (mock Gateway).
- Future mode additions (e.g., HA multi-server) need only Gateway adapter, NOT screen rewrite.
- Prevents `_RemoteModule` regression (no per-screen conditional that "if client mode use proxy").

**Per §7**: `UiServiceGateway` is a Protocol-typed facade with two concrete implementations:
- **Standalone implementation**: wraps Application Services directly.
- **Client implementation**: wraps `ApiClient` (typed Communication client).

### 6.5 Forbidden topology patterns

- ❌ Per-screen conditional `if client_mode: use_proxy() else: use_repo_direct()` — eliminated by Gateway.
- ❌ Client UI directly importing Repository (`from modules import cases_db`) — REMOVED.
- ❌ Client UI hardcoding server URL or DB connection string.
- ❌ Standalone UI bypassing Gateway to call Repository directly "for performance".
- ❌ Server mode rendering full desktop UI.

### 6.6 Acceptance for topology

- [ ] Same UI screen code path works in client + standalone modes (Gateway swap).
- [ ] Static check: client UI has zero `from modules.database` / `from modules.cases_db` (etc.) imports.
- [ ] Static check: standalone UI does NOT import Repositories directly (uses Gateway).
- [ ] Static check: zero per-mode conditionals in screen code.
- [ ] Server mode boots without any UI code execution (smoke test).

---

## 7. UI Service Boundary / Gateway Architecture

> **هذا قِسم إِلزامي. UiServiceGateway = single UI-facing boundary that hides local-vs-remote details.**

### 7.1 UiServiceGateway concept

**Location**: `ui/contracts/ui_service_gateway.py` (Protocol) + `ui/adapters/standalone_gateway.py` + `ui/adapters/client_gateway.py` (concrete implementations).

**Conceptual surface**:
```
class UiServiceGateway(Protocol):
    """
    Single UI-facing boundary that hides whether backend is:
      - local Application Services (standalone mode)
      - remote ApiClient over HTTP/SSE (client mode)
    
    Same method surface for UI screens regardless of mode.
    """
    
    # ── Cases ──────────────────────────────────────────────
    def create_case(self, input: CreateCaseInput, context: IdentityContext) → CreateCaseResult: ...
    def update_case(self, input: UpdateCaseInput, context: IdentityContext) → UpdateCaseResult: ...
    def soft_delete_case(self, case_id: int, context: IdentityContext) → DeleteResult: ...
    def restore_case(self, case_id: int, context: IdentityContext) → RestoreResult: ...
    def get_case_detail(self, case_id: int, context: IdentityContext) → CaseDetail: ...
    def list_cases(self, filter: CaseFilter, context: IdentityContext) → CaseListResult: ...
    def search_cases(self, query: SearchQuery, context: IdentityContext) → SearchResult: ...
    def find_duplicates_for_form(self, key: DedupKey, context: IdentityContext) → tuple[CaseDTO, ...]: ...
    
    # ── Import ─────────────────────────────────────────────
    def analyze_import(self, input: ImportAnalyzeInput, context: IdentityContext) → ImportReport: ...
    def commit_import(
        self, report: ImportReport, options: ImportOptions, context: IdentityContext,
        cancel: CancelToken | None = None, progress: ProgressCallback | None = None,
    ) → ImportResult: ...
    
    # ── Export ─────────────────────────────────────────────
    def export_excel(self, input: ExportExcelInput, context: IdentityContext, cancel, progress) → ExportResult: ...
    def export_ical(self, input: ExportIcalInput, context: IdentityContext, cancel, progress) → ExportResult: ...
    
    # ── Notification cycle (manual) ────────────────────────
    def run_manual_cycle(self, context: IdentityContext) → CycleResult: ...
    # Client-mode delivery confirmation per §14.8.B (Batch 4 — RCG-005 / F-020 reconciliation;
    # client UI reports local NotificationDisplayAdapter outcome back to server-side
    # NotificationCycleService via Communication; standalone-mode adapter no-ops with success).
    def report_notification_delivery(
        self,
        request_id: str,
        result: NotificationDeliveryResult,
        context: IdentityContext,
    ) → None: ...
    
    # ── Jobs ───────────────────────────────────────────────
    def get_job_status(self, job_id: str, context: IdentityContext) → JobStatus: ...
    def cancel_job(self, job_id: str, context: IdentityContext) → None: ...
    
    # ── Files ──────────────────────────────────────────────
    # Case attachment download — strict `case_id: int` (Batch 4 — RCG-005 / F-021 reconciliation:
    # case attachments only; export results use download_export below).
    def upload_file(self, local_path: str, context: IdentityContext) → StagedPath: ...
    def download_file(self, case_id: int, filename: str, context: IdentityContext) → bytes: ...
    # Export result download — separate method (Batch 4 — RCG-005 / F-021 reconciliation).
    # Export results are NOT attached to a case_id; using a nullable `case_id` on
    # `download_file` would hide intent. Communication maps to its export-download endpoint;
    # ExportApplicationService produces the artifact; UI requests the bytes by export_id.
    def download_export(self, export_id: str, context: IdentityContext) → bytes: ...
    
    # ── Settings (read; mutation admin-only — see §16) ─────
    def get_settings_view(self, context: IdentityContext) → SettingsView: ...
    def update_settings(self, update: SettingsUpdate, context: IdentityContext) → SettingsView: ...   # admin
    
    # ── History ────────────────────────────────────────────
    def list_history(self, filter: HistoryFilter, context: IdentityContext) → HistoryListResult: ...
    
    # ── Status manager ─────────────────────────────────────
    def list_statuses(self, context: IdentityContext) → tuple[StatusOption, ...]: ...
    def create_status(self, input: StatusCreateInput, context: IdentityContext) → StatusOption: ...
    def delete_status(self, status_id: int, context: IdentityContext) → DeleteResult: ...   # FK-protected
    
    # ── Dead-letter / admin (if exposed) ──────────────────
    def inspect_dead_letter(self, context: IdentityContext) → DeadLetterListResult: ...   # admin
    def force_retry_dead_letter(self, case_id: int, context: IdentityContext) → RetryResult: ...   # admin
    
    # ── Auth / pairing ─────────────────────────────────────
    def pair_with_server(self, invite_uri: str) → PairResult: ...
    # LAN server discovery for first-run / pairing UX (Batch 4 — RCG-005 / F-020 reconciliation).
    # UI requests; Communication owns LAN discovery transport (UDP broadcast/listen per
    # Communication §3.20 + §22.1) and returns typed ServerInfo tuples. UI does NOT
    # implement UDP discovery itself; standalone-mode StandaloneGateway raises typed
    # OperationNotSupportedInStandaloneError (no remote server to discover when running
    # in single process; pre-auth methods are mode-incompatible — see §7.3 + Blueprint §6.6 + §6.11).
    def discover_servers(self) → tuple[ServerInfo, ...]: ...
    def get_connection_status(self) → ConnectionStatus: ...
    
    # ── Events ─────────────────────────────────────────────
    def subscribe_events(
        self,
        descriptors: tuple[str, ...] | None = None,
        owner: object | None = None,
    ) → EventSubscription: ...
    
    # ── Lifecycle ──────────────────────────────────────────
    def close(self) → None: ...   # closes underlying ApiClient or releases standalone refs
```

### 7.2 Client mode implementation

**Location**: `ui/adapters/client_gateway.py`.

```
class ClientGateway:
    """Wraps Communication's typed ApiClient."""
    
    def __init__(self, api_client: ApiClient, event_subscriber: EventSubscriber):
        self._api = api_client
        self._events = event_subscriber
    
    def create_case(self, input, context):
        return self._api.create_case(input=input, context=context)
    # ... (delegate every method to ApiClient)
    
    def subscribe_events(self, descriptors=None, owner=None):
        # Wraps Communication's EventStreamClient (SSE)
        return EventSubscription(...)
```

### 7.3 Standalone mode implementation

**Location**: `ui/adapters/standalone_gateway.py`.

```
class StandaloneGateway:
    """Wraps Application Services directly (in-process)."""
    
    def __init__(
        self,
        case_application_service,
        case_query_service,
        import_application_service,
        export_application_service,
        notification_cycle_service,
        maintenance_service,
        dead_letter_service,
        upload_staging_service,
        # ... other Application Services
        event_subscriber: EventSubscriber,
    ):
        ...
    
    def create_case(self, input, context):
        return self._case_app.create_case(input=input, context=context)
    # ... (delegate every method to corresponding Application Service)

    # Pre-auth methods (`pair_with_server`, `discover_servers`) are mode-incompatible
    # in standalone (no remote server, no LAN discovery). Per §7.1 + Blueprint §6.6:
    def pair_with_server(self, invite_uri):
        raise OperationNotSupportedInStandaloneError('pair_with_server')
    def discover_servers(self):
        raise OperationNotSupportedInStandaloneError('discover_servers')
```

### 7.4 Same method surface for UI screens

Per §6.4: screens see only `UiServiceGateway` Protocol; do NOT know which concrete implementation is wired.

```
# In ui/screens/cases_screen.py
class CasesScreen:
    def __init__(self, gateway: UiServiceGateway, context: IdentityContext):
        self._gateway = gateway
        self._context = context
    
    def on_create_clicked(self):
        result = self._gateway.create_case(input=..., context=self._context)
        # Display result; handle errors per §19
```

### 7.5 Typed inputs / results

Per Services & Jobs future §6.2 + Communication future §10.1:
- All inputs are frozen dataclass DTOs (NOT raw dicts).
- All results are frozen dataclass DTOs.
- All exceptions are typed `ServiceError` subclasses (mapped to wire errors per Communication §20.1).

### 7.6 Explicit IdentityContext

Per Communication future §11.10 (corrected) + Configuration future §6.4.1 (Batch 7 canonical):
- UI constructs `IdentityContext` at request boundary using actor / scope / source data UI knows about.
- Passes explicitly to every Gateway method.
- UI does NOT rely on ContextVars for identity / scope / authorization decisions.

```
# In UI screen:
context = IdentityContext(
    actor=getpass.getuser(),                # canonical field per Configuration §6.4.1 (NOT `user`)
    actor_kind=ActorKind.USER,              # classifies actor kind (USER for local UI)
    ip='127.0.0.1',
    scope=ui_active_scope,                  # from UI active workspace selection (UI-side state)
    source=IdentitySource.local_ui,         # canonical IdentitySource enum (NOT `ContextSource.UI`)
    request_id=uuid4().hex,
    correlation_id=uuid4().hex,             # required per Configuration §6.4.1 (typically equals request_id at UI boundary)
)
result = gateway.create_case(input=..., context=context)
```

The earlier draft form `IdentityContext(user=..., source=ContextSource.UI, ...)` (legacy field naming + non-canonical source enum) is REMOVED (Batch 10 / NEW-001-extension reconciliation).

### 7.7 No repositories exposed

Gateway methods accept / return typed DTOs. Repositories are NEVER referenced in Gateway Protocol or implementations consumed by UI.

### 7.8 No BL functions exposed

BL functions (`business_logic.deadlines.classify`, etc.) are NEVER called from UI screens or Gateway implementations consumed by UI. Application Services compose BL.

### 7.9 Error mapping to UI-friendly results

Gateway implementations catch typed `ServiceError` exceptions and either:
- Re-raise with UI-friendly subclass (e.g., `UiAuthenticationError` extending `AuthenticationError`).
- Return result with `error: ErrorDisplay | None` field (preferred for non-fatal errors).

UI screen consumes and presents per §19 error handling.

### 7.10 Progress / cancel hooks

Long-running operations (import commit, export, etc.) accept:
- `cancel: CancelToken | None` — UI passes; user cancel button calls `cancel.request()`.
- `progress: ProgressCallback | None` — UI passes; Gateway invokes per progress unit; UI marshalls to main thread.

Gateway forwards to underlying ApiClient (client mode) or Application Service (standalone mode) which uses Services WorkerPool per Services & Jobs future §22.

### 7.11 Event subscription hooks

`subscribe_events(descriptors, owner) → EventSubscription`:
- Returns subscription handle.
- Owner = UI window / screen instance.
- On owner close: subscription auto-released.

Gateway uses Communication's `EventStreamClient` (client mode) or local Eventing primitive (standalone mode).

### 7.12 What this Gateway is NOT

- ❌ Business logic (UI does not own rules).
- ❌ Use-case orchestration (Application Services own).
- ❌ Database access (Repositories own; Gateway doesn't see them).
- ❌ Communication transport (ApiClient owns; Gateway wraps).
- ❌ Caching (UI may cache briefly per screen — see §19; Gateway is pass-through).
- ❌ Validation (BL owns rules; Gateway only adapts wire shape).

### 7.13 Construction (Lifecycle composes)

```
# In Lifecycle composition root:
if role == 'client':
    api_client = ApiClient(base_url=..., token=..., cert_fingerprint=..., ...)
    event_subscriber = communication_event_subscriber(api_client)
    gateway = ClientGateway(api_client=api_client, event_subscriber=event_subscriber)
elif role == 'standalone':
    # Application Services already constructed by Lifecycle
    gateway = StandaloneGateway(
        case_application_service=case_app_service,
        ...,
        event_subscriber=local_event_subscriber,
    )
elif role == 'server':
    # No UI → no gateway
    gateway = None

# Gateway injected into UI screens
main_window = MainWindow(gateway=gateway, context=user_context)
```

### 7.14 Acceptance for UiServiceGateway

- [ ] Gateway Protocol defined with all UI-needed methods.
- [ ] Client implementation wraps ApiClient.
- [ ] Standalone implementation wraps Application Services directly.
- [ ] Same UI screen test passes against both implementations.
- [ ] Static check: zero direct Application Service imports in UI screens (use Gateway).
- [ ] Static check: zero direct ApiClient imports in UI screens (use Gateway).
- [ ] Static check: zero Repository imports in UI screens.
- [ ] Static check: zero BL function imports in UI screens.
- [ ] Test: standalone Gateway calls correct Application Service per method.
- [ ] Test: client Gateway calls correct ApiClient method per method.

---

## 8. Presentation State Architecture

### 8.1 Decision (final)

**Use explicit presentation-state objects per major screen / workflow.**

- Keep PyQt widgets thin (rendering + input only).
- Keep state transitions testable outside widgets.
- Do NOT force a framework pattern name (MVVM / MVC / MVI) if it adds confusion.
- Preserve current visual appearance.

### 8.2 Why explicit presentation-state objects

**Rationale**:
- Current weakness: view + state + behavior in one class (window monoliths) — testing impossible.
- Pattern names (MVVM, etc.) carry framework baggage; we want the *separation*, not the dogma.
- Explicit state objects = testable + Qt-independent + deterministic.

### 8.3 Per-screen / per-workflow state object (conceptual)

For each major screen:
```
@dataclass
class CasesScreenState:
    """Presentation state for CasesScreen.
    
    Pure Python. Zero PyQt imports. Testable in isolation.
    Mutated only via well-defined actions; widgets observe state changes.
    """
    rows: tuple[CaseDTO, ...] = ()
    filter: CaseFilter = CaseFilter()
    sort: tuple[str, ...] = ()
    selection: frozenset[int] = frozenset()
    is_loading: bool = False
    error: ErrorDisplay | None = None
    connection_state: ConnectionStatus = ConnectionStatus.UNKNOWN
    pagination_cursor: str | None = None
```

### 8.4 Actions / intents

User actions translate to **actions** that mutate state:
```
class CasesScreenActions:
    def __init__(self, gateway: UiServiceGateway, state: CasesScreenState, context: IdentityContext):
        ...
    
    def request_refresh(self) → None:
        """Triggered by user 'refresh' button OR cases.added/updated event."""
        self._state.is_loading = True
        result = self._gateway.list_cases(filter=self._state.filter, context=self._context)
        self._state.rows = tuple(result.cases)
        self._state.is_loading = False
    
    def apply_filter(self, new_filter: CaseFilter) → None:
        self._state.filter = new_filter
        self.request_refresh()
    
    def select_row(self, case_id: int) → None:
        self._state.selection = self._state.selection | {case_id}
    
    def request_delete_selected(self) → DeleteResult:
        # Confirmation handled by widget (default = No per §15)
        # Delete via Gateway:
        for case_id in self._state.selection:
            self._gateway.soft_delete_case(case_id, self._context)
        self.request_refresh()
```

### 8.5 Widget binding

Widgets observe state and render:
```
class CasesScreen(BaseWindow):
    def __init__(self, state: CasesScreenState, actions: CasesScreenActions, ...):
        self._state = state
        self._actions = actions
        self._build_ui()
        self._bind_state_to_widgets()
    
    def _on_refresh_clicked(self):
        self._actions.request_refresh()
    
    def _bind_state_to_widgets(self):
        # When state changes (via Eventing or action), re-render
        self._refresh_table()
    
    def _refresh_table(self):
        # Read state.rows + render TableCard
        self._table_widget.set_rows(self._state.rows)
```

### 8.6 Main-thread update boundary

- Actions may execute on worker threads (e.g., Gateway call returns from network).
- State mutation must marshall to main thread before widget binding triggers re-render.
- Implementation: actions run async; result delivered via injected `MainThreadDispatcher` (Eventing primitive's main-thread marshaller).

### 8.7 Test strategy

**State objects testable WITHOUT Qt**:
```
def test_cases_screen_apply_filter():
    gateway = MockGateway()
    state = CasesScreenState()
    context = TEST_CONTEXT
    actions = CasesScreenActions(gateway=gateway, state=state, context=context)
    
    actions.apply_filter(CaseFilter(scope='workspace_a'))
    
    assert state.filter.scope == 'workspace_a'
    assert gateway.list_cases_called_with == (CaseFilter(scope='workspace_a'), context)
```

### 8.8 What this is NOT

- ❌ NOT MVVM (no two-way binding framework).
- ❌ NOT MVI (no reducer pattern requirement).
- ❌ NOT a state management library (no Redux / MobX / etc.).
- ✅ Just: state object + actions object + widget that observes.

### 8.9 Visual preservation (mandatory cross-reference)

Per §2: presentation-state separation MUST NOT change visual appearance. Widgets render the same way; only the source of state is reorganized.

### 8.10 Forbidden in presentation state

- ❌ PyQt6 imports inside state objects.
- ❌ Direct Repository / BL / Database calls in state objects.
- ❌ Direct `event_bus.publish` from state objects.
- ❌ Module-level state singletons (per-screen instance state).
- ❌ Hidden mutation from worker threads without main-thread marshalling.

### 8.11 Acceptance for presentation state

- [ ] Per-screen state object defined as frozen-or-dataclass with explicit fields.
- [ ] Per-screen actions object defined with explicit methods.
- [ ] State object zero PyQt imports.
- [ ] Actions object zero PyQt imports.
- [ ] Test: state mutation via actions produces expected state without Qt.
- [ ] Test: widget binding re-renders when state changes (via Eventing / direct invocation).
- [ ] Static check: zero PyQt6 imports in state / actions modules.

---

## 9. Main Window Architecture

### 9.1 Future main_window responsibilities

- **Navigation shell**: window frame, menu bar, sidebar drawer, status area.
- **Table area**: hosts CasesScreen / TableWidget.
- **Sidebar**: hosts SidebarDrawer.
- **Toolbar / actions**: delegates to Gateway via screen actions.
- **Status area**: connection status indicator (subscribes to `RPC_DISABLED` / `RPC_ENABLED` / `circuit_breaker.*` / `db.health_degraded`).
- **Event subscription**: subscribes to events relevant to cross-screen coordination.
- **Selected row state**: managed by CasesScreenState (not main_window).
- **Refresh behavior**: triggered by events OR user action; delegated to screen actions.

### 9.2 What main_window does NOT do

- ❌ Database queries (delegates to Gateway).
- ❌ BL decisions (delegates to Application Service via Gateway).
- ❌ Service orchestration beyond calling Gateway methods.
- ❌ Schema mutation (REMOVED from UI).
- ❌ Engine lifecycle (REMOVED from UI).
- ❌ Direct Repository imports.

### 9.3 Split monolith approach

Current `main_window.py` is 2,891 lines monolithic. Future split:

```
ui/
  windows/
    main_window/
      main_window.py              # Shell only (window frame + composition)
      main_window_state.py        # Presentation state for shell-level concerns (active scope, connection status)
      main_window_actions.py      # Shell-level actions (scope switch, navigate)
      stat_cards/
        stat_cards_widget.py      # Visual stat cards (extracted from inline _StatCard)
        stat_cards_state.py
        stat_cards_actions.py
      background/
        background_widget.py      # Custom background painting (extracted from inline _BackgroundWidget)
```

**Per-component**:
- `main_window.py` ≤ 500 lines (warning) / ≤ 800 lines (failure).
- Each extracted component ≤ 300 lines.

### 9.4 Composition

Main window composes:
- CasesScreen (table area).
- SidebarDrawer (sidebar).
- StatCardsWidget (status area).
- ConnectionStatusIndicator (status area).
- TrayDisplayAdapter (subscribes; no direct main_window dependency).
- NotificationDisplayAdapter (subscribes; no direct main_window dependency).

### 9.5 Visual preservation (mandatory)

Per §2: main window appearance preserved exactly:
- Same window shape / corners / shadows.
- Same sidebar drawer animation.
- Same stat cards visual.
- Same background gradient.
- Same toolbar layout.
- Same status indicator position / appearance.

### 9.6 Existing search / filter workflows

Preserved at user-facing level:
- Search box position + behavior.
- Filter popup cascading interaction.
- Clear filter button.
- Refresh trigger.

Internal implementation may reorganize (CasesScreenActions calls Gateway), but UX unchanged.

### 9.7 Forbidden in main_window

- ❌ `from modules import cases_db / history_db / ...` (use Gateway).
- ❌ `database.X(...)` calls (use Gateway).
- ❌ `event_bus.publish(...)` direct (use injected EventPublisher via screen actions).
- ❌ Inline `_StatCard` / `_BackgroundWidget` definitions (extract to separate modules).
- ❌ Multi-step workflow orchestration (delegate to actions / Gateway).

### 9.8 Acceptance for main window

- [ ] Main window file ≤ 500 lines (warning).
- [ ] Visual regression: main_window pixel-equivalent before/after refactor.
- [ ] Static check: zero Repository imports in main_window.
- [ ] Static check: zero `database.X` direct calls.
- [ ] Static check: zero `event_bus.publish` direct.
- [ ] Test: scope switch action calls Gateway with correct scope.
- [ ] Test: connection status indicator updates on `RPC_DISABLED` / `RPC_ENABLED` events.

---

## 10. Table / Search / Filter Architecture

### 10.1 TableCard / TableWidget visual preservation

Per §2: same custom rendering preserved:
- `paintEvent` + `QRadialGradient` for card backgrounds.
- Same row height, padding, font.
- Same column header style.
- Same selection highlight color.

### 10.2 Typed table row DTOs

```
@dataclass(frozen=True)
class CaseDTO:
    """Display-ready DTO for table row.
    
    Already enriched by CaseQueryService with status (BL.classify) + computed fields.
    UI does NOT call BL.classify; receives ready data.
    """
    case_id: int
    scope: str
    columns: dict[str, object]   # dynamic per column_meta
    status: DeadlineStatus       # from BL via CaseQueryService
    days_remaining: int | None   # from BL
    version: int                 # for OCC display
```

### 10.3 No repository direct query

Per §5.2 + §7:
- Table widget receives DTOs from `gateway.list_cases(filter, context) → CaseListResult`.
- TableWidget NEVER calls Repository.
- Filter / sort applied at backend (Gateway → Application Service → Repository).

### 10.4 Filter state

Per §8: filter is part of CasesScreenState.

```
@dataclass(frozen=True)
class CaseFilter:
    scope: str | None = None
    status_filter: tuple[DeadlineStatus, ...] = ()
    search_text: str = ''
    column_filters: tuple[ColumnFilter, ...] = ()
    date_range: DateRange | None = None
```

### 10.5 Search state

Search text is part of CaseFilter. UI debounces (visual concern), then triggers `actions.apply_filter(new_filter)`.

### 10.6 Server-side vs client-side filtering decision

**Decision**: server-side filtering (per Gateway → Application Service → Repository).

**Rationale**:
- Client mode: filtering on server avoids large data transfer.
- Standalone mode: filtering at Application Service / Repository preserves clean boundary.
- Consistent code path.

**Exception**: small in-memory filtering for already-loaded UI state (e.g., quick selection toggle) — NOT a domain filter.

### 10.7 Strict filter semantics

Per current behavior: filters are AND across columns; OR within multi-select for same column.

Preserved at Gateway / Application Service interpretation (UI passes filter spec; backend interprets).

### 10.8 Cascading FilterPopup behavior

Preserved current behavior:
- FilterPopup query distinct values per column.
- Cascading: selecting status filter updates available date ranges.
- Loading indicator (improvement opportunity per current §4.3 — add spinner).

### 10.9 FTS / trigram results display

Server-side FTS / trigram results returned via `gateway.search_cases(query, context) → SearchResult`.

UI displays results in same TableCard format.

### 10.10 Empty / error / loading states

Per §8.3 CasesScreenState:
- `is_loading: bool` → show loading spinner.
- `error: ErrorDisplay | None` → show error banner.
- Empty `rows: tuple[]` → show "No cases found" empty state.

### 10.11 Event-driven refresh

Per §20:
- Subscribe to `cases.added` / `cases.updated` / `cases.restored` / `cases.soft_deleted` events.
- On event: trigger `actions.request_refresh()`.
- Debounce: coalesce multiple events within 500ms (improvement; configurable).

### 10.12 No hidden DB calls

- Static check: zero Repository imports in table_widget / sidebar / filter_popup modules.
- Static check: zero `database.X` calls in table modules.

### 10.13 Visual preservation

Per §2: TableCard visual identity preserved exactly:
- Card shape + shadow + gradient.
- Row content layout.
- Column header style.
- Selection highlight.
- Empty state visual.

### 10.14 Cell editing race (current weakness §4.2 — to address)

Current: inline edit + concurrent CASE_UPDATED → editor loses content.

**Future direction**: 
- During edit mode: pause refresh for that row.
- On save: refresh after.
- On external update event for same row: show "row updated externally; reload?" prompt (preserves OCC visible conflict).

### 10.15 Acceptance for table / search / filter

- [ ] Visual regression: TableCard pixel-equivalent before/after refactor.
- [ ] Static check: zero Repository imports in table modules.
- [ ] Static check: zero `event_bus.publish` direct in table modules.
- [ ] Test: filter change → Gateway called with new filter.
- [ ] Test: cases.added event → table refreshes with new row.
- [ ] Test: cell edit + concurrent update event → user prompted to reload (no silent loss).

---

## 11. Record Form / Case Editing Architecture

### 11.1 Create / edit form

Per §2 visual preservation: same form layout + field grouping + tab order + attachment area.

### 11.2 Typed form state

Per §8: RecordFormState frozen dataclass.

```
@dataclass
class RecordFormState:
    case_id: int | None = None              # None for create; int for edit
    fields: dict[str, object] = field(default_factory=dict)  # column_name → value
    file_specs: tuple[FileSpec, ...] = ()
    general_files: tuple[str, ...] = ()
    original_version: int | None = None     # for OCC
    dirty_fields: frozenset[str] = frozenset()
    is_loading: bool = False
    error: ErrorDisplay | None = None
    occ_conflict: OccConflict | None = None  # for visible conflict display
```

### 11.3 Validation layering

Per §5.1 + Manifest §6 anti-pattern (duplicate validation):

| Layer | Validates | Owner |
|-------|-----------|-------|
| **UI** | Input completeness / format hints (e.g., required field has value, date format pattern matches) | UI screen |
| **Domain (BL)** | Date parsing rules, dedup semantics, status validation, CLI-07 auto-clear | BL.validate_case_row (called by Application Service) |
| **Storage (Database)** | Foreign keys, unique constraints, OCC version | Repository |

**UI validation is HINT only** — final word is BL via Application Service.

### 11.4 UI field validation vs domain validation

- UI shows "Required field" hint when empty (visual UX).
- UI shows "Date format: DD/MM/YYYY" hint near date field (visual UX).
- UI does NOT decide whether the date is valid (BL parses; returns parsed date OR error).
- UI displays BL validation errors per field after submit attempt.

### 11.5 OCC conflict presentation

Per current §1.3 + §2.1 BaseWindow:
- On save, Gateway returns either `UpdateCaseResult` (success) or raises `VersionConflictError`.
- UI catches `VersionConflictError`:
  - Shows visible "Edited externally" message.
  - Offers "Reload" button: re-fetches case via `gateway.get_case_detail(case_id, context)`.
  - Offers "Discard my changes" option.
  - Does NOT silently overwrite.

### 11.6 File attachment UI

- File picker (QFileDialog).
- Multiple attachment support per existing UX.
- Upload via `gateway.upload_file(local_path, context)` (per §17 + Communication §17).
- Returns `StagedPath` reference.
- UI passes `StagedPath` in `FileSpec` to `gateway.create_case` / `gateway.update_case`.

### 11.7 Save / cancel behavior

- Save → `gateway.create_case(input, context)` or `gateway.update_case(input, context)`.
- Cancel → confirmation if dirty (per current behavior).
- On success → close form + emit `cases.added` / `cases.updated` (handled by Application Service post-commit, NOT UI).

### 11.8 Dirty state

`RecordFormState.dirty_fields` tracks per-field changes. Used for:
- Cancel confirmation.
- Save button enable/disable.
- Field-level visual indicator (preserved current).

### 11.9 Confirmation dialogs

Per §15:
- Destructive default = No.
- Yes / No explicit.
- Enter / Space safe (default action is safe).

### 11.10 Error display

- Field-level errors: inline next to field.
- Form-level errors: error banner at top of form.
- Service errors: per Architecture §19 mapping.

### 11.11 Visual preservation (mandatory)

Per §2: record form appearance preserved exactly.

### 11.12 Forbidden in record form

- ❌ `from modules import cases_db` (use Gateway).
- ❌ `from modules import file_manager` (use Gateway upload).
- ❌ `from modules import case_service` direct (use Gateway).
- ❌ `from modules import column_meta_db` (use Gateway / receive metadata snapshot).
- ❌ `business_logic.X` direct calls (BL composed by Application Service).
- ❌ `history_db.log` direct (Application Service writes audit via Database contract).
- ❌ `event_bus.publish` direct (Application Service publishes via post-commit hook).
- ❌ Silent overwrite on OCC conflict.

### 11.13 form NOT rebuilt on COLUMNS_CHANGED (current weakness §4.4 — to address)

Current: form opens → admin changes columns → form stale.

**Future direction**:
- Subscribe to `column_meta.changed` / `settings.changed` events.
- On event: prompt user "Schema changed. Save your work and reopen form? [Save & Reopen | Continue with stale form]".
- Preserves user work; surfaces schema drift.

### 11.14 Acceptance for record form

- [ ] Visual regression: form pixel-equivalent before/after refactor.
- [ ] Static check: zero Repository / BL / database direct imports.
- [ ] Test: OCC conflict on save → visible message + reload option.
- [ ] Test: dirty cancel → confirmation prompt.
- [ ] Test: file attach → Gateway upload called; StagedPath in FileSpec.
- [ ] Test: COLUMNS_CHANGED event → user prompted (no silent stale form).
- [ ] Test: per-changed-field audit (3 fields → 3 audit rows verified at Database via Application Service).

---

## 12. Import Workflow UI Architecture

### 12.1 Import wizard / window presentation

Per §2 visual preservation: same step flow + button placement + progress display.

### 12.2 File selection

- File picker (QFileDialog) for Excel file.
- Validation hints (file extension, size) — UI hints only.

### 12.3 Upload / staging behavior through Gateway

- `gateway.upload_file(local_path, context) → StagedPath` — for client mode (server-readable path).
- For standalone mode: same Gateway call → returns local path (Application Service may skip staging).

### 12.4 Column mapping UI

- Display detected columns from parsed file.
- Map to canonical roles (essential roles: trademark_name, app_no, country, deadline).
- Display column_meta snapshot (server-provided).

### 12.5 Analyze import result display

- Call `gateway.analyze_import(input, context) → ImportReport`.
- ImportReport includes:
  - `new_count`, `duplicate_count`, `error_count`.
  - `fixable_items` (for ImportIssueInspector).
  - `warnings`.
  - `snapshot.generation` (F-017 generation guard data — for commit verification).

### 12.6 ImportIssueInspector

Per §2 visual preservation + current 15:
- Column-by-column issue presentation.
- Multi-correction flow.
- "Apply correction" button per row.
- "Skip" / "Edit" actions.

### 12.7 Date confirmation behavior (F-039 preserved)

Per current §2.12:
- BL.validate_case_row detects suspicious date (median_year < 1970).
- ValidationResult includes `fixable_items` with `code='SUSPICIOUS_DATE'`.
- ImportIssueInspector displays for user confirmation.
- User clicks "Confirm dates" → re-analyze with confirmation flag.

### 12.8 Warnings vs blocking errors

- `fixable_items` (e.g., suspicious date, unparseable status name) → BLOCKING. UI shows inspector.
- `warnings` (e.g., formula scrubbed, control char rejected) → INFORMATIONAL. UI shows banner.

### 12.9 Pre-import backup visibility

Per current §1.9 + §0 + Services & Jobs future §11.9:
- Pre-import backup is **mandatory** at Application Service / Database level.
- If backup fails: `BackupRequiredError` → UI displays "Backup unavailable; check disk space" + abort.
- UI shows backup status (e.g., "Pre-import backup created at ...path...") in result display.

### 12.10 Commit import job / progress

Per §17 + Services & Jobs future §22:
- `gateway.commit_import(report, options, context, cancel, progress) → ImportResult`.
- Long-running operation:
  - In client mode, ClientGateway / ApiClient MAY internally receive `JobSubmitResponse(job_id, status='pending')` from Communication and poll status to completion.
  - In standalone mode, Application Service MAY run synchronously with progress callback.
  - UI screens still receive `ImportResult` from the Gateway in BOTH modes; the remote `job_id` is transport detail, not screen-level contract.
- UI shows progress bar + cancel button.

### 12.11 Cancellation

- User clicks "Cancel" → `cancel.request()`.
- Application Service cancels at next batch boundary.
- ROLLBACK transaction (per Services & Jobs future §11.10 — Cancel = ROLLBACK).
- UI displays "Cancelled" + count `(0, 0, 0, 0)`.

### 12.12 Rollback / error presentation

- `ImportFailedError` → UI displays:
  - Error message.
  - Backup path (for user reference / restoration).
  - "Show details" option (typed error code + correlation_id).
- `StaleSnapshotError` → UI displays "Schema changed during analysis; please re-analyze".

### 12.13 Final result display

On success:
- Display `ImportResult(inserted, updated, skipped, statuses_added, backup_path)`.
- Trigger table refresh via `cases.added` event subscription.
- "Close" or "Import another file" action.

### 12.14 Event refresh after import

- `import.completed` event published by Application Service (per Services & Jobs future §11.15 — solves caller-publishes KNOWN LIMITATION).
- UI subscribes via Gateway events.
- Triggers main_window table refresh.

### 12.15 UI does NOT own import logic (mandatory)

- ❌ UI does NOT validate import rows (BL.validate_case_row owns).
- ❌ UI does NOT compute duplicate keys (BL.compute_dedup_key owns).
- ❌ UI does NOT decide atomic transaction boundaries (Database transaction contract owns).
- ❌ UI does NOT execute pre-import backup (Database contract owns; Application Service requests).
- ❌ UI does NOT mutate column_meta (REMOVED — Application Service / Configuration governs).

### 12.16 What UI displays / blocks / continues based on Service results

- `fixable_items` present → block; show inspector.
- `errors` (blocking) → block; show error.
- `warnings` (informational) → show banner; allow continue.
- Backup failure → block; show abort message.
- Generation mismatch → block; prompt re-analyze.
- Cancel → display cancelled; refresh table (no rows added).
- Success → display result + refresh.

### 12.17 Preserved markers

- F-038 (cross-mode dataclass): `ImportReport` / `WriteResult` / `FileSpec` / `SaveResult` imported from `rpc_types` (preserved current behavior — applies to legacy `_RemoteModule` migration shim only; new ApiClient uses typed Pydantic schemas).
- F-039 (user-confirmed dates): preserved at BL + UI inspector.
- CR-01 (atomic import): preserved at Database transaction; UI displays guarantee.
- F-017 (atomic snapshot): preserved at Application Service; UI displays generation mismatch as re-analyze prompt.

### 12.18 Visual preservation (mandatory)

Per §2: import wizard + inspector appearance preserved exactly.

### 12.19 Forbidden in import workflow UI

- ❌ `from modules import import_writer / import_validator / excel_importer` direct.
- ❌ `from modules import column_meta_db` for ALTER TABLE operations.
- ❌ `business_logic.X` direct validation calls.
- ❌ Inline backup file write.
- ❌ Inline transaction control (`BEGIN IMMEDIATE` etc.).
- ❌ UI deciding to skip backup or override generation guard.

### 12.20 Acceptance for import workflow

- [ ] Visual regression: import wizard + inspector pixel-equivalent before/after.
- [ ] Static check: zero `import_writer` / `import_validator` direct imports in UI.
- [ ] Static check: zero `column_meta_db.add_column` in UI.
- [ ] Test: analyze with fixable_items → inspector displayed.
- [ ] Test: F-039 suspicious date → user confirmation prompt.
- [ ] Test: commit cancel → ROLLBACK + (0,0,0,0) display.
- [ ] Test: import.completed event → table refreshed.
- [ ] Test: backup failure → abort with user-facing message.
- [ ] Test: generation mismatch → re-analyze prompt.

---

## 13. Export Workflow UI Architecture

### 13.1 Export request UI

Per §2 visual preservation: same export buttons + dialog layout.

### 13.2 Progress display

Long-running export:
- `gateway.export_excel(input, context, cancel, progress) → ExportResult`.
- In client mode, ClientGateway / ApiClient MAY internally receive `JobSubmitResponse(job_id)` from Communication, observe completion/status, and surface the typed export completion metadata needed for the follow-up download step.
- In standalone mode, ExportApplicationService MAY run synchronously and return the final `ExportResult` directly.
- UI screens keep the same Gateway-level contract in BOTH modes; remote `job_id` handling is hidden behind the Gateway / ApiClient boundary.
- UI shows progress bar + estimated time + cancel button.

### 13.3 Cancellation

- User clicks "Cancel" → `cancel.request()`.
- Application Service cancels; partial file deleted.
- UI displays "Cancelled".

### 13.4 Save location selection

- Before submitting the export request, UI prompts for save location (`QFileDialog`).
- For client mode: UI keeps the chosen path, then uses the client-mode completion / status flow to obtain `export_id` and downloads the artifact via `gateway.download_export(export_id=export_id, context=context)`.
- For standalone mode: UI passes the chosen path in `ExportExcelInput.target_path`; backend writes directly there and the result reports the written path.

### 13.5 Completion / error display

- Success: "Exported to {path}" + "Open file" button.
- Error: typed error message + correlation_id.

### 13.6 Formula injection warning

Per current Excel export defenses (Batch 08 / Snake.md 7.24 + ASC-01 + F-014):
- Formula injection prevention is at Excel formatter (Services & Jobs future §12.4).
- UI displays nothing special; export result is safe.

### 13.7 No file-write logic inside UI except user path selection

- UI: open `QFileDialog`; receive user-chosen path.
- Client mode: UI uses the Gateway only; it does NOT build raw URLs. After export completion yields `export_id`, UI calls `download_export(export_id, context)` and persists the returned bytes to the chosen path as a thin transport-edge write.
- Standalone mode: backend writes directly to the user-chosen path (or stages via Gateway where the flow requires download).

### 13.8 Backend / export service owns generation

Per Services & Jobs future §12 (ExportApplicationService):
- ExportApplicationService composes Repository read + BL enrichment + formatter service + atomic write.
- UI consumes typed result; does NOT generate file.

### 13.9 Visual preservation

Per §2: export dialog appearance preserved.

### 13.10 Forbidden in export UI

- ❌ `from modules import excel_exporter / ical_exporter` direct.
- ❌ Export generation / formatter-side file-write logic in UI (`open(path, 'w').write(...)`) instead of using the Gateway / backend flow. The only allowed write is the thin client-mode persistence of bytes returned by `download_export(export_id, context)` at the transport edge.
- ❌ BL classification calls in UI export code.

### 13.11 Acceptance for export

- [ ] Visual regression: export dialog pixel-equivalent.
- [ ] Static check: zero `excel_exporter` / `ical_exporter` direct imports in UI.
- [ ] Test: export Excel → Gateway called; result returned.
- [ ] Test: client-mode export completion yields `export_id`; UI calls `gateway.download_export(export_id, context)` to fetch export bytes.
- [ ] Test: export download does NOT call `gateway.download_file(...)`.
- [ ] Test: case attachment download continues to use `gateway.download_file(case_id, filename, context)`.
- [ ] Static check: no active `gateway.download_file(case_id=None, ...)` / `download_file(case_id=None, ...)` UI examples outside explicit historical resolution notes / audit history.
- [ ] Test: cancel mid-export → "Cancelled" displayed; partial file removed.
- [ ] Test: round-trip — export then re-import → no data loss.

---

## 14. Notification / Tray / Dialog UI Architecture

> **هذا قِسم إِلزامي. UI implements the NotificationDisplayAdapter port (per Services & Jobs future §9 + Manifest §4.10). Services & Jobs owns dispatch orchestration; BL owns notification decision; UI owns visual display only.**
>
> **CRITICAL — call path differs by topology**:
> - **Standalone mode** (UI + Services in the same process): Services NotificationDispatcher MAY call the local UI NotificationDisplayAdapter directly through the approved port (see §14.8.A).
> - **Client/server mode** (UI on client, Services on headless server): server-side Services MUST NOT call any UI NotificationDisplayAdapter directly. The server-side NotificationCycleService / NotificationDispatcher publishes a typed notification display request/event, Communication transports it to clients via the approved SSE/Eventing path, and the client UI invokes ITS OWN NotificationDisplayAdapter on the UI thread (see §14.8.B).
>
> Services NEVER imports PyQt / tray / QMessageBox / UI widgets in either mode (§14.4). The "Services calls adapter" wording everywhere in this section is shorthand for the **local in-process** call path (standalone) — the cross-process path goes through Eventing/Communication (§14.8.B).

### 14.1 NotificationDisplayAdapter (UI implements port)

Per Services & Jobs future §9.2 + Manifest §4.10 split:
```
class NotificationDisplayAdapter(Protocol):
    """Defined by Services & Jobs (services/contracts/notification_display.py).
    Implemented by UI (ui/adapters/notification_display.py).
    
    Invocation path differs by topology (see §14.8):
      - standalone: Services dispatcher invokes the local UI adapter directly (same process).
      - client/server: server publishes a notification display event; Communication
        transports to the client; the CLIENT UI invokes its OWN local adapter.
    
    The adapter Protocol itself is invoked ONLY in-process by whatever side hosts
    both Services and UI. Server-side Services never invokes a remote adapter."""
    
    def show_modal(self, cases: tuple[CaseNotificationItem, ...], ...) → ModalDisplayResult: ...
    def show_tray_balloon(self, title: str, body: str) → BalloonResult: ...
    def show_system_notification(self, title: str, body: str) → SystemNotificationResult: ...   # future
```

UI implementation in `ui/adapters/notification_display.py` is the ONLY PyQt6-importing module that depends on Services dispatch contracts.

### 14.2 Tray display adapter

Per current 20 + Manifest §4.16:
- `tray.py` MOVED from `modules/` to `ui/tray.py`.
- Subscribes to events: `circuit_breaker.opened` / `closed`, `db.health_degraded`, `RPC_DISABLED`, `RPC_ENABLED`.
- Updates tray icon state (normal / warning / critical / disconnected).
- Tray menu actions delegate to MainWindow / Gateway.

### 14.3 Modal notification display

UI's NotificationDisplayAdapter implementation:
- Renders QDialog (preserved current notifier.py UX).
- Singleton sentinel preserved (F-001 + NTF-02 + CLI-13).
- Main-thread enforcement preserved (G-7).
- Per-PC opt-out check (R3-6) — adapter consults Configuration via injected ConfigStore.
- Per-row scope resolution (F-006) — adapter receives scope-resolved DTOs from Service.
- BaseWindow inheritance forbidden (preserved tripwire — current 04 + 31 §2.1).
- Action logging before close — adapter calls injected `audit_writer.write_notification_action` (per Services & Jobs future §9.11).

### 14.4 No Services importing PyQt

Per Services & Jobs future §9.3 + Manifest §6:
- `services/` package has ZERO PyQt6 imports.
- Services dispatcher uses NotificationDispatcher port; UI's NotificationDisplayAdapter implements.
- Verification: static check.

### 14.5 UI owns visual display only

- UI does NOT decide whether to dispatch notification (BL.decide_notification owns).
- UI does NOT decide which cases are eligible (NotificationCycleService owns).
- UI does NOT mark notified (CasesRepository owns; Application Service calls).
- UI ONLY renders modal / tray balloon when called via NotificationDisplayAdapter.

### 14.6 Services owns dispatch orchestration

Per Services & Jobs future §6.6 + §9:
- `NotificationDispatcher` port (Services-owned).
- `NotificationCycleService` invokes dispatcher per case.
- The dispatcher's *delegation target* depends on topology (per §14.8):
  - **Standalone**: dispatcher delegates to the local in-process `NotificationDisplayAdapter` (UI's implementation living in the same process).
  - **Client/server**: dispatcher delegates to a server-side `NotificationEventEmitter` adapter that publishes a typed `notification.display_requested` event (cross_process=True); Communication transports; the CLIENT UI subscribes and invokes ITS OWN local NotificationDisplayAdapter.
- Result returned to NotificationCycleService for dead-letter handling on failure (see §14.8 for per-mode failure semantics).

### 14.7 BL owns notification decision

Per Services & Jobs future §6.6 + BL future §9:
- `business_logic.notifications.decide_notification(input) → NotificationDecision`.
- UI does NOT call BL.
- NotificationCycleService composes BL + Repository + Dispatcher.

### 14.8 Topology-specific dispatch flow

The dispatch path differs by runtime topology. Both paths preserve the same ownership rules: **BL decides eligibility**, **Services orchestrates the cycle and dispatch**, **UI owns visual display only**, **Communication transports cross-process events**, and **Services NEVER imports PyQt / tray / QMessageBox / UI widgets**.

#### 14.8.A Standalone mode (UI + Services in same process)

```
NotificationCycleService.run_cycle (in-process)
  → BL.classify(...) + BL.decide_notification(...)        [BL eligibility, per §14.7]
  → CasesRepository.mark_notified_batch(...)              [via Application Service; Database owns]
  → NotificationDispatcher.dispatch(NotificationRequest)  [Services orchestration]
      → NotificationDisplayAdapter.show_modal(...)        [in-process UI adapter; UI thread]
        ↳ implemented in ui/adapters/notification_display.py
  → on dispatch failure → BL.classify_dead_letter(...) → DeadLetterService.enqueue(...)
```

- Services and UI live in the same process ⇒ the dispatcher MAY call the local UI NotificationDisplayAdapter through the approved port.
- Adapter execution is marshalled to the Qt main thread (G-7 preserved) by the adapter implementation itself.
- All current preserved markers (F-001 sentinel, NTF-02 ordering, CLI-13 rollback, R3-6 per-PC opt-out, F-006 per-row scope, LO-7 view_details guard, BaseWindow tripwire) preserved at the adapter (per §14.3).

#### 14.8.B Client/server mode (UI on client, Services on headless server)

```
[Server]
NotificationCycleService.run_cycle
  → BL.classify(...) + BL.decide_notification(...)        [BL eligibility, per §14.7]
  → CasesRepository.mark_notified_batch(...)              [via Application Service; Database owns]
  → NotificationDispatcher.dispatch(NotificationRequest)  [Services orchestration]
      → NotificationEventEmitter (server-side adapter that implements the Dispatcher port)
        publishes event_publisher.publish_after_commit(
            event = NOTIFICATION_DISPLAY_REQUESTED_EVENT(
                cases=[...display-ready DTOs, scope-resolved per F-006...],
                request_id=<uuid>,         # for client-side idempotency dedup
                target_scope=<scope>,      # so client filters by user's active workspace if needed
            ),
            commit_hook=...,
        )
  → on dispatch failure (no client connected, transport down, etc.) →
      BL.classify_dead_letter(...) → DeadLetterService.enqueue(...)

         [Communication transport: SSE — per Cross-Cutting Eventing + Communication future §14]
                                ↓

[Client]
EventStreamClient receives event over SSE
  → publishes locally via injected EventPublisher
  → CLIENT UI subscriber (NotificationDisplayCoordinator on client UI thread):
      → consults Configuration via Gateway: per-PC opt-out (R3-6) preserved client-side
      → consults Configuration: client active workspace / role filter (only display if relevant to this client)
      → invokes the LOCAL CLIENT-SIDE NotificationDisplayAdapter.show_modal(...)
            ↳ implemented in ui/adapters/notification_display.py on the client
      → reports delivery / failure back to server via Gateway:
            gateway.report_notification_delivery(request_id, result, context)
              → server-side Application Service marks delivered OR routes to dead-letter
                via the SAME BL.classify_dead_letter + DeadLetterService path used in 14.8.A
```

**Key constraints in client/server mode**:
- Server-side Services **MUST NOT** call any UI NotificationDisplayAdapter directly (server is headless; no UI exists).
- Server-side Services **MUST NOT** import PyQt / tray / QMessageBox (static check per §14.4 + §14.10).
- The server-side `NotificationEventEmitter` adapter is a Services-side adapter that implements the Dispatcher port by **publishing an event** — it has zero UI dependency.
- The client UI subscriber (`NotificationDisplayCoordinator`) is the only place that knows about the local NotificationDisplayAdapter on the client side.
- Per-PC opt-out (R3-6) is enforced client-side (each client PC has its own `notifications_enabled_on_this_pc` setting via Configuration).
- F-006 per-row scope resolution is performed server-side BEFORE event publication (server has access to ColumnMetaRepository); the event payload carries display-ready DTOs, so the client UI receives ready data and never resolves scope itself.
- Delivery confirmation flows back to the server so the dead-letter mechanism (Services & Jobs future §10) treats client-mode delivery the same way it treats local dispatch — failure on the client (e.g., adapter unavailable, opt-out) is reported and the case enters the dead-letter queue for retry.

#### 14.8.C Deferred behavior (if cross-process visual notification is NOT in the first implementation)

If the cross-process notification flow in §14.8.B is **not** implemented in the first release of the new Communication / UI integration, client/server mode MUST adopt an explicit, safe, user-visible deferred behavior — **never silent failure**:

1. **Server-side Services**: continues to run NotificationCycleService normally (BL eligibility, mark-notified, dead-letter classification). The server-side dispatcher uses a `DeferredNotificationDisplayDispatcher` that:
   - Does NOT call any UI adapter (no UI exists on server).
   - Does NOT crash, raise, or "fail" silently.
   - Records the unsent visual notification (e.g., into a server-side per-case "pending visual notification" indicator that clients can query OR into the existing audit log via the standard Application Service path).
   - Returns a `DispatchResult(success=True, delivery_target=DEFERRED_CROSS_PROCESS)` so the cycle proceeds.
   - Mark-notified status preserved as today (the case is "notified at the system level"; only the *visual* display to the user is deferred).
2. **Client UI**:
   - Connection-status indicator already present per §19.18 surfaces "Visual notifications via server are not yet supported in client mode — please run a manual check or use standalone mode for live alerts" as an explicit, persistent, dismissible banner.
   - The client may still poll for due / overdue cases via `gateway.list_cases(filter=..., context=...)` and surface a non-modal indicator (preserved current `RPC_DISABLED` / `RPC_ENABLED` indicator semantics extended).
3. **Documentation**:
   - This deferred state is documented in user-facing release notes ("Visual notifications in client mode require feature X — coming in version Y").
   - Open Question §30 entry tracks the implementation requirement.
4. **Forbidden under deferred behavior**:
   - ❌ Server-side dispatch silently raising exceptions that bubble up as cycle failures.
   - ❌ Server-side adapter trying to import PyQt / tray as a "fallback".
   - ❌ Client UI silently missing notifications without any user-visible indication.

The deferred mode is a **temporary, explicit, safe product behavior** — not an unhandled error path.

> **Mandatory statement**: in NO topology does the server-side process import PyQt6, QtWidgets, tray, QMessageBox, QDialog, or any UI widget module. If the client/server cross-process notification flow (§14.8.B) is not yet implemented, the deferred behavior in §14.8.C is REQUIRED.

### 14.9 Visual preservation (mandatory)

Per §2:
- Same notification modal appearance.
- Same tray icon appearance.
- Same tray balloon appearance.
- Same dialog buttons / labels / actions.

### 14.10 Forbidden in notification / tray / dialog

- ❌ Services importing PyQt6, QtWidgets, QMessageBox, QDialog, tray, or any UI widget module — **in either standalone or client/server mode** (per Services & Jobs future §9.3).
- ❌ Server-side Services calling any `NotificationDisplayAdapter` directly in client/server mode (server is headless — must publish event per §14.8.B).
- ❌ UI deciding notification eligibility (BL owns).
- ❌ UI calling Repository.mark_notified directly (Application Service owns).
- ❌ Direct `notifier.show` outside NotificationDisplayAdapter implementation.
- ❌ `tray.show_balloon` direct calls in Services (Services publishes events; UI tray subscribes).
- ❌ Tray adapter calling Repository / BL.
- ❌ Silent failure of visual notification in client/server mode if cross-process flow not implemented (per §14.8.C: explicit deferred behavior with user-visible indicator REQUIRED).
- ❌ Server-side adapter falling back to "import tray for emergency display" — server has no display.
- ❌ Client UI marking a case notified directly (delivery confirmation flows back to server; server-side Application Service marks).

### 14.11 Acceptance for notification / tray / dialog

#### Common (both modes)
- [ ] Visual regression: notification modal + tray pixel-equivalent before/after.
- [ ] Static check: **zero PyQt6 / QtWidgets / QMessageBox / QDialog / tray imports in `services/` package** in any topology (NotificationDisplayAdapter implementation in `ui/` is the only exception).
- [ ] Static check: zero `notifier.show` / `tray.show_balloon` direct calls in `services/`.
- [ ] Static check: `tray.py` located in `ui/` (NOT `modules/`).
- [ ] Test: action logging happens before window close (preserved current pattern).
- [ ] Test: BaseWindow inheritance forbidden in NotificationDialog (tripwire preserved).
- [ ] Test: tray icon updates on `circuit_breaker.opened` event.

#### Standalone mode (§14.8.A)
- [ ] Test: NotificationCycleService.run_cycle → dispatcher.dispatch → **local in-process** UI NotificationDisplayAdapter.show_modal called on UI thread.
- [ ] Test: per-PC opt-out → adapter declines; case treated as delivered (no dead-letter).
- [ ] Test: dispatch failure → BL.classify_dead_letter → DeadLetterService.enqueue (per Services & Jobs future §10).

#### Client/server mode (§14.8.B — when cross-process flow is implemented)
- [ ] Test: server-side NotificationCycleService.run_cycle → server dispatcher publishes `notification.display_requested` event → SSE delivers to client → client UI subscriber invokes its OWN local NotificationDisplayAdapter on the UI thread.
- [ ] Test: server-side process has **zero UI / PyQt imports** at runtime (process inspection + static check).
- [ ] Test: server-side dispatcher uses `NotificationEventEmitter` (event publication) — NOT a UI adapter.
- [ ] Test: per-PC opt-out enforced **client-side** (each client's own `notifications_enabled_on_this_pc` Configuration setting).
- [ ] Test: client delivery success / failure reported back to server via `gateway.report_notification_delivery(...)`; server marks delivered OR routes to dead-letter via SAME BL classification path.
- [ ] Test: client connected to server but offline at moment of notification → cross-process event queued in change_log → on reconnect, client receives via SSE replay (per Communication §15) → client UI displays.
- [ ] Test: F-006 per-row scope resolution performed server-side; event payload carries display-ready DTOs; client UI receives ready data and never resolves scope itself.

#### Deferred behavior (§14.8.C — when cross-process flow is NOT yet implemented)
- [ ] Test: server-side dispatcher is `DeferredNotificationDisplayDispatcher`; returns `DispatchResult(success=True, delivery_target=DEFERRED_CROSS_PROCESS)`.
- [ ] Test: cycle proceeds without exception; mark-notified preserved.
- [ ] Test: client UI displays explicit, persistent, dismissible banner: "Visual notifications via server are not yet supported in client mode — please run a manual check or use standalone mode for live alerts".
- [ ] Test: zero silent failure (no missing user-visible indication of the deferred state).
- [ ] Test: server-side process still has zero UI / PyQt imports under deferred behavior (no "fallback to import tray").
- [ ] Open Question §30 entry tracks implementation requirement for the §14.8.B flow (acceptance: §30 includes a tracked open question for cross-process visual notification).

---

## 15. Undo / Soft Delete / Restore UI Architecture

### 15.1 Soft delete user action

Per current §1.1:
- User clicks "Delete" on case row(s).
- UI shows confirmation dialog (default = No per Snake.md 5.5).
- On Yes: `gateway.soft_delete_case(case_id, context) → DeleteResult`.
- Application Service performs soft delete (tombstone — Database owns).
- Audit row written within transaction (Database owns; Application Service composes).
- `cases.soft_deleted` event published post-commit.

### 15.2 Confirmation default = No

Per Snake.md 5.5:
- Yes / No buttons explicit.
- Default focus on No.
- Enter / Space safe (default = safe action).
- Preserved at dialog_service helper.

### 15.3 UndoToast display

Per current 06 + §2 visual preservation:
- After successful soft delete: UndoToast displayed.
- 10-second auto-dismiss timer (preserved).
- "Undo" button → calls `gateway.restore_case(case_id, context)`.
- Self-managed lifecycle (F-033 + Snake.md 5.3 — survives parent close safely).
- Visual identity preserved exactly.

### 15.4 Restore action

- `gateway.restore_case(case_id, context) → RestoreResult`.
- Application Service: undeletes tombstone, writes audit, publishes `cases.restored` event post-commit.
- UI: subscribes to `cases.restored` → table re-displays case.

### 15.5 30-day recovery window display (where shown)

- Some screens (history / admin) may show "X days remaining before purge" indicator.
- Read from `RetentionPolicy.soft_delete_days` via Gateway.

### 15.6 CASE_RESTORED ≠ CASE_ADDED distinction (mandatory)

Per current §2.9 + error.md #27:
- `cases.restored` and `cases.added` are DISTINCT events.
- UI subscribers handle differently:
  - `cases.added`: insert new row.
  - `cases.restored`: re-display existing row that was hidden (NOT a new insert).
- Prevents duplicate-row UI bugs.

### 15.7 Event refresh

Subscribed events:
- `cases.soft_deleted` → remove row from table.
- `cases.restored` → re-display row.
- `cases.added` → insert new row.
- `cases.updated` → update row in place.

### 15.8 Failure handling

- Soft delete failure → `ServiceError`; UI displays error; row remains.
- Restore failure → `ServiceError`; UI displays error; row remains hidden.
- Audit failure → Application Service rolls back; UI displays "operation failed; please retry" (BUG-02 / BUG-03 preserved).

### 15.9 UndoToast queue / dedup (current weakness §4.5 — to address)

Current: multi-delete bursts → toasts overlap.

**Future direction**:
- Toast queue with max 1 visible.
- Successive toasts coalesce: "3 cases deleted [Undo all]".
- Dedup window: 2 seconds.

### 15.10 Bulk operations all-or-nothing

Per current §1.6:
- Bulk delete = atomic at Application Service / Database (`delete_cases_batch`).
- UI displays "X cases deleted" OR "Failed; no changes made" (no partial).

### 15.11 Database owns tombstone / storage

Per Database future:
- Soft delete = `UPDATE cases SET deleted_at=now() WHERE id=?` (tombstone marker).
- 30-day retention; hard purge by MaintenanceService.
- UI does NOT see SQL.

### 15.12 Services owns restore / soft-delete orchestration

Per Services & Jobs future §6.3 + §5.2:
- `CaseApplicationService.soft_delete_case(case_id, context)` orchestrates: validate → repo.soft_delete → audit → event.
- `CaseApplicationService.restore_case(case_id, context)` orchestrates: validate → repo.restore → audit → event.

### 15.13 UI owns confirmation and toast

- Confirmation dialog rendering.
- UndoToast rendering.
- Click-handling (Yes / No / Undo buttons).
- Keyboard shortcuts (Enter / Space safe).

### 15.14 Visual preservation (mandatory)

Per §2:
- UndoToast position + style + animation preserved.
- Confirmation dialog buttons + layout preserved.

### 15.15 Forbidden in undo / soft delete / restore UI

- ❌ Direct `cases_db.soft_delete` / `cases_db.undelete` (use Gateway).
- ❌ Direct `history_db.log` for delete (Application Service / Database writes audit).
- ❌ Direct `event_bus.publish('cases.soft_deleted', ...)` (Application Service publishes via post-commit hook).
- ❌ UI swallowing audit failures (Application Service raises; UI displays).
- ❌ Default = Yes on destructive confirmation.

### 15.16 Acceptance for undo / soft delete / restore

- [ ] Visual regression: confirmation dialog + UndoToast pixel-equivalent before/after.
- [ ] Test: destructive default = No (Enter/Space → safe).
- [ ] Test: soft delete → toast displayed → Undo button works.
- [ ] Test: bulk delete atomic (all-or-nothing display).
- [ ] Test: cases.restored event → row re-displayed (NOT duplicate insert).
- [ ] Test: audit failure → operation rolled back; UI displays error (BUG-02 / BUG-03 preserved).

---

## 16. Settings UI Architecture

### 16.1 Settings window presentation

Per §2 visual preservation: same dynamic-generation visual + grouping.

### 16.2 Dynamic setting generation

Per current 07:
- Settings UI built from Configuration's `SettingsDefinitionRegistry` (per Configuration future).
- Each setting has metadata: `key`, `label`, `type`, `category`, `is_secret`, `is_admin_only`, `range`, `default`.
- UI renders appropriate widget per type (text input, number, boolean toggle, dropdown, file picker).

### 16.3 Typed settings metadata from Configuration

```
class SettingsView:
    """UI-facing typed view of settings (subset of full ConfigStore — per role)."""
    sections: tuple[SettingsSection, ...]

class SettingsSection:
    title: str
    settings: tuple[SettingDescriptor, ...]

class SettingDescriptor:
    key: str
    label: str
    description: str
    value: object         # current value (DECRYPTED for non-secret; MASKED for secret)
    type: SettingType     # TEXT / NUMBER / BOOLEAN / DROPDOWN / FILE_PATH / SECRET
    is_admin_only: bool
    is_secret: bool
    range: ValueRange | None
    default: object
```

### 16.4 Local / shared / secret split

Per Configuration future:
- **Local** (per-machine): theme, font size, window geometry.
- **Shared** (DB-backed): thresholds, retention, alert preferences.
- **Secret** (SecretProvider): tokens, cert fingerprints (display masked / fingerprint preview only).

UI displays each split appropriately:
- Local: editable always.
- Shared: editable per role (admin only for some).
- Secret: never displays raw value; "Rotate" button invokes SecretProvider via Gateway.

### 16.5 No raw `settings_db` / `app_config` reads

Per §5.5:
- ❌ `from utils import settings_db / app_config / setting_keys / local_settings / secret_store` REMOVED from UI.
- ✅ `gateway.get_settings_view(context) → SettingsView`.

### 16.6 Secret inputs handled through approved SecretProvider / UI boundary

- UI never sees raw token / password.
- "Update token" → opens secure input dialog (masked).
- On submit: `gateway.update_settings(SettingsUpdate(token=new_value), context)` (admin-only).
- Backend: SecretProvider stores encrypted; UI never receives plaintext back.
- Token rotation: `gateway.rotate_token(context)` triggers Configuration / Communication flow.

### 16.7 Validation errors display

- UI shows field-level errors per Configuration validation result.
- Backend returns typed `ValidationError`; UI maps per i18n catalog (per Manifest §4.7).

### 16.8 Config generation / refresh behavior

Per Configuration future §16:
- Settings have generation counter.
- UI subscribes to `settings.changed` event.
- On event: refresh settings view (pull fresh `SettingsView` via Gateway).

### 16.9 Token / server URL / cert display (relevant for client mode)

- Server URL: read-only display (set via pairing).
- Cert fingerprint: display first 16 chars + "verify" button (shows full fingerprint in modal).
- Token: never displayed; "Last rotated: ..." timestamp + "Rotate" button.

### 16.10 Visual preservation (mandatory)

Per §2: settings window appearance preserved exactly + dynamic generation behavior preserved.

### 16.11 Forbidden in settings UI

- ❌ Direct `from utils import app_config / settings_db / setting_keys / local_settings / secret_store`.
- ❌ Direct `database.X` calls (REMOVED — use Gateway).
- ❌ `database.close_all()` / `database.restore_from_backup()` direct (REMOVED — use Gateway maintenance contract).
- ❌ `column_meta_db.add_column` direct (schema mutation REMOVED — admin operation via Application Service if exposed).
- ❌ Displaying raw secret values.

### 16.12 Acceptance for settings UI

- [ ] Visual regression: settings window pixel-equivalent before/after.
- [ ] Static check: zero `from utils import app_config / settings_db / ...` in settings UI.
- [ ] Static check: zero `database.X` direct calls in settings UI.
- [ ] Static check: zero `column_meta_db.add_column` in settings UI.
- [ ] Test: settings.changed event → UI refreshes view.
- [ ] Test: secret input never displays raw value.
- [ ] Test: admin-only settings require admin role (Application Service enforces; UI hides for non-admin).
- [ ] Test: dynamic generation creates correct widgets per SettingDescriptor type.

---

## 17. History / Audit / Status UI Architecture

### 17.1 History window as read-only viewer

Per current 08 + §2 visual preservation:
- Display audit log (history of changes per case).
- Read-only — UI does NOT modify audit rows.
- Pagination (improvement opportunity per current §4.1 — pagination missing currently).

### 17.2 Audit display

- Per-row: timestamp, actor, action, scope, changed fields (per Manifest §4.1 audit ownership).
- Audit data via `gateway.list_history(filter, context) → HistoryListResult`.
- Application Service queries Database HistoryRepository.

### 17.3 Status manager

Per current 09 + §2:
- Display all status types (e.g., "Active", "Pending", "Expired", custom user statuses).
- FK-protected delete: Application Service checks usage; if any case uses status → block delete with clear message.
- Add status: `gateway.create_status(input, context) → StatusOption`.
- Delete status: `gateway.delete_status(status_id, context) → DeleteResult` (FK-protected).

### 17.4 Deletion constraints (FK-protected)

- Application Service / BL enforces FK protection.
- UI displays "Cannot delete: N cases use this status. Reassign first." when blocked.
- UI does NOT bypass.

### 17.5 No direct `history_db` / `status_db` calls

Per §5.2:
- ❌ `from modules import history_db / status_db` REMOVED.
- ✅ Gateway.list_history / list_statuses / create_status / delete_status.

### 17.6 Service / API query boundary

- All history / status queries via Gateway.
- For client mode: Gateway → ApiClient → server endpoint.
- For standalone mode: Gateway → HistoryRepository / StatusRepository (via Application Service).

### 17.7 Pagination / search

- History pagination via `gateway.list_history(filter=HistoryFilter(limit, offset), context)`.
- Limits: default 100, max 1000 per page.
- Search: by date range, actor, action type.

### 17.8 Display gaps / open questions

Per current §4.15 + §8.2:
- IP address column (v19 schema): may not be displayed currently — verify in implementation.
- History older than retention (purged) → display "Older history beyond retention window" message.

### 17.9 Read-only history behavior preserved

- No edit / delete buttons on audit rows.
- View-only.
- Export to CSV (optional future enhancement).

### 17.10 FK-protected status delete UX preserved

- Confirmation dialog.
- If FK-blocked: clear message "X cases use this status".
- "Show affected cases" button.
- Reassign workflow (optional future enhancement; current = manual).

### 17.11 Visual preservation (mandatory)

Per §2: history + status manager appearance preserved exactly.

### 17.12 Forbidden in history / status UI

- ❌ `from modules import history_db / status_db` direct.
- ❌ Direct `database.X` queries.
- ❌ Audit row mutation (read-only).
- ❌ Bypassing FK protection.

### 17.13 Acceptance for history / audit / status

- [ ] Visual regression: history + status windows pixel-equivalent.
- [ ] Static check: zero `from modules import history_db / status_db` in UI.
- [ ] Test: history pagination works.
- [ ] Test: FK-blocked status delete → clear message + no deletion.
- [ ] Test: read-only history (no edit / delete on audit rows).

---

## 18. First Run / Pairing / Server Setup UI Architecture

### 18.1 FirstRunDialog future role

Per current 10:
- Wizard runs on first launch OR on role change.
- Collects user input: standalone / server / client mode.
- For client mode: server URL + pairing token + cert fingerprint verification.
- For server mode: TLS cert generation + paired clients display.
- For standalone mode: no networking; minimal config.

### 18.2 Standalone / server / client mode selection

- Radio button selection.
- Server / client require additional steps (pairing for client; cert generation for server).
- Standalone proceeds directly.

### 18.3 Server URL + pairing token

For client mode:
- "Discover server" button → triggers LAN discovery (per Communication §22).
- OR "Enter URL manually" input.
- Pairing token field (paste invite URI OR scan QR).

### 18.4 Cert fingerprint display / verification

- After pairing: display server cert fingerprint (first 16 chars).
- "Verify" button → expand to full fingerprint.
- User confirms fingerprint matches server admin's expectation.
- On confirmation: store via Configuration (cert_fingerprint = ...).

### 18.5 Invite link handling

- Pairing URI format: `tradem://v1/?h=...&p=...&t=...&f=...&u=...&s=...&l=...&v=...&e=...&g=...&c=...`.
- UI parses URI via Gateway: `gateway.pair_with_server(invite_uri) → PairResult`.
- Backend (Communication) verifies HMAC + CRC + Expiry + Rate-limit (preserved).
- Backend stores token + fingerprint via SecretProvider.

### 18.6 LAN discovery results

- "Discover" button triggers `gateway.discover_servers() → tuple[ServerInfo, ...]` (Communication discovery via Gateway).
- Display discovered servers in list.
- User selects server → proceeds to invite verification.
- **Client-mode only.** In standalone mode the "Discover" button is hidden / disabled (no remote server exists); calling `gateway.discover_servers()` from standalone raises `OperationNotSupportedInStandaloneError` per §7.1 + §7.3.

### 18.7 Unsafe state display

- F-26 plaintext HTTP attempted on non-loopback → display "Insecure connection refused".
- F-12 SMB path injection attempt → display "Untrusted host; refusing UNC path".
- TLS fingerprint mismatch → display "Server cert changed; verify with admin".

### 18.8 No secrets persistence by UI

Per §5.5:
- UI NEVER persists secrets directly.
- Token / cert fingerprint stored via SecretProvider (Configuration).
- UI invokes `gateway.pair_with_server(...)` which delegates storage to backend.

### 18.9 No Communication implementation inside UI

- UI does NOT implement HTTP / SSE / TLS handshake.
- UI consumes Gateway methods.

### 18.10 No Lifecycle boot order decision inside UI

- UI does NOT decide when wizard runs (Lifecycle owns).
- Lifecycle invokes `wizard.show_if_first_run()` at appropriate boot step.
- After wizard: Lifecycle restarts components if role changed (preserved current restart prompt).

### 18.11 Ownership clarifications

| Concern | Owner |
|---------|-------|
| Stored role / profile / secrets | Configuration (RoleProfile + SecretProvider) |
| Pairing transport / protocol (URI codec, HMAC verification, rate-limit) | Communication (security/pairing.py — moved from utils/invite.py) |
| LAN discovery transport (UDP socket) | Communication (discovery/lan_discovery.py) |
| Wizard presentation (UI flow, QR display, error messages) | UI (FirstRunDialog) |
| When setup runs (boot ordering, first-run detection) | Lifecycle/future |
| TLS cert generation (server-side) | Communication (security/cert_pinning_server.py) |
| Cert fingerprint storage | Configuration (via app_config) |

### 18.12 F-012 SMB security invariant preserved

Per current §2.10:
- UNC paths only from validated host (server's actual hostname/IP, NOT arbitrary user input).
- Discovery hostname is informational; F-012 fix ensures SMB share path uses validated host.
- UI displays validated host; user cannot inject arbitrary UNC.

### 18.13 Visual preservation (mandatory)

Per §2: first-run dialog appearance preserved (refinements per Lifecycle/UI/future allowed but identity preserved).

### 18.14 Forbidden in first-run UI

- ❌ Direct `secret_store` writes.
- ❌ Direct TLS handshake / urllib3 / requests calls.
- ❌ Direct UDP socket operations.
- ❌ Hardcoded server URL or token in UI code.
- ❌ Skipping cert fingerprint verification.

### 18.15 Acceptance for first-run / pairing

- [ ] Visual regression: wizard pixel-equivalent before/after (refinements approved separately).
- [ ] Static check: zero direct `from utils import secret_store` in wizard.
- [ ] Static check: zero direct TLS / HTTP / UDP imports in wizard.
- [ ] Test: pairing URI verification succeeds; token + fingerprint stored via SecretProvider.
- [ ] Test: TLS fingerprint mismatch → wizard surfaces error; no auto-trust.
- [ ] Test: F-012 SMB invariant preserved (UNC paths from validated host only).
- [ ] Test: role change → restart prompt displayed.

---

## 19. Error / Conflict / Offline UI Architecture

### 19.1 Error display strategy

Per Architecture §20.1 (Communication error mapping table):

| Service error | UI presentation |
|---------------|-----------------|
| `ServiceInputInvalidError` | Field-level errors inline + form-level banner |
| `VersionConflictError` (OCC) | "Edited externally" message + Reload / Discard options (per §11.5) |
| `CaseNotFoundError` | "Case not found" message |
| `RestoreWindowExpiredError` | "Restore window expired" message |
| `AuthenticationError` | Re-auth prompt; UI shows "Please reconnect" |
| `AuthorizationDeniedError` | "You don't have permission" message |
| `BackupRequiredError` | "Backup unavailable; check disk space" + abort import |
| `StaleSnapshotError` | "Schema changed during analysis; please re-analyze" |
| `ImportFailedError` | "Import failed" + backup path + "Show details" option |
| `CancellationError` | "Cancelled" message |
| `DatabaseUnavailableError` | "Service degraded; please retry" + Retry-After honored |
| `RetryBudgetExhaustedError` | "Operation failed after retries; please retry later" |
| `CircuitOpenError` | "Service temporarily unavailable; please wait" |
| `TimeoutExhaustedError` | "Operation took too long" |
| `RateLimitExceededError` | "Too many requests; please wait" + Retry-After |
| `BodyTooLargeError` | "File too large; use streaming endpoint" |
| `JsonPathologyError` | "Request malformed" |
| `EpochMismatchError` | Triggers full_resync (silent to user; UI re-fetches state) |
| `CertificateMismatchError` | "Server cert changed; verify trust before continuing" — fail-closed |
| `CommunicationUnavailableError` | "Server unreachable" — connection status indicator updates |
| `JobNotFoundError` | "Job not found" message |
| `ServerInitError` | "Server starting" — wait + retry |
| `UnknownError` | "Internal error; contact support with correlation_id" |

### 19.2 Validation errors

- Inline field errors next to invalid field.
- Form-level banner summarizing.
- Submit button disabled while errors present.

### 19.3 Authorization errors

- "You don't have permission" message.
- Hide / disable UI elements for unauthorized actions (proactive).
- On 403 from backend: display message + log via Logging.

### 19.4 Authentication errors

- "Please re-authenticate" prompt.
- Re-pair / re-enter token flow.
- Event stream loop stops (preserved Batch 06 / Snake.md 3.13).

### 19.5 Token expired

Same as authentication error.

### 19.6 Certificate mismatch

- Fail-closed (per Communication §11.5 + §21.3).
- "Server cert changed" modal.
- "Verify with admin" + "Re-pair" options.
- NO silent fallback.

### 19.7 Server unavailable

- `RPC_DISABLED` event published by ApiClient (per Communication §10.13).
- UI subscribes; displays "Server unreachable" indicator + alert banner.
- Mutation buttons disabled (read-only mode).

### 19.8 Communication timeout

- Idempotent operations: Reliability retries (per Cross-Cutting §12.1).
- Non-idempotent: Reliability does NOT retry; UI displays timeout error.

### 19.9 OCC conflict

Per §11.5:
- Visible "Edited externally" message.
- Reload / Discard options.
- No silent overwrite.

### 19.10 Import failure

Per §12.12.

### 19.11 Export failure

Per §13.5.

### 19.12 Job failure

- `gateway.get_job_status(job_id, context) → JobStatus(status='failed', error=...)`.
- UI displays error per typed Service error mapping.

### 19.13 Dead-letter / admin errors

Per §17.x (admin-only):
- Dead-letter inspect → display per-entry with retry button.
- Manual retry → `gateway.force_retry_dead_letter(case_id, context)`.

### 19.14 Partial event resync / full_resync

Per Communication §15.5 + §15.11:
- `full_resync` SSE event → UI invalidates caches + refetches authoritative state.
- Per-screen: clear local DTOs + call `gateway.list_X(filter, context)` for re-fetch.

### 19.15 Degraded mode

Per §6 + Communication §21:
- Connection status indicator visible.
- Read-only mode banner.
- Mutation buttons disabled.
- Reads cached briefly; invalidated on reconnect via events.

### 19.16 No offline writes initially

Per Communication §21.7:
- All mutations require server.
- Fail-closed for mutations when disconnected.
- UI displays clear "Offline; mutations disabled" indicator.

### 19.17 Mutations fail closed when disconnected

- ApiClient request fails with `CommunicationUnavailableError`.
- UI catches; displays error; user clicks "Retry" when reconnected.
- No mutation queue.

### 19.18 UI shows clear connection state

- Status bar indicator: Connected (green) / Reconnecting (yellow) / Disconnected (red).
- Subscribed to `RPC_DISABLED` / `RPC_ENABLED` events.
- Subscribed to `circuit_breaker.opened` / `circuit_breaker.closed` events.

### 19.19 Visual preservation

Per §2: error messages + connection indicators preserved (or improved per user approval).

### 19.20 Forbidden in error / conflict / offline

- ❌ Silent error swallowing.
- ❌ Auto-retry on AuthenticationError / VersionConflictError (deterministic; no retry).
- ❌ Auto-trust on CertificateMismatchError (fail-closed).
- ❌ Offline mutation queue (NOT first-impl).
- ❌ Generic error message hiding details (always include correlation_id for support).

### 19.21 Acceptance for error / conflict / offline

- [ ] Per typed error in §19.1 table: integration test verifying UI presentation.
- [ ] Test: server unreachable → RPC_DISABLED event → UI shows "Disconnected" + mutations disabled.
- [ ] Test: cert mismatch → "Server cert changed" modal; no auto-trust.
- [ ] Test: token expired → re-auth prompt; event stream stops.
- [ ] Test: OCC conflict → "Edited externally" + reload option.
- [ ] Test: full_resync event → caches invalidated; state re-fetched.
- [ ] Test: mutation while disconnected → fail-closed (no offline queue).

---

## 20. Eventing / SSE / Refresh Architecture

### 20.1 UI subscribes to local Eventing primitive

Per Cross-Cutting Primitives §5 + §19 + §10.13:
- UI receives `EventSubscriber` injected via Gateway.
- Subscribes via Gateway: `subscription = gateway.subscribe_events(descriptors=(...,), owner=self)`.
- Subscription auto-released on owner close (per BaseWindow cleanup).

### 20.2 Communication client receives SSE and re-publishes locally

Per Communication future §19:
- In client mode: `EventStreamClient` subscribes to server's SSE stream.
- On received SSE event: parses + constructs `EventInstance` + publishes locally via injected `EventPublisher.publish(event)`.
- Local subscribers (UI, etc.) receive synchronously on main thread (Eventing primitive marshalls).
- In standalone mode: events published directly by Application Services; UI subscribes via local Eventing primitive.

### 20.3 UI reacts on main thread

Per Cross-Cutting §5.5 + Manifest §5 main-thread marshalling:
- Eventing primitive's main-thread marshaller (preserved current `_MainThreadMarshaller` behavior — F-01) ensures subscribers invoked on Qt main thread.
- UI subscribers safely mutate widgets.
- Worker-thread publishers (e.g., SSE receiver thread) are auto-marshalled.

### 20.4 No direct `event_bus.publish` except through approved adapter

Per §5.5 + §3.1 forbidden:
- ❌ `from utils import event_bus; event_bus.publish(...)` direct in UI widgets.
- ✅ Inject `EventPublisher` via Gateway (UI may publish UI-specific events via approved adapter).

### 20.5 Event-to-refresh policy

Per §10.11 + §15.7:

| Event | UI reaction |
|-------|-------------|
| `cases.added` | Insert row in table |
| `cases.updated` | Update row in place |
| `cases.restored` | Re-display row (NOT new insert; preserves §15.6) |
| `cases.soft_deleted` | Remove row from table |
| `import.completed` | Refresh table; close import wizard |
| `import.failed` | Display error; keep wizard open |
| `import.cancelled` | Display cancelled; close wizard |
| `cycle.completed` | Update status indicator |
| `notification.dispatched` | (NotificationDisplayAdapter handled separately) |
| `circuit_breaker.opened` | Update tray icon + connection status |
| `circuit_breaker.closed` | Update tray icon + connection status |
| `db.health_degraded` | Display alert banner |
| `settings.changed` | Refresh settings view (if open); refresh PolicyProvider downstream |
| `token.rotated` | Re-auth flow (if connection broken) |
| `cache.invalidation_requested` | Invalidate UI caches (per descriptor) |
| `RPC_DISABLED` | Update connection status; disable mutation buttons |
| `RPC_ENABLED` | Update connection status; re-enable mutations |

### 20.6 Debounce / coalesce strategy

For high-frequency events (e.g., bulk import publishes 1000 `cases.added` events):
- UI debounces refresh: collect events for 500ms window; trigger single refresh.
- Per-screen configurable.
- Improvement opportunity per current §6.2 (event ordering).

### 20.7 Duplicate event handling

Per Cross-Cutting §5.11 + §7.7:
- `event_id` unique per published instance.
- Subscriber-side dedup via `idempotency_key` if duplicate delivery possible (cross-process).
- For most UI subscribers: idempotent (refresh is idempotent).

### 20.8 Full resync handling

Per §19.14:
- `full_resync` SSE event → invalidate caches + re-fetch state.
- Per-screen: `actions.request_refresh()` triggered.

### 20.9 Destroyed widget safety

Per current §2.3 + Cross-Cutting §5.17:
- Eventing primitive's main-thread adapter performs `_safe_dispatch` destroyed-widget guard.
- Subscriber callback may be called when widget already destroyed — guard catches RuntimeError, silent skip + DEBUG log.
- UI subscribers do NOT need to explicitly check `sip.isdeleted` (adapter handles).

### 20.10 Unsubscribe on close

Per current §2.1 BaseWindow + §4.13:
- BaseWindow tracks subscriptions; auto-unsubscribes on close.
- Try / finally ensures cleanup even on exception.
- Counter-based pause (NOT boolean) to preserve correctness across re-entry.

### 20.11 No memory leaks

- WeakRef cleanup preserved (current 21 + F-11 identity-based).
- Lambda rejection preserved (Cross-Cutting §5.3).
- Local-function WARN preserved (F-004).
- Bound-method-of-local-class WARN preserved (EVT-02).

### 20.12 Visual preservation (mandatory)

Per §2: refresh behavior preserved — same visual update timing and feel.

### 20.13 Forbidden in eventing / SSE / refresh

- ❌ `from utils import event_bus; event_bus.publish(...)` direct in UI.
- ❌ `from utils import event_bus; event_bus.subscribe(...)` direct (use injected EventSubscriber via Gateway).
- ❌ Subscribers running long blocking work on main thread (submit to WorkerPool via Gateway if needed).
- ❌ Subscribers mutating Database directly (use Gateway / Application Service).
- ❌ Subscribers re-publishing events (UI doesn't own domain events).

### 20.14 Acceptance for eventing / SSE / refresh

- [ ] Static check: zero `from utils import event_bus` in UI widgets / screens.
- [ ] Static check: zero `event_bus.publish(` direct in UI.
- [ ] Test: event dispatch → main-thread subscriber invoked.
- [ ] Test: subscribed widget destroyed mid-dispatch → silent skip; no crash.
- [ ] Test: BaseWindow close → subscriptions auto-released.
- [ ] Test: bulk events (1000 cases.added) → debounced into single refresh.
- [ ] Test: full_resync event → all subscribed screens re-fetch state.

---

## 21. Threading / Workers / Progress / Cancellation Architecture

### 21.1 UI does not run long work on UI thread

Per current §2.2 + Cross-Cutting §22:
- All long-running work (DB queries, file I/O, network requests) runs OFF the Qt main thread.
- UI thread reserved for rendering + input handling.

### 21.2 Long jobs run in Services / Communication worker boundaries

- Standalone mode: Application Service uses Services WorkerPool (per Services & Jobs future §22).
- Client mode: Communication's ApiClient runs HTTP requests in its own threads (preserved current).
- UI consumes results via Gateway (synchronous return from UI's perspective — Gateway internally manages threading).

### 21.3 UI receives progress through Gateway / events

Per §12.10 + §13.2:
- `gateway.commit_import(..., progress=callback)` → callback invoked per progress unit.
- UI's callback marshalls update to main thread (Eventing primitive marshalls).
- UI displays progress bar / percentage.

### 21.4 Cancellation requests go through Gateway

Per §12.11 + §13.3:
- UI creates `CancelToken`.
- User clicks "Cancel" → `cancel.request()`.
- Gateway forwards to Application Service / ApiClient.
- Job exits at next checkpoint.

### 21.5 Bounded drain

Per current §2.4 + Cross-Cutting §22.4:
- BaseWindow `wait_for_owned_workers` mixin (preserved).
- Bounded drain on close: 10s default; per-window override.
- After timeout: log WARN; daemon thread fallback.

### 21.6 No terminate

Per current §2.4 + Cross-Cutting §22.5:
- NEVER `QThread.terminate()` (corrupts SQLite WAL).
- Always cooperative cancellation.

### 21.7 Main-thread marshalling

Per Cross-Cutting §5.5 + current §2.2:
- All UI mutations marshalled to main thread via Eventing primitive's adapter.
- Worker-thread direct widget mutation = forbidden (per §3.1 forbidden).

### 21.8 Destroyed widget safety

Per §20.9.

### 21.9 Modal / non-modal behavior

Per current 16 (detail_window):
- Modal: Confirmations, error dialogs, settings save.
- Non-modal: detail_window, undo toast, status indicators.
- Preserved per existing UX.

### 21.10 Progress dialog behavior

- Modal progress for blocking operations (import commit).
- Non-modal progress widget for background operations (export).
- Cancel button always present.

### 21.11 Long-running flow without UI freeze (current weakness §4.11 — to address)

Current: import cancellation freezes UI during rollback.

**Future direction**:
- Cancel signals → returns immediately (cooperative).
- UI shows "Cancelling..." indicator.
- Job thread completes ROLLBACK + returns; UI refreshes.
- No blocking on UI thread.

### 21.12 Forbidden in threading / workers

- ❌ Worker thread direct widget mutation (use Eventing primitive marshaller via injected EventPublisher).
- ❌ `QThread.terminate()` (use cancellation tokens).
- ❌ Long blocking work in event handlers (submit to WorkerPool via Gateway).
- ❌ Custom retry loops in UI (use Reliability via Communication / Services).
- ❌ Direct `time.sleep(N)` blocking calls in UI (non-blocking timers if needed).

### 21.13 Acceptance for threading / workers

- [ ] Static check: zero `QThread.terminate()` calls.
- [ ] Static check: zero `time.sleep(N)` blocking calls in UI thread.
- [ ] Static check: zero `for attempt in range(...)` retry loops in UI.
- [ ] Test: long-running import → UI remains responsive (cancel button works, status visible).
- [ ] Test: BaseWindow close → workers drain within 10s.
- [ ] Test: worker thread direct widget mutation → static check fails (or test catches via thread assertion).

---

## 22. Theme / Styles / Visual Tokens Architecture

### 22.1 Current theme / colors / shapes preserved (mandatory)

Per §2:
- Theme palette identical (colors, opacity, gradients).
- Shape tokens identical (corner radius, padding, spacing).
- Font tokens identical.
- Animation curves / durations identical.

### 22.2 Theme tokens remain source of visual truth

- `theme.py` + `redesign/styles.py` tokens preserved.
- Consolidation allowed (single source of truth — current §3.7 weakness):
  - Recommended consolidation: single `ui/theme/tokens.py` module.
  - All values byte-equivalent OR semantically-equivalent (same color, same px, same ms).

### 22.3 Styles ownership

- `ui/theme/tokens.py`: design tokens (colors, sizes, durations).
- `ui/theme/styles.py`: QSS templates referencing tokens.
- `ui/theme/qss/`: `.qss` files for light + dark themes (preserved current).

### 22.4 Per-machine visual preference persistence

Per §16.4 + Configuration future:
- Theme selection (light / dark): per-machine (NOT shared via DB).
- Stored via Configuration's `local_settings` mechanism (Configuration owns; UI consumes via Gateway).
- Preserved current §1.8.

### 22.5 No visual redesign

Per §2.5: any visual change requires SEPARATE explicit user approval. Architecture work alone does NOT change visuals.

### 22.6 No new design system

- No Material Design adoption.
- No Fluent Design adoption.
- No new framework theme (e.g., qt-material).
- Current Glassmorphism Light aesthetic preserved.

### 22.7 How future component split reuses same styles

- Extracted components (StatCardsWidget, BackgroundWidget) import from `ui/theme/tokens.py`.
- QSS templates reused.
- No inline `setStyleSheet(...)` divergence (single source of truth).

### 22.8 Acceptance for theme / styles

- [ ] Visual regression: per-screen pixel-equivalent before/after refactor.
- [ ] Static check: zero hardcoded color values outside `ui/theme/tokens.py`.
- [ ] Static check: zero new `setStyleSheet(...)` calls outside theme/styles modules.
- [ ] Static check: no new theme files created without explicit approval.
- [ ] Test: theme selection persisted per-machine (NOT in shared DB).
- [ ] Manual visual checklist: every major screen looks identical to current.

---

## 23. UI Boundary with Services / Communication

### 23.1 Per-action mapping table

| UI action | UI component | Gateway method | Client mode backend | Standalone backend | Result / event | Forbidden direct dependency |
|-----------|--------------|----------------|---------------------|---------------------|----------------|------------------------------|
| Create case | RecordForm submit | `gateway.create_case(input, context)` | `ApiClient.create_case` → server `/api/v1/cases` POST → `CaseApplicationService.create_case` | `CaseApplicationService.create_case` direct | `CreateCaseResult` + `cases.added` event post-commit | ❌ `from modules import cases_db / case_service` |
| Update case | RecordForm submit | `gateway.update_case(input, context)` | Same pattern | Same | `UpdateCaseResult` + `cases.updated` event | Same |
| Delete / Restore case | TableWidget right-click + UndoToast | `gateway.soft_delete_case` / `gateway.restore_case` | Same | Same | `DeleteResult` / `RestoreResult` + `cases.soft_deleted` / `cases.restored` events | Same + ❌ direct `cases_db.soft_delete` |
| List / Search cases | CasesScreen / TableWidget refresh | `gateway.list_cases` / `gateway.search_cases` | `ApiClient.list_cases` → server `/api/v1/cases` GET | `CaseQueryService.list_cases` | `CaseListResult` (typed DTOs with status enriched by BL) | ❌ `from modules import cases_db; cases_db.get_filtered(...)` |
| Import analyze | ImportWindow | `gateway.analyze_import(input, context)` | `ApiClient.analyze_import` → server `/api/v1/import/analyze` | `ImportApplicationService.analyze_import` | `ImportReport` (with fixable_items + warnings) | ❌ `from modules import import_validator / excel_importer` |
| Import commit | ImportWindow commit button | `gateway.commit_import(report, options, context, cancel, progress)` | `ApiClient.commit_import` → server `/api/v1/import/commit` (returns job_id) → poll status | `ImportApplicationService.commit_import` (sync with progress) | `ImportResult` + `import.completed` event post-commit | ❌ `from modules import import_writer; import_writer.write(...)` |
| Export | ExportDialog | `gateway.export_excel` / `gateway.export_ical` | `ApiClient.export_X` → server `/api/v1/export/X` (returns job_id) → download result | `ExportApplicationService.export_X` (sync) | `ExportResult` + `export.completed` event | ❌ `from modules import excel_exporter / ical_exporter` |
| Run notification cycle | MainWindow manual trigger | `gateway.run_manual_cycle(context)` | `ApiClient.run_manual_cycle` → server `/api/v1/cycle/run` | `NotificationCycleService.run_manual_cycle` | `CycleResult` + `cycle.completed` event | ❌ `from modules import logic; logic.run_check_cycle(...)` |
| View history | HistoryWindow | `gateway.list_history(filter, context)` | `ApiClient.list_history` → server `/api/v1/history` | `HistoryRepository` via `HistoryQueryService` | `HistoryListResult` | ❌ `from modules import history_db` |
| Manage status | StatusManagerWindow | `gateway.list_statuses` / `create_status` / `delete_status` | Same | Same | `StatusOption` + status events | ❌ `from modules import status_db` |
| Settings read / update | SettingsWindow | `gateway.get_settings_view` / `gateway.update_settings` | Same | Same | `SettingsView` + `settings.changed` event post-commit | ❌ `from utils import app_config / settings_db / setting_keys` |
| Upload / download attachment | RecordForm file picker / detail view | `gateway.upload_file` / `gateway.download_file` | `ApiClient.upload_file` (multipart) / `ApiClient.download_file` | `UploadStagingService.stage_for_upload` / FileService download | `StagedPath` / file bytes | ❌ `from modules import file_manager / upload_staging` |
| Cancel job | ProgressDialog cancel button | `gateway.cancel_job(job_id, context)` | `ApiClient.cancel_job` → server `/api/v1/jobs/{id}/cancel` | WorkerPool cancel via Application Service | `CancelResult` | ❌ Direct `QThread.terminate()` |
| Refresh table | MainWindow refresh button OR auto-refresh on event | `gateway.list_cases(filter, context)` | Same as List cases | Same | Same | Same |
| Show notification | NotificationDisplayAdapter (UI implements) | (called by NotificationDispatcher port via Services dispatcher) | NotificationCycleService → Dispatcher → NotificationDisplayAdapter (UI) | Same | `NotificationDispatchResult` | ❌ Services importing PyQt; ❌ direct `notifier.show` from outside adapter |
| Handle SSE case update | TableWidget event subscriber | (subscribed via `gateway.subscribe_events`) | Communication EventStreamClient → local Eventing → UI subscriber | Local Eventing primitive | UI calls `actions.request_refresh()` per event | ❌ Direct `from utils import event_bus; event_bus.publish` |
| Handle token expired | ApiClient auth → AuthenticationError | (Gateway propagates AuthenticationError) | ApiClient stops loop; UI shows re-auth prompt | (N/A — standalone has no auth flow) | UI re-auth flow | ❌ UI bypassing auth check |
| Schema mutation (admin only) | (REMOVED from UI flows; admin operation) | (NOT exposed via Gateway by default; admin tool only) | (N/A — admin out-of-band) | (N/A) | (N/A) | ❌ `column_meta_db.add_column / set_essential_role / delete_column` from UI |
| Engine maintenance (backup / restore) | (Maintenance via SettingsWindow → admin button) | `gateway.X_maintenance(...)` (specific methods if exposed) → Application Service | Same | `MaintenanceService.X` | Per-operation result + events | ❌ `database.close_all()` / `database.restore_from_backup()` direct |

### 23.2 Forbidden direct dependencies (consolidated)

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

### 23.3 Acceptance for UI boundary

- [ ] Per §23.1 mapping table: each UI action has corresponding Gateway method + integration test.
- [ ] Static check: zero direct Repository / BL / Database / Configuration / event_bus / Reliability imports in UI.
- [ ] Test: same UI action produces same outcome in client + standalone modes (Gateway swap).

---

## 24. Component Ownership Decisions

### 24.1 Per-component decisions table

| Concern | Future owner | UI role | Current behavior | Future decision | Risk | Acceptance criteria |
|---------|--------------|---------|------------------|-----------------|------|---------------------|
| **MainWindow** | UI | Navigation shell + composition | 2,891-line monolith with embedded sub-widgets | Split into shell + presentation state + extracted child components (StatCards, Background) per §9.3 | Re-monolithization | Static check: ≤ 500 lines (warning); visual regression preserved |
| **TableWidget / TableCard** | UI | Visual rendering of typed CaseDTO | 1,879-line monolith; direct cases_db calls | Visual preserved; data via Gateway (typed DTOs); state via CasesScreenState | Cell editing race | Visual regression preserved; cell edit + concurrent update event → reload prompt |
| **RecordForm** | UI | Form rendering + input + OCC display | 1,176-line monolith; direct cases_db / case_service calls | Visual preserved; data via Gateway; validation via BL through Application Service; OCC visible | Validation duplication | Static check: zero Repository / BL imports; OCC test passes |
| **ImportWindow** | UI | Wizard presentation | 2,537-line monolith; direct import_validator / import_writer calls | Visual preserved; orchestration via ImportApplicationService through Gateway | Atomicity assumed by UI | Static check: zero import_writer / import_validator imports; F-039 / F-017 / CR-01 tests pass |
| **ImportIssueInspector** | UI | Issue presentation + multi-correction UX | 1,403-line monolith | Visual preserved; data via Gateway (`ImportReport.fixable_items`) | Multi-correction undo missing (current §4.7) | Visual regression; multi-correction flow tested |
| **DetailWindow** | UI | Non-modal detail view | Clean (current 16) | Preserve as-is; consume CaseDetail via Gateway | Low | Visual regression |
| **Sidebar (SidebarDrawer)** | UI | Drawer animation + navigation | Current 17 | Preserve visual + behavior; data via MainWindow state | Low | Visual regression |
| **FilterPopup** | UI | Cascading filter UX | Current 18 | Preserve visual; distinct values via Gateway query | Slow query no spinner | Visual regression; loading indicator added (improvement) |
| **UndoToast** | UI | Toast display + auto-dismiss | Current 06 (clean) | Preserve as-is; queue / dedup improvement (current §4.5) | Toast overlap | Visual regression; queue dedup test |
| **DialogService** | UI | Thread-safe modal helper | Current 03 (clean) | Preserve as-is | Low | Liveness guard test |
| **Theme / Styles** | UI | Visual tokens | Two files (current §3.7) | Consolidate into single source of truth (`ui/theme/tokens.py`); values byte-equivalent | Visual divergence | Visual regression; static check on color usage |
| **Tray** | UI (moved from `modules/tray.py` per Manifest §4.16) | Tray icon + balloon display | Current 20 (in `modules/`) | Move to `ui/tray.py`; subscribes to events via Gateway | None (file move) | Visual regression; tray location verified |
| **SettingsWindow** | UI (consume Configuration contract) | Dynamic settings rendering | Current 07 (1,484 lines; direct settings_db / app_config / engine calls) | Visual preserved; data via Gateway SettingsView; secret inputs via SecretProvider boundary | Engine lifecycle moved | Static check: zero direct config imports; secret input test |
| **HistoryWindow** | UI (consume HistoryRepository via Gateway) | Read-only audit viewer | Current 08 (clean read-only) | Preserve; data via Gateway; pagination added (improvement) | Pagination missing | Visual regression; pagination test |
| **StatusManager** | UI (consume StatusRepository via Gateway) | Status CRUD with FK protection | Current 09 (clean) | Preserve; data via Gateway; FK protection via Application Service | None | Visual regression; FK delete test |
| **FirstRunDialog** | UI (consume Configuration + Communication via Gateway) | Wizard presentation | Current 10 (1,117 lines; direct app_config + Communication primitives) | Visual preserved; storage via Gateway; pairing via Communication; F-012 SMB invariant preserved | Refactor risk | Visual regression; pairing test; F-012 test |
| **Event subscriptions** | Eventing primitive (UI consumes via Gateway) | Subscribe + react | Direct event_bus | Inject EventSubscriber via Gateway; auto-unsubscribe on close (BaseWindow) | Memory leaks | No memory leak test; subscription auto-release test |
| **Worker / progress UI** | Services WorkerPool (via Gateway); UI displays | Progress display + cancel | BaseWindow `wait_for_owned_workers` mixin | Preserved; cancel via CancelToken; bounded drain | Worker leak | Bounded drain test; cancel test |
| **NotificationDisplayAdapter** | UI (Services & Jobs future §9.2) | Implement port | Current notifier.py in `modules/` (Services-side); imports PyQt | UI implements; Services dispatcher invokes; zero PyQt in Services core | Adapter contract drift | Static check: zero PyQt in services/; notification test |
| **UiServiceGateway** | UI (per §7) | Boundary between UI and backend | None (direct repo / BL imports) | Define Protocol; client + standalone implementations | Gateway sprawl (god object) | Per-method coverage; mode-swap test |
| **Presentation state objects** | UI (per §8) | Per-screen state + actions | None (state in widgets) | Define per-screen state + actions modules | Coupling regression | Test outside Qt |

### 24.2 Acceptance for component ownership

- [ ] Per §24.1: each component has documented ownership + visual regression + static check test.
- [ ] Per §4 module layout (TBD in implementation blueprint): components grouped per package.

---

## 25. Anti-patterns Avoided

| Current anti-pattern | How future avoids |
|----------------------|-------------------|
| **UI → Repository direct imports** (7+ files) | Gateway-only access (per §7); static check enforces (per §29) |
| **UI → Database direct calls** (`database.close_all()`, `database.restore_from_backup()`) | Maintenance operations exposed through Application Service Gateway methods OR removed from UI entirely |
| **UI relying on `_RemoteModule`** | Typed ApiClient with explicit methods (per §7 + Communication §10); migration shim with removal gate (per Communication §11.2) |
| **UI owning schema mutation** (`column_meta_db.add_column`) | Schema mutation REMOVED from UI flows; admin operation via Application Service if exposed (or out-of-band CLI / migration) |
| **UI owning import validation** | BL.validate_case_row owns; UI displays results (per §12.15) |
| **UI owning notification rules** | BL.decide_notification owns; NotificationCycleService orchestrates; UI implements display adapter only (per §14) |
| **UI owning business date parsing** | BL.parse_date owns; UI accepts typed `date` values; UI shows format hints only (per §11.4) |
| **Duplicate validation across 3 layers** (UI / repo / DB) | UI: hints only; BL: domain rules (single source); DB: storage constraints — no overlap |
| **Window monoliths** (7 files > 1,100 lines) | Split per §4 module layout: shell + state + actions + child components per major screen |
| **Hidden `app_state` active scope reads** | UI active workspace = UI-side state; identity / authority via explicit IdentityContext (per Communication §11.10 corrected) |
| **Raw config / settings reads** (`from utils import app_config / settings_db`) | Configuration `ConfigStore` contract via Gateway / SettingsView (per §16) |
| **Direct `event_bus.publish`** from widgets | Inject EventPublisher via Gateway; widgets consume EventSubscriber via Gateway (per §20) |
| **Worker thread UI mutation** | Eventing primitive's main-thread marshaller (per §21.7); static check |
| **Destroyed widget event crash** | `_safe_dispatch` destroyed-widget guard at adapter level (per §20.9); WA_DeleteOnClose preserved |
| **Visual redesign hidden inside architecture** | §2 Visual Preservation Rule; visual regression tests; explicit user approval required for any visual change |
| **Services importing UI / PyQt** | NotificationDisplayAdapter port (UI implements; Services dispatcher invokes); static check `services/` zero PyQt |
| **Inline custom widgets** (`_StatCard`, `_BackgroundWidget` in main_window) | Extract to separate modules per §9.3; reusable |
| **Inline QSS duplicating .qss files** | Single source of truth in `ui/theme/`; static check on `setStyleSheet` outside theme modules |
| **Two design token files** (`theme.py` + `redesign/styles.py`) | Consolidate into `ui/theme/tokens.py` |
| **`tray.py` in `modules/`** | Move to `ui/tray.py` (per Manifest §4.16) |
| **`try: ... except RuntimeError: pass` overuse** | Structured error handling per §19; Eventing primitive handles destroyed-widget at adapter level |
| **No automated UI tests** | Presentation state + actions testable outside Qt (per §8.7); UI smoke tests + visual regression checklist (per §28) |

---

## 26. Required Behavioral Guarantees

| Guarantee | Current behavior | Future requirement | Owner / consumer | Acceptance criteria |
|-----------|------------------|--------------------|--------------------|---------------------|
| **Visual appearance preserved** | Glassmorphism Light, custom rendering, all theme tokens | Identical visuals; no redesign without approval | UI per §2 + §22 | Visual regression checklist; theme tokens byte-equivalent |
| **BaseWindow cleanup** | Auto subscribe/unsubscribe, counter-based pause, deterministic cleanup, WA_DeleteOnClose | Preserved at BaseWindow contract | UI per §4.4 + current §2.1 | Test: window close → subscriptions released; pause counter correct |
| **Deterministic close** | WA_DeleteOnClose=True + try/finally cleanup | Preserved | UI | Test: close → C++ object freed; no leaks |
| **Main-thread marshalling** | F-01 _MainThreadMarshaller via Eventing | Preserved via injected EventSubscriber adapter | Eventing primitive (Cross-Cutting); UI consumes | Test: worker-thread publish → main-thread subscriber |
| **Destroyed widget guards** | sip.isdeleted + RuntimeError absorb | Preserved at Eventing adapter level | Eventing primitive; UI subscribers safe | Test: subscribed widget destroyed mid-dispatch → silent skip |
| **Destructive default = No** | Snake.md 5.5 | Preserved at dialog_service helper | UI per §15.2 | Test: Enter / Space → safe action |
| **UndoToast restore** | 10s toast + Undo button | Preserved + queue/dedup improvement | UI per §15.3, §15.9 | Visual regression; multi-delete dedup test |
| **OCC conflict visible** | "Edited externally" message; no silent overwrite | Preserved at RecordForm | UI per §11.5; Database/Service raise VersionConflictError | Test: stale-version save → visible conflict + reload option |
| **Import issue inspector** | Column-by-column UX, multi-correction | Preserved visually; data via Gateway | UI per §12.6 | Visual regression; multi-correction test |
| **Date confirmation (F-039)** | Suspicious date prompts user | Preserved; BL detects, UI displays | UI displays; BL.validate_case_row owns | Test: median_year < 1970 → user confirmation prompt |
| **Pre-import backup visible / blocking** | Backup before write; failure → abort | Preserved; Database contract owns mechanics; UI displays + blocks | UI displays; Database executes; Application Service requests | Test: backup failure → import aborts with clear UI message |
| **No UI direct DB** | Currently violated | Mandatory after migration | UI per §5.2 + §29 | Static check: zero Repository / database imports in UI |
| **No `_RemoteModule`** | Currently used in client mode | Migration shim only with removal gate | Communication per §11.2; UI uses Gateway per §7 | Static check: zero `_RemoteModule` instantiations in UI |
| **Typed Gateway only** | Currently mixed (direct repo + proxy) | Mandatory single Gateway boundary | UI per §7 | Static check: every screen uses Gateway only |
| **Client no PostgreSQL** | Currently enforced via proxy mechanism | Mandatory; client never holds DB credentials | UI per §6.1 + §5.2 | Static check: zero PostgreSQL driver imports on client |
| **SSE refresh safe** | Long-poll change_listener currently | SSE preferred; long-poll fallback during migration | Communication §15; UI subscribes via Gateway | Test: SSE event → main-thread subscriber → table refresh |
| **NotificationDisplayAdapter** | notifier.py in modules/ with PyQt | UI implements port; Services dispatcher invokes | UI per §14.1; Services & Jobs §9.2 | Static check: zero PyQt in services/; notification test |
| **Progress / cancel non-blocking** | BaseWindow worker drain mixin | Preserved + cancel via CancelToken | UI per §21 | Test: long-running import → UI responsive; cancel works |
| **No silent failures** | try/except RuntimeError overuse currently | Structured error handling per §19 | UI per §19 | Static check: warn on bare RuntimeError swallow |
| **Settings dynamic generation** | Built from column_meta | Preserved; data via Gateway SettingsView | UI per §16 | Visual regression; dynamic widget creation test |
| **History read-only** | Display only; no edit | Preserved | UI per §17 | Test: no edit / delete buttons on audit rows |
| **Status FK delete protection** | Block + clear message | Preserved at Application Service; UI displays | UI per §17.4 | Test: FK-blocked delete → clear message + no deletion |
| **Soft delete + Undo + 30-day window** | 10s toast + 30-day retention | Preserved (toast UI; Database tombstone) | UI per §15; Database / Services per Services & Jobs §6.3 | Visual regression; restore within window test |
| **Per-machine theme** | Stored in local_settings | Preserved via Configuration | UI per §22.4; Configuration owns | Test: theme NOT propagated via shared DB |
| **Bulk operations all-or-nothing** | Atomic at Repository | Preserved | UI per §15.10; Application Service / Database | Test: bulk delete atomic display |
| **Per-changed-field audit** | One audit row per changed field | Preserved at Application Service via Database | UI displays; Application Service composes | Test: 3 fields changed → 3 audit rows in history |
| **Read-only mode under outage** | Toolbar disabled, alert banner | Preserved via RPC_DISABLED event | UI per §19 | Test: server unreachable → mutation buttons disabled |
| **Dynamic columns per scope** | Table / form / filter built from column_meta | Preserved; column_meta_db consumed via Gateway | UI per §10.2 + §11; Application Service composes | Test: scope switch → table reflects scope's columns |
| **First-run wizard re-openable** | Role change → restart prompt | Preserved | UI per §18; Lifecycle/future owns ordering | Test: role change → restart prompt |
| **F-012 SMB security** | UNC paths from validated host only | Preserved at first-run wizard | UI displays validated host only | Test: discovered hostname NOT trusted for SMB |
| **F-038 cross-mode dataclass** | Imports from rpc_types | Preserved during migration; deprecated post-migration when typed Pydantic schemas full | UI uses typed Pydantic via Gateway; legacy `_RemoteModule` shim uses rpc_types | Static check on import sites |
| **CASE_RESTORED ≠ CASE_ADDED** | Distinct events | Preserved | Eventing primitive; UI subscribes per §15.6 | Test: restore → re-display row (NOT new insert) |
| **F-017 atomic snapshot** | column_meta + generation captured atomically in import | Preserved at Application Service / Database | UI displays; Application Service uses ColumnMetaRepository.snapshot | Test: schema change between analyze + commit → StaleSnapshotError → UI prompts re-analyze |

---

## 27. Technology / Representation Decisions

### 27.1 PyQt / Qt remains

**Decision (final)**: PyQt6 / Qt remains the UI toolkit.

**Rationale**:
- Mature, production-grade Windows support (preserved current §5.1).
- Existing 12,500-line UI codebase uses PyQt6.
- Replacing toolkit = wholesale UI rewrite = visual regression risk.
- PyInstaller bundling proven.
- Visual preservation rule (§2) makes toolkit replacement counter-productive.

**Rejected alternatives** (preserved current §7.4):
- ❌ CustomTkinter / Tkinter migration (Windows tooling weaker).
- ❌ Web-based UI (significant architectural shift; out of scope).
- ❌ Native (Windows API direct) (loss of cross-platform potential).
- ❌ Tauri / Electron (heavy runtime; mismatch with current desktop deployment).

**Future revisit**: only with strong evidence (e.g., PyQt6 EOL, breaking changes, performance crisis).

### 27.2 Presentation state representation

**Decision (final)**: explicit per-screen state objects + actions modules (per §8).

**NOT** a framework pattern (NOT MVVM, NOT MVI, NOT Redux). Just:
- `<Screen>State`: dataclass holding state.
- `<Screen>Actions`: class with methods that mutate state via Gateway calls.
- Widget: observes state + renders.

### 27.3 Gateway representation

**Decision (final)**: Protocol-typed `UiServiceGateway` + concrete `ClientGateway` + `StandaloneGateway` implementations (per §7).

### 27.4 Event subscription representation

**Decision (final)**: typed `EventSubscriber` from Cross-Cutting Primitives, accessed via Gateway:
```
subscription = gateway.subscribe_events(descriptors=(...,), owner=self)
```

Auto-released on owner close.

### 27.5 Progress / cancellation representation

**Decision (final)**:
- `CancelToken`: Protocol from Services & Jobs future §11.2.
- `ProgressCallback`: Protocol from Services & Jobs future §11.3.
- UI passes both to long-running Gateway methods.

### 27.6 UI adapter boundaries

**Decision (final)**: UI implements adapters for boundary protocols defined elsewhere:
- `NotificationDisplayAdapter` (defined in `services/contracts/notification_display.py`; implemented in `ui/adapters/notification_display.py`).
- `ProgressCallback` (defined in `services/workers/progress_models.py`; UI implements thread-safe wrapper that marshalls to UI thread).

### 27.7 Widgets stay visual

Widgets render + capture input. Domain logic / state mutation / Gateway calls live in actions / state objects (per §8).

### 27.8 Typed DTOs

UI consumes typed DTOs (frozen dataclasses) from Gateway. NOT raw dicts.

### 27.9 Event subscription lifecycle

Every subscribing widget / window owns unsubscribe on close (BaseWindow handles via subscriptions tracker).

### 27.10 No offline writes

Per §19.16 + Communication §21.7: fail-closed for disconnected mutations initially.

### 27.11 Manual visual regression checklist

Per §22.8: manual screenshot comparison per major screen before/after refactor. Automated visual regression tooling (e.g., `pytest-qt` + image diff) is open question §30.3.

### 27.12 NotificationDisplayAdapter in UI

Per §14.1: UI implements; Services dispatches via port.

### 27.13 FirstRunDialog as presentation of decisions

Per §18: FirstRunDialog displays + collects input; Configuration / Communication / Lifecycle own decisions (storage / pairing / boot ordering).

### 27.14 Acceptance for technology decisions

- [ ] PyQt6 remains; no toolkit replacement.
- [ ] Per-screen state + actions modules created (testable outside Qt).
- [ ] UiServiceGateway Protocol + 2 implementations created.
- [ ] Eventing + Reliability primitives consumed via injected contracts.
- [ ] No offline writes; fail-closed verified.
- [ ] Manual visual regression checklist committed.

---

## 28. Testing Blueprint

| Guarantee | Test Type | What it proves | Required before coding? |
|-----------|-----------|----------------|-------------------------|
| **No repository imports in UI** | Static / CI grep | Architectural boundary enforced | YES |
| **No database imports in UI** | Static / CI grep | Same | YES |
| **No `_RemoteModule` use** | Static / CI grep | Manifest §6 anti-pattern eliminated | YES |
| **No raw config / secret imports in UI** | Static / CI grep | Configuration boundary enforced | YES |
| **No BL direct imports in UI** | Static / CI grep | BL boundary enforced | YES |
| **No `event_bus` direct imports in widgets** | Static / CI grep | Eventing primitive boundary | YES |
| **MainWindow renders same structure** | UI smoke + visual regression | Visual preservation | YES |
| **Theme tokens unchanged** | Token byte-equivalence test | Visual preservation | YES |
| **TableWidget visual behavior preserved** | Visual regression checklist | Visual preservation | YES |
| **RecordForm OCC conflict display** | Integration | OCC visible (current §1.3 preserved) | YES |
| **Destructive delete default = No** | Unit (dialog test) | Snake.md 5.5 preserved | YES |
| **UndoToast restore action** | Integration | Restore via Gateway works | YES |
| **ImportIssueInspector behavior** | Integration | Inspector UX preserved | YES |
| **Import progress / cancel** | Integration + concurrency | Long-running non-blocking | YES |
| **Notification display adapter main-thread** | Integration | F-001 + G-7 preserved at adapter | YES |
| **Event unsubscribe on close** | Integration | BaseWindow auto-cleanup | YES |
| **Destroyed widget event ignored safely** | Failure-injection | _safe_dispatch guard preserved | YES |
| **SSE event refresh coalesced** | Concurrency | Debounce per §20.6 | YES |
| **Server unavailable UI state** | Integration | RPC_DISABLED event handling | YES |
| **Token expired UI state** | Integration | Re-auth prompt | YES |
| **Cert mismatch UI state** | Integration + security | Fail-closed; no auto-trust | YES |
| **Settings dynamic generation** | UI smoke | Per Configuration metadata | YES |
| **History read-only** | UI smoke | No edit / delete on audit rows | YES |
| **Status FK delete protection** | Integration | Application Service blocks; UI displays | YES |
| **Bulk operations atomic display** | Integration | All-or-nothing UX | YES |
| **CASE_RESTORED ≠ CASE_ADDED** | Integration | Distinct event handling | YES |
| **F-039 suspicious date** | Integration | User confirmation prompt | YES |
| **F-017 schema change during import** | Integration | Re-analyze prompt | YES |
| **F-012 SMB invariant** | Security | Validated host only | YES |
| **NotificationDisplayAdapter implements port** | Contract | Services dispatch via port | YES |
| **UiServiceGateway: same UI works on both backends** | Contract | Mode-independent code path | YES |
| **Worker drain bounded, no terminate** | Concurrency | Snake.md 5.7 preserved | YES |
| **Audit failure → rollback display** | Integration | BUG-02 / BUG-03 preserved | YES |
| **Per-machine theme** | Integration | NOT shared via DB | YES |
| **First-run role change restart prompt** | Integration | Preserved | YES |
| **Long-running import does NOT block UI thread** | Concurrency | Cancel button responsive | YES |

### 28.1 Test categories defined

- **Unit**: pure state / actions logic outside Qt.
- **UI smoke**: window opens + closes + renders expected widgets.
- **Visual regression / manual checklist**: per-screen pixel comparison before/after.
- **Contract tests with UiServiceGateway fake**: same screen test against MockGateway proves Gateway interface stable.
- **Eventing tests**: subscribe + publish + receive + unsubscribe on close.
- **Threading tests**: worker drain, cancel, no-terminate, marshalling.
- **Failure-injection**: destroyed widget, server unreachable, cert mismatch, token expired.
- **Client / server integration smoke**: both modes pass same UI smoke tests.

### 28.2 Test infrastructure required

- **MockGateway** (test-only `UiServiceGateway` implementation): records calls, returns configurable results.
- **Fake EventPublisher / EventSubscriber**: records + replays events.
- **TestClockProvider** + **Test cancel/progress callbacks**.
- **Visual regression checklist** (manual screenshots committed in repo for comparison).

### 28.3 Test order recommendation

1. Static / CI checks first (cheapest; prevent boundary violations).
2. Unit tests for state / actions (Qt-independent).
3. Contract tests for Gateway implementations.
4. UI smoke tests (window + widget rendering).
5. Visual regression manual checklist (before/after refactor).
6. Integration tests with MockGateway (full screen flows).
7. Eventing + threading tests.
8. Failure-injection tests.
9. End-to-end client + standalone smoke tests.

---

## 29. Static / CI Enforcement

### 29.1 Forbidden patterns (CI greps fail build)

| Pattern | Where | Reason |
|---------|-------|--------|
| `from modules import cases_db` | Any UI module | Repository import; use Gateway |
| `from modules import history_db` | Any UI module | Same |
| `from modules import column_meta_db` | Any UI module | Same |
| `from modules import settings_db` | Any UI module | Same |
| `from modules import status_db` | Any UI module | Same |
| `from modules import mapping_db` | Any UI module | Same |
| `from modules import file_manager` | Any UI module | Same; use Gateway upload/download |
| `from modules import upload_staging` | Any UI module | Same |
| `from modules import case_service` | Any UI module | Use Gateway |
| `from modules import import_writer / import_validator / excel_importer / excel_exporter / ical_exporter` | Any UI module | Use Gateway |
| `from modules import logic` | Any UI module | BL via Gateway / Application Service |
| `from modules.database` | Any UI module | Engine direct; use Gateway |
| `database.get_connection()` | Any UI module | Same |
| `database.close_all()` / `database.restore_from_backup()` / `database.reopen()` | Any UI module | Engine lifecycle moved out of UI |
| `column_meta_db.add_column / set_essential_role / delete_column` | Any UI module | Schema mutation REMOVED from UI |
| `business_logic.X` direct call | Any UI module | BL composed by Application Service |
| `from server import rpc_app` | Any UI module | Communication is the boundary |
| `class _RemoteModule:` | Any UI module | Manifest §6 anti-pattern; allowed only in `compatibility/legacy_remote_module.py` |
| `sys.modules['modules.` | Any UI module | sys.modules mutation; allowed only in `compatibility/legacy_proxy_install.py` |
| `from utils import app_config` | Any UI module | Configuration boundary |
| `from utils import settings_db` | Any UI module | Configuration boundary |
| `from utils import setting_keys` | Any UI module | Configuration boundary |
| `from utils import local_settings` | Any UI module | Configuration boundary |
| `from utils import secret_store` | Any UI module | SecretProvider boundary |
| `from utils import event_bus` direct call | UI widgets / screens | Use injected EventPublisher / EventSubscriber via Gateway |
| `event_bus.publish('` raw string | UI widgets | Use typed Eventing primitive |
| `from utils import circuit_breaker` direct | UI | Reliability primitive boundary; UI subscribes to events |
| `for attempt in range(` retry loops | UI | Reliability primitive boundary; use Gateway / Reliability via Communication |
| `time.sleep(N)` blocking call | UI thread | Non-blocking timers if needed |
| `QThread.terminate()` | UI | Cancellation tokens (cooperative) |
| `from PyQt6` in `services/` package | Services & Jobs modules | UI / Services boundary |
| Worker thread direct widget mutation | UI | Use Eventing primitive marshaller |
| New `theme_*` / `style_*` files | UI | Visual changes require approval |
| `setStyleSheet(...)` outside theme/styles modules | UI | Single source of truth for QSS |
| Hardcoded color values outside `ui/theme/tokens.py` | UI | Theme tokens source of truth |

### 29.2 Module size enforcement

- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Forces decomposition (replaces 7 monolithic windows ~12,500 lines).

### 29.3 Boundary import enforcement

CI tool (`import-linter` or AST checker):
- `ui/screens/*` does NOT import `modules/` (Repository) directly.
- `ui/widgets/*` does NOT import Application Service directly (use injected Gateway).
- `ui/state/*` does NOT import PyQt6 (state is Qt-independent).
- `ui/actions/*` does NOT import PyQt6 (actions are Qt-independent).
- `services/*` does NOT import `ui/` or PyQt6.

### 29.4 Visual change detection

- CI checks: no new theme files committed without approval marker.
- CI checks: no `setStyleSheet` calls outside theme/styles modules.
- CI checks: no hardcoded color hex values outside `ui/theme/tokens.py`.
- Manual checklist: visual regression screenshots reviewed before merge.

### 29.5 ContextVar discipline (cross-reference Communication §27.6)

- ContextVar **writes** restricted to Communication boundary middleware + Logging adapter.
- ContextVar **reads** outside boundary middleware + Logging adapter ⇒ flagged migration-only with required removal-gate annotation.
- UI uses explicit `IdentityContext` parameter (NEVER reads ContextVars for identity / authorization decisions).

### 29.6 Acceptance for static / CI enforcement

- [ ] All §29.1 forbidden patterns covered by ruff custom rules + import-linter config + custom AST checker.
- [ ] CI fails build on any forbidden pattern.
- [ ] Module size warnings + failures enforced.
- [ ] Visual change detection active.
- [ ] Cross-package import graph enforced.

---

## 30. Open Questions

> **فقط أَسئلَة غير قابِلَة للحَسم بأَدِلَّة current/ + approved future. كل سؤال = why-not-decidable + ما يَحسِمه + هل يَحجُب coding + المالِك.**

### 30.1 Exact presentation pattern name

**Why not decidable now**:
- §8 chose explicit per-screen state + actions (NOT MVVM / MVC / MVI specifically).
- Implementation may benefit from a specific pattern label later.

**What resolves**: implementation experience reveals pain points; team preference.

**Blocks coding?**: NO — explicit state + actions sufficient.

**Owner**: UI implementation team.

### 30.2 Whether server mode has minimal tray / status UI

**Why not decidable now**:
- §6.3 leaves optional operational UI for server.
- Operator preference unknown.

**What resolves**: operator feedback; production deployment requirements.

**Blocks coding?**: NO — server mode default is headless.

**Owner**: Operations + UI.

### 30.3 Visual regression testing tooling

**Why not decidable now**:
- §22.8 + §27.11 specify manual checklist for first impl.
- Automated visual regression (e.g., `pytest-qt` + image diff, Selenium) may help but adds infrastructure.

**What resolves**: regression frequency in production; CI capacity.

**Blocks coding?**: NO — manual checklist sufficient initially.

**Owner**: UI testing.

### 30.4 Exact offline / degraded UX copy

**Why not decidable now**:
- §19.18 + §19.7: connection status indicator + read-only banner.
- Exact wording / icons / colors require UX review.

**What resolves**: UX team review; user testing.

**Blocks coding?**: NO — placeholder copy sufficient initially.

**Owner**: UX + UI.

### 30.5 Whether settings mutation is exposed to clients

**Why not decidable now**:
- §16.6 settings update is admin-only.
- Whether admin operation is exposed via client UI vs CLI vs separate admin tool open.

**What resolves**: admin workflow review.

**Blocks coding?**: NO — admin operation can be CLI-only initially.

**Owner**: Configuration + UI.

### 30.6 How much of FirstRunDialog changes after Lifecycle / future

**Why not decidable now**:
- §18 preserves visual identity; refinements per Lifecycle / UI / future possible.
- Lifecycle / future architecture not yet designed.

**What resolves**: Lifecycle / future design; first-run flow review.

**Blocks coding?**: NO — current FirstRunDialog flow can be preserved with Gateway substitution; refinements deferred.

**Owner**: Lifecycle + UI.

### 30.7 Whether UI generated from OpenAPI client or handwritten Gateway

**Why not decidable now**:
- §27.3 + Communication §31.4: handwritten typed Gateway / ApiClient chosen for first impl.
- Generated client SDK (from OpenAPI) deferred.

**What resolves**: Gateway maintenance burden; tooling maturity.

**Blocks coding?**: NO — handwritten Gateway acceptable.

**Owner**: UI + Communication.

### 30.8 Tray ownership final location

**Why not decidable now**:
- §14.2 + Manifest §4.16: tray = UI surface; should be `ui/tray.py` (not `modules/tray.py`).
- Move is straightforward but timing of move depends on migration sequence.

**What resolves**: implementation step sequencing.

**Blocks coding?**: NO — move is mechanical; can happen in any sequence.

**Owner**: UI implementation.

---

## 31. Review Notes Before Coding

### 31.1 No visual redesign

Per §2 + §22:
- Keep current colors / shapes / layout identity unless user EXPLICITLY approves change.
- Architecture work alone does NOT justify visual changes.
- Visual change requires SEPARATE approval with screenshots before/after.

### 31.2 UI uses Gateway only

Per §7 + §23:
- NO direct Database / Repository / BL imports in UI.
- ALL data ops through `UiServiceGateway`.
- Static check enforces.

### 31.3 No `_RemoteModule`

Per §10.2 + Communication §11.2:
- UI must NOT depend on `sys.modules` proxy behavior.
- Migration shim contained in `compatibility/legacy_remote_module.py` with removal gate.
- New code uses typed Gateway only.

### 31.4 IdentityContext explicit

Per §7.6 + §11 + Communication §11.10 (corrected):
- NO hidden ContextVar authority for business / authorization / scope / audit decisions.
- UI passes explicit `IdentityContext` to every Gateway call.
- ContextVars for Communication boundary / Logging correlation only (migration-scope).

### 31.5 Events main-thread only

Per §20 + §21.7:
- SSE / Eventing updates MUST marshal to UI thread via Eventing primitive's adapter.
- Worker thread direct widget mutation = forbidden.

### 31.6 Services never import UI

Per §14.4 + Services & Jobs future §9.3:
- NotificationDisplayAdapter is a UI-side adapter implementation.
- Services dispatcher uses port; UI implements.
- ZERO `from PyQt6` in `services/`.

### 31.7 Import guarantees displayed, not owned

Per §12.15 + §26:
- UI respects atomicity / backup / validation results from Service.
- UI does NOT implement them.
- Pre-import backup, F-017 generation guard, CR-01 atomicity, F-018 tombstone race — all owned at Database / Application Service level.

### 31.8 Lifecycle remains separate

Per §5 + Lifecycle/future:
- UI states boot / shutdown needs.
- Lifecycle decides ordering.
- UI does NOT implement Lifecycle decisions.

### 31.9 Backing implementation continuity

- Current `ui/` modules MAY remain during migration via incremental refactor.
- Legacy paths (direct Repository imports) gated behind removal markers.
- New code uses Gateway + state + actions pattern.

### 31.10 Marker convention

Per Manifest §8:
- New UI markers use `UI-NN` prefix.
- Historical markers in current/ NOT modified.

### 31.11 No new top-level layer; migration root `ui/redesign/` allowed (Batch 4 — RCG-005 / F-022 reconciliation)

UI module organized internally per §4 module layout (TBD in implementation blueprint). **No new top-level layer beyond `01_ui/`.** This rule means: no new top-level package outside `Code/ui/` (so no `Code/ui_v2/` or `Code/presentation/`); no architectural folder that changes UI ownership or splits the UI layer in two.

**Migration root subtree `ui/redesign/` is explicitly allowed** as a temporary migration workspace **inside** the UI layer:

- `ui/redesign/` is **NOT a new architectural layer** — it is a subtree under `Code/ui/` that mirrors the target UI package tree (§4 module layout) during migration.
- Reason: the project's frozen-`ui/` discipline (per the `tests/test_ui_frozen.py` allowlist) prevents in-place modification of legacy `ui/` modules. New code per the §4 module layout lands under `ui/redesign/<package>/` mirroring the target shape so migration can proceed without violating the frozen allowlist.
- **Removal / cutover gate** (mandatory):
  - All migration steps from `ui/<legacy>` to `ui/redesign/<package>` complete (per Implementation Blueprint §28 sequencing).
  - All static checks per §31 + Blueprint §26 pass (UI does NOT import Repository, UI does NOT call ContextVar for identity, UI does NOT call PyQt outside `ui/`, etc.).
  - Visual preservation validated (per §1.1 + §2.4).
  - `tests/test_ui_frozen.py` allowlist updated reflecting the cutover.
  - At cutover, the migration root either (a) is **promoted** in-place (legacy `ui/<legacy>` modules retired; `ui/redesign/<package>/` paths flattened back into `ui/<package>/`), OR (b) is **retained as the new tree shape** under `ui/`. The cutover decision (which form) is **deferred** to a post-migration approval; this Architecture does not pre-commit to either form.
- **Visual preservation discipline applies inside `ui/redesign/`** — code under `ui/redesign/` MUST NOT change colors / fonts / spacing / window shapes / theme tokens / animation curves (per §1.1 + §2.4). The migration is a structural reorganization only.
- **Forbidden expansion**:
  - ❌ A `ui/redesign/services/` or `ui/redesign/business_logic/` folder (UI does NOT own these — §5.1 + §5.4).
  - ❌ A `ui/redesign/database/` folder (UI does NOT own DB — §5.2).
  - ❌ A `ui/redesign/eventing/` folder (Cross-Cutting Primitives owns — §5.8).
  - ❌ A `ui/redesign/communication/` folder (Communication owns transport — §5.3).
  - ❌ Any new subpackage outside the target §4 module layout.
  - ❌ Treating `ui/redesign/` as a permanent dual-tree (it has a removal/cutover gate; it does not exist after migration completes).

The earlier "No new layer / folder" wording is amended in this section to make the migration-root discipline explicit; the substance of the rule (no new top-level layer outside `ui/`; no new architectural folder that changes ownership) is preserved verbatim.

---

## 32. Closure

### 32.1 Status

This architecture is **ready for review**.

### 32.2 Decisions made (final)

#### Visual preservation
1. ✅ **Visual appearance preserved exactly** (§2). Current Glassmorphism Light identity + theme tokens + window shapes + custom rendering preserved.
2. ✅ **Visual change requires SEPARATE explicit user approval** — architecture work alone does NOT change visuals.
3. ✅ **Theme consolidation** allowed (single source of truth in `ui/theme/tokens.py`); values byte-equivalent.
4. ✅ **PyQt6 / Qt remains** as toolkit (§27.1) — replacing toolkit = visual regression risk + scope explosion.

#### UI ownership
5. ✅ **UI owns**: visual presentation + interaction + visual state + window lifecycle + dialogs + form / table / filter UI + import wizard / inspector + export progress + notification display adapter + tray adapter + undo / restore + OCC presentation + error display + progress / cancel UI + offline indicators + local visual preferences + event-to-UI-state reaction + main-thread marshalling for UI updates + presentation state.
6. ✅ **UI does NOT own**: business rules + database access + service orchestration + transport + secrets + settings semantics + Lifecycle + Logging + Eventing / Reliability primitive implementations.

#### Topology + Gateway
7. ✅ **Server / Client / Standalone topology**: UI behavior consistent across modes via single `UiServiceGateway` boundary.
8. ✅ **`UiServiceGateway`** is a Protocol with `ClientGateway` (wraps ApiClient) + `StandaloneGateway` (wraps Application Services directly).
9. ✅ **Same UI screen code path** in client + standalone modes (Gateway swap).
10. ✅ **Client never connects to PostgreSQL**.
11. ✅ **No `_RemoteModule`** as future architecture (migration-only with removal gate per Communication §11.2).
12. ✅ **No `sys.modules` proxy mutation** (per Communication §10.4 + §11.2).

#### Presentation state
13. ✅ **Explicit per-screen state objects + actions modules** (§8). NOT MVVM / MVI / Redux specifically — just separation that's testable outside Qt.
14. ✅ **Widgets stay visual** — render + capture input only.
15. ✅ **Typed DTOs** consumed from Gateway (NOT raw dicts).

#### Window split
16. ✅ **Main window split** into shell + presentation state + extracted child components (StatCards, Background); ≤ 500 lines per file warning, ≤ 800 lines failure.
17. ✅ **Window monoliths split** into shell + state + actions + child components per major screen.
18. ✅ **`tray.py` moved** from `modules/` to `ui/tray.py` (per Manifest §4.16).

#### Critical workflows
19. ✅ **OCC visible conflict** preserved at RecordForm (per §11.5 — "Edited externally" + reload option).
20. ✅ **Destructive default = No** preserved (Snake.md 5.5).
21. ✅ **UndoToast restore** preserved + queue / dedup improvement.
22. ✅ **Import wizard / inspector** preserved visually; data via Gateway; F-017 / F-038 / F-039 / CR-01 markers preserved.
23. ✅ **Pre-import backup visible / blocking** display preserved.
24. ✅ **CASE_RESTORED ≠ CASE_ADDED** distinction preserved (per §15.6).
25. ✅ **Soft delete + Undo + 30-day window** preserved.
26. ✅ **Bulk operations all-or-nothing** preserved.

#### Notification / Eventing
27. ✅ **NotificationDisplayAdapter**: UI implements port; Services dispatches via port; zero PyQt in `services/`.
28. ✅ **Eventing primitive** consumed via injected `EventSubscriber` through Gateway; main-thread marshalling preserved.
29. ✅ **SSE event refresh**: subscribed via Gateway; debounced for high-frequency events.
30. ✅ **Full resync**: invalidates UI caches + re-fetches state.

#### Threading + Reliability
31. ✅ **No long work on UI thread**; Gateway internally manages threading.
32. ✅ **Cancellation via CancelToken**; cooperative; no `QThread.terminate()`.
33. ✅ **Bounded worker drain** preserved (BaseWindow `wait_for_owned_workers` mixin).
34. ✅ **Reliability** consumed via Communication / Services boundary; no UI-side custom retry / breaker.

#### IdentityContext
35. ✅ **Explicit `IdentityContext`** parameter on every Gateway call (per Communication §11.10 corrected).
36. ✅ **No ContextVar authority** for business / authorization / scope / audit decisions in UI.

#### Settings / History / First-Run
37. ✅ **Settings** dynamic generation preserved; data via Gateway SettingsView; secrets never exposed raw.
38. ✅ **History** read-only viewer; data via Gateway.
39. ✅ **Status manager** FK-protected delete preserved.
40. ✅ **First-run wizard** visual preserved; storage via SecretProvider; pairing via Communication; F-012 SMB invariant preserved.

### 32.3 Decisions left open (per §30)

- §30.1 — Exact presentation pattern label (state + actions sufficient for first impl).
- §30.2 — Server-mode minimal tray (default headless).
- §30.3 — Automated visual regression tooling (manual checklist for first impl).
- §30.4 — Offline / degraded UX copy refinement (UX review).
- §30.5 — Whether settings mutation exposed to clients (admin workflow).
- §30.6 — Refinements to FirstRunDialog post-Lifecycle/future.
- §30.7 — Generated client SDK from OpenAPI (handwritten Gateway for first impl).
- §30.8 — Tray location move sequencing.

### 32.4 UI Implementation Blueprint can be written next?

**YES** — UI Implementation Blueprint can be written immediately after this architecture's approval.

**Conditions**:
- Blueprint consumes Cross-Cutting Primitives + Services & Jobs + Configuration + Communication + Database + BL approved future contracts.
- Blueprint MUST cite this architecture for every UI decision.
- Blueprint MUST NOT change visuals.
- Blueprint MUST NOT invent UI architecture not approved here.

### 32.5 What must Blueprint consult

**Mandatory cross-references to this file**:
- §2 visual preservation (non-negotiable).
- §6 topology (server/client/standalone).
- §7 UiServiceGateway (mandatory boundary).
- §8 presentation state (per-screen state + actions).
- §9 main window split.
- §10-§13 per-screen architecture (table / form / import / export).
- §14 NotificationDisplayAdapter (UI implements port).
- §15 undo / soft delete / restore.
- §16-§18 settings / history / first-run.
- §19 error / conflict / offline.
- §20-§21 eventing / threading.
- §22 theme / styles preserved.
- §23-§24 boundary tables.
- §25 anti-patterns.
- §26 behavioral guarantees.
- §29 static checks.

**Mandatory cross-references to other future files**:
- Cross-Cutting Primitives §5-§7 (Eventing) + §11-§17 (Reliability).
- Services & Jobs future §6 (Application Services consumed via Gateway).
- Services & Jobs future §9 (NotificationDisplayAdapter port to implement).
- Services & Jobs future §10 (DeadLetterService — admin UI if exposed).
- Services & Jobs future §22 (CancelToken + ProgressCallback contracts).
- Communication future §10 (ApiClient consumed by ClientGateway).
- Communication future §14 (SSE event subscription).
- Communication future §11 (auth) + §22 (pairing).
- BL future §3 (BL pure deterministic — UI never calls).
- Configuration future §6 (ConfigStore + SecretProvider via SettingsView).
- Configuration future §11 (IdentityContext shape).
- Database future (typed DTOs only; no UI access).

### 32.6 Coding can start after Blueprint approval?

**YES** — for local / single-process scope using Gateway with backing implementation continuity (current `cases_db` etc. can remain in-process for standalone mode initially via StandaloneGateway adapter).

**Blocked features**:
- Cross-process eventing beyond legacy `change_listener` (waits Communication SSE implementation).
- Long-running async job status API (waits Communication §16 implementation).
- Offline writes (out of scope for first impl).
- Multi-server HA (out of scope).

### 32.7 الخاتمَة الرَسمية

> **هذا الملف يَحسِم UI ownership + boundaries + presentation state + service consumption + event handling + threading + workflows + visual preservation + acceptance criteria.**
> **هو ليس implementation. ليس visual redesign. ليس Services design. ليس Communication design. ليس Lifecycle design.**
> **بَعد اعتِمادك، يَجوز كِتابَة UI Implementation Blueprint مُباشَرَة (يَستهلِك approved Cross-Cutting Primitives + Services & Jobs + Communication + Configuration + Database + BL contracts).**
> **VISUAL PRESERVATION RULE هي الـ rule الأَساسي: كل تَغيير في الـ visuals يَتَطَلَّب اعتِماد مُنفَصِل صَريح من المُستَخدِم.**

**هذا الملف لا يَفتَح implementation. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء أَيّ implementation step.**

---

## Batch 10 — UI Architecture §7.6 IdentityContext Field Migration Resolution Notes (NEW-001-extension)

**Status**: Resolved by Batch 10 (extended scope) on 2026-05-06.

**Files modified**:
- `layers/01_ui/future/00_ui_future_architecture.md` — §7.6 IdentityContext construction example rewritten with canonical fields.
- `layers/00_cross_reference_audit.md` — Batch 10 status section updated with NEW-001-extension closure.

**Finding addressed**: NEW-001-extension — UI Architecture §7.6 lines 706-714 still used the legacy form `IdentityContext(user=getpass.getuser(), ip='127.0.0.1', scope=..., source=ContextSource.UI, request_id=uuid4().hex)`. This was the third active mention of the legacy field naming, discovered during Batch 10 execution (originally out-of-scope; user-approved expansion of allowed-files).

**Resolution summary**:
UI Architecture §7.6 IdentityContext construction example rewritten to canonical Configuration §6.4.1 / Batch 7 shape:
- `user=getpass.getuser()` → `actor=getpass.getuser()` + `actor_kind=ActorKind.USER`.
- `source=ContextSource.UI` → `source=IdentitySource.local_ui`.
- Added required `correlation_id=uuid4().hex` (per Configuration §6.4.1 — required at construction).
- Inline annotations cite canonical field names + cross-reference to Batch 7 closure.
- Forbidden-pattern callout added removing the legacy form.

**Verification** (greps run after edits):
- `grep -n "IdentityContext(user=" layers/01_ui/future/00_ui_future_architecture.md` → zero active matches in active sections; matches only inside Resolution Notes / forbidden-pattern callouts.
- `grep -n "ContextSource\.UI" layers/01_ui/future/00_ui_future_architecture.md` → zero active matches in active code examples.
- `grep -n "actor=getpass\|IdentitySource\.local_ui\|actor_kind=ActorKind\.USER" layers/01_ui/future/00_ui_future_architecture.md` → canonical form active in §7.6.

**Residual risk**: none for UI Architecture. Cross-layer alignment complete: Communication Architecture §3.8 + UI Architecture §7.6 + UI Blueprint §10.5 + Configuration §6.4.1 + Services Blueprint §9.5 + Services Architecture §16.1 all use the same canonical `IdentityContext(actor=..., actor_kind=ActorKind.USER, ...)` shape.

---

**End of Batch 10 — UI Architecture §7.6 Resolution Notes (NEW-001-extension).**

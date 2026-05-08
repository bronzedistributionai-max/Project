# 29 — UI Layer Strengths

## 1. الغرض

ما الذي يَعمل بشكل صحيح في UI الحالية ويَستحق الحفاظ عليه كسلوك أو ضمان (لا كتنفيذ).

## 2. السلوكيات التي تَستحق النقل

### 2.1 BaseWindow contract = unified lifecycle
- automatic event subscribe/unsubscribe.
- counter-based pause/resume notifications.
- deterministic cleanup order (unsubscribe → resume → close).
- WA_DeleteOnClose للـ deterministic Qt teardown.
- worker drain mixin (no terminate).

### 2.2 Thread-safety patterns موَحَّدة
- `dialog_service` GUI thread fast path + deferred fallback.
- `event_bus` marshalling إلى main thread.
- `tray.py` icon swap عبر `QMetaObject.invokeMethod`.
- `QTimer.singleShot(0, ...)` للـ background → main thread.

### 2.3 Liveness guards صريحة
- `sip.isdeleted` checks في dialog_service و settings_window.
- `try: ... except RuntimeError: pass` على Qt accesses.
- destroyed.connect cleanup للـ refs في AppState.

### 2.4 Soft delete + Undo UX (Patch 1 #20)
- destructive action لا تُلغى فوراً.
- toast بـ Undo button 10 ثوانٍ.
- 30-day retention window.
- attachment folders preserved حتى purge.

### 2.5 Confirmation defaults safety (Snake.md 5.5)
- destructive dialogs explicit Yes | No، default=No.
- Enter/Space على unfocused = safe (No).

### 2.6 Lock guards critical section فقط (F-36)
- modal بدون lock.
- lock حول DB write + audit + publish.
- timeout retry بدلاً من blocking=False.

### 2.7 Audit-failure rollback (BUG-02، BUG-03)
- audit failure أثناء delete/undelete → rollback whole.
- legal compliance preserved.

### 2.8 Dynamic columns + scope-aware everywhere
- column_meta as schema-as-data.
- table headers، record_form، filter_popup كلها تُعَيد بناءها على changes.
- per-scope independent metadata.

### 2.9 Theme = per-machine (not shared DB)
- `local_settings.json` priority.
- prevents office-wide theme propagation.

### 2.10 Re-openable wizard (Patch 1 #19)
- FirstRunDialog من tray menu.
- role change → restart prompt (لا silent).

### 2.11 F-012 SMB security in wizard
- UNC paths من validated host فقط.
- no trust في discovery's hostname field.

### 2.12 F-038 cross-mode dataclass imports
- `from utils.rpc_types import X` للـ dataclasses كـ constructors.
- standalone + client modes consistent.

### 2.13 F-039 date column detection user-confirmed
- suspicious dates (median_year < 1970) require user approval.
- prevents Excel-serial misinterpretation.

### 2.14 F-017 atomic snapshot في import
- (mapping، generation) captured atomically.
- write fails loud لو metadata changed.
- prevents rows-in-wrong-columns.

### 2.15 CR-01 import atomicity
- single BEGIN IMMEDIATE wrapping all batches.
- zero rows أو all rows.

### 2.16 Pre-import backup إجباري (F-38)
- BACKUPS_DIR primary، %TEMP% fallback.
- backup failure → abort.
- secondary safety beyond CR-01.

### 2.17 HI-6 typed tray callbacks
- TypedDict + required keys check.
- typo = startup error.

### 2.18 Decoupling عبر event_bus
- data writers لا يَعرفون عن UI subscribers.
- multiple subscribers per event.
- automatic lifecycle binding (BaseWindow).

### 2.19 server-side event publishing (2026-04-23)
- data layer publishes بعد commit.
- cross-client sync via change_log.
- server's local UI سَواء.

### 2.20 CASE_RESTORED ≠ CASE_ADDED distinction
- error.md #27.
- prevents duplicate-row UI bugs in distributed sync.

### 2.21 read-only mode تحت circuit breaker
- toolbar disabled.
- alert banner واضح.
- user يَعرف أن server unreachable.

### 2.22 Daily reset failure banner
- DAILY_RESET_FAILED → yellow banner.
- DAILY_RESET_OK → hidden.
- transparency للـ system health.

### 2.23 Status filter STRICT semantics
- `status_name='X'` يَستثني NULL.
- explicit `no_status=True` للـ unassigned.
- predictable behavior.

### 2.24 Cross-scope fail-closed (F-018)
- column_values + scope='*' → DatabaseError.
- prevents silent broaden.

### 2.25 Cross-scope search expansion (F-010)
- search في `scope='*'` يَجمَع columns من كل workspaces.
- fail-broaden مَقصود (search = main user tool).

### 2.26 Font size scaling (table)
- A- / A+ buttons.
- row + header heights adapt.
- accessibility.

### 2.27 Filter popups cascading (FilterPopup)
- distinct values respect existing filters.
- prevents "select X then nothing matches".

### 2.28 (Blank) bucket explicit في filters
- NULL + empty string treated identically.
- user-visible bucket.

### 2.29 Status sort intentional (Expired top → N/A bottom)
- urgency-driven ordering.
- not alphabetical.

### 2.30 Per-row context menu
- Edit، Delete، History، Copy ID، Open Folder.
- rapid actions without toolbar trip.

### 2.31 Optimistic Concurrency Control حول edits
- `version` field tracked.
- conflict = visible error.
- no silent overwrites.

### 2.32 Per-changed-field audit (record_form)
- 3 fields changed → 3 audit rows.
- forensic detail.

### 2.33 Attachment-failure non-fatal
- record_form: attach 5، 3 succeed، 2 fail → case still saved.
- user يُعالج attachments separately.

### 2.34 Bulk operations atomic (delete_cases_batch، batch_update_field)
- all-or-nothing.
- no "X of Y" partial.

### 2.35 Dirty tracking + close prompt (settings_window)
- unsaved changes → confirm.
- Save & Close / Discard / Cancel.

### 2.36 Worker drain mixin (BaseWindow)
- automatic in subclasses.
- no terminate (lock safety).
- bounded timeout + leaked daemon acceptable.

### 2.37 Configurable max display (history_window)
- `HISTORY_MAX_DISPLAY` setting.
- memory bound.

### 2.38 Dynamic settings generation (settings_window)
- `app_settings` table → widgets.
- new settings = DB row + category, no code change.

### 2.39 Limits enforcement client-side (settings_window)
- ranges checked قبل save.
- prevents corrupt DB state.

### 2.40 Glassmorphism aesthetic consistency
- semi-transparent cards.
- purple accent palette.
- consistent across redesign.

## 3. ملخّص

40 سلوك load-bearing. الأنماط الأقوى:
- **lifecycle discipline** (BaseWindow + Qt patterns).
- **safety defaults** (No على destructive، lock around critical section فقط).
- **atomicity guarantees** (CR-01 import، bulk operations، audit-with-business).
- **transparency** (alert banners، DB_HEALTH_DEGRADED، failure messages).
- **scope awareness** (cross-scope fail-closed، per-scope independence).
- **decoupling** (event_bus، callbacks).
- **failure tolerance** (attachment failure، worker leak، dialog race).
- **user-confirmable workflows** (date detection، wizard، Undo).

الـ "stack" يَكشف عن **production-hardened UX** — كل safety measure له marker تاريخي يَشرحه.

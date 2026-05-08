# 06 — Upload Staging (`upload_staging.py`)

## 1. الغرض

`utils/upload_staging.py` (2,095 سطر) = file staging الذي يَنقل ملفات من client إلى server-readable location قبل RPC calls التي تَأخذ `path` arguments.

## 2. الفكرة الأساسية

### 2.1 Why staging
RPC server يَحتاج قراءة ملف من filesystem path. Client + server قد يَكونان على PCs مُختلفة. حل:
- Client يَنسَخ الملف إلى shared SMB staging directory.
- Server يَقرأ من نفس الـ directory (mounted أو network path).
- Server-side scope = `\\server\share\staging\`.
- Client-side scope = `Z:\staging\` أو `\\server\share\staging\`.

### 2.2 Two strategies

**Strategy A (auto-stage)** — single-call file-bearing RPCs (case_service.create_case، update_case):
- `api_client._stage_file_specs` يَستدعي `stage_for_upload` تلقائياً.
- Cleanup automatic (F-024).

**Strategy B (explicit)** — multi-call wizards (excel import):
- UI calls `stage_for_upload` directly.
- UI manages cleanup explicitly.

### 2.3 Server mode = no-op pass-through
لو role=server، `stage_for_upload(local_path)` يُعيد `local_path` بدون تَعديل.

### 2.4 Atomic quarantine pattern (Phase 4)
```
1. mkdir .inprogress_<uuid>/
2. copy file → .inprogress_<uuid>/file
3. write <uuid>.lock marker
4. rename .inprogress_<uuid> → <uuid>/
```

**Invariant**: لا window يَكون فيه final dir موجود بدون marker.

### 2.5 Heartbeat-protected lock marker (F-011)
Background thread يُحَدِّث mtime للـ lock marker كل 60s أثناء copy. cleanup_orphans Category-2 (1h TTL) يَنظر إلى mtime — heartbeat يَمنع reaping للـ uploads نشطة.

## 3. السلوكيات الموجودة

### 3.1 Public surface

| Function | الغرض |
|----------|-------|
| `stage_for_upload(local_path, progress_callback=None) → str` | main entry — copy + return server-local path |
| `cleanup_staged(server_local_path, timeout=5.0)` | sync cleanup post-staging |
| `cleanup_staged_async(server_local_path, timeout=5.0)` | fire-and-forget GUI variant |
| `cleanup_orphans(max_age_seconds=3600) → int` | server-side startup orphan sweep |
| `probe_share_access(unc_root, timeout=5.0)` | preflight SMB reachability check |
| `probe_share_access_classified(unc_root, timeout=5.0) → ShareProbeResult` | structured probe outcome |
| `is_already_staged(path) → bool` | check لو path في staging tree |

### 3.2 Atomic staging flow (`stage_for_upload`)

```python
def stage_for_upload(local_path):
    src = Path(local_path)
    
    # Sanitize filename (Batch 08 / Snake.md 7.1+7.3)
    safe_name = sanitize_user_filename(src.name)
    
    # Generate unique target
    target_uuid = uuid4().hex
    inprogress = staging_root / f".inprogress_{target_uuid}"
    final = staging_root / target_uuid
    
    # 1. mkdir quarantine
    inprogress.mkdir(parents=True, exist_ok=False)
    
    # 2. Start heartbeat thread (F-011)
    heartbeat = _start_marker_heartbeat(inprogress)
    
    try:
        # 3. Write lock marker
        marker = inprogress / f"{target_uuid}.lock"
        _write_marker_with_smb_retry(marker)
        
        # 4. Copy file
        shutil.copyfileobj(src, inprogress / safe_name)
        
        # 5. Atomic rename (Phase 4)
        _rename_with_smb_retry(inprogress, final)
        
        return str(final / safe_name)
    finally:
        heartbeat.stop_and_join()
```

### 3.3 Atomic rename مع timeout + grace (UPLD-02)

```python
def _atomic_rename(src, dst, timeout=10.0):
    promotion_done = threading.Event()
    
    def do_rename():
        os.rename(src, dst)
        promotion_done.set()
    
    thread = threading.Thread(target=do_rename)
    thread.start()
    
    if not promotion_done.wait(timeout):
        # F-009: timeout fired — but rename may have completed
        # Wait grace window (500ms) for rename to actually finish
        time.sleep(_PROMOTION_GRACE_SECONDS)
        
        if dst.exists():
            return  # rename succeeded after timeout
        
        # Rename never happened — register orphan
        _pending_orphans_register(src)
        raise StagingPromotionTimeoutError(...)
```

**F-009 distinguishes**:
- "rename never happened" → register orphan + raise.
- "rename succeeded but wall-clock fired before result delivered" → success.

Pre-fix: unconditionally deleted unc_dir على ANY exception → destroyed already-promoted dirs under load.

### 3.4 SMB transient retry (UPLD-02 Step 3)

```python
def _write_marker_with_smb_retry(marker):
    for attempt in range(3):
        try:
            marker.write_text(...)
            return
        except OSError as e:
            if attempt < 2:
                sleep(0.1 if attempt == 0 else 0.3)
                continue
            raise
```

3 attempts × (0.1s + 0.3s) = 0.4s max overhead. Absorbs AV oplock / sharing violations.

### 3.5 Pending orphans registry (UPLD-02 Step 2)

```python
_pending_orphans: list[tuple[str, str, float]] = []  # capped at 100
_pending_orphans_lock = threading.Lock()

def _pending_orphans_register(unc_dir):
    with _pending_orphans_lock:
        if len(_pending_orphans) >= 100:
            return  # cap
        _pending_orphans.append((unc_dir, str(uuid), time.time()))

def _pending_orphans_drain():
    # Called from next stage_for_upload call
    # Skips entries < 45s old (UPLD-02 follow-up: avoid racing in-flight rename)
    # 2s total budget، 1s per orphan
    ...
```

**Purpose**: Later `stage_for_upload` calls drain stuck orphans instead of waiting for server-side 1h sweeper.

### 3.6 Async cleanup pool (`cleanup_staged_async`)

```python
_async_cleanup_pool: ThreadPoolExecutor | None = None  # lazy daemon pool
_async_cleanup_pool_lock = threading.Lock()

def cleanup_staged_async(server_local_path):
    pool = _ensure_async_pool()
    pool.submit(cleanup_staged, server_local_path)
```

GUI doesn't block. F-013: `cleanup_staged` runs under `_run_with_timeout` (5s default).

### 3.7 Orphan sweep (`cleanup_orphans`)

```python
def cleanup_orphans(max_age_seconds=3600):
    # Category 1: .inprogress_<uuid>/ older than 60s (in-progress orphans)
    # Category 2: <uuid>/ where marker mtime > max_age_seconds (stale completed)
    ...
```

**F-011 invariant**: marker mtime is heartbeat-bumped during active copy. Category-2 reaping uses mtime، so heartbeat protects active uploads exceeding 1h.

### 3.8 Heartbeat thread lifecycle (F-011)

```python
class _MarkerHeartbeat:
    def start(self):
        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
        )
        self._thread.start()
    
    def _run(self):
        while not self._stop_event.is_set():
            try:
                os.utime(self._marker, None)  # bump mtime
            except OSError:
                pass  # transient SMB failure — log WARN، continue
            self._stop_event.wait(_STAGING_HEARTBEAT_INTERVAL_DEFAULT_SECONDS)
    
    def stop_and_join(self, timeout=2.0):
        self._stop_event.set()
        self._thread.join(timeout=timeout)
```

**KNOWN LIMITATION (lines 1701-1707)**: Heartbeat is cleanup-race MITIGATION، not correctness invariant. لو heartbeat fails، worst-case = pre-fix (race).

**Tripwire**: any future bypass (alternative streaming uploader، direct shutil.copy script) MUST also implement heartbeat.

### 3.9 Probe share access (preflight)

#### 3.9.1 Two-phase probe (`probe_share_access_classified`)
```
Phase 1: probe parent share
  ├── network reachable?
  ├── SMB protocol negotiate?
  └── credentials accepted?

Phase 2: probe staging subfolder
  └── subfolder exists?
```

**Distinct exception types**:
- `ShareUnreachableError` — Phase 1 fails (network).
- `ShareNotFoundError` — Phase 1 succeeds، parent missing.
- `StagingSubfolderMissingError` — Phase 1 succeeds، subfolder missing.
- `StagingSubfolderProbeHangError` — Phase 2 hangs (timeout).
- `UNCAuthenticationError` — credentials rejected.

UI maps to specific remediation messages.

#### 3.9.2 Stat-based existence (2026-04-23 A+D-lite)
Pre-fix: `Path.exists()` swallows OSError في Python 3.12+ — SMB auth errors misclassified as "share not found".
Post-fix: `.stat()` preserves WinError codes — auth errors bubble through.

#### 3.9.3 winerror code-first (KNOWN LIMITATION 2026-04-23)
- Primary: check `winerror` code (e.g., 1326 = LOGON_FAILURE).
- Fallback: text matching على English error strings.
- **Tripwire**: non-English Windows (Arabic، Chinese، Spanish) — text match fails. classifies as UNKNOWN.
- لو reports of UNKNOWN failures from non-English locales → add localized strings or check winerror first.

#### 3.9.4 F-010 bounded recovery probe
```python
# After timeout in main probe، recovery branch uses 1s budget
# (down from default 30-60s OS timeout)
RECOVERY_PROBE_TIMEOUT_SECONDS = 1.0
```
Prevents cascade re-block على same unreachable share.

### 3.10 Filename sanitization (Batch 08 / Snake.md 7.1+7.3)

Pre-staging:
- `CON`، `PRN`، `AUX`، إلخ → reject (Windows reserved names).
- `evil..pdf.` (trailing dots/spaces) → strip.
- `..\break` (path traversal) → strip.
- via `path_safety.sanitize_user_filename`.

### 3.11 Path containment (Batch 08 / Snake.md 7.4)

`cleanup_staged_body` verifies:
- `unc_dir` is DIRECT child of staging root.
- `unc_dir.name` matches uuid4-hex pattern.
- BUG-08 FIX: `_is_under` checks directory boundary، not just startswith. rejects sibling `C:\staging_backup` claimed inside `C:\staging`.

### 3.12 UNC prefix normalization
```python
os.path.realpath('\\\\?\\UNC\\server\\share\\x')  # collapses to '\\server\\share\\x'
```
Handles both `\\?\UNC\` and `\\` variants.

### 3.13 Configuration thresholds (UPLD-01)

| Setting | Default | Min | Max |
|---------|---------|-----|-----|
| `staging_promote_timeout_seconds` | 10.0 | 1.0 | 300.0 |
| `staging_heartbeat_interval_seconds` | 60.0 | 5.0 | 900.0 |

Configurable per-deployment via `app_config`.

### 3.14 Other internal constants
- `_PROMOTION_GRACE_SECONDS: 0.5` — wall-clock vs rename completion grace.
- `_PENDING_ORPHANS_CAP: 100`.
- `_DRAIN_TOTAL_BUDGET_SECONDS: 2.0`.
- `_DRAIN_PER_ORPHAN_SECONDS: 1.0`.
- `_PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS: 45.0` (UPLD-02 follow-up).
- `_SMB_RETRY_ATTEMPTS: 3` + (0.1, 0.3)s back-off.
- `_RECOVERY_PROBE_TIMEOUT_SECONDS: 1.0` (F-010).
- `_STAGING_HEARTBEAT_TOUCH_TIMEOUT_SECONDS: 1.0`.
- `_CLEANUP_STAGED_TIMEOUT_DEFAULT_SECONDS: 5.0` (F-013).
- `_INPROGRESS_ORPHAN_TTL_SECONDS: 60`.

### 3.15 Timing observability (Phase 5A.2)

```python
return {
    'mkdir_ms': ...,
    'marker_ms': ...,
    'rename_ms': ...,
    'retries': ...,
    'timeout_hit': bool,
}
```

Support diagnostics — operator can query metrics.

## 4. القواعد والضمانات

### 4.1 Atomic quarantine (Phase 4)
**الضمان**: لا window يَكون فيه final dir بدون marker.
**لو ضاع**: cleanup_orphans يَحذف uploads غير مكتملة OR يَترك incomplete uploads forever.

### 4.2 Heartbeat protection (F-011)
**الضمان**: long copies (> 1h) لا يُلتَقَطون كـ orphans.
**Tripwire**: any alternative uploader MUST inherit heartbeat.
**لو ضاع**: large file uploads على slow network destroyed mid-copy.

### 4.3 Timeout + grace + flag-based detection (F-009)
**الضمان**: rename success بعد timeout لا يُسَبِّب deletion of promoted dir.
**لو ضاع**: under load، promoted dirs deleted right after promotion.

### 4.4 SMB transient retry
**الضمان**: AV oplock / sharing violations لا يُسَبِّبون staging failures.
**لو ضاع**: false negatives على Windows مع antivirus.

### 4.5 Pending orphans drain
**الضمان**: stuck orphans لا يَنتظرون 1h server sweep.
**لو ضاع**: storage usage grows.

### 4.6 Pending orphan age-gate (UPLD-02 follow-up)
**الضمان**: drain لا يَتسابق مع in-flight rename operations.
**لو ضاع**: legitimate active uploads deleted.

### 4.7 F-010 bounded recovery probe
**الضمان**: post-timeout branch لا يَنتظر 30-60s OS default.
**لو ضاع**: cascading hangs على unreachable share.

### 4.8 Stat-based existence (2026-04-23 A+D-lite)
**الضمان**: SMB auth errors classified correctly.
**لو ضاع**: misclassified as "share not found" → operator misled.

### 4.9 Path containment (BUG-08)
**الضمان**: cleanup لا يَلمس sibling directories.
**لو ضاع**: `C:\staging_backup` deleted by mistake.

### 4.10 Filename sanitization (Batch 08 / Snake.md 7.1+7.3)
**الضمان**: malicious filenames لا يَختَرِقون staging.
**لو ضاع**: path traversal، Windows reserved name conflicts.

### 4.11 winerror code primary (KNOWN LIMITATION 2026-04-23)
**الضمان**: programmatic error classification.
**Tripwire**: non-English Windows fallback to UNKNOWN.

### 4.12 _run_with_timeout (cleanup_staged، F-013)
**الضمان**: unreachable share لا يُجَمِّد UI.
**لو ضاع**: 30-60s OS timeout blocking caller.

### 4.13 Async cleanup pool
**الضمان**: GUI cleanup non-blocking.
**لو ضاع**: GUI lag on every save.

## 5. الـ Edge cases المُعالَجة

### 5.1 SIGKILL between mkdir and rename
- Atomic quarantine (Phase 4): `.inprogress_<uuid>` exists → orphan sweep handles it.

### 5.2 Heartbeat thread fails mid-copy
- transient os.utime errors logged WARNING.
- copy continues.
- worst-case = pre-fix behavior (1h reaping risk).

### 5.3 Rename succeeds after wall-clock timeout
- F-009 grace window + flag check → return success.

### 5.4 SMB share temporarily unreachable
- _run_with_timeout caps wait.
- pending orphan registry تَستَوعب stuck dirs.
- recovery probe uses 1s timeout.

### 5.5 AV antivirus oplock conflict
- SMB retry: 3 × (0.1, 0.3)s.

### 5.6 User changes share permissions mid-upload
- Heartbeat fails → continue copy (best-effort).
- لو write fails → exception bubbles up.

### 5.7 Multiple concurrent stage_for_upload
- Each gets unique uuid → no collision.
- pending_orphans drain coordinated under lock.

### 5.8 staging path normalization (UNC variants)
- realpath collapses `\\?\UNC\` and `\\`.

### 5.9 Long filenames + Unicode
- sanitize_user_filename handles.

### 5.10 Disk fills during copy
- shutil.copyfileobj raises OSError.
- finally: heartbeat stop. partial unc_dir cleanup.

### 5.11 Server-mode no-op
- role=server → `stage_for_upload(local_path)` returns path unchanged.

## 6. المشاكل أو التعقيدات

### 6.1 الحجم
2,095 سطر — third-largest. Mixes:
- Atomic file ops.
- Heartbeat thread management.
- Pending orphans state machine.
- Probe + classify.
- Sanitization + path safety.
- Timing observability.

### 6.2 Module-level globals
~10 globals (_pending_orphans، _pending_orphans_lock، _async_cleanup_pool، _async_cleanup_pool_lock، إلخ).

### 6.3 Heartbeat as "best-effort"
- KNOWN LIMITATION line 1701-1707: مَيِّت لو future bypass.
- Tripwire لكنه structural — invariant غير قابل للاكتشاف بـ static analysis.

### 6.4 Multiple timeout layers
- Promote timeout (10s).
- Grace window (500ms).
- SMB retry back-off (0.4s).
- Recovery probe (1s).
- Heartbeat interval (60s).
- Cleanup timeout (5s).
- Orphan TTL (1h).

تَتَفاعل بشكل complex. testing requires careful orchestration.

### 6.5 Classification heuristics
- winerror codes vs text matching → fallback chain.
- non-English Windows = degraded experience.

### 6.6 SMB transient detection
- limited to `OSError` types — doesn't cover all SMB errors.

## 7. الكسور الحدودية

### 7.1 upload_staging → app_config
- reads `staging_paths()`، `staging_promote_timeout_seconds`، `staging_heartbeat_interval_seconds`، `secondary_backup_path`.
- acceptable cross-cutting.

### 7.2 upload_staging → path_safety
- imports `sanitize_user_filename`، `UnsafeFilenameError`، `assert_inside`.
- acceptable cross-cutting.

### 7.3 upload_staging → event_bus (via scheduler)
- publishes `DB_HEALTH_DEGRADED` على secondary backup failure.

### 7.4 upload_staging integration in api_client
- api_client._stage_file_specs imports + uses upload_staging.
- transport-level concern coupled to file-staging concern.

### 7.5 upload_staging integration in scheduler
- scheduler runs daily cleanup_orphans.

### 7.6 upload_staging consumed by import flow
- excel_importer reads from staging.
- import_writer reads from staging.

## 8. الدليل المختصر

**File**: `utils/upload_staging.py` (2,095 سطر).

**Public surface**:
- `stage_for_upload(local_path, progress_callback)` — line 1141.
- `cleanup_staged(server_local_path, timeout)` — line 1890.
- `cleanup_staged_async(server_local_path, timeout)` — line 1955.
- `cleanup_orphans(max_age_seconds)` — line 2007.
- `probe_share_access(unc_root, timeout)` — line 1018.
- `probe_share_access_classified(unc_root, timeout)` — line 254.
- `is_already_staged(path)` — line 995.

**Internal helpers**:
- `_pending_orphans_register/drain` — lines 644-770.
- `_run_with_timeout` — line 388.
- `_path_exists` (bounded) — line 923.
- `_start_marker_heartbeat` — line 1525.
- `_atomic_rename` — within stage_for_upload body.

**Exceptions**:
- `ShareUnreachableError`، `ShareNotFoundError`، `StagingSubfolderMissingError`، `StagingSubfolderProbeHangError`، `UNCAuthenticationError`، `StagingPromotionTimeoutError`.

**Markers**:
- F-4، F-8، F-009، F-010، F-011، F-013، F-014.
- UPLD-01، UPLD-02 (Step 1، 2، 3 + follow-up).
- Phase 4 (atomic quarantine)، Phase 5A.2 (timing observability).
- Batch 08 / Snake.md 7.1+7.3+7.4.
- BUG-08 (path containment).
- 2026-04-23 (A+D-lite + share-probe-classify).
- R3-9، R5-3، R5-7، R2-14.

**Configuration thresholds**: documented في §3.13-3.14.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً

- Atomic quarantine (.inprogress_<uuid> → rename) pattern.
- Heartbeat-protected lock marker (F-011 invariant).
- Wall-clock timeout + grace + flag detection (F-009).
- SMB transient retry (3 × backoff).
- Pending orphans registry pattern.
- Pending-orphan age-gate (UPLD-02 follow-up).
- Bounded recovery probe (F-010).
- Stat-based existence (2026-04-23 A+D-lite).
- Path containment (BUG-08).
- Filename sanitization (Batch 08 / Snake.md 7.1+7.3+7.4).
- Two-phase probe + classified exceptions.
- Async cleanup pool pattern.
- _run_with_timeout (F-013).
- Timing observability (Phase 5A.2).
- winerror-first classification (with fallback documented).

### 9.2 ما لا يَنتقل بشكله الحالي

- 2,095-line monolith.
- Module-level globals.
- Heartbeat-as-mitigation (NOT invariant) — tripwire-protected coupling.
- Hardcoded thresholds (configurable لكن code-defined).
- text-matching fallback في classification.
- ad-hoc pending_orphans state machine.
- Mixed concerns (staging + cleanup + probe + classify + observability).

### 9.3 ما هو غير مَحسوم في current

- شَكل الـ staging mechanism (SMB share vs HTTP upload vs cloud).
- شَكل الـ atomic guarantee (quarantine-rename vs other).
- شَكل الـ heartbeat (file mtime vs DB row vs lock service).
- شَكل الـ cleanup policy (TTL-only vs reference-counted vs explicit-release).
- شَكل الـ classification (programmatic codes vs heuristics).
- هل streaming upload يَنفع (no temp file)؟
- هل authenticated SMB credentials cached?

# 12 — Upload Staging (`upload_staging.py`)

> **ملاحظة الملكية**: `utils/upload_staging.py` (2,095 سطر) = **مَلكية مُشْتَرَكة** بين Services & Jobs (file-transfer service) و Communication (transport-level integration with api_client). حُلِّل أيضاً في Communication/current. هنا تَحليل من زاوية file-transfer service.

## 1. الغرض

file staging service ينقل ملفات من client إلى server-readable location قبل RPC calls التي تَأخذ `path` arguments. server-mode = no-op pass-through.

## 2. الفكرة الأساسية

### 2.1 Why staging
RPC server يَحتاج قراءة ملف من filesystem path. Client + server قد يَكونان على PCs مُختلفة. حل:
- Client يَنسَخ الملف إلى shared SMB staging directory.
- Server يَقرأ من نفس الـ directory.

### 2.2 Two strategies

**Strategy A (auto-stage)** — single-call file-bearing RPCs (case_service.create_case، update_case):
- `api_client._stage_file_specs` يَستدعي `stage_for_upload` تلقائياً.
- Cleanup automatic (F-024).

**Strategy B (explicit)** — multi-call wizards (excel import):
- UI calls `stage_for_upload` directly.
- UI manages cleanup explicitly.

### 2.3 Atomic quarantine pattern (Phase 4)

```
1. mkdir .inprogress_<uuid>/
2. copy file → .inprogress_<uuid>/file
3. write <uuid>.lock marker
4. rename .inprogress_<uuid> → <uuid>/
```

**Invariant**: لا window يَكون فيه final dir موجود بدون marker.

### 2.4 Heartbeat-protected lock marker (F-011)
Background thread يُحَدِّث mtime للـ lock marker كل 60s أثناء copy.
**KNOWN LIMITATION**: heartbeat = MITIGATION، NOT correctness invariant.

## 3. السلوكيات الفعلية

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

### 3.2 Atomic staging flow

```python
def stage_for_upload(local_path):
    src = Path(local_path)
    safe_name = sanitize_user_filename(src.name)  # Batch 08 / Snake.md 7.1+7.3
    
    target_uuid = uuid4().hex
    inprogress = staging_root / f".inprogress_{target_uuid}"
    final = staging_root / target_uuid
    
    inprogress.mkdir(parents=True, exist_ok=False)  # Phase 4
    heartbeat = _start_marker_heartbeat(inprogress)  # F-011
    
    try:
        marker = inprogress / f"{target_uuid}.lock"
        _write_marker_with_smb_retry(marker)  # UPLD-02 Step 3
        shutil.copyfileobj(src, inprogress / safe_name)
        _rename_with_smb_retry(inprogress, final)  # F-009
        return str(final / safe_name)
    finally:
        heartbeat.stop_and_join()
```

### 3.3 F-009 atomic rename مع timeout + grace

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
        time.sleep(_PROMOTION_GRACE_SECONDS)  # 0.5s grace
        
        if dst.exists():
            return  # rename succeeded after timeout
        
        # Rename never happened — register orphan
        _pending_orphans_register(src)
        raise StagingPromotionTimeoutError(...)
```

distinguishes "rename never happened" vs "rename succeeded after timeout".

### 3.4 UPLD-02 SMB transient retry

```python
def _write_marker_with_smb_retry(marker):
    for attempt in range(3):
        try:
            marker.write_text(...)
            return
        except OSError:
            if attempt < 2:
                sleep(0.1 if attempt == 0 else 0.3)
                continue
            raise
```

3 attempts × (0.1، 0.3)s. absorbs AV oplock / sharing violations.

### 3.5 Pending orphans drain (UPLD-02 Step 2)

```python
_pending_orphans: list[(str, str, float)] = []  # capped at 100
_pending_orphans_lock = threading.Lock()

# Later stage_for_upload calls drain stuck orphans
# Skip entries < 45s old (UPLD-02 follow-up: avoid racing in-flight rename)
# 2s total budget, 1s per orphan
```

### 3.6 Two-phase probe + classified exceptions

```python
# Phase 1: parent share
#   - network reachable?
#   - SMB protocol negotiate?
#   - credentials accepted?
# Phase 2: staging subfolder

# Distinct exception types:
ShareUnreachableError       # Phase 1 fails (network)
ShareNotFoundError          # Phase 1 succeeds, parent missing
StagingSubfolderMissingError # Phase 1 succeeds, subfolder missing
StagingSubfolderProbeHangError # Phase 2 hangs (timeout)
UNCAuthenticationError      # credentials rejected
```

### 3.7 F-010 bounded recovery probe

post-timeout branch uses 1s budget (down from default 30-60s OS timeout). prevents cascade re-block على same unreachable share.

### 3.8 2026-04-23 stat-based existence (A+D-lite)

Pre-fix: `Path.exists()` swallows OSError في Python 3.12+ — SMB auth errors misclassified as "share not found".
Post-fix: `.stat()` preserves WinError codes.

### 3.9 KNOWN LIMITATION 2026-04-23 winerror code-first

- Primary: check `winerror` (e.g., 1326 = LOGON_FAILURE).
- Fallback: text matching على English error strings.
- **Tripwire**: non-English Windows (Arabic، Chinese، Spanish) → text match fails. classified as UNKNOWN.

### 3.10 BUG-08 path containment

```python
def _is_under(child, parent):
    # Directory boundary check (NOT startswith)
    # Rejects sibling C:\staging_backup claimed inside C:\staging
    ...
```

### 3.11 cleanup_orphans — 2 categories

- **Category 1**: `.inprogress_<uuid>/` older than 60s (in-progress orphans).
- **Category 2**: `<uuid>/` where marker mtime > max_age_seconds (stale completed).

F-011 invariant: marker mtime is heartbeat-bumped during active copy. Category-2 reaping uses mtime → heartbeat protects active uploads exceeding 1h.

### 3.12 F-013 cleanup_staged timeout

`cleanup_staged` runs under `_run_with_timeout` (5s default). unreachable share لا يُجَمِّد UI.

### 3.13 Async cleanup pool

```python
_async_cleanup_pool: ThreadPoolExecutor | None = None  # lazy daemon pool

def cleanup_staged_async(server_local_path):
    pool = _ensure_async_pool()
    pool.submit(cleanup_staged, server_local_path)
```

GUI doesn't block.

### 3.14 Configuration thresholds

| Setting | Default | Min | Max |
|---------|---------|-----|-----|
| `staging_promote_timeout_seconds` | 10.0 | 1.0 | 300.0 |
| `staging_heartbeat_interval_seconds` | 60.0 | 5.0 | 900.0 |
| `_PROMOTION_GRACE_SECONDS` | 0.5 | — | — |
| `_PENDING_ORPHANS_CAP` | 100 | — | — |
| `_DRAIN_TOTAL_BUDGET_SECONDS` | 2.0 | — | — |
| `_DRAIN_PER_ORPHAN_SECONDS` | 1.0 | — | — |
| `_PENDING_ORPHAN_DRAIN_MIN_AGE_SECONDS` | 45.0 | — | — |
| `_SMB_RETRY_ATTEMPTS` | 3 | — | — |
| `_RECOVERY_PROBE_TIMEOUT_SECONDS` | 1.0 | — | — |
| `_CLEANUP_STAGED_TIMEOUT_DEFAULT_SECONDS` | 5.0 | — | — |
| `_INPROGRESS_ORPHAN_TTL_SECONDS` | 60 | — | — |

## 4. القواعد والضمانات

### 4.1 Atomic quarantine (Phase 4)
**الضمان**: لا window يَكون فيه final dir بدون marker.

### 4.2 Heartbeat protection (F-011)
**الضمان**: long copies (> 1h) لا يُلتَقَطون كـ orphans.
**Tripwire**: any alternative uploader MUST inherit heartbeat (KNOWN LIMITATION، invariant غير enforceable).

### 4.3 F-009 timeout + grace + flag
**الضمان**: rename success بعد timeout لا يُسَبِّب deletion.

### 4.4 SMB transient retry
**الضمان**: AV oplock / sharing violations absorbed.

### 4.5 Pending orphans drain
**الضمان**: stuck orphans لا يَنتظرون 1h server sweep.

### 4.6 Pending orphan age-gate (UPLD-02 follow-up)
**الضمان**: drain لا يَتسابق مع in-flight rename.

### 4.7 F-010 bounded recovery probe
**الضمان**: post-timeout لا يَنتظر 30-60s OS default.

### 4.8 Stat-based existence
**الضمان**: SMB auth errors classified correctly.

### 4.9 Path containment (BUG-08)
**الضمان**: cleanup لا يَلمس sibling directories.

### 4.10 Filename sanitization (Batch 08 / Snake.md 7.1+7.3)
**الضمان**: malicious filenames blocked.

### 4.11 winerror primary classification
**الضمان**: programmatic error classification.
**Tripwire**: non-English fallback to UNKNOWN.

### 4.12 _run_with_timeout (F-013)
**الضمان**: unreachable share لا يُجَمِّد UI.

### 4.13 Async cleanup pool
**الضمان**: GUI cleanup non-blocking.

## 5. الـ Edge cases المُعالَجة

- SIGKILL between mkdir + rename → atomic quarantine.
- Heartbeat thread fails → continue copy (best-effort).
- Rename succeeds after timeout → F-009 grace + flag.
- SMB share temporarily unreachable → bounded probes.
- AV antivirus oplock conflict → SMB retry.
- Concurrent stage_for_upload → unique uuid.
- UNC prefix variants → realpath collapses.
- Long filenames + Unicode → sanitize.
- Disk fills during copy → OSError + heartbeat stop.
- Server-mode no-op → return path unchanged.

## 6. التَعقيدات

- 2,095 سطر.
- Multiple timeout layers (promote 10s، grace 0.5s، SMB retry 0.4s، recovery 1s، heartbeat 60s، cleanup 5s، orphan TTL 1h).
- Heartbeat = mitigation NOT invariant (KNOWN LIMITATION).
- Classification heuristics (winerror + text fallback).
- Pending orphans state machine.

## 7. كسور الحدود

### 7.1 upload_staging → app_config
- staging paths، promote timeout، heartbeat interval.

### 7.2 upload_staging → path_safety
- sanitize_user_filename، assert_inside.

### 7.3 upload_staging → event_bus (via scheduler)
- DB_HEALTH_DEGRADED على secondary backup failure.

### 7.4 upload_staging integrated في api_client (Communication)
- Cross-layer: file-transfer service touched by transport.

### 7.5 upload_staging consumed by scheduler (cleanup_orphans)
- daily orphan sweep.

### 7.6 upload_staging consumed by import flow
- excel_importer / import_writer read from staging.

## 8. الدليل المختصر

**File**: `utils/upload_staging.py` (2,095 سطر).
**Public**: stage_for_upload، cleanup_staged، cleanup_staged_async، cleanup_orphans، probe_share_access، probe_share_access_classified، is_already_staged.
**Internal**: _pending_orphans_register/drain، _run_with_timeout، _path_exists (bounded)، _start_marker_heartbeat، _atomic_rename.
**Exceptions**: ShareUnreachableError، ShareNotFoundError، StagingSubfolderMissingError، StagingSubfolderProbeHangError، UNCAuthenticationError، StagingPromotionTimeoutError.
**Markers**: F-4، F-8، F-009، F-010، F-011، F-013، F-014، UPLD-01، UPLD-02 (Step 1+2+3+follow-up)، Phase 4، Phase 5A.2、Batch 08 / Snake.md 7.1+7.3+7.4، BUG-08، 2026-04-23、R3-9、R5-3、R5-7、R2-14.

## 9. ملاحظات للمستقبل

### 9.1 ما يَنتقل سلوكياً
- Atomic quarantine (.inprogress_<uuid> → rename).
- Heartbeat-protected lock marker (F-011 invariant + tripwire).
- Wall-clock + grace + flag detection (F-009).
- SMB transient retry pattern.
- Pending orphans registry + age-gate.
- Bounded recovery probe.
- Stat-based existence.
- Path containment.
- Filename sanitization.
- Two-phase probe + classified exceptions.
- Async cleanup pool.
- _run_with_timeout (F-013).
- winerror-first classification.

### 9.2 ما لا يَنتقل بشكله الحالي
- 2,095-line monolith.
- Module-level globals.
- Heartbeat-as-mitigation (NOT invariant) — tripwire-protected.
- Hardcoded thresholds.
- Text-matching fallback (non-English Windows degraded).
- Ad-hoc pending_orphans state machine.

### 9.3 ما هو غير مَحسوم
- شَكل الـ staging mechanism (SMB share vs HTTP upload vs cloud).
- شَكل الـ atomic guarantee.
- شَكل الـ heartbeat (file mtime vs DB row vs lock service).
- شَكل الـ cleanup policy.
- شَكل الـ classification.
- هل streaming upload يَنفع (no temp file)؟
- هل authenticated SMB credentials cached؟

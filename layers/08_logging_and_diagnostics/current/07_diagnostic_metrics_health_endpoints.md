# 07 — /diagnostic + /metrics + /health Endpoints (Touched-by Communication)

> **مَلاحظة المَلكية**: الـ 3 endpoints + helpers يَعيشون في `server/rpc_app.py` (3,639 سطر، Communication file). هنا نُحَلِّلهم من زاوية Logging كـ observability surfaces. حُلِّل أيضاً للـ transport mechanics في طبقة Communication.

## 1. الغرض

تَوصيف 3 endpoints + helpers من زاوية Logging:
- `/diagnostic` + `_build_diagnostic_payload` — structured JSON payload (R7-5).
- `/metrics` + `_build_metrics_text` — Prometheus-style gauges (error.md #31).
- `/health` + `set_init_error/_get_init_error` — connectivity + version + init error visibility (R6-13، F-010، F-11، F-044).

كل الـ 3 endpoints auth-gated (bearer token).

## 2. /diagnostic + _build_diagnostic_payload (rpc_app.py:1351-1420)

### 2.1 _build_diagnostic_payload() — قراءة فعلية، lines 1351-1413

من قراءة فعلية، payload structure:

**Always-present fields**:
```
{
    "version": APP_VERSION,
    "uptime_seconds": int(time.time() - _started_at),
    "system_time": _dt.datetime.now().isoformat(),
    "current_change_seq": current_change_seq(),
    "import_in_progress": _global_import_active.is_set(),
}
```

**DB enrichment (best-effort، lines 1367-1379)**:
```
try:
    from modules.database import get_connection
    conn = get_connection()
    sv = conn.execute("PRAGMA user_version").fetchone()
    payload["schema_version"] = int(sv[0]) if sv else None
    jm = conn.execute("PRAGMA journal_mode").fetchone()
    payload["journal_mode"] = jm[0] if jm else None
    qc = conn.execute("PRAGMA quick_check").fetchone()
    payload["quick_check"] = qc[0] if qc else None
    cc = conn.execute("SELECT COUNT(*) FROM cases").fetchone()
    payload["case_count"] = int(cc[0]) if cc else 0
except Exception as exc:
    payload["db_error"] = str(exc)
```

**Backup enrichment (best-effort، lines 1380-1401)**:
```
try:
    from utils.helpers import BACKUPS_DIR
    backups = sorted(_Path(BACKUPS_DIR).glob("auto_backup_*.db"), ...)
    if backups:
        latest = backups[0]
        payload["last_backup_at"] = ISO datetime
        payload["last_backup_size_mb"] = float
    else:
        payload["last_backup_at"] = None
        payload["last_backup_size_mb"] = 0
except Exception:
    pass  # F-08 P4 Day 1 (2026-04-19)
```

**RPC log enrichment (best-effort، lines 1402-1412)**:
```
try:
    from utils.logger import RPC_LOG_PATH
    if RPC_LOG_PATH.exists():
        payload["rpc_log_size_mb"] = round(
            RPC_LOG_PATH.stat().st_size / (1024 * 1024), 2
        )
except Exception:
    pass  # F-08 P4 Day 1
```

### 2.2 /diagnostic endpoint (lines 1416-1420)

من قراءة فعلية:
```
@app.get("/diagnostic")
def diagnostic(authorization: str | None = Header(default=None)):
    _check_auth(authorization)
    return _build_diagnostic_payload()
```

auth-required.

### 2.3 ملاحظات مُهِمَّة

- **Payload لا يَمُرّ عبر redaction** في rpc_app side. الـ redaction يَحدُث في caller (utils/diagnostic.py:139 + 141).
- **best-effort enrichment** = silent skip. operator لا يَرى لماذا fields ناقصة. F-08 P4 Day 1 markers documented في comments lines 1397-1401، 1409-1412.

## 3. /metrics + _build_metrics_text (rpc_app.py:1424-1570)

### 3.1 _build_metrics_text() — قراءة فعلية، lines 1424-1552

**OpenMetrics format** (lines 1438-1443):
```
def _gauge(name, value, help_text):
    lines.append(f"# HELP {name} {help_text}")
    lines.append(f"# TYPE {name} gauge")
    lines.append(f"{name} {value}")
```

**9 gauges**:

| Gauge | Source | Lock | Lines |
|-------|--------|------|-------|
| `tradem_uptime_seconds` | `time.time() - _started_at` | none | 1447-1451 |
| `tradem_change_log_seq_total` | `_change_seq` | `_persist_lock + _changes_lock` (SRV-04) | 1470-1478 |
| `tradem_change_log_ring_size` | `len(_change_log)` | same | 1470-1483 |
| `tradem_idempotency_cache_size` | `len(_idem_cache)` | `_idem_lock` | 1487-1493 |
| `tradem_import_sessions_active` | `len(_import_sessions)` | `_import_sessions_lock` | 1498-1504 |
| `tradem_presence_entries` | `len(_editing)` | `_presence_lock` | 1508-1514 |
| `tradem_rate_buckets_ip` | `len(_rate_buckets)` | `_rate_lock` | 1518-1526 |
| `tradem_rate_buckets_token` | `len(_token_rate_buckets)` | `_token_rate_lock` | 1520-1531 |
| `tradem_db_volume_free_fraction` | `shutil.disk_usage(...)` | best-effort try/pass | 1536-1548 |

### 3.2 SRV-04 lock-pair (lines 1457-1473)

من قراءة فعلية، docstring + code:
```
# SRV-04 FIX (2026-04-17): read BOTH values under ``_persist_lock``
# (the lock that wraps the full allocate → persist → append
# pipeline in ``record_change``). Previously this snapshot used
# only ``_changes_lock`` which is held for the seq-increment and
# the deque append separately — with a disk write between them
# outside the lock. A scraper reading between those two critical
# sections observed ``_change_seq`` advanced but ``_change_log``
# not yet appended, producing seq > log_size and tripping
# monitoring alerts on a perfectly healthy server.

with _persist_lock:
    with _changes_lock:
        seq_now = _change_seq
        log_size = len(_change_log)
```

**ملاحظة**: SRV-04 هنا يَعمَل scraper-side. لكن `current_change_seq()` (lines 2778-2800) يَستَخدِم `_changes_lock` فقط (F-001 audit fix follow-up). الـ snapshot لـ /metrics لا يَزال يَستَخدِم both locks.

### 3.3 Disk usage gauge (lines 1536-1548)

من قراءة فعلية:
```
try:
    import shutil
    from modules import database as _db
    if _db._db_path is not None:
        _u = shutil.disk_usage(str(_db._db_path.parent))
        frac = (_u.free / _u.total) if _u.total > 0 else 1.0
        _gauge(
            "tradem_db_volume_free_fraction",
            round(frac, 4),
            "Free-space fraction (0..1) of the DB volume.",
        )
except Exception:
    pass  # metrics endpoint never breaks on best-effort probes
```

**ملاحظة**: يَكشِف database internals (`_db._db_path`) — abstraction leak.

### 3.4 Trailing newline (lines 1550-1552)

```
lines.append("")
return "\n".join(lines)
```

OpenMetrics requires.

### 3.5 /metrics endpoint (lines 1555-1570)

من قراءة فعلية:
```
@app.get("/metrics")
def metrics(authorization):
    _check_auth(authorization)
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(
        content=_build_metrics_text(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
```

**Auth rationale (line 1559-1563)**:
> "the metrics body carries no secrets ... but we keep the auth gate so scan traffic hitting /metrics without credentials still increments the rate-limit bucket rather than landing a free health probe."

## 4. /health + init_error state (rpc_app.py:57-238 + 1574-1592)

### 4.1 _init_error state (lines 57-58)

من قراءة فعلية:
```
_init_error: str | None = None
_init_error_lock = threading.Lock()  # F-044 (correct.md #11)
```

### 4.2 set_init_error(message) (lines 223-232)

من قراءة فعلية:
```
def set_init_error(message: str | None) -> None:
    """R6-13: lets the launcher report DB init failures via /health.

    F-044 (correct.md #11): guarded by ``_init_error_lock`` so the
    ``is not None`` → ``<use the value>`` sequence in other callers
    reads a single consistent snapshot.
    """
    global _init_error
    with _init_error_lock:
        _init_error = message
```

### 4.3 _get_init_error() (lines 235-238)

من قراءة فعلية:
```
def _get_init_error() -> str | None:
    """F-044: snapshot accessor for ``_init_error``."""
    with _init_error_lock:
        return _init_error
```

### 4.4 /health endpoint (lines 1574-1592)

من قراءة فعلية:
```
@app.get("/health")
def health(authorization):
    """Connectivity probe + version negotiation (F-11) + init error (R6-13).

    F-010 fix: now requires bearer token authentication like all other
    endpoints. Prevents unauthenticated version/error info leakage.
    """
    _check_auth(authorization)
    init_err = _get_init_error()  # F-044 atomic snapshot
    payload = {
        "status": "ok" if init_err is None else "error",
        "version": APP_VERSION,
        "uptime_seconds": int(time.time() - _started_at),
    }
    if init_err is not None:
        payload["reason"] = init_err
    return payload
```

### 4.5 init_error propagated to /rpc (rpc_app.py:1626-1635)

من قراءة فعلية:
```
init_err = _get_init_error()
if init_err is not None:
    # R6-13: server is up but DB init failed.
    return JSONResponse(
        status_code=503,
        content={"error": rpc_types.encode_exception(
            RuntimeError(f"Server not ready: {init_err}")
        )},
    )
```

`/rpc` يَستَخدِم نَفس F-044 atomic read.

## 5. القواعد والضمانات

### 5.1 Auth-gated all 3 endpoints
**الضمان**: لا probe بدون bearer token.

**التَطبيق الحالي**: `_check_auth(authorization)` first في كل 3.

### 5.2 Best-effort enrichment
**الضمان**: payload + metrics لا تَكسِر على enrichment failure.

**التَطبيق الحالي**: try/except + try/pass (F-08 P4 Day 1 justified).

### 5.3 SRV-04 lock-pair atomic snapshot
**الضمان**: scraper لا يَرى inconsistent (seq, log_size).

**التَطبيق الحالي**: `_persist_lock + _changes_lock` معاً.

### 5.4 F-044 atomic init_error read
**الضمان**: status + reason consistent.

**التَطبيق الحالي**: `_init_error_lock` يَلُفّ read AND write.

### 5.5 Init error propagated to /rpc (R6-13)
**الضمان**: clients يَكتَشفوا server-not-ready.

**التَطبيق الحالي**: 503 على /rpc لو init_err set.

### 5.6 No secrets in payload
**الضمان**: payload + metrics body بدون tokens، DSNs، إلخ.

**التَطبيق الحالي**: schema لا يَحتَوي على business secrets.

### 5.7 OpenMetrics-compatible
**الضمان**: standard scrapers يَستَطيعون parse.

**التَطبيق الحالي**: `# HELP` + `# TYPE gauge` + value lines + trailing newline.

### 5.8 Disk fraction (0..1)
**الضمان**: scrapers يَستَطيعون alert على `< 0.2` بدون knowing absolute volume size.

**التَطبيق الحالي**: round(frac, 4).

## 6. الـ Edge cases المُعالَجة

من قراءة فعلية:

- **DB connection fails** → `db_error` field + skip diagnostic enrichment.
- **No backups exist** → `last_backup_at: None` + `last_backup_size_mb: 0` (line 1394).
- **RPC_LOG_PATH not exists** → skip `rpc_log_size_mb` (line 1404).
- **Disk usage fails** → skip + try/pass.
- **db_path is None** → skip disk metric (line 1539).
- **Disk total == 0** → fraction = 1.0 (line 1541).
- **scrape mid-clear init_error** → F-044 atomic read.
- **scrape unauthenticated** → 401 + rate-limit increment.
- **scrape during in-flight change_log write** → SRV-04 lock-pair makes atomic snapshot.
- **/diagnostic exception during enrichment** → field omitted، payload still returned.

## 7. التَعقيدات

من قراءة فعلية:

- **3 surfaces في ملف واحد** (Communication) — observability concern مُمَدَّد عبر transport.
- **9 manual lock acquisitions** في `_build_metrics_text` — abstraction-leaking لكن simple.
- **Disk usage يَكشِف database internals** (`_db._db_path`) — abstraction leak.
- **F-044 + SRV-04 = subtle correctness invariants** — يَجِب فهم before-and-after rationale لـ refactor.
- **best-effort try/pass** = silent failure — operator لا يَرى enrichment skip.
- **OpenMetrics format hand-rolled** — لا library.
- **`_global_import_active.is_set()`** في diagnostic payload — يَكشِف import slot state للـ external observers.
- **F-08 P4 Day 1 markers** يُوَضِّحون أن try/pass justified per policy، لكن الـ policy نَفسها cross-cutting.

## 8. كسور الحدود

من قراءة فعلية:

### 8.1 Lives in rpc_app.py (Communication file)
all 3 endpoints + helpers.

### 8.2 _build_diagnostic_payload imports utils.helpers + utils.logger
```
from utils.helpers import BACKUPS_DIR    (line 1381)
from utils.logger import RPC_LOG_PATH    (line 1403)
```
Communication file imports Logging + Configuration paths مُباشَرَة.

### 8.3 _build_metrics_text reads database internals
```
from modules import database as _db
_db._db_path                              (line 1539)
```
Communication → Database internal state.

### 8.4 9 internal locks read مُباشَرَة
metrics surface = abstraction-leaking — يَعرِف rpc_app's internal locks.

### 8.5 init_error set من launcher.py (R6-13)
Communication ↔ Lifecycle coupling.

### 8.6 Auth required on /health
يَكسِر naive monitoring tools that expect unauth probes.

## 9. الدَليل المُختَصَر

**File**: `server/rpc_app.py` slices (full file 3,639 سطر).

**Public surface**:
- `set_init_error(message: str | None)` — R6-13 setter.
- `_build_diagnostic_payload() -> dict` — R7-5.
- HTTP endpoints: `GET /diagnostic`, `GET /metrics`, `GET /health` (auth-required).

**Internal**:
- `_init_error: str | None`, `_init_error_lock: threading.Lock`.
- `_get_init_error() -> str | None` (F-044).
- `_build_metrics_text() -> str`.

**Markers**:
- R7-5 (diagnostic payload).
- error.md #31 (metrics endpoint introduction).
- F-010 (auth on /health).
- F-11 (version negotiation).
- F-044 / correct.md #11 (atomic init_error read).
- R6-13 (DB init error propagation).
- SRV-04 (metrics lock-pair fix، 2026-04-17).
- F-001 (current_change_seq drops outer lock — Communication-owned، follow-up to SRV-04).
- F-08 P4 Day 1 (best-effort enrichment justification policy).

**Tests**: لا direct test لـ /metrics endpoint surface في tests folder قَرَأتها [يحتاج تحقق — قد يَكون في tests غير-مَقروءَة].

**Consumers**:
- /diagnostic: `utils.diagnostic.fetch()` (in-process via `_build_diagnostic_payload` أو HTTP via api_client.get_diagnostic).
- /metrics: external scrapers (Prometheus، cron+curl) [يحتاج تحقق].
- /health: client mode boot probes (api_client.health) [قُرئ جزئياً — لم أَرَ api_client.health() function]، monitoring tools.

## 10. مَلاحظات للمستقبل

### 10.1 ما يَنتَقِل سلوكياً
- pull-based observability surface.
- atomic snapshots (SRV-04 lock-pair، F-044 init_error).
- auth-gated 3 endpoints.
- best-effort enrichment.
- OpenMetrics-compatible format.
- exposing in-memory state بدون hot-path counters جَديدة.
- disk free fraction (0..1) بَدَلاً من absolute.
- init_error propagation to /rpc.
- transport-agnostic payload (in-process + HTTP).

### 10.2 ما لا يَنتَقِل بشَكله الحالي

- 3 surfaces في Communication file.
- 9 manual lock acquisitions في metrics builder.
- direct database internals access (`_db._db_path`).
- hand-rolled OpenMetrics format.
- `tradem_*` gauge naming convention.
- best-effort try/pass (silent skip).
- F-08 P4 Day 1 policy mention في comments.

### 10.3 ما هو غير مَحسوم

- ownership نِهائية لـ /diagnostic، /metrics، /health (Logging أم Communication؟).
- شَكل metrics في future (نَفس exposition format أم gRPC OpenMetrics ServiceLatency؟ أم structured logs؟).
- هل push-based metrics مَطلوبَة (event-bus → metrics emitter)؟
- هل client mode يَحتاج /metrics خاصة؟
- هل counters (vs gauges) مَطلوبَة (request_total، error_total)؟
- شَكل auth (bearer token يَبقى أم mTLS؟).
- هل metrics endpoint يَنتَقِل خارج HTTP الـ business RPC (separate port)؟
- هل /healthz + /readyz separation مَطلوبَة؟

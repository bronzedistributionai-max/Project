# 06 — scripts/dr_drill.py — DR Backup Smoke Tests

## 1. الغرض

تَوصيف `scripts/dr_drill.py` — Patch 1 (#24) — Disaster Recovery drill يَتَحَقَّق من قابلية backups للاسترداد عبر 5 smoke tests على نُسخَة scratch من أحدث backup (أو محدد).

## 2. الفكرة الأساسية

من قراءة فعلية للـ docstring (lines 1-23):

- يُجري 5 smoke tests على آخر backup (أو `--backup` محدد).
- Exit 0 على full success، non-zero على any failure.
- مُصَمَّم لـ scheduling أسبوعياً عبر Windows Task Scheduler.
- على failure: يُطبَع report + يُكتَب إلى `--report` path + exit 1.
- **NEVER touches the real backup** — يَنسَخ إلى scratch dir + يَفتَح read-only.
- corrupt backup لا يُمكِن أن يُتلَف أَكثر بـ تَشغيل drill.

## 3. السلوكيات الفعلية (مع line numbers)

### 3.1 Module-level setup (lines 37-48)

من قراءة فعلية:
```
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from utils import helpers

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)-8s %(message)s',
)
logger = logging.getLogger('dr_drill')
```

**ملاحظة مُهِمَّة**: dr_drill يَستَخدِم `logging.basicConfig` خاصاً به، لا utils.logger. هذا متعمد للـ standalone scheduling (script يُمكِن تَشغيله بدون التَطبيق الكامل).

### 3.2 MIN_SCHEMA_VERSION constant (line 53)

```
MIN_SCHEMA_VERSION = 1
```

bump هذا عند schema floor جَديد.

### 3.3 Smoke tests (lines 57-105)

من قراءة فعلية، 5 functions:

**`_check_integrity(conn) -> tuple[bool, str]`** (lines 57-61):
```
PRAGMA integrity_check
ok if row[0] == 'ok'
```

**`_check_schema_version(conn)`** (lines 64-69):
```
PRAGMA user_version
ok if version >= MIN_SCHEMA_VERSION (1)
```

**`_check_cases_not_empty(conn)`** (lines 72-77):
```
SELECT COUNT(*) FROM cases
ok if count >= 1
```

**`_check_fts_available(conn)`** (lines 80-85):
```
SELECT * FROM cases_fts LIMIT 1
ok if no SQLite error
```

**`_check_join_with_statuses(conn)`** (lines 88-96):
```
SELECT c.id FROM cases c LEFT JOIN status_types s ON c.status_id = s.id LIMIT 1
ok if no SQLite error
```

**SMOKE_TESTS list (lines 99-105)**: 5 tuples `(name, fn)`.

### 3.4 _latest_backup() (lines 109-118)

من قراءة فعلية:
```
def _latest_backup() -> Path | None:
    if not helpers.BACKUPS_DIR.exists():
        return None
    candidates = sorted(
        helpers.BACKUPS_DIR.glob('*.db'),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None
```

أحدث `*.db` في `BACKUPS_DIR`.

### 3.5 run_drill(backup_path) (lines 121-219)

من قراءة فعلية، 5 خطوات:

**Step 1 — TemporaryDirectory + scratch copy**:
```
with tempfile.TemporaryDirectory(prefix='drdrill_') as tmp:
    scratch = Path(tmp) / backup_path.name
```

**Step 2 — Stream copy (Batch 08 / Snake.md 7.13، lines 138-144)**:
```
import shutil as _shutil
try:
    _shutil.copyfile(backup_path, scratch)
except OSError as exc:
    results.append({'name': 'copy_backup', 'ok': False, 'detail': ...})
    all_ok = False
```

**Pre-fix**: `read_bytes`/`write_bytes` — 2GB backup needed RAM twice. **Post-fix**: `shutil.copyfile` constant memory.

**Step 3 — Copy WAL/SHM siblings (Batch 08 / Snake.md 7.12، lines 158-171)**:
```
for suffix in ('-wal', '-shm'):
    sibling = backup_path.with_suffix(backup_path.suffix + suffix)
    if sibling.exists():
        try:
            _shutil.copyfile(sibling, scratch.with_suffix(scratch.suffix + suffix))
        except OSError as exc:
            results.append({'name': f'copy_backup{suffix}', 'ok': False, 'detail': ...})
            all_ok = False
```

**Why**: backup taken via naive file copy (لا `Connection.backup()`) = incomplete بدون WAL+SHM. `integrity_check` may report OK على pre-WAL snapshot، masking corruption.

**Step 4 — Connect + WAL checkpoint TRUNCATE (lines 173-191)**:
```
conn = sqlite3.connect(str(scratch))
conn.row_factory = sqlite3.Row
try:
    try:
        conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    except sqlite3.Error as ck_exc:
        results.append({'name': 'wal_checkpoint', 'ok': False, ...})
        all_ok = False
```

**Why TRUNCATE**: forces WAL replay قَبل integrity tests + shrinks WAL إلى صفر.

**Step 5 — Run smoke tests (lines 192-201)**:
```
for name, fn in SMOKE_TESTS:
    try:
        ok, detail = fn(conn)
    except Exception as exc:
        ok, detail = False, f'unhandled exception: {exc}'
    results.append({'name': name, 'ok': ok, 'detail': detail})
    if not ok:
        all_ok = False
```

**Step 6 — Return report dict (lines 211-219)**:
```
return {
    'backup': str(backup_path),
    'backup_size_bytes': backup_path.stat().st_size,
    'success': all_ok,
    'results': results,
    'started_at': started.isoformat(),
    'finished_at': finished.isoformat(),
    'duration_seconds': (finished - started).total_seconds(),
}
```

### 3.6 format_report(report) (lines 222-240)

من قراءة فعلية:
- ASCII-only output (`=`، `-`).
- 8-line header (Backup، Size، Started، Finished، Duration، Overall).
- per-test line: `[OK]` أو `[FAIL]` + name + detail.

### 3.7 main(argv) — CLI (lines 243-275)

من قراءة فعلية:

**Args**:
- `--backup PATH` — specific backup (default: newest).
- `--report PATH` — write detailed report to file.
- `--json` — emit JSON.

**Logic**:
```
backup_path = args.backup or _latest_backup()
if backup_path is None:
    logger.error('No backup found in %s', helpers.BACKUPS_DIR)
    return 2                      # exit code 2: no backup found
if not backup_path.exists():
    logger.error('Backup not found: %s', backup_path)
    return 2

report = run_drill(backup_path)

if args.json:
    out = json.dumps(report, indent=2)
else:
    out = format_report(report)
print(out)

if args.report:
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(out, encoding='utf-8')

return 0 if report['success'] else 1
```

**Exit codes**:
- `0` — success.
- `1` — at least one test failed.
- `2` — backup not found.

## 4. القواعد والضمانات

### 4.1 Read-only on real backup
**الضمان**: drill لا يُتلِف الـ backup الأَصلي.

**التَطبيق الحالي**: copy إلى scratch، open scratch فقط.

### 4.2 Constant memory copy
**الضمان**: backup سَعَتُه حَتى GBs لا تُفجِر RAM.

**التَطبيق الحالي**: `shutil.copyfile` (Batch 08 / Snake.md 7.13).

### 4.3 WAL/SHM sibling integrity
**الضمان**: naive file copy backup يَتَحَقَّق منه correctly.

**التَطبيق الحالي**: copy `-wal` + `-shm` siblings (Batch 08 / Snake.md 7.12).

### 4.4 WAL checkpoint TRUNCATE
**الضمان**: integrity check يَرى actual post-checkpoint state.

**التَطبيق الحالي**: `PRAGMA wal_checkpoint(TRUNCATE)` قَبل smoke tests.

### 4.5 Exit code semantics
**الضمان**: scheduler يُمَيِّز success/failure/no-backup.

**التَطبيق الحالي**: 0/1/2 distinct codes.

### 4.6 5 smoke tests pass for "ready"
**الضمان**: integrity + schema + cases + FTS + joins.

**التَطبيق الحالي**: SMOKE_TESTS list.

### 4.7 Report file optional
**الضمان**: scheduler يَستَطيع capture full output.

**التَطبيق الحالي**: `--report PATH` flag.

### 4.8 JSON mode for CI
**الضمان**: machine-parseable output.

**التَطبيق الحالي**: `--json`.

## 5. الـ Edge cases المُعالَجة

من قراءة فعلية:
- **No backups exist** → exit 2 (line 258).
- **Backup file not found** → exit 2 (line 261).
- **Backup copy fails (OSError)** → record + all_ok=False + skip remaining tests.
- **WAL checkpoint fails** → record + all_ok=False + continue tests.
- **Smoke test raises** → unhandled exception caught (lines 195-196).
- **WAL/SHM siblings absent** → skip (line 160 — `if sibling.exists()`).
- **WAL/SHM sibling copy fails** → record + all_ok=False (lines 165-171).

## 6. التَعقيدات

من قراءة فعلية:
- DR drill يَستَخدِم `logging.basicConfig` خاصاً به — يَتَجاوَز utils.logger كاملاً (intentional لـ standalone scheduling، لكنه يَكسِر "central logging" assumption).
- WAL/SHM siblings handling = subtle — يَعتَمِد على caller's backup mechanism (naive copy vs Connection.backup()).
- Multi-step error reporting في run_drill — كل step يَضيف entry حَتى لو خَطَأ.
- WAL checkpoint TRUNCATE داخل drill يُغَيِّر state للـ scratch copy فقط (لا الـ original).

## 7. كسور الحدود

من قراءة فعلية:

### 7.1 Standalone script — NOT consumed by main.py runtime
يُجرى منفصلاً (Windows Task Scheduler).

### 7.2 Imports `utils.helpers` (line 42)
نِقطة تماس مع Configuration & Identity (BACKUPS_DIR).

### 7.3 يَتَجاوَز utils.logger
`logging.basicConfig` خاص (lines 44-47). لا يَستَخدِم `utils.logger.setup_logging`.

### 7.4 Direct sqlite3 + tempfile + shutil access
filesystem + DB primitives. لا abstraction layer.

### 7.5 لا يُدمَج مع /metrics أو /health
نَتيجَة DR drill لا تَظهَر في metrics endpoint [يحتاج تحقق — لم أَرَ DR drill state في metrics].

## 8. الدَليل المُختَصَر

**File**: `scripts/dr_drill.py` (280 سطر، قُرئ كاملاً).

**Public surface**:
- `main(argv=None) -> int` — entry point.
- `run_drill(backup_path) -> dict`.
- `format_report(report) -> str`.

**Internal**:
- `_check_integrity(conn)`.
- `_check_schema_version(conn)`.
- `_check_cases_not_empty(conn)`.
- `_check_fts_available(conn)`.
- `_check_join_with_statuses(conn)`.
- `_latest_backup() -> Path | None`.
- `SMOKE_TESTS` list.

**Markers**:
- Patch 1 (#24) — header line 3.
- Batch 08 / Snake.md 7.12 (WAL/SHM siblings + checkpoint TRUNCATE).
- Batch 08 / Snake.md 7.13 (stream copy via shutil.copyfile).

**CLI args**: `--backup PATH`، `--report PATH`، `--json`.

**Exit codes**: 0 success، 1 test failure، 2 backup not found.

**Scheduled via**: `scripts/install_dr_drill_task.ps1` [يحتاج تحقق — لم أقرأ الـ ps1].

**Tests**: لا direct integration test [يحتاج تحقق — قد يَكون في tests/].

## 9. مَلاحظات للمستقبل

### 9.1 ما يَنتَقِل سلوكياً
- read-only على real backup (scratch copy).
- constant memory copy للـ large backups.
- WAL/SHM sibling integrity.
- WAL checkpoint TRUNCATE قَبل integrity check.
- distinct exit codes (success/failure/no-backup).
- 5 smoke tests baseline (integrity + schema + cases + FTS + joins).
- JSON + human + report-file modes.

### 9.2 ما لا يَنتَقِل بشَكله الحالي

- `logging.basicConfig` بَدَلاً من utils.logger (lو central logging desired).
- hardcoded MIN_SCHEMA_VERSION (= 1).
- 5 smoke tests = closed list (لو schema يَتَطَوَّر، tests يَجِب إضافة).
- exit code 2 = "backup not found" (specific to current main()).
- direct `helpers.BACKUPS_DIR` import.

### 9.3 ما هو غير مَحسوم

- هل DR drill يَنتَقِل إلى utils.logger أم يَبقى مع basicConfig (intentional standalone)؟
- هل DR drill state يَظهَر في /metrics (last_drill_at، last_drill_success)؟
- شَكل smoke tests في future (declarative list من config أم hardcoded)؟
- هل يَدعَم future cross-platform DR drill (currently Windows-scheduled)؟
- هل integration test يُضاف للـ DR drill نَفسه؟
- ownership نِهائية — Logging أم Lifecycle (DR concern)؟ [غير محسوم].

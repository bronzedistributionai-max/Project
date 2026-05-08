# 02 — utils/logger.py — Root Logger + Rotation

## 1. الغرض

تَوصيف utils/logger.py — central logging facility. root logger init + RotatingFileHandler + RPC channel + retry rotation + idempotency + fail-loud policy.

## 2. الفكرة الأساسية

`utils/logger.py` (441 سطر، قُرئ كاملاً) = central logging facility. يُسَجَّل root logger مَرَّة واحدة (idempotent + thread-safe)، يُثَبِّت 3 handlers (file، rpc، console)، يَفرِض fail-loud policy على startup failures، يَتَجاوَز Windows file-lock thrash عبر retry handler.

## 3. السلوكيات الفعلية (مع line numbers من الكود)

### 3.1 Module-level constants (lines 25-44)

من قراءة فعلية:
```
LOGS_DIR     = BASE_DIR / "logs"                    (line 25)
LOG_PATH     = LOGS_DIR / "app.log"                  (line 26)
RPC_LOG_PATH = LOGS_DIR / "rpc.log"                  (line 27، R2-6)

LOG_FORMAT     = '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s'  (line 34)
RPC_LOG_FORMAT — adds %(threadName)-15s          (lines 37-39، R6-14)
DATE_FORMAT    = '%Y-%m-%d %H:%M:%S'             (line 40)

MAX_LOG_SIZE      = 5 * 1024 * 1024               (line 41، 5 MB لـ app.log)
BACKUP_COUNT      = 3                              (line 42)
RPC_MAX_LOG_SIZE  = 50 * 1024 * 1024              (line 43، 50 MB)
RPC_BACKUP_COUNT  = 10                             (line 44، ~550 MB total window)
```

### 3.2 Module-level state (lines 46-62)

من قراءة فعلية:
- `_setup_lock = _threading.Lock()` (line 53) — Batch 08 / Snake.md 7.18.
- `_logger_initialized: bool = False` (line 62) — MAIN-12 own sentinel.

### 3.3 LoggingSetupError class (lines 103-137)

من قراءة فعلية:
- subclass of **RuntimeError** (line 103) — NOT OSError (lines 100-102).
- `kind` = `'logs_dir'` أو `'no_handlers'` (lines 105-115).
- `path` field — only for `kind='logs_dir'` (line 119).
- F-002/F-003 unification rationale documented في docstring (lines 65-102).
- Pre-fix scenarios documented (lines 71-83):
  - LOGS_DIR.mkdir UNWRAPPED → silent process death في frozen console=False.
  - File handler creation WRAPPED + stderr fallback → blind app في frozen console=False.

### 3.4 _RetryRotatingFileHandler (lines 140-247)

من قراءة فعلية:
- inherits from `RotatingFileHandler` (line 140).
- `_MAX_ROLLOVER_RETRIES = 5` (line 153).
- `_ROLLOVER_RETRY_DELAY = 0.1` seconds (line 154).
- `_ROLLOVER_COOLDOWN_SECONDS = 10.0` (line 168) — LOG-01 fix (reduced from 60s).
- `_EMERGENCY_ROLLOVER_MULTIPLIER = 3` (line 174) — LOG-01 emergency override.
- `_rollover_cooldown_until: float = 0.0` instance attribute (line 182).

**`shouldRollover(record)` السلوك (lines 184-214)**:
- لو `monotonic() < _rollover_cooldown_until`:
  - يَتَحَقَّق من file size (line 198-201).
  - لو size > maxBytes × 3 → reset cooldown + return 1 (lines 202-208).
  - وإلا → return 0 (suppress rollover).
- وإلا → `super().shouldRollover()` (line 214).

**`doRollover()` السلوك (lines 216-247)**:
- 5 retries مع `_ROLLOVER_RETRY_DELAY * (attempt + 1)` (line 228) — progressive backoff.
- success → `_rollover_cooldown_until = 0.0` (line 224).
- non-PermissionError → break early (lines 229-231).
- exhausted retries → arm cooldown + print to stderr (lines 237-246).

### 3.5 setup_logging(level=DEBUG) (lines 249-264)

من قراءة فعلية:
```
def setup_logging(level: int = logging.DEBUG) -> None:
    with _setup_lock:                  (line 263)
        _setup_logging_locked(level)
```

Single-line wrapper. Lock يُحاط بكامل init sequence (Batch 08 / Snake.md 7.18).

### 3.6 _setup_logging_locked(level) (lines 267-394)

من قراءة فعلية، تَسَلسُل:

**Step 1 — Idempotency check (lines 268-273)**:
```
global _logger_initialized
if _logger_initialized:
    return
```
MAIN-12 — own sentinel، لا `root_logger.handlers` check.

**Step 2 — LOGS_DIR.mkdir (lines 283-294)**:
```
try:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
except Exception as exc:
    print(... stderr breadcrumb ...)
    raise LoggingSetupError(kind='logs_dir', path=LOGS_DIR, original=exc)
```
F-008: mkdir moved من module-level (lines 29-31).
F-002/F-003: wrapping يُحَوِّل OSError إلى LoggingSetupError.

**Step 3 — root_logger.setLevel (line 296)**.

**Step 4 — Silence PIL (line 301)**:
```
logging.getLogger('PIL').setLevel(logging.WARNING)
```

**Step 5 — File Handler (lines 306-324)**:
```
try:
    file_handler = _RetryRotatingFileHandler(
        LOG_PATH,
        maxBytes=MAX_LOG_SIZE,
        backupCount=BACKUP_COUNT,
        encoding='utf-8',
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)
except Exception as e:
    if sys.stderr is not None:
        print(...)
```
Best-effort — print to stderr لكن لا raise.

**Step 6 — RPC Handler (lines 332-353)**:
```
rpc_level_name = os.environ.get('RPC_LOG_LEVEL', 'WARNING').upper()
rpc_level      = getattr(logging, rpc_level_name, logging.WARNING)
rpc_handler    = _RetryRotatingFileHandler(
    RPC_LOG_PATH, maxBytes=RPC_MAX_LOG_SIZE,
    backupCount=RPC_BACKUP_COUNT, encoding='utf-8',
)
rpc_handler.setLevel(rpc_level)
rpc_handler.setFormatter(Formatter(RPC_LOG_FORMAT))
rpc_logger = logging.getLogger('rpc')
rpc_logger.setLevel(rpc_level)
rpc_logger.addHandler(rpc_handler)
rpc_logger.propagate = False                   (line 349)
```

**Step 7 — Console Handler (lines 356-360)**:
```
if sys.stderr is not None:
    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
```
Console only لو stderr موجود (frozen console=False → no stderr).

**Step 8 — "At least one observable" check (lines 379-387)**:
```
if not root_logger.handlers:
    raise LoggingSetupError(
        kind='no_handlers',
        reason='All logging handlers failed to initialise (file '
               'handler raised AND stderr is unavailable). The app '
               'would run blind to diagnostics — refusing to start.',
    )
```
**ملاحظة مُهِمَّة**: check يَفحَص root_logger.handlers فقط — `rpc_logger` not counted (lines 376-378 docstring).

**Step 9 — Latch sentinel at the END (lines 391-394)**:
```
_logger_initialized = True
globals()['_logger_initialized'] = True
```
MAIN-12: latch at END لـ retry semantics.

### 3.7 get_logger(name) (lines 397-409)

من قراءة فعلية: shortcut for `logging.getLogger(name)`. Both patterns work.

### 3.8 get_log_size_info() (lines 412-441)

من قراءة فعلية، returns dict مع 6 keys:
- `current_bytes`, `max_bytes`, `backup_count`, `total_max_bytes`, `usage_percent`, `log_path`.
- `total_max_bytes = MAX_LOG_SIZE * (1 + BACKUP_COUNT)` (line 432).
- Used by Settings window (`_build_log_info`) للـ user-facing log usage display.

## 4. القواعد والضمانات

### 4.1 Idempotency
**الضمان**: setup_logging() مَرَّتَين = same end-state.

**التَطبيق الحالي**: `_logger_initialized` sentinel (MAIN-12) latched at END (line 391).

### 4.2 Thread safety
**الضمان**: concurrent setup_logging() calls — لا duplicate handlers.

**التَطبيق الحالي**: `_setup_lock` يُحاط بكامل `_setup_logging_locked` (line 263).

### 4.3 Fail-loud startup
**الضمان**: لا silent fail لـ logging — logs_dir OR no-handlers → LoggingSetupError.

**التَطبيق الحالي**: F-002 / F-003 unification (lines 65-102).

### 4.4 At-least-one-observable
**الضمان**: لا "blind app" — handler واحد على الأَقَل في root.

**التَطبيق الحالي**: lines 379-387.

### 4.5 RPC channel separation
**الضمان**: RPC traffic لا يُلَوِّث app.log.

**التَطبيق الحالي**: `propagate=False` (line 349).

### 4.6 Rotation resilience (Windows)
**الضمان**: AV/Notepad locks لا تَمنَع rotation indefinitely.

**التَطبيق الحالي**: 5 retries × progressive backoff + 10s cooldown + 3× emergency override (Batch 08 / Snake.md 7.17 + LOG-01).

### 4.7 Side-effect-free import
**الضمان**: `import utils.logger` لا يُنشِئ directory.

**التَطبيق الحالي**: F-008 fix — mkdir moved من module-level إلى setup_logging (comment lines 29-31).

### 4.8 Third-party noise silenced
**الضمان**: PIL DEBUG لا يَصِل app.log.

**التَطبيق الحالي**: line 301.

### 4.9 UTF-8 encoding
**الضمان**: dual-language safe.

**التَطبيق الحالي**: `encoding='utf-8'` في كل handler (lines 314، 341).

### 4.10 LoggingSetupError NOT OSError
**الضمان**: upstream `except OSError` لا يَلتَقِط fail-loud accidentally.

**التَطبيق الحالي**: subclass of RuntimeError (line 103). Test pin: `test_logging_setup_error_is_runtime_not_os_error` (test_logger_rpc_handler.py:213-223).

### 4.11 Cooldown emergency override
**الضمان**: prolonged file lock + log growth past 3× maxBytes → اِخْتِبار rollover إضافي.

**التَطبيق الحالي**: LOG-01 (lines 200-208).

### 4.12 Failed file handler + stderr available = degraded but observable
**الضمان**: AV lock مَع stderr → console handler fallback. setup_logging returns normally.

**التَطبيق الحالي**: pinned by `test_setup_logging_keeps_app_alive_when_stderr_is_available` (test_logger_rpc_handler.py:160-210).

## 5. الـ Edge cases المُعالَجة

من قراءة فعلية للكود + tests:

- **logs_dir read-only / quarantined / disk full** → LoggingSetupError(kind='logs_dir').
  - Pinned by `test_setup_logging_raises_on_logs_dir_creation_failure`.
- **frozen console=False + locked app.log** → LoggingSetupError(kind='no_handlers').
  - Pinned by `test_setup_logging_raises_when_no_handler_can_be_attached`.
- **failed file handler + stderr available** → degraded but observable (console-only).
  - Pinned by `test_setup_logging_keeps_app_alive_when_stderr_is_available`.
- **third-party basicConfig() before us** → MAIN-12 sentinel survives، not handler-list check.
- **concurrent setup_logging() calls** → setup_lock serializes.
- **AV scan locks app.log** → 5 retries + 10s cooldown.
- **prolonged lock + log size growing** → emergency 3× override.
- **mid-init exception** → sentinel stays False — retry possible.
- **PIL noise** → silenced.
- **invalid RPC_LOG_LEVEL value** → falls back to WARNING (`getattr(logging, name, WARNING)`، line 335).

## 6. التَعقيدات

من قراءة فعلية:
- 441 سطر لـ "central logging" = موسع.
- Manual `globals()['_logger_initialized'] = True` على top of `_logger_initialized = True` (lines 391-394) — تَكرار يُعَوِّض scope ambiguity.
- _RetryRotatingFileHandler subclass + cooldown state per-instance.
- LOG-01 emergency multiplier logic (lines 198-212).
- F-008 fix imports `from utils.helpers import BASE_DIR` (line 22) — circular dependency risk [يحتاج تحقق — لم أتَحَقَّق من utils.helpers].
- Best-effort stderr fallback في 3 paths (file handler، rpc handler، rollover failure).
- "rpc logger has propagate=False" منفصل عن check للـ "at least one observable" (lines 376-378).
- `globals()['_logger_initialized'] = True` بَعد `_logger_initialized = True` يُعَوِّض حالة nested function scope [يحتاج تحقق — لو `_setup_logging_locked` يَعتَمِد على globals دائماً، الـ statement العادي يَكفي].

## 7. كسور الحدود

من قراءة فعلية:

### 7.1 يَستَخدِم BASE_DIR من utils.helpers (line 22)
نِقطة تماس مع Configuration & Identity. paths source ليس Logging concern.

### 7.2 يَقرأ `RPC_LOG_LEVEL` env var (line 334)
side-channel لـ Configuration & Identity. لا يَمُرّ عبر app_config.

### 7.3 يُستَهلَك من main.py مُباشَرَة (main.py:2366)
Lifecycle file يَستورد + يَستَدعي `app_logger.setup_logging()`.

### 7.4 يُستَهلَك من ui/settings_window.py مُباشَرَة (settings_window.py:370، 844)
UI يَستورد `LOG_PATH`، `get_log_size_info` مُباشَرَة. لا abstraction.

### 7.5 يُستَهلَك من server/rpc_app.py مُباشَرَة (rpc_app.py:1403)
rpc_app يَستورد `RPC_LOG_PATH` لإثراء diagnostic payload.

### 7.6 يَكتُب stderr مُباشَرَة (lines 238-246، 286-291، 322-324، 350-353)
عَدَم استِخدام logger لتَوصيف failure للـ logger نَفسه (recursion-avoid).

### 7.7 dr_drill يَتَجاوَز utils.logger كاملاً
`scripts/dr_drill.py:44-48` يَستَخدِم `logging.basicConfig` خاصاً به. utils.logger ليس consumed هناك.

## 8. الدَليل المُختَصَر

**File**: `utils/logger.py` (441 سطر).

**Public surface**:
- `setup_logging(level=DEBUG)` — entry point، يُستَدعى من main.py:2366.
- `get_logger(name)` — shortcut.
- `get_log_size_info()` — Settings window consumer.
- `LoggingSetupError` — fatal exception.
- Path constants: `LOG_PATH`, `RPC_LOG_PATH`, `LOGS_DIR`.
- Format constants: `LOG_FORMAT`, `RPC_LOG_FORMAT`, `DATE_FORMAT`.
- Size constants: `MAX_LOG_SIZE`, `BACKUP_COUNT`, `RPC_MAX_LOG_SIZE`, `RPC_BACKUP_COUNT`.

**Internal classes**: `_RetryRotatingFileHandler`.

**Internal globals**: `_setup_lock`, `_logger_initialized`.

**Markers**:
- F-002 / F-003 unification (lines 65-101).
- F-008 (mkdir moved، lines 29-31).
- MAIN-12 (own sentinel، lines 55-62، 272، 391-394).
- LOG-01 (rollover cooldown + emergency multiplier، lines 160-174، 184-247).
- Batch 08 / Snake.md 7.17 (retry rotation handler).
- Batch 08 / Snake.md 7.18 (setup lock).
- R2-6 (rpc.log channel، line 27).
- R6-14 (threadName format، lines 37-39).

**Tests**: `tests/test_logger_rpc_handler.py` (224 سطر، قُرئ كاملاً) — 8 tests pinning:
- `test_rpc_log_path_distinct`.
- `test_rpc_format_includes_thread_name`.
- `test_rpc_logger_does_not_propagate`.
- `test_rpc_max_size_larger_than_app_log`.
- `test_setup_logging_raises_on_logs_dir_creation_failure`.
- `test_setup_logging_raises_when_no_handler_can_be_attached`.
- `test_setup_logging_keeps_app_alive_when_stderr_is_available`.
- `test_logging_setup_error_is_runtime_not_os_error`.

## 9. مَلاحظات للمستقبل

### 9.1 ما يَجِب أن يَنتَقِل سلوكياً
- idempotency + thread safety (`setup_logging()` مَرَّتَين OK).
- fail-loud startup invariant.
- "at least one observable" invariant.
- RPC channel separation (propagate=False).
- rotation resilience (Windows).
- UTF-8 encoding.
- side-effect-free imports.
- third-party noise silence.
- LoggingSetupError NOT OSError (لا يَتَلَقَّى accidental catch).

### 9.2 ما لا يَنتَقِل بشَكله الحالي (مَرَشَّحات للحَسم في future/)

- Module-level globals (`_setup_lock`, `_logger_initialized`).
- `_RetryRotatingFileHandler` Windows-specific subclass.
- `globals()['_logger_initialized'] = True` (manual).
- env var override (`RPC_LOG_LEVEL`).
- best-effort stderr fallback (multiple try/except).
- direct path imports من UI/server (`from utils.logger import LOG_PATH`).
- dr_drill يَتَجاوَز utils.logger.

### 9.3 ما هو غير مَحسوم

- شَكل rotation (file-based أم rolling time-based؟).
- شَكل LOGS_DIR location (LOCALAPPDATA أم structured؟).
- شَكل rpc.log في future (ملف منفصل أم structured streams؟).
- شَكل observable invariant verification (runtime check أم startup فقط؟).
- cross-platform — `_RetryRotatingFileHandler` يَتَعامَل مع Windows file lock semantics. على non-Windows لا تَحتاج retry لكن الـ code يَعمَل [يحتاج تحقق — هل aspect معالِج صَريحاً؟].
- هل `globals()['_logger_initialized'] = True` ضَروري بَعد `_logger_initialized = True` العادي؟ [يحتاج تحقق].

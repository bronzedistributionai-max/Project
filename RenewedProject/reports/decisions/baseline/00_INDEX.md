# 📋 Baseline Decisions Index

> 25 قرار baseline موَزَّعة على 10 مجموعات (A-J).
> المصدر: المستخدم — رسالة 2026-05-07 (baseline تفصيلي).
> كل قرار مَدعوم بـ source citation من `layers/[N]/future/`.

---

## المجموعات + القرارات (25)

### المجموعة A — Core Language + Storage (5 قرارات)
| # | الملف | القرار | Pin |
|---|--------|---------|------|
| A1 | [A1_python.md](A1_python.md) | Python 3.13 | `>=3.13,<3.14` |
| A2 | [A2_postgresql.md](A2_postgresql.md) | PostgreSQL 16.x | server major 16 |
| A3 | [A3_psycopg.md](A3_psycopg.md) | psycopg 3.2.x – 3.3.x | `psycopg[binary]>=3.2,<3.4` |
| A4 | [A4_sqlalchemy.md](A4_sqlalchemy.md) | SQLAlchemy 2.0.36+ Core | `>=2.0.36,<2.1` |
| A5 | [A5_alembic.md](A5_alembic.md) | Alembic 1.14+ | `>=1.14,<2.0` |

### المجموعة B — Data Validation + Serialization (2 قرار)
| # | الملف | القرار | Pin |
|---|--------|---------|------|
| B6 | [B6_pydantic.md](B6_pydantic.md) | Pydantic v2 (≥2.9) | `>=2.9,<3.0` |
| B7 | [B7_pydantic_settings.md](B7_pydantic_settings.md) | pydantic-settings 2.5+ | `>=2.5,<3.0` |

### المجموعة C — HTTP + Transport (4 قرارات)
| # | الملف | القرار | Pin |
|---|--------|---------|------|
| C8 | [C8_fastapi.md](C8_fastapi.md) | FastAPI 0.110+ | `>=0.110,<1.0` |
| C9 | [C9_uvicorn.md](C9_uvicorn.md) | uvicorn[standard] 0.30+ | `>=0.30,<1.0` |
| C10 | [C10_sse.md](C10_sse.md) | Starlette StreamingResponse (no extra dep) | bundled with FastAPI |
| C11 | [C11_httpx.md](C11_httpx.md) | httpx 0.27+ | `>=0.27,<1.0` |

### المجموعة D — Scheduling (1 قرار)
| # | الملف | القرار | Pin |
|---|--------|---------|------|
| D12 | [D12_apscheduler.md](D12_apscheduler.md) | APScheduler 3.10+ | `>=3.10,<4.0` |

### المجموعة E — UI (1 قرار)
| # | الملف | القرار | Pin |
|---|--------|---------|------|
| E13 | [E13_pyqt6.md](E13_pyqt6.md) | PyQt6 6.7+ | `>=6.7,<7.0` |

### المجموعة F — Security + Secrets (3 قرارات)
| # | الملف | القرار | Pin |
|---|--------|---------|------|
| F14 | [F14_pywin32.md](F14_pywin32.md) | pywin32 306+ (Windows-only) | `>=306,<400; sys_platform == 'win32'` |
| F15 | [F15_cryptography.md](F15_cryptography.md) | cryptography 42+ | `>=42,<50` |
| F16 | [F16_sentry.md](F16_sentry.md) | sentry-sdk 2.0+ | `>=2.0,<3.0` |

### المجموعة G — File / Data Processing (2 قرار)
| # | الملف | القرار | Pin |
|---|--------|---------|------|
| G17 | [G17_openpyxl.md](G17_openpyxl.md) | openpyxl 3.1.5+ | `>=3.1.5,<4.0` |
| G18 | [G18_pandas.md](G18_pandas.md) | pandas — Optional (لا في baseline) | (deferred) |

### المجموعة H — OS / Process Primitives (1 قرار)
| # | الملف | القرار | Pin |
|---|--------|---------|------|
| H19 | [H19_single_instance_lock.md](H19_single_instance_lock.md) | msvcrt (stdlib، Windows-only) | stdlib |

### المجموعة I — Tooling (Dev / CI) (5 قرارات)
| # | الملف | القرار | Pin |
|---|--------|---------|------|
| I20 | [I20_pytest.md](I20_pytest.md) | pytest 8.3+ | `>=8.3,<9.0` |
| I21 | [I21_hypothesis.md](I21_hypothesis.md) | Hypothesis 6.110+ (selective) | `>=6.110,<7.0` |
| I22 | [I22_ruff.md](I22_ruff.md) | ruff 0.6+ (lint + format) | `>=0.6,<1.0` |
| I23 | [I23_mypy.md](I23_mypy.md) | mypy 1.13+ (strict على core فقط) | `>=1.13,<2.0` |
| I24 | [I24_pre_commit.md](I24_pre_commit.md) | pre-commit 3.8+ (إِلزامي) | `>=3.8,<5.0` |

### المجموعة J — Connection Pooling (Optional) (1 قرار)
| # | الملف | القرار | Pin |
|---|--------|---------|------|
| J25 | [J25_psycopg_pool.md](J25_psycopg_pool.md) | psycopg_pool — Optional (لا في baseline) | (deferred) |

---

## Manifest §7.1 Closures المُغلَقَة (4)

هذه القرارات تُغلِق Manifest §7.1 open questions. تَفصيل في [../manifest_closures/00_INDEX.md](../manifest_closures/00_INDEX.md):

| Manifest open question | القرار | الملف |
|------------------------|---------|---------|
| HTTP REST + FastAPI vs gRPC | FastAPI | [C8](C8_fastapi.md) + [closure 01](../manifest_closures/01_fastapi_closure.md) |
| APScheduler vs alternatives | APScheduler 3.x | [D12](D12_apscheduler.md) + [closure 02](../manifest_closures/02_apscheduler_closure.md) |
| Sentry vs alternative | sentry-sdk 2.x | [F16](F16_sentry.md) + [closure 03](../manifest_closures/03_sentry_closure.md) |
| Single-instance lock approach | msvcrt (Windows-first) | [H19](H19_single_instance_lock.md) + [closure 04](../manifest_closures/04_msvcrt_closure.md) |

---

## ملخص الـ Pins الموحَّد

```toml
[project]
requires-python = ">=3.13,<3.14"

[project.dependencies]
sqlalchemy = ">=2.0.36,<2.1"
psycopg = {version = ">=3.2,<3.4", extras = ["binary"]}
alembic = ">=1.14,<2.0"
pydantic = ">=2.9,<3.0"
pydantic-settings = ">=2.5,<3.0"
fastapi = ">=0.110,<1.0"
uvicorn = {version = ">=0.30,<1.0", extras = ["standard"]}
httpx = ">=0.27,<1.0"
APScheduler = ">=3.10,<4.0"
PyQt6 = ">=6.7,<7.0"
pywin32 = {version = ">=306,<400", markers = "sys_platform == 'win32'"}
cryptography = ">=42,<50"
sentry-sdk = ">=2.0,<3.0"
openpyxl = ">=3.1.5,<4.0"

[project.optional-dependencies]
dev = [
    "pytest>=8.3,<9.0",
    "pytest-asyncio>=0.23,<1.0",
    "pytest-cov>=5,<7",
    "pytest-mock>=3.14,<4",
    "pytest-xdist>=3.6,<4",
    "pytest-timeout>=2.3,<3",
    "hypothesis>=6.110,<7.0",
    "ruff>=0.6,<1.0",
    "mypy>=1.13,<2.0",
    "pre-commit>=3.8,<5.0",
]
```

**Optional (deferred — تُضاف بـ new_finding عند الحاجة)**:
- `pandas>=2.2.3,<3.0` (إذا parser_service يحتاج DataFrame).
- `psycopg-pool>=3.2,<4.0` (إذا performance يَكشِف الحاجة).
- `sse-starlette>=2.1,<3.0` (إذا SSE features متقدمة).
- `filelock>=3.13,<4.0` (للـ cross-platform مستقبلاً).

---

> **آخر تحديث**: 2026-05-07.
> **الحالة**: 25 قرار baseline + 4 Manifest closures = **29 قرار مُعتَمَد**.

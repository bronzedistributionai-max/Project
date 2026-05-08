# 05 — Risk Register

> 12 risks موَثَّقَة. كل risk = file:line citation للـ Mitigation.

---

## R-01: Architecture Stack Drift (PostgreSQL/SQLAlchemy 2.0/psycopg 3)

| Field | Value |
|-------|-------|
| Probability | Medium |
| Impact | High |
| Phase | Phase 4 (Database) |
| Source | `02_database/future/00_database_future_architecture.md §6.2` (PostgreSQL recommended) + `decisions/baseline/A2-A5` |
| Mitigation | (a) Phase 0 يُنشِئ PostgreSQL 16 docker test harness. (b) Phase 4 step 1 = "PostgreSQL test harness" (per `02_database/future/01_*.md §16.1 step 1`). (c) `02_database/future/01_*.md §16.1 step 11` يَتَطَلَّب runbook + ops handoff. (d) baseline pins (A2-A5) lock versions. |

---

## R-02: PyQt6 Thread Marshalling Race Conditions

| Field | Value |
|-------|-------|
| Probability | Medium |
| Impact | High |
| Phase | Phase 8 (UI) |
| Source | `01_ui/future/00_ui_future_architecture.md §21` + F-01 main-thread invariant (per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §3.1` line 90) |
| Mitigation | (a) `MainThreadDispatcher` Protocol مُنَفَّذ في Phase 1 step 9 (per Cross-Cutting §25.2). (b) UI compose يُنَفِّذ `QtMainThreadDispatcher` في Phase 8 (per `01_ui/future/01_*.md §10.5`). (c) destroyed-widget guard preserved (per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §5.17`). (d) integration tests للـ thread safety. |

---

## R-03: Atomic Import (CR-01) Regression

| Field | Value |
|-------|-------|
| Probability | Medium |
| Impact | Critical |
| Phase | Phase 6 (Services — ImportApplicationService) |
| Source | `05_services_and_jobs/future/00_*.md §13` + `02_database/future/01_*.md §16.1 step 5` (Audit transaction contract) |
| Mitigation | (a) single transaction wrapping (per `02_database/future/01_*.md §8`). (b) audit row في نَفس transaction (per Manifest §5 + BUG-02/BUG-03 invariants). (c) preservation test: 1000 rows + 1 invalid → rollback all. (d) F-38 backup pre-import safety net (per Manifest §5). |

---

## R-04: Token at-Rest Encryption (F-004) Regression

| Field | Value |
|-------|-------|
| Probability | Low |
| Impact | Critical |
| Phase | Phase 2 (Configuration — secret_store) |
| Source | `06_configuration_and_identity/future/00_*.md §1.2` + Manifest §4.4 + Manifest §5 (token encryption invariant) |
| Mitigation | (a) `F-004 entropy lock invariant CRITICAL` — DO NOT loosen (per Manifest §4.4 line 169). (b) preservation test: 2 concurrent callers → bytes متطابقة. (c) per-install salt 32-byte (F-27 per Manifest §4.4). (d) static check: `_entropy_lock` يَلتَزِم بـ acquire/release ordering. (e) Plaintext PROHIBITED for required secrets (per `06_configuration_and_identity/future/01_*.md §3.6`). |

---

## R-05: Lock Chain Ordering Violation

| Field | Value |
|-------|-------|
| Probability | Medium (Low post-PostgreSQL — MVCC removes global write_lock) |
| Impact | High |
| Phase | Phase 4 + Phase 6 |
| Source | Manifest §5 (write/lock ordering invariant) + `02_database/future/00_*.md §6.2` |
| Mitigation | (a) PostgreSQL MVCC removes need for global write_lock (per `02_database/future/00_*.md §6.2` line 178). (b) operation-specific locks (row locks، advisory locks) preserved حَيث ضَروري. (c) preservation test: inverse lock acquisition → tracker fails. |

---

## R-06: Audit Failure → Rollback (BUG-02/03) Regression

| Field | Value |
|-------|-------|
| Probability | Low |
| Impact | Critical (compliance) |
| Phase | Phase 4 (Database) |
| Source | `02_database/future/00_*.md §1.4` + `02_database/future/01_*.md §9` + Manifest §4.1 |
| Mitigation | (a) `02_database/future/01_*.md §16.1 step 5` = audit transaction contract. (b) preservation test: simulated audit failure → business rollback. (c) `with_audit` boundary = mandatory (per `02_database/future/00_*.md §8.2`). (d) `case_id_snapshot` denormalised (per Manifest §5 audit-survives-hard-delete). |

---

## R-07: Tombstone Leakage (Soft Delete Invariant)

| Field | Value |
|-------|-------|
| Probability | Medium |
| Impact | High (UX + compliance) |
| Phase | Phase 4 + Phase 5 |
| Source | `02_database/future/00_*.md §1.1-1.4` + Manifest §5 (tombstone-aware invariant) |
| Mitigation | (a) `02_database/future/01_*.md §10` يَفرض `deleted_at IS NULL` injection. (b) preservation test: get_filtered + search لا يُرجِع tombstones. (c) partial index `WHERE deleted_at IS NULL` (per `02_database/future/00_*.md §7`). (d) FTS partial index conditional on `deleted_at IS NULL`. |

---

## R-08: Persist-First change_log Regression

| Field | Value |
|-------|-------|
| Probability | Low |
| Impact | High |
| Phase | Phase 4 + Phase 7 |
| Source | `04_communication/future/00_*.md §15.4` + Manifest §4.13 + Manifest §5 (persist-first invariant) |
| Mitigation | (a) `_persisted_seq` invariant maintained (per Manifest §5). (b) F-022 ordering: allocate seq → persist → append → notify. (c) preservation test: failure between allocate و persist → consistent state. (d) ChangeLogReader/Writer split (Database owns writes per Communication §15.4). |

---

## R-09: Migration Data Fidelity — N/A (Q-01 Closed)

| Field | Value |
|-------|-------|
| Probability | **N/A** |
| Impact | **N/A** |
| Phase | ~~Phase 10 (Cutover)~~ |
| Status | **🟢 RESOLVED 2026-05-07** — Q-01 closed: لا توجد legacy data (per `decisions/user_overrides/01_q01_no_legacy_data.md`) |
| Mitigation | N/A — لا data migration. Schema baseline (Alembic upgrade head) دائماً مطلوب لكن هذا = creation، ليس migration. |

---

## R-10: Test Coverage Drift

| Field | Value |
|-------|-------|
| Probability | Medium |
| Impact | High |
| Phase | كل phase |
| Source | `06_acceptance_gates.md §1.6 + §4` |
| Mitigation | (a) كل phase يَنتَهي بـ preservation tests + acceptance criterion tests (per `06_acceptance_gates.md §1.6`). (b) CI fails build لو coverage drift (per `decisions/baseline/I20_pytest.md` plugins `pytest-cov`). (c) targeted Hypothesis للأَجزاء الحَسَّاسَة (per `decisions/baseline/I21_hypothesis.md`). (d) core packages target ≥ 90% line coverage (per `06_acceptance_gates.md §4.2`). |

---

## R-11: User-Facing Regression (Visual + Behavior)

| Field | Value |
|-------|-------|
| Probability | Medium |
| Impact | High |
| Phase | Phase 8 + Phase 10 |
| Source | `01_ui/future/00_*.md §22` + `01_ui/future/01_*.md §28` |
| Mitigation | (a) UI Architecture §1.1 + §2.4 visual preservation rule (per Manifest §4.7 + §4.16). (b) acceptance: visual regression zero (screenshots قَبل/بَعد). (c) 24-hour monitoring post-cutover. (d) per-screen migration acceptance (per `01_ui/future/01_*.md §28.2` per-step "Visual change?" column). |

---

## R-12: Dependency Upgrade Breakage

| Field | Value |
|-------|-------|
| Probability | Low |
| Impact | Medium |
| Phase | كل phase |
| Source | `decisions/baseline/A1-J25` (25 baseline pins) + `decisions/baseline/00_INDEX.md` |
| Mitigation | (a) version pins exact (per each baseline file). (b) لا minor version updates بدون preservation test pass. (c) lockfile recommended (`uv.lock` أَو `requirements.lock` — قَرار implementation_details). (d) pre-commit hook verifies `pyproject.toml` constraints (per `decisions/baseline/I24_pre_commit.md`). |

---

## ملخص: Risks per Phase

| Phase | Risks |
|-------|--------|
| 0 | R-01 (PostgreSQL test harness setup), R-12 (baseline pins) |
| 1 | R-12 |
| 2 | R-04 (token encryption), R-12 |
| 3 | R-12 |
| 4 | R-01 (PostgreSQL/SQLAlchemy stack), R-03 (atomic import contracts), R-05 (lock ordering), R-06 (audit failure), R-07 (tombstone leakage), R-08 (persist-first), R-12 |
| 5 | R-10 (test coverage discipline) |
| 6 | R-03 (atomic import implementation), R-05 (lock ordering consumers), R-08 (persist-first consumers) + TW-03 (heartbeat) |
| 7 | R-08 (persist-first consumers) + TW-04 (outbox) |
| 8 | R-02 (PyQt6 threading), R-11 (user-facing regression) |
| 9 | R-10 (composition test coverage) |
| 10 | ~~R-09~~ (N/A per Q-01 closure), R-11 (post-cutover regression) |

---

## Risk Severity Legend

| Severity | Definition |
|----------|-----------|
| Critical | data loss، compliance breach، production outage |
| High | user-facing regression، data integrity at risk |
| Medium | partial functionality، recoverable degradation |
| Low | dev-experience، non-blocking |

---

> **التاريخ**: 2026-05-07.
> **الحالة**: 12 risks مُسَجَّلَة + Mitigation محدد لكل واحد + per-phase distribution.

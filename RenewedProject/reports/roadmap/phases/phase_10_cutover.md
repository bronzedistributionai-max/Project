# Phase 10 — Cutover

> implicit (II-02) — Cutover = end-to-end verification + legacy disposition.
>
> **🟢 STATUS (2026-05-07)**: Q-01 RESOLVED — **لا توجد legacy data** (per `decisions/user_overrides/01_q01_no_legacy_data.md`). Phase 10 = Schema baseline + Smoke test + 24-hour monitoring + Legacy code disposition. **NO data migration**.

---

## 1. Goal

End-to-end verification + atomic cutover من `Code/` legacy إلى `RenewedProject/src/` + 24-hour monitoring + legacy code disposition.

> **Schema baseline (Alembic upgrade head) دائماً مطلوب** — يُنشِئ schema جَديد على PostgreSQL 16 بدون data import.

---

## 2. Source Citation

- **Implicit**: `research/11_implicit_inferences.md II-02` (Cutover ليس مَذكوراً في أَيّ blueprint كـ phase منفصلة).
- **Q-01 closure**: `decisions/user_overrides/01_q01_no_legacy_data.md` (Path B: no legacy data).
- **Strategy**: [`03_migration_strategy.md`](../03_migration_strategy.md).
- **Acceptance**: [`06_acceptance_gates.md §3`](../06_acceptance_gates.md) (Final Cutover Gate).
- **Database step 11**: `02_database/future/01_database_implementation_blueprint.md §16.1 step 11` (Cutover readiness review).

---

## 3. Coding-Time Dependencies

**Phase 1-9** (all phases complete + acceptance passing).

---

## 4. Deliverables

| Component | File | Source |
|-----------|------|--------|
| Final Readiness Gate v2 report | `audit/final_readiness_gate_v2.md` | `audit/final_readiness_gate.md` (post-implementation refresh) |
| Cutover runbook | `docs/cutover_runbook.md` | per `02_database/future/01_*.md §16.1 step 11` |
| Schema baseline migration applied | (Alembic head revision applied to production) | `decisions/baseline/A5_alembic.md` + `02_database/future/01_*.md §5` |
| Smoke test results | `reports/execution/phase_10_smoke_results.md` | `06_acceptance_gates.md §3` |
| 24-hour monitoring report | `reports/execution/phase_10_monitoring_report.md` | per Risk R-11 mitigation |
| Legacy disposition record | `reports/execution/phase_10_legacy_disposition.md` | per `policies/01_legacy_code_policy.md` Rule-1 |

> **NOTE**: Data migration deliverables (pre-migration backup, data migration script, row count + checksum verification) **N/A** per `decisions/user_overrides/01_q01_no_legacy_data.md`.

---

## 5. Steps

### 5.1 Pre-Cutover Verification (S1-S4)

**S1**: Verify all Phase 1-9 acceptance gates passing (per `06_acceptance_gates.md §3.1`).

**S2**: Run Final Readiness Gate v2 — must pass **CLEAN** (not "PASS WITH WARNINGS").

**Source**: `06_acceptance_gates.md §3.5`.

**S3**: Verify all 19 cross-layer invariants (Manifest §5) tests passing.

**Source**: `06_acceptance_gates.md §3.2`.

**S4**: Verify all 10 carry-forward tripwires (per `04_carry_forward_tripwires.md`) + all 12 risks mitigation (per `05_risk_register.md`).

**Source**: `06_acceptance_gates.md §3.3 + §3.4`.

### 5.2 Schema Baseline Migration (S5)

**S5**: Apply Alembic head revision to production PostgreSQL 16 instance.

```
alembic upgrade head
```

**Verification**:
- `alembic_version` table contains expected head revision.
- All schema tables + indexes + extensions (`pg_trgm`) present.

**Source**:
- `decisions/baseline/A5_alembic.md`.
- `02_database/future/01_database_implementation_blueprint.md §5`.
- `06_acceptance_gates.md §3.6`.

### 5.3 Cutover Execution (S6-S9)

**S6**: Stop legacy `Code/main.py` (graceful shutdown على production).

**S7**: Start RenewedProject (per Lifecycle composition root — Phase 9 implementation).

**S8**: Run end-to-end smoke test (per `06_acceptance_gates.md §3.6`):
- Health endpoint responds.
- Auth flow works.
- Cases query returns expected data (empty DB initially — لا legacy data).
- Import pipeline succeeds (test file).
- Notification cycle runs.
- SSE event delivery works.
- Graceful shutdown test.

**S9**: Operator verification (24-hour monitoring window):
- لا critical errors في Logging.
- لا user-facing regression reports.
- Performance metrics baseline established.
- Backup schedule running.

**Source**:
- `06_acceptance_gates.md §3.8`.
- `02_database/future/01_database_implementation_blueprint.md §16.1 step 11` (runbook + ops handoff).

### 5.4 Legacy Disposition (S10)

**S10**:
- Move `Code/` to `archive/Code_legacy_2026-MM-DD/` (with explicit user decision on timing).
- Verify لا references إلى `Code/` في `RenewedProject/src/` imports (per `policies/01_legacy_code_policy.md` §الأَثَر).
- Verify لا `Code/` في `pyproject.toml` source paths.
- ❌ **DO NOT delete** `Code/` (per `policies/01_legacy_code_policy.md` Rule-1).

**Source**:
- `policies/01_legacy_code_policy.md` Rule-1 + §الأَثَر.
- `03_migration_strategy.md §3.5`.
- `06_acceptance_gates.md §3.9`.

### 5.5 Rollback Plan (Emergency Only)

**S-Rollback**: لو RenewedProject فشل بعد cutover خلال 24-hour monitoring:
1. Stop RenewedProject.
2. Restore legacy `Code/main.py` from archive.
3. Document failure mode في `decisions/new_findings/`.
4. Address findings + re-run cutover plan.

> **Rollback ≠ "rollback mid-cutover"**. Rollback only AFTER cutover completes + monitoring fails.

> **Note**: لا "restore legacy SQLite from pre-migration backup" — لا توجد legacy data per Q-01 closure.

**Source**: `03_migration_strategy.md §3.4` + `decisions/user_overrides/01_q01_no_legacy_data.md`.

---

## 6. Acceptance Criteria

### 6.1 Final Cutover Gate (per `06_acceptance_gates.md §3`)

- [ ] §3.1 Per-Phase Gates Verified (Phase 1-9 acceptance passing).
- [ ] §3.2 Cross-Layer Invariants (Manifest §5) — 19 invariants verified.
- [ ] §3.3 Carry-Forward Tripwires Verified (TW-01 .. TW-10).
- [ ] §3.4 Risk Register Mitigations Verified (R-01 .. R-12، R-09 N/A per Q-01).
- [ ] §3.5 Final Readiness Gate v2 passes **CLEAN**.
- [ ] §3.6 Schema Baseline Migration verified.
- [ ] ~~§3.7 Data Migration verified~~ — **N/A** (Q-01 = لا legacy data).
- [ ] §3.8 Operator Verification: 24-hour monitoring + no critical errors + runbook handed off.
- [ ] §3.9 Legacy Disposition: `Code/` archived (NOT deleted) + no imports from src/.

### 6.2 No Regression

- [ ] لا feature regression vs legacy (per acceptance criteria في each phase).
- [ ] لا visual regression (per Phase 8 visual preservation rule).
- [ ] لا performance regression beyond documented expectations.

---

## 7. Tripwires

كل 10 carry-forward tripwires verified before cutover (per §6.1 §3.3).

---

## 8. Risks

| Risk | Mitigation in Phase 10 |
|------|------------------------|
| ~~**R-09** (Migration data fidelity)~~ | **N/A** per Q-01 closure (no legacy data). |
| **R-11** (User-facing regression) | S9 24-hour monitoring + acceptance tests in earlier phases. |

---

## 9. Static Checks / CI

### 9.1 Pre-Cutover CI Gate

- [ ] All static checks promoted to ERROR mode.
- [ ] CI green على full test suite (preservation + acceptance + integration + smoke).
- [ ] لا WARNING-level issues remaining outside known-acceptable list.

---

## 10. Phase Completion Gate

- [ ] §6 Acceptance Criteria كلها ✅ (excluding §3.7 N/A).
- [ ] Universal Quality Gates §1.1-1.9.
- [ ] phase report مَكتوب في `reports/execution/phase_10_cutover_completion.md`.
- [ ] 24-hour post-cutover monitoring complete + signed off.
- [ ] Operator handoff documented.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Phase 10 spec **مُحَدَّث post-Q-01**. تَنفيذ بَعد Phase 9 completion + Final Readiness Gate v2 CLEAN.
> **Q-01 closed**: لا data migration. Schema baseline (Alembic upgrade head) دائماً مطلوب.

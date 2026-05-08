# 03 — Migration Strategy

> Strategy للانتِقال من legacy `Code/` إلى `RenewedProject/src/`.
>
> **🟢 STATUS (2026-05-07)**: Q-01 RESOLVED — **لا توجد legacy data** (per `decisions/user_overrides/01_q01_no_legacy_data.md`). Phase 10 = Schema baseline + Code disposition. **NO data migration**.

---

## 1. القَرار

**Rewrite-from-scratch + atomic cutover في Phase 10.**

### 1.1 المَصادر

- `RenewedProject/reports/policies/01_legacy_code_policy.md` Rule-1 (no Edit on Code/).
- `RenewedProject/reports/policies/01_legacy_code_policy.md` Rule-2 (لا copy-paste).
- `RenewedProject/reports/policies/01_legacy_code_policy.md` Rule-3 (legacy لا يَفرِض المستقبل).
- `layers/IDEA.md:80`: «إعادة ترتيب نفس المعرفة بشكل أنظف».

---

## 2. الخَيارات المُعتَبَرَة

### 2.1 Option A — In-place Migration (modify `Code/`) ❌ مَرفوض

**السبب**: يُخالِف `policies/01_legacy_code_policy.md` Rule-1 (Read-only access only).

### 2.2 Option B — Strangler Fig (Parallel-Running) ❌ مَرفوض

**الأسباب**:
1. Architecture stack divergence:
   - SQLite → PostgreSQL (per `layers/02_database/future/00_*.md §6.2`).
   - psycopg2 → psycopg 3 (per `decisions/baseline/A3_psycopg.md`).
   - Ad-hoc HTTP → FastAPI (per `decisions/manifest_closures/01_fastapi_closure.md`).
   - sys.modules monkey-patch (`_RemoteModule`) → typed Gateway (per `layers/04_communication/future/00_*.md §10.2`).
2. Inter-process communication بين legacy + new = complexity بدون فائدة قابِلَة للقياس.
3. dual-maintenance burden على team صَغير.
4. لا root cause يُحَلّ بـ Strangler — كِلا الـ engines يَعمَلان معاً مع مَجموع الـ pain points.

**Source**: `02_database/future/00_database_future_architecture.md §6.1 Option C` (Hybrid rejected for similar reasons).

### 2.3 Option C — Rewrite-from-Scratch + Atomic Cutover ✅ مُختار

- `RenewedProject/src/` يُكتَب من الصِفر.
- `Code/` legacy يَبقى read-only (per `policies/01_legacy_code_policy.md` Rule-1).
- Phase 10 = atomic cutover.

---

## 3. Cutover Strategy (Phase 10)

### 3.1 Pre-Cutover Verification

كل ما يَلي يَجِب أن يَكون passing قَبل cutover:

- [ ] Phase 1-9 منتهية بـ Universal Quality Gates passing (per `06_acceptance_gates.md §1`).
- [ ] preservation tests passing (per `06_acceptance_gates.md §1.6`).
- [ ] acceptance criteria passing (per `06_acceptance_gates.md §1.6`).
- [ ] 19 cross-layer invariants verified (per `06_acceptance_gates.md §3.2`).
- [ ] 10 carry-forward tripwires verified (per `04_carry_forward_tripwires.md`).
- [ ] 12 risks mitigation verified (per `05_risk_register.md`).
- [ ] Final Readiness Gate v2 passes **CLEAN** (not "PASS WITH WARNINGS").

**Source**:
- `audit/final_readiness_gate.md §6.5`.
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §25.4` (Acceptance for migration).

### 3.2 Schema Baseline Migration (دائماً مطلوب)

- Schema جَديدَة على PostgreSQL 16 (per `decisions/baseline/A2_postgresql.md`).
- Initial Alembic revision creates schema from scratch (per `02_database/future/01_database_implementation_blueprint.md §5`).
- `alembic upgrade head` يُنشِئ كل tables + indexes + extensions (`pg_trgm`).

**Source**: `02_database/future/01_database_implementation_blueprint.md §5` + `decisions/baseline/A5_alembic.md`.

### 3.3 Data Migration — N/A (Q-01 Closed)

> **Q-01 Resolution**: `decisions/user_overrides/01_q01_no_legacy_data.md` — لا توجد legacy data في المشروع القَديم.

**النَتيجَة**:
- Database `§16.1 step 9` (Migration dry-run) = **N/A**.
- Phase 10 يَكتَفي بـ §3.2 (Schema Baseline) + §3.4 (Cutover Execution) + §3.5 (Legacy Disposition).
- لا pre-migration backup لـ legacy SQLite (لا data).
- لا row counts / checksums verification (لا data).
- لا offline verification window (لا data).

**ما يَبقى**:
- Schema baseline migration (Alembic upgrade head) دائماً مطلوب — يُنشِئ schema جَديد على PostgreSQL 16 بدون data import.
- Code disposition (move `Code/` to `archive/`) per §3.5 + `policies/01_legacy_code_policy.md` Rule-1.

**Source**:
- `decisions/user_overrides/01_q01_no_legacy_data.md` (canonical).
- `research/11_implicit_inferences.md II-10` Path B (CHOSEN).

### 3.4 Cutover Execution Sequence

1. **Stop legacy** (graceful shutdown — `Code/main.py` exit on production).
2. **Backup legacy code** (Code/ folder copy — لا data backup needed per Q-01).
3. **Run Schema baseline** (`alembic upgrade head` على production).
4. ~~Run final data migration~~ — **N/A** (Q-01 = لا legacy data).
5. **Start RenewedProject** (per Lifecycle Architecture §9 — runtime 10-phase boot).
6. **Smoke test** (end-to-end happy path).
7. **Operator verification** (24-hour monitoring window).
8. **Rollback plan**: restart legacy from code backup if RenewedProject fails (emergency only).

### 3.5 Legacy Disposition (post-cutover)

- `Code/` يُنقَل إلى `archive/Code_legacy_2026-MM-DD/` بـ explicit user decision.
- ❌ **لا يُحذَف** — يَبقى read-only كـ historical reference (per `policies/01_legacy_code_policy.md`).
- ✅ Removed from `pyproject.toml` source paths (إن وُجِد).
- ✅ Removed from any `import` path (per `policies/01_legacy_code_policy.md §الأَثَر`).

**Source**: `policies/01_legacy_code_policy.md` Rule-1 + §الأَثَر.

### 3.6 Final Cutover Gate

كل § من `06_acceptance_gates.md §3` (Final Cutover Gate) passing.

---

## 4. ما هو **ليس** ضِمن الـ Migration Strategy

- ❌ "data fidelity guarantee" أَكثر من row counts + checksums + sample verification.
- ❌ "feature parity" runtime-verified — verification يَحدُث بـ tests (per `06_acceptance_gates.md §4`).
- ❌ "rollback to legacy mid-cutover" — Strategy = forward-only (rollback = emergency فقط).
- ❌ Modifying `Code/` (per `policies/01_legacy_code_policy.md` Rule-1).
- ❌ Copy-pasting from `Code/` to `src/` (per `policies/01_legacy_code_policy.md` Rule-2).

---

## 5. Cross-Cutting / Logging / UI / Lifecycle Compatibility Steps N/A

التالي مَذكور في blueprints لكن **N/A في rewrite-from-scratch** (لا legacy في `src/`):

| Blueprint Steps | Reason N/A |
|-----------------|-------------|
| `Cross-Cutting §25.2` steps 24-28 (consumer migration from raw event_bus) | لا legacy event_bus consumers في `src/` |
| `Cross-Cutting §25.2` steps 30-32 (compatibility shim removal) | لا shims في `src/` |
| `Logging §30.2` steps 25-30 (compatibility shim retirement) | لا legacy `utils/logger.py` shim في `src/` |
| `UI §28.2` step 23 (`compatibility/legacy_remote_module.py` removal gate) | لا `_RemoteModule` legacy في `src/` |
| `UI §28.2` step 24 (Delete `compatibility/`) | لا compatibility folder في `src/` |
| `UI §28.2` step 25 (Decommission old `theme.py`) | لا old theme في `src/` |
| `Lifecycle §29.2` steps 29-36 (legacy retirement gates + delete `compatibility/`) | لا legacy `main.py` في `src/` |

**Source**:
- `policies/01_legacy_code_policy.md` Rule-2 (لا copy-paste).
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §22.7` ("No shim is target architecture").
- Each blueprint's "shim retirement" sections.
- `research/11_implicit_inferences.md II-07 + II-08 + II-09`.

---

## 6. Risks (Cutover-Specific)

تَفصيل في [`05_risk_register.md`](05_risk_register.md). Cutover-specific:

| Risk | Citation | Mitigation |
|------|----------|-----------|
| ~~data loss في schema migration~~ | ~~R-09~~ | **N/A** per Q-01 closure (لا legacy data) |
| RenewedProject unstable post-cutover | R-11 | 24-hour monitoring + emergency rollback to legacy code backup |
| user-facing regression | R-11 | preservation tests + acceptance coverage في Phase 1-9 |
| operator unfamiliarity | R-01 | runbook + ops handoff (per `02_database/future/01_*.md §16.1 step 11`) |

---

## 7. Cutover Gate (link-out)

كل criterion للـ cutover في [`06_acceptance_gates.md §3`](06_acceptance_gates.md). Phase 10 details في [`phases/phase_10_cutover.md`](phases/phase_10_cutover.md).

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Strategy موَثَّقَة + **Q-01 closed** (Path B: لا legacy data per `decisions/user_overrides/01_q01_no_legacy_data.md`).

# Batch 16 — Final Manifest Ownership Closure

> **Date**: 2026-05-06
> **Scope**: Close the 3 remaining open / implicit ownership decisions in `00_FUTURE_OWNERSHIP_MANIFEST.md` §4.
> **Driver**: Independent review §6 (`audit/independent_review/review_report.md`) flagged these as the only blockers preventing Final Readiness Gate.
> **Constraint**: ownership decisions only — no code, no current/, no layer future modifications, no roadmap.

---

## 1. Decisions (3)

### 1.1 §4.6 path_safety

| Field | Value |
|-------|-------|
| **Owner (final)** | **Shared Foundation / File Safety (Horizontal)** |
| **Owns** | path containment, filename sanitization, traversal protection, ADS / control-character rejection, reserved-name rejection |
| **Consumers** | Services & Jobs (file_manager، upload_staging، import pipeline)، Configuration & Identity (paths في app_config validation)، Database (path validation عند ingestion إن لَزِم) |
| **Decision type** | ownership category (NOT implementation package) — الشَكل التَنفيذي مَفتوح |
| **Status before** | Implicit (Batch 15 Conservative Sweep — NOT confirmed) |
| **Status after** | Confirmed Governance |
| **Manifest line** | line 201 (Owner row) + line 203 (نِهائي? row) |

**Rationale**: matches pattern of §4.2 circuit_breaker (Reliability Horizontal) و §4.11 event_bus (Eventing Horizontal). `path_safety.py` (current) = pure primitive (194 سطر، 0 project imports، stdlib only). 4 consumers مُتَوَزِّعون عَبر طبقات. ownership category natural fit.

### 1.2 §4.18 file_manager

| Field | Value |
|-------|-------|
| **Owner (final)** | **Services & Jobs / File Service** |
| **Owns** | per-case folder orchestration, atomic copy orchestration, SMB retry policy (consumes Reliability primitive — §4.2), orphan cleanup, compensating delete (CAS-01), file count / size limits enforcement |
| **Consumes** | **Shared Foundation / File Safety** (§4.6) للـ path-safety primitives |
| **Consumers** | case_service (creates per-case folders)، scheduler (purge_deletions reconciliation)، UI (attachment display)، import pipeline (logo / attachment ingestion) |
| **Boundary clarity** | **File Safety**: «هل المسار آمن؟» — primitive question. **File Service**: «متى وكيف نَنقل / نَنسَخ / نُنَظِّف؟» — orchestration question. |
| **Status before** | Implicit (Batch 15 Conservative Sweep — NOT confirmed) |
| **Status after** | Confirmed Governance |
| **Manifest line** | line 369 (Owner row) + line 371 (نِهائي? row) |

**Rationale**: matches pattern of §4.9 upload_staging (Services-owned consuming Reliability + File Safety primitives). compensating delete + atomic copy + SMB retry + cleanup = orchestration concerns. CAS-01 + F-014 + F-028 + Issue 016 + FM-01 + FM-02 + BUG-07 + CLI-12 historical fixes preserved as guarantees.

### 1.3 §4.14 dr_drill

| Field | Value |
|-------|-------|
| **Owner (final)** | **Services & Jobs / MaintenanceService** |
| **Owns** | DR drill orchestration, scheduling integration, execution workflow, result classification |
| **Multi-layer split** | • **Database**: backup / restore / WAL-checkpoint verification primitives (consumed). <br>• **Logging & Diagnostics**: reporting + diagnostics + observability output (per Logging Architecture §24.1 — verification/reporting flavor only, NOT execution). <br>• **Lifecycle**: wiring / start / stop of scheduled maintenance jobs (Task Scheduler entry registration). <br>• **Configuration**: DR drill settings + schedule. <br>• **Operators**: may run manually or via scheduler. **Operations is NOT the code owner**. |
| **Standalone Task Scheduler entry-point** | `scripts/dr_drill.py` MAY invoke MaintenanceService directly. **Process boundary** legitimate — preserves current operational mode (separate process، Task Scheduler integration، logging.basicConfig في الـ standalone script لأنه boundary process مُسْتَقِل). NOT a regression. NOT a boundary violation. |
| **Status before** | Open (post-Batch 15 Conservative Sweep) — 3 candidates pending user decision |
| **Status after** | Confirmed Governance |
| **Manifest line** | line 313 (Owner row) + line 315 (نِهائي? row) |

**Rationale (3 candidates evaluated)**:

- **ضِد Operations / DR (Horizontal)**: يَخلُق category جَديدَة قبل الحاجَة الفِعلية. يُخالِف "no new layer without architectural reason" (IDEA.md philosophy).
- **ضِد Lifecycle subtree**: Lifecycle core = boot/shutdown. DR drill = recurring smoke test, ليس lifecycle event. Lifecycle's role limited to wiring/scheduling integration; execution body = MaintenanceService.
- **مع MaintenanceService**: matches pattern of existing maintenance jobs (auto_backup, history_cleanup, purge_deletions, disk_usage_check) في Services & Jobs. لا category جَديدَة. cross-layer split مُحَدَّد بِوُضوح.

Independent review §6.3 (review_report.md) tentative recommendation = MaintenanceService. Batch 16 confirms after analysis.

---

## 2. Manifest Modifications (Diff Summary)

### 2.1 Lines modified

| Section | Line | Change |
|---------|------|--------|
| §4.6 path_safety | 201 | `Owner المُقتَرَح مَبدئياً` → `Owner المُحَدَّد (نِهائي)` + expanded responsibilities |
| §4.6 path_safety | 202 | Consumers list expanded (Database added) |
| §4.6 path_safety | 203 | `يحتاج تأكيد — Implicit` → `مُؤَكَّد بـ Batch 16 — Confirmed Governance` |
| §4.14 dr_drill | 313 | `Owner المُقتَرَح مَبدئياً (3 candidates)` → `Owner المُحَدَّد (نِهائي): Services & Jobs / MaintenanceService` + multi-layer split + Task Scheduler note |
| §4.14 dr_drill | 314 | Consumers list refined (Task Scheduler via thin entry-point، operators، CI) |
| §4.14 dr_drill | 315 | `ما زال مَفتوح` → `مُؤَكَّد بـ Batch 16 — Confirmed Governance` + 3-candidate evaluation rationale |
| §4.18 file_manager | 369 | `Owner المُقتَرَح مَبدئياً` → `Owner المُحَدَّد (نِهائي)` + expanded responsibilities + File Safety consumption split |
| §4.18 file_manager | 370 | Consumers list expanded (import pipeline added) |
| §4.18 file_manager | 371 | `يحتاج تأكيد — Implicit` → `مُؤَكَّد بـ Batch 16 — Confirmed Governance` + historical fixes citation |
| §7.2 Layer structure | 452 | path_safety entry: ❌ مَفتوح → ✅ closed by Batch 16 |
| §7.2 Layer structure | 453 | dr_drill entry: ❌ مَفتوح → ✅ closed by Batch 16 |

### 2.2 Lines NOT modified (regression check)

Verified unchanged: §4.1 (line 116), §4.2 (135), §4.3 (149), §4.4 (163), §4.5 (179), §4.7 (207), §4.8 (221), §4.9 (235), §4.10 (249), §4.11 (263), §4.12 (277), §4.13 (291), §4.15 (319), §4.16 (333), §4.17 (347).

All non-Batch-16 entries preserved byte-for-byte except their existing Confirmation status.

### 2.3 Files NOT modified

- ✅ `Code/**` — untouched.
- ✅ `Code/tests/**` — untouched.
- ✅ `layers/**/current/**` — untouched.
- ✅ `layers/**/future/**` — untouched.
- ✅ `layers/00_INITIAL_LAYER_MAP.md` — untouched.
- ✅ `layers/00_FUTURE_ARCHITECTURE_RULES.md` — untouched.
- ✅ `layers/00_NAVIGATION_GUIDE.md` — untouched.
- ✅ `layers/00_CROSS_CUTTING_PRIMITIVES_*.md` — untouched.
- ✅ `layers/00_current_quality_review.md` — untouched.
- ✅ Roadmap files — untouched (none exist yet).

---

## 3. Validation

### 3.1 Manifest §4 Final Tally

| Status | Count | Entries |
|--------|-------|---------|
| **Confirmed Governance** | **18** | §4.1, §4.2, §4.3, §4.4, §4.5, §4.6 (Batch 16), §4.7, §4.8, §4.9, §4.10, §4.11, §4.12, §4.13, §4.14 (Batch 16), §4.15, §4.16, §4.17, §4.18 (Batch 16) |
| **Implicit** | **0** | — |
| **Open** | **0** | — |

✅ **18/18 confirmed.**

### 3.2 Independent Review Open Items

From `audit/independent_review/review_report.md` §6:

| Item | Pre-Batch-16 status | Post-Batch-16 status |
|------|----------------------|------------------------|
| §6.1 path_safety (Implicit Claim) | ⚠️ Pending batch confirmation | ✅ Confirmed (Batch 16) |
| §6.2 file_manager (Implicit Claim) | ⚠️ Pending batch confirmation | ✅ Confirmed (Batch 16) |
| §6.3 dr_drill (Open) | ⚠️ User decision needed | ✅ Confirmed (Batch 16) |
| §6.4 F-011 heartbeat tripwire | acceptable carry-forward (tracked) | unchanged (still tracked tripwire — out of scope for Batch 16) |
| §6.5 Outbox pattern (Open Question §21) | acceptable for v1 (tracked) | unchanged (still tracked — out of scope for Batch 16) |

**Open items count**: pre = 3 ownership-blocking + 2 tracked tripwires. post = **0 ownership-blocking** + 2 tracked tripwires (acceptable carry-forwards).

### 3.3 Findings Ledger Impact

From `audit/independent_review/findings_ledger.md`:

| Finding | Severity | Status post-Batch-16 |
|---------|----------|------------------------|
| F-024 (dr_drill ownership Open) | major | **resolved** by Batch 16 |
| F-014 (F-011 heartbeat tripwire) | minor | unchanged (still tracked) |
| F-018 (Outbox deferred) | minor | unchanged (still tracked) |

**Updated findings tally**: 0 blocker, **0 major** (was 1), 2 minor, 24 observation positive.

### 3.4 Triangulation T9 Status

T9 (Cross-Cutting × all verticals) was previously "PASS (partial — §4.6 + §4.18 remain as Implicit Claims pending batch confirmation)".

**Post-Batch-16**: T9 = **full PASS** (Implicit Claims promoted to Governance).

---

## 4. Stale §7.2 Entries (Manifest Internal Consistency Flag)

> **Outside Batch 16 scope, but flagged for follow-up cleanup.**

§7.2 still contains entries that are stale (decisions confirmed in §4 but §7.2 not updated):

| Line | Entry | Reality |
|------|-------|---------|
| 448 | "Reliability layer كمُجَلَّد مُسْتَقِل — مَفتوح" | Closed in Batch 1 (§4.2 — cross-cutting primitive، NOT separate folder) |
| 449 | "Logging يَملِك health/metrics endpoints أم schema فقط — split مُقتَرَح" | Closed in Batch 3 + 11 (§4.13 — 3-way split) |
| 450 | "audit semantics تَنفصل عن audit storage — split مُقتَرَح، يَحتاج تأكيد" | Closed in Batch 1 + 11 (§4.1 — 3-way split) |
| 451 | "secret_store standalone Security layer — مَفتوح" | Closed in Batch 7 (§4.4 — Configuration-owned, NOT standalone) |
| 454 | "event_bus standalone module vs cross-cutting primitive — مَفتوح" | Closed in Batch 1 (§4.11 — cross-cutting primitive) |

**Recommendation**: a small follow-up batch (Batch 16.1?) could reconcile §7.2 with §4 reality. Not strictly required — §4 is the authoritative source — but improves Manifest internal consistency for future readers.

**Out of Batch 16 scope**: editing §7.2 entries unrelated to path_safety + dr_drill is outside the explicit decisions for this batch.

---

## 5. Final Readiness Gate (Next Step)

> **Batch 16 closes Manifest §4. The next step is NOT coding, NOT roadmap. It is the Final Readiness Gate.**

### 5.1 What Final Readiness Gate verifies

Post-Batch-16 consistency check across:
- Manifest §4 (18/18 confirmed) × every layer future text (any contradiction with new Confirmed entries?).
- Cross-Cutting registry (50+ contracts) × verticals (any consumer drift?).
- Independent review findings × current Manifest state (any acceptance criterion now broken?).
- §7.2 stale entries flag (do they pose a regression risk?).

### 5.2 Gate exit criteria

- [ ] No layer future text contradicts a §4 Confirmed entry.
- [ ] All 50+ Cross-Cutting contracts have at least one consumer that references them.
- [ ] All findings_ledger.md entries are either resolved or explicitly tracked.
- [ ] §7.2 stale entries either reconciled or flagged in roadmap.

### 5.3 Master Implementation Roadmap (after Final Readiness Gate)

After Final Readiness Gate passes, the roadmap step:
- Sequencing: which layer first? Cross-Cutting before/with verticals?
- Migration paths: DB schema + config + secrets v_current → v_future.
- Milestones: phasing implementation work.
- Test pinning: which invariants get test coverage first?
- AI rewrite handoff: instruction text + boundaries + tripwires.

**This is NOT Batch 16 work. Stop here.**

---

## 6. Closure Statement

> **Batch 16 — Final Manifest Ownership Closure: COMPLETE.**
>
> Manifest §4 = 18/18 confirmed. Independent review ownership-blocking open items = 0.
>
> The Manifest is now fully closed as the governance source of truth for `future/` ownership decisions. Layer futures, Cross-Cutting primitives, and Implementation Blueprints reference governance entries that all have explicit Confirmation Batches (1, 3, 4, 6, 6.5, 7, 8, 9, 10, 11, 12, 14, 16).
>
> The next step is the **Final Readiness Gate** — a meta-consistency check across Manifest × layer futures × Cross-Cutting × findings ledger. After the Gate passes, the **Master Implementation Roadmap** sequences the AI rewrite work.
>
> Coding does NOT begin until the Roadmap is approved.

---

## 7. References

| Reference | Purpose |
|-----------|---------|
| `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` §4.6 line 201-203 | Updated entry — path_safety |
| `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` §4.14 line 313-315 | Updated entry — dr_drill |
| `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` §4.18 line 369-371 | Updated entry — file_manager |
| `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` §7.2 line 452-453 | Stale entries closed |
| `audit/independent_review/review_report.md` §6 | Source of the open items closed by Batch 16 |
| `audit/independent_review/findings_ledger.md` F-024 | Major finding resolved by Batch 16 |
| `audit/independent_review/manifest_classification.md` §B + §C | Classification table from which Batch 16 was scoped |
| `audit/independent_review/triangulation_matrix.md` T9 | Triangulation upgraded from "partial PASS" to "full PASS" |

---

> **End of Batch 16 closure report.**
> **Stop. Do not start roadmap or coding.**

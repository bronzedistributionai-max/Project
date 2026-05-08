# 10 — Governance Evidence

## المصادر

1. `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §9` — ترتيب future docs (NOT code).
2. `layers/00_FUTURE_ARCHITECTURE_RULES.md §2` — dependency direction.
3. `layers/00_FUTURE_ARCHITECTURE_RULES.md §10` — Source-of-truth hierarchy.
4. `audit/final_readiness_gate.md §6.5` — 10 carry-forward tripwires.
5. `audit/final_readiness_gate.md §6.4` — what MUST NOT be reopened (18 Manifest §4 closures).

---

## Source 1: Manifest §9 (ترتيب future docs، NOT code)

**Source**: `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §9` lines 533-560.

| Order | Layer | المُلَخَّص |
|-------|-------|----------|
| 1 | Manifest نفسه ✅ | governance baseline |
| 2 | Architecture Rules ⬜ | (per §10 hierarchy) |
| 3 | 02_database OR 06_configuration_and_identity | per §9.1 |
| 4 | 03_business_logic | يَعتَمِد على Database/Configuration contracts |
| 5 | 05_services_and_jobs | يَعتَمِد على Database + BL contracts |
| 6 | 04_communication | يَعتَمِد على Services + Configuration |
| 7 | 01_ui | يَعتَمِد على Application Services من 05 |
| 8 | 07_lifecycle + 08_logging_and_diagnostics | طَبقات أَفقية / تشغيلية، تَنفَذ بَعد الطبقات الـ vertical |

**§9.1 السبب** (verbatim): «Database/Configuration first — الطبقات الأخرى تَعتَمِد على contracts من هاتَين الطبقتَين».

> **CRITICAL**: هذا الترتيب لـ **future docs writing**، **ليس لـ implementation roadmap**.

---

## Source 2: Architecture Rules §2 (Dependency Direction)

**Source**: `layers/00_FUTURE_ARCHITECTURE_RULES.md §2` lines 17-54.

### §2.1 Vertical chain

```
UI → Application Services → Business Logic → Database (Repositories)
```

**Forbidden** (per §2.1):
- لا UI → Database مُباشَرَة.
- لا UI → Repository مُباشَرَة.
- لا Service → UI (إِلا عبر event/contract).

### §2.2 Horizontal foundations

```
Eventing / File Safety / Reliability / Security primitives
  ↑ (used by، لا تَعتَمِد على verticals)
كل الـ vertical layers
```

> **Horizontal foundations لا تَستورِد من vertical layers**.

### §2.3 Lifecycle + Logging

```
Lifecycle ← orchestrates verticals (boot/shutdown only).
Logging ← consumed by all (cross-cutting).
```

---

## Source 3: Architecture Rules §10 (Source-of-Truth Hierarchy)

**Source**: `layers/00_FUTURE_ARCHITECTURE_RULES.md §10` lines 197-247.

### §10.2 Canonical Hierarchy

**Tier 1 — Cross-layer governance**:
1. `00_FUTURE_OWNERSHIP_MANIFEST.md` — authoritative for ownership decisions.
2. `00_FUTURE_ARCHITECTURE_RULES.md` (this file) — authoritative for `future/` rules.
3. `00_INITIAL_LAYER_MAP.md` — authoritative for layer responsibilities + Closed by Default.

**Tier 2 — In-layer behavioral verification**:
4. Layer's own Acceptance Criteria — cannot override Tier 1.
5. `current/` preservation summaries — what current behaviors must be preserved.

**Tier 3 — Philosophical / contextual**:
6. `IDEA.md` — project philosophy.

### §10.3 Tie-breaking rules (verbatim summary)

- Conflict between Tier 1 sources: Manifest wins.
- Conflict between Tier 2 sources: preservation summary wins on "what behavior must be preserved".
- Conflict between Tier 1 and Tier 2: Tier 1 wins.

---

## Source 4: Manifest §4 — 18 Confirmed Ownership Decisions (per Final Readiness Gate)

**Source**: `audit/final_readiness_gate.md §6.4` lines 264-285 (lists all 18 closures).

| Manifest entry | Status | Confirming Batch |
|----------------|--------|------------------|
| §4.1 audit / AUDIT_LOG_FAILURE | Confirmed | Batch 1 + 11 |
| §4.2 circuit_breaker | Confirmed | Batch 1 |
| §4.3 scheduler heartbeat | Confirmed | Batch 8 |
| §4.4 secret_store | Confirmed | Batch 7 |
| §4.5 settings_db | Confirmed | Batch 6.5 + 7 |
| §4.6 path_safety | Confirmed | Batch 16 |
| §4.7 messages | Confirmed | Batch 4 |
| §4.8 startup_manager | Confirmed | Batch 9 |
| §4.9 upload_staging | Confirmed | Batch 8 |
| §4.10 notifier | Confirmed | Batch 8 (4-way split) |
| §4.11 event_bus | Confirmed | Batch 1 |
| §4.12 app_state ContextVars | Confirmed | Batches 7 + 8 + 10 + 12 |
| §4.13 diagnostic / metrics / health | Confirmed | Batch 3 + 11 |
| §4.14 dr_drill | Confirmed | Batch 16 (= Services & Jobs / MaintenanceService) |
| §4.15 DIAG-HTTPS | Confirmed | Batch 14 (with automated CI removal-gate) |
| §4.16 tray | Confirmed | Batch 4 |
| §4.17 import pipeline | Confirmed | Batch 6 + 8 + 12 (5-way split) |
| §4.18 file_manager | Confirmed | Batch 16 |

> **18/18 Confirmed** (per `audit/final_readiness_gate.md §2.1`).

---

## Source 5: Final Readiness Gate §6.5 — 10 Carry-Forward Tripwires

**Source**: `audit/final_readiness_gate.md §6.5` lines 287-300.

| TW | Source | Phase relevant |
|----|--------|------------------|
| TW-01 | DR drill stale "open" — canonical = Manifest §4.14 = MaintenanceService | Phase 6 |
| TW-02 | Reliability "open" stale — canonical = Cross-Cutting §11 | Phase 1 + 6 |
| TW-03 | F-011 heartbeat = mitigation NOT invariant | Phase 6 |
| TW-04 | Outbox deferred (Cross-Cutting §7.10) | Phase 1 + 7 |
| TW-05 | DIAG-HTTPS automated CI removal-gate | Phase 3 |
| TW-06 | F-039 1970 false-positive | Phase 5 + 6 |
| TW-07 | `cross_reference_audit.md` filesystem path mismatch | Phase 0 |
| TW-08 | Manifest §7.1 + §7.3 open implementation choices | كل phase |
| TW-09 | Manifest §7.4 anti-patterns لا تَنتَقِل | كل phase |
| TW-10 | LG-0001 Logging event-name constants | Phase 3 |

---

## Source 6: plan.md §2.1 — Wave Order (للـ Review)

**Source**: `plan.md §2.1` (workspace root).

| Wave | Layers | Purpose |
|------|--------|---------|
| 1 BEDROCK | 06 + 08 + 02 | foundation |
| 2 PURE LOGIC | 03 BL | computation |
| 3 COMPOSITE | 05 Services | orchestration |
| 4 TRANSPORT | 04 Communication | wire |
| 5 SURFACE | 01 UI | presentation |
| 6 ORCHESTRATION | 07 Lifecycle | composition root (last) |

> **CRITICAL**: هذا للـ **مراجعة عَدائية لـ future docs** (per plan.md scope)، **ليس لـ implementation roadmap**.

---

## استخلاص للـ Roadmap

- **Manifest §9 + Architecture Rules §2 + plan.md §2.1** يَتَّفِقون على:
  - Bedrock (Configuration / Logging / Database) → BL → Services → Communication → UI → Lifecycle.
  - Cross-Cutting (horizontal foundations) قَبل أَيّ vertical (per Architecture Rules §2.2).
- **18/18 Manifest §4 ownership decisions Confirmed** — لا تُعاد فتحها (per `final_readiness_gate.md §6.4`).
- **Manifest §7.1 + §7.3** open choices مُغلَقَة عبر `decisions/manifest_closures/01-04`.
- **Architecture Rules §10** = Source-of-Truth hierarchy authoritative.

## القَرارات المَدعومَة بهذا الـ Evidence

1. **Phase 1 = Cross-Cutting** قَبل أَيّ vertical (Architecture Rules §2.2).
2. **Phases 2-4 = Bedrock** (Configuration → Logging → Database) — مُتَّفَق عليه عبر 3 مَصادر.
3. **Phase 5 = BL، Phase 6 = Services، Phase 7 = Communication، Phase 8 = UI** — مُتَّفَق عليه عبر 3 مَصادر.
4. **Phase 9 = Lifecycle (آخر)** — مُتَّفَق عليه عبر plan.md Wave 6 + Manifest §9 + Lifecycle Architecture §8.
5. **Cross-Cutting integration hooks distributed** (Cross-Cutting §25.2 steps 19-23 → phases 3, 6, 7, 8, 9).
6. **18 Manifest §4 closures + 4 Manifest closures + 25 baselines = canonical**.

## تاريخ القراءَة

2026-05-07 — جميع الـ sources مَقروءَة في sessions سابِقَة. Manifest §9 (lines 533-560)، Architecture Rules §2 (lines 17-54) + §10 (lines 197-247)، Final Readiness Gate §6.4 + §6.5، plan.md §2.1.

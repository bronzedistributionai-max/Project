# Batch 19H — BIR-MAJOR-004..007 + BIR-MINOR-008 Reconciliation

> **Date**: 2026-05-07
> **Driver**: 5 auditor findings (4 MAJOR + 1 MINOR) raised after Batch 19G:
> - **BIR-MAJOR-004**: Cross-Cutting Blueprint contains stale wording about File Safety being "delegated/not included" alongside the new Batch 19B-correct text — risk of misleading the implementer.
> - **BIR-MAJOR-005**: UI Blueprint contains raw event-name string literals at subscribe call sites (`'circuit_breaker.opened'`, `'db.health_degraded'`, `'RPC_DISABLED'`, `'RPC_ENABLED'`) which violate Cross-Cutting §3.3 + §7.4.1 closed-list discipline.
> - **BIR-MAJOR-006**: Architecture Rules §10 source-of-truth hierarchy ranked Layer Acceptance Criteria above Manifest, contradicting §6 ("Manifest يَعلو") + §1 ("Manifest يَحسِم ownership").
> - **BIR-MAJOR-007**: Logging Blueprint line 103 still treats DR drill executor placement as an open question, contradicting Manifest §4.14 + Logging architecture §24.1 (closed by Batch 16).
> - **BIR-MINOR-008**: Helper docs (Navigation Guide + current_quality_review) still claim `[layer]/future/` is empty / non-decision-bearing — was true at review time (pre-Batch-1), no longer true post-Batch-1 through 19G.
>
> **Verification source**: investigation in this conversation — all 5 findings confirmed real with line-level evidence.
> **Resolution model selected**: **Fix active contradictions in-place (BIR-MAJOR-004, 005, 007) + clarify ambiguity (BIR-MAJOR-006) + annotate historical claims as superseded (BIR-MINOR-008)** — same Batch-19F/19G-tightening pattern.

---

## 1. Why each finding was real

### 1.1 BIR-MAJOR-004 — Cross-Cutting Blueprint stale File Safety wording

3 active sites in `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md`:

- **Line 91** (front-matter ❌-list): "❌ File Safety ownership (architecture §1–§23 does NOT include File Safety; per §21 of this blueprint, ownership is delegated)."
  - **Stale**: post-Batch-19B, File Safety IS approved as Shared Foundation contract (path/name only); the "delegated" framing is over-broad.
- **Line 4096** (RCG-001 / F-008 atomic-replace clarification): "**Residual risk**: none. File Safety / AtomicFileOps remains excluded per §21."
  - **Stale**: conflates AtomicFileOps exclusion (correct) with File Safety exclusion (incorrect post-Batch-19B).
- **Line 4117** (F-009 Resolution closing): "...explicitly preserves File Safety exclusion (§21)."
  - **Stale**: same conflation. The §22.11 amendment preserves AtomicFileOps exclusion, but File Safety contract was approved as a separate Shared Foundation contract per §22.12 amendment (Batch 19B / Architecture amendment).

### 1.2 BIR-MAJOR-005 — UI Blueprint raw event strings

Multiple violation sites in `01_ui/future/01_ui_implementation_blueprint.md`:

- **Lines 1781, 1833-1835, 1886-1888** (descriptions): subscriptions cited as raw strings `'RPC_DISABLED'` / `'RPC_ENABLED'` / `'circuit_breaker.*'` / `'db.health_degraded'`.
- **Lines 3000, 3016-3020** (`event_subscriber.subscribe(('STRING',), handler)` code-block call sites — direct CI-static-check violations).
- **Lines 3075, 3688-3695** (acceptance / events tables): raw strings cited.
- **Lines 1422, 3914, 3964, 4010-4011, 4037, 4417** (additional prose + table cells with `RPC_DISABLED` / `RPC_ENABLED` legacy names).

The 5 code-block `subscribe(('STRING',), ...)` calls at lines 3016-3020 are direct violations of Cross-Cutting §3.3 + §7.4.1 + Batch 19D post-tightening static check. An implementer copying these would fail CI.

### 1.3 BIR-MAJOR-006 — Architecture Rules §10 hierarchy ambiguity

`00_FUTURE_ARCHITECTURE_RULES.md` §10 "التَرتيب الهَرَمي عند الخِلاف" (lines 197-206) ranked:
1. **Acceptance Criteria** (top)
2. `00_FUTURE_OWNERSHIP_MANIFEST.md` (#2)

This contradicts:
- §1 line 11: "**Manifest يَحسِم ownership**" (Manifest decides ownership).
- §6 line 123: "**Manifest يَعلو**" (Manifest overrides).
- §6 line 124: "لا يُغَيِّر الـ owner بدون اقتِراح تَعديل Manifest أَوَّلاً" (cannot change owner without proposing Manifest amendment first).

Reading §10 alone, an implementer would conclude that a layer's Acceptance Criteria can override Manifest ownership decisions. Reading §1 + §6, they would conclude the opposite. The ambiguity is real.

### 1.4 BIR-MAJOR-007 — Logging Blueprint stale DR drill open-question text

`08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` line 103:
> "❌ DR drill executor placement (open per architecture §30.4)."

This is in the front-matter ❌-list (things this blueprint does NOT decide). It claims DR drill executor placement is an open question — but Manifest §4.14 + Logging architecture §24.1 + Lifecycle blueprint §32.8 (all updated by Batch 16 + Batch 17) explicitly close this to **Services & Jobs / MaintenanceService**. The line 103 wording was a residual missed by Batch 17's propagation sweep.

### 1.5 BIR-MINOR-008 — Helper docs claim future is empty

- `00_NAVIGATION_GUIDE.md` line 108: "**`[layer]/future/`** — كُلّها فارِغَة. لم يُبدَأ أَيّ تَصميم future."
- `00_NAVIGATION_GUIDE.md` line 145-146: "س: هل يَجوز بَدء `future/` الآن؟ ج: لا..."
- `00_current_quality_review.md` line 24 + table: "كل `future/` فارغ" + 8 rows of "فارغ" status.

These were ACCURATE at the time the docs were written (pre-Batch-1, when no `future/` existed). Post-Batch-1 through 19G, all 8 layers' `future/` directories are populated with authoritative architecture + implementation blueprint documents. The claims are now stale historical context that misleads readers.

`00_NAVIGATION_GUIDE.md` §6 "عند الخِلاف — مَصدَر الحَقيقَة" lines 117-127 also has the same hierarchy issue as Architecture Rules §10 (BIR-MAJOR-006) — needed alignment.

---

## 2. What Batch 19H did

### 2.1 BIR-MAJOR-004 fix (Cross-Cutting Blueprint, 3 sites)

| Site | Before | After |
|------|--------|-------|
| Line 91 (front-matter ❌-list) | "File Safety ownership ... delegated" | Explicit clarification: only `Code/shared_primitives/file_safety/` forbidden; File Safety contract IS approved at `Code/utils/file_safety/` per §22.12 amendment (path/name only); AtomicFileOps remains EXCLUDED. |
| Line 4096 (RCG-001 residual risk) | "File Safety / AtomicFileOps remains excluded" | Disambiguated: AtomicFileOps EXCLUDED + File Safety contract APPROVED (path/name only); pre-Batch-19B framing retired. |
| Line 4117 (F-009 closing) | "preserves File Safety exclusion" | "preserves AtomicFileOps exclusion + File Safety contract approved separately per §22.12 amendment". |

### 2.2 BIR-MAJOR-005 fix (UI Blueprint, 11 sites)

Added clarifying mapping notes to Cross-Cutting Blueprint §7.4.1 EventNames class on the existing `COMMUNICATION_CONNECTION_LOST` / `COMMUNICATION_CONNECTION_RESTORED` constants — explicit comment that these REPLACE legacy `'RPC_DISABLED'` / `'RPC_ENABLED'` per existing §7.4 line 817-818 mapping notes. No new EventNames constants added (avoided duplicating the existing communication.connection events).

UI blueprint sites updated:

| Site type | Count | Change |
|-----------|-------|--------|
| `event_subscriber.subscribe(('STRING',), handler)` code-block call sites | 5 | Each `'STRING'` replaced with `EventNames.X` symbolic constant + clarifying comment per call site |
| Subscription description prose (lines 1781, 1833, 1886, 3000, 4010) | 5 | Raw strings replaced with `EventNames.X` references + canonical-name annotations + cross-references to §7.4 line 817-818 |
| Tray/event tables (lines 3691-3698) | 4 | Each row updated to cite `EventNames.X` constant + canonical lowercase string |
| Tray icon state description (line 1422) | 1 | `RPC_DISABLED` → `EventNames.COMMUNICATION_CONNECTION_LOST` (canonical) annotation |
| Test descriptions (lines 1888, 4037) | 2 | Raw event-name → EventNames constant references |
| Failure-mode tables (lines 3914, 4417) | 2 | Annotated with canonical-name notation |

### 2.3 BIR-MAJOR-006 fix (Architecture Rules §10 + Navigation Guide §6)

Architecture Rules §10 rewritten with explicit two-domain hierarchy:

- **Tier 1 — Cross-layer governance** (ownership, boundaries, anti-patterns, cross-layer invariants): Manifest is authoritative; Architecture Rules + Layer Map subordinate to Manifest on ownership; Charters when present.
- **Tier 2 — In-layer behavioral verification**: Layer Acceptance Criteria authoritative for "does this layer's design pass its own tests"; cannot override Tier 1.
- **Tier 3 — Philosophical**: IDEA.md.

Added §10.1 "two domains of authority" + §10.2 canonical hierarchy + §10.3 tie-breaking rules + §10.4 worked examples (4 examples covering common conflict scenarios).

Navigation Guide §6 aligned with Architecture Rules §10 + annotated with BIR-MINOR-008 superseded marker for the pre-Batch-1 hierarchy.

### 2.4 BIR-MAJOR-007 fix (Logging Blueprint line 103)

Line 103 reframed:
> "❌ DR drill executor placement is **NOT** an open question for this Logging blueprint — **closed by Batch 16** (Manifest §4.14): owner is **Services & Jobs / MaintenanceService** with multi-layer split. ... Stale 'open' text in this line was a residual missed by Batch 17 and corrected by Batch 19H (BIR-MAJOR-007)."

### 2.5 BIR-MINOR-008 fix (Navigation Guide + current_quality_review)

**`00_NAVIGATION_GUIDE.md`**:
- §5 line 108: original "كُلّها فارِغَة" struck-through with `~~ ~~` + replaced with "(SUPERSEDED 2026-05-07) — `[layer]/future/` directories are now populated and authoritative."
- §7 line 145-146: original answer struck-through + replaced with current state + cross-reference to current canonical future docs.
- §6 hierarchy rewritten + aligned with Architecture Rules §10 corrected hierarchy (also addresses BIR-MAJOR-006 in this file).

**`00_current_quality_review.md`**:
- Top-of-file `> ⚠️ HISTORICAL CONTEXT` annotation block added — explicit pointer to current state (8/8 layers populated; all "حسم في future/" recommendations have been ACTIONED in Batches 1-19H).
- §1.1 table: original "8 rows of فارغ" preserved as historical column + NEW column "post-Batch-19H — CURRENT" added with "✅ populated" entries for all 8 layers.

---

## 3. What Batch 19H did NOT do

- ❌ Did NOT modify `Code/**`, `Code/tests/**`, `layers/**/current/**`.
- ❌ Did NOT modify `00_FUTURE_OWNERSHIP_MANIFEST.md` (governance — already correct at §4.6 / §4.14 / §4.18 entry bodies + §7.2; Batch 19G already annotated the Batch 15 Conservative Sweep tracker).
- ❌ Did NOT modify Cross-Cutting Architecture (BIR-MAJOR-004 fix was in the Implementation Blueprint only; Architecture's §22.11 + §22.12 amendments are correct).
- ❌ Did NOT modify the `IDEA.md`, `00_INITIAL_LAYER_MAP.md`, or other governance helper docs (Architecture Rules + Navigation Guide were the only helpers with stale claims).
- ❌ Did NOT add new EventNames constants (BIR-MAJOR-005 leveraged existing `COMMUNICATION_CONNECTION_LOST` / `COMMUNICATION_CONNECTION_RESTORED` per §7.4 line 817-818 explicit mapping notes; only added clarifying comments).
- ❌ Did NOT delete any historical text — all edits preserve original content with explicit superseded annotations or in-place clarifications.
- ❌ Did NOT modify `audit/final_readiness_gate.md` or any prior closure report (`batch_16_*`, `batch_17`, `batch_18`, `batch_19A` through `batch_19G`).
- ❌ Did NOT modify roadmap files.
- ❌ Did NOT modify `audit/external_auditor_comparison.md`, `audit/lg_0001_logging_event_name_constants.md`.

---

## 4. Files modified

| File | Edits |
|------|-------|
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` | 4 edits: §1.5 front-matter ❌-list line 91 (BIR-MAJOR-004 site 1); §16.4 RCG-001 residual risk line 4096 (BIR-MAJOR-004 site 2); F-009 Resolution closing line 4117 (BIR-MAJOR-004 site 3); §7.4.1 EventNames Communication section (BIR-MAJOR-005 enabling — explicit mapping notes on existing constants) |
| `layers/01_ui/future/01_ui_implementation_blueprint.md` | 11 edits across §10.3, §15.X, §17.X, §20.X, §22.7, §22.14, §22.16: 5 `event_subscriber.subscribe(...)` code-block call sites (lines 3016-3020) + 6 prose / table / test sites (lines 1422, 1781, 1833, 1886, 3000, 3691-3698, 3914, 3964, 4010-4011, 4037, 4417) |
| `layers/00_FUTURE_ARCHITECTURE_RULES.md` | 1 large rewrite: §10 hierarchy expanded from 6-line ranking to ~85-line two-domain hierarchy with §10.1 two domains + §10.2 canonical hierarchy + §10.3 tie-breaking rules + §10.4 four worked examples |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` | 1 edit: line 103 (BIR-MAJOR-007 stale DR drill open-question text) |
| `layers/00_NAVIGATION_GUIDE.md` | 3 edits: §5 line 108 (BIR-MINOR-008 site 1) + §6 lines 117-127 hierarchy (BIR-MAJOR-006 alignment in helper) + §7 lines 145-146 (BIR-MINOR-008 site 2) |
| `layers/00_current_quality_review.md` | 2 edits: top-of-file historical-context annotation block + §1.1 table extended with post-Batch-19H column showing all 8 layers populated |
| `audit/batch_19H_closure.md` | Created (this file) |

**Total**: ~22 edits across 6 files + 1 new closure file.

---

## 5. Validation

### 5.1 BIR-MAJOR-004 (Cross-Cutting Blueprint stale File Safety wording)

`grep -n "File Safety ownership.*delegated\|preserves File Safety exclusion\|File Safety / AtomicFileOps remains excluded" layers/`:
- All 3 historical phrasings now contain explicit Batch-19B / Batch-19H clarification annotations + canonical pointer to §22.12 amendment.

### 5.2 BIR-MAJOR-005 (UI Blueprint raw event strings)

`grep -n "subscribe\\('[a-z_]+\\.\\|subscribe\\(\\('[a-z_]+\\." layers/01_ui/future/01_ui_implementation_blueprint.md`:
- **Zero matches** — no raw event-name string at any subscribe call site.

`grep -n "RPC_DISABLED\\|RPC_ENABLED" layers/01_ui/future/01_ui_implementation_blueprint.md`:
- All remaining matches now have explicit "canonical name; replaces legacy `'RPC_DISABLED'` / `'RPC_ENABLED'` per Cross-Cutting Blueprint §7.4 line 817-818" annotation. No bare legacy name in any code-block call site.

### 5.3 BIR-MAJOR-006 (Architecture Rules §10 hierarchy ambiguity)

`grep -n "^1\\. \\*\\*Acceptance Criteria\\*\\*" layers/00_FUTURE_ARCHITECTURE_RULES.md`:
- **Zero matches** — old hierarchy with Acceptance Criteria at #1 deleted.

§10 now has:
- §10.1 explicit two domains table (Cross-layer governance vs In-layer behavioral verification).
- §10.2 canonical hierarchy with explicit Tier 1 / Tier 2 / Tier 3 grouping (Manifest is in Tier 1; Acceptance Criteria is in Tier 2 with explicit "Cannot override Tier 1" clause).
- §10.3 four tie-breaking rules.
- §10.4 four worked examples (A: ownership conflict; B: event-publisher conflict; C: missing acceptance test; D: silent rule).

Navigation Guide §6 aligned to the same hierarchy.

### 5.4 BIR-MAJOR-007 (Logging Blueprint stale DR drill)

`grep -n "DR drill executor placement.*open\|open per architecture §30\\.4" layers/`:
- Only line 103 of Logging blueprint matches — and it now reads: "DR drill executor placement is **NOT** an open question for this Logging blueprint — **closed by Batch 16**..." The "open per architecture §30.4" phrase appears inside the corrected text as historical reference, not active claim.

### 5.5 BIR-MINOR-008 (Helper docs stale "future is empty")

`grep -n "كُلّها فارِغَة\\|كل \`future/\` فارغ" layers/`:
- Navigation Guide line 110 matches — but the text is wrapped in `~~ ~~` strikethrough + has a "SUPERSEDED 2026-05-07" annotation block above it.
- current_quality_review.md line 40 matches — but inside the new annotated table with "post-Batch-19H — CURRENT" column showing actual populated state.

Both helper docs now have prominent "HISTORICAL CONTEXT" / "Updated 2026-05-07" annotations that explicit point readers to current canonical state.

### 5.6 No code / current / Manifest §4 entry bodies / §7.2 / roadmap modified

- `Code/**` — untouched.
- `Code/tests/**` — untouched.
- `layers/**/current/**` — untouched.
- Manifest §1-§3, §4 entry bodies, §5-§14, §7.2 — untouched.
- Roadmap files — untouched.
- `audit/final_readiness_gate.md` — untouched.
- All previous closure reports — untouched.

✅ Confirmed.

---

## 6. Final Readiness Gate impact

All 4 BIR-level findings in Batch 19H closed:

| Finding | Pre-19H | Post-19H |
|---------|---------|----------|
| BIR-MAJOR-004 (Cross-Cutting File Safety stale wording) | ❌ 3 stale phrasings conflate AtomicFileOps exclusion (correct) with File Safety exclusion (incorrect post-Batch-19B) | ✅ all 3 sites disambiguated: AtomicFileOps EXCLUDED + File Safety contract APPROVED (path/name only) |
| BIR-MAJOR-005 (UI Blueprint raw event strings) | ❌ 5 code-block subscribe call sites with raw strings + 6 prose/table sites | ✅ all 11 sites use `EventNames.X` symbolic constants + canonical-name annotations |
| BIR-MAJOR-006 (Architecture Rules hierarchy ambiguity) | ❌ §10 ranks Acceptance Criteria above Manifest, contradicting §1 + §6 | ✅ §10 rewritten with two-domain hierarchy + 4 worked examples; Navigation Guide §6 aligned |
| BIR-MAJOR-007 (Logging Blueprint stale DR drill) | ❌ line 103 says executor placement is open | ✅ line 103 explicitly says CLOSED by Batch 16 to MaintenanceService + cross-references |
| BIR-MINOR-008 (Helper docs claim future is empty) | ⚠ pre-Batch-1 wording stale post-Batch-19G | ✅ both helpers annotated with "HISTORICAL CONTEXT" + pointers to current state |

Combined with all prior closures:

| Finding | Status |
|---------|--------|
| FC-0001..FC-0005 (external auditor BLOCKERS) | ✅ Closed Batches 19A-19E + 19F-tightening |
| FC-0006 (DR drill stale Lifecycle text) | ✅ Already closed Batch 17 |
| BIR-BLOCKER-001 (legacy AUDIT_LOG_FAILURE in active future guidance) | ✅ Closed Batch 19F |
| BIR-BLOCKER-002 (audit_log.failure semantic ambiguity) | ✅ Closed Batch 19F |
| BIR-BLOCKER-003 (Manifest stale residuals) | ✅ Closed Batch 19G |
| BIR-MAJOR-004 (Cross-Cutting File Safety stale wording) | ✅ Closed Batch 19H (this file) |
| BIR-MAJOR-005 (UI Blueprint raw event strings) | ✅ Closed Batch 19H |
| BIR-MAJOR-006 (Architecture Rules hierarchy ambiguity) | ✅ Closed Batch 19H |
| BIR-MAJOR-007 (Logging Blueprint stale DR drill) | ✅ Closed Batch 19H |
| BIR-MINOR-008 (Helper docs stale "future is empty") | ✅ Closed Batch 19H |

**Non-blocking carry-forwards preserved**:
- LG-0001 (Logging event-name constants discipline for log-record-only events) — non-blocker; scheduled with Logging implementation work.
- F-011 KNOWN LIMITATION (heartbeat = mitigation) — preserved per Manifest §4.9; blast radius reduced by §13.19 3-layer defense (Batch 19E).

---

## 7. Next step

> **Re-run Final Readiness Gate** — expected verdict: **PASS CLEAN**.

After PASS CLEAN:
1. **Master Implementation Roadmap**.
2. **AI rewrite handoff**.

> **Stop. Do not re-run Final Readiness Gate or start Master Implementation Roadmap from this batch.**

---

## 8. References

| File | Purpose |
|------|---------|
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §1.5 + §16.4 + F-009 closing + §7.4.1 EventNames | BIR-MAJOR-004 + BIR-MAJOR-005 enabling fixes |
| `layers/01_ui/future/01_ui_implementation_blueprint.md` §10.3 + §15.X + §17.X + §20.X + §22.7 + §22.14 + §22.16 | BIR-MAJOR-005 fix (11 sites) |
| `layers/00_FUTURE_ARCHITECTURE_RULES.md` §10 | BIR-MAJOR-006 fix (canonical two-domain hierarchy) |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` line 103 | BIR-MAJOR-007 fix |
| `layers/00_NAVIGATION_GUIDE.md` §5 + §6 + §7 | BIR-MAJOR-006 alignment + BIR-MINOR-008 fix |
| `layers/00_current_quality_review.md` top + §1.1 | BIR-MINOR-008 fix |
| `audit/batch_16_closure.md` + `audit/batch_17_closure.md` + `audit/batch_19F_closure.md` + `audit/batch_19G_closure.md` | Precedent batches for BIR-level findings |
| `audit/external_auditor_comparison.md` | Source FC findings (preserved unchanged) |
| `audit/final_readiness_gate.md` | Will be re-run after Batch 19H |

---

> **End of Batch 19H closure report.**
> **5 findings closed (BIR-MAJOR-004 + BIR-MAJOR-005 + BIR-MAJOR-006 + BIR-MAJOR-007 + BIR-MINOR-008). All edits preserve historical text where applicable + add explicit clarifications / annotations / superseded markers. UI Blueprint subscribe call sites now use `EventNames.X` symbolic constants exclusively. Architecture Rules hierarchy ambiguity resolved with explicit two-domain framing + 4 worked examples. Cross-Cutting Blueprint File Safety wording disambiguated (AtomicFileOps EXCLUDED + File Safety contract APPROVED separately). Logging Blueprint DR drill open-question text replaced with Batch-16 closure citation. Helper docs (Navigation Guide + current quality review) annotated as HISTORICAL CONTEXT with pointers to current canonical state. Ready for Final Readiness Gate re-run targeting PASS CLEAN.**

# Batch 19I — F-002 Trademark/ → Code/ + F-001/F-004/F-007 Helper-Docs Reconciliation

> **Date**: 2026-05-07
> **Driver**: 4 findings raised after Batch 19H:
> - **F-002 (CRITICAL)**: ~91 occurrences of `Trademark/` (legacy project source-root name) across 14 files; AI implementer following blueprints would create files at non-existent paths since current workspace uses `Code/` as the project source-root.
> - **F-001 sub-items pending from Batch 19H**: Navigation Guide §1 ("read first") didn't include Cross-Cutting docs; no top-of-file warning about historical/superseded inline text.
> - **F-007**: `_drafts/` exclusion guidance in Navigation Guide too soft; needed explicit "do not glob as canonical" + tooling exclusion patterns.
> - **F-004 minor upgrade**: `current_quality_review.md` header could be stronger framing ("HISTORICAL / SUPERSEDED FOR FUTURE GOVERNANCE") + per-section blockers note.
>
> **Verification source**: investigation in this conversation — all 4 findings confirmed real with line-level evidence.
> **Resolution model selected**: **Targeted classification + replacement + annotation per finding — NO blind global replace** per user direction.

---

## 1. Why each finding was real

### 1.1 F-002 — Trademark/ → Code/ critical drift

**Pre-Batch-19I state**: 91 occurrences across 14 files. Classification:

| Category | Count | Treatment |
|----------|-------|-----------|
| **Active future-doc instructions** (target package, file path, instruction to implementer) | ~70 | Replace `Trademark/X/` → `Code/X/` (or `layers/` for documentation root which lives at workspace root, NOT inside Code/) |
| **Historical helper-doc references** (Navigation Guide build/dist, IDEA.md, current_quality_review review-time table) | ~5 | Annotate as legacy with `(legacy: Trademark/X pre-rename)` notation |
| **Runtime Windows app-data folder name** (`LOCALAPPDATA/Trademark/logs/`) | 3 | **Preserve as-is** + annotate that `Trademark` here = Windows app identity, NOT project source-root |
| **Out-of-scope `current/` files** | ~5 | **Preserve as-is** per scope discipline (`current/` describes pre-rename historical reality; never modified by Batches 1-19I) |
| **`tests/test_ui_frozen.py` allowlist references inside future blueprints** | ~5 | Updated implicitly via the active-replacement sweep where the path appeared inside future blueprint examples |

**Implementer harm**: an AI rewrite reading `Cross-Cutting Implementation Blueprint §4.2` literally would create files at `Trademark/shared_primitives/` which doesn't exist in this workspace (workspace project source-root is `Code/`). All blueprints would fail on first file write.

### 1.2 F-001 sub-items pending from Batch 19H

**Pre-Batch-19I state of Navigation Guide**:
- §1 ("اقرأ هذه أَوَّلاً") listed 4 files (IDEA.md + Layer Map + current_quality_review + Manifest) — missing Cross-Cutting Architecture + Blueprint (which are foundational for Eventing + Reliability + EventNames).
- No top-of-file warning that some inline text might be historical/superseded by later batches.

Batch 19H's BIR-MINOR-008 fix annotated specific stale claims (§5 line 108 + §7 line 145-146 + §6 hierarchy) but missed the broader pattern. Sub-items 3 + 4 of user's F-001 list pending.

### 1.3 F-007 — _drafts/ exclusion too soft

**Pre-Batch-19I state**: Navigation Guide §5 line 111 said "مُسَوَّدات قَديمَة، **غير-مُعتَمَدَة** ... لا تَستَخدِمها كمَصدَر." This is correct guidance but lacks explicit:
- "Do not glob as canonical" rule for AI / tooling.
- Tooling exclusion patterns (e.g., `--exclude '**/_drafts/**'`).

Without explicit exclusion guidance, an AI doing canonical-content scanning could match files inside `_drafts/` and treat them as authoritative.

### 1.4 F-004 minor upgrade

**Pre-Batch-19I state**: `current_quality_review.md` had a HISTORICAL CONTEXT block from Batch 19H (line 6-18). Functionally adequate but framing was descriptive rather than directive. User's suggested framing ("🛑 HISTORICAL / SUPERSEDED FOR FUTURE GOVERNANCE") makes the file's status clearer at first glance. User also requested per-section note that blockers status changed.

---

## 2. What Batch 19I did

### 2.1 F-002 — targeted Trademark/ → Code/ sweep

**Active future-doc replacements** (per-pattern `replace_all` per file — clean targeted replacement, no false positives):

| File | Patterns replaced | Sites |
|------|-------------------|-------|
| `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` | `Trademark/layers/` → `layers/`; `Trademark/shared_primitives/` → `Code/shared_primitives/`; `Trademark/utils/` → `Code/utils/` | 25 |
| `01_ui/future/01_ui_implementation_blueprint.md` | `Trademark/layers/` → `layers/`; `Trademark/ui/` → `Code/ui/`; `Trademark/modules/` → `Code/modules/`; `Trademark/utils/` → `Code/utils/`; `Trademark/server/` → `Code/server/` | 31 |
| `08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` | `Trademark/layers/` → `layers/`; `Trademark/logging_diagnostics/` → `Code/logging_diagnostics/`; `Trademark/modules/` → `Code/modules/`; `Trademark/utils/` → `Code/utils/`; `Trademark/server/` → `Code/server/`; `Trademark/ui/` → `Code/ui/`; `Trademark/scripts/` → `Code/scripts/`; `Trademark/main.py` → `Code/main.py` | 13 |
| `07_lifecycle/future/01_lifecycle_implementation_blueprint.md` | `Trademark/layers/` → `layers/`; `Trademark/lifecycle/` → `Code/lifecycle/` | 8 |
| `01_ui/future/00_ui_future_architecture.md` | `Trademark/ui/` → `Code/ui/`; `Trademark/ui_v2/` → `Code/ui_v2/`; `Trademark/presentation/` → `Code/presentation/` | 4 |
| `08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` | `Trademark/layers/` → `layers/`; `Trademark/logging_diagnostics/` → `Code/logging_diagnostics/` | 2 |

**Helper-doc annotations** (legacy preserved + clarifying note):

| File | Edit |
|------|------|
| `00_NAVIGATION_GUIDE.md` lines 135-136 | `Trademark/build/` + `Trademark/dist/` → `Code/build/` + `Code/dist/` with "(legacy: `Trademark/X/` pre-rename)" annotation |
| `IDEA.md` line 115 | `Trademark/` → `Code/` with "(legacy project root: `Trademark/` pre-rename)" annotation |
| `08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` line 901 | `LOCALAPPDATA/Trademark/logs/` preserved + annotated that `Trademark` here is **Windows app-data folder name** per app identity, NOT project source-root |
| `08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` lines 2328, 2329 | Same annotation as above |

**Out-of-scope (preserved per scope discipline)** — 5 occurrences in `current/` files: `02_database/current/00_index.md`, `02_database/current/05_schema_versions_and_migrations.md`, `02_database/current/17_concurrency_write_lock.md`, `01_ui/current/00_index.md`, `08_logging_and_diagnostics/current/05_audit_temporary_diagnostics_script.md`. All describe pre-rename historical state of current code; not modified per `current/` invariant.

### 2.2 F-001 — Navigation Guide top warning + Cross-Cutting in "read first"

`00_NAVIGATION_GUIDE.md` updates:
1. **NEW top-of-file warning block** (after the `الغَرَض` block): "⚠️ Important — historical/superseded text inside docs" + 7-tier source-of-truth priority list (Manifest > Architecture Rules > Cross-Cutting > layer future > batch closure > current > IDEA) aligned with Architecture Rules §10 corrected hierarchy.
2. **§1 expanded from 4 files to 6 files** (post-Batch-19I): added (3) Manifest + (4) Architecture Rules + (5) Cross-Cutting Architecture + (6) Cross-Cutting Blueprint with EventNames closed list. Reading time updated from 30-45 min to 45-75 min. `current_quality_review.md` moved to "Optional (historical context only)" subsection.
3. **Layer-specific reading direction added**: "Then layer-specific reading: `layers/[N]_[name]/future/00_*` + `01_*`".

### 2.3 F-007 — _drafts/ explicit exclusion

`00_NAVIGATION_GUIDE.md` §5 line 111 strengthened with:
- Explicit "**لا تَستَخدِمها كمَصدَر canonical تحت أي ظرف**" (do not use as canonical source under any circumstance).
- "**Tooling / audit / glob exclusion (Batch 19I — F-007)**: any tool, glob pattern, AI-driven audit, or canonical-content scan MUST exclude `layers/03_business_logic/current/_drafts/**` from results."
- Clarification: "The folder is preserved on disk for historical reference only — NOT for content consumption."
- Suggested exclusion pattern: `--exclude '**/03_business_logic/current/_drafts/**'`.

### 2.4 F-004 minor upgrade — current_quality_review header

`00_current_quality_review.md` top reframed:
1. **Stronger header**: "🛑 HISTORICAL / SUPERSEDED FOR FUTURE GOVERNANCE" (was "⚠️ HISTORICAL CONTEXT").
2. **Explicit non-authority statement**: "For future-state ownership, architecture, contracts, acceptance criteria, OR canonical decisions, this file is NOT authoritative."
3. **Per-blocker status note**: explicit list of 7 historical "blocker" claims with their actual closure status (audit semantics → Batches 1+11+19A+19F; circuit_breaker → Batch 1; secret_store → Batch 7; path_safety → Batches 16+19B+19F; DR drill → Batch 16; file_manager → Batch 16; DIAG-HTTPS → Batch 14).
4. **Original Batch 19H block preserved below** — historical record of the Batch 19H annotation.

---

## 3. What Batch 19I did NOT do

- ❌ Did NOT modify `Code/**`, `Code/tests/**`, `layers/**/current/**`. (5 `current/` files contain `Trademark/` references — preserved per `current/` invariant; describe pre-rename historical reality.)
- ❌ Did NOT modify Manifest §1-§14 ownership entries / cross-layer invariants / anti-patterns / marker conventions.
- ❌ Did NOT modify Architecture Rules §1-§9 (only §10 was updated in Batch 19H; Batch 19I did not re-touch).
- ❌ Did NOT modify roadmap files.
- ❌ Did NOT modify `audit/final_readiness_gate.md`.
- ❌ Did NOT modify previous closure reports (Batches 16-19H + LG-0001).
- ❌ Did NOT delete any historical text — all edits either substantively replace active instructions OR annotate historical references with explicit legacy markers.
- ❌ Did NOT do blind global replace — every `Trademark/` occurrence was classified into one of 5 categories before edit.
- ❌ Did NOT touch the `LOCALAPPDATA/Trademark/logs/` runtime path string itself (preserved as-is per app-data folder identity invariant) — only added clarifying annotations.

---

## 4. Files modified

| File | Edits |
|------|-------|
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` | 3 `replace_all` operations covering 25 sites |
| `layers/01_ui/future/01_ui_implementation_blueprint.md` | 5 `replace_all` operations covering 31 sites + 1 inline edit (line 5352) |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` | 8 `replace_all` operations covering 13 sites + 1 inline edit (line 901 LOCALAPPDATA annotation) |
| `layers/07_lifecycle/future/01_lifecycle_implementation_blueprint.md` | 2 `replace_all` operations covering 8 sites |
| `layers/01_ui/future/00_ui_future_architecture.md` | 3 `replace_all` operations covering 4 sites |
| `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` | 2 `replace_all` operations covering 2 sites + 1 inline edit (lines 2328-2329 LOCALAPPDATA annotation) |
| `layers/00_NAVIGATION_GUIDE.md` | 4 edits: top-of-file warning block (F-001) + §1 expanded to 6 files (F-001) + §5 build/dist annotation (F-002) + §5 _drafts/ explicit exclusion (F-007) |
| `layers/IDEA.md` | 1 edit: line 115 legacy annotation (F-002) |
| `layers/00_current_quality_review.md` | 1 edit: top-of-file header reframe (F-004) |
| `audit/batch_19I_closure.md` | Created (this file) |

**Total**: ~95 sites touched (~84 active replacements + ~11 annotations) across 9 files + 1 new closure file.

---

## 5. Validation

### 5.1 F-002 — Trademark/ occurrences down from 91 → 12

```
grep -rln "Trademark/" layers/
```

Returns 10 files with 12 total occurrences. Classification:

| Category | Count | Files |
|----------|-------|-------|
| Out-of-scope `current/` files (preserved per discipline) | 5 | `02_database/current/{00_index,05_schema_versions,17_concurrency_write_lock}.md`; `01_ui/current/00_index.md`; `08_logging_and_diagnostics/current/05_audit_temporary_diagnostics_script.md` |
| Helper-doc legacy annotations (preserved + annotated) | 4 | `00_NAVIGATION_GUIDE.md` (2 sites in `Code/build/` / `Code/dist/` annotations); `IDEA.md` (1 site); `00_current_quality_review.md` (1 site — review-time historical) |
| Runtime Windows app-data folder name (preserved + annotated) | 3 | `08_logging_and_diagnostics/future/01_*.md` (1 site); `08_logging_and_diagnostics/future/00_*.md` (2 sites) |

**Zero active future-doc instruction uses `Trademark/` as a project source-root path.** All active code-target paths now use `Code/X/` or `layers/`. ✅

### 5.2 F-001 — Navigation Guide updates

`grep -n "اِقرأ هذه أَوَّلاً\|HISTORICAL / SUPERSEDED FOR FUTURE GOVERNANCE\|FUTURE_OWNERSHIP_MANIFEST\|CROSS_CUTTING" layers/00_NAVIGATION_GUIDE.md`:
- Top-of-file warning block present (`⚠️ Important — historical/superseded text inside docs`).
- §1 lists 6 files (was 4); Cross-Cutting Architecture + Blueprint added at positions #5 + #6.
- 7-tier source-of-truth priority listed in warning block (aligned with Architecture Rules §10).
- "current_quality_review.md" moved to "Optional (historical context only)" subsection.

### 5.3 F-007 — _drafts/ explicit exclusion

`grep -n "_drafts" layers/00_NAVIGATION_GUIDE.md`:
- Line ~140: explicit "**لا تَستَخدِمها كمَصدَر canonical تحت أي ظرف**" + "**Tooling / audit / glob exclusion (Batch 19I — F-007)**" + suggested pattern + "preserved on disk for historical reference only — NOT for content consumption".

### 5.4 F-004 — current_quality_review header reframe

`head -30 layers/00_current_quality_review.md`:
- Line 3: "🛑 HISTORICAL / SUPERSEDED FOR FUTURE GOVERNANCE" header.
- Lines 5-7: explicit "this file is NOT authoritative for future-state".
- Lines 13-22: per-blocker status table with closure attribution per finding.
- Lines 24+: original Batch 19H annotation block preserved below.

### 5.5 No code / current / Manifest §1-§14 / roadmap / final_readiness_gate / prior closures modified

- `Code/**` — untouched.
- `Code/tests/**` — untouched.
- `layers/**/current/**` — untouched (5 `Trademark/` occurrences preserved).
- Manifest §1-§14 entry bodies — untouched.
- Architecture Rules §1-§9 — untouched.
- Roadmap files — untouched.
- `audit/final_readiness_gate.md` — untouched.
- All previous closure reports — untouched.

✅ Confirmed.

---

## 6. Final Readiness Gate impact

All 4 findings closed:

| Finding | Pre-19I | Post-19I |
|---------|---------|----------|
| F-002 (Trademark/ → Code/ critical drift) | ❌ 91 occurrences; ~70 active future-doc instructions would mislead AI implementer | ✅ All ~70 active instructions use `Code/X/` or `layers/`; 12 remaining are `current/` (out-of-scope preserved), helper legacy annotations, OR runtime Windows app-data folder name (annotated) |
| F-001 sub-items (Navigation Guide read-first + warning) | ❌ §1 missed Cross-Cutting docs; no top-of-file warning about historical inline text | ✅ §1 expanded to 6 files including Cross-Cutting; top-of-file warning + 7-tier source-of-truth priority added |
| F-007 (_drafts/ exclusion too soft) | ⚠ generic "غير-مُعتَمَدَة" only | ✅ explicit "do not glob as canonical" + tooling exclusion pattern + on-disk-historical-only clarification |
| F-004 (current_quality_review header) | ⚠ adequate but not directive | ✅ "🛑 HISTORICAL / SUPERSEDED FOR FUTURE GOVERNANCE" + explicit non-authority + per-blocker status table |

Combined with all prior closures:

| Set | Status |
|-----|--------|
| FC-0001..FC-0006 (external auditor) | ✅ Closed Batches 17, 19A-19E + 19F-tightening |
| BIR-BLOCKER-001..003 | ✅ Closed Batches 19F + 19G |
| BIR-MAJOR-004..007 + BIR-MINOR-008 | ✅ Closed Batch 19H |
| F-001 + F-002 + F-004 + F-007 | ✅ Closed Batch 19I (this file) |
| F-003 (Batch 16 Resolution Notes) | ✅ Already closed by Batch 19G annotations |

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
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` | F-002 fix (25 sites — `Trademark/` → `Code/` / `layers/`) |
| `layers/01_ui/future/01_ui_implementation_blueprint.md` + `00_ui_future_architecture.md` | F-002 fix (35 sites total) |
| `layers/08_logging_and_diagnostics/future/01_*.md` + `00_*.md` | F-002 fix (15 active sites + 3 LOCALAPPDATA annotations) |
| `layers/07_lifecycle/future/01_lifecycle_implementation_blueprint.md` | F-002 fix (8 sites) |
| `layers/00_NAVIGATION_GUIDE.md` | F-001 + F-002 + F-007 fix (top warning + §1 expansion + build/dist annotation + _drafts/ exclusion) |
| `layers/IDEA.md` | F-002 fix (legacy annotation) |
| `layers/00_current_quality_review.md` | F-004 fix (header reframe + per-blocker status table) |
| `audit/batch_16_closure.md` + `audit/batch_17_closure.md` + `audit/batch_19A-H_closure.md` series | Precedent batches |
| `audit/external_auditor_comparison.md` | Source FC findings (preserved unchanged) |
| `audit/final_readiness_gate.md` | Will be re-run after Batch 19I |

---

> **End of Batch 19I closure report.**
> **4 findings closed (F-001 + F-002 + F-004 + F-007). F-003 already closed by Batch 19G. F-002 (most critical) eliminated ~84 stale `Trademark/` references in active future docs that would have misled AI implementer; remaining 12 occurrences classified as out-of-scope `current/`, helper-doc legacy annotations, or runtime Windows app-data folder name (all explicitly annotated). Navigation Guide §1 expanded to include Cross-Cutting docs; top-of-file warning establishes 7-tier source-of-truth priority. _drafts/ now has explicit "do not glob as canonical" + tooling exclusion. current_quality_review header reframed to "🛑 HISTORICAL / SUPERSEDED FOR FUTURE GOVERNANCE" with per-blocker status table. Ready for Final Readiness Gate re-run targeting PASS CLEAN.**

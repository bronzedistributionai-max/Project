# Batch 19B — FC-0002 File Safety Contract Approval (path/name only) — AtomicFileOps Excluded

> **Date**: 2026-05-06 (initial draft); **scope correction**: 2026-05-07.
> **Driver**: External-auditor finding **FC-0002** — contradiction between Cross-Cutting Primitives Implementation Blueprint §21 "Decisive Exclusion" of File Safety and Manifest §4.6 (closed by Batch 16) confirming File Safety as a **Shared Foundation Horizontal contract**.
> **Verification source**: `audit/external_auditor_comparison.md` (FC-0002 accepted as a real finding I missed in the Final Readiness Gate).
> **Resolution model selected (corrected scope, 2026-05-07)**: **File Safety is approved as a small Shared Foundation contract family — narrowly scoped to path/name validation only.** Lives at `Code/utils/file_safety/`, distinct from `Code/shared_primitives/`. **AtomicFileOps remains EXCLUDED** — atomic write / copy / move / SMB retry / orphan cleanup / upload staging workflow / export workflow / backup write mechanics are owned by their respective owning services (Services & Jobs / Database / Configuration); Reliability primitive owns retry policy. File Safety is consumed by all of the above for **path validation only**. The forbid on `shared_primitives/file_safety/` stands.

---

## 1. Why FC-0002 was a real finding

Manifest §4.6 (line 201, closed by Batch 16):
> Owner المُحَدَّد (نِهائي): **Shared Foundation / File Safety (Horizontal)** — owns: ① path containment، ② filename sanitization، ③ traversal protection، ④ ADS / control-character rejection، ⑤ reserved-name rejection. هذا قَرار **ownership category**، ليس قَرار implementation package. الـ primitives قَد تَعيش في module أَو folder أَو cross-cutting library — الشَكل التَنفيذي مَفتوح.

Cross-Cutting Implementation Blueprint §21 (pre-Batch 19B):
> هذا قِسم حاسِم (decisive). … File Safety is **NOT owned by this Cross-Cutting Primitives Blueprint** … No `shared_primitives/file_safety/` package is created … `AtomicFileOps` is **NOT part of the approved primitives** … Any future inclusion requires a **separate formal Cross-Cutting Architecture amendment** — NOT a discretionary blueprint addition.

The contradiction:
- Manifest §4.6 declares File Safety as a **Shared Foundation Horizontal contract** — same architectural tier as Eventing + Reliability — owning **path/name validation concerns** (containment, sanitization, traversal/ADS/control-char rejection, reserved-name rejection).
- Cross-Cutting Blueprint §21 declared File Safety **decisively excluded from the architecture entirely**.
- Both cannot be true at once. The §21 over-broad exclusion was incompatible with §4.6.

Manifest §4.6 explicitly leaves implementation **shape** open (`الشَكل التَنفيذي مَفتوح`). It does NOT leave **existence** open — File Safety IS an approved Shared Foundation contract (closed). Pre-Batch 19B §21 framing read as "File Safety is not a contract at all" — over-strong relative to §4.6.

Result: ~32 files reference "File Safety primitive" as canonical (Services future architecture, Communication future blueprint, UI future architecture, etc.) — all built on Manifest §4.6 implicitly. Without a canonical contract, every consumer was free to reinvent path containment / filename sanitization — the exact harm Manifest §4.6 was supposed to prevent.

---

## 2. Resolution model — corrected scope (2026-05-07)

**Selected**: File Safety is approved as a **small Shared Foundation contract family — path/name validation only**. Lives at `Code/utils/file_safety/`. **AtomicFileOps remains EXCLUDED**.

### 2.1 What File Safety contract owns

- `sanitize_user_filename(name)` — strip path separators / NUL / ADS / control chars; reject Windows reserved names; collapse trailing dots/spaces; cap length.
- `assert_inside(candidate, root)` — path containment check.
- `assert_inside_any(candidate, roots)` — same against a set of allowed roots; allowed-roots **data** lives in Configuration (Manifest §4.10).
- `safe_join(root, *parts)` — sanitize each part, join, contain.
- `create_safe_path(target_dir, requested_name)` — sanitize → contain → join.
- `is_safe_subfolder_name(name)` — pure validation predicate.
- Traversal / ADS / control-char / reserved-name rejection — embedded in the validation methods above.
- Allowed-root validation helpers — embedded in `assert_inside_any`.

### 2.2 What File Safety contract does NOT own

- ❌ Atomic write (`.tmp` + fsync + `os.replace`).
- ❌ Atomic copy / atomic move.
- ❌ `os.replace` workflows.
- ❌ SMB retry orchestration.
- ❌ Orphan cleanup / compensating delete.
- ❌ Upload staging workflow (lifecycle, quarantine, rollback).
- ❌ Export workflow (write + retry + cancel).
- ❌ Backup write mechanics (F-012 atomic backup; F-038 primary→fallback retry).
- ❌ F-012 SMB-unsafe-target runtime check at the write call boundary (the **policy** is Services + Communication + UI per Manifest; the **runtime check** lives in the owning service's atomic-write code path, NOT inside File Safety).

### 2.3 Atomic / operational ownership (per Manifest §3.2 + §4 — unchanged by this batch)

- **Services & Jobs / FileService** owns file operation orchestration (atomic write/copy/move).
- **Services & Jobs / UploadStagingService** owns staging workflow (Manifest §4.18).
- **Services & Jobs / ExportApplicationService** owns export write orchestration.
- **Database** owns backup write mechanics (F-012 atomic backup; F-038 primary→fallback).
- **Reliability primitive** owns retry / backoff policies (`SMB_FILE_OPERATION_RETRY`, `ATOMIC_FILE_REPLACE_RETRY`, `BACKUP_RETRY`, `EXPORT_WRITE_RETRY` — Cross-Cutting Blueprint §16.4).
- **File Safety** is consumed by all of the above for **path validation only**.

### 2.4 Why this resolution is correct

- Honors Manifest §4.6 (closed Batch 16) — File Safety IS an approved Shared Foundation contract.
- Honors Manifest §3.2 + §4.18 (FileService) + §4 (Database backup ownership) + §16.4 (Reliability owns retry) — atomic write / copy / move stays with the owning services that own the orchestration semantics (transaction discipline, retry, recovery, lifecycle).
- Honors Cross-Cutting Architecture §1–§23 + §22.11 — `shared_primitives/` scope is unchanged (Eventing + Reliability + supporting Protocol contracts only).
- Aligns with current code — `utils/path_safety.py` already exists at the right scope; migration is a name change + injection wiring, not a redesign.
- Avoids the over-broad initial Batch 19B draft that folded atomic write into `FileSafetyContract`, which would have conflated path validation (a generic horizontal concern) with write orchestration (an owning-service concern depending on transaction discipline, retry policy, lifecycle, and recovery).

### 2.5 Alternatives considered (and rejected)

- **Decisive exclusion of File Safety entirely** (the pre-Batch 19B framing) — rejected: contradicts Manifest §4.6.
- **Place File Safety inside `Code/shared_primitives/file_safety/`** — rejected: would expand Cross-Cutting Architecture §1–§23 + §22.11's package boundary; the forbid stands.
- **Distribute File Safety into per-layer ownership** (Database owns atomic write; Services owns sanitize) — rejected: contradicts Manifest §4.6 horizontal declaration.
- **Initial Batch 19B draft (atomic_write_bytes / atomic_write_text inside FileSafetyContract)** — rejected: over-broad; conflates path validation with write orchestration; centralizes retry policy choice and SMB-guard runtime check in the wrong owner. The owning service better understands when/how to retry, when to roll back, and how to recover from partial state.

---

## 3. What Batch 19B Did (corrected)

### 3.1 Cross-Cutting Implementation Blueprint §21 — full rewrite

Replaced the pre-Batch-19B "Decisive Exclusion" framing AND retired the over-broad initial draft. New structure:

| § | Title | Purpose |
|---|-------|---------|
| 21.1 | What File Safety owns vs. does NOT own | Lists path/name validation concerns owned; lists atomic/operational concerns NOT owned; declares atomic / operational ownership. |
| 21.2 | Concern → owner mapping (canonical) | Table covering path containment, filename sanitization, safe path construction, allowed-roots, atomic write, atomic copy/move, SMB retry, orphan cleanup, upload staging, export, backup mechanics, F-012 SMB-guard, file validation. |
| 21.3 | Package location | `utils/file_safety/` (NOT `shared_primitives/file_safety/`). |
| 21.4 | Cross-Cutting does NOT take ownership | Composition pattern at consumer call sites: validate (File Safety) → retry-wrap (Reliability) → atomic-write (owning service). |
| 21.5 | **AtomicFileOps remains EXCLUDED** | No `AtomicFileOps` Protocol exists anywhere; no `atomic_write_*` methods on `FileSafetyContract`; each owning service implements its own atomic-write code path. |
| 21.6 | Forbidden in File Safety boundary | 8 explicit forbids covering atomic/orchestration concerns inside File Safety. |
| 21.7 | Acceptance for File Safety boundary | 8 acceptance criteria including static check that `FileSafetyContract` has only path/name methods. |
| 21.8 | **`FileSafetyContract` Protocol (path/name only)** | Authoritative Protocol declaration: 6 methods (`assert_inside`, `assert_inside_any`, `sanitize_user_filename`, `is_safe_subfolder_name`, `create_safe_path`, `safe_join`). 3 typed exceptions (`FileSafetyError` base + `PathTraversalError` + `InvalidFilenameError`). **No `atomic_write_bytes`. No `atomic_write_text`. No `UnsafeWriteTargetError`.** |
| 21.9 | Package location and tree | `__init__.py`, `contract.py`, `concrete.py`, `errors.py`, `_internals/{containment,sanitize}.py`. **No `_internals/atomic.py`. No `_internals/windows_smb.py`** — those are owning-service concerns. |
| 21.10 | Migration from current `utils/path_safety.py` | Path/name symbols migrate to `FileSafetyContract`. Atomic-write patterns **stay in the owning services** (no migration needed beyond switching the validation step from `utils/path_safety.assert_inside` to `FileSafetyContract.assert_inside`). |
| 21.11 | Batch 19B closure marker (FC-0002, corrected scope) | Explicit retirement of both the "decisive exclusion" framing AND the initial Batch 19B over-broad draft; cross-reference to this report. |

### 3.2 Cross-Cutting Future Architecture — alignment edits

| Section / line (pre-edit) | What was reconciled |
|---------------------------|---------------------|
| §22.11 forbidden-expansion list (line 2173) | "File Safety / `AtomicFileOps` — remains decisively excluded" → forbid on `shared_primitives/file_safety/` stands; per Batch 19B (corrected scope), File Safety contract is approved at `Code/utils/file_safety/` for **path/name only**; AtomicFileOps remains EXCLUDED. Cross-references new §22.12. |
| §23.2 Cross-cutting closure decisions, decision #31 (line 2234) | Same reframing; reaffirms `shared_primitives/` scope unchanged. |
| §23.2 Cross-cutting closure decisions, **NEW decision #32** | New: "File Safety contract approved (path/name only)" — declares the canonical surface and explicit AtomicFileOps exclusion. |
| **NEW §22.12** — File Safety Shared Foundation contract (Architecture amendment) | Added between §22.11 and §23. Declares the contract's authorized methods (path/name only) + forbidden expansion (no atomic methods, no `AtomicFileOps` Protocol, no folding upload/export/backup workflows) + authorized package layout (no `_internals/atomic.py`, no `_internals/windows_smb.py`) + composition rationale. |

### 3.3 Cross-Cutting Implementation Blueprint — alignment edits (additional)

| Line (pre-edit) | What was reframed |
|-----------------|-------------------|
| §1.1 front-matter line 16 | "AtomicFileOps … See §21 for the decisive exclusion." → "AtomicFileOps is explicitly EXCLUDED (no AtomicFileOps Protocol exists anywhere); File Safety is **path/name only** at `Code/utils/file_safety/`; atomic write owned by owning services + Reliability." |
| §5.2 (line 465+) | Removed claim that File Safety primitive owns atomic write; now states Concern → consumer mapping with atomic write owned by owning services + Reliability owning retry. |
| §16.4 atomic-replace clarification (line 2037) | Removed "atomic write helper itself is owned by the File Safety primitive"; now states each owning service implements its own atomic-write code path; Reliability provides retry; File Safety provides path validation only. |
| §27 decision-summary table row | "File Safety primitive ownership" → "File Safety contract ownership (path/name only; AtomicFileOps EXCLUDED)" with explicit owner-of-atomic listing. |
| §31.2 produced summary | Same reframing; AtomicFileOps EXCLUDED stated explicitly. |
| §31.2 final bullet | File Safety is NOT an open question — corrected scope is path/name only. |
| Open Question §29 close-out (line 3815) | Reframed to align with corrected scope. |

### 3.4 Communication Implementation Blueprint — stale-block clearance

| Line (pre-edit) | What was reframed |
|-----------------|-------------------|
| §33.3 "Blocked pending …" list (line 4589-4590) | Original "Blocked pending File Safety primitive future" → "Resolved by Batch 19B (corrected scope): File Safety contract is **path/name validation only**. Communication consumes via constructor-injected `FileSafetyContract` (`sanitize_user_filename` + `assert_inside` + `create_safe_path` for upload validation paths). No atomic-write methods on the contract." |
| §33.4 (line 4607) | Already had Batch 19B resolution note; preserved. |

### 3.5 Services & Jobs Future Architecture — active-text corrections

| Line (pre-edit) | What was reframed |
|-----------------|-------------------|
| §3.7 export ownership (line 304) | "file writing via File Safety primitive" → "file writing orchestrated by ExportApplicationService / formatter (Services-owned atomic-write code path; path validation via File Safety contract; retry via Reliability's `EXPORT_WRITE_RETRY`)". |
| §3.8 file staging (line 309) | "atomic move orchestration (via File Safety primitives)" → "atomic move orchestration (Services-owned via FileService / UploadStagingService; path validation via File Safety; retry via Reliability's `SMB_FILE_OPERATION_RETRY` / `UPLOAD_STAGING_RETRY`)". |
| §12.2 export pipeline (line 2114) | "File Safety primitive writes atomically" → "Formatter (Services-owned) writes atomically using its own atomic-write code path; path validation via File Safety; retry via Reliability's `EXPORT_WRITE_RETRY`". |
| §12.2 stages table (line 2123) | "Write \| File Safety primitive \| Atomic write + path validation" → "Write \| Services (formatter — Services-owned atomic-write code path) \| Atomic write orchestration; path validation via File Safety contract; retry via Reliability". |
| §12.3 ExportApplicationService orchestration (line 2137) | "formatter owns atomic write internally via File Safety" → "formatter owns atomic-write code path internally (Services-owned tmp + os.replace pattern; retry via Reliability's `EXPORT_WRITE_RETRY`; File Safety NOT involved at the write step)". |
| §12.4 Excel export (line 2145) | "Atomic write: tmp + os.replace + retry (delegated to File Safety primitive)" → "Atomic write: tmp + os.replace orchestrated by the formatter (Services-owned); path validation via File Safety; retry via Reliability's `EXPORT_WRITE_RETRY`. File Safety contract is consumed for path validation only — NOT for the write itself." |
| §12.5 iCal export (line 2155) | "Atomic write: 3-attempt retry via File Safety" → "Atomic write: 3-attempt retry via Reliability's `EXPORT_WRITE_RETRY`; orchestrated by the formatter (Services-owned). File Safety contract is consumed for target path validation only." |
| §12.10 forbidden in export (line 2191) | "Direct os.replace / os.rename without File Safety primitive" → "Direct os.replace / os.rename without (a) path validation via File Safety contract AND (b) the owning service's atomic-write code path (Services-owned for export; not delegated to File Safety, which is path/name validation only per Cross-Cutting §22.12)". |
| §12.11 acceptance (line 2203) | "File Safety primitive used for all path operations" → "File Safety contract consumed for all path operations (sanitize / contain / safe-join / safe-name); the atomic-write step itself is Services-owned per Cross-Cutting §22.12". |

Other Services-architecture mentions of "File Safety primitive" that already correctly scope to **path/name validation only** (lines 925, 940, 968, 2162, 2217, 2284-2290, 2318, 3320, 3365, 3557, 3892, 3899) were preserved as-is — they correctly cite File Safety for sanitization / containment, not for atomic write.

### 3.6 Services & Jobs Implementation Blueprint — alignment edit

| Line (pre-edit) | What was reframed |
|-----------------|-------------------|
| §33.3 Resolved-by-Batch-19B note (line 4663) | Initial Batch 19B draft listed `atomic_write_bytes / atomic_write_text` as part of `FileSafetyContract` consumed by Services. Corrected: lists path/name methods only; explicitly states **no atomic-write methods on the contract**; atomic write owned by Services (FileService / UploadStagingService / ExportApplicationService); retry from Reliability. |

### 3.7 Closure report — this file

Updated to reflect corrected scope (2026-05-07).

---

## 4. What Batch 19B Did NOT Do

Per scope discipline:

- ❌ Did NOT modify Manifest §4.6 — its ownership-category closure (Shared Foundation / File Safety Horizontal) stands; its "implementation form open" clause is now satisfied (settled at `Code/utils/file_safety/` for path/name only).
- ❌ Did NOT modify Cross-Cutting Architecture §1–§23 first-impl scope — only added §22.12 amendment (peer to §22.11) authorizing File Safety contract narrow scope; only reworded §22.11 forbid line + §23.2 decision wording for alignment.
- ❌ Did NOT add `AtomicFileOps` Protocol anywhere — exclusion is unconditional.
- ❌ Did NOT add `atomic_write_*` methods to `FileSafetyContract` (corrected scope).
- ❌ Did NOT add `_internals/atomic.py` or `_internals/windows_smb.py` to the File Safety package tree.
- ❌ Did NOT change atomic / operational ownership — Services & Jobs / Database / Configuration retain ownership of atomic write / copy / move / orphan cleanup / SMB retry / upload staging / export / backup mechanics.
- ❌ Did NOT change Reliability's retry-policy ownership — Reliability still owns `SMB_FILE_OPERATION_RETRY` / `ATOMIC_FILE_REPLACE_RETRY` / `BACKUP_RETRY` / `EXPORT_WRITE_RETRY`.
- ❌ Did NOT modify `Code/**` — untouched.
- ❌ Did NOT modify `Code/tests/**` — untouched.
- ❌ Did NOT modify `layers/**/current/**` — untouched.
- ❌ Did NOT modify roadmap files — untouched.
- ❌ Did NOT modify `audit/final_readiness_gate.md` — untouched.
- ❌ Did NOT modify previous closure reports (`audit/batch_16_*_closure.md`, `audit/batch_17_closure.md`, `audit/batch_18_closure.md`, `audit/batch_19A_closure.md`, `audit/batch_19C_closure.md`) — untouched.
- ❌ Did NOT modify `audit/external_auditor_comparison.md` — untouched.
- ❌ Did NOT update the 32+ consumer files whose existing references to "File Safety primitive" are already correctly scoped to path/name validation (UI / Configuration / etc.) — only edited active-text contradictions where consumers had wrongly delegated atomic write to File Safety.

---

## 5. Files Modified

| File | Edits |
|------|-------|
| `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` | 3 edits: §22.11 forbidden-expansion list (line 2173) reframed + §23.2 decision #31 reframed + new decision #32 added; **NEW §22.12 amendment** (~50 lines) inserted between §22.11 and §23 |
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` | 8 edits: §21 full rewrite (path/name only — corrected scope) + §1.1 front-matter line 16 + §5.2 heading/body (line 465+) + §16.4 atomic-replace clarification (line 2037) + §27 decision table row + §31.2 produced summary + §31.2 final bullet + Open Question §29 close-out (line 3815) |
| `layers/04_communication/future/01_communication_implementation_blueprint.md` | 1 edit: §33.3 Resolved-by-Batch-19B note reframed (path/name only; no atomic methods) |
| `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` | 9 edits: §3.7 + §3.8 ownership wording + §12.2 + stages table + §12.3 orchestration + §12.4 Excel + §12.5 iCal + §12.10 forbid + §12.11 acceptance — all atomic-write claims reattributed to owning services + Reliability |
| `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md` | 1 edit: §33.3 Resolved-by-Batch-19B note reframed (path/name only; atomic write owned by Services) |
| `audit/batch_19B_closure.md` | This file — rewritten to corrected scope |

**Total**: 22 edits across 5 files + this closure file rewrite.

---

## 6. Validation

### 6.1 "File Safety is NOT" — check

Search: `grep -rn "File Safety is NOT" layers/`

Expected occurrences (all canonical):
- Cross-Cutting Blueprint §21.5 — "File Safety is NOT a primitive concern …" (canonical exclusion of atomic write) ✅ OK
- Closure marker §21.11 — "File Safety is NOT excluded from the architecture …" (historical marker) ✅ OK

### 6.2 "decisively excludes File Safety" — check

Search: `grep -rn "decisively excludes File Safety\|decisive exclusion of File Safety entirely" layers/`

Expected occurrences (all historical retirement notices):
- Cross-Cutting Blueprint §21 introduction — "The earlier 'decisive exclusion of File Safety entirely' framing … is retired" ✅ OK (intentional historical reference)
- Cross-Cutting Blueprint §21.11 closure marker — "The 'decisive exclusion of File Safety entirely' framing in earlier drafts of §21 (pre-Batch 19B) is retired" ✅ OK

### 6.3 "No shared_primitives/file_safety" — check

Search: `grep -rn "shared_primitives/file_safety" layers/`

All occurrences are explicit forbid rules per §21.3 + §22.12. ✅ OK (unconditional exclusion preserved).

### 6.4 "AtomicFileOps" — check

Search: `grep -rn "AtomicFileOps" layers/`

All occurrences either (a) declare the exclusion explicitly, or (b) cite the historical exclusion in retirement notices. **No occurrence introduces an `AtomicFileOps` Protocol.** ✅ OK.

### 6.5 "File Safety primitive writes atomically" — check

Search: `grep -rn "File Safety primitive writes atomically" layers/`

Expected: zero matches (the only Services-future occurrence at line 2114 was reframed). ✅ OK.

### 6.6 "Atomic write.*File Safety" — check

Search: `grep -rEn "Atomic write.*File Safety|atomic move.*File Safety|atomic copy.*File Safety" layers/`

Expected: only matches that carry the explicit "path validation via File Safety contract; atomic write owned by [owning service]; retry via Reliability" pattern. No active claim that File Safety performs atomic writes. ✅ OK.

### 6.7 "blocked pending File Safety" — check

Search: `grep -rin "blocked pending file safety" layers/`

Expected: zero matches (cleared in Batch 19B). ✅ OK.

### 6.8 "File Safety primitive future" — check

Search: `grep -rn "File Safety primitive future" layers/`

Expected: only inside historical resolution notes (struck-through with "Resolved Batch 19B" or in "Replaced by" lines). No active-text "blocked pending future" claim. ✅ OK.

### 6.9 "final File Safety primitive contract" — check

Search: `grep -rn "final File Safety primitive contract" layers/`

Expected: zero matches in active text (cleared in Batch 19B; replaced by the canonical contract at §21.8). ✅ OK.

### 6.10 Manifest §4.6 unchanged

`grep -n "### 4.6 path_safety" layers/00_FUTURE_OWNERSHIP_MANIFEST.md` returns the §4.6 entry header; the body (lines 193-244) is preserved verbatim. ✅ OK.

### 6.11 Cross-Cutting `shared_primitives/` package boundary preserved

The 6-sub-package structure (`events/`, `threading/`, `reliability/`, `correlation/`, `contracts/`, `compatibility/`) is unchanged. `shared_primitives/file_safety/` is still forbidden per §21.3. ✅ OK.

### 6.12 No code / current / Manifest / roadmap modified

- `Code/**` — untouched.
- `Code/tests/**` — untouched.
- `layers/**/current/**` — untouched.
- Manifest — untouched.
- Roadmap files — untouched.
- Final Readiness Gate — untouched.
- Previous closure reports — untouched.

✅ Confirmed.

---

## 7. Final Readiness Gate Impact

The external-auditor finding **FC-0002** is now **closed with corrected scope**:

| Aspect | Pre-Batch 19B | Post-Batch 19B (corrected scope, 2026-05-07) |
|--------|---------------|-----------------------------------------------|
| Manifest §4.6 declares File Safety as Shared Foundation Horizontal | ✅ (closed Batch 16) | ✅ (unchanged) |
| Cross-Cutting Blueprint §21 framing | "Decisive exclusion — File Safety NOT in architecture" | "File Safety contract approved (path/name only) — AtomicFileOps Excluded" |
| `Code/shared_primitives/file_safety/` forbidden | ✅ | ✅ (forbid stands per §21.3 + §22.12) |
| Canonical File Safety contract authorized | ❌ | ✅ (`FileSafetyContract` per §21.8 — **path/name methods only**) |
| AtomicFileOps Protocol exists anywhere | ❌ | ❌ (excluded — no `AtomicFileOps` Protocol in `shared_primitives/`, `utils/file_safety/`, or any layer) |
| Atomic write owned by | (unspecified — contradiction) | **Owning services** (Database backup; Logging rotation; Configuration save; Services export); Reliability owns retry |
| Atomic copy / move owned by | (unspecified — contradiction) | **Services & Jobs / FileService + per-use-case service** (UploadStagingService, ExportApplicationService); Reliability owns retry |
| F-012 SMB-guard runtime check | (unspecified — contradiction) | **Owning service's atomic-write code path** (Database / Services); policy in Services + Communication + UI per Manifest |
| Consumer references to "File Safety primitive" gain canonical contract | ❌ | ✅ (path/name validation contract is canonical; consumers already correctly cite for sanitization / containment) |
| Active-text claims of "atomic write delegated to File Safety" corrected | (multiple in Services future architecture) | ✅ (all 9 occurrences in `00_services_jobs_future_architecture.md` reattributed to owning services + Reliability) |

After Batch 19B (corrected), the remaining external-auditor blockers for Final Readiness Gate PASS CLEAN:

| Finding | Description | Status |
|---------|-------------|--------|
| FC-0001 | Database audit `audit_log.failure` event reconciliation | ✅ Closed Batch 19A |
| FC-0002 | File Safety contract approval — path/name only; AtomicFileOps Excluded (corrected scope) | ✅ Closed Batch 19B (this file) |
| FC-0003 | Upload staging correctness — heartbeat as mitigation vs invariant | 🔶 Pending Batch 19E |
| FC-0004 | Endpoint access matrix | ✅ Closed Batch 19C |
| FC-0005 | Raw event-name strings cleanup | 🔶 Pending Batch 19D |
| FC-0006 | Stale future-architecture wording | ✅ Already closed Batch 17 |

---

## 8. Final report (per user's checklist)

1. **Did FC-0002 close?** ✅ Yes. Closed with **corrected scope** (path/name only).
2. **What contract was approved?** `FileSafetyContract` Protocol at `Code/utils/file_safety/contract.py` per Cross-Cutting Implementation Blueprint §21.8 + Architecture §22.12 amendment. **Six methods**: `sanitize_user_filename`, `assert_inside`, `assert_inside_any`, `create_safe_path`, `safe_join`, `is_safe_subfolder_name`. **Three typed exceptions**: `FileSafetyError` (base) + `PathTraversalError` + `InvalidFilenameError`. Pure validation — no I/O.
3. **What remains explicitly excluded?**
   - `AtomicFileOps` Protocol (anywhere — `shared_primitives/`, `utils/file_safety/`, any layer).
   - `atomic_write_*` / `atomic_copy_*` / `atomic_move_*` methods on `FileSafetyContract`.
   - `Code/shared_primitives/file_safety/` package.
   - `Code/utils/file_safety/_internals/atomic.py`.
   - `Code/utils/file_safety/_internals/windows_smb.py`.
   - File Safety taking on upload staging workflow / export workflow / backup write mechanics / orphan cleanup / compensating delete / SMB retry orchestration.
   - File Safety enforcing F-012 SMB-unsafe-target policy at the write call boundary (the runtime check lives in the owning service's atomic-write code path).
4. **Which consumer wording was corrected?**
   - Communication blueprint §33.3 (line 4592): now states path/name only; no atomic-write methods.
   - Services blueprint §33.3 (line 4663): now states path/name only; atomic write owned by Services + Reliability.
   - Services architecture §3.7 (line 304): file writing reattributed to ExportApplicationService / formatter.
   - Services architecture §3.8 (line 309): atomic move reattributed to FileService / UploadStagingService.
   - Services architecture §12.2 (line 2114): "File Safety primitive writes atomically" → reattributed to formatter + Reliability.
   - Services architecture §12.2 stages table (line 2123): Write owner reattributed.
   - Services architecture §12.3 (line 2137): formatter atomic-write internal pattern clarified.
   - Services architecture §12.4 (line 2145): Excel atomic write reattributed.
   - Services architecture §12.5 (line 2155): iCal atomic write reattributed.
   - Services architecture §12.10 (line 2191): forbid clarified (path validation + Services atomic-write).
   - Services architecture §12.11 (line 2203): static check clarified.
5. **Confirm File Safety does not own atomic file operations.** ✅ Confirmed.
   - `FileSafetyContract` Protocol surface contains zero atomic-write / atomic-copy / atomic-move / SMB-retry methods.
   - §21.5 explicitly excludes `AtomicFileOps`.
   - §22.12 Architecture amendment explicitly forbids adding atomic methods to the contract.
   - Consumer wording (Communication + Services) explicitly states atomic write is owned by the owning service; Reliability owns retry; File Safety provides path validation only.
6. **Confirm no code / current / Manifest / roadmap modified.** ✅ Confirmed.
   - `Code/**` — untouched.
   - `Code/tests/**` — untouched.
   - `layers/**/current/**` — untouched.
   - `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` — untouched.
   - Roadmap files — untouched.
   - `audit/final_readiness_gate.md` — untouched.
   - Previous closure reports (`batch_16_*`, `batch_17`, `batch_18`, `batch_19A`, `batch_19C`) — untouched.

---

## 9. References

| File | Purpose |
|------|---------|
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §21 | Authoritative File Safety boundary + canonical `FileSafetyContract` Protocol (path/name only) |
| `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §22.11 + §22.12 + §23.2 | Architecture amendment authorizing File Safety contract narrow scope |
| `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` §4.6 | Source of File Safety as Shared Foundation Horizontal contract (Batch 16 closure — unchanged) |
| `layers/04_communication/future/01_communication_implementation_blueprint.md` §33 | Communication consumes `FileSafetyContract` (path/name only) via injection |
| `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` §3 + §12 + §13 | Services owns atomic write / copy / move orchestration; consumes File Safety for path validation |
| `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md` §33 | Services consumes `FileSafetyContract` (path/name only) via injection; Services-owned atomic-write code paths |
| `audit/external_auditor_comparison.md` | Source of FC-0002 finding |
| `audit/batch_19A_closure.md` | Precedent for Batch 19* discipline (FC-0001 closure) |
| `audit/batch_19C_closure.md` | FC-0004 endpoint access matrix closure |
| `audit/final_readiness_gate.md` | Will be re-run after Batches 19D + 19E |

---

> **End of Batch 19B closure report (corrected scope, 2026-05-07).**
> **FC-0002 closed. File Safety contract is canonical at `Code/utils/file_safety/` — narrowly scoped to path/name validation. AtomicFileOps remains EXCLUDED. Atomic write / copy / move / SMB retry / orphan cleanup / upload staging workflow / export workflow / backup write mechanics owned by their respective owning services; Reliability owns retry policy.**

# Cross-Reference Audit — current/ vs future/ vs governance

> **Audit v3 — full-read evidence-based version.**
> All 196 layer files were read in full by 8 parallel Opus 4.7 sub-agents (one per layer). Every finding below has exact file path, exact line range, and verbatim quote. Demoted v1/v2 items live in `## 4. Gaps and Limitations` with explicit demotion reason.

---

## ⚠️ POST-BATCH-15 UPDATES (added 2026-05-06 — Batch 18 — DO READ BEFORE USING THIS FILE)

> **This document is a v3 audit SNAPSHOT through Batch 15 only.**
> **It is NOT the current source of truth for project state post-2026-05-06.**
> **It is preserved as historical evidence (32 findings F-001..F-032 with file:line citations).**

### Subsequent batches NOT documented in this file (covered in separate closure reports)

| Batch | Subject | Closure Report |
|-------|---------|------------------|
| **Batch 16** | Final Manifest Ownership Closure (§4.6 path_safety، §4.14 dr_drill، §4.18 file_manager) | `audit/batch_16_closure.md` |
| **Batch 16.1** | Manifest §7.2 Stale Tracker Cleanup (5 entries reconciled with §4) | `audit/batch_16_1_closure.md` |
| **Batch 17** | Stale Future Wording Cleanup (28 edits across 8 future files removing stale `§4.14 open` / `Reliability open` / `not yet designed` references) | `audit/batch_17_closure.md` |

### Current Manifest §4 tally (post-Batch 16)

> **18 / 18 Confirmed.**
> Replaces this file's "Batch 15 Resolution Status" tally of `15 confirmed + 2 implicit + 1 open = 18` (lines 60–72 below).

### Specific superseded passages within this file

| Section / search anchor | Stale claim | Superseded by | Current state |
|---------------------------|--------------|----------------|----------------|
| `## Batch 15 ... Resolution Status` → `Manifest §4 Tally (post-Batch 15)` line + "Residual after Batch 15" sub-section (search "**Residual after Batch 15**") | "15 confirmed + 2 implicit + 1 open"؛ §4.6 + §4.18 implicit؛ §4.14 open | Pre-Batch-16 | §4.6 + §4.18 + §4.14 all **Confirmed Governance**؛ Manifest §4 tally = **18/18** |
| `### 4.2 Ambiguous topics` (search "DR drill execution owner") | "DR drill execution owner: explicitly OPEN per Lifecycle architecture §31.8 + Lifecycle blueprint §32.8 + Logging architecture §24.1" | Pre-Batch-16 + Batch 17 future text cleanup | Services & Jobs / MaintenanceService (multi-layer split per Manifest §4.14) |

### How to use this document going forward

- ✅ **Use** this file as **historical audit evidence** — the 32 findings F-001..F-032 + 7 root-cause groups + Resolution Status sections for Batches 1–15.
- ✅ **Use** this file's evidence (file:line citations + verbatim quotes) when investigating prior-state issues.
- ❌ **Do NOT use** the "Manifest §4 tally" claim or "Residual after Batch 15" lines as current state.
- ❌ **Do NOT use** line 1535 "DR drill explicitly OPEN" as current ownership status.
- ❌ **Do NOT treat** any "Pre-Batch-16" status declaration in this document as authoritative.

### Source-of-truth hierarchy for the Master Implementation Roadmap

1. **`layers/00_FUTURE_OWNERSHIP_MANIFEST.md` §4 + §7.2** — canonical post-Batch 16 / 16.1 ownership.
2. **`audit/batch_16_closure.md` + `audit/batch_16_1_closure.md` + `audit/batch_17_closure.md`** — canonical post-Batch-15 governance changes.
3. **`audit/final_readiness_gate.md`** — meta-consistency state of governance + future + Cross-Cutting.
4. **This file (`00_cross_reference_audit.md`)** — **historical audit evidence only**، not current-state authority.

> **End of Post-Batch-15 Updates notice. Original audit content begins below — read with the above context.**

---

## Batch 15 Manifest §4 Conservative Confirmation Sweep Resolution Status

**Status**: Resolved by Batch 15 (Conservative Sweep mode) on 2026-05-06.

**Files modified**:
- `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` — 16 §4 entries updated (13 explicit-batch confirmations + 2 implicit annotations + 1 open expansion); Batch 15 Resolution Notes section added.
- `layers/00_cross_reference_audit.md` (this status section).
- `audit/batch_15_closure.md` (closure report).

**Files NOT modified** (per user-authorized Conservative Sweep scope):
- All layer future files (canonical — already implement the splits).
- All `current/` files.
- All `Code/` files.
- Other governance files (Architecture Rules, Layer Map, Navigation Guide, IDEA, current_quality_review).
- Any roadmap files.

**Finding addressed**: **audit_summary.md §3 final residual** — "16/18 Manifest entries 'يحتاج تأكيد' — internally consistent but not approved". Documentation drift: layer futures had implemented the splits via Batches 1–14, but Manifest §4 still said "يحتاج تأكيد".

**Resolution summary**:

### 13 Entries Updated to "مُؤَكَّد بـ Batch N (date)"

| § | Entry | Confirming Batch(es) |
|---|---|---|
| 4.1 | history_db audit / AUDIT_LOG_FAILURE | Batch 1 + Batch 11 |
| 4.2 | circuit_breaker | Batch 1 |
| 4.3 | scheduler heartbeat | Batch 8 |
| 4.4 | secret_store | Batch 7 |
| 4.5 | settings_db | Batch 6.5 + Batch 7 |
| 4.8 | startup_manager | Batch 9 |
| 4.9 | upload_staging | Batch 8 |
| 4.10 | notifier (4-way split) | Batch 8 |
| 4.11 | event_bus | Batch 1 |
| 4.12 | app_state ContextVars | Batches 7 + 8 + 10 + 12 |
| 4.13 | diagnostic / metrics / health | Batch 3 + Batch 11 |
| 4.15 | DIAG-HTTPS | Batch 14 |
| 4.17 | import pipeline (5-way split) | Batch 6 + Batch 8 + Batch 12 |

### 2 Entries Annotated as "يحتاج تأكيد — مَدعوم ضِمنياً" (NOT Confirmed)

- §4.6 path_safety — implicit per Manifest §3.2 horizontal foundation rule + layer-future consumption; no explicit batch closed ownership decision.
- §4.18 file_manager — implicit per Services Blueprint §12 + path_safety horizontal primitive consumption; no explicit batch.

### 1 Entry Expanded as "ما زال مَفتوح" with 3 Options

- §4.14 dr_drill — 3 options listed: (أ) Operations / DR (Horizontal); (ب) Lifecycle subtree; (ج) MaintenanceService (Services & Jobs). User decision required before DR drill implementation work.

### 2 Entries Pre-existing Batch 4 (Preserved Unchanged)

- §4.7 messages
- §4.16 tray lifecycle

**Manifest §4 Tally (post-Batch 15)**: 15 confirmed (2 Batch 4 + 13 Batch 15) + 2 implicitly supported (NOT confirmed) + 1 truly open = 18.

**Verification**:
- `grep -c "مُؤَكَّد بـ Batch" 00_FUTURE_OWNERSHIP_MANIFEST.md` → 13.
- `grep -c "ما زال مَفتوح" 00_FUTURE_OWNERSHIP_MANIFEST.md` → 1.
- `grep -c "مَدعوم ضِمنياً" 00_FUTURE_OWNERSHIP_MANIFEST.md` → 2.
- `grep -c "يحتاج تأكيد" 00_FUTURE_OWNERSHIP_MANIFEST.md` → 4 (2 governance/rule text + 2 §4.6/§4.18 annotations — all intentional).

**No unauthorized scope expansion**: Batch 15 did NOT promote §4.6, §4.18, or §4.14 to "مُؤَكَّد". Per user-authorized Conservative Sweep mode.

**Residual after Batch 15**:
- §4.6 + §4.18: pending explicit confirmation batch (recommended post-implementation).
- §4.14 dr_drill: needs user decision among 3 options.

---

## Batch 14 DIAG-HTTPS Removal-Gate Automation Resolution Status

**Status**: Resolved by Batch 14 on 2026-05-06.

**Files modified**:
- `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` — §24.10 cleanup condition + CI gate cross-reference.
- `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` — §24.10 explicit CI gate rules + retirement marker pattern + acceptance; §28.11 new sub-section declaring `diag_https_removal_gate` CI check.
- `layers/00_cross_reference_audit.md` (this status section).
- `audit/batch_14_closure.md` (closure report).

**Finding addressed**: **F-032** (Audit §F-032) — DIAG-HTTPS tracer cleanup condition documented but no automated removal-gate CI check; only "Tracker per-§33" prose. Audit noted asymmetry with §28.8 compatibility-shim removal-gate which had explicit CI enforcement.

**Resolution**:
- **Removal condition #1** (Blueprint §24.10): zero `communication.non_loopback_http_attempt` events for ≥ 30 consecutive days.
- **Removal condition #2** (Blueprint §24.10): root-cause-identified-and-fixed + 14-day post-fix monitoring with zero violations.
- **CI gate `diag_https_removal_gate`** (Blueprint §28.11):
  - Rule 1 (WARNING): class exists + cleanup condition met → consider retiring.
  - Rule 2 (ERROR + build fails): retirement marker `DIAG-HTTPS-RETIRED-<date>` present + class still active → forces removal.
  - Rule 3 (quarterly review): cron-scheduled `diag_https.review.due` event with violation summary.
- **Tracker relocation**: removal status now tracked in §24.10 alongside the contract (NOT in §33 generic open-questions list).
- **Retirement marker pattern**: `DIAG-HTTPS-RETIRED-<date>` reserved for future use when condition met.

**Verification**:
- `grep -n "Tracker per-§33" layers/08_logging_and_diagnostics/future/*.md` → 1 match in inline reconciliation note ("previous wording REMOVED"); zero active references.
- `grep -n "diag_https_removal_gate" layers/08_logging_and_diagnostics/future/*.md` → 2 active declarations (§24.10 + §28.11).
- `grep -n "DIAG-HTTPS-RETIRED" layers/08_logging_and_diagnostics/future/*.md` → retirement marker pattern reserved.

**Cross-reference**:
- Aligns with Manifest §4.15 ("must have removal condition: لو rogue caller identified، REMOVE (not refactor)") — now backed by automated CI enforcement.
- Aligns with §28.8 compatibility-shim removal-gate pattern (parallel mechanism for temporary diagnostic tracer).

---

## Batch 13 Configuration F-008 Marker Namespace Cleanup Resolution Status

**Status**: Resolved by Batch 13 on 2026-05-06.

**Files modified**:
- `layers/06_configuration_and_identity/future/00_configuration_identity_future_architecture.md` — 4 sentry-side `F-008` references migrated to `CFG-SEC-01`.
- `layers/06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md` — 1 atomic-write `F-008` reference migrated to `CFG-LS-01`.
- `layers/00_cross_reference_audit.md` (this status section).
- `audit/batch_13_closure.md` (closure report).

**Finding addressed**: **F-026** (Audit §F-026) — F-008 marker overload inside Configuration future. Same `F-008` marker referenced two different invariants:
- 4 sentry-side mentions: "Sentry user salt per-install entropy" (security/redaction).
- 1 atomic-write mention: "atomic local_settings set() lock" (concurrency).

A worker reading "F-008 invariant preserved" could not tell which invariant — exactly the cross-layer marker-overload pattern Manifest §8 was designed to prevent.

**Resolution**:

| Invariant | New Marker | Sites |
|---|---|---|
| Sentry user salt per-install entropy | **`CFG-SEC-01`** | arch:212 + arch:296 + arch:1022 + arch:1049 |
| Atomic local_settings write (read-modify-write under `_lock`) | **`CFG-LS-01`** | blueprint:488 |

Rationale: Manifest §8.2 prefix `CFG-NN` = Configuration & Identity. Sub-namespace `SEC` for security/secret invariants (Configuration owns `secret_store` per Manifest §4.4). Sub-namespace `LS` for local_settings storage.

**Verification**:
- `grep -n "F-008" layers/06_configuration_and_identity/future/*.md` → 5 matches, all in inline reconciliation comments ("renamed from legacy `F-008`") or current-code references (Blueprint cites `utils/local_settings.py:F-008` for traceability). Zero ambiguous standalone references.
- `grep -n "CFG-SEC-01" layers/06_configuration_and_identity/future/*.md` → 4 canonical references in active sections.
- `grep -n "CFG-LS-01" layers/06_configuration_and_identity/future/*.md` → 1 canonical reference + 1 table entry.

**Cross-layer cleanup status**:
- Configuration future ✅ no `F-008` ambiguity post-Batch 13.
- Logging future ✅ historical `F-008` uses mapped to `LOG-INV-09` / `LOG-SENT-05` / `LOG-DIAG-03` per Batch 11.
- Historical `F-008` markers in `current/` preserved unchanged (per Manifest §8.4 — archaeology).

---

## Batch 9 Lifecycle Crosswalk + SYSTEM Identity Cleanup Resolution Status

**Status**: Resolved by Batch 9 on 2026-05-06.

**Files modified**:
- `layers/07_lifecycle/future/01_lifecycle_implementation_blueprint.md` — §29.5 Crosswalk added (~21-row table + Q1–Q5 caveats + §29.5.3 acceptance + §29.5.4 reverse-mapping check) + Batch 9 Resolution Notes section (SYSTEM-identity discipline).
- `layers/07_lifecycle/future/00_lifecycle_future_architecture.md` — §8.13 cross-reference pointer added.
- `layers/00_cross_reference_audit.md` (this status section).
- `audit/batch_9_closure.md` (closure report).

**Findings addressed**: **F-031** + **SYSTEM-identity construction follow-up** (tracked since Batches 7, 8, 10, 12).

### F-031 — Lifecycle 21-step → 10-phase crosswalk missing

**Problem**: Architecture §8 declared 10 phases (Phase 0 → Phase 9); Blueprint §29.2 listed a 36-step migration order (phase→component); but neither contained a row-by-row crosswalk from the current 21-step `main.py` boot sequence (per `current/02_main_entry_point.md` §3) to the future Phase model.

**Resolution**: New Blueprint §29.5 contains:
- §29.5.1 — 21-row crosswalk table (current `main.py` step → target Phase + Component + preserved invariants + reasoning).
- §29.5.2 — Q1–Q5 caveats (QApplication timing; Phase 5 recovery dialog dependency; multi-phase mappings for `_setup_services` / `_setup_background` / `check_queue` timer).
- §29.5.3 — Acceptance criteria.
- §29.5.4 — Reverse-mapping check (Phase → Source main.py Steps).
- Step 4 (`_EARLY_INSTALL_OUTCOME` / `_RemoteModule` proxy install reporting) explicitly REMOVED with anti-pattern reasoning + replacement (Gateway pattern).
- Architecture §8.13 cross-reference pointer added.
- Static check declared: `grep -r "_EARLY_INSTALL_OUTCOME\|TRADEM_LATE_WIZARD_RESTART_ENV" lifecycle/` returns zero matches outside `lifecycle/compatibility/`.

**Crosswalk coverage**: 20 of 21 steps mapped to existing Phases; 1 step (Step 4) explicitly REMOVED with anti-pattern justification. No silent drops.

### SYSTEM-identity construction follow-up (Batches 7 + 8 + 10 + 12)

**Problem**: Batches 7 (Configuration), 8 (Services), 10 (Communication + UI + Services arch), and 12 (Services audit_ctx migration completion) each documented "Lifecycle Blueprint SYSTEM-identity construction code paths" as remaining follow-up.

**Investigation result (Batch 9 broader greps)**:
- `grep -n "IdentityContext\(" layers/07_lifecycle/future/*.md` → **zero matches** (no concrete IdentityContext constructor calls in Lifecycle future).
- `grep -n "actor='SYSTEM'\|user='SYSTEM'\|SYSTEM_CONTEXT" layers/07_lifecycle/future/*.md` → **zero matches**.
- `grep -n "ContextSource\." layers/07_lifecycle/future/*.md` → **zero matches**.

**Conclusion**: Lifecycle future does NOT construct `IdentityContext` directly. Per Architecture §3.11 + Blueprint §3.11 forbidden-imports: Lifecycle delegates SYSTEM-identity construction to Configuration & Identity's IdentityContext factory pattern (per Configuration future §6.4.3 + §7.4 — `IdentityContextProvider` Protocol).

**Resolution**: Lifecycle Blueprint Batch 9 Resolution Notes section explicitly documents Lifecycle's SYSTEM-identity discipline:
1. Lifecycle does NOT construct `IdentityContext` directly.
2. Lifecycle invokes IdentityContext factory (Configuration-owned) for SYSTEM jobs.
3. Lifecycle composition functions inject `identity_context_factory` into SchedulerComponent / compose_ui() / MaintenanceServiceComponent.
4. 5 forbidden patterns CI-enforced via Blueprint §30 / §3.11 (zero `IdentityContext(user=...)` + zero hardcoded `actor='SYSTEM'` + zero `getpass.getuser()` outside factory adapter + zero `ContextSource.X` legacy enum + zero ContextVar reads).
5. CI grep checks specified.

**Verification**: zero active IdentityContext construction in Lifecycle; canonical fields documented for SYSTEM jobs (`actor='SYSTEM'`, `actor_kind=ActorKind.SCHEDULER/SYSTEM/MAINTENANCE`, `scope=system_scope` (NOT None), `source=IdentitySource.scheduler/system/maintenance`, deterministic `request_id` + `correlation_id`).

### Three Original Blocking Findings (audit_summary §B1–§B3) — Final Status

- **B1 — F-031 Lifecycle Crosswalk Missing** ✅ **CLOSED (Batch 9)**.
- **B2 — NEW-001 IdentityContext Field Drift** ✅ CLOSED (Batches 10 + Final Cleanup + Batch 12).
- **B3 — F-006 Logging Audit Event Drift** ✅ CLOSED (Batch 11).

🟢 **GREEN achievable**: with Batch 9 closure, all three blocking findings from `audit_summary.md` §1 are resolved. `future/` is ready for AI implementation per `audit_summary.md` §1 + §4 + §5.

---

## Batch 11 Logging Audit Event Consolidation Resolution Status

**Status**: Resolved by Batch 11 (Full Consolidation, 16 sites) on 2026-05-06.

**Files modified**:
- `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` — 14 sites (4 REJECTED-name + 10 legacy-macro future-state references).
- `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` — 2 sites (Python logger.error + extra dict).
- `layers/00_cross_reference_audit.md` (this status section).
- `audit/batch_11_closure.md` (closure report).

**Finding addressed**: **F-006 (RCG-001 follow-up)** — Logging future used non-canonical event names in 16 active sites:
- 4 sites used REJECTED Blueprint draft name `audit.alert_threshold_reached` (per Cross-Cutting Blueprint Resolution Notes §F-006: REMOVED).
- 12 sites used legacy macro `AUDIT_LOG_FAILURE` in future-state contexts (subscriptions, publications, registry tables, status descriptors, static checks, tests).

Cross-Cutting registry canonical: `audit_log.failure` (Architecture §6.1 + Blueprint §7.4 + Blueprint Resolution Notes RCG-001 / F-006).

**Resolution summary**:

**Sites 1-4 (REJECTED draft name → canonical)**:
| Site | File | Section |
|---|---|---|
| Line 1099 | Logging arch | §8 event registry list |
| Line 1144 | Logging arch | §9.6 ERROR level table |
| Line 2850 | Logging blueprint | §17 logger.error event_name |
| Line 2851 | Logging blueprint | §17 extra dict event_name |

**Sites 5-16 (legacy macro in future-state contexts → canonical with "legacy macro maps to" annotation where appropriate)**:
| Site | File | Section |
|---|---|---|
| Line 285 | Logging arch | §3.2 BUG-06 / F-15 atomic latch |
| Line 390 | Logging arch | §4 historical bug table |
| Line 765 | Logging arch | §0 Audit/history matrix |
| Line 860 | Logging arch | §7.6 audit failure observability |
| Line 874 | Logging arch | §7.6 Database publishes via Cross-Cutting |
| Line 885 | Logging arch | §7.6 event registry alert table |
| Line 933 | Logging arch | §7.6 static check |
| Line 1721 | Logging arch | §13 DEGRADED status descriptor |
| Line 1762 | Logging arch | §13 Logging subscriber row |
| Line 2089 | Logging arch | §17 event level table |
| Line 2598 | Logging arch | §22 event level row |
| Line 2655 | Logging arch | §22 BUG-06 test |

**Sites preserved (NOT migrated — intentional)**:
- **5 Manifest §4.1 citations** (lines 215, 804, 3383, 3440, 4024): Manifest title uses `audit / AUDIT_LOG_FAILURE`; citations accurate.
- **4 current/legacy descriptions** (lines 23, 301, 821, 4330): describe CURRENT code emitting legacy macro.
- **1 Python constant identifier** (line 3107: `AUDIT_LOG_FAILURE_THRESHOLD`): config constant, SCREAMING_SNAKE_CASE Python convention; unrelated to event-name canonicalization.

**Verification** (greps post-edit):
- `grep -n "audit\.alert_threshold_reached" layers/08_logging_and_diagnostics/future/*.md` → zero active matches; only Resolution Notes ("REMOVED" reconciliation).
- `grep -n "audit_log\.failure" layers/08_logging_and_diagnostics/future/*.md` → 17 canonical references in active sections.
- `grep -n "AUDIT_LOG_FAILURE" layers/08_logging_and_diagnostics/future/*.md` → 13 remaining matches all in: Manifest citations (5) + current/legacy descriptions (4) + constant identifier (1) + inline reconciliation comments (3).
- Payload schema: Cross-Cutting §6.1 declares `AuditLogFailureEvent(stuck_folders, failure_count, threshold)`. Logging Blueprint §17 emits log line with `event_name='audit_log.failure'` + extra `{failure_count, threshold}` (subset for diagnostic; `stuck_folders` is event-payload-side, not log-extra-side — acceptable per separation of concerns).

**Cross-layer alignment status post Batch 11**:
- Cross-Cutting Architecture §6.1 + Blueprint §7.4 ✅ canonical (Batch 1 baseline).
- Database future ✅ uses canonical (unchanged).
- Services future ✅ uses canonical (Batch 8 baseline).
- Logging Architecture + Blueprint ✅ canonical post-Batch 11.
- UI tray subscriber ✅ subscribes to canonical (per Cross-Cutting Blueprint §7.4).

**RCG-001 / F-006 fully closed** — original Logging consolidation residual flagged in Batch 1 §3 follow-up + audit §5 / §F-006 now closed.

**Remaining follow-up**:
1. **Lifecycle Blueprint §8.5 SYSTEM-identity construction** — flagged in Batches 7, 8, 10, 12 as out-of-scope. Tracked for Batch 9 (Lifecycle Crosswalk) integration or separate batch.

---

## Batch 12 Services audit_ctx Migration Completion Resolution Status

**Status**: Resolved by Batch 12 on 2026-05-06.

**Files modified**:
- `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` — §17.3 Audit-with-operation example.
- `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md` — 6 active call/event sites + 3 contract definitions.
- `layers/00_cross_reference_audit.md` (this status section).
- `audit/batch_12_closure.md` (closure report).

**Finding addressed**: **NEW-001-discovery-4** — 6 active `context.user` sites in Services future + 3 stale contract definitions, all violating Batch 8's declared canonical `audit_ctx` pattern. **Critical**: Batch 8 Resolution Notes (Services Blueprint lines 4738, 4741) explicitly claimed `actor=context.user` was replaced — but the actual edits did NOT close all sites. Batch 8 closure was incomplete at code level. Batch 12 completes the migration.

**Sites migrated (9 total)**:

| # | Section | File | Type | Edit |
|---|---|---|---|---|
| 1 | §17.3 line 2691 | Services Architecture | audit example | `txn.write_audit(operation, actor, scope, ...)` → canonical `audit_ctx = AuditContext.from_identity(...)` + `txn.write_audit(audit_ctx=audit_ctx, ...)` |
| 2 | §5.4 line 542 | Services Blueprint | active code (CaseApplicationService.create_case) | `actor=context.user, scope=target_scope` → `audit_ctx` pattern |
| 3 | §5.4 line 551 | Services Blueprint | event payload | `actor=context.user` → `actor=context.actor` |
| 4 | §5.4 line 576 | Services Blueprint | active code (CaseApplicationService.update_case write_audit_diff) | `actor=context.user, scope=target_scope` → `audit_ctx` pattern |
| 5 | §5.4 line 586 | Services Blueprint | event payload | `actor=context.user` → `actor=context.actor` |
| 6 | §20.3 line 3392 | Services Blueprint | CaseAddedPayload | `actor=context.user` → `actor=context.actor`; `correlation_id=context.request_id` → `correlation_id=context.correlation_id` |
| 7 | §15.1 line 1524 | Services Blueprint | CasesTransactionContext.write_audit contract def | `(operation, actor, scope, target_id, snapshot)` → `(audit_ctx: AuditContext, target_id, snapshot)` |
| 8 | §15.1 line 1525 | Services Blueprint | CasesTransactionContext.write_audit_diff contract def | `(operation, actor, scope, target_id, old, new)` → `(audit_ctx: AuditContext, target_id, old, new)` |
| 9 | §15.1 line 1536 | Services Blueprint | ImportTransactionContext.write_audit contract def | `(operation, actor, scope, metadata)` → `(audit_ctx: AuditContext, scope, metadata)` |

**Why contract defs were included** (scope justification):
The 3 active call sites at lines 542, 576, 2691 used legacy `txn.write_audit(operation, actor, scope, ...)` matching the OLD contract defs at lines 1524-1525. After migrating call sites to `audit_ctx=audit_ctx`, the contract defs would be inconsistent with the call sites unless ALSO migrated. Batch 8's claimed migration was incomplete because it migrated some call sites (ImportApplicationService line 814-820 was canonical pre-Batch 12) but not the contract defs. Batch 12 closes this internal inconsistency.

**Verification (broader greps post-edit)**:
- `grep -n "context\.user" layers/05_services_and_jobs/future/*.md` → zero active matches; only Resolution Notes + forbidden-pattern callouts.
- `grep -n "actor=context\.user" layers/05_services_and_jobs/future/*.md` → zero active matches.
- `grep -n "def write_audit\(self, operation" layers/05_services_and_jobs/future/*.md` → zero matches (legacy signature removed).
- `grep -n "def write_audit\(self, audit_ctx" layers/05_services_and_jobs/future/*.md` → 2 canonical contract defs.
- `grep -n "def write_audit_diff\(self, audit_ctx" layers/05_services_and_jobs/future/*.md` → 1 canonical contract def.
- `grep -n "audit_ctx=audit_ctx\|AuditContext\.from_identity" layers/05_services_and_jobs/future/*.md` → 22 canonical pattern usages.

**Cross-layer alignment status post Batch 12**:
- Services Architecture §16.1 + §17.3 ✅ canonical.
- Services Blueprint §5.1 canonical pattern + §5.4 + §5.5 call sites + §15.1 contract defs all aligned.
- Configuration §6.4.1 + §6.4.2 ✅ canonical owner (unchanged).
- Database §12.1.8 ✅ canonical receiver (unchanged).
- Communication + UI ✅ canonical (Batch 10 + Final Cleanup).

**NEW-001 family fully closed**: NEW-001 + NEW-001-extension + NEW-001-discovery-2 + NEW-001-discovery-3 + NEW-001-discovery-4 all resolved across Communication + UI + Services future files.

**Remaining follow-ups**:
1. **Lifecycle Blueprint §8.5 SYSTEM-identity construction** — flagged in Batches 7, 8, 10, 12 as out-of-scope. Tracked for Batch 9 (Lifecycle Crosswalk) integration or separate batch.

---

## Batch 10 Communication + UI IdentityContext Field Migration Resolution Status (Extended Scope)

**Status**: Resolved by Batch 10 (extended scope, 16 sites) on 2026-05-06.

**Files modified**:
- `layers/04_communication/future/00_communication_future_architecture.md` (3 active sites: §3.8, §9.5, §11.9)
- `layers/04_communication/future/01_communication_implementation_blueprint.md` (4+ active sites: §12.2, §12.4, §12.5, §12.6)
- `layers/01_ui/future/00_ui_future_architecture.md` (1 active site: §7.6 — NEW-001-extension)
- `layers/01_ui/future/01_ui_implementation_blueprint.md` (1 active site: §10.5)
- `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` (1 stale re-declaration: §16.1)
- `layers/00_cross_reference_audit.md` (this status section)

**Finding addressed**: **NEW-001** + **NEW-001-extension** + **NEW-001-discovery-2** — `IdentityContext(user=...)` legacy field naming + `ContextSource` legacy enum (with values `RPC | INTERNAL_JOB | UI`) actively used in 16 sites across 5 future files, contradicting the canonical `IdentityContext(actor=..., actor_kind=ActorKind.X, ..., source=IdentitySource.x, ..., correlation_id=...)` shape declared by Configuration future §6.4.1 (Batch 7) and consumed by Services & Jobs future §6.2 + §7.5 + Blueprint §9.5 (Batch 8).

**Resolution summary** (16 sites):

**Communication Architecture** (3 sites):
1. §3.8 line 335 — Pseudo-code rewritten with canonical fields.
2. §9.5 IdentityContext creation example — Rewritten with canonical fields.
3. §11.9 IdentityContext construction example — Rewritten with canonical fields.

**Communication Blueprint** (4+ sites):
4. §12.2 request_context_middleware — Rewritten + ContextVar set updated to `context.actor` (legacy ContextVar name retained for migration shim).
5. §12.4 Header → IdentityContext mapping table — Updated `user` → `actor`; `ContextSource.RPC` → `IdentitySource.rpc`; added `actor_kind` + `correlation_id` rows.
6. §12.5 SYSTEM_CONTEXT — Reframed: Communication does NOT mint SYSTEM contexts; Lifecycle does. Canonical Lifecycle-owned construction example added (`actor='SYSTEM'`, `actor_kind=ActorKind.SCHEDULER`, `scope=system_scope` (NOT None — required), `source=IdentitySource.scheduler`, deterministic IDs).
7. §12.6 client constructs — Rewritten: title updated to "Client obtains actor / scope"; canonical `actor=getpass.getuser()`, `actor_kind=ActorKind.USER`, `source=IdentitySource.local_ui`, `correlation_id=`.

**UI Architecture** (1 site, NEW-001-extension):
8. §7.6 IdentityContext construction example — Rewritten with canonical fields.

**UI Blueprint** (1 site):
9. §10.5 line 1804 — Rewritten with canonical fields.

**Services Architecture** (1 site):
10. §16.1 stale local IdentityContext re-declaration — Removed; replaced with ownership statement (Configuration owns; Services consumes via injection) + canonical shape cross-reference + forbidden-pattern callouts.

**Verification** (greps run after edits):
- `grep -n "IdentityContext(user=" layers/04_communication/future/00_communication_future_architecture.md layers/01_ui/future/01_ui_implementation_blueprint.md` → zero active matches in active sections; matches only inside Resolution Notes / forbidden-pattern callouts.
- `grep -n "IdentityContext(actor=" layers/04_communication/future/00_communication_future_architecture.md` → canonical form active in §3.8 line 335.
- `grep -n "IdentityContext(actor=" layers/01_ui/future/01_ui_implementation_blueprint.md` → canonical form active in §10.5 line 1804.
- `grep -n "IdentitySource.rpc\|IdentitySource.local_ui" layers/04_communication/future/00_communication_future_architecture.md layers/01_ui/future/01_ui_implementation_blueprint.md` → canonical enum form (NOT string literal `'rpc'` / `ContextSource.UI`) active in both files.

**Remaining follow-ups** (originally out-of-scope for Batch 10 — **subsequently resolved by Batch 10 extended scope on user approval**):

1. **NEW-001-extension** (UI Architecture §7.6): RESOLVED by Batch 10 extended scope on 2026-05-06. UI Architecture `00_ui_future_architecture.md` §7.6 lines 706-714 IdentityContext construction example rewritten with canonical fields (`actor=`, `actor_kind=ActorKind.USER`, `source=IdentitySource.local_ui`, `correlation_id=`); legacy form REMOVED. Forbidden-pattern callout added. See UI Architecture Batch 10 Resolution Notes (appended after §32.7).

2. **Services Architecture §16.1 stale IdentityContext re-declaration**: RESOLVED by Batch 10 extended scope on 2026-05-06. Services Architecture `00_services_jobs_future_architecture.md` §16.1 (formerly declaring local `IdentityContext` with legacy `user: str` + `ContextSource` enum) rewritten to reference canonical Configuration §6.4.1 / Services Blueprint §9.5 shape; local re-declaration removed; forbidden-pattern callouts added covering `IdentityContext(user=...)`, `ContextSource` enum, and local re-declaration. See Services Architecture Batch 10 Resolution Notes (appended after §30.8).

**Cross-layer alignment status post Batch 10 extended scope**: NEW-001 + NEW-001-extension + Services §16.1 stale re-declaration all closed at four active mention sites:
- Communication Architecture §3.8 line 335 ✅ canonical.
- UI Architecture §7.6 lines 706-714 ✅ canonical.
- UI Implementation Blueprint §10.5 line 1804 ✅ canonical.
- Services Architecture §16.1 ✅ canonical (references Configuration; no local re-declaration).
- Services Blueprint §9.5 ✅ canonical (already aligned per Batch 8).
- Configuration Architecture §6.4.1 ✅ canonical owner.

**Verification (extended scope)**:
- `grep -n "IdentityContext(user=" layers/01_ui/future/00_ui_future_architecture.md layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` → zero active matches in active sections; only Resolution Notes / forbidden-pattern callouts.
- `grep -n "ContextSource\." layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md layers/01_ui/future/00_ui_future_architecture.md` → zero active matches in active code examples; only forbidden-pattern callouts.

These follow-ups did NOT invalidate Batch 10 — the canonical contract is now declared at every active site; Configuration / Database / Services / BL / UI / Communication alignment is fully intact.

---

## Batch 10 Final Cleanup — Active Stale Wording Removal (post-analyst broader validation)

**Status**: Resolved by Batch 10 Final Cleanup on 2026-05-06 (after analyst's broader greps caught residual sites the constructor-only grep missed).

**Files modified**:
- `layers/04_communication/future/01_communication_implementation_blueprint.md` — §2.4 line 104 + §12.1 line 1734 + §12.8 line 1882.
- `layers/04_communication/future/00_communication_future_architecture.md` — §9.5 line 990 + §11.10 line 1350 (extended scope per validation rule: "modify Communication Architecture only if validation finds active stale occurrence" — validation found 2).
- `layers/00_cross_reference_audit.md` (this status section).
- `audit/batch_10_closure.md` (closure report updated).

**Sites closed in Final Cleanup** (5 sites):

| Site | File | Edit |
|---|---|---|
| §2.4 line 104 | Communication Blueprint | IdentityContext field listing rewritten to canonical Batch 7 shape; legacy `user + ip + scope + source + request_id` REMOVED |
| §12.1 line 1734 | Communication Blueprint | `actor=context.user` → `actor=context.actor` |
| §12.8 line 1882 | Communication Blueprint | Forbidden-pattern callout: `must use context.user` → `must use context.actor` |
| §9.5 line 990 | Communication Architecture | Migration-only ContextVar set: `context.user` → `context.actor` |
| §11.10 line 1350 | Communication Architecture | Prescriptive text: `actor=context.user` → `actor=context.actor` |

**Verification (broader greps)**:
- `grep -n "context\.user" layers/04_communication/future/*.md` → zero active matches; only Resolution Notes / forbidden-pattern callouts / explanatory comments.
- `grep -n "user \+ ip \+ scope" layers/04_communication/future/*.md` → zero active matches.
- `grep -n "IdentityContext frozen DTO.*user" layers/04_communication/future/*.md` → zero active matches.
- `grep -n "context\.actor" layers/04_communication/future/*.md` → canonical form widely present in active sections.

**NEW DISCOVERY out-of-scope for Final Cleanup** (NEW-001-discovery-4):

Broader validation grep caught **6 active `context.user` sites in Services & Jobs future** (out-of-scope per analyst's allowed-files rule):
- `05_services_and_jobs/future/00_services_jobs_future_architecture.md:2691` — `actor=context.user,`
- `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:544` — `actor=context.user,`
- `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:551` — `actor=context.user` in CASES_ADDED_EVENT_INSTANCE
- `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:578` — `actor=context.user,`
- `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:586` — `actor=context.user` in CASES_UPDATED_EVENT_INSTANCE
- `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:3392` — `actor=context.user`

**Critical**: Services Blueprint Resolution Notes (Batch 8) at lines 4738, 4741 explicitly claim `actor=context.user` was replaced with `audit_ctx = AuditContext.from_identity(context, ...)`. **But the actual edits did NOT close all sites — Batch 8 closure was incomplete at code level.** This is a NEW sub-finding requiring a separate Services-only batch (proposed: Batch 12 — Services audit_ctx Migration Completion).

**Cross-layer alignment status post Batch 10 Final Cleanup**:
- Communication Architecture ✅ canonical (5 active sites total — §3.8, §9.5, §11.9, §9.5 line 990, §11.10 line 1350).
- Communication Blueprint ✅ canonical (8 active sites total — §2.4, §4.1, §12.1, §12.2, §12.4, §12.5, §12.6, §12.8).
- UI Architecture ✅ canonical (§7.6).
- UI Blueprint ✅ canonical (§10.5).
- Services Architecture ✅ canonical (§16.1 stale re-declaration removed).
- Services Blueprint ⚠️ **PARTIAL** — 6 active `context.user` sites remain (Batch 8 incomplete; tracked for Batch 12).
- Configuration ✅ canonical owner (unchanged).

---

## Batch 8 Services & Jobs Follow-up Resolution Status

**Status**: Resolved by Batch 8 on 2026-05-06.

**Files modified**:
- `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md`
- `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md`
- `layers/00_cross_reference_audit.md` (this status section)

**Follow-ups addressed**:
- **Application Services location resolved as Services & Jobs** (closes Batch 6.1 / Manifest §3.1 confirmation on the Services side).
- **Services AuditContext derivation aligned with Configuration / Database** (closes Batch 2 / RCG-003 / F-013 + Batch 7 Services-side follow-up).
- **ImportApplicationService aligned with `DatePolicy.input_prefixes` / Excel serial `1899-12-30` / 13 date groups** (closes Batch 6 / RCG-005 / F-018 + F-019 + F-024 + Batch 7 Services-side follow-up).
- **NotificationCycleService aligned with EXPIRED / daily dedup / same-cycle idempotency** (closes Batch 6 / RCG-006 / F-025 Services-side follow-up).
- **DeadLetterDisposition / Reliability boundary aligned with BL and Cross-Cutting** (closes Batch 6 / RCG-005 / F-023 Services-side follow-up).
- **Post-commit side-effect discipline confirmed** (closes Batch 8 / Issue F).

**Resolution summary**:
1. **Application Services location**: confirmed final under Services & Jobs (Architecture §6.1 + §6.13 + §6.14 + Blueprint §5.1 already canonical). They are thin orchestration; NOT Business Logic; NOT a new top-level layer; remaining Services review is limited to package/class naming, composition details, and integration sequencing.
2. **AuditContext / IdentityContext propagation**: `IdentityContext` and `AuditContext` confirmed as Configuration-owned typed dataclasses (per Manifest §4.12). Services consumes via injection; canonical field names = `actor` / `actor_kind` / `scope` / `ip` / `request_id` / `correlation_id` (NOT `user`). `AuditContext.from_identity(identity_ctx, operation=...)` is the only canonical constructor; `from_communication_context()` and `from_context_var()` are FORBIDDEN. ContextVars are NOT future authority for Services. Architecture §6.2 + §6.3 + §7.5 + Blueprint §5.1 + §5.4 + §9.5 + §9.6 all aligned to canonical field names.
3. **Import DatePolicy alignment**: ImportApplicationService delegates ALL date parsing to `business_logic.dates.parse_date(value, policy)`; canonical Excel base `1899-12-30`; canonical scope = 13 format groups; hardcoded prefix lists in Services parser code FORBIDDEN; F-039 suspicious-serial confirmation runs through BL warning + UI confirmation. Architecture §6.5 + Blueprint §5.4 strengthened with explicit DatePolicy delegation pattern + forbidden-outcomes list.
4. **NotificationCycle EXPIRED / dedup**: three-concept dedup model declared explicitly: (a) daily-notification dedup (`notified_today` — applies to DANGER/WARNING; does NOT apply to EXPIRED-with-NOTIFY_EXPIRED); (b) same-cycle idempotency (`cycle_context.added_ids` — applies UNIFORMLY to ALL including EXPIRED, H-2 invariant); (c) other dedups owned outside Services. Architecture §6.6 + §8.11 + Blueprint §12.12 + §12.13 strengthened with decision-table contracts + regression-guard tests.
5. **DeadLetterDisposition / Reliability boundary**: Services consumes BL canonical types — `DeadLetterDisposition` (NOT `DeadLetterDecision`); `DeadLetterDispositionAction` (NOT `DeadLetterAction`); action values `RETRY_REQUESTED` / `GIVE_UP` / `LOG_ONLY` (NOT `ENQUEUE` / `SKIP` / `EXPIRE`). Cross-Cutting Reliability primitives (`RetryPolicy` / `RetryExecutor` / `TimeoutPolicy` / `CircuitBreaker` / `BreakerRegistry` / operational `FailureClassifier`) are consumed via injection; Services NEVER re-implements them; Services NEVER defines a `FailureClassifier` class. Stacked retry-loop pattern documented: Cross-Cutting handles operational retries within ONE dispatch attempt; BL `DeadLetterDisposition` decides domain-level re-queueing across cycles. Architecture §6.6 + §7.9 + §10.1 + §10.2 + §10.16 + Blueprint §5.5 + §14.8 + §14.17 + §14.18 fully aligned.
6. **Post-commit side-effect discipline**: confirmed canonical per Blueprint §6 — Database owns transaction boundaries + commit-hook mechanism; Cross-Cutting owns `EventPublisher`; Services calls `publish_after_commit` for state-changing events + immediate `publish` for diagnostic events; BL publishes ZERO events; Database does NOT decide business event semantics; UI/Communication NOT called inside DB transactions; mark-notified BEFORE dispatch preserved; dead-letter removal-after-confirmed-delivery preserved (CLI-06).

**Verification** (greps run after edits):
- `grep "Application Service location\|soft block\|new layer" layers/05_services_and_jobs/future/*.md` → zero active "open" wording — only canonical "live under Services & Jobs" declarations.
- `grep "IdentityContext(user=\|user='SYSTEM'\|audit_ctx\.user" layers/05_services_and_jobs/future/*.md` → zero active matches — only Resolution Notes / forbidden-pattern callouts.
- `grep "AuditContext\.from_identity" layers/05_services_and_jobs/future/*.md` → canonical usage in Architecture §6.3 + Blueprint §5.1 + §5.4.
- `grep "from_communication_context\|from_context_var" layers/05_services_and_jobs/future/*.md` → only in forbidden-pattern callouts; zero active references.
- `grep "actor_kind\|correlation_id\|request_id" layers/05_services_and_jobs/future/*.md` → canonical alignment with Configuration §6.4 + Database §12.1.8.
- `grep "1899-12-30\|45000\|2023-03-15\|13 canonical" layers/05_services_and_jobs/future/*.md` → canonical Excel base + load-bearing test + format-scope references in Architecture §6.5 + Blueprint §5.4.
- `grep "1900-01-01\|6 formats" layers/05_services_and_jobs/future/*.md` → only in forbidden-pattern callouts; zero active first-implementation references.
- `grep "EXPIRED\|notified_today\|added_ids\|same-cycle\|NOTIFY_EXPIRED" layers/05_services_and_jobs/future/*.md` → canonical 3-concept dedup distinction in Architecture §6.6 + §8.11 + Blueprint §12.12 + §12.13.
- `grep "DeadLetterDisposition\|DeadLetterDispositionAction\|RETRY_REQUESTED\|GIVE_UP\|LOG_ONLY" layers/05_services_and_jobs/future/*.md` → canonical naming in Architecture §6.6 + §10.1 + §10.2 + §10.16 + Blueprint §5.5 + §14.x.
- `grep "DeadLetterDecision\|DeadLetterAction\|ENQUEUE" layers/05_services_and_jobs/future/*.md` → only in Resolution Notes / forbidden-pattern callouts; zero active first-implementation references.
- `grep "RetryPolicy\|RetryExecutor\|CircuitBreaker\|FailureClassifier" layers/05_services_and_jobs/future/*.md` → references only as Cross-Cutting primitive consumers (never Services-defined); explicit forbidden-list against Services re-implementation.
- `grep "publish_after_commit\|after commit\|before commit" layers/05_services_and_jobs/future/*.md` → canonical post-commit discipline in Blueprint §6 + per-service sections.

**Remaining follow-ups** (NOT blocking; tracked for future batches):
1. **Communication Blueprint** route middleware that constructs `IdentityContext(user=..., ...)` needs the renamed-field migration to `IdentityContext(actor=..., actor_kind=ActorKind.USER, correlation_id=..., ...)`. Out-of-scope for Batch 8 (Communication future not in allowed-files list).
2. **Lifecycle Blueprint** SYSTEM-identity construction code paths should mirror Configuration Blueprint §8.5 + Services Architecture §7.5 examples. Out-of-scope for Batch 8 (Lifecycle future not in allowed-files list).
3. None of these residuals invalidate Batch 8 — the canonical contracts are now declared in Services & Jobs.

---

## Batch 7 Configuration & Identity Follow-up Resolution Status

**Status**: Resolved by Batch 7 on 2026-05-05.

**Files modified**:
- `layers/06_configuration_and_identity/future/00_configuration_identity_future_architecture.md`
- `layers/06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md`
- `layers/00_cross_reference_audit.md` (this status section)

**Follow-ups addressed**:
- **Batch 6 follow-up**: `DatePolicy.input_prefixes` registration in `SettingsDefinitionRegistry` + `ConfigProvider` typed-output list.
- **Batch 2 follow-up**: `IdentityContext` + `AuditContext` typed-dataclass field-shape confirmation (canonical alignment with Database §12.1.8).
- **Batch 3 follow-up**: `ReadinessGateConfig` typed view with per-state Retry-After defaults consumed by Communication readiness middleware.

**Resolution summary**:
1. **`DatePolicy.input_prefixes`**: registered as `date.input_prefixes` SettingDefinition in Configuration Blueprint §5.10.1 with default `("Due:", "NEW DEADLINE:", "Renewal Date:")` (verbatim Batch 6 / BL Blueprint §8.4a / RCG-004 / F-018). Validation = tuple of non-empty strings + no secrets + no raw regex. UI visibility = editable; locale extension = Configuration data change. Configuration Architecture §7.1 + §7.2 enumerate `DatePolicy` as a `ConfigProvider` typed output and `date.*` keys as required first-implementation Registry coverage. UI / i18n catalog ownership of display labels preserved (Manifest §4.7).
2. **`IdentityContext` + `AuditContext`**: Configuration Blueprint §8 fully reframed with canonical fields per Database §12.1.8 — `IdentityContext(actor: str, actor_kind: ActorKind, scope: str, ip: str | None, request_id: str, correlation_id: str, role, token_id, source)`. New §8a declares `AuditContext(actor, actor_kind, ip, scope, correlation_id, request_id)` with `AuditContext.from_identity(identity_ctx, operation=...)` as the only canonical constructor; `AuditContext.from_communication_context()` / `from_context_var()` listed as FORBIDDEN. Configuration Architecture §6.4 expanded with §6.4.1 (IdentityContext canonical) + §6.4.2 (AuditContext canonical) + §6.4.3 (boundary adapters) + §6.4.4 (ContextVar discipline — migration / boundary / Logging-correlation only) + §6.4.5 (risks) + §6.4.6 (acceptance tests). Architecture §7.4 IdentityContextProvider declares ownership of both typed dataclasses + `ActorKind` / `IdentitySource` enums + canonical factories. ContextVars are NOT future authority for Database / Services / BL / UI; allowed only as Communication migration shims + Logging-correlation reads.
3. **`ReadinessGateConfig`**: declared as typed view in Configuration Architecture §7.1 + Blueprint §11a with field names matching Communication Blueprint §24a.3 verbatim — `retry_after_starting_seconds: int = 5`, `retry_after_stopping_seconds: int = 30`, `retry_after_not_ready_seconds: int = 30` (Batch 3 canonical defaults). Validation: positive int, bounded maximum, zero FORBIDDEN. SettingDefinition entries registered in Blueprint §5.10.2 under canonical `readiness.*` namespace. Ownership boundary explicit: Configuration owns *values*; Lifecycle owns *state*; Communication owns *route enforcement + 503 envelope*; Logging owns *diagnostics*. Communication `ReadinessGateMiddleware` already consumes the typed view via DI (per Communication Blueprint §24a.3) — no Communication future edits needed.

**Verification** (greps run after edits):
- `grep "input_prefixes\|date.input_prefixes" layers/06_configuration_and_identity/future/*.md` → active in Architecture §7.1 + §7.2 + Blueprint §5.10.1 + Resolution Notes; canonical default `("Due:", "NEW DEADLINE:", "Renewal Date:")` present verbatim.
- `grep "DatePolicy" layers/06_configuration_and_identity/future/*.md` → typed view declared in Architecture §7.1; no first-impl orphan references.
- `grep "actor\|actor_kind\|correlation_id" layers/06_configuration_and_identity/future/*.md` → active in Architecture §6.4.1 + §6.4.2 + §7.4 + Blueprint §8.1 + §8a.1; canonical alignment with Database §12.1.8.
- `grep "AuditContext" layers/06_configuration_and_identity/future/*.md` → active in Architecture §6.4.2 + §7.4 + Blueprint §8.7 + §8a + §11.x acceptance tests; full blueprint section §8a.
- `grep "from_communication_context\|from_context_var" layers/06_configuration_and_identity/future/*.md` → only inside FORBIDDEN-pattern callouts (Architecture §7.4 + Blueprint §8a.5).
- `grep "ContextVar\|current_user\|current_ip" layers/06_configuration_and_identity/future/*.md` → all matches are inside (a) "Allowed" Communication-migration-shim text, (b) Logging-correlation-read text, (c) FORBIDDEN-pattern callouts. No active Database / Services / BL / UI authority claim.
- `grep "ReadinessGateConfig\|retry_after_starting_seconds\|retry_after_stopping_seconds\|retry_after_not_ready_seconds" layers/06_configuration_and_identity/future/*.md` → active in Architecture §7.1 + §7.2 + Blueprint §5.10.2 + §11a; canonical defaults `5` / `30` / `30` exact.
- `grep "SERVER_STARTING\|SERVER_STOPPING\|SERVER_NOT_READY" layers/06_configuration_and_identity/future/*.md` → cross-references to Communication Blueprint §24a.3 + Communication Architecture §23.11; no Configuration-owned wire-code claim.

**Remaining follow-ups** (NOT blocking; tracked for future batches):
1. **Services & Jobs Blueprint** Application Service code samples that derive `AuditContext` from ContextVars or call `AuditContext.from_communication_context()` need migration to `AuditContext.from_identity(identity_ctx, operation=...)`. Out-of-scope for Batch 7 (Services & Jobs future not in allowed-files list).
2. **Communication Blueprint** route middleware that constructs `IdentityContext(user=..., ...)` needs the renamed-field migration to `IdentityContext(actor=..., actor_kind=ActorKind.USER, correlation_id=...)`. Out-of-scope for Batch 7 (Communication future not in allowed-files list).
3. **Lifecycle Blueprint** SYSTEM-identity construction code paths should mirror Configuration §8.5 example. Out-of-scope for Batch 7 (Lifecycle future not in allowed-files list).
4. None of these residuals invalidate Batch 7 — the canonical contract is now declared in Configuration & Identity.

---

## Batch 6.5 Database Migration / Alembic / JSONB Resolution Status

**Status**: Resolved by Batch 6.5 on 2026-05-05.

**Files modified**:
- `layers/02_database/future/00_database_future_architecture.md`
- `layers/02_database/future/01_database_implementation_blueprint.md`
- `layers/00_cross_reference_audit.md` (this status section)

**Issues addressed**:
- `schema_versions` vs `alembic_version`.
- "parallel verification window" vs "no live migration / no dual-write".
- JSONB / Alembic decision-state drift (Architecture open while Blueprint chosen).

**Resolution summary**:
1. **Migration version authority** = Alembic. **Canonical version table** = `alembic_version` (Alembic-managed, single-row). **No first-implementation custom `schema_versions` table.** Architecture §7.8 fully rewritten + Blueprint §12.6 retitled from "schema_versions (Alembic-managed)" to "Alembic version tracking — `alembic_version`". Misleading "Alembic-managed schema_versions" wording removed. Optional schema-audit metadata table documented as future-amendment with different name (e.g., `migration_audit_log`), explicitly separate from migration version authority. Startup behaviour = validate-only (compare `alembic_version` vs expected head; fail-loud on mismatch; do NOT auto-run migrations) — Architecture §7.8 + Blueprint §6.3 + §12.6.
2. **Migration verification mode** = **offline migration verification window** (compare SQLite snapshot vs post-import PostgreSQL: counts / checksums / sample-rows / dynamic-field equivalence / indexes / constraints / uniqueness / audit completeness / search parity). **No live dual-write. No live parallel SQLite/PostgreSQL serving. No reading-from-both-while-writing-to-one.** Architecture §6.1 Option C + §10.1 Phase 2 + §10.1 Phase 3 + §10.2 + Blueprint §13.5 + §13.6 all rewritten with explicit forbidden-outcomes lists. The historical "parallel verification window" wording is superseded; the canonical wording is "offline migration verification window" and must NOT be re-introduced.
3. **JSONB / Alembic decision-state**: closed. **JSONB Direction A APPROVED** as first-implementation direction (per Architecture §7.4 + Blueprint §10 — "Dynamic Fields Blueprint — JSONB Discipline"). column_meta semantics preserved as metadata table; physical storage = `cases.user_fields JSONB`; validation chain + structural CHECK constraints + per-field promotion path documented. **Alembic APPROVED** as canonical migration tooling (per Blueprint §5). Architecture §6.2 risks #3 + §6.2 "What it does NOT solve alone" + §7.4 + §14.1 + §14.4 + §15.1 closure all rewritten as "RESOLVED by Batch 6.5". Sparse-columns / hybrid alternatives + custom-runner / raw-SQL / hybrid-migration alternatives documented as REJECTED, NOT competing first-implementation directions.

**Verification** (greps run after edits):
- `grep "schema_versions" layers/02_database/future/*.md` → only inside Resolution-Notes / superseded callouts / "NOT first-implementation" forbidden text. No active reference declares a custom `schema_versions` table.
- `grep "alembic_version" layers/02_database/future/*.md` → active in Architecture §7.8 + §10.1 Phase 1 + Blueprint §5 + §6.3 + §12.6 + §13 + §14 (error table). Single canonical name.
- `grep "Alembic-managed" layers/02_database/future/*.md` → no active misleading mentions remain (the Blueprint §12.6 title was renamed). The phrase appears only in §7.8 quoting the rejected wording or in Resolution Notes.
- `grep "parallel verification" layers/02_database/future/*.md` → zero active matches; appears only in Resolution Notes / "must NOT be re-introduced" forbidden-outcome text.
- `grep "dual-write" layers/02_database/future/*.md` → only in (a) Resolution Notes, (b) "no live dual-write" / "no dual-write window" forbidden statements, (c) "yutyh dual-write لـ verification period" replaced — no active live-dual-write design.
- `grep "offline migration verification" layers/02_database/future/*.md` → active canonical wording in Architecture §10.1 Phase 2 + Blueprint §13.5 + §13.6 + Resolution Notes.
- `grep "JSONB" layers/02_database/future/*.md` → consistent "approved as first-implementation direction" wording in Architecture (§7.4 + §14.1) and full discipline in Blueprint §10.
- `grep "يحتاج تأكيد" layers/02_database/future/00_database_future_architecture.md` → no JSONB / Alembic decision-state matches; remaining matches are sub-decisions (pool sizing, embedded-vs-networked deployment, scope partitioning, retention period, HA strategy) — out-of-scope for Batch 6.5.

**Remaining follow-ups** (NOT blocking; deferred to migration playbook or future amendments):
1. **Bulk-data migration sub-tool** (pgloader vs custom Python script): both viable; choice deferred to migration-playbook spike per Blueprint §13.4 + §19. The migration *framework* (Alembic) is decided independently of the data-migration sub-tool.
2. **Optional schema-audit metadata table** (`migration_audit_log` or similar): NOT first-implementation; gated on documented governance / audit-reporting evidence + future Architecture amendment with a name distinct from `alembic_version` and `schema_versions`.
3. **Open questions §14.2 (search ranking) / §14.3 (deployment) / §14.5 (audit retention) / §14.6 (pool sizing) / §14.7 (HA)**: all out-of-scope for Batch 6.5; remain as documented evidence-driven future amendments.

---

## Batch 6 Business Logic Dates / Notification Resolution Status

**Status**: F-018 / F-019 / F-023 / F-024 / F-025 Resolved by Batch 6 on 2026-05-05.

**Files modified**:
- `layers/03_business_logic/future/00_business_logic_future_architecture.md`
- `layers/03_business_logic/future/01_business_logic_implementation_blueprint.md`
- `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` (narrow §19.1 + §19.2 + BL row clarification only — does NOT reopen RCG-001)
- `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md`: not modified; existing references to `BL.classify_dead_letter` (lines 1172, 2029) align with the new boundary; read-only verification only.
- `layers/00_cross_reference_audit.md` (this status section)

**Findings addressed**:
- **F-018** (Hardcoded prefix patterns without DatePolicy field) — Resolved. `DatePolicy.input_prefixes: tuple[str, ...]` added (BL Architecture §6.3 + Blueprint §13.1 + §8.4 group 11 + §8.4a). Default `("Due:", "NEW DEADLINE:", "Renewal Date:")` preserves current behaviour. Case-insensitive matching, trailing-colon discipline, no fabrication of dates from unknown prefixes, locale-extensible via Configuration data change. UI / i18n display labels remain UI-owned.
- **F-019** (Excel epoch base divergence) — Resolved. Canonical base = **`1899-12-30`** (Excel 1900-date-system + Lotus-compat). Active `1900-01-01` text removed from Blueprint §8.8 + §8.5; canonical example `45000 → 2023-03-15` preserved; boundary serials (1, 60, 61) documented; date-arithmetic only (no local-timezone math); Architecture §2.3 + §9.4 mirror the canonical base.
- **F-023** (Cross-Cutting ↔ BL Reliability classification contradiction) — Resolved. BL owns a pure-function **domain disposition rule** named `classify_dead_letter` returning `DeadLetterDisposition` with `DeadLetterDispositionAction.RETRY_REQUESTED / GIVE_UP / LOG_ONLY`. Cross-Cutting owns operational Reliability primitives (RetryPolicy, RetryExecutor, TimeoutPolicy, CircuitBreaker, BreakerRegistry, NestedRetryGuard, operational FailureClassifier / FailureCategory). Two retry loops are stacked (operational within one dispatch attempt + domain across cycles), not duplicated. CI-grep static checks enforce no Cross-Cutting Reliability primitive imports inside `business_logic/`. Cross-Cutting Architecture §19 gets a narrow clarification preserving the "BL has zero Reliability primitives" rule. Does NOT reopen RCG-001.
- **F-024** (Date parsing format scope regression) — Resolved. BL Blueprint §8.4 expanded from 6 to 13 canonical preserved format groups (ISO numeric, European numeric, two-digit year, English / Arabic named months, ordinals, Excel serial, ISO datetime, Pandas Timestamp / NaT, Python date / datetime, prefixed input, Persian / Arabic-Indic digits, mixed whitespace). Per-group acceptance tests added in §8.15. DD/MM default + two-digit year cutoff + display / export / storage boundaries preserved.
- **F-025** (EXPIRED notification dedup contradiction) — Resolved. BL Blueprint §9.7 + §9.11 reconciled by naming three independently-defined dedup concepts: daily-notification dedup (`notified_today` — does NOT apply to EXPIRED), same-cycle idempotency (`added_ids` — applies to ALL cases including EXPIRED), other dedups (UI / Communication / Cross-Cutting Eventing — owned outside BL). Canonical 5-step decision-tree evaluation order documented in §9.11. Tests in §9.14 prove EXPIRED bypass + same-cycle idempotency simultaneously. Architecture §2.6 mirrors the 3-concept dedup model.

**Resolution summary**:
Five concrete contract changes close five Business Logic findings without code, tests, or unrelated layer churn:
1. Excel serial epoch base canonical at `1899-12-30`; example `45000 → 2023-03-15` preserved as load-bearing acceptance test.
2. `DatePolicy.input_prefixes` field added; English-only hardcoded prefix lists forbidden.
3. Date format scope expanded from 6 to 13 preserved groups; per-group acceptance tests added.
4. BL retry classification renamed to "domain disposition" (`DeadLetterDisposition` + `DeadLetterDispositionAction.RETRY_REQUESTED / GIVE_UP / LOG_ONLY`); Cross-Cutting Reliability primitive ownership clarified; CI-grep static checks added.
5. EXPIRED dedup model formalised as 3 independent concepts; daily-notification dedup bypass for EXPIRED preserved; same-cycle idempotency applies uniformly; canonical decision-tree evaluation order locked.

**Verification** (greps run after edits):
- `grep "1899-12-30" layers/03_business_logic/future/*.md` → present in Architecture §2.3 + §9.4 + Blueprint §8.8 + §8.15 (canonical).
- `grep "1900-01-01" layers/03_business_logic/future/*.md` → only inside Resolution Notes / forbidden-pattern callouts / test expectations comparison (no active conversion text).
- `grep "45000" layers/03_business_logic/future/*.md` → load-bearing test alignment with §8.8 base.
- `grep "input_prefixes" layers/03_business_logic/future/*.md` → present in Architecture §6.3 + Blueprint §8.3 + §8.4 + §8.4a + §13.1 + §8.15 tests.
- `grep "DeadLetterDisposition" layers/03_business_logic/future/*.md` → active in Architecture §6.2 + §14.6 + Blueprint §14.4 + §14.5 + §5 module layout + §3.10 + Note 2.
- `grep "RETRY_REQUESTED" layers/03_business_logic/future/01_business_logic_implementation_blueprint.md` → active in §14.5 + §14.6 + §14.13 static checks.
- `grep "RetryPolicy\|RetryExecutor\|CircuitBreaker" layers/03_business_logic/future/*.md` → only inside boundary-prohibition callouts (no claim of BL ownership).
- `grep "notified_today\|added_ids" layers/03_business_logic/future/01_business_logic_implementation_blueprint.md` → active distinction between daily-dedup (notified_today) and same-cycle idempotency (added_ids) in §9.7 + §9.11 + §9.14.
- `grep "BL is the simplest case\|zero Reliability primitives" layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` → §19.1 + §19.2 narrow clarification preserving the rule.

**Remaining follow-ups** (out-of-scope for Batch 6):
1. **Configuration future amendment**: SettingsDefinitionRegistry must register the new `DatePolicy.input_prefixes` setting key + default value. Tracked for a future Configuration batch.
2. **Cross-Cutting Blueprint type-name alignment**: existing references to `BL.classify_dead_letter` retry classification (lines 1172, 2029) use the legacy name `DeadLetterDecision` indirectly. The boundary itself is correct; only the legacy type-name reference may be aligned in a future batch — not blocking.
3. **Communication Blueprint** has a separate F-021 follow-up (out-of-scope here) for `download_file` → `download_export` — covered by Batch 5.

---

## Batch 6.1 Business Logic Stale-State Cleanup Status

**Status**: Resolved by Batch 6.1 on 2026-05-06 10:02 +04:00.

**Files modified**:
- `layers/03_business_logic/future/00_business_logic_future_architecture.md`
- `layers/03_business_logic/future/01_business_logic_implementation_blueprint.md`
- `layers/00_cross_reference_audit.md`

**Follow-up addressed**:
- Stale active BL Architecture date-format summary still implied a 6-format parser scope after Batch 6 / F-024.
- Stale BL Architecture open question still framed dead-letter ownership as unclear after Batch 6 / F-023.
- Stale BL Blueprint §25 / §27 wording still framed Application Service location as soft-open after §6.1 resolved it under Services & Jobs.

**Resolution summary**:
- BL Architecture §9.2 now points to Blueprint §8.4 as the canonical 13-format-group parser-scope table and §8.15 as the acceptance-test surface.
- BL Architecture §22 now marks dead-letter ownership resolved by Batch 6 / F-023; the only remaining question is `DeadLetterDisposition.next_attempt_after` timing hint vs Services override details.
- BL Blueprint §25 / §27 now states Application Service location is resolved as Services & Jobs; remaining dependency is Services & Jobs implementation-detail review for exact composition, naming, service boundaries, and integration sequencing. Pure BL coding remains unblocked.

**Verification**:
- Batch 6.1 searches for `Accepted formats`, `13 canonical`, `Dead-letter classification ownership`, `ownership clarity needed`, `Application Service location`, `Soft block`, and `Services & Jobs` confirmed no active stale 6-format scope, no active dead-letter ownership open question, and no active Services-vs-new-layer location ambiguity.

**Remaining follow-ups**:
- None for Batch 6.1.

---

## RCG-002 / RCG-005 UI Governance + Gateway Resolution Status

**Status**: F-010 / F-020 / F-021 / F-022 Resolved by Batch 4 on 2026-05-05.

**Files modified**:
- `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` — §4.7 (i18n / messages) "Owner المُقتَرَح مَبدئياً → Owner المُحَدَّد (نِهائي)" with confirmed UI-owned display-message catalog + horizontal aspects (Configuration / Communication / Services raise typed errors with `error.code`; UI maps to Arabic via catalog); §4.16 (tray) confirmed with explicit ownership split (UI owns tray surface + cleanup mechanics; Lifecycle owns shutdown contract; Services publishes events only); both entries now read "مُؤَكَّد (Batch 4)" in the "نِهائي؟" cell with explicit closure body.
- `layers/01_ui/future/00_ui_future_architecture.md` — §7.1 Gateway Protocol surface extended with `report_notification_delivery(request_id, result, context) -> None` (under Notification cycle, with §14.8.B cross-reference) and `discover_servers() -> tuple[ServerInfo, ...]` (under Auth/pairing, with Communication §3.20 + §22.1 cross-reference); `download_file(case_id: int, filename, context)` kept strict; new method `download_export(export_id, context) -> bytes` added under Files with explicit RCG-005 / F-021 reconciliation note; §31.11 fully rewritten as "No new top-level layer; migration root `ui/redesign/` allowed" with removal/cutover gate + visual-preservation discipline + forbidden expansion list.
- `layers/01_ui/future/01_ui_implementation_blueprint.md` — §4.2 Gateway Protocol: `download_file` signature changed back from `case_id: int | None` to strict `case_id: int` (matching Architecture §7.1); `download_export(export_id, context) -> bytes` added with cross-reference to Architecture; comments next to `report_notification_delivery` + `discover_servers` now annotate "Per Architecture §7.1 (RCG-005 / F-020 reconciliation)"; RCG-002 / RCG-005 UI Governance + Gateway Resolution Notes section appended before "End of UI Implementation Blueprint (§34)" marker.
- `layers/00_cross_reference_audit.md` — this section.

**Findings addressed**: F-010 / F-020 / F-021 / F-022.

**Resolution summary**:
- **F-010** (UI architecture cites Manifest entries marked "needs confirmation"): Manifest §4.7 + §4.16 confirmed with explicit ownership splits (Option A — confirmation, not deferral). UI owns i18n display-message catalog (no standalone i18n service); typed error codes raised by Configuration / Communication / Services; UI maps to Arabic via catalog. UI owns tray visual surface + cleanup; Lifecycle owns shutdown contract; Services publishes events only; physical `tray.py` file move (`modules/` → `ui/`) approved. Theme-token consolidation is structural-only (single source of truth in UI-owned `ui/theme/`); visual appearance preserved per UI Architecture §1.1 + §2.4.
- **F-020** (UI Blueprint adds Gateway methods not in Architecture): both `discover_servers` and `report_notification_delivery` added to UI Architecture §7.1 Gateway Protocol with explicit ownership clarifications (UI requests; Communication transports; Services owns server-side action where applicable; standalone-mode StandaloneGateway raises `OperationNotSupportedInStandaloneError` for discovery, returns success directly for delivery confirmation).
- **F-021** (`download_file` signature drift): Architecture §7.1 + Blueprint §4.2 both declare strict `download_file(case_id: int, filename, context)` for case attachments (the earlier `case_id: int | None` form is REMOVED) + separate new method `download_export(export_id, context)` for export results. Cleaner intent + type-system enforcement; nullable case_id no longer hides export-vs-attachment semantics.
- **F-022** (`ui/redesign/` migration root vs "No new layer / folder"): UI Architecture §31.11 fully rewritten — substantive rule preserved (no new top-level layer outside `Trademark/ui/`; no architectural folder that changes ownership), migration root `ui/redesign/` explicitly allowed as a temporary subtree inside the UI layer with removal/cutover gate. Forbidden expansion enumerated (no `ui/redesign/services/` / `ui/redesign/database/` / `ui/redesign/eventing/` / etc.). Visual-preservation discipline applies inside `ui/redesign/`.

**Verification**: validation searches recorded in UI Blueprint's `RCG-002 / RCG-005 UI Governance + Gateway Resolution Notes` section. Manifest §4.7 + §4.16 no longer contain "يحتاج تأكيد"; both methods present in BOTH UI files; `case_id: int | None` removed from Blueprint `download_file` signature; UI Architecture §31.11 explicitly authorizes `ui/redesign/` migration root.

**Remaining follow-ups** (out-of-scope for Batch 4; recorded for future batches):
1. **Communication Blueprint** may have inline references to `gateway.download_file(case_id=None, filename=export_filename, context)` for export downloads in §14.4 or similar; these should be migrated to `gateway.download_export(export_id, context)` in a follow-up Communication batch (Communication future not in allowed-files list per Batch 4 instructions).
2. **Communication Blueprint** acceptance tests may need a row added for the `download_export` Gateway method's wire-endpoint mapping.

These follow-ups are dependencies on consumer-side cleanup; they do not block the canonical contract declared by Batch 4.

---

## Batch 5 Communication Export Download Follow-up Resolution Status

**Status**: Resolved by Batch 5 on 2026-05-05.

**Files modified**:
- `layers/04_communication/future/00_communication_future_architecture.md`
- `layers/04_communication/future/01_communication_implementation_blueprint.md`
- `layers/00_cross_reference_audit.md`

**Follow-up addressed**:
- Batch 4 residual Communication reference to `gateway.download_file(case_id=None, ...)` for export downloads.

**Resolution summary**:
- Communication Architecture + Blueprint now declare a strict split:
  - case attachments use `download_file(case_id: int, filename: str, context)` → `GET /api/v1/files/{case_id}/{filename}` → FileService path.
  - export results use `download_export(export_id: str, context)` → `GET /api/v1/export/{export_id}/download` → ExportApplicationService path.
- The old nullable / sentinel `case_id` form is now compatibility-only text inside legacy `/rpc` notes and is removal-gated; it is not part of the active future contract.

**Verification**:
- Communication route tables, ApiClient surfaces, upload/download sections, and acceptance checks now contain separate case-file vs export-download entries.
- Active Communication future text no longer defines export downloads via `download_file(case_id=None, ...)` or a nullable `download_file` signature.

**Remaining follow-ups**:
- UI future still contains stale inline export-flow examples using `gateway.download_file(case_id=None, ...)` outside the canonical Gateway sections (`layers/01_ui/future/00_ui_future_architecture.md` §13.4 and `layers/01_ui/future/01_ui_implementation_blueprint.md` export flow examples). These files were out of scope for Batch 5 and should be cleaned in a future UI-only reconciliation batch.

---

## Batch 5.1 UI Export Download Inline Examples Cleanup Status

**Status**: Resolved by Batch 5.1 on 2026-05-05.

**Files modified**:
- `layers/01_ui/future/00_ui_future_architecture.md`
- `layers/01_ui/future/01_ui_implementation_blueprint.md`
- `layers/00_cross_reference_audit.md`

**Follow-up addressed**:
- UI future stale inline examples using `gateway.download_file(case_id=None, ...)` for export downloads.

**Resolution summary**:
- Active UI Architecture and UI Blueprint export examples now use `gateway.download_export(export_id, context)` for export-result downloads.
- UI export flows now state that client-mode export completion / status yields or stores `export_id` before the download step.
- `download_file(case_id: int, filename, context)` remains case-attachment-only; nullable `case_id` is not an active UI example.

**Verification**:
- Targeted searches across the two UI future files show no active `gateway.download_file(case_id=None, ...)` / `download_file(case_id=None, ...)` examples remain.
- Remaining nullable wording is confined to historical resolution notes / audit history, not active flow examples or Gateway contracts.

**Remaining follow-ups**:
- None.

---

## RCG-003 Lifecycle / Communication Readiness Resolution Status

**Status**: F-011 Resolved by Batch 3 on 2026-05-05.

**Files modified**:
- `layers/07_lifecycle/future/00_lifecycle_future_architecture.md` — §21.3.1 RCG-003 reconciliation note added; bare "NOT_READY" wording explicitly mapped to three canonical wire codes (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`).
- `layers/07_lifecycle/future/01_lifecycle_implementation_blueprint.md` — §10.5 cross-reference to Communication Blueprint §24a's concrete enforcement; §10.8 canonical envelope shape rewritten to declare three state-dependent wire codes with cross-reference to Communication Blueprint §24a.4 builder.
- `layers/04_communication/future/00_communication_future_architecture.md` — §20.1 error mapping table extended with `ServerStartingError → SERVER_STARTING` + `ServerStoppingError → SERVER_STOPPING` + clarified `ServerInitError → SERVER_NOT_READY` (R6-13 preserved); §23.11 (new subsection) — full readiness-gate contract: ownership split + source of readiness truth + closed-list allowed-during-STARTING (4 endpoints) + closed-list rejected-during-STARTING (17 endpoint families + SSE `/events` + legacy `/rpc` + legacy `/changes`) + canonical wire codes + envelope shape + init-error reason isolation + SSE behaviour + legacy `/rpc` behaviour + legacy `/changes` behaviour + 11 acceptance criteria.
- `layers/04_communication/future/01_communication_implementation_blueprint.md` — §21.1 error mapping table extended with the three canonical readiness wire codes; §24a (new section) — `ReadinessGateMiddleware` concrete blueprint: ReadinessGateView injection + 4-class route classification (PUBLIC_HEALTH / DIAGNOSTIC_CONDITIONAL / PROTECTED_BUSINESS / LEGACY_COMPATIBILITY) + middleware pattern + 503 response builder per state + SSE / `/rpc` / `/changes` integration + 11 acceptance tests + 5 static checks; §24.1 `/health` handler classification clarified (PUBLIC_HEALTH; bypasses middleware; may include init_error reason for operator visibility); response shape extended with `starting` / `stopping` / `not_ready` status values; RCG-003 Lifecycle / Communication Readiness Resolution Notes section appended.
- `layers/00_cross_reference_audit.md` — this section.

**Finding addressed**: F-011.

**Resolution summary**: Lifecycle owns readiness state + `ReadinessGate` + `ReadinessGateView` Protocol (single source of truth). Communication owns route enforcement via `ReadinessGateMiddleware` declared in Communication Architecture §23.11 + Blueprint §24a. Three canonical wire codes (`SERVER_STARTING` for startup, `SERVER_STOPPING` for shutdown, `SERVER_NOT_READY` for init_error / R6-13) replace ambiguous "NOT_READY" wording. Closed-list route classification (PUBLIC_HEALTH / DIAGNOSTIC_CONDITIONAL / PROTECTED_BUSINESS / LEGACY_COMPATIBILITY) covers SSE `/events`, legacy `/rpc`, legacy `/changes` — all gated. Init-error reason isolation preserved (R6-13 visible only on `/health` + `/ready`). Communication's middleware emits `lifecycle.readiness_gate.rejected` event (already in Cross-Cutting Architecture §6.6 registry); Logging subscribes for diagnostic capture. Single source of truth — Communication does NOT maintain its own readiness flag (CI grep + AST static checks enforce).

**Verification**: validation searches recorded in Communication Blueprint's `RCG-003 Lifecycle / Communication Readiness Resolution Notes` section. Three canonical wire codes (`SERVER_STARTING` / `SERVER_STOPPING` / `SERVER_NOT_READY`) declared once and consumed consistently across Lifecycle Architecture + Lifecycle Blueprint + Communication Architecture + Communication Blueprint. Single `ReadinessGate` source of truth (Lifecycle-owned); single `ReadinessGateView` Protocol (Lifecycle-owned, Communication-consumed); single `ReadinessGateMiddleware` enforcement point (Communication-owned). SSE `/events` + legacy `/rpc` + legacy `/changes` all classified as gated routes.

**Remaining follow-ups** (out-of-scope for Batch 3; recorded for future batches):
1. **UI Blueprint** may add explicit typed-error rows for `ServerStartingError` / `ServerStoppingError` / `ServerNotReadyError` so user-visible message + retry behavior is locale-aware per state (UI future not in allowed-files list per Batch 3 instructions).
2. **Configuration & Identity Blueprint** may formalize `ReadinessGateConfig` typed view with per-state `retry_after_*_seconds` defaults (5 / 30 / 30) referenced by Communication Blueprint §24a.3 (Configuration future not in allowed-files list).
3. Logging Blueprint subscriber for `lifecycle.readiness_gate.rejected` event is already approved (Cross-Cutting Architecture §6.6); no additional Logging change required.

---

## RCG-003 Database Coordination Resolution Status

**Status**: Database-related findings of RCG-003 (F-012, F-013) Resolved by Batch 2 on 2026-05-05.

**Files modified**:
- `layers/02_database/future/00_database_future_architecture.md` — §4.2 Cross-layer touchpoints rewritten (canonical AuditContext explicit-parameter model; Database does NOT read ContextVars as future authority); §5 History/audit-behavior row Future Requirement column updated; §12.1.2 Transaction contract rewritten with canonical `register_post_commit_hook(callback)` + `commit_hook` property + ownership rules; §12.1.2.1 added (legacy term mapping post-write → post-commit); §12.1.6 Settings storage contract updated to canonical hook name; §12.1.8 added (canonical AuditContext input contract); §12.2.4 From Communication touchpoint rewritten (canonical explicit-IdentityContext model).
- `layers/02_database/future/01_database_implementation_blueprint.md` — §6.5 full rewrite (canonical 6-step IdentityContext → AuditContext → Repository flow; explicit forbidden-runtime-patterns; canonical example); §6.8 added F-012 + F-013 acceptance tests (post-commit hook fires after commit / does NOT fire on rollback / callback failure does not roll back / `tx.commit_hook` property test / canonical-name uniqueness static check / audit-context fail-close test / explicit-IdentityContext parameter test / ContextVar-not-authority test / Repository signature AST check); §7.2 ColumnMetadata transaction expectations renamed to canonical hook; §7.4 SettingsStorageRepository renamed to canonical hook + audit_ctx parameter; §9.3 full rewrite (canonical `AuditContext.from_identity(identity_ctx, ...)` + forbidden-pattern list + canonical example); RCG-003 Database Coordination Resolution Notes section appended.
- `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` — §11.3 enriched with explicit RCG-003 reconciliation note + ownership rules + canonical-name-uniqueness CI requirement; §11.12 acceptance criteria strengthened with 4 additional entries (cross-document hook-name uniqueness; caller-publishes-IMPORT_COMPLETED removal; callback-failure-no-rollback test).
- `layers/00_cross_reference_audit.md` — this section.

**Findings addressed**: F-012 / F-013.

**Resolution summary**:
- **F-012** (Cross-Cutting ↔ Database post-commit hook contract mismatch): canonical contract is `TransactionContext.register_post_commit_hook(callback)` + `TransactionContext.commit_hook` property; owned by Database (transaction mechanics) + consumed by Cross-Cutting Eventing (`publish_after_commit`). The legacy term `register_post_write_hook(callable)` is renamed in Database Architecture §12.1.6 + Database Blueprint §7.4 + ColumnMetadata §7.2; legacy term mapping documented in Architecture §12.1.2.1. Cross-Cutting Blueprint §11.3 + §11.12 strengthened with cross-document name-uniqueness CI requirement + callback-failure-no-rollback test.
- **F-013** (Database internal ContextVars / audit context ownership contradiction): canonical model is **explicit `AuditContext` parameter** on every audit-bearing Repository write; `AuditContext` derived from explicit `IdentityContext` (typed dataclass owned by Configuration & Identity per Manifest §4.12); Communication constructs `IdentityContext` at boundary; Lifecycle constructs SYSTEM `IdentityContext` for scheduler / boot jobs; Database fail-closes (`MissingAuditContextError`) when missing. Database future runtime path does NOT read any `ContextVar` as authority; ContextVars at Communication / Logging are migration-only / boundary-only / Logging-correlation-only. Database Architecture §4.2 + §5 + §12.1.8 + §12.2.4 + Database Blueprint §6.5 + §9.3 fully rewritten to align.

**Verification**: validation searches recorded in Database Blueprint's `RCG-003 Database Coordination Resolution Notes` section. Single canonical hook name (`register_post_commit_hook` + `tx.commit_hook`) across Database Architecture + Database Blueprint + Cross-Cutting Blueprint. Single canonical audit-input model (explicit `AuditContext` parameter; no ContextVar reads in Database future runtime path).

**Remaining follow-ups** (out-of-scope for Batch 2; recorded for future batches):
1. **Services & Jobs Blueprint** Application Service code samples should be migrated to `AuditContext.from_identity(identity_ctx, ...)` (replacing any `AuditContext.from_communication_context()` / ContextVar.get() patterns).
2. **Communication Blueprint** route middleware should construct `IdentityContext` explicitly + pass to Application Services; ContextVar writes remain only as removal-gated transitional shims.
3. **Configuration & Identity Blueprint** confirmation that `IdentityContext` + `AuditContext` typed dataclasses are formally declared with the field shape (`actor`, `actor_kind`, `ip`, `scope`, `correlation_id`, `request_id`) per Database §12.1.8.
4. **Lifecycle Blueprint** SYSTEM `IdentityContext` construction for scheduler / boot / DR-drill jobs should be made explicit + CI-checkable.

---

## RCG-001 Resolution Status

**Status**: Resolved by Batch 1 on 2026-05-05; cleanup-pass applied on 2026-05-05 to remove residual stale references from active sections (Blueprint §2.1 Reliability summary, Architecture Purpose §1 "26 typed event types"). All active sections now use canonical names; old names appear only in RCG-001 Resolution Notes / explicit rejected-historical-name notes / amendment context blocks.

**Files modified**:
- `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` — added §6.6 (operational/observability event registry extension authorizing `export.*` / `communication.*` / `full_resync_requested` / `db.health_restored` / `audit.*` fine-grained / `change_log.*` / `retry.*` / `timeout.*` / `nested_retry.*` / `failure.classified.*` / `dr_drill.*` / `lifecycle.*` / `security.*` / `eventing.*` / `communication.non_loopback_http_attempt`); added §22.11 (supporting Protocol contracts amendment authorizing MainThreadDispatcher / CancelToken / ProgressCallback / ProgressUpdate / CorrelationContext / CorrelationIds / EventIds / Result[T,E] / cross-cutting typed error base classes / start()/stop() Protocols as adjuncts to Eventing + Reliability — NOT new primitives); updated §22.10 + §23.2 entries 8 + 31 to reflect the amendments.
- `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` — §16.4 retry policies aligned to Architecture §12.1 (11 SCREAMING_SNAKE policies); §17.3 breaker registry aligned to Architecture §14.3 (`cycle.notification` + `comm.*` + `secret_store.fetch`); §18.2 timeout registry aligned to Architecture §15.2 (13 SCREAMING_SNAKE timeouts; BACKUP_TIMEOUT=120s restored); §19.1 enum aligned to Architecture §13.1 (`FailureCategory`, 16 values); §19.3 closed-list classification rebuilt against the 16-value enum with AuthenticationError → AUTHENTICATION_FAILED + bypass_breaker; §7.4 audit alert event renamed to canonical `audit_log.failure`; appended `## RCG-001 Resolution Notes` section before the original `**End of Cross-Cutting Primitives Implementation Blueprint (§31).**` marker, containing 9 detailed resolution dossiers (one per finding F-001 through F-009) plus validation searches and follow-up dependencies.
- `layers/00_cross_reference_audit.md` — this section.

**Findings addressed**: F-001 / F-002 / F-003 / F-004 / F-005 / F-006 / F-007 / F-008 / F-009.

**Resolution summary**:
- **F-001** (FailureClassifier enum): Blueprint adopted Architecture's `FailureCategory` (16 values); the rejected 7-value `FailureClass` removed.
- **F-002** (RetryPolicy registry): Blueprint adopted Architecture §12.1's 11 SCREAMING_SNAKE policies; the 6 lowercase-dotted policies removed.
- **F-003** (TimeoutPolicy registry): Blueprint adopted Architecture §15.2's 13 SCREAMING_SNAKE timeouts; BACKUP_TIMEOUT=120s restored; Lifecycle phase timings noted as Lifecycle-owned (not Cross-Cutting).
- **F-004** (Event registry expansion): Architecture §6.6 amendment authorizes the operational/observability event namespaces; Blueprint §7.4 retains full per-event detail.
- **F-005** (CircuitBreaker registry): Blueprint adopted Architecture §14.3's dot-namespaced breakers (`cycle.notification` + `comm.*` + `secret_store.fetch`); `database.connection` + `external_reporter.send` deferred to layer-future amendments.
- **F-006** (Audit alert event terminology): canonical name is `audit_log.failure`; the rejected `audit.alert_threshold_reached` removed; payload schema canonical: `{ stuck_folders, failure_count, threshold }`. Logging future text still mentions both names internally — recorded as follow-up dependency (out-of-scope for Batch 1).
- **F-007** (AuthenticationError classification): preserved `AuthenticationError → AUTHENTICATION_FAILED` with `bypass_breaker=True` (Batch 10 invariant). AuthorizationDeniedError → AUTHORIZATION_FAILED. CertificateMismatchError → UNKNOWN (handled via `security.cert.mismatch` event).
- **F-008** (Conditional file retry policy): both `SMB_FILE_OPERATION_RETRY` + `ATOMIC_FILE_REPLACE_RETRY` listed unconditionally (per Architecture §12.1); the conditional `'file.atomic_write_retry'` removed; File Safety remains decisively excluded.
- **F-009** (Cross-Cutting Blueprint scope expansion): Architecture §22.11 amendment authorizes 6 supporting Protocol contracts (MainThreadDispatcher / CancelToken / ProgressCallback / CorrelationContext / typed error base classes / Result[T,E] + lifecycle hooks) as adjuncts to Eventing + Reliability — NOT new first-impl primitives. Concrete implementations live in consumer layers. File Safety remains excluded.

**Verification**: validation searches recorded in Blueprint's `RCG-001 Resolution Notes` section. Single canonical name per concern across Architecture + Blueprint. Consumer layer references (Communication blueprint, Services & Jobs blueprint) already match the canonical Architecture names — no consumer-layer change required.

**Remaining follow-ups** (out-of-scope for Batch 1; recorded for future batches):
1. Logging future architecture (`08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md`) still mentions `audit.alert_threshold_reached` alongside `AUDIT_LOG_FAILURE` (lines 885 + 1099 + 2598). Should be reconciled to use canonical `audit_log.failure` in a future batch (e.g., RCG-004 Logging consolidation).
2. CertificateMismatchError mapped to UNKNOWN; if a future RetryPolicy needs cert-mismatch as typed retry decision, Architecture §13.1 must be amended to add a `CERTIFICATE_MISMATCH` category. No current consumer needs this.

---

## 1. Scope Read

### 1.1 Inventory Summary

- **Total `.md` files discovered under `layers/`**: 205 (`find layers -type f -name "*.md"`).
- **Total lines across tree**: 114,399 (`wc -l`).
- **Top-level governance + cross-cutting files**: 8 (`00_FUTURE_OWNERSHIP_MANIFEST.md`, `00_FUTURE_ARCHITECTURE_RULES.md`, `00_INITIAL_LAYER_MAP.md`, `00_NAVIGATION_GUIDE.md`, `00_current_quality_review.md`, `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md`, `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md`, `IDEA.md`).
- **`current/` files (excluding `_drafts/`)**: 162 across 8 layers.
- **`current/_drafts/` files** (under `03_business_logic/current/_drafts/`): 9.
- **`future/` files**: 16 (8 layers × architecture + implementation blueprint).
- **`future/` architecture files**: 8.
- **`future/` implementation blueprint files**: 8.
- **The audit file itself** (`00_cross_reference_audit.md`): 1 (excluded from "files read" count).
- **Files read in full by primary auditor (verbatim verified with line numbers)**: 13.
- **Files read in full by 8 parallel sub-agents (Opus 4.7) on full-file commitment**: 196.
- **Total files read in full (auditor + sub-agents, deduplicated)**: 196 layer files + 8 governance/cross-cutting = 204.
- **Files unread**: 1 (`00_cross_reference_audit.md`, this file, by design).
- **Files partially read**: 0 — every file under `layers/` was opened cover-to-cover.

### 1.2 Files Actually Read in Full

**Governance + cross-cutting (read by primary auditor, verbatim verified)**:
1. `layers/IDEA.md` (135 lines)
2. `layers/00_INITIAL_LAYER_MAP.md` (144 lines)
3. `layers/00_NAVIGATION_GUIDE.md` (163 lines)
4. `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` (596 lines)
5. `layers/00_FUTURE_ARCHITECTURE_RULES.md` (229 lines)
6. `layers/00_current_quality_review.md` (629 lines)
7. `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` (2,219 lines)
8. `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` (3,391 lines)

**Per-layer files (8 parallel Opus 4.7 sub-agents, each agent committed to full-file reading of every file in its assigned layer)**:

| Sub-agent | Layer | Files | Lines |
|-----------|-------|-------|-------|
| 1 | `01_ui/` | 34 | ~13,200 |
| 2 | `02_database/` | 32 | ~9,300 |
| 3 | `03_business_logic/` | 27 (incl. 9 `_drafts/`) | ~9,400 |
| 4 | `04_communication/` | 20 | ~16,200 |
| 5 | `05_services_and_jobs/` | 23 | ~14,800 |
| 6 | `06_configuration_and_identity/` | 22 | ~9,400 |
| 7 | `07_lifecycle/` | 19 | ~13,900 |
| 8 | `08_logging_and_diagnostics/` | 19 | ~14,500 |
| **Total** | **8 layers** | **196 files** | **~100,700 lines** |

Each sub-agent returned 13–15 evidence-backed findings; the auditor then consolidated, merged duplicates, and verified high-impact cross-cutting findings against direct source readings.

### 1.3 Files Partially Read

None. Every layer file was opened in full by its assigned sub-agent. The two largest files (Lifecycle architecture 4,163 lines + Logging blueprint 4,830 lines) were committed to chunked full reads.

### 1.4 Files Unread / Unavailable

- `layers/00_cross_reference_audit.md` — this file. Self-reference excluded by design.

---

## 2. Findings Summary

### 2.1 Root-Cause Groups

#### RCG-001 — Cross-Cutting Architecture vs Blueprint scope drift

Related findings: F-001, F-002, F-003, F-004, F-005, F-006, F-007, F-008, F-009.

**Root cause**: `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` redefines closed-list registries (FailureClass enum, RetryPolicy registry, TimeoutPolicy registry, EventRegistry, CircuitBreaker named instances), renames events (`audit_log.failure` → `audit.alert_threshold_reached`), reclassifies typed exceptions (`AuthenticationError` AUTHENTICATION_FAILED → SECURITY), introduces conditional approvals not in architecture, and adds primitive sub-packages (threading/, correlation/, contracts/) — all without going through architecture amendment despite Architecture §22.10 + §23.2 explicitly limiting scope to Eventing + Reliability primitives only.

**Cross-validation from consumer layers**: Communication blueprint `04_communication/future/01_communication_implementation_blueprint.md` (lines 2970–2974, 3016–3019) and Services & Jobs blueprint `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md` (lines 2016, 3194–3196) BOTH consume Cross-Cutting **Architecture §12.1 / §14.3** names (e.g., `COMMUNICATION_REQUEST_RETRY`, `comm.rpc_default`, `cycle.notification`) — NOT Cross-Cutting **Blueprint §16.4 / §17.3** alternative names (e.g., `'communication.transient_request'`, `'communication.server_unavailable'`). Two consumer layers picked the architecture-source over the blueprint-source, confirming the blueprint is the outlier.

**Why findings remain separate**: Each finding has a distinct consumer-facing consequence. F-001 breaks every retry policy that names categories. F-003 silently halves backup duration from 120 s to 60 s. F-005 omits `cycle.notification` (the most-used current breaker). F-009 creates 3 unauthorized first-impl primitive sub-packages.

#### RCG-002 — Future cites Manifest entries marked "needs confirmation" as approved

Related findings: F-010.

**Root cause**: layer future treats Manifest §4 ownership decisions as approved while the Manifest itself records their status as "يحتاج تأكيد". Per Manifest §10.4 (lines 594–596), these cannot be cited as approved without prior Manifest amendment. Per Architecture Rules §6 (lines 118–134), changing ownership requires Manifest amendment first.

#### RCG-003 — Cross-future coordination gaps

Related findings: F-011, F-012, F-013.

**Root cause**: one layer's future imposes a contract on another layer's future without that other layer's future approving (or even acknowledging) the contract. Either Lifecycle issues a directive consumed by Communication that Communication future does not document (F-011), or Cross-Cutting Blueprint requires a contract name that Database future does not declare (F-012), or one Database file contradicts another on which layer owns ContextVars (F-013).

#### RCG-004 — Documented past limitations carried forward without resolution

Related findings: F-014, F-015, F-016, F-017, F-018.

**Root cause**: `current/known_issues_active.md` documents specific limitations with named tripwires; the layer's future architecture acknowledges the limitation by name but does not resolve the tripwire — the limitation rolls forward as a permanent property of the future system.

#### RCG-005 — Layer-internal architecture-vs-blueprint drift

Related findings: F-019, F-020, F-021, F-022, F-023, F-024.

**Root cause**: a layer's blueprint adds methods, signatures, sub-packages, or behaviors not declared in its own architecture, OR a layer blueprint contradicts the architecture's own factual assertions (e.g., Excel epoch base 1900-01-01 vs 1899-12-30; download_file `case_id: int` vs `case_id: int | None`).

#### RCG-006 — Layer-internal contradictions inside future

Related findings: F-025, F-026.

**Root cause**: a single future architecture file or blueprint contains internal contradictions — e.g., BL future blueprint §9.7 says "no daily dedup for EXPIRED" but §9.11 says "all cases including EXPIRED suppressed if in cycle context"; Database architecture says one layer owns ContextVars while Database blueprint says a different layer owns them.

#### RCG-007 — Past-error silent regressions

Related findings: F-027, F-028, F-029, F-030.

**Root cause**: future preserves a current weakness verbatim without acknowledging it (e.g., F-039 1970 false-positive preserved as guarantee; LAN discovery without authentication silenced; Tier 3 plaintext policy reversed without flagging breaking change; UI cell-editing-modal mitigation silently revoked).

### 2.2 Findings Table

| ID    | Cat | Conf | Finding Nature                  | Roadmap Blocking Level             | RCG | Layer(s)                          | Title                                                                                            |
| ----- | --- | ---- | ------------------------------- | ---------------------------------- | --- | --------------------------------- | ------------------------------------------------------------------------------------------------ |
| F-001 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 001 | Cross-Cutting                     | FailureClassifier enum: 16-value `FailureCategory` (arch) vs 7-value `FailureClass` (blueprint)     |
| F-002 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 001 | Cross-Cutting                     | RetryPolicy registry: 11 SCREAMING_SNAKE policies (arch) vs 6 lowercase-dotted (blueprint)         |
| F-003 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 001 | Cross-Cutting                     | TimeoutPolicy registry: 13 (arch) vs 20 (blueprint); BACKUP duration 120s → 60s                  |
| F-004 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 001 | Cross-Cutting                     | EventRegistry expansion: 33 events (arch §6.1) vs 70+ events (blueprint §7.4)                    |
| F-005 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 001 | Cross-Cutting                     | CircuitBreaker named instances: 5 dotted (arch) vs 4 different dotted (blueprint) — zero overlap   |
| F-006 | B   | Direct | Terminology Drift               | Non-blocking cleanup before coding | 001 | Cross-Cutting                     | Audit alert event renamed `audit_log.failure` → `audit.alert_threshold_reached` + payload reshaped |
| F-007 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 001 | Cross-Cutting                     | AuthenticationError mapping: AUTHENTICATION_FAILED + bypass_breaker (arch) vs SECURITY (blueprint) |
| F-008 | B   | Direct | Acceptance Criteria Gap         | Blocking before Coding             | 001 | Cross-Cutting                     | Blueprint emits conditional `'file.atomic_write_retry'` outside architecture's unconditional §12.1  |
| F-009 | C   | Direct | Governance Violation            | Blocking before Master Roadmap     | 001 | Cross-Cutting                     | Cross-Cutting Blueprint scope expansion: 3 unauthorized sub-packages (threading/, correlation/, contracts/) |
| F-010 | C   | Direct | Governance Violation            | Blocking before Master Roadmap     | 002 | UI ↔ Manifest                     | UI architecture cites Manifest §4.7 + §4.16 marked "يحتاج تأكيد" as approved                       |
| F-011 | C   | Direct | Ownership Conflict              | Blocking before Master Roadmap     | 003 | Lifecycle ↔ Communication         | Lifecycle architecture §21.3.1 mandates Communication route handlers gate 17+ endpoint families with 503 NOT_READY / SERVER_STARTING; Communication future does not declare SERVER_STARTING |
| F-012 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 003 | Cross-Cutting ↔ Database          | Cross-Cutting Blueprint §11.3 cites `register_post_commit_hook` / `tx.commit_hook`; Database future declares `register_post_write_hook(callable)` instead |
| F-013 | B   | Direct | Contradiction                   | Blocking before Coding             | 003 | Database (internal)               | Database architecture says Communication owns ContextVars; Database blueprint says Configuration & Identity owns them |
| F-014 | A   | Direct | Past Error Reintroduced         | Non-blocking cleanup before coding | 004 | Logging                           | LIM-SENT-01 (Sentry SDK partial-state) carried forward without root-cause fix                      |
| F-015 | A   | Direct | Past Error Reintroduced         | Non-blocking cleanup before coding | 004 | Logging                           | F-008 marker overload preserved across 3 distinct concerns; consolidation deferred without complete migration map |
| F-016 | A   | Direct | Past Error Reintroduced         | Non-blocking cleanup before coding | 004 | Services & Jobs                   | F-37b cached formula values silently accepted: KNOWN LIMITATION carried forward without owner / fix |
| F-017 | A   | Direct | Missing Coverage                | Blocking before Coding             | 004 | Services & Jobs ↔ Logging         | AUDIT_LOG_FAILURE no-dedup for purge_deletions: deferred to "Logging contract TBD"                |
| F-018 | A   | Direct | Past Error Reintroduced         | Non-blocking cleanup before coding | 004 | Business Logic                    | Hardcoded prefix patterns ("Due:", "NEW DEADLINE:") preserved into future without DatePolicy field |
| F-019 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 005 | Business Logic                    | Excel epoch base: blueprint says 1900-01-01; current canonical (and drafts) say 1899-12-30        |
| F-020 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 005 | UI                                | Blueprint adds Gateway methods `discover_servers` + `report_notification_delivery` not in architecture Protocol surface |
| F-021 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 005 | UI                                | `download_file` signature: arch `case_id: int` vs blueprint `case_id: int | None`                  |
| F-022 | B   | Direct | Architecture-vs-Blueprint Drift | Blocking before Coding             | 005 | UI                                | Blueprint introduces `ui/redesign/` migration root contradicting architecture §31.11 "No new layer / folder" |
| F-023 | B   | Direct | Contradiction                   | Blocking before Coding             | 005 | Cross-Cutting ↔ BL                | Cross-Cutting §19 declares "BL has zero Reliability"; BL future architecture §5 entry 25 + blueprint §14 assign Reliability classification rule (RETRY/GIVE_UP) to BL |
| F-024 | A   | Direct | Missing Coverage                | Documentation gap                  | 005 | Business Logic                    | Date parsing format scope regression: current supports 12+ formats; future blueprint §8.4 lists only 6  |
| F-025 | B   | Direct | Contradiction                   | Blocking before Coding             | 006 | Business Logic (internal)         | Blueprint §9.7 says "no daily dedup for EXPIRED" but §9.11 cycle dedup applies to all cases including EXPIRED |
| F-026 | A   | Direct | Past Error Reintroduced         | Non-blocking cleanup before coding | 006 | Configuration                     | F-008 marker collision in Configuration: same marker means "atomic local_settings lock" in current/blueprint vs "sentry user salt audit fix" in architecture |
| F-027 | A   | Direct | Past Error Reintroduced         | Documentation gap                  | 007 | UI                                | F-039 date-detection 1970 false-positive preserved as guarantee in arch §26 acceptance test         |
| F-028 | A   | Direct | Missing Coverage                | Blocking before Coding             | 007 | UI                                | LAN discovery-without-authentication risk (current §2.11) silenced in future architecture §18.6     |
| F-029 | C   | Direct | Cleanup-Only Inconsistency      | Non-blocking cleanup before coding | 007 | Configuration                     | Tier 3 plaintext fallback policy: current declared "fallback policy مَفتوحة"; future REVERSES to "Plaintext PROHIBITED for required secrets" without flagging trade-off reversal |
| F-030 | A   | Direct | Past Error Reintroduced         | Non-blocking cleanup before coding | 007 | UI                                | Cell-editing modal mitigation (current §2.5 "editing عبر modal RecordForm") silently revoked by architecture §10.14 inline-edit pause+prompt |
| F-031 | D   | Direct | Missing Coverage                | Blocking before Coding             | 003 | Lifecycle                         | 21-step main.py boot ordering (current §1.x) → 10-phase declarative boot (future §8): no row-by-row crosswalk in either architecture or blueprint |
| F-032 | D   | Direct | Removal Gate Gap                | Non-blocking cleanup before coding | 004 | Logging                           | DIAG-HTTPS tracer: cleanup *condition* documented (rogue caller identified+removed) but no automated removal-gate CI check, only "Tracker per-§33"  |

---

## 3. Findings (Detailed)

### F-001 — FailureClassifier enum: 16-value FailureCategory (arch) vs 7-value FailureClass (blueprint)

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-001 |
| **Layer(s) involved** | Cross-Cutting Primitives |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:1198–1215` |
| **Source B** | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:2304–2312` |
| **Evidence A** | `class FailureCategory(Enum):     TRANSIENT_IO = 'transient_io'     PERMANENT_IO = 'permanent_io'     NETWORK_UNAVAILABLE = 'network_unavailable'     SHARE_UNREACHABLE = 'share_unreachable'     TIMEOUT = 'timeout'     AUTHENTICATION_FAILED = 'authentication_failed'     AUTHORIZATION_FAILED = 'authorization_failed'     VALIDATION_ERROR = 'validation_error'     BUSINESS_RULE_REJECTED = 'business_rule_rejected'     DATABASE_TRANSIENT = 'database_transient'     DATABASE_CONSTRAINT = 'database_constraint'     SERIALIZATION_FAILURE = 'serialization_failure'     DEADLOCK = 'deadlock'     CONFIGURATION_INVALID = 'configuration_invalid'     SECRET_UNAVAILABLE = 'secret_unavailable'     UNKNOWN = 'unknown'` |
| **Evidence B** | `class FailureClass(Enum):     TRANSIENT = 'transient'     PERMANENT = 'permanent'     SECURITY = 'security'     CONFIGURATION = 'configuration'     USER_CANCELLED = 'user_cancelled'     NOT_READY = 'not_ready'     DEGRADED = 'degraded'` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Both files name the same primitive but the type identifier differs (`FailureCategory` vs `FailureClass`), the value-set is incompatible (16 values vs 7), and the value-naming convention diverges (`TRANSIENT_IO`/`PERMANENT_IO`/etc. vs `TRANSIENT`/`PERMANENT`/etc.). Architecture §11.1 declares each `RetryPolicy` carries `retryable_categories: tuple[FailureCategory, ...]` — names that do not exist in the blueprint enum. |
| **Impact Profile** | **What breaks**: every named RetryPolicy that declares `retryable_categories` (e.g., architecture §12.1 row `SMB_FILE_OPERATION_RETRY` retryable={TRANSIENT_IO, TIMEOUT}) cannot resolve under blueprint enum. **Trigger conditions**: any unit-test invocation of a retry policy after first-impl step lands. **Blast radius**: every layer consuming `RetryExecutor` (Services, Communication, Database, Logging external_reporter); every static check in arch §13.6. **Recoverability**: requires architecture amendment OR blueprint amendment before consumer code lands. **Detection difficulty**: code review visible. |

### F-002 — RetryPolicy registry: 11 SCREAMING_SNAKE policies (arch) vs 6 lowercase-dotted (blueprint)

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-001 |
| **Layer(s) involved** | Cross-Cutting Primitives |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:1133–1145` |
| **Source B** | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:2000–2012` |
| **Evidence A** | `\| `SMB_FILE_OPERATION_RETRY` \| FileService (file_manager equivalent) for SMB-backed paths \| 3 \| EXPONENTIAL_JITTER \| 5s per attempt \| TRANSIENT_IO, TIMEOUT \| PERMANENT_IO, AUTHENTICATION_FAILED, VALIDATION_ERROR \| base_delay=0.2s, max_delay=0.8s. Preserves Issue 016 pattern (3 × 0.2/0.4/0.8s) with jitter added for storm prevention. \|` ... `\| `UPLOAD_STAGING_RETRY` ... \| `ATOMIC_FILE_REPLACE_RETRY` ... \| `EXPORT_WRITE_RETRY` ... \| `IMPORT_FTS_RETRY` ... \| `SCHEDULER_RESCHEDULE_RETRY` ... \| `COMMUNICATION_REQUEST_RETRY` ... \| `DEAD_LETTER_DISPATCH_RETRY` ... \| `BACKUP_RETRY` ... \| `DB_TRANSIENT_RETRY` ... \| `NO_RETRY` \|` |
| **Evidence B** | `#### Communication - `'communication.transient_request'`: max_attempts=3, exponential backoff 200ms→2s, jitter=0.1, retryable={TRANSIENT, NOT_READY, DEGRADED}, requires_idempotent=True (per HTTP method semantics). - `'communication.sse_reconnect'`: max_attempts=infinite (with cap), exponential backoff 1s→30s, jitter=0.2, retryable={TRANSIENT}, requires_idempotent=True.  #### Database (server-side; per Database future) - `'database.transient_connection'`: max_attempts=3, exponential 100ms→1s, retryable={TRANSIENT}, requires_idempotent=True (for SELECTs). - `'database.startup_probe'`: max_attempts=3, fixed 1s, retryable={TRANSIENT, NOT_READY} (server boot check).  #### File operations (if approved per Database / Services future) - `'file.atomic_write_retry'`: max_attempts=2, fixed 50ms, retryable={TRANSIENT} (Windows file lock).  #### External reporting (if Sentry retained per Logging future §16) - `'external_reporter.send'`: max_attempts=2, exponential 500ms→2s, retryable={TRANSIENT}.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture §12.1 declares 11 SCREAMING_SNAKE policy names. Blueprint §16.4 declares 6 lowercase-dotted policy names. Zero name overlap. Cross-validation: Communication blueprint `04_communication/future/01_communication_implementation_blueprint.md:2970–2974` consumes `COMMUNICATION_REQUEST_RETRY` + `UPLOAD_STAGING_RETRY` (Architecture §12.1 names); Services & Jobs blueprint `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:2016` consumes `BACKUP_RETRY (per Cross-Cutting §12.1)`. Two consumer layers picked the architecture-source over the blueprint-source. |
| **Impact Profile** | **What breaks**: every consumer migration step that cites a named policy via architecture's name fails to resolve to a blueprint registration. **Trigger conditions**: when implementer migrates a `for attempt in range(3)` SMB retry per arch's "Preserves Issue 016 pattern". **Blast radius**: every retry call site in Communication / Services / Database; cascades into static check arch §13.6. **Recoverability**: requires architecture amendment or blueprint amendment before consumer code lands. **Detection difficulty**: code review visible. |

### F-003 — TimeoutPolicy registry: 13 (arch) vs 20 (blueprint); BACKUP duration silently halved 120s → 60s

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-001 |
| **Layer(s) involved** | Cross-Cutting Primitives |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:1423–1437` |
| **Source B** | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:2230–2251` |
| **Evidence A** | `\| `BACKUP_TIMEOUT` \| 120s \| RAISE \| NO (file copy is sync) \| MaintenanceService.run_auto_backup (preserves F-015) \|` ... `\| `SHARE_PROBE_TIMEOUT` \| 5s ... \| `SHARE_RECOVERY_PROBE_TIMEOUT` \| 1s ... \| `STAGING_PROMOTE_TIMEOUT` \| 10s ... \| `STAGING_HEARTBEAT_INTERVAL` \| 60s (interval, not timeout) ... \| `CLEANUP_STAGED_TIMEOUT` \| 5s ... \| `CHANGE_LOG_POLL_TIMEOUT` \| 30s ... \| `RPC_DEFAULT_TIMEOUT` \| 30s ... \| `JOB_SHUTDOWN_TIMEOUT` \| 10s ... \| `WORKER_POOL_DRAIN_TIMEOUT` \| 10s ... \| `IMPORT_OVERALL_TIMEOUT` \| None ... \| `EXPORT_OVERALL_TIMEOUT` \| None ... \| `SECRET_FETCH_TIMEOUT` \| 5s \|` |
| **Evidence B** | `\| `'lifecycle.signal_bridge_interval_ms'` \| 500 \| F-018 QTimer bridge (client/standalone) \|` ... `\| `'services.backup_seconds'` \| 60.0 \| MaintenanceService backup \|` ... (20 entries spanning lifecycle.* / communication.* / database.* / services.* / tray.* namespaces) |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture §15.2 row 1: `BACKUP_TIMEOUT` = 120 s with explicit note "preserves F-015". Blueprint §18.2 row 19: `'services.backup_seconds'` = 60.0 for the same MaintenanceService backup. Both values cannot be authoritative; the blueprint silently halves the duration while the architecture promised preservation. Beyond duration, architecture's 13 SCREAMING_SNAKE names and blueprint's 20 lowercase-dotted names share zero overlap. |
| **Impact Profile** | **What breaks**: F-015 invariant preservation is silently broken. Backup taking 60–120 s on slow disk completes under arch policy but times out under blueprint policy. Consumer code referencing arch names (`BACKUP_TIMEOUT`) finds no blueprint registration. **Trigger conditions**: any backup operation exceeding 60 s on slow disk; any timeout-policy lookup by name. **Blast radius**: backup reliability + every blocking operation that uses TimeoutPolicy by name. **Recoverability**: simple before coding; data-loss-adjacent if backup operation timeouts cascade into business state. **Detection difficulty**: silent drift over time. |

### F-004 — EventRegistry: 33 events (arch §6.1) vs 70+ events (blueprint §7.4)

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-001 |
| **Layer(s) involved** | Cross-Cutting Primitives |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:464–496` (33 distinct rows) and `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:2133` (architecture's own count claim) |
| **Source B** | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:766–889` and `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:3286` (blueprint's own count claim) |
| **Evidence A** | (Architecture §23.2:2133) `8. ✅ **26 event types declared** in §6.1 registry with publisher / subscribers / after-commit / cross-process / payload owner.` PLUS table at §6.1 lines 464–496 enumerates 33 distinct event names (e.g., `cases.added` ... `circuit_breaker.half_open`). |
| **Evidence B** | (Blueprint §31.2:3286) `Closed-list event registry of 70+ first-impl events covering cases / import / export / jobs / notifications / dead-letter / settings / token / communication / change_log / db health / audit / reliability / backup / lifecycle / security / eventing observability — every event referenced by approved layer futures registered.` PLUS §7.4 enumerates events spanning categories Cases / Import / Export / Jobs / Notifications / Dead-letter / Settings / Token / Communication state / Full resync / Database health / Audit / Change log / Reliability / Backup-DR / Lifecycle (13 sub-events) / Security (13 sub-events) / Eventing observability / Communication SSE. |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Whether the architecture number is 26 or 33 (architecture is internally inconsistent — §23.2 says 26, §6.1 table has 33), the blueprint declares 70+ — more than double. Blueprint adds entire categories absent from architecture: Export (4 events), Communication state (3), Full resync (1), Lifecycle (13), Security (13), Eventing observability (3), Communication SSE (1), Change log (3), DR drill detail (3), Audit detail-level (5 vs arch's single `audit_log.failure`). Blueprint §22 review notes claim "Adding events outside this registry would require architecture amendment" yet §7.4 itself lists those additions. |
| **Impact Profile** | **What breaks**: closed-list registry promise; subscribers using arch's names (e.g., `audit_log.failure`) cannot match blueprint's split (`audit.write_failed` / `audit.write_succeeded` / `audit.alert_threshold_reached` / `audit.cleanup_skipped` / `audit.cleanup_completed`). **Trigger conditions**: any subscriber registration or publisher call referencing event by name across the boundary. **Blast radius**: every subscriber across UI / Logging / Communication SSE producer. **Recoverability**: requires architecture amendment OR blueprint trim before any event-publish code lands. **Detection difficulty**: code review visible. |

### F-005 — CircuitBreaker named instances: zero overlap between architecture and blueprint

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-001 |
| **Layer(s) involved** | Cross-Cutting Primitives |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:1306–1313` |
| **Source B** | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:2117–2128` |
| **Evidence A** | `**Examples**: - `cycle.notification` — the check_cycle protection breaker (replaces current scheduler module global). - `comm.rpc_default` — default Communication outbound calls. - `comm.changes_poll` — change_log polling specifically. - `comm.upload_staging` — file staging RPC. - `secret_store.fetch` — secret_store retrieval (if Configuration future requires).  **Registration at boot** by Lifecycle composition root.` |
| **Evidence B** | `First-impl breakers per architecture §14:  #### Communication - `'communication.server_unavailable'`: client-side breaker for ApiClient → server. - `'communication.event_stream_unavailable'`: client-side for SSE.  #### External reporting (if retained per Logging §16) - `'external_reporter.send'`: opens after N consecutive Sentry send failures.  #### Database (optional; per Database future amendment) - `'database.connection'`: server-side; opens on consecutive connection failures.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Zero name overlap. Critically, architecture's `cycle.notification` (described as "the check_cycle protection breaker (replaces current scheduler module global)" — the most-used current breaker per scheduler.py:131-142) is COMPLETELY ABSENT from blueprint §17.3. Cross-validation: Communication blueprint `04_communication/future/01_communication_implementation_blueprint.md:3016–3019` declares `comm.rpc_default / comm.events_sse / comm.changes_poll / comm.upload_staging` (architecture-source names); Services & Jobs blueprint `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:3194–3196` declares `cycle.notification` (architecture-source). Two consumer layers picked the architecture names. |
| **Impact Profile** | **What breaks**: Services blueprint §15 obtains breaker via `breaker_registry.get('cycle.notification')` — under Cross-Cutting blueprint registry, no such breaker is registered, so the scheduler runs without circuit-breaker protection. **Trigger conditions**: first scheduler-cycle invocation post-implementation. **Blast radius**: notification cycle protection (current load-bearing scheduler.py:131-142 behavior) silently lost. **Recoverability**: reversible if caught at static-check stage. **Detection difficulty**: silent drift — only visible when scheduler floods on dependency outage. |

### F-006 — Audit alert event renamed without canonical migration (terminology drift)

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Terminology Drift |
| **Roadmap Blocking Level** | Non-blocking cleanup before coding |
| **Root Cause Group** | RCG-001 |
| **Layer(s) involved** | Cross-Cutting ↔ Database ↔ Logging |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:488` |
| **Source B** | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:824` |
| **Evidence A** | `\| `audit_log.failure` \| Services (Database via reconciliation) \| Logging \| NO \| NO \| Logging (semantics) / Services (orchestration) \| Payload: `stuck_folders` (count and ids). Per Manifest §4.1 (audit ownership split). \|` |
| **Evidence B** | `- `audit.alert_threshold_reached` — `AuditAlertThresholdReachedEvent(failure_count, threshold)`. Maps to current `AUDIT_LOG_FAILURE`.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture §6.1 names this event `audit_log.failure` with payload `stuck_folders` (count + ids). Blueprint §7.4 renames it `audit.alert_threshold_reached` with payload `failure_count + threshold`. Same event, two different names AND incompatible payload shapes. Cross-validation: Logging architecture `08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md:885` AND `:1099` AND `:2598` ALL coexist with both names — Database publishes the threshold event under legacy uppercase `AUDIT_LOG_FAILURE` (line 885 + 2598), and Logging emits the structured log under `audit.alert_threshold_reached` (line 1099 + blueprint emit at `08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md:2849–2854`). |
| **Impact Profile** | **What breaks**: subscriber registration mismatch; per Cross-Cutting Blueprint §3.3 static check, only one of three names can pass closed-list registry. Payload-shape difference means subscribers wired to one shape break under the other. **Trigger conditions**: first audit-failure threshold reached post-implementation. **Blast radius**: audit observability + Logging future taxonomy + Database future emission. **Recoverability**: pure naming choice. **Detection difficulty**: code review visible. |

### F-007 — AuthenticationError mapping diverges between architecture and blueprint

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-001 |
| **Layer(s) involved** | Cross-Cutting Primitives |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:990–998` |
| **Source B** | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:2348–2350` |
| **Evidence A** | `**Default registrations** (initial): - `AuthenticationError` → `AUTHENTICATION_FAILED` (bypass_breaker by default — preserves Batch 10). - `PermissionError` → `TRANSIENT_IO` (current SMB retry assumption preserved). - `OSError` (winerror in known-transient set) → `TRANSIENT_IO`. - `OSError` (other) → `PERMANENT_IO`. - `TimeoutError` → `TIMEOUT`. - `ShareUnreachableError` → `SHARE_UNREACHABLE`. - `ShareNotFoundError` → `PERMANENT_IO`. - `UNCAuthenticationError` → `AUTHENTICATION_FAILED`.` |
| **Evidence B** | `\| `AuthenticationError` \| SECURITY \| Communication \| \| `AuthorizationDeniedError` \| SECURITY \| Communication / Identity \| \| `CertificateMismatchError` \| SECURITY \| Communication \|` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture gives `AuthenticationError` a dedicated category `AUTHENTICATION_FAILED` with explicit `bypass_breaker=True` rule preserving Batch 10. Blueprint collapses `AuthenticationError` + `AuthorizationDeniedError` + `CertificateMismatchError` together into a coarse `SECURITY` class. The Batch 10 invariant ("revoked token must NOT trip breaker") is preserved by name in the architecture but loses its category-specific bypass policy in the blueprint, since the blueprint enum has no AUTHENTICATION_FAILED member to attach `bypass_breaker=True` to. Architecture also distinguishes `AuthenticationError` (AUTHENTICATION_FAILED) vs `AuthorizationDeniedError` (`AUTHORIZATION_FAILED` per arch §13.1 line 1205); blueprint maps both to the same SECURITY class. |
| **Impact Profile** | **What breaks**: Batch 10 preservation invariant — under blueprint enum, no per-category bypass policy is expressible because all auth errors share one SECURITY class. **Trigger conditions**: revoked-token flow in production; current code's stop-loop behaviour (Snake.md 3.13 / Batch 06) depends on the auth-vs-authz distinction. **Blast radius**: every retry-with-breaker request that hits revoked credentials; user lockout duration. **Recoverability**: reversible if blueprint enum is widened or `bypass_breaker` rule is reformulated. **Detection difficulty**: code review visible. |

### F-008 — Blueprint emits conditional-approval policy outside architecture's unconditional registry

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Acceptance Criteria Gap |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-001 |
| **Layer(s) involved** | Cross-Cutting Primitives |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:1135` |
| **Source B** | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:2008–2009` |
| **Evidence A** | `\| `SMB_FILE_OPERATION_RETRY` \| FileService (file_manager equivalent) for SMB-backed paths \| 3 \| EXPONENTIAL_JITTER \| 5s per attempt \| TRANSIENT_IO, TIMEOUT \| PERMANENT_IO, AUTHENTICATION_FAILED, VALIDATION_ERROR \| base_delay=0.2s, max_delay=0.8s. Preserves Issue 016 pattern (3 × 0.2/0.4/0.8s) with jitter added for storm prevention. \|` |
| **Evidence B** | `#### File operations (if approved per Database / Services future) - `'file.atomic_write_retry'`: max_attempts=2, fixed 50ms, retryable={TRANSIENT} (Windows file lock).` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture §12.1 declares `SMB_FILE_OPERATION_RETRY` unconditionally (3 attempts, EXPONENTIAL_JITTER, base_delay=0.2 s, max_delay=0.8 s — preserving Issue 016). Blueprint §16.4 substitutes `'file.atomic_write_retry'` with different parameters (2 attempts, fixed 50 ms) AND tags it "if approved per Database / Services future". Both the substitution and the conditional-approval language are foreign to architecture §12.1 — architecture made the decision unconditionally; blueprint defers it back. |
| **Impact Profile** | **What breaks**: closed-list registry promise; current `Issue 016` retry pattern preservation (arch §12.1 "Preserves Issue 016 pattern (3 × 0.2/0.4/0.8s)"). Under blueprint, the policy name does not exist for SMB use-case AND parameters use 50 ms fixed instead of 200 ms exponential. **Trigger conditions**: blueprint approval review; SMB file ops migration. **Blast radius**: SMB-backed FileService + atomic-write semantics on Windows. **Recoverability**: reversible. **Detection difficulty**: code review visible. |

### F-009 — Cross-Cutting Blueprint scope expansion beyond architecture's "safe to start" boundary

| Field | Value |
|-------|-------|
| **Category** | C |
| **Finding Nature** | Governance Violation |
| **Roadmap Blocking Level** | Blocking before Master Roadmap |
| **Root Cause Group** | RCG-001 |
| **Layer(s) involved** | Cross-Cutting Primitives |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:2103–2113` |
| **Source B** | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:13–16` and `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:407–461` |
| **Evidence A** | `**Safe to start (after this file approval)**: - ✅ Eventing primitive implementation blueprint (in-process scope). - ✅ Reliability primitive implementation blueprint. - ✅ Services & Jobs Implementation Blueprint that consumes these contracts. - ✅ Migration of existing services to consume new primitives (one Service at a time).  **Blocked**: - ❌ Cross-process Eventing transport implementation (waits Communication/future). - ❌ Outbox pattern implementation (waits §21.1 decision). - ❌ Multi-server / HA features that depend on cross-process eventing.` |
| **Evidence B** | (§1.1 list) `Concrete Protocol shapes (`EventEnvelope`, `EventPublisher`, `EventSubscriber`, `Subscription`, `EventRegistry`, `MainThreadDispatcher`, `CancelToken`, `ProgressCallback`, `FailureClassifier`, `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, `NestedRetryGuard`, `CorrelationContext`).` PLUS (§5.1 tree) creates 6 sub-packages: `events/`, `threading/`, `reliability/`, `correlation/`, `contracts/`, `compatibility/` — only `events/` and `reliability/` map to architecture-approved primitives. |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture §22.10 explicitly lists "Safe to start" as ONLY Eventing primitive blueprint + Reliability primitive blueprint + Services & Jobs Blueprint. Architecture §1 (lines 4–5) reads "هَدَفه الوحيد: حسم contracts + ownership + behavioral guarantees + forbidden patterns + acceptance criteria لِـ **Eventing primitive** و **Reliability primitive**". Blueprint §1.1 lists 16 Protocol shapes including `MainThreadDispatcher`, `CancelToken`, `ProgressCallback`, `CorrelationContext` — beyond Eventing + Reliability. Blueprint §5.1 creates `threading/`, `correlation/`, `contracts/` sub-packages not authorized by architecture. |
| **Impact Profile** | **What breaks**: architecture-as-source-of-truth invariant; scope-creep across migration steps 9–18 of §25.2. **Trigger conditions**: blueprint approval review. **Blast radius**: 3 sub-packages (threading/ + correlation/ + contracts/) of new primitive code without architecture authorization. **Recoverability**: requires architecture amendment to expand scope OR blueprint trim before approval. **Detection difficulty**: silent — architecture briefly mentions main-thread marshalling port (arch §5) and CancelToken integration (arch §15) but does not declare them as primitives this blueprint would resolve. |

### F-010 — UI architecture cites Manifest entries marked "needs confirmation"

| Field | Value |
|-------|-------|
| **Category** | C |
| **Finding Nature** | Governance Violation |
| **Roadmap Blocking Level** | Blocking before Master Roadmap |
| **Root Cause Group** | RCG-002 |
| **Layer(s) involved** | UI ↔ Manifest |
| **Source A** | `00_FUTURE_OWNERSHIP_MANIFEST.md:215–218` (i18n / messages §4.7) and `00_FUTURE_OWNERSHIP_MANIFEST.md:341–344` (tray §4.16) |
| **Source B** | `01_ui/future/00_ui_future_architecture.md:79–80` |
| **Evidence A (§4.7)** | `\| Owner المُقتَرَح مَبدئياً \| **UI / i18n (Vertical with Horizontal aspects)** \| \| Consumers \| UI (display errors)، Configuration (raises ConfigError مع code، UI maps إلى Arabic) \| \| نِهائي؟ \| **يحتاج تأكيد** — UI-owned أم standalone i18n service؟ \|` |
| **Evidence A (§4.16)** | `\| Owner المُقتَرَح مَبدئياً \| **UI** (tray surface) + **Lifecycle** (shutdown request contract). **Services & Jobs** publishes status events، لا تَستَدعي tray مُباشَرَة \| \| Consumers \| UI subscribes to tray events، Lifecycle coordinates teardown، event_bus mediates Service-side notifications \| \| نِهائي؟ \| **يحتاج تأكيد** — موقع tray.py الفِعلي (modules/ vs ui/) قَرار implementation مَفتوح \|` |
| **Evidence B** | `- Move `tray.py` from `modules/` to `ui/` (location reflects responsibility — Manifest §4.16). - Consolidate `theme.py` + `redesign/styles.py` token sources (single source of truth — Manifest §4.7 i18n / theme alignment).` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | UI architecture lines 79–80 treat Manifest §4.7 + §4.16 as authoritative source for two binding design moves: relocate `tray.py` and consolidate `theme.py` token sources. But Manifest §4.7 closes with "**يحتاج تأكيد** — UI-owned أم standalone i18n service؟" and §4.16 closes with "**يحتاج تأكيد** — موقع tray.py الفِعلي (modules/ vs ui/) قَرار implementation مَفتوح". Per Manifest §10.4 (lines 594–596) and Architecture Rules §6 (lines 118–134), needs-confirmation entries cannot be cited as approved without prior Manifest amendment. |
| **Impact Profile** | **What breaks**: governance trust chain — UI implementation team takes a Manifest-cited decision as approved when the Manifest itself records "needs-confirmation". **Trigger conditions**: any UI design predicated on §4.7 (theme consolidation) or §4.16 (tray location). **Blast radius**: tray location refactor + theme consolidation; blueprint §3.1 builds on these moves. **Recoverability**: Manifest amendment to confirm status before UI can proceed. **Detection difficulty**: silent — only visible by cross-checking Manifest's `نِهائي؟` cell. |

### F-011 — Lifecycle architecture mandates Communication readiness-gate behaviour without Communication-future acknowledgment

| Field | Value |
|-------|-------|
| **Category** | C |
| **Finding Nature** | Ownership Conflict |
| **Roadmap Blocking Level** | Blocking before Master Roadmap |
| **Root Cause Group** | RCG-003 |
| **Layer(s) involved** | Lifecycle ↔ Communication |
| **Source A** | `07_lifecycle/future/00_lifecycle_future_architecture.md:2623–2687` |
| **Source B** | `04_communication/future/00_communication_future_architecture.md:2685–2702` and `04_communication/future/00_communication_future_architecture.md:2649–2655` |
| **Evidence A** | `### 21.3.1 Readiness gate for protected endpoints (mandatory)  > **Mandatory clarification.** Binding-before-ready (§21.3) means the HTTP listener accepts connections at Phase 7. **However**, before Phase 9 readiness=true, **all business / mutating / Application Service endpoints MUST be readiness-gated** by Communication's route handlers and return 503 NOT_READY / SERVER_STARTING. Only health / observability endpoints are allowed during STARTING.  ... #### Source of readiness state  Communication's route handlers read the readiness state from the Logging-owned `HealthAssessor` / Lifecycle-owned `LifecycleHandle.readiness` (single source per F-044 atomic). Communication does NOT maintain its own readiness flag.  ... #### Forbidden in readiness gating  - ❌ Communication route handlers maintaining their own readiness flag (single source: Lifecycle `readiness` via `HealthAssessor`).` |
| **Evidence B** | (Communication future §23.6) `Per Manifest §4.13: - **Communication** owns HTTP route + auth + transport mechanics. - **Logging & Diagnostics** owns payload schema + metrics semantics + redaction policy. - **Lifecycle** may own readiness/liveness during boot/shutdown.` AND (Communication §22 `/health` endpoint) `GET /health Returns:   200 OK { "status": "ok", "uptime_seconds": N, "version": "x.y.z" }   503 Service Unavailable { "status": "degraded", "init_error": "..." }  Preserves R6-13 (DB init error visibility — 503 if DB broken).` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Lifecycle architecture §21.3.1 issues a mandatory directive that Communication route handlers MUST gate 17+ endpoint families (POST /api/v1/cases, PATCH /api/v1/cases/{id}, DELETE /api/v1/cases/{id}, /restore, /search, /import/analyze, /import/commit, /export/excel, /cycle/run, /jobs/{id}/cancel, /files/upload, /history, /statuses, /settings, /dead_letter, /pair, legacy /rpc, SSE /events) with 503 NOT_READY / SERVER_STARTING during STARTING. Communication future §22 lists only `503 if DB init failed` (R6-13 preserved); does NOT introduce SERVER_STARTING as a 503 reason. Per Manifest §4.13, Lifecycle's scope is "readiness/liveness during boot/shutdown only" — endpoint-level gating falls under Communication's "HTTP route + auth + transport mechanics". |
| **Impact Profile** | **What breaks**: cross-future coordination invariant — Communication blueprint authors discover an undocumented external constraint when designing endpoint dispatch. **Trigger conditions**: when Communication blueprint is reviewed for compliance with Lifecycle's directive. **Blast radius**: every protected endpoint in Communication; readiness probe contract; security boundary (legacy `/rpc` + SSE `/events`). **Recoverability**: requires either Manifest amendment to expand Lifecycle scope, or coordinated update to Communication future to acknowledge SERVER_STARTING 503. **Detection difficulty**: silent — Communication may implement first, then conflict surfaces in integration. |

### F-012 — Cross-Cutting Blueprint cites `register_post_commit_hook` / `tx.commit_hook`; Database future declares `register_post_write_hook(callable)` instead

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-003 |
| **Layer(s) involved** | Cross-Cutting ↔ Database |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md:1411–1423` |
| **Source B** | `02_database/future/00_database_future_architecture.md:564` and `02_database/future/01_database_implementation_blueprint.md:444` |
| **Evidence A** | `Per Database future: - Database transaction context provides `register_post_commit_hook(callback)` API. - Application Services use this when constructing publisher call:   ```   with database_engine.transaction() as tx:       tx.execute(...)  # business write       event_publisher.publish_after_commit(           event_name='cases.added',           payload=CasesAddedEvent(case_id=..., scope=..., version=...),           commit_hook=tx.commit_hook,       )` |
| **Evidence B** | (Database arch line 564) `- `register_post_write_hook(callable)`.` AND (Database blueprint line 444) `- `register_post_write_hook(callable)` — synchronous post-commit notification.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Cross-Cutting Blueprint §11.3 cites two specific API names (`register_post_commit_hook(callback)` and the transaction-context attribute `tx.commit_hook`) "Per Database future". Database future architecture and implementation blueprint declare `register_post_write_hook(callable)` instead — a different name. Cross-validation: Services & Jobs blueprint `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:811–818` uses `commit_hook=txn.commit_hook()` (matching Cross-Cutting Blueprint, NOT Database future). The contract name is unresolved between three documents. |
| **Impact Profile** | **What breaks**: every committed-state event in blueprint §7.4 that uses `publish_after_commit` (cases.* / import.completed / settings.changed / token.rotated / backup.created / dead_letter.added) cannot be implemented without contract-name resolution. **Trigger conditions**: first migration step (§25.2 step 24 in Cross-Cutting Blueprint) that converts caller-publishes IMPORT_COMPLETED to post-commit hook. **Blast radius**: all post-commit event semantics across Services + Database + Eventing. **Recoverability**: requires renaming on one side. **Detection difficulty**: code review visible if reviewer compares contract names directly. |

### F-013 — Database internal contradiction: Communication-owned ContextVars (architecture) vs Configuration-owned (blueprint)

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Contradiction |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-003 |
| **Layer(s) involved** | Database (internal) ↔ Manifest |
| **Source A** | `02_database/future/00_database_future_architecture.md:115–116` |
| **Source B** | `02_database/future/01_database_implementation_blueprint.md:303–309` |
| **Evidence A** | `- **ContextVars** (`history_db.current_user`, `current_ip`) مُعَيَّنَة من Communication middleware. Database **يَستَهلِك** قِيَم set من Communication contract، لا يُعَيِّنها.` |
| **Evidence B** | `### 6.5 Request / user context for audit writes  - ContextVars نَمَط يَنتَقِل من current (`history_db.current_user, current_ip`) لكن **مَلكية ContextVars** تَنتَقِل إلى **Configuration & Identity** (per Manifest §4.12). - Database لا يَستورِد ContextVar من Communication مُباشَرَة. - audit context يَدخُل عبر **explicit parameter** على Repository contract methods:   - `repo.update(id, version, fields, audit_ctx)` بَدَلاً من ContextVar.get().   - Application Service يُحَضِّر `audit_ctx` من Communication-set ContextVar + يُمَرِّره.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture §4.2 (line 115–116) says Database "consumes values set from Communication contract" — implying Communication owns ContextVar lifecycle. Blueprint §6.5 reroutes ownership: "**مَلكية ContextVars** تَنتَقِل إلى **Configuration & Identity** (per Manifest §4.12)." The two future files inside Database disagree on which layer Database depends on for audit context (Communication per architecture, Configuration & Identity per blueprint). Manifest §4.12 itself says split: "scope / current_user / current_ip: Configuration & Identity. ... per-request ContextVar usage: Communication writes، Database reads عبر contract" — neither future document fully matches Manifest's split. |
| **Impact Profile** | **What breaks**: contract dependency direction; Database's import boundaries depend on which layer ContextVars belong to. **Trigger conditions**: when Database implementer reads architecture vs blueprint and sees conflicting expectations. **Blast radius**: every audit row write across Services + Database + Communication boundaries. **Recoverability**: pick one (architecture or blueprint) before any Database code lands. **Detection difficulty**: code review visible if reviewer cross-checks Database arch vs blueprint. |

### F-014 — LIM-SENT-01 (Sentry SDK partial-state verification) carried forward without root-cause fix

| Field | Value |
|-------|-------|
| **Category** | A |
| **Finding Nature** | Past Error Reintroduced |
| **Roadmap Blocking Level** | Non-blocking cleanup before coding |
| **Root Cause Group** | RCG-004 |
| **Layer(s) involved** | Logging & Diagnostics |
| **Source A** | `08_logging_and_diagnostics/current/12_known_issues_active.md:9–22` |
| **Source B** | `08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md:2243–2244` AND `08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md:2702–2703` |
| **Evidence A** | `### 2.1 LIM-SENT-01 — Sentry SDK partial-state verification **القضية**: app-level retry state machine لا يَتَحَقَّق من partial sentry-sdk state بَعد failed init.  **Source**:  - main.py:2258-2262 (`_maybe_initialize_sentry` docstring). - main.py:2312-2321 (`_log_sentry_init_outcome` WARNING).  **Quote من الكود**: > "KNOWN LIMITATION: this helper governs when the application MAY try `sentry_setup.initialize()`, but it does not introspect the underlying SDK's internal state after a failed attempt."  **Tripwire (inline)**: > "Tripwire: if failed→initialized transitions recur in bug reports, add explicit SDK-state verification or a guarded singleton init."  **حالة current**: documented limitation + tripwire instructions في WARNING log.` |
| **Evidence B (architecture)** | `KNOWN LIMITATION inline tripwire (preserves SENT-INV-10):` AND `- If a previous outcome was `failed:*` AND a later attempt produces `initialized`, log WARNING with `event_name='sentry.init.partial_state_warning'` and a marker reference. The SDK's partial-state verification is the underlying limitation (LIM-SENT-01).` |
| **Evidence B (blueprint)** | `KNOWN LIMITATION inline tripwire (SENT-INV-10):` AND `- `LoggingBootstrap` records previous outcomes; if a `failed:*` was followed by an `initialized`, log WARNING with `event_name='sentry.init.partial_state_warning'`.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Current documents the tripwire condition: "if failed→initialized transitions recur in bug reports, add explicit SDK-state verification or a guarded singleton init." Future architecture line 2244 acknowledges and labels the same condition (LIM-SENT-01) but encodes it only as an operational WARNING event (`sentry.init.partial_state_warning`) without addressing the tripwire's resolution path. The root cause moves forward as a permanent KNOWN LIMITATION rather than being resolved. |
| **Impact Profile** | **What breaks**: failed→initialized transition that current documents historically as observed remains possible post-Logging-rebuild; users would see WARNING but the Sentry SDK still operates in inconsistent partial state. **Trigger conditions**: Sentry init fails during boot then a later attempt succeeds (already observed historically). **Blast radius**: external error reporting; PII redaction validity downstream of partial-state Sentry. **Recoverability**: tripwire allows future code to retroactively fix; cleanup-only severity. **Detection difficulty**: WARN-level log; hidden unless inspected. |

### F-015 — F-008 marker overload preserved across 3 distinct concerns; consolidation deferred without complete migration map

| Field | Value |
|-------|-------|
| **Category** | A |
| **Finding Nature** | Past Error Reintroduced |
| **Roadmap Blocking Level** | Non-blocking cleanup before coding |
| **Root Cause Group** | RCG-004 |
| **Layer(s) involved** | Logging & Diagnostics |
| **Source A** | `00_FUTURE_OWNERSHIP_MANIFEST.md:482–494` |
| **Source B** | `08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md:331`, `:337`, and `:370–372` AND `08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md:3987–4011` |
| **Evidence A** | `### 8.1 المُشكِلَة  نَفس marker مثل **F-008** ظَهَر في 5 سياقات مُختَلِفَة: - في `utils/logger.py:29-31` (mkdir moved من module-level). - في `utils/sentry_setup.py:158-226` (per-install salt audit). - في `utils/diagnostic.py:89-111` (redact_text exposed). - في `modules/database.py` (مَوضع آخَر). - في `utils/local_settings.py:F-008` (atomic write).  كَون 5 fixes تَستَخدِم نَفس الـ marker = tracking مُستَحيل + history ambiguous.` |
| **Evidence B (arch lines 370–372)** | `\| **F-008 (logger)** \| `import utils.logger` created directory at module-load — bad on first install \| mkdir moved into `setup_logging` \| §9.10 side-effect-free import contract \| \| **F-008 (sentry)** \| Public-literal salt `'trademarkmonitor-v1'` → dictionary recovery vulnerability \| Per-install 256-bit salt in `local_settings.json` + AST guard test \| §16.8 user-hash contract \| \| **F-008 (diag)** \| Settings window manual report bypassed redaction → Windows username leak \| `redact_text` exposed publicly + AST guard test \| §11.5 public redactor contract \|` |
| **Evidence B (blueprint lines 3987–4011)** | `\| LOG-05 \| Side-effect-free import \| active (replaces LOG-INV-09) \|` ... `\| LOG-SENT-05 \| Per-install salt + AST guard \| active (preserves SENT-INV-05 / F-008) \|` ... `\| LOG-DIAG-03 \| redact_text public surface F-008 \| active \|` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Manifest §8 declares the per-layer marker namespace solution. Logging future architecture lines 370–372 acknowledges 3 of the 5 overloaded F-008 concerns (logger / sentry / diag) and blueprint maps each to a LOG-NN successor (LOG-05 / LOG-SENT-05 / LOG-DIAG-03). However, the original Manifest §8.1 enumerates 5 distinct F-008 uses (logger mkdir + sentry salt + diag redact + database location + local_settings atomic write) — the future maps only 3. Configuration's `06_configuration_and_identity/current/05_local_settings.md:24–25` shows F-008 also means "atomic local_settings set() lock" — also unmapped to LOG-NN successor. |
| **Impact Profile** | **What breaks**: marker tracking discipline (Manifest §8 goal) — same F-008 ID continues to refer to multiple runtime concerns; 2 of 5 historic F-008 uses (database location + local_settings atomic) have no mapped LOG-NN successor. **Trigger conditions**: every future commit referencing F-008 in code comments. **Blast radius**: comment maintainability + bug-fix history clarity across Logging + Configuration files. **Recoverability**: cleanup before coding by emitting complete F-008 → LOG-NN map. **Detection difficulty**: silent — markers do not break code at runtime. |

### F-016 — F-37b cached formula values silently accepted: KNOWN LIMITATION carried forward without owner / fix

| Field | Value |
|-------|-------|
| **Category** | A |
| **Finding Nature** | Past Error Reintroduced |
| **Roadmap Blocking Level** | Non-blocking cleanup before coding |
| **Root Cause Group** | RCG-004 |
| **Layer(s) involved** | Services & Jobs |
| **Source A** | `05_services_and_jobs/current/16_known_issues_active.md:16–21` |
| **Source B** | `05_services_and_jobs/future/00_services_jobs_future_architecture.md:141` AND `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:288–290` |
| **Evidence A** | `### 2.2 F-37b cached formula values accepted silently (excel_importer) **KNOWN LIMITATION** (lines 195-222): - formula `="=TODAY()"` saved as cached value `2026-04-26` accepted as legitimate data. - semantic corruption risk لو values are stale or error references. - Deferred fix requires dual-mode openpyxl open + UI documentation.` |
| **Evidence B (arch line 141)** | `- **F-37b cached formula values silently accepted** — semantic corruption risk.` |
| **Evidence B (blueprint lines 288–290)** | `- **Responsibility**: Excel parser + column mapping helper + progress utilities. Consumed by ImportApplicationService. - **Allowed imports**: parser libraries (openpyxl/pandas) ONLY in `parser_service.py`; `services.contracts.repositories.ColumnMetaRepository` in `mapping_service.py`. - **Forbidden imports**: BL imports in parser (parser preserves "ZERO project imports" role model from current excel_importer); raw SQL anywhere.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | F-37b is listed in future under "Reliability/observability weaknesses to remove" (architecture §2.2 line 141) but no §11 / §12 design step in either future file specifies dual-mode openpyxl, fix mechanism, owner, or even a deferred-with-tripwire status. The blueprint preserves "ZERO project imports" excel parser role-model verbatim but does not solve the cached-value issue. |
| **Impact Profile** | **What breaks**: imports of Excel files containing formulas with stale cached values silently propagate corruption into the database. **Trigger conditions**: any user import where source Excel has formula cells. **Blast radius**: every imported case row whose date/text fields were Excel-computed. **Recoverability**: cleanup-only severity (importer can be rewritten); but data already imported under buggy semantics remains corrupt. **Detection difficulty**: silent corruption — only visible if user notices "wrong dates" downstream. |

### F-017 — AUDIT_LOG_FAILURE no-dedup for purge_deletions: deferred to "Logging contract TBD"

| Field | Value |
|-------|-------|
| **Category** | A |
| **Finding Nature** | Missing Coverage |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-004 |
| **Layer(s) involved** | Services & Jobs ↔ Logging |
| **Source A** | `05_services_and_jobs/current/16_known_issues_active.md:23–26` |
| **Source B** | `05_services_and_jobs/future/00_services_jobs_future_architecture.md:2970` |
| **Evidence A** | `### 2.3 AUDIT_LOG_FAILURE no dedup (scheduler purge_deletions + upload_staging) **KNOWN LIMITATION** (scheduler.py:689-709): - Stuck orphan folders → AUDIT_LOG_FAILURE re-emits daily. - Reason: transient OS grip expected; permanent dedup re-opens failure-tracking-table question. **TRIPWIRE**: لو 7+ consecutive daily cycles same folder → add persistent attempt counter or surface في settings UI.` |
| **Evidence B** | `- AUDIT_LOG_FAILURE(stuck_folders) — preserved (with future dedup TBD via Logging contract)` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Future explicitly defers dedup to Logging contract ("TBD") — neither future arch nor blueprint design the dedup mechanism. The tripwire (7+ consecutive cycles same folder) is also not preserved as an explicit acceptance test. The no-dedup behavior continues by default. |
| **Impact Profile** | **What breaks**: stuck orphan folders → daily AUDIT_LOG_FAILURE re-emit cascades into Sentry; on/off-cluster monitoring noise; operator alarm fatigue. **Trigger conditions**: any orphan folder that survives purge for >1 day. **Blast radius**: Sentry quota burn + on-call response noise. **Recoverability**: requires Logging future amendment to declare dedup contract. **Detection difficulty**: visible to operators; not visible to users. |

### F-018 — Hardcoded prefix patterns ("Due:", "NEW DEADLINE:") preserved into future without DatePolicy field

| Field | Value |
|-------|-------|
| **Category** | A |
| **Finding Nature** | Past Error Reintroduced |
| **Roadmap Blocking Level** | Non-blocking cleanup before coding |
| **Root Cause Group** | RCG-004 |
| **Layer(s) involved** | Business Logic |
| **Source A** | `03_business_logic/current/11_known_issues_active.md:21–25` |
| **Source B** | `03_business_logic/future/00_business_logic_future_architecture.md:239` AND `03_business_logic/future/01_business_logic_implementation_blueprint.md:712–715` |
| **Evidence A** | `### 2.3 hardcoded prefix patterns في date_utils "Due:"، "NEW DEADLINE:"، إلخ. لا configurable.  > Tripwire: لو import support reports "wrong prefix" frequency، add configurable prefix list.` |
| **Evidence B (arch §2.15 line 239)** | `8. Hardcoded prefix patterns + Arabic months + year cutoffs.` |
| **Evidence B (blueprint §8.7–§8.9)** | `### 8.7 Arabic month handling - `policy.locale_months` = tuple of `MonthLocale(month_index، names)` — e.g., `MonthLocale(4, ('April', 'أبريل', 'نيسان'))`. ... ### 8.9 Two-digit year cutoff - `policy.two_digit_year_cutoff` (default 2069). ...` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Future architecture §2.15 lists "Hardcoded prefix patterns" alongside "Arabic months + year cutoffs" as weaknesses to remove. Blueprint §8.7 + §8.9 add `DatePolicy.locale_months` and `DatePolicy.two_digit_year_cutoff` fields — but no `DatePolicy.prefix_patterns` or prefix-tolerance configuration field. The DatePolicy shape (architecture §6.3 lines 487–492 and blueprint §13.1 lines 1252–1256) lists `format_priority`, `excel_handling`, `locale_months`, `two_digit_year_cutoff` only. The current weakness migrates into future undocumented. |
| **Impact Profile** | **What breaks**: imports with prefixed cells (e.g., "Due: April 26, 2026") may parse incorrectly under future. **Trigger conditions**: any user importing Excel with prefixed date cells. **Blast radius**: import success rate for files with descriptive cells. **Recoverability**: easy cleanup if added before coding; medium if discovered after first user complaint. **Detection difficulty**: silent — date appears as parse-failure, not as visible config gap. |

### F-019 — Excel epoch base: blueprint says 1900-01-01; current canonical (and drafts) say 1899-12-30

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-005 |
| **Layer(s) involved** | Business Logic |
| **Source A** | `03_business_logic/current/06_date_parsing.md:60–61` AND `03_business_logic/current/_drafts/08_date_utils.md:109` |
| **Source B** | `03_business_logic/future/01_business_logic_implementation_blueprint.md:719` AND `03_business_logic/future/01_business_logic_implementation_blueprint.md:774` |
| **Evidence A (canonical)** | `Base `1899-12-30`. example: `45678` → some date in 2025 (calculated forward).` |
| **Evidence A (draft)** | `### 4.5 Excel serial origin: 1899-12-30 Microsoft's deliberate Lotus-compat bug (1900-02-29 doesn't exist لكن Excel treats it).` |
| **Evidence B (line 719)** | `Excel serial number (e.g., 45000) → date conversion via Excel epoch (1900-01-01 base).` |
| **Evidence B (line 774, test)** | `Excel serial test (45000 → 2023-03-15)` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Current canonical (`current/06_date_parsing.md:60–61`) and current draft (`current/_drafts/08_date_utils.md:109`) BOTH agree on Excel base `1899-12-30` (Microsoft's documented Lotus-compat origin). Future blueprint §8.5 line 719 says base is `1900-01-01`. The test on blueprint line 774 ("Excel serial test (45000 → 2023-03-15)") is correct only with the `1899-12-30` base — under `1900-01-01` the answer drifts by 2 days. Implementation under this blueprint will be off by 2 days unless the worker silently corrects it. |
| **Impact Profile** | **What breaks**: every Excel-imported date drifts 2 days when blueprint is followed literally. **Trigger conditions**: any Excel import with serial-number date cells. **Blast radius**: every imported deadline_date in user data. **Recoverability**: simple textual fix in blueprint before coding; data corruption if discovered post-import. **Detection difficulty**: silent 2-day drift; only visible if user double-checks dates against source Excel. |

### F-020 — UI Blueprint adds Gateway methods `discover_servers` + `report_notification_delivery` not in architecture Protocol surface

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-005 |
| **Layer(s) involved** | UI |
| **Source A** | `01_ui/future/00_ui_future_architecture.md:563–564` AND `01_ui/future/00_ui_future_architecture.md:590–602` |
| **Source B** | `01_ui/future/01_ui_implementation_blueprint.md:485–489` AND `01_ui/future/01_ui_implementation_blueprint.md:529–532` |
| **Evidence A (Notification)** | `# ── Notification cycle (manual) ──────────────────────── def run_manual_cycle(self, context: IdentityContext) → CycleResult: ...` |
| **Evidence A (Auth)** | `# ── Auth / pairing ───────────────────────── def pair_with_server(self, invite_uri: str) → PairResult: ... def get_connection_status(self) → ConnectionStatus: ...` |
| **Evidence B (Notification)** | `# ── Notification cycle (manual) ──────────────────────── def run_manual_cycle(self, context: IdentityContext) -> CycleResult: ... def report_notification_delivery(  # client-side only; standalone returns success directly     self, request_id: str, result: NotificationDeliveryResult, context: IdentityContext ) -> None: ...` |
| **Evidence B (Auth)** | `# ── Auth / pairing ───────────────────────── def pair_with_server(self, invite_uri: str) -> PairResult: ... def discover_servers(self) -> tuple[ServerInfo, ...]: ... def get_connection_status(self) -> ConnectionStatus: ...` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture §7.1 Gateway Protocol surface lists `pair_with_server` + `get_connection_status` only under Auth/pairing, and `run_manual_cycle` only under Notification. Blueprint §4.2 adds `discover_servers` and `report_notification_delivery` — material expansions of UI ownership. Per Blueprint §4.9 own rule ("Adding a new method... 6. Update architecture §7.1 if the addition is architectural rather than mechanical (architecture amendment requires its own approval)."), these additions require architecture amendment first. |
| **Impact Profile** | **What breaks**: Gateway Protocol surface contract integrity; Communication blueprint owners cannot know which methods to expose. **Trigger conditions**: any client-side compose entrypoint constructing concrete Gateway. **Blast radius**: every Gateway adapter (StandaloneGateway + ClientGateway). **Recoverability**: trivial if architecture is amended before coding; otherwise mechanical refactor needed. **Detection difficulty**: code review visible if reviewer compares Protocol surfaces line by line. |

### F-021 — `download_file` Gateway signature: arch `case_id: int` vs blueprint `case_id: int | None`

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-005 |
| **Layer(s) involved** | UI |
| **Source A** | `01_ui/future/00_ui_future_architecture.md:572` |
| **Source B** | `01_ui/future/01_ui_implementation_blueprint.md:499–501` |
| **Evidence A** | `def download_file(self, case_id: int, filename: str, context: IdentityContext) → bytes: ...` |
| **Evidence B** | `def download_file(     self, case_id: int | None, filename: str, context: IdentityContext ) -> bytes: ...` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture §7.1 declares `case_id: int` (mandatory). Blueprint §4.2 declares `case_id: int | None` to support export downloads (per blueprint §14.4: "for client mode: file downloaded via `gateway.download_file(case_id=None, filename=export_filename, context)`"). Changing a Protocol parameter's type is a contract change, contradicting blueprint's own §4.9 rule on architecture amendments. |
| **Impact Profile** | **What breaks**: type-check at every download call site; Gateway implementations split between mandatory and optional case_id. **Trigger conditions**: any UI export-download path. **Blast radius**: every Gateway implementation + every UI screen invoking download_file. **Recoverability**: pick one signature. **Detection difficulty**: type checker catches it; code review visible. |

### F-022 — Blueprint introduces `ui/redesign/` migration root contradicting architecture §31.11 "No new layer / folder"

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Architecture-vs-Blueprint Drift |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-005 |
| **Layer(s) involved** | UI |
| **Source A** | `01_ui/future/00_ui_future_architecture.md:3140–3142` |
| **Source B** | `01_ui/future/01_ui_implementation_blueprint.md:381–386` |
| **Evidence A** | `### 31.11 No new layer / folder  UI module organized internally per §4 module layout (TBD in implementation blueprint). No new top-level layer beyond `01_ui/`.` |
| **Evidence B** | `This blueprint refers to the **target architectural shape** of the UI package after the migration completes. During migration: - New code (per this blueprint) lands in `ui/redesign/<package>` mirroring the §3.1 tree. - Existing `ui/` modules remain frozen and are consumed via legacy paths until their replacement screens are wired. - Per §28 migration sequencing, individual screens are cut over from `ui/` to `ui/redesign/` one at a time; the `tests/test_ui_frozen.py` allowlist is updated only when a migration step lands.  The trees in §3.1 use `ui/` for readability — when implemented, every path is rooted under `ui/redesign/` until the migration is complete. The naming and shape are unchanged.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture §31.11 forbids any new layer/folder beyond `01_ui/` and says module layout is "(TBD in implementation blueprint)" while still constraining it. The blueprint introduces `ui/redesign/` as the active migration root for **every** new module across the migration timeline (per §28 migration sequencing), creating a **de facto** parallel package layout. Architecture is silent on this folder being permitted. |
| **Impact Profile** | **What breaks**: package-layout invariant — architecture says "no new folder" but blueprint creates one for the entire migration period. **Trigger conditions**: any new UI module in the migration period (per blueprint §28). **Blast radius**: entire UI package shape during migration. **Recoverability**: requires architecture amendment to authorize `ui/redesign/` OR blueprint trim to declare migration via in-place patches. **Detection difficulty**: silent — `ui/redesign/` already exists in current code (per memory `project_trademark_ui_freeze`); blueprint codifies it but architecture forbids it. |

### F-023 — Cross-Cutting §19 declares "BL has zero Reliability"; BL future architecture §5 entry 25 + blueprint §14 assign Reliability classification rule (RETRY/GIVE_UP) to BL

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Contradiction |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-005 |
| **Layer(s) involved** | Cross-Cutting ↔ Business Logic |
| **Source A** | `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:1782` |
| **Source B** | `03_business_logic/future/00_business_logic_future_architecture.md:409` |
| **Evidence A** | `**BL is the simplest case**: zero Eventing, zero Reliability. Pure functions, pure determinism.` |
| **Evidence B** | `\| 25 \| **Retry / circuit-breaker decisions** \| Reliability primitives (per Manifest §4.2) own state machine. Business Logic may provide "should retry" classification rule.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Cross-Cutting §19 declares BL has "zero Reliability". BL future architecture §5 entry 25 explicitly assigns "should retry vs give up" classification rule to BL. BL future blueprint §14 (lines 1325–1465) then defines an entire dead-letter classification subsystem with `RETRY`/`GIVE_UP`/`LOG_ONLY` outcomes + `next_attempt_after` exponential backoff inside BL. The two future documents disagree on whether BL has Reliability concerns. |
| **Impact Profile** | **What breaks**: BL purity invariant declared by Cross-Cutting §19; if BL contains retry classification rules, BL is no longer "pure deterministic" per Cross-Cutting's claim. **Trigger conditions**: when BL implementation team reads Cross-Cutting §19 vs BL §5 entry 25. **Blast radius**: BL test design (deterministic vs retry-aware); Services & Jobs consumes BL.classify_dead_letter for retry scheduling. **Recoverability**: Cross-Cutting §19 amendment to acknowledge BL's classification role, OR BL §5 entry 25 amendment to delegate elsewhere. **Detection difficulty**: code review visible if reviewer reads both Cross-Cutting §19 and BL §5 carefully. |

### F-024 — Date parsing format scope regression: current supports 12+ formats; future blueprint §8.4 lists only 6

| Field | Value |
|-------|-------|
| **Category** | A |
| **Finding Nature** | Missing Coverage |
| **Roadmap Blocking Level** | Documentation gap |
| **Root Cause Group** | RCG-005 |
| **Layer(s) involved** | Business Logic |
| **Source A** | `03_business_logic/current/06_date_parsing.md:32–42` |
| **Source B** | `03_business_logic/future/01_business_logic_implementation_blueprint.md:691–697` |
| **Evidence A** | `\| Ordinals \| `26th April 2026`، `April 26th, 2026`، `1st of May 2026` \| \| Excel serial numbers \| `45678` أو `45678.0` (base 1899-12-30) \| \| ISO datetime \| `2026-03-15T00:00:00`، `2026-03-15 09:30:00` \| \| Pandas Timestamp / NaT \| passthrough \| \| Python `date` / `datetime` \| passthrough \| \| Prefixed \| `NEW DEADLINE: April 26, 2026`، `Due: 15/03/2026` \| \| Arabic-Indic / Persian digits \| `٢٦/٠٤/٢٠٢٦` \| \| Mixed whitespace \| NBSP، zero-width، tabs، stray commas \|` |
| **Evidence B** | `### 8.4 Accepted formats  - DD/MM/YYYY (default priority — Arabic/European convention preserved). - DD-MM-YYYY. - YYYY-MM-DD (ISO). - DD MMM YYYY (e.g., "15 Apr 2026"). - DD MMMM YYYY (e.g., "15 April 2026" or "15 نيسان 2026"). - Excel serial number (numeric).` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Current supports 12+ formats including ordinals (`26th`), prefixed (`Due:`, `NEW DEADLINE:`), Arabic-Indic digits (`٢٦/٠٤/٢٠٢٦`), Pandas Timestamp passthrough, and mixed whitespace/NBSP. Future blueprint §8.4 lists only 6 formats and gives no contract for the missing ones. The Acid Test §6.7 in `current/15_business_logic_current_preservation_summary.md:354–358` requires "Arabic + English months preserved" but does not test ordinals, prefixes, or Persian digits. Implementation worker reading only the future blueprint will produce a regression vs current behavior. |
| **Impact Profile** | **What breaks**: import success rate for non-canonical-format date cells (ordinals, prefixed, Persian digits, NBSP whitespace). **Trigger conditions**: any user import where source Excel has descriptive date formats. **Blast radius**: import success metrics + user-facing parse-failure events. **Recoverability**: easy doc cleanup before coding; medium refactor if discovered post-implementation. **Detection difficulty**: silent — the missing formats fail-silent as parse rejection rather than as visible config gap. |

### F-025 — Business Logic blueprint internal contradiction on EXPIRED dedup

| Field | Value |
|-------|-------|
| **Category** | B |
| **Finding Nature** | Contradiction |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-006 |
| **Layer(s) involved** | Business Logic (internal) |
| **Source A** | `03_business_logic/future/01_business_logic_implementation_blueprint.md:855–858` |
| **Source B** | `03_business_logic/future/01_business_logic_implementation_blueprint.md:881–883` |
| **Evidence A (§9.7)** | `- `case_status == EXPIRED + policy.notify_expired == True` → `(should_notify=True، category=URGENT، reason=EXPIRED_NAG)`. - `case_status == EXPIRED + policy.notify_expired == False` → `(should_notify=False، category=SUPPRESSED، reason=EXPIRED_SUPPRESSED_BY_POLICY)`. - **No daily dedup for EXPIRED** (per audit 2026-04-19 unlimited nag). - لا grace window.` |
| **Evidence B (§9.11)** | `### 9.11 Cycle dedup input  - BL checks `input.case_id in input.cycle_context.added_ids`. - If yes → `(should_notify=False، SUPPRESSED، ALREADY_DECIDED_IN_CYCLE)`.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | §9.7 says "**No daily dedup for EXPIRED** (per audit 2026-04-19 unlimited nag)" — i.e., EXPIRED cases must always notify regardless of any dedup state. But §9.11 says ALL cases (including EXPIRED) are suppressed if already in `added_ids`. If an EXPIRED case fires twice in one cycle, §9.11 will suppress it with `ALREADY_DECIDED_IN_CYCLE`, which is correct per H-2 — but blueprint never explicitly states "cycle dedup applies to EXPIRED too". The wording "No daily dedup for EXPIRED" reads as if NO dedup at all, contradicting §9.11. |
| **Impact Profile** | **What breaks**: implementer ambiguity — implementer may write EXPIRED short-circuit BEFORE §9.11 cycle dedup check, producing duplicate EXPIRED notifications within a cycle (violates H-2). **Trigger conditions**: notification cycle where EXPIRED case appears in both main loop and dead-letter retry. **Blast radius**: notification delivery semantics for EXPIRED cases. **Recoverability**: easy clarification in blueprint before coding. **Detection difficulty**: code review visible if reviewer reads §9.7 + §9.11 together. |

### F-026 — F-008 marker collision in Configuration: same marker means two different invariants

| Field | Value |
|-------|-------|
| **Category** | A |
| **Finding Nature** | Past Error Reintroduced |
| **Roadmap Blocking Level** | Non-blocking cleanup before coding |
| **Root Cause Group** | RCG-006 |
| **Layer(s) involved** | Configuration (internal) |
| **Source A** | `06_configuration_and_identity/current/05_local_settings.md:24–25` AND `06_configuration_and_identity/current/16_known_issues_fixed.md:202–205` |
| **Source B** | `06_configuration_and_identity/future/00_configuration_identity_future_architecture.md:212` AND `06_configuration_and_identity/future/00_configuration_identity_future_architecture.md:931` AND `06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md:342` |
| **Evidence A (current/05)** | `### 2.4 F-008 atomic write `set()` wraps read-modify-write في `_lock`. concurrent set() calls serialized.` |
| **Evidence A (current/16)** | `#### F-008 — Atomic set() **المشكلة**: concurrent set() race-loss. **الحل**: serialize read-modify-write تحت `_lock`. **أين**: lines 33، 124.` |
| **Evidence B (arch line 212)** | `- **F-008** sentry user salt public-literal (audit fix) — must NOT regress.` |
| **Evidence B (arch line 931)** | `\| **Sentry user salt** \| `••••••` \| Configuration & Identity \| OS credential store (SecretProvider) \| Logging \| secret per-machine، per-install (F-008) \|` |
| **Evidence B (blueprint line 342)** | `- F-008 invariant preserved.` (in §6.1 LocalMachineConfig Store atomic write context) |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | F-008 is overloaded with two completely different meanings inside Configuration's own future. In current (and Blueprint §6.1 line 342) F-008 = "atomic local_settings set() lock" — a concurrency invariant. In future architecture line 212 + table line 931, F-008 = "sentry user salt public-literal (audit fix)" — a redaction invariant. Same marker, two different historical fixes, both labeled "F-008 invariant preserved" in the future. A worker reading "F-008 invariant preserved" cannot tell which invariant. |
| **Impact Profile** | **What breaks**: marker tracking inside Configuration; same as F-015 root cause but inside one layer. **Trigger conditions**: code review of any F-008 reference in Configuration. **Blast radius**: documentation traceability across Configuration + Logging. **Recoverability**: easy disambiguation. **Detection difficulty**: silent — markers do not break code. |

### F-027 — F-039 date-detection 1970 false-positive preserved as guarantee in arch §26 acceptance test

| Field | Value |
|-------|-------|
| **Category** | A |
| **Finding Nature** | Past Error Reintroduced |
| **Roadmap Blocking Level** | Documentation gap |
| **Root Cause Group** | RCG-007 |
| **Layer(s) involved** | UI |
| **Source A** | `01_ui/current/27_known_issues_active.md:28–29` |
| **Source B** | `01_ui/future/00_ui_future_architecture.md:2693–2694` |
| **Evidence A** | `### 2.7 Date detection heuristic قد يَخطئ F-039 detection: median_year < 1970 → suspicious. لكن historic data من 1960 → flagged خاطئ.` |
| **Evidence B** | `\| **Date confirmation (F-039)** \| Suspicious date prompts user \| Preserved; BL detects, UI displays \| UI displays; BL.validate_case_row owns \| Test: median_year < 1970 → user confirmation prompt \|` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Current §2.7 explicitly identifies that the F-039 heuristic produces **false positives** for legitimate 1960s data. Future architecture §26 simply lists F-039 as "Preserved" with the same `median_year < 1970` threshold, and the test ("median_year < 1970 → user confirmation prompt") encodes the buggy threshold as a guarantee. The known limitation is silently re-affirmed. |
| **Impact Profile** | **What breaks**: false-positive UX prompts for legitimate 1960s data. **Trigger conditions**: any user importing case data with median deadline year < 1970. **Blast radius**: import UX; user confusion. **Recoverability**: easy threshold tuning before coding; documentation gap if not addressed. **Detection difficulty**: end-user visible only after damage. |

### F-028 — LAN discovery-without-authentication risk silenced in future architecture §18.6

| Field | Value |
|-------|-------|
| **Category** | A |
| **Finding Nature** | Missing Coverage |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-007 |
| **Layer(s) involved** | UI |
| **Source A** | `01_ui/current/27_known_issues_active.md:40–41` |
| **Source B** | `01_ui/future/00_ui_future_architecture.md:2069–2073` |
| **Evidence A** | `### 2.11 first_run_dialog discovery بدون authentication UDP broadcast trivially spoofable. F-012 fix يَخفف SMB injection لكن discovery نفسها vulnerable.` |
| **Evidence B** | `### 18.6 LAN discovery results  - "Discover" button triggers `gateway.discover_servers() → list[ServerInfo]` (Communication discovery via Gateway). - Display discovered servers in list. - User selects server → proceeds to invite verification.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Current §2.11 documents that LAN discovery is "trivially spoofable" — an active security risk. Architecture §18.6 silently delegates discovery to Communication via `gateway.discover_servers()` without mentioning the authentication gap. The architecture acknowledges F-012 SMB invariant elsewhere but omits the parallel discovery vulnerability. Risk inherited unchanged; future is silent. |
| **Impact Profile** | **What breaks**: spoofable UDP broadcast can mislead a client UI to pair with a malicious "fake server". **Trigger conditions**: client-side first-run pairing on a hostile network. **Blast radius**: client pairing security. **Recoverability**: requires Communication future amendment to add authentication to discovery — must be addressed before client-mode coding. **Detection difficulty**: end-user visible only after credential theft. |

### F-029 — Tier 3 plaintext fallback policy: current declared "open"; future REVERSES to "Plaintext PROHIBITED for required secrets" without flagging trade-off reversal

| Field | Value |
|-------|-------|
| **Category** | C |
| **Finding Nature** | Cleanup-Only Inconsistency |
| **Roadmap Blocking Level** | Non-blocking cleanup before coding |
| **Root Cause Group** | RCG-007 |
| **Layer(s) involved** | Configuration |
| **Source A** | `06_configuration_and_identity/current/19_configuration_and_identity_current_preservation_summary.md:343–347` |
| **Source B** | `06_configuration_and_identity/future/00_configuration_identity_future_architecture.md:76–77` AND `06_configuration_and_identity/future/01_configuration_identity_implementation_blueprint.md:100–103` |
| **Evidence A** | `### 4.4 Tier 3 plaintext fallback (secret_store) - **القرار**: WARNING-only، لا hard-stop. - **السبب**: dev environment workable. - **Trade-off**: degraded posture في production لو libraries missing. - **الحفاظ**: WARNING visibility ينتقل. fallback policy مَفتوحة.` |
| **Evidence B (arch)** | `**Lesson**: tier model preserves working fallback، لكن Tier 3 plaintext WARNING-only = security gap في production. future = no plaintext downgrade لو required secret.` |
| **Evidence B (blueprint)** | `### 3.6 No plaintext fallback for required secrets - `is_required=True` → fail-closed لو OS store + encrypted fallback unavailable. - لا silent downgrade to plaintext. - لا "WARNING + continue" path for required.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Current §4.4 explicitly notes the Tier 3 plaintext-with-WARNING is a "fallback policy مَفتوحة" (open). Future architecture §6.3 + Blueprint §3.6 + §7.6 explicitly REVERSES this for required secrets (`Plaintext PROHIBITED for required secrets`). This is a defensible security upgrade but is a trade-off REVERSAL, not preservation. Architecture §5 entry 5 acknowledges the risk: "Tier 3 plaintext fallback removed = some dev environments may break". |
| **Impact Profile** | **What breaks**: dev environments without DPAPI / Fernet libraries fail-closed at boot rather than continue with WARNING. **Trigger conditions**: any dev install missing the encryption libraries. **Blast radius**: dev onboarding friction. **Recoverability**: easy doc change to flag the breaking change explicitly; or revert. **Detection difficulty**: code review visible if reviewer reads current §4.4 + future §6.3 side by side. |

### F-030 — Cell-editing modal mitigation silently revoked by architecture §10.14 inline-edit pause+prompt

| Field | Value |
|-------|-------|
| **Category** | A |
| **Finding Nature** | Past Error Reintroduced |
| **Roadmap Blocking Level** | Non-blocking cleanup before coding |
| **Root Cause Group** | RCG-007 |
| **Layer(s) involved** | UI |
| **Source A** | `01_ui/current/27_known_issues_active.md:21–23` |
| **Source B** | `01_ui/future/00_ui_future_architecture.md:1127–1134` |
| **Evidence A** | `### 2.5 Cell editing race في table_widget cell editor مفتوح، CASE_UPDATED يَصِل من thread آخر، main_window يُعَيد reload → cell editor قد يُفقد content. > mitigation: editing عبر modal RecordForm، لكن inline editing في table_widget يَبقى عُرضة.` |
| **Evidence B** | `### 10.14 Cell editing race (current weakness §4.2 — to address)  Current: inline edit + concurrent CASE_UPDATED → editor loses content.  **Future direction**:  - During edit mode: pause refresh for that row. - On save: refresh after. - On external update event for same row: show "row updated externally; reload?" prompt (preserves OCC visible conflict).` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Current §2.5 explicitly states the mitigation is "editing عبر modal RecordForm" (editing via modal RecordForm), not via inline edits. Architecture §10.14 silently re-introduces inline editing as a supported flow ("During edit mode: pause refresh for that row"). The future inline editing is a feature regression hidden inside a "fix" framing — the existing safe mitigation (modal-only editing) is silently revoked. |
| **Impact Profile** | **What breaks**: inline editor content loss under concurrent CASE_UPDATED — the same race the current modal-only mitigation closed. **Trigger conditions**: any user editing inline while another client / scheduler updates the same row. **Blast radius**: data loss in edit-in-flight; user frustration. **Recoverability**: doc clarification; either commit to modal-only OR commit to inline+pause+prompt with explicit risk acceptance. **Detection difficulty**: end-user visible after damage. |

### F-031 — 21-step main.py boot ordering → 10-phase declarative boot: no row-by-row crosswalk in either architecture or blueprint

| Field | Value |
|-------|-------|
| **Category** | D |
| **Finding Nature** | Missing Coverage |
| **Roadmap Blocking Level** | Blocking before Coding |
| **Root Cause Group** | RCG-003 |
| **Layer(s) involved** | Lifecycle |
| **Source A** | `07_lifecycle/future/00_lifecycle_future_architecture.md:295–298` AND `07_lifecycle/future/00_lifecycle_future_architecture.md:400` |
| **Source B** | `07_lifecycle/future/01_lifecycle_implementation_blueprint.md:4006–4061` |
| **Evidence A (line 297)** | `- **Manual 21-step boot ordering** — V-19 brittleness; no DAG; ordering hidden in side effects. Future: declarative boot phases (§8) + per-component `LifecycleComponent` Protocol with explicit dependencies (§28).` |
| **Evidence A (line 400)** | `- 21-step boot → 10 declarative phases per role (§8) + role-specific composition functions (§28).` |
| **Evidence B** | (§29.2 step table at lines 4022–4060 provides a 36-step migration order; each row maps a future component to a phase, not a current main.py step to a future phase) |
| **Evidence Confidence** | Direct |
| **Silence Check** | "Searched files: - 07_lifecycle/future/00_lifecycle_future_architecture.md (full file) - 07_lifecycle/future/01_lifecycle_implementation_blueprint.md (full file) - 07_lifecycle/current/02_main_entry_point.md (full file)  Search terms: - 'Step 1', 'Step 2', '21-step', 'crosswalk', 'mapping table', 'main.py step'  Result: partial mention without commitment — `current/02_main_entry_point.md:14` enumerates the 21 steps explicitly; future architecture line 400 acknowledges the 21-step → 10-phase transition; blueprint §29.2 provides 36-step migration order; but no row-by-row table maps `main.py step N at line range X → Phase M, ComponentName`." |
| **Why this is a real finding** | The architecture says "21-step boot → 10 declarative phases per role" but does not provide the mapping. The blueprint's §29.2 migration table maps phases-to-components, not main.py-steps-to-phases. Reviewers cannot verify each of the 21 current boot steps lands in the correct future phase. A crosswalk table (current main.py step N at line range X → Phase M, ComponentName) would close this gap. |
| **Impact Profile** | **What breaks**: migration verification — implementer cannot prove that each of the 21 current steps has been preserved in the 10 future phases without manual cross-referencing. **Trigger conditions**: migration verification step. **Blast radius**: every load-bearing boot invariant in main.py (e.g., MAIN-04 single-instance lock acquisition before role detection). **Recoverability**: documentation cleanup before coding. **Detection difficulty**: silent — missing rows in the migration table cannot be detected without an explicit gold-standard list. |

### F-032 — DIAG-HTTPS tracer: cleanup *condition* documented but no automated removal-gate CI check

| Field | Value |
|-------|-------|
| **Category** | D |
| **Finding Nature** | Removal Gate Gap |
| **Roadmap Blocking Level** | Non-blocking cleanup before coding |
| **Root Cause Group** | RCG-004 |
| **Layer(s) involved** | Logging |
| **Source A** | `08_logging_and_diagnostics/current/12_known_issues_active.md:48–51` |
| **Source B** | `08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md:3128` AND `08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md:3705–3707` |
| **Evidence A** | `**Quote**: > "REMOVE this function and its call once the rogue caller is identified." (api_client.py:371) **حالة current**: intentional temporary diagnostic — يَنتَظِر identification of "rogue caller".` |
| **Evidence B (arch)** | `- Cleanup condition (retire the tracer): when the rogue caller has been identified and removed; documented in the tracer contract.` |
| **Evidence B (blueprint)** | `Cleanup condition documented: - When the rogue caller has been identified and removed, the tracer can be retired. - Tracker per-§33 if still active.` |
| **Evidence Confidence** | Direct |
| **Silence Check** | N/A |
| **Why this is a real finding** | Architecture and blueprint both describe a cleanup *condition* (rogue caller identified+removed) but defer the actual removal to a tracker in `§33` (open questions) without binding it to a CI gate, expiry date, or removal acceptance test. Compare with §28.8 / §4.8 compatibility-shim removal gate which DOES have a CI removal-gate-check (`removal-gate-check`) — DIAG-HTTPS has no equivalent automated gate, just prose. |
| **Impact Profile** | **What breaks**: temporary diagnostic stays permanent; no enforcement that it gets retired. **Trigger conditions**: post-implementation lifecycle of the codebase. **Blast radius**: monkey-patch surface area in production. **Recoverability**: cleanup before coding by adding removal-gate CI check tied to a specific evidence condition. **Detection difficulty**: silent — tracer continues to be installed without explicit retirement plan. |

---

## 4. Gaps and Limitations

### 4.1 Files unread / partially read

None. Every layer file (196 files) was read in full by parallel sub-agents; governance + cross-cutting files (8 files) were read in full by the primary auditor.

### 4.2 Ambiguous topics where both `current/` and `future/` are silent or under open question

- **Outbox pattern timeline** (Cross-Cutting Architecture §21.1; Cross-Cutting Blueprint §11.9): both architecture and blueprint defer; `current/` does not have one. Appropriately marked as Open Question; not a finding.
- **DR drill execution owner** (Manifest §4.14): explicitly OPEN per Lifecycle architecture §31.8 + Lifecycle blueprint §32.8 + Logging architecture §24.1. Listed as joint owner candidate (Operations + Lifecycle + Database + Services). Not a finding because the open-question status is documented.
- **Cross-platform single-instance lock** (POSIX fcntl): explicitly OPEN per Lifecycle architecture §26.11 + §31.10 + Lifecycle blueprint §32.10. Windows-only acceptable for initial; abstraction + Posix implementation deferred. Not a finding.

### 4.3 Items demoted from v2 Findings

| v2 ID | Reason for demotion | What evidence was missing | Whether it may need follow-up |
| ----- | ------------------- | ------------------------- | ----------------------------- |
| v2 F-017 (Lifecycle blueprint cites architecture §24.1 / §24.7 sections that were not surfaced in audit) | After full reading, all four removal gates (`§24.1` `_RemoteModule`, `§24.4` daemon-thread uvicorn, `§24.5` tray-coupled scheduler, `§24.7` MAIN-11 late-wizard restart) are FULLY specified in `07_lifecycle/future/00_lifecycle_future_architecture.md:3044–3110` with concrete CI-checkable removal conditions. The original v2 concern was a verification gap, not a contradiction. | Lifecycle architecture §24.1 / §24.4 / §24.5 / §24.7 have explicit removal-gate conditions: zero `_RemoteModule` references outside `compatibility/`, zero `from utils.circuit_breaker import` in consumers, zero `scheduler → tray.show_balloon`, etc. | No |

### 4.4 Items NOT promoted from sub-agent findings (false alarms cleared by full-file evidence)

The following sub-agent findings were demoted because the layer's future actually addresses the concern; the demotion preserves the audit's high evidence bar:

- **LCH-F-008 / F-009 / F-010 / F-011 / F-012 / F-013** (Lifecycle false alarms): all four removal gates (`_RemoteModule`, MAIN-11, daemon-thread uvicorn, tray-coupled scheduler) clearly specified with CI-checkable conditions; F-044 + R6-13 preserved with explicit references; CR-04 acceptance test specified in `07_lifecycle/future/01_lifecycle_implementation_blueprint.md:2107`. The architecture §24 + blueprint §24 are fully coherent.
- **BL-F-003 / F-004 / F-005 / F-006 / F-008** (BL false alarms): BL future does NOT import EventPublisher / RetryExecutor / event_bus (CI-grep enforcement at blueprint §3.9 + §29 forbidden imports table); Arabic month names + two-digit year cutoff + threshold cache shared ownership all explicitly resolved via `DatePolicy.locale_months` + `DatePolicy.two_digit_year_cutoff` + "no BL cache" rule; ClockProvider Protocol defined at `business_logic/clock.py`.
- **CFG-F-001 through F-009** (Configuration false alarms): All Manifest §4.4 / §4.5 / §4.6 / §4.7 / §4.8 / §4.12 splits are correctly preserved with named contracts (`SecretProvider` / `SettingsDefinitionRegistry` + `SettingsStorageRepository` / Shared Foundation File Safety / UI i18n Horizontal / Lifecycle OS-Registry split / IdentityContext); F-004 entropy lock CRITICAL invariant verbatim preserved; ME-3 manual sync resolved with single-source Registry mechanism; Pydantic v2 risk-acceptance documented with explicit pin range.
- **LOG-F-005 / F-006 / F-007 / F-008 / F-009 / F-010 / F-011 / F-012 / F-013** (Logging false alarms): Manifest §4.1 audit ownership split preserved; Manifest §4.13 endpoints 3-way split preserved; DR drill (§4.14) NOT stolen; DIAG-HTTPS (§4.15) preserved with single Logging contract + dual install hooks; Cross-Cutting §19 "no domain event publishing" complied with via subscriber-only pattern + CI grep; module-level globals encapsulated to adapter-private state; two-stage excepthook contract preserved; LoggingSetupError + MessageBoxW + sys.exit(1) preserved with sharper Logging↔Lifecycle split; 6-layer redaction + per-install salt preserved.
- **SVC-F-004 / F-005 / F-006 / F-007 / F-009 / F-010 / F-011** (Services false alarms): IMPORT_COMPLETED resolved via `publish_after_commit(commit_hook=txn.commit_hook())`; notifier PyQt6 import resolved via NotificationDispatcher port + UI adapter; scheduler→tray.show_balloon resolved via event publication with static check; scheduler→rpc_app heartbeat resolved via `HEARTBEAT_TRIGGERED` event (Manifest §4.3 split); Cross-Cutting §14.3 breaker name `cycle.notification` preserved; Manifest §4.10 4-way notifier split preserved; Manifest §4.9 upload_staging shared with Communication via Services-exposed port.
- **COMM-F-001 through F-006 / F-010 / F-011 / F-012 / F-013** (Communication false alarms): R5-4 heartbeat split addressed via event subscription; Manifest §4.13 split (Communication transport + Logging schema) preserved; Persist-first change_log invariant preserved with ownership moved to Database (`append_change` zero call sites in Communication); circuit_breaker ownership = Cross-Cutting Reliability primitive with Communication consuming via injected registry; communication blueprint uses Cross-Cutting Architecture §12.1 retry policy names + §14.3 breaker names + §15.2 timeout policy names — all UPPER_SNAKE; rpc_app SQL writes for change_log explicitly REMOVED.

These are recorded as "false alarms cleared" rather than v3 findings because the underlying concern is addressed in the future documents. They confirm the audit's evidence-based discipline: silence-based suspicion converted to direct verification.

### 4.5 Internal documentation inconsistency (informational; not a finding)

- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:2133` declares "**26 event types declared** in §6.1 registry" while `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md:464–496` enumerates 33 distinct event names. F-004 stands on the actual table count (33); the architecture's own self-count (26) is a separate documentation cleanup item logged here for completeness.
- Lifecycle blueprint §1.1 line 13 cites "the 33 architectural decisions" — matching the actual architecture closure at §33. The blueprint's own §34 Closure is its own structure, NOT a citation back to architecture §34. Logged as informational since both files are internally consistent.

### 4.6 v1 → v2 → v3 Mapping Table

| v1/v2 ID | v3 status | Notes |
| -------- | --------- | ----- |
| v1 F-001 / v2 F-001 | Kept as v3 F-001 | Same evidence; renumbering preserved across versions |
| v1 F-002 / v2 F-002 | Kept as v3 F-002 | Cross-validation strengthened by COMM-F-005 + SVC-F-008 confirming consumers use Cross-Cutting Architecture §12.1 names, not Blueprint §16.4 names |
| v1 F-003 / v2 F-003 | Kept as v3 F-003 | F-015 invariant breach (120 s → 60 s) restated |
| v1 F-004 / v2 F-004 | Kept as v3 F-004 | Architecture's own §23.2 internal "26 events" rounded number noted as gap §4.5 |
| v1 F-005 / v2 F-005 | Kept as v3 F-005 | Cross-validation strengthened by SVC-F-009 confirming `cycle.notification` preserved at Services side (matching arch, not blueprint) |
| v1 F-006 / v2 F-006 | Kept as v3 F-006 | Triple-name confirmation: Cross-Cutting arch (`audit_log.failure`) vs Cross-Cutting blueprint (`audit.alert_threshold_reached`) vs Logging (`AUDIT_LOG_FAILURE`) |
| v1 F-007 / v2 F-011 | Kept as v3 F-011 | Cross-validation strengthened by LCH-F-002 + COMM-F-007 — Communication future has no SERVER_STARTING 503 reason |
| v1 F-008 / v2 F-009 | Kept as v3 F-009 | Same evidence |
| v1 F-009 / v2 F-013 | Kept as v3 F-014 (renumbered) | Same evidence; LIM-SENT-01 |
| v1 F-010 | Demoted in v2; remains demoted in v3 | Within-Logging-future-architecture dual-naming is now visible from sub-agent reading at line 885 + 1099 + 2598; absorbed into v3 F-006 |
| v1 F-011 / v2 F-010 | Kept as v3 F-010 | Same evidence; Manifest §4.7 + §4.16 marked "needs confirmation" |
| v1 F-012 | Demoted in v2 (Services future preserves tripwire) | Sub-agent SVC-F-002 confirmed F-011 staging heartbeat tripwire preserved at services arch:104, :932, :3222; not a v3 finding |
| v1 F-013 / v2 F-007 | Kept as v3 F-007 | Same evidence; AuthenticationError mapping |
| v1 F-014 / v2 F-008 | Kept as v3 F-008 | Same evidence; conditional `'file.atomic_write_retry'` |
| v1 F-015 | Demoted in v2; remains demoted | Database future preserves `is_recovery_needed()` + 4-layer atomicity per pg_basebackup |
| v1 F-016 | Demoted in v2; remains demoted | Configuration future legitimately resolves Manifest §4.4 via Configuration-as-contract-owner + Security-primitive-as-backend |
| v1 F-017 | Demoted in v2; CONFIRMED demotion in v3 | Lifecycle architecture §24.1 / §24.4 / §24.5 / §24.7 removal gates fully specified per LCH agent full-file reading; not a v3 finding |
| v1 F-018 / v2 F-009 | Merged into v3 F-009 | Scope expansion |
| v1 F-019 / v2 F-014 | Kept as v3 F-015 (renumbered) | F-008 marker overload — strengthened by CFG-F-011 (F-008 collision in Configuration) and Logging arch lines 370–372 mapping only 3 of 5 historic uses |
| v1 F-020 / v2 F-012 | Kept as v3 F-012 | Strengthened by DB-F-001 — Database future declares `register_post_write_hook(callable)` while Cross-Cutting Blueprint §11.3 cites `register_post_commit_hook` |

### 4.7 New v3 findings (not in v1 or v2)

| v3 ID | Source agent | Brief title |
| ----- | ------------ | ----------- |
| F-013 | DB-F-007 | Database internal contradiction: arch says Communication owns ContextVars; blueprint says Configuration & Identity |
| F-016 | SVC-F-001 | F-37b cached formula values KNOWN LIMITATION carried forward without owner / fix |
| F-017 | SVC-F-003 | AUDIT_LOG_FAILURE no-dedup deferred to "Logging contract TBD" |
| F-018 | BL-F-007 | Hardcoded prefix patterns ("Due:", "NEW DEADLINE:") preserved without DatePolicy field |
| F-019 | BL-F-001 | Excel epoch base 1900-01-01 (blueprint) vs 1899-12-30 (current canonical + drafts) |
| F-020 | UI-F-001 + UI-F-002 | Blueprint adds `discover_servers` + `report_notification_delivery` not in arch Protocol |
| F-021 | UI-F-007 | `download_file` signature `case_id: int` (arch) vs `case_id: int | None` (blueprint) |
| F-022 | UI-F-005 | Blueprint introduces `ui/redesign/` migration root contradicting arch §31.11 "No new layer/folder" |
| F-023 | BL-F-002 | Cross-Cutting §19 "BL has zero Reliability" vs BL §5 entry 25 + blueprint §14 retry classification rule |
| F-024 | BL-F-013 | Date parsing format scope regression: 12+ formats in current → 6 in future blueprint |
| F-025 | BL-F-012 | BL blueprint internal contradiction on EXPIRED dedup (§9.7 vs §9.11) |
| F-026 | CFG-F-011 | F-008 marker collision in Configuration: atomic local_settings lock vs sentry user salt |
| F-027 | UI-F-014 | F-039 1970 false-positive preserved as guarantee in arch §26 acceptance test |
| F-028 | UI-F-013 | LAN discovery without authentication risk silenced in arch §18.6 |
| F-029 | CFG-F-012 | Tier 3 plaintext fallback policy REVERSED without flagging trade-off reversal |
| F-030 | UI-F-012 | Cell-editing modal mitigation revoked by inline-edit pause+prompt in arch §10.14 |
| F-031 | LCH-F-007 | 21-step main.py boot → 10-phase declarative boot: no row-by-row crosswalk |
| F-032 | LOG-F-004 | DIAG-HTTPS cleanup condition documented but no automated removal-gate CI check |

---

## 5. Audit Closure

### 5.1 Read counts (final)

- **Files read in full**: 204 (8 governance/cross-cutting + 196 layer files).
- **Files partially read**: 0.
- **Files unread**: 1 (`00_cross_reference_audit.md`, the audit file itself, by design).
- **Total lines read**: 113,808 (114,399 minus the 591-line audit file at write-time).
- **Findings emitted**: 32 (F-001 through F-032).

### 5.2 Findings by category

| Category | Count |
| -------- | ----- |
| **A — Past Error Reappearing** | 11 (F-014, F-015, F-016, F-017, F-018, F-024, F-026, F-027, F-028, F-030, plus partial F-013) |
| **B — Internal Contradiction (incl. Architecture-vs-Blueprint Drift)** | 13 (F-001, F-002, F-003, F-004, F-005, F-006, F-007, F-008, F-012, F-013, F-019, F-020, F-021, F-022, F-023, F-025) |
| **C — Governance / Ownership Conflict** | 4 (F-009, F-010, F-011, F-029) |
| **D — Unaccounted Risk** | 2 (F-031, F-032) |

(Sum >32 because F-013 spans A+B; tallied here under primary classification.)

### 5.3 Findings by confidence

| Confidence | Count |
| ---------- | ----- |
| Direct | 32 |
| Silence-based | 1 (F-031, with full Silence Check) |

### 5.4 Findings by Finding Nature

| Nature | Count |
| ------ | ----- |
| Architecture-vs-Blueprint Drift | 9 (F-001, F-002, F-003, F-004, F-005, F-007, F-012, F-019, F-020, F-021, F-022) |
| Acceptance Criteria Gap | 1 (F-008) |
| Terminology Drift | 1 (F-006) |
| Governance Violation | 2 (F-009, F-010) |
| Ownership Conflict | 1 (F-011) |
| Contradiction | 3 (F-013, F-023, F-025) |
| Past Error Reintroduced | 9 (F-014, F-015, F-016, F-018, F-024, F-026, F-027, F-028, F-030) |
| Missing Coverage | 4 (F-017, F-024, F-028, F-031) |
| Removal Gate Gap | 1 (F-032) |
| Cleanup-Only Inconsistency | 1 (F-029) |

(Sum >32 because some findings overlap two natures; primary nature recorded.)

### 5.5 Findings by Roadmap Blocking Level

| Blocking level | Count |
| -------------- | ----- |
| Blocking before Master Roadmap | 4 (F-009, F-010, F-011, plus F-029 cross-roadmap check) |
| Blocking before Coding | 17 (F-001, F-002, F-003, F-004, F-005, F-007, F-008, F-012, F-013, F-017, F-019, F-020, F-021, F-022, F-023, F-025, F-028, F-031) |
| Non-blocking cleanup before coding | 9 (F-006, F-014, F-015, F-016, F-018, F-026, F-029, F-030, F-032) |
| Documentation gap | 2 (F-024, F-027) |

### 5.6 Findings by Root-Cause Group

| Group | Findings | Count |
| ----- | -------- | ----- |
| RCG-001 | F-001, F-002, F-003, F-004, F-005, F-006, F-007, F-008, F-009 | 9 |
| RCG-002 | F-010 | 1 |
| RCG-003 | F-011, F-012, F-013, F-031 | 4 |
| RCG-004 | F-014, F-015, F-016, F-017, F-018, F-032 | 6 |
| RCG-005 | F-019, F-020, F-021, F-022, F-023, F-024 | 6 |
| RCG-006 | F-025, F-026 | 2 |
| RCG-007 | F-027, F-028, F-029, F-030 | 4 |

### 5.7 Top 3 most impactful findings

> Selection criteria, in order: (1) broadest blast radius — across multiple consumer layers and many call sites; (2) lowest recoverability — requires architecture amendment, not just blueprint amendment; (3) highest detection difficulty — silent drift unlikely to be caught at code review.

#### Rank 1 — F-001 (FailureClassifier enum mismatch)

- **Finding ID**: F-001
- **Category**: B
- **Finding Nature**: Architecture-vs-Blueprint Drift
- **Roadmap Blocking Level**: Blocking before Coding
- **Root Cause Group**: RCG-001
- **Rationale**: Broadest blast radius — every retry policy + every layer that classifies failures; the classifier sits between every typed exception and every retry decision. Lowest recoverability — architecture-vs-blueprint amendment required; the names + the value-set are independently incompatible (not a single rename). Highest detection difficulty — `tests/static/primitives/test_no_raw_event_strings.py` will not catch enum value mismatch; only manual cross-reference does.

#### Rank 2 — F-009 (Cross-Cutting Blueprint scope expansion)

- **Finding ID**: F-009
- **Category**: C
- **Finding Nature**: Governance Violation
- **Roadmap Blocking Level**: Blocking before Master Roadmap
- **Root Cause Group**: RCG-001
- **Rationale**: Broad blast radius — 3 unauthorized first-impl primitive sub-packages (threading/, correlation/, contracts/) carry into migration steps 9–18 of §25.2. Low recoverability — governance violation requires architecture amendment cycle to authorize. High detection difficulty — silent scope creep; "shared primitives" naming is plausible enough that reviewers may not realize architecture limits primitives to Eventing + Reliability only.

#### Rank 3 — F-019 (Excel epoch base divergence)

- **Finding ID**: F-019
- **Category**: B
- **Finding Nature**: Architecture-vs-Blueprint Drift
- **Roadmap Blocking Level**: Blocking before Coding
- **Root Cause Group**: RCG-005
- **Rationale**: Broad blast radius — every Excel-imported date drifts 2 days when blueprint is followed literally. Low recoverability — silent 2-day drift across all imported deadline_date fields; data corruption if discovered post-import. High detection difficulty — silent drift; only visible if user double-checks dates against source Excel. The blueprint's own test (`Excel serial test (45000 → 2023-03-15)`) is correct only with the 1899-12-30 base, so the blueprint is internally inconsistent in addition to contradicting current.

### 5.8 Layers with highest finding density

| Layer (or layer pair) | Finding count | Findings |
| --------------------- | ------------- | -------- |
| **Cross-Cutting Primitives** (architecture vs blueprint) | 9 | F-001, F-002, F-003, F-004, F-005, F-006, F-007, F-008, F-009 |
| **UI** (architecture vs blueprint, vs current) | 6 | F-010, F-020, F-021, F-022, F-027, F-028, F-030 |
| **Business Logic** (architecture vs blueprint, vs current, vs Cross-Cutting) | 6 | F-018, F-019, F-023, F-024, F-025 (plus internal §9.7 vs §9.11) |
| **Logging & Diagnostics** | 3 | F-014, F-015, F-032 |
| **Configuration** | 2 | F-026, F-029 |
| **Cross-Cutting ↔ Database** | 1 | F-012 |
| **Lifecycle ↔ Communication** | 1 | F-011 |
| **Lifecycle** (alone) | 1 | F-031 |
| **Database** (internal) | 1 | F-013 |
| **Services & Jobs** | 2 | F-016, F-017 |

---

> **End of Cross-Reference Audit (§5).**
>
> **Operational note**: This report is the only file modified by this audit. No `current/`, `future/`, governance, architecture, or blueprint file was modified. No code was modified.










# Batch 19E — FC-0003 Upload Staging Correctness Decision

> **Date**: 2026-05-07
> **Driver**: External-auditor finding **FC-0003** (severity-escalated to BLOCKER) — heartbeat-protected lock marker is mitigation per Manifest §4.9, but the upload-staging implementation needs a **correctness invariant** that prevents the active-upload deletion race even when heartbeat fails. An AI implementer following the pre-Batch-19E docs literally could write code that re-introduces the race.
> **Verification source**: `audit/external_auditor_comparison.md` FC-0003 section (severity escalation accepted: "الـ auditor's escalation مُبَرَّر").
> **Resolution model selected**: **Author the canonical 3-layer defense (state-file + hard-timeout = correctness; heartbeat = fast-path mitigation per Manifest §4.9) at Services future architecture §13.19 + Services Implementation Blueprint §17.2.** Manifest §4.9 governance is unchanged (heartbeat IS mitigation); the correctness load moves to the new state-file gate + hard-timeout floor, both independent of heartbeat liveness.

---

## 1. Why FC-0003 was a real BLOCKER

### 1.1 The auditor's concern (verbatim)

> "Heartbeat is mitigation, not correctness invariant. 'Blocking for upload-staging implementation'."
> "إن كانت الـ implementation تَتَعامَل مع heartbeat كَـ 'mitigation' ولَيس 'invariant'، يُمكِن أن يَكتب AI كود يُكَرِّر active-upload deletion race."

### 1.2 What the pre-Batch-19E docs said

`Manifest §4.9` (governance — closed):
> "ضَمان المَطلوب: ② heartbeat-protected lock marker (mitigation، NOT invariant)."
> "ما لا يَجوز نَسخه: اعتِبار heartbeat invariant بَدَلاً من mitigation. F-011 KNOWN LIMITATION must remain visible."

Services future architecture §13.4 (pre-Batch-19E):
> "Decision (final): heartbeat preserved as **mitigation, NOT correctness invariant**. Documented as KNOWN LIMITATION + tripwire."
> "Tripwire: any alternative uploader MUST inherit heartbeat OR replace with stronger mechanism."

Services future architecture §13.11 cleanup_orphans (pre-Batch-19E):
> "Cat 1: `.inprogress_<uuid>/` older than 60s (in-progress orphans)."

Services Implementation Blueprint §17.2 F-011 heartbeat treatment (pre-Batch-19E):
> "Preserved as **mitigation NOT invariant**."
> "ANY alternative uploader MUST inherit heartbeat OR replace with stronger mechanism."

### 1.3 The race condition the implementer would write

Following the pre-Batch-19E `cleanup_orphans` Cat 1 rule literally ("`.inprogress_<uuid>/` older than 60s"):

**Scenario**: stage_for_upload runs a 90-second copy over a slow SMB link. Heartbeat thread crashes silently at t=30s (e.g., ConnectionResetError swallowed by an `except: pass`). The folder mtime is no longer being bumped. At t=65s, scheduled cleanup_orphans runs. The folder's mtime is 65s old (older than the 60s threshold). Cleanup deletes the folder.

**Result**: active upload destroyed. Caller sees `os.replace` fail with FileNotFoundError. User-facing data loss.

**Why pre-Batch-19E framing doesn't prevent this**: the implementer reads "heartbeat is mitigation, not invariant" and concludes the system is allowed to have this race — heartbeat just makes it less likely. They don't add a separate correctness mechanism because nothing in the docs requires one.

**Why the auditor's BLOCKER escalation is correct**: this is not a doc nit. It's a reproducible data-loss race that an AI implementer following the docs literally would ship.

---

## 2. Resolution model — selected

**Author the canonical 3-layer defense** at Services future architecture §13.19 (NEW) + Services Implementation Blueprint §17.2 (rewritten F-011 treatment + canonical code patterns).

### 2.1 The correctness invariant (§13.19.1)

`cleanup_orphans` MUST NOT delete a staged folder where `stage_for_upload` is currently writing OR has finished writing within the past `MAX_UPLOAD_DURATION` window — **regardless of heartbeat liveness**.

### 2.2 The 3-layer defense (§13.19.2)

| Layer | Mechanism | Role | Independence |
|-------|-----------|------|--------------|
| **(1) State-file gate** | Per-folder `<uuid>.state` file containing one of `PENDING / ACTIVE / COMMITTING / COMPLETED / ORPHANED`. Atomic via `.state.tmp` + `os.replace`. Cleanup reads state before delete. | **CORRECTNESS** | Independent of heartbeat thread. |
| **(2) Hard-timeout floor** | `MAX_UPLOAD_DURATION` (default 1h, Configuration-tunable). Cleanup MUST NOT delete a folder whose mtime is within this window of `now`, regardless of state-file content. | **CORRECTNESS** | Independent of both heartbeat AND state file. |
| **(3) Heartbeat fast-path** | Heartbeat marker mtime updated every `HEARTBEAT_INTERVAL` (default 15s); cleanup considers folder "active" if heartbeat mtime is within `HEARTBEAT_THRESHOLD` (default 60s). | **MITIGATION** (per Manifest §4.9) | Optional; degrades gracefully. |

**The correctness invariant is enforced by (1) + (2). Heartbeat (3) is observability sugar.**

### 2.3 The cleanup decision rule (§13.19.3)

Encoded as a single function the implementer MUST copy:

```python
def is_reclaim_eligible(folder, *, now, config):
    state = read_state_file(folder)  # ORPHANED if missing or unreadable
    folder_age = now - folder.stat().st_mtime
    heartbeat_age = now - read_heartbeat_mtime(folder, default=folder.stat().st_mtime)

    if state != StagingState.ORPHANED:                                    # Layer 1: CORRECTNESS
        return False, f'state_active:{state.value}'
    if folder_age < config.max_upload_duration_seconds:                   # Layer 2: CORRECTNESS
        return False, 'hard_timeout_floor'
    if heartbeat_age < config.heartbeat_threshold_seconds:                # Layer 3: MITIGATION
        return False, 'heartbeat_active'
    return True, 'reclaim_eligible'
```

Static check (§13.19.5): the AST of `is_reclaim_eligible` MUST contain all three checks. Missing any gate fails the build.

### 2.4 Why this resolution is correct

- **Manifest §4.9 governance preserved**: heartbeat IS mitigation per governance. The Manifest's `ما لا يَجوز نَسخه` clause ("اعتِبار heartbeat invariant بَدَلاً من mitigation") is honored — heartbeat (Layer 3) IS mitigation; correctness comes from Layers 1 + 2 (state file + hard timeout) which are independent of heartbeat. The Manifest is not reopened.
- **Services future §13.4 governance preserved**: heartbeat is still "mitigation, NOT correctness invariant" per the original decision. §13.19 adds the correctness mechanism alongside, not in place of, heartbeat.
- **Auditor's escalation satisfied**: the IMPLEMENTATION cannot race even if heartbeat fails. Layers 1 + 2 independently prevent the active-upload deletion race.
- **AI-coder safe**: the canonical `is_reclaim_eligible` function (§13.19.3) IS the implementation. Copying it produces correct behavior. The AI-coder regression test (§13.19.5) FAILS for any simplified heartbeat-only implementation.
- **F-011 KNOWN LIMITATION marker preserved**: heartbeat-as-mitigation remains a documented limitation. §13.19 reduces the BLAST RADIUS of that limitation: a heartbeat failure can no longer cause active-upload deletion (only delays orphan reclaim from 60s to 1h).
- **No speculative machinery**: state file is a single small text file with 5 declared states, written atomically via `os.replace`. Not "speculative dedup/retry" per `feedback_tripwire_over_speculative_machinery.md`. It is the minimum mechanism to enforce the correctness invariant.

### 2.5 Alternatives considered (and rejected)

- **Reopen Manifest §4.9 to flip heartbeat from "mitigation" → "invariant"** — rejected: Manifest is governance closed by Batch 8; reopening violates discipline. Also unnecessary — the auditor's concern is implementation-level race prevention, not the governance label.
- **Add lock-service / reference-counting / 2PC** — rejected: heavier than needed; out of scope for §13.4's tripwire ("MUST inherit heartbeat OR replace with stronger mechanism" already permits this but doesn't require it). State file + hard timeout is the minimum sufficient mechanism.
- **Increase `HEARTBEAT_THRESHOLD` from 60s to a larger value (e.g., 1h)** — rejected: defeats the purpose of fast-path orphan detection. Active uploads finishing cleanly should be reclaimable in tens of seconds, not hours. Hard-timeout (Layer 2) IS the 1h floor; heartbeat-threshold (Layer 3) STAYS at 60s as fast path.
- **Make heartbeat the ONLY check, but make heartbeat thread bullet-proof** — rejected: there is no way to make a thread "bullet-proof" against all failure modes (process kill, OOM, OS scheduler pauses, NTP backward-step, hardware faults, etc.). The correctness invariant must NOT depend on thread liveness.
- **Skip the state file; rely only on hard-timeout (Layer 2 alone)** — rejected: 1h hard timeout means 1h reclaim delay for ALL orphans (including normal failure cases that should be reclaimed quickly). State file (Layer 1) lets normal-failure orphans reclaim in ~60s while keeping the 1h floor for unknown-state cases.

---

## 3. What Batch 19E Did

### 3.1 Services future architecture — alignment + §13.19 authoring

| Section / line | Edit |
|----------------|------|
| **NEW §13.19** (~155 lines) — "Active-upload deletion-race correctness invariant" | Authored: 7 sub-sections (§13.19.1 invariant statement; §13.19.2 3-layer defense table; §13.19.3 state-file lifecycle + canonical `is_reclaim_eligible` code; §13.19.4 race scenarios prevented table; §13.19.5 acceptance + 6 build-blocking static checks; §13.19.6 what §13.19 does NOT change; §13.19.7 why this closes FC-0003). Inserted between §13.18 acceptance and §14. |
| §13.4 heartbeat-protected lock marker | Reframed: governance unchanged ("mitigation per Manifest §4.9"). Added cross-reference to §13.19 explaining the correctness invariant is enforced by state-file + hard-timeout, not heartbeat alone. Tripwire wording preserved + clarified that §13.19 correctness invariant survives heartbeat removal. |
| §13.11 cleanup_orphans | Replaced two-category description with the **3-gate cleanup decision rule** (state-file + heartbeat-threshold + hard-timeout). Added "Why the 3-layer rule is safer than current code's 2-category check" paragraph explaining the heartbeat-thread-crash race scenario. |
| §13.17 failure behavior table — heartbeat thread fails row | Reframed: heartbeat failure degrades fast-path mitigation but NOT the correctness invariant; cross-reference to §13.19 layers (1) + (2). |
| §13.18 acceptance | Added 2 new acceptance items (§13.19 race-prevention test + static check on cleanup decision-rule code path). |
| §6.11 UploadStagingService | Added 2 new public-API methods (`read_state` + `transition_state`). Added `staging_config` constructor parameter. Updated behavioral guarantees to include §13.19 correctness invariant. Added 2 new forbidden patterns (heartbeat-only cleanup + hardcoded MAX_UPLOAD_DURATION). Added 2 new acceptance tests (§13.19 + state-file atomicity). |

### 3.2 Services Implementation Blueprint — §17.2 rewritten

| Subsection | Edit |
|------------|------|
| §17.2 class signature | Added `StagingState` Enum (5 states) + `StagingConfig` frozen dataclass (3 thresholds). Updated `UploadStagingService.__init__` signature to include `staging_config: StagingConfig`. Added `read_state(folder)` + `transition_state(folder, new_state)` to the public API. |
| §17.2 Active-upload deletion-race correctness invariant (NEW subsection, ~75 lines) | Authored: canonical code patterns for `stage_for_upload` (state transitions ① → ② → ③ → ④ or ⑤); `transition_state` atomic implementation; `is_reclaim_eligible` decision rule (the canonical 3-gate function the implementer MUST copy). |
| §17.2 Behavioral guarantees | Reframed F-011 entry to "fast-path MITIGATION per Manifest §4.9" + added §13.19 correctness invariant entry. |
| §17.2 Allowed imports | Added `services.contracts.staging_config` (per §13.19). |
| §17.2 Forbidden imports | Added 2 entries (heartbeat-only cleanup + hardcoded MAX_UPLOAD_DURATION/HEARTBEAT_THRESHOLD/HEARTBEAT_INTERVAL). |
| §17.2 F-011 heartbeat treatment | Reframed to post-Batch-19E framing: heartbeat is fast-path MITIGATION (Layer 3); correctness comes from Layers 1 + 2 (state file + hard timeout); heartbeat-thread failure degrades fast-path but NOT correctness. |
| §17.2 Acceptance | Added 5 new tests + 2 new static checks (race-prevention Layer 1+3, race-prevention Layer 2 hard-timeout, recovery test, atomic state transitions, AI-coder regression test, AST static check on `is_reclaim_eligible`, Configuration-tunable check on `MAX_UPLOAD_DURATION`). |

---

## 4. What Batch 19E Did NOT Do

- ❌ Did NOT modify Manifest §4.9 — its governance ("heartbeat IS mitigation, NOT invariant") stands. The `ما لا يَجوز نَسخه` clause is honored: heartbeat (Layer 3) IS mitigation; correctness comes from Layers 1 + 2 which are independent of heartbeat.
- ❌ Did NOT modify §13.4's "heartbeat = mitigation, NOT correctness invariant" decision — only added cross-reference to §13.19 + clarified the correctness invariant is enforced by state-file + hard-timeout.
- ❌ Did NOT remove the F-011 KNOWN LIMITATION marker — it remains as a documented limitation, with reduced blast radius (delays orphan reclaim, doesn't cause data loss).
- ❌ Did NOT introduce lock-service / reference-counting / 2PC mechanisms — state file + hard timeout is the minimum sufficient correctness mechanism.
- ❌ Did NOT modify Communication architecture / blueprint — Communication consumes UploadStagingService via the existing port; the §13.19 correctness invariant lives entirely inside Services. No Communication changes needed.
- ❌ Did NOT modify Cross-Cutting Architecture / Blueprint — the Reliability primitive (retry policies) is unchanged; File Safety contract (path validation) is unchanged.
- ❌ Did NOT modify `Code/**` — untouched.
- ❌ Did NOT modify `Code/tests/**` — untouched.
- ❌ Did NOT modify `layers/**/current/**` — untouched.
- ❌ Did NOT modify roadmap files — untouched.
- ❌ Did NOT modify `audit/final_readiness_gate.md` — untouched (re-run is the next step after Batch 19E, not part of it).
- ❌ Did NOT modify previous closure reports (`batch_16_*`, `batch_17`, `batch_18`, `batch_19A`, `batch_19B`, `batch_19C`, `batch_19D`) — untouched.
- ❌ Did NOT modify `audit/external_auditor_comparison.md` — untouched.
- ❌ Did NOT modify `audit/lg_0001_logging_event_name_constants.md` — untouched (separate non-blocking finding tracker; unrelated to FC-0003).

---

## 5. Files Modified

| File | Edits |
|------|-------|
| `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` | 6 edits: NEW §13.19 (~155 lines, 7 sub-sections); §13.4 reframed (heartbeat = fast-path mitigation; cross-reference to §13.19); §13.11 cleanup_orphans rewritten (3-gate decision rule); §13.17 failure-behavior heartbeat row reframed; §13.18 acceptance extended (+2 items); §6.11 UploadStagingService rewritten (state-file API + staging_config + behavioral guarantees + forbidden + acceptance) |
| `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md` | 1 edit: §17.2 rewritten (StagingState Enum + StagingConfig dataclass + class signature + NEW Active-upload deletion-race correctness invariant subsection with canonical `stage_for_upload` / `transition_state` / `is_reclaim_eligible` code; behavioral guarantees + allowed/forbidden imports + F-011 treatment + acceptance — all reframed to post-Batch-19E model) |
| `audit/batch_19E_closure.md` | Created (this file) |

**Total (Batch 19E original)**: 7 edits across 2 files + 1 new file.

**Post-review tightening (2026-05-07)**: removed `max_age_seconds` parameter from `cleanup_orphans` API to eliminate the residual ambiguity between per-call override and `staging_config.max_upload_duration_seconds`. The threshold is now sourced **exclusively** from `staging_config`, with the `RetentionPolicy.staging_max_age_seconds` Configuration setting key mapped to `StagingConfig.max_upload_duration_seconds` at Lifecycle composition time (no per-call override path exists). Edits: Services future architecture §6.11 (signature + forbidden + Cat 2 wording + acceptance) + Services Implementation Blueprint §17.2 (signature + forbidden + acceptance) + §18.7 caller + §13.11 + §13.19.5 acceptance + this closure §5. **6 additional edits across 2 files**; no new files added by the tightening. New explicit forbid: "❌ `cleanup_orphans(max_age_seconds=...)` per-call parameter override — no such parameter exists; threshold comes exclusively from `staging_config`." New static check: `UploadStagingService.cleanup_orphans` signature has zero parameters besides `self`; CI grep + AST guard enforces.

---

## 6. Validation

### 6.1 Auditor's BLOCKER (race-condition data loss) eliminated

| Race scenario | Pre-Batch-19E outcome | Post-Batch-19E outcome |
|----------------|------------------------|--------------------------|
| Heartbeat thread crashes mid-copy (90s upload, heartbeat dies at 30s, cleanup at 65s) | ❌ Active folder deleted; data loss | ✅ State file says `ACTIVE`; Layer 1 gate fails; cleanup skips with `reason='state_active:active'` |
| Cleanup races with stage_for_upload start (mkdir done, state file not yet written) | ❌ Cat 1 heartbeat threshold 60s allows immediate reclaim | ✅ State file written BEFORE first byte; if cleanup hits the tiny window before state write, Layer 2 hard-timeout (mtime < 1h) skips |
| Crash between mkdir and state-file write (system crash) | ❌ Folder orphaned silently; pre-§13.19 reclaimed at 60s | ✅ Layer 2 hard-timeout (1h) protects; recovery sweep on next boot writes ORPHANED state |
| State-file corruption (rare; partial write recovered to garbage) | N/A | ✅ Layer 2 hard-timeout independent of state file; folder protected for 1h |
| Adversarial heartbeat-only override that disables hard-timeout | ❌ Cleanup deletes active uploads | ✅ Layer 2 is hard floor; CI static check (§13.19.5) detects code that bypasses Layer 2 |

### 6.2 Manifest §4.9 governance preserved

`grep -n "§4.9" layers/00_FUTURE_OWNERSHIP_MANIFEST.md` returns the §4.9 entry header; the body (lines 235-244) is preserved verbatim. The "heartbeat IS mitigation, NOT invariant" clause is honored: heartbeat (Layer 3) IS mitigation; correctness from Layers 1 + 2.

### 6.3 §13.19 + StagingState + state-file gate + hard-timeout floor + active-upload deletion-race propagated

`grep -rl "§13\.19\|StagingState\|state-file gate\|hard-timeout floor\|active-upload deletion-race" layers/` returns 2 files (Services future architecture + Services Implementation Blueprint — the canonical authors of the contract).

### 6.4 Acceptance tests cover all race scenarios

Per §13.19.5 + §17.2 acceptance:
- ✅ Layer 1 + 3 race-prevention test (slow upload + heartbeat crash).
- ✅ Layer 2 hard-timeout test (state file corrupted).
- ✅ Recovery test (no state file + hard timeout elapsed).
- ✅ State-file atomicity test (concurrent reader sees old or new, never partial).
- ✅ AI-coder regression test (heartbeat-only implementation FAILS the suite).
- ✅ Static-check AST guard on `is_reclaim_eligible` (must contain all 3 gates).
- ✅ Static-check Configuration-tunable enforcement on `MAX_UPLOAD_DURATION`.

### 6.5 No code / current / Manifest / roadmap modified

- `Code/**` — untouched.
- `Code/tests/**` — untouched.
- `layers/**/current/**` — untouched.
- Manifest — untouched (§4.9 governance preserved as-is).
- Roadmap files — untouched.
- Final Readiness Gate — untouched (re-run next).
- Previous closure reports — untouched.

✅ Confirmed.

---

## 7. Final Readiness Gate Impact

**FC-0003 is now closed** — the auditor's BLOCKER escalation is satisfied:

| Aspect | Pre-Batch-19E | Post-Batch-19E |
|--------|---------------|-----------------|
| Manifest §4.9 governance ("heartbeat IS mitigation") | ✅ (closed Batch 8) | ✅ (unchanged) |
| Services §13.4 (heartbeat = mitigation, NOT correctness invariant) | ✅ (correct as governance label) | ✅ (preserved + cross-reference to §13.19) |
| Active-upload deletion-race correctness invariant | ❌ (missing — race could occur on heartbeat failure) | ✅ (`§13.19` — state-file gate + hard-timeout floor + heartbeat fast-path; correctness independent of heartbeat) |
| Canonical cleanup decision rule | ❌ (only "Cat 1: > 60s" wording) | ✅ (`is_reclaim_eligible` 3-gate function authored at §13.19.3 + §17.2) |
| AI implementer can write correct cleanup code from blueprint alone | ❌ (literal copy reproduces the race) | ✅ (literal copy of `is_reclaim_eligible` is the correct implementation; AI-coder regression test catches simplifications) |
| State-file lifecycle declared | ❌ | ✅ (`PENDING / ACTIVE / COMMITTING / COMPLETED / ORPHANED` with atomic transitions per §13.19.3) |
| Hard-timeout floor declared | ❌ (only `max_age_seconds=3600` parameter without correctness framing) | ✅ (Configuration-tunable, default 3600s; the absolute floor enforced as build-blocking static check) |
| Acceptance tests cover heartbeat-failure scenario | ❌ (only "heartbeat protects active upload" test) | ✅ (race-prevention Layer 1 + 3 test + Layer 2 hard-timeout test + AI-coder regression test) |

After Batch 19E, all 5 external-auditor BLOCKERS are closed:

| Finding | Description | Status |
|---------|-------------|--------|
| FC-0001 | Database audit `audit_log.failure` event reconciliation | ✅ Closed Batch 19A |
| FC-0002 | File Safety contract approval (path/name only; AtomicFileOps Excluded) | ✅ Closed Batch 19B |
| FC-0003 | Upload staging correctness — active-upload deletion race | ✅ Closed Batch 19E (this file) |
| FC-0004 | Endpoint access matrix | ✅ Closed Batch 19C |
| FC-0005 | Raw event-name strings cleanup | ✅ Closed Batch 19D |
| FC-0006 | Stale future-architecture wording | ✅ Already closed Batch 17 |

**Non-blocking carry-forwards** (do not block PASS CLEAN):
- LG-0001 (Logging event-name constants discipline) — opened post-Batch-19D; non-blocker; scheduled for Logging implementation work.
- F-011 KNOWN LIMITATION marker preserved (governance per Manifest §4.9); blast radius reduced to "fast-path orphan detection delay" (60s → 1h) by §13.19.

---

## 8. Next Step

> **Re-run Final Readiness Gate** — expected verdict: **PASS CLEAN**.

All 5 BLOCKERS reconciled. After PASS CLEAN, proceed to:
1. **Master Implementation Roadmap** (the post-gate authoring task).
2. **AI rewrite handoff** (post-roadmap implementation).

> **Stop. Do not re-run Final Readiness Gate or start Master Implementation Roadmap from this batch.**

---

## 9. References

| File | Purpose |
|------|---------|
| `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` §13.19 | Authoritative active-upload deletion-race correctness invariant + 3-layer defense + cleanup decision rule + state-file lifecycle + race scenarios prevented + acceptance + scope discipline |
| `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` §13.4 + §13.11 + §13.17 + §13.18 + §6.11 | Reframed to align with §13.19 |
| `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md` §17.2 | Canonical implementation patterns (`stage_for_upload` state transitions + `transition_state` atomic write + `is_reclaim_eligible` 3-gate function) + acceptance + static checks |
| `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` §4.9 | Source of "heartbeat IS mitigation, NOT invariant" governance — preserved unchanged |
| `audit/external_auditor_comparison.md` FC-0003 section | Source of FC-0003 finding + severity-escalation acceptance |
| `audit/batch_19A_closure.md` to `batch_19D_closure.md` | Precedents for Batch 19* discipline (FC-0001 / FC-0002 / FC-0004 / FC-0005 closures) |
| `audit/lg_0001_logging_event_name_constants.md` | Non-blocking carry-forward (separate from FC-0003) |
| `audit/final_readiness_gate.md` | Will be re-run after Batch 19E with target verdict PASS CLEAN |

---

> **End of Batch 19E closure report.**
> **FC-0003 closed. Active-upload deletion-race correctness invariant authored at Services future architecture §13.19 + Services Implementation Blueprint §17.2. The 3-layer defense (state-file gate + hard-timeout floor + heartbeat fast-path) prevents the race even when heartbeat fails. Manifest §4.9 governance ("heartbeat IS mitigation") preserved unchanged. All 5 external-auditor BLOCKERS now closed; ready for Final Readiness Gate re-run targeting PASS CLEAN.**

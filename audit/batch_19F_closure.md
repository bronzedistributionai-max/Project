# Batch 19F — BIR-BLOCKER-001 + BIR-BLOCKER-002 Audit Event Semantic Split + Naming Sweep

> **Date**: 2026-05-07
> **Driver**: Two BIR-level findings raised after Batch 19E:
> - **BIR-BLOCKER-001**: legacy `AUDIT_LOG_FAILURE` (uppercase) still used as **active future guidance** in Communication + Services future docs, alongside the canonical lowercase `audit_log.failure`. Risk: AI implementer copies the legacy name as if it were canonical.
> - **BIR-BLOCKER-002**: even after unifying the name, the same `audit_log.failure` event was bound to TWO incompatible semantics (Database BUG-06 audit-write threshold vs. Services Phase C orphan reconciliation), with a heterogeneous payload force-fitting both — violating the Single-Owner Rule and creating runtime ambiguity for subscribers.
> **Verification source**: investigation report (this conversation) — both findings confirmed real and unaddressed by Batch 19A.
> **Resolution model selected**: **Two sub-batches**: (a) **Semantic split** at Cross-Cutting registry — `audit_log.failure` reserved for Semantic A (Database BUG-06 audit-write threshold) only; NEW `maintenance.orphan_reconciliation_failed` event authored for Semantic B (Services Phase C orphan reconciliation). (b) **Context-classified naming sweep** across Communication + Services + Logging future docs — replacing each occurrence of legacy `AUDIT_LOG_FAILURE` with the appropriate canonical name based on its semantic context (NOT mechanical replace).

---

## 1. Why both findings were real BLOCKERs

### 1.1 BIR-BLOCKER-001 — legacy name in active future guidance

Pre-Batch-19F: `AUDIT_LOG_FAILURE` (uppercase legacy) appeared in **active future guidance** at 16 sites across Communication + Services future docs:

- **Communication future architecture** §11.13 line 1390 (Authorization failure behavior): "AUDIT_LOG_FAILURE event published if persistent (per Services & Jobs future §10)."
- **Communication future architecture** §19.14 line 2384 (Audit of auth failures): "AUDIT_LOG_FAILURE event if persistent (per Manifest §4.1)."
- **Communication blueprint** §22.12 line 3313 (Audit of auth failures): "AUDIT_LOG_FAILURE event if persistent (per Manifest §4.1)."
- **Services future architecture**: 13 sites (lines 142, 163, 451, 829, 856, 857, 1684, 2526, 2534, 2576, 2604, 2605, 3231, 3425, 3446, 3517, 3711).
- **Services blueprint**: 9 sites including the **executable code example** at line 1243: `self.event_publisher.publish(AUDIT_LOG_FAILURE_EVENT(stuck_folders=[orphan]))`.

Batch 19A had reconciled Database + Logging + Cross-Cutting registry to the canonical lowercase `audit_log.failure`. But Batch 19A's allowed-files scope was Database internal contradictions only; Communication + Services were untouched.

**Implementer harm**: AI sees the executable code at Services blueprint line 1243 and copies `AUDIT_LOG_FAILURE_EVENT(...)`. This:
- Fails Cross-Cutting §3.3 + §7.4.1 static check (raw event-name string forbidden at publish call sites).
- Uses an undefined identifier (`AUDIT_LOG_FAILURE_EVENT` doesn't exist in `EventNames` class).
- Misleads about the canonical name (`audit_log.failure` lowercase is canonical).

### 1.2 BIR-BLOCKER-002 — semantic ambiguity + Single-Owner Rule violation

Pre-Batch-19F: `audit_log.failure` carried TWO incompatible semantics:

| Semantic | Source | Publisher (claimed) | Payload (claimed) |
|----------|--------|---------------------|--------------------|
| **A** Audit-row WRITE threshold | history_db audit row write fails N consecutive times; BUG-06 atomic latch trips | Database | `failure_count`, `threshold` |
| **B** Filesystem orphan reconciliation | `purge_deletions` Phase C reconciliation finds folders without DB rows OR DB rows without folders that could not be auto-cleaned | Services / MaintenanceService | `stuck_folders` (count + ids) |

The Cross-Cutting registry merged both into a single event:
- Architecture §6.1 (line 488): publisher = "Services (Database via reconciliation)" — ambiguous.
- Blueprint §7.4 (line 831): payload = `AuditLogFailureEvent(stuck_folders, failure_count, threshold)` — heterogeneous (combines fields from A and B; some are nonsensical in each context).

Single-Owner Rule (Cross-Cutting Architecture §6.1 / §7.3) was broken because both Database and Services published the same event for different reasons.

**Implementer harm**: Logging subscriber receives the event, but cannot tell which semantic applies from the event_name alone. Subscriber's handler must inspect `len(stuck_folders) > 0` (fragile, undocumented) to discriminate, OR be written incorrectly for one of the semantics.

---

## 2. Resolution model — selected

### 2.1 Sub-batch (a) — Semantic split

**Authored at Cross-Cutting Architecture §6.1 + Blueprint §7.4 + §7.4.1 EventNames**:

| Event | Semantic | Owner / Publisher | Payload |
|-------|----------|---------------------|---------|
| `audit_log.failure` (preserved name) | **Semantic A only** — Database BUG-06 audit-write threshold | **Database** (single owner per Single-Owner Rule) | `AuditLogFailureEvent(failure_count: int, threshold: int)` — `stuck_folders` field REMOVED |
| `maintenance.orphan_reconciliation_failed` (NEW name) | **Semantic B** — Services Phase C orphan reconciliation alert | **Services & Jobs / MaintenanceService** (single owner) | `MaintenanceOrphanReconciliationFailedEvent(stuck_folders: tuple[StuckFolderRef, ...], purge_run_id: str, phase: Literal['phase_a_dangling_folder', 'phase_b_dangling_row'])` |

The new event name was selected per user direction: **`maintenance.orphan_reconciliation_failed`** (vs alternatives `purge.orphan_detected` / `maintenance.orphan_reconciliation_detected`). The "_failed" suffix matches the actual semantic (reconciliation tried to clean up but orphans survived) per Services architecture §14.5 wording ("surviving orphans").

EventNames class extended:
- `AUDIT_LOG_FAILURE = 'audit_log.failure'` — preserved (Semantic A annotation added).
- `MAINTENANCE_ORPHAN_RECONCILIATION_FAILED = 'maintenance.orphan_reconciliation_failed'` — NEW.

The `phase` field discriminates between the two reconciliation sub-cases:
- `'phase_a_dangling_folder'` — DB row purged but folder remains.
- `'phase_b_dangling_row'` — folder gone but DB row not yet purged.

### 2.2 Sub-batch (b) — Context-classified naming sweep

Per user's caveat ("لا تستبدل ميكانيكياً كل شيء إلى `audit_log.failure`"), each occurrence was classified into one of three contexts:

| Context | Canonical name |
|---------|----------------|
| **(A)** Audit-row write failure / BUG-06 threshold | `EventNames.AUDIT_LOG_FAILURE` = `'audit_log.failure'` |
| **(B)** Orphan/reconciliation after purge | `EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED` = `'maintenance.orphan_reconciliation_failed'` |
| **(C)** Persistent auth failures (Communication §11.13 / §19.14 / §22.12) | Verified to be **Semantic A** — Communication writes audit row via Database AuditWriter; if write itself fails persistently, Database (NOT Communication) publishes `audit_log.failure` per BUG-06 latch. Reconciled to canonical lowercase + clarifying note that Database (not Communication) publishes. |
| **(D)** Historical / Manifest-citation / current-code description | Preserved as-is with explicit "legacy macro `AUDIT_LOG_FAILURE` is current-code wording only" framing where applicable. |

### 2.3 Why this resolution is correct

- **Manifest §4.1 governance preserved**: Manifest's audit-ownership split (Database storage + Logging semantics + per-layer caller via contract) is unchanged. Batch 19F refines the event-level decomposition WITHIN Logging's "alert semantics" ownership without reopening Manifest §4.1.
- **Single-Owner Rule restored**: each of the two events has exactly ONE publisher. Database publishes `audit_log.failure` only (Semantic A); Services/MaintenanceService publishes `maintenance.orphan_reconciliation_failed` only (Semantic B). CI grep + AST guard per Cross-Cutting §6.1 / §7.3 enforces.
- **Heterogeneous-payload anti-pattern eliminated**: each event has a typed payload appropriate to its semantic only. `failure_count` / `threshold` are gone from Semantic B; `stuck_folders` / `phase` are gone from Semantic A.
- **Subscriber unambiguous**: Logging now has TWO distinct subscribers — `AuditFailureSubscriber` for Semantic A, `OrphanReconciliationSubscriber` for Semantic B (per Logging blueprint §17.2 + §17.2-bis). Each has its own handler with appropriate semantics + remediation.
- **Auditor's user caveat honored**: Communication's auth-failure context was VERIFIED to be Semantic A (audit-row write threshold) before reconciling, NOT mechanically replaced. The clarifying note explicitly says Database publishes, not Communication.

### 2.4 Alternatives considered (and rejected)

- **Keep one event with discriminator field** (e.g., `kind: Literal['audit_threshold', 'orphan']`) — rejected: still violates Single-Owner Rule (two publishers). Discriminator-based event design is inferior to genuine event split when the publishers are different.
- **Mechanical replace `AUDIT_LOG_FAILURE` → `audit_log.failure` everywhere** — rejected per user's explicit caveat: would force Services orphan-reconciliation contexts onto Database's BUG-06 semantic, perpetuating BIR-BLOCKER-002.
- **Alternative names for Semantic B** (`purge.orphan_detected`, `maintenance.orphan_reconciliation_detected`) — rejected: user explicitly preferred `maintenance.orphan_reconciliation_failed` because the actual semantic is "reconciliation tried but orphans persist", not just "orphans detected".
- **Reopen Manifest §4.1 to redeclare ownership** — rejected: Manifest §4.1 governance is correct; the split happens WITHIN Logging's "alert semantics" ownership. No Manifest edit needed.

---

## 3. What Batch 19F Did

### 3.1 Cross-Cutting Architecture — semantic split at registry

| Section / line | Edit |
|----------------|------|
| §6.1 line 488 (audit_log.failure row) | Reframed: publisher = **Database** (single owner per Single-Owner Rule); payload = `failure_count`, `threshold`; **Semantic A only** annotation; explicit "does NOT cover orphan-reconciliation alerts" pointer to next row. |
| §6.1 NEW row (after audit_log.failure) | Authored: `maintenance.orphan_reconciliation_failed` — Services & Jobs (MaintenanceService Phase C); Logging + UI subscribers; payload `stuck_folders, purge_run_id, phase`; Single-Owner Rule citation. |

### 3.2 Cross-Cutting Implementation Blueprint — descriptor split + EventNames extension

| Section / line | Edit |
|----------------|------|
| §7.4 (line 831) `audit_log.failure` descriptor | Payload reduced to `AuditLogFailureEvent(failure_count: int, threshold: int)` — `stuck_folders` removed (Semantic A only). Explicit "Batch 19F semantic split" note. |
| §7.4 NEW subsection "Maintenance / orphan reconciliation" | Authored: `maintenance.orphan_reconciliation_failed` — `MaintenanceOrphanReconciliationFailedEvent(stuck_folders, purge_run_id, phase)`. Owner: Services & Jobs / MaintenanceService. Single-Owner Rule annotation. |
| §7.4.1 EventNames class | Added `MAINTENANCE_ORPHAN_RECONCILIATION_FAILED = 'maintenance.orphan_reconciliation_failed'` to a new "Maintenance / orphan reconciliation" group. Existing `AUDIT_LOG_FAILURE = 'audit_log.failure'` annotated with Semantic A scope. |

### 3.3 Communication future — Semantic A clarification (3 sites)

| File | Line | Edit |
|------|------|------|
| Communication architecture §11.13 | 1390 | "AUDIT_LOG_FAILURE event published if persistent" → reframed to canonical lowercase + Semantic A annotation + explicit "**Database publishes**, not Communication" + role clarification (Communication writes audit row via Database AuditWriter; Database's BUG-06 latch trips if writes fail persistently). Cross-reference to `maintenance.orphan_reconciliation_failed` for orphan contexts. |
| Communication architecture §19.14 | 2384 | Same reframing pattern. |
| Communication blueprint §22.12 | 3313 | Same reframing pattern. |

### 3.4 Services future — Semantic B reattribution (16 sites)

Services future architecture (`00_services_jobs_future_architecture.md`):
- §3.6 line 142 (preserved invariants): `AUDIT_LOG_FAILURE no dedup` → `maintenance.orphan_reconciliation_failed no dedup` + Batch 19F annotation.
- §3.7 line 163 (weakness fixes): F-014 reconciliation → canonical name with retirement note.
- §3.8 (consumer table) line 451: `AUDIT_LOG_FAILURE for surviving orphans` → canonical name + cross-reference.
- §6.X line 829 (code comment in run_purge_deletions): comment updated.
- §6.X lines 856-857 (acceptance tests): updated.
- §7.X line 1684 (observability table): subscription target updated.
- §14.5 line 2526: Phase C reconciliation publishes `maintenance.orphan_reconciliation_failed` + phase discriminator (`'phase_a_dangling_folder'` / `'phase_b_dangling_row'`).
- §14.5 line 2534, 2576 (failure description), 2604-2605 (acceptance): updated.
- §X line 3231: event-table row reframed; explicit retirement of AUDIT_LOG_FAILURE overload for Services orphan contexts.
- §X line 3425 (failure-mode table): row updated + explicit "NOT `audit_log.failure`" disambiguator.
- §X line 3446 (events table): split into multi-row note (`dead_letter.enqueued`, `maintenance.orphan_reconciliation_failed`, `db.health_degraded`) + explicit "audit_log.failure NOT published from Services contexts".
- §X line 3521: behavioral preservation table row updated.
- §X line 3711: scoped purge coordination acceptance updated.

Services blueprint (`01_services_jobs_implementation_blueprint.md`):
- §X lines 1241-1243: **executable code example** — `AUDIT_LOG_FAILURE_EVENT(stuck_folders=[orphan])` → `event_publisher.publish(event_name=EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED, payload=MaintenanceOrphanReconciliationFailedEvent(stuck_folders=(orphan,), purge_run_id=..., phase=orphan.phase))` — uses canonical EventNames constant + correct API signature + correct payload type.
- §X lines 1322-1323 (acceptance): updated.
- §X line 1418 (events table — reasons for immediate publish): split into 2 rows for Semantic A + Semantic B.
- §X line 1645 (Logging observability subscriber description): updated to note Logging subscribes to BOTH events with separate handlers.
- §X line 3349 (Phase C blueprint): updated.
- §X line 3590 (event-publication table — MaintenanceService reconciliation): canonical name with EventNames constant cited.
- §X line 3893 (failure-mode table): updated.
- §X line 3926 (events list): split into 4 rows + explicit "audit_log.failure NOT published from Services contexts".
- §X line 3971 (test scenarios): updated.

### 3.5 Logging future — Semantic split subscribers (4 edits)

| File | Section | Edit |
|------|---------|------|
| Logging architecture | §3.X line 285 (BUG-06 atomic latch invariant) | Annotated as "Semantic A only" + cross-reference to Semantic B (`maintenance.orphan_reconciliation_failed`) handled by separate subscriber. |
| Logging architecture | §7.6 line 885 (alert taxonomy table) | `audit_log.failure` row annotated as Semantic A + handler `AuditFailureSubscriber`. NEW row: `maintenance.orphan_reconciliation_failed` — Semantic B + handler `OrphanReconciliationSubscriber` (separate). |
| Logging blueprint | §17.2 (AuditFailureSubscriber) | Section title + class docstring annotated as Semantic A only. Cross-reference to §17.2-bis for Semantic B handler. |
| Logging blueprint | §17.2-bis (NEW — OrphanReconciliationSubscriber) | Authored: full class definition (constructor, `start()` subscribing via `EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED`, handler `_on_orphan_reconciliation_failed` with per-orphan WARN log + UI banner notification). 5 acceptance + static-check items including: subscribers do NOT cross-subscribe (Semantic A handler doesn't get Semantic B events and vice versa); subscriber uses symbolic constant per §3.3. |

### 3.6 Database future — verified clean

Database future architecture + blueprint already used canonical lowercase `audit_log.failure` per Batch 19A reconciliation (line 489 + 771 in blueprint; line 105 + 331 in architecture). Only legitimate `AUDIT_LOG_FAILURE` references remaining are explicit "legacy macro is current-code wording only" annotations and an anti-pattern forbid (line 782): `❌ event_bus.publish('AUDIT_LOG_FAILURE', ...)` — still correctly forbidden. No edits needed.

---

## 4. What Batch 19F Did NOT Do

- ❌ Did NOT modify Manifest §4.1 — its audit-ownership split governance is unchanged. Manifest's title `4.1 history_db audit / AUDIT_LOG_FAILURE` and body references remain as governance text — Batch 19F refines event decomposition WITHIN that governance.
- ❌ Did NOT reopen Cross-Cutting Architecture §1–§23 first-impl scope — only added one row to §6.1 registry + cross-reference annotations on the existing row.
- ❌ Did NOT modify `Code/**`, `Code/tests/**`, `layers/**/current/**`.
- ❌ Did NOT modify `audit/external_auditor_comparison.md`, `audit/final_readiness_gate.md`, previous closure reports (`batch_16_*`, `batch_17`, `batch_18`, `batch_19A` through `batch_19E`), `audit/lg_0001_logging_event_name_constants.md`.
- ❌ Did NOT modify roadmap files.
- ❌ Did NOT modify `audit/external_auditor_comparison.md` even though it cites the original audit findings — that file is preserved as historical evidence.
- ❌ Did NOT modify Logging architecture's prior Batch 11 reconciliation history (lines 4089-4125) — those describe the original `audit.alert_threshold_reached` → `audit_log.failure` migration and remain accurate as historical record.
- ❌ Did NOT mechanically replace `AUDIT_LOG_FAILURE` everywhere — each occurrence was classified by semantic context per §2.2 above. Communication's 3 references were verified to be Semantic A (auth-failure → audit-row write context) and reconciled accordingly; Services' 22 references were verified to be Semantic B (orphan reconciliation) and reconciled accordingly.
- ❌ Did NOT touch the Python constant identifier `AUDIT_LOG_FAILURE_THRESHOLD` (Logging blueprint line 3179) — it's a SCREAMING_SNAKE_CASE Python config-constant identifier (default value 3 for `_FAILURE_ALERT_THRESHOLD`); unrelated to event-name canonicalization.

---

## 5. Files Modified

| File | Edits |
|------|-------|
| `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` | §6.1 registry: 1 row reframed (Semantic A annotation) + 1 NEW row (Semantic B `maintenance.orphan_reconciliation_failed`) — 2 edits |
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` | §7.4: descriptor reframed + NEW subsection authored; §7.4.1 EventNames: NEW constant + Semantic A annotation — 3 edits |
| `layers/04_communication/future/00_communication_future_architecture.md` | §11.13 + §19.14: 2 sites reframed to canonical lowercase + Semantic A annotation + Database-publishes clarification |
| `layers/04_communication/future/01_communication_implementation_blueprint.md` | §22.12: 1 site reframed (same pattern) |
| `layers/05_services_and_jobs/future/00_services_jobs_future_architecture.md` | 13 sites reframed (Semantic B reattribution to `maintenance.orphan_reconciliation_failed`) + phase discriminator added (`phase_a_dangling_folder` / `phase_b_dangling_row`) |
| `layers/05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md` | 9 sites reframed including the executable code example (line 1243): correct EventNames constant + correct payload type + correct API signature |
| `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` | §3.X (BUG-06 invariant) + §7.6 (alert taxonomy table) — 2 edits annotating Semantic A + adding Semantic B row |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` | §17.2 (AuditFailureSubscriber annotated Semantic A) + §17.2-bis (NEW OrphanReconciliationSubscriber) — 2 edits |
| `audit/batch_19F_closure.md` | Created (this file) |

**Total (Batch 19F original)**: ~33 edits across 8 files + 1 new file.

**Post-verification tightening (2026-05-07)**: 4 additional edits to close residual `stuck_folders` references in `audit_log.failure` payload claims caught by the post-19F verification sweep:
1. Database blueprint §9.4 line 776 — active contract; `stuck_folders` removed from `audit_log.failure` payload schema; explicit annotation that orphan-reconciliation context uses `maintenance.orphan_reconciliation_failed` (Services publishes, not Database).
2. Cross-Cutting Architecture §6.6 line 560 — historical Batch 11 RCG-001 / F-006 reconciliation note annotated with "Superseded by Batch 19F semantic split" pointer.
3. Cross-Cutting Blueprint §F-006 Resolution Note line 4021 — historical Batch 11 reconciliation note annotated with "Superseded by Batch 19F semantic split" pointer.
4. Logging architecture line 4126 — historical Batch 11 reconciliation note annotated with "Superseded by Batch 19F semantic split" pointer.

After tightening, no active future doc declares `audit_log.failure` payload with `stuck_folders`; the 3 historical Batch 11 reconciliation notes are preserved as historical record + explicit superseded annotations pointing to Batch 19F. **4 additional edits across 4 files**; no new files added by tightening.

---

## 6. Validation

### 6.1 BIR-BLOCKER-001 — legacy `AUDIT_LOG_FAILURE` no longer in active future guidance

```
grep -rn "AUDIT_LOG_FAILURE" layers/ \
  | grep -v "current_quality_review.md" \
  | grep -v "Manifest" \
  | grep -v "// legacy" \
  | grep -v "current-code wording" \
  | grep -v "AUDIT_LOG_FAILURE_THRESHOLD"
```

Returns ONLY:
- Cross-Cutting Architecture §6.1 row (Semantic A canonical declaration with legacy-macro reference).
- Cross-Cutting Blueprint §7.4 descriptor (Semantic A canonical declaration).
- Cross-Cutting Blueprint §7.4.1 EventNames constant assignment (the canonical lowercase value).
- Cross-Cutting Blueprint Resolution Notes (historical Batch 1 reference).
- Database blueprint anti-pattern forbid (line 782 — still correctly forbidden).
- Logging architecture historical reconciliation notes (lines 4089-4125 — Batch 11 history).
- Services architecture / blueprint retirement annotations (e.g., "was historically `AUDIT_LOG_FAILURE` overload — Batch 19F semantic split").

**No active future guidance** uses `AUDIT_LOG_FAILURE` as the canonical name. ✅ BIR-BLOCKER-001 closed.

### 6.2 BIR-BLOCKER-002 — Single-Owner Rule restored

```
grep -rn "audit_log.failure" layers/ | grep -i "publish"
```

Returns:
- Database future architecture / blueprint: Database publishes `audit_log.failure` (Semantic A only).
- Cross-Cutting registry: declares Database as single owner.
- Communication: explicitly states Database publishes, not Communication.
- Logging: subscribes only.

```
grep -rn "maintenance.orphan_reconciliation_failed" layers/ | grep -i "publish"
```

Returns:
- Services future architecture / blueprint: Services/MaintenanceService publishes (Semantic B only).
- Cross-Cutting registry: declares Services as single owner.
- Logging: subscribes via `OrphanReconciliationSubscriber` (separate from `AuditFailureSubscriber`).

**Single-Owner Rule satisfied**: each event has exactly one publisher. ✅ BIR-BLOCKER-002 closed.

### 6.3 EventNames + canonical event coverage

```
grep -rn "EventNames\.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED\|EventNames\.AUDIT_LOG_FAILURE" layers/
```

Returns canonical references in:
- Services blueprint (executable code example uses `EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED`).
- Logging blueprint §17.2-bis (subscriber uses `EventNames.MAINTENANCE_ORPHAN_RECONCILIATION_FAILED` per §3.3 + §7.4.1).

Both new + existing events are referenced via the symbolic constants per Batch 19D + 19D post-review tightening. ✅ Cross-Cutting §3.3 + §7.4.1 + post-review tightening compliance preserved.

### 6.4 Payload split — heterogeneous payload eliminated

`audit_log.failure` payload (post-Batch-19F): `AuditLogFailureEvent(failure_count, threshold)` — Semantic A fields only.
`maintenance.orphan_reconciliation_failed` payload: `MaintenanceOrphanReconciliationFailedEvent(stuck_folders, purge_run_id, phase)` — Semantic B fields only.

✅ Each payload is homogeneous per its semantic.

### 6.5 Communication caveat honored — verified Semantic A before reconciling

Per user direction ("لازم نراجع المعنى بدقة"), the 3 Communication sites were carefully classified before edit:

- §11.13 line 1390 (Authorization failure behavior): the "if persistent" refers to the audit-WRITE persistently failing (since the previous line writes the audit row via Database's AuditWriter). Classified as **Semantic A**. Reconciled to canonical lowercase + clarifying note that Database (not Communication) publishes.
- §19.14 line 2384 (Audit of auth failures): same context (audit row write context). Classified as **Semantic A**. Same reconciliation.
- §22.12 line 3313 (blueprint Audit of auth failures): same context. Classified as **Semantic A**. Same reconciliation.

In ALL 3 cases, the surrounding sentence shows the audit ROW is being written via Database's AuditWriter; the "if persistent" qualifier targets the WRITE failure persistence (Database's BUG-06 latch). Verified before reconciling. ✅

### 6.6 No code / current / Manifest / roadmap modified

- `Code/**` — untouched.
- `Code/tests/**` — untouched.
- `layers/**/current/**` — untouched.
- Manifest — untouched.
- Roadmap files — untouched.
- Final Readiness Gate — untouched.
- Previous closure reports (Batches 16-19E) — untouched.
- External auditor comparison — untouched.
- LG-0001 finding tracker — untouched.

✅ Confirmed.

---

## 7. Final Readiness Gate Impact

Both BIR findings are now **closed**:

| Finding | Pre-Batch-19F | Post-Batch-19F |
|---------|---------------|-----------------|
| BIR-BLOCKER-001: legacy `AUDIT_LOG_FAILURE` in active future guidance | ❌ 16 sites in active guidance + 1 executable code example uses legacy uppercase as if canonical | ✅ All active guidance uses canonical lowercase via `EventNames.X`; legacy uppercase appears only in Manifest citations + current-code descriptions + retirement annotations |
| BIR-BLOCKER-002: `audit_log.failure` semantic ambiguity + Single-Owner Rule violation | ❌ Same event for 2 semantics + 2 publishers + heterogeneous payload | ✅ 2 distinct events; each with single publisher; each with homogeneous payload; Logging has 2 separate subscribers |

After Batch 19F, the BLOCKER set:

| Finding | Status |
|---------|--------|
| FC-0001 (Database audit event reconciliation) | ✅ Closed Batch 19A |
| FC-0002 (File Safety contract — path/name only; AtomicFileOps Excluded) | ✅ Closed Batch 19B |
| FC-0003 (Upload staging correctness — active-upload deletion race) | ✅ Closed Batch 19E |
| FC-0004 (Endpoint access matrix) | ✅ Closed Batch 19C |
| FC-0005 (Raw event-name strings cleanup) | ✅ Closed Batch 19D |
| FC-0006 (Stale future-architecture wording) | ✅ Closed Batch 17 |
| **BIR-BLOCKER-001** (legacy `AUDIT_LOG_FAILURE` in active future guidance) | ✅ Closed Batch 19F (this file) |
| **BIR-BLOCKER-002** (`audit_log.failure` semantic ambiguity + Single-Owner Rule) | ✅ Closed Batch 19F (this file) |

**Non-blocking carry-forwards**:
- LG-0001 (Logging event-name constants discipline) — opened post-Batch-19D; non-blocker; scheduled with Logging implementation work.
- F-011 KNOWN LIMITATION (heartbeat = mitigation) — preserved per Manifest §4.9; blast radius reduced to "orphan-detection delay" by §13.19 3-layer defense.

---

## 8. Next Step

> **Re-run Final Readiness Gate** — expected verdict: **PASS CLEAN**.

All blockers (FC-0001..FC-0005 + BIR-BLOCKER-001..002) reconciled. After PASS CLEAN:
1. **Master Implementation Roadmap** (the post-gate authoring task).
2. **AI rewrite handoff** (post-roadmap implementation).

> **Stop. Do not re-run Final Readiness Gate or start Master Implementation Roadmap from this batch.**

---

## 9. References

| File | Purpose |
|------|---------|
| `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §6.1 | Authoritative event registry — 2-row split (audit_log.failure Semantic A + maintenance.orphan_reconciliation_failed Semantic B) |
| `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §7.4 + §7.4.1 | Authoritative EventDescriptor + EventNames constants for both events |
| `layers/04_communication/future/00 + 01` §11.13 + §19.14 + §22.12 | Communication audit-row write context — Semantic A canonical + Database-publishes clarification |
| `layers/05_services_and_jobs/future/00 + 01` §3 + §6 + §14 | Services Phase C orphan reconciliation — Semantic B canonical + executable code example uses correct EventNames + payload + API signature |
| `layers/08_logging_and_diagnostics/future/00 + 01` §7.6 + §17.2 + §17.2-bis | Logging dual-subscriber model — AuditFailureSubscriber (Semantic A) + OrphanReconciliationSubscriber (Semantic B) |
| `layers/00_FUTURE_OWNERSHIP_MANIFEST.md` §4.1 | Source of audit-ownership split governance — preserved unchanged |
| `audit/batch_19A_closure.md` | Precedent for Database internal audit-event reconciliation |
| `audit/external_auditor_comparison.md` | Preserved historical evidence (FC-0001..FC-0006) |
| `audit/final_readiness_gate.md` | Will be re-run after Batch 19F with target verdict PASS CLEAN |

---

> **End of Batch 19F closure report.**
> **BIR-BLOCKER-001 + BIR-BLOCKER-002 closed. `audit_log.failure` (Semantic A — Database BUG-06 audit-write threshold) and `maintenance.orphan_reconciliation_failed` (Semantic B — Services Phase C orphan reconciliation) are now distinct events with distinct publishers, distinct payloads, and distinct Logging subscribers. Single-Owner Rule restored. Communication's auth-failure context verified Semantic A and reconciled with Database-publishes clarification. Manifest §4.1 governance preserved unchanged.**

# 04 — Carry-Forward Tripwires

> 10 tripwires من `audit/final_readiness_gate.md §6.5`. كل tripwire = MUST be carried into the roadmap explicitly.

---

## TW-01: DR Drill Stale "Open" References

| Field | Value |
|-------|-------|
| Source | `audit/final_readiness_gate.md §6.5` row 1 + §4.1 |
| Stale references | ~17 references في 6 ملفات (Cross-Cutting + Logging + Lifecycle blueprints) |
| Canonical Truth | `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §4.14` = Services & Jobs / MaintenanceService (Batch 16 closed) |
| Phase الـ relevant | Phase 6 (Services & Jobs) |
| Mitigation | عند قراءة blueprints، تَجاهَل أَيّ "§4.14 open" + اتَّبِع Manifest §4.14. تَفصيل في `phases/phase_06_services_jobs.md` step Maintenance Service. |
| Acceptance | DR drill executor implemented في `services/application/maintenance_service.py` (per Manifest §4.14 multi-layer split). |

**Source**: `audit/final_readiness_gate.md §6.5` line 290 + `audit/batch_16_closure.md`.

---

## TW-02: Reliability Stale "Open / Not Designed" References

| Field | Value |
|-------|-------|
| Source | `audit/final_readiness_gate.md §6.5` row 2 + §4.2 |
| Stale references | 3 references في `05_services_and_jobs/future/00_*.md` (lines 2541, 3628, 4650) |
| Canonical Truth | `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §4.2` + `layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §11` + `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §17.3` |
| Phase الـ relevant | Phase 1 (Cross-Cutting) + Phase 6 (Services consumers) |
| Mitigation | اعتَمِد Cross-Cutting Architecture §11 + §14.3 + Implementation Blueprint §17.3 كـ canonical. Adapter wrapping current `utils/circuit_breaker.py` is **NOT** target — write fresh in `shared_primitives/reliability/`. |
| Acceptance | RetryPolicy registry + RetryExecutor + CircuitBreakerRegistry implemented في `shared_primitives/reliability/` per Cross-Cutting §11. |

**Source**: `audit/final_readiness_gate.md §6.5` line 291 + `00_FUTURE_OWNERSHIP_MANIFEST.md §4.2`.

---

## TW-03: F-011 Heartbeat-as-Mitigation (NOT Invariant)

| Field | Value |
|-------|-------|
| Source | `audit/final_readiness_gate.md §6.5` row 4 + `00_FUTURE_OWNERSHIP_MANIFEST.md §4.9` |
| Tripwire | heartbeat = MITIGATION، **NOT invariant** |
| Canonical Truth | Manifest §4.9 + Services Blueprint §13.19 (3-layer defense) |
| Phase الـ relevant | Phase 6 — UploadStagingService |
| Mitigation | state-file gate (CORRECTNESS) + hard-timeout floor (CORRECTNESS) + heartbeat (MITIGATION). أَيّ bypass MUST inherit heartbeat. |
| Acceptance | Tripwire test: heartbeat-only protection بدون state-file gate = test fails. |

**Source**: `audit/final_readiness_gate.md §6.5` line 292 + `05_services_and_jobs/future/01_*.md §13.19`.

---

## TW-04: Outbox Pattern Deferred

| Field | Value |
|-------|-------|
| Source | `audit/final_readiness_gate.md §6.5` row 5 + `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §7.10` |
| Tripwire | post-commit cross-process events لا تُعاد لو فَشَلَت — مُؤَجَّلَة لـ v2 |
| Canonical Truth | Cross-Cutting Architecture §7.10 + Open Question §21.1 |
| Phase الـ relevant | Phase 1 (post-commit hook contract) + Phase 7 (Communication SSE retry policy) |
| Mitigation | post-commit failure = log + counter increment، NOT silent retry. لو event delivery يَصير audit-critical → revisit (per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §21.1`). |
| Acceptance | `EVENTING_PUBLISH_AFTER_COMMIT_FAILED` ERROR log + metric counter implemented. لا outbox table في first impl. |

**Source**: `audit/final_readiness_gate.md §6.5` line 293 + `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §7.5 + §7.10`.

---

## TW-05: DIAG-HTTPS Automated CI Removal-Gate

| Field | Value |
|-------|-------|
| Source | `audit/final_readiness_gate.md §6.5` row 6 + `00_FUTURE_OWNERSHIP_MANIFEST.md §4.15` |
| Tripwire | DIAG-HTTPS tracer cleanup يَحتاج automated CI gate |
| Canonical Truth | Manifest §4.15 + `08_logging_and_diagnostics/future/00_*.md §24.10` + `01_*.md §28.11` |
| Phase الـ relevant | Phase 3 (Logging) |
| CI Rules | 3 rules: WARNING (class exists + cleanup condition met) + ERROR (retirement marker `DIAG-HTTPS-RETIRED-<date>` + class still active) + quarterly review (cron-scheduled `diag_https.review.due` event) |
| Mitigation | Phase 3 يُنشِئ `diag_https_removal_gate` CI check (per `08_logging_and_diagnostics/future/01_*.md §28.11`). |
| Acceptance | CI gate active + retirement marker pattern reserved. |

**Source**: `audit/final_readiness_gate.md §6.5` line 294 + `audit/batch_14_closure.md`.

---

## TW-06: F-039 1970 False-Positive (Import Pipeline)

| Field | Value |
|-------|-------|
| Source | `audit/final_readiness_gate.md §6.5` row 7 |
| Tripwire | 1970 dates = false-positive (UX policy decision pending) |
| Canonical Truth | `audit cross-reference §F-027` (UX policy decision pending) |
| Phase الـ relevant | Phase 5 (BL date parsing) + Phase 6 (Services import_validator) |
| Mitigation | UX policy decision via `decisions/user_overrides/` أَو `decisions/new_findings/` قبل Phase 5 step 5 (Date parsing). |
| Acceptance | UX policy موَثَّقَة + import validator يَتْبَعها. |

**Source**: `audit/final_readiness_gate.md §6.5` line 296.

---

## TW-07: `cross_reference_audit.md` Filesystem Path Mismatch

| Field | Value |
|-------|-------|
| Source | `audit/final_readiness_gate.md §6.5` row 8 + §3.1 |
| Tripwire | `layers/00_cross_reference_audit.md` referenced في Manifest §15 + Batch 16 — **غير موجود في layers/** path |
| الواقع | الملف موجود في workspace root (`/00_cross_reference_audit.md`)، لكن Manifest §15 references `layers/` path |
| Decision Needed | (a) move file إلى `layers/00_cross_reference_audit.md`، أَو (b) update Manifest §15 cross-references |
| Phase الـ relevant | Phase 0 (Workspace) — قَرار قَبل البَدء |
| Mitigation | Phase 0 يَرفع finding في `decisions/new_findings/` للمستخدم. |

**Source**: `audit/final_readiness_gate.md §6.5` line 297 + §3.1 line 109-116.

---

## TW-08: Manifest §7.1 + §7.3 Open Implementation Choices

| Field | Value |
|-------|-------|
| Source | `audit/final_readiness_gate.md §6.5` row 9 + `00_FUTURE_OWNERSHIP_MANIFEST.md §7.1 + §7.3` |
| Tripwire | technology choices مَفتوحَة في Manifest §7.1 + §7.3 |
| Canonical Truth | `decisions/baseline/A1-J25` (25 baseline decisions) + `decisions/manifest_closures/01-04` (4 Manifest closures) |
| Phase الـ relevant | كل phase |
| Mitigation | كل technology decision في `decisions/baseline/` أَو `decisions/manifest_closures/` أَو `decisions/user_overrides/` (لا «قَرَّرت بنفسي» بدون توثيق). |
| Acceptance | كل phase report يَذكُر baseline references صَراحَةً. |

**Source**: `audit/final_readiness_gate.md §6.5` line 298 + `00_FUTURE_OWNERSHIP_MANIFEST.md §7.1 + §7.3 + §7.4`.

---

## TW-09: Manifest §7.4 Anti-Patterns لا تَنتَقِل

| Field | Value |
|-------|-------|
| Source | `audit/final_readiness_gate.md §6.5` row 10 + `00_FUTURE_OWNERSHIP_MANIFEST.md §7.4` + §6 |
| Tripwire | 19+ anti-patterns مُحَدَّدَة لا تَنتَقِل (Manifest §6 table) + 5 workarounds مَمنوعَة (§7.4) |
| Canonical Truth | Manifest §6 + Manifest §7.4 |
| Phase الـ relevant | كل phase |
| Mitigation | static checks per blueprint forbidden patterns + `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §23`. |
| Acceptance | كل phase static checks active. CI rejects anti-pattern reintroduction. |

**Anti-patterns examples** (Manifest §6):
- monolithic main.py 3,015 lines.
- fat repository (cases_db: 2,404 lines).
- UI imports repositories.
- direct SQL outside repositories.
- sys.modules monkey-patching.
- shared ownership بدون owner.
- module-level globals authoritative.
- hidden comment-only contracts.
- direct UI calls from services.
- Service creates QDialog.
- F-008 marker overload.
- DIAG-HTTPS mirror as permanent.

**Source**: `audit/final_readiness_gate.md §6.5` line 299 + `00_FUTURE_OWNERSHIP_MANIFEST.md §6` (full table) + §7.4.

---

## TW-10: LG-0001 Logging Event-Name Constants

| Field | Value |
|-------|-------|
| Source | `audit/final_readiness_gate.md §5.1` carry-forward + `audit/lg_0001_logging_event_name_constants.md` |
| Tripwire | Logging event-name constants discipline for log-record-only events |
| Canonical Truth | `audit/lg_0001_logging_event_name_constants.md` |
| Phase الـ relevant | Phase 3 (Logging) |
| Mitigation | event-name constants حَتَّى للـ log-record-only events. لا raw strings في Logging records. |
| Acceptance | static check يَكشِف raw event-name strings في Logging code. |

**Source**: `audit/final_readiness_gate.md §5.1` line 213 + `audit/lg_0001_logging_event_name_constants.md`.

---

## ملخص: Tripwires per Phase

| Phase | Tripwires المُتَتَبَّعَة |
|-------|----------------------------|
| 0 | TW-07 (cross_reference_audit.md path) + TW-08 (technology baseline coverage) |
| 1 | TW-02 (Reliability), TW-04 (Outbox), TW-08, TW-09 |
| 2 | TW-08, TW-09 |
| 3 | TW-05 (DIAG-HTTPS CI gate), TW-09, TW-10 (event constants) |
| 4 | TW-08, TW-09 |
| 5 | TW-06 (F-039 1970), TW-09 |
| 6 | TW-01 (DR drill = MaintenanceService), TW-02 (Reliability consumers), TW-03 (heartbeat mitigation), TW-06, TW-09 |
| 7 | TW-04 (post-commit cross-process), TW-09 |
| 8 | TW-09 |
| 9 | TW-09 |
| 10 | كل tripwires verified before cutover (per `06_acceptance_gates.md §3.3`) |

---

> **التاريخ**: 2026-05-07.
> **الحالة**: 10 tripwires موَزَّعَة + per-phase mapping + acceptance criterion لكل واحد.

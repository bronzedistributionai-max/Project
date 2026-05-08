# Triangulation Matrix — Phase 5

> **Method**: لكل cross-layer concern مَهم، أَفحص الـ ownership + contract + invariants في الـ 2-3 طبقات المعنية.
> **معيار النجاح**: تَطابق Owner + Contract shape + Invariants + Manifest reference.

---

## Triangulation Verdicts

### T1 — history audit + AUDIT_LOG_FAILURE (Database + Logging + Communication + Services)

**Manifest entry**: §4.1 (Governance — Batch 1 + Batch 11, 2026-05-06).

**Owner Decision**: 3-way split:
- **Database** owns audit row storage + transactional inclusion + tombstone-survival.
- **Logging & Diagnostics** owns audit/forensics semantics + observability/failure alert contract.
- **Business Logic / Services / Communication** request audit writes via contract.

**Cross-Cutting reference**: Architecture §6.1 declares canonical event `audit_log.failure`.

**Verdict**: ✅ **PASS**.

| Layer | Future doc compliance | Evidence |
|-------|-----------------------|----------|
| Database | ✓ Storage + transactional inclusion + case_id_snapshot survival | Database future §1.5 + §1.6 |
| Logging | ✓ Threshold-alert subscriber + redaction policy + canonical event name | Logging future §7.6 + Blueprint §17 (16 sites canonical migration RCG-004) |
| Communication | ✓ Cross-process transport via change_log | Communication §1.4 persist-first |
| Services | ✓ ImportApplicationService + CaseApplicationService request write_audit via AuditContext | Services future §6.5 + Blueprint §5.4 |

**Invariants preserved**:
- ✓ audit row in same tx as business operation.
- ✓ Audit survives hard delete (case_id_snapshot denormalised).
- ✓ AUDIT_LOG_FAILURE event published when N consecutive failures observed.
- ✓ Cleanup skip streak surfaces DB_HEALTH_DEGRADED.
- ✓ BUG-06 atomic latch + F-15 retry-rollback preserved.

---

### T2 — circuit_breaker (Communication + Services)

**Manifest entry**: §4.2 (Governance — Batch 1, 2026-05-05).

**Owner Decision**: Cross-Cutting Reliability primitive (Horizontal — NOT separate Reliability layer folder).

**Cross-Cutting reference**: §11 + §14.3 + Blueprint §17.3.

**Named breaker registry**:
- `cycle.notification` (Services)
- `comm.rpc_default` (Communication)
- `comm.changes_poll` (Communication)
- `comm.upload_staging` (Communication consumer of Services UploadStaging)
- `secret_store.fetch` (Configuration consumer)

**Verdict**: ✅ **PASS**.

| Layer | Compliance | Evidence |
|-------|------------|----------|
| Services | ✓ Consumes via `CircuitBreakerRegistry.get('cycle.notification')` | Services future §6.6 |
| Communication | ✓ Consumes via `registry.get('comm.rpc_default')` etc. | Communication future + Cross-Cutting §11.7 |
| Cross-Cutting | ✓ Owns 3-state machine + dual-clock + atomic snapshot + callbacks-outside-lock | Cross-Cutting Architecture §11 |

**Invariants preserved**:
- ✓ CB-01: count >= max ⇔ opened_at is not None.
- ✓ Dual-clock (monotonic + wall) for VM suspend resilience.
- ✓ NTP backward step clamp.
- ✓ H-3 atomic snapshot_and_try_reset.
- ✓ Callbacks fire OUTSIDE lock.
- ✓ Batch 10 AuthenticationError bypass (preserved).
- ✓ NO module-level breaker globals.

---

### T3 — scheduler heartbeat / change_log heartbeat (Communication + Services)

**Manifest entry**: §4.3 (Governance — Batch 8, 2026-05-06).

**Owner Decision**: Event-driven boundary:
- **Services & Jobs** owns توقيت الـ job (scheduling cadence) + publishes `heartbeat.triggered` event.
- **Communication** owns change_log protocol + change_log row write via subscribed adapter.
- **Logging** may consume heartbeat as observability signal.

**Cross-Cutting reference**: §6.6 operational/observability registry.

**Verdict**: ✅ **PASS**.

| Layer | Compliance | Evidence |
|-------|------------|----------|
| Services | ✓ Publishes `heartbeat.triggered` event (no rpc_app import) | Services Architecture §6.6 + Blueprint §10.x |
| Communication | ✓ audit_writer adapter subscribes + writes change_log row | Communication Blueprint line 2237 |
| FORBID-04 closure | ✓ NO `from server import rpc_app` in Services | Manifest §6 anti-pattern |

**Invariants preserved**:
- ✓ R5-4 heartbeat 5-min interval.
- ✓ Clients don't stay in timeout limbo during idle server.

---

### T4 — engine config injection (Configuration + Database)

**Manifest entry**: §4.5 + Database future §10 (Configuration injects via DatabaseConfig parameter).

**Owner Decision**:
- Configuration owns `DatabaseConfig` (frozen dataclass) declaration.
- Database accepts DatabaseConfig at initialize.
- Engine no longer imports app_config or settings_db.

**Verdict**: ✅ **PASS**.

| Layer | Compliance | Evidence |
|-------|------------|----------|
| Configuration | ✓ Provides DatabaseConfig at boot | Configuration future §2 alignment note |
| Database | ✓ Engine consumes injected config (no `from utils import app_config` in database.py) | Database future §10 |
| FORBID-05 closure | ✓ Engine → Repository call eliminated | F-001 re-entrancy guard root cause removed |
| FORBID-06 closure | ✓ Engine → app_config call eliminated | Configuration injection |

**Invariants preserved**:
- ✓ db_wal_size_limit_bytes, db_wal_autocheckpoint_pages, timeouts injected via DatabaseConfig.
- ✓ No I/O overhead per connection.

---

### T5 — secrets / token / TLS (Configuration + Communication)

**Manifest entry**: §4.4 (Governance — Batch 7, 2026-05-05).

**Owner Decision**: Configuration & Identity owns SecretProvider contract. Communication consumes via injection.

**Verdict**: ✅ **PASS**.

| Layer | Compliance | Evidence |
|-------|------------|----------|
| Configuration | ✓ Owns SecretProvider Protocol + 3-tier preserved | Configuration Architecture §6 + Blueprint §6 |
| Communication | ✓ Token verification via injected SecretProvider | Communication §1.7 + §C.2 |
| TLS | ✓ Communication owns TLS pinning + cert ops; Configuration provides paths | Communication §1.6 + Configuration §2.12 |

**Invariants preserved**:
- ✓ F-004 entropy lock (DO NOT loosen).
- ✓ F-27 per-install entropy.
- ✓ F-027 cache integrity.
- ✓ SS-01 LOCAL_MACHINE scope.
- ✓ Plaintext PROHIBITED for required secrets (security gap closed).
- ✓ Self-describing prefixes preserved.

---

### T6 — role resolution + first-run (Lifecycle + Configuration)

**Manifest entry**: §4.8 (Governance — Batch 9, 2026-05-06).

**Owner Decision**: Split:
- Lifecycle owns OS Registry HKCU\Run write/read (per Architecture §13 + §26).
- Configuration owns startup preference storage + role resolution policy.
- UI owns toggle in settings dialog.

**Verdict**: ✅ **PASS**.

| Layer | Compliance | Evidence |
|-------|------------|----------|
| Lifecycle | ✓ SingleInstanceLockComponent + boot orchestration + Registry mechanics | Lifecycle Crosswalk §29.5 |
| Configuration | ✓ LocalMachineConfig.startup_preference + role resolution | Configuration future §2.6 + §2.7 |
| Late-wizard restart workaround | ✓ RETIRED | Manifest §6 anti-pattern + Lifecycle Architecture §24.7 |

**Invariants preserved**:
- ✓ MAIN-11 always-quote startup path (now in Lifecycle component).
- ✓ Frozen-only execution.
- ✓ HKCU scope (no admin).
- ✓ Path mismatch detection.
- ✓ R3-4 first-run wizard flow.
- ✓ R4-13 3-role schema.

---

### T7 — RPC contract symmetry + event_bus (UI + Communication)

**Manifest entry**: §4.11 + UI Architecture §22.11 (Cross-Cutting Eventing primitive + UI adapter).

**Owner Decision**:
- Eventing primitive defines EventDescriptor + MainThreadDispatcher port.
- UI adapter implements PyQt6 concrete dispatcher.
- Both sides agree on Event registry (33 + namespaces).

**Verdict**: ✅ **PASS**.

| Layer | Compliance | Evidence |
|-------|------------|----------|
| Eventing primitive | ✓ Does NOT import PyQt6 | Cross-Cutting §A.5 |
| UI adapter | ✓ Implements MainThreadDispatcher Protocol | UI §22.11 |
| Communication | ✓ Subscribes to cross_process events; re-publishes to local event_bus | Communication §1.3 |
| F-01 marshaller pattern preserved | ✓ Via UI adapter | UI Architecture |

**Invariants preserved**:
- ✓ F-01 main-thread marshalling.
- ✓ F-11 identity-based cleanup (`is`, NOT `id()`).
- ✓ F-003 set_root invariant.
- ✓ F-004 strong refs for handlers.
- ✓ EVT-02 lifetime warnings.
- ✓ WeakRef cleanup pattern.
- ✓ Destroyed-widget guard.

---

### T8 — import pipeline (Database + Services + Configuration + UI + BL)

**Manifest entry**: §4.17 (Governance — Batch 6 + Batch 8 + Batch 12).

**Owner Decision**: 5-way split:
- Services / ImportApplicationService — orchestration + audit_ctx canonical.
- Business Logic — 13 date format groups + DatePolicy + Excel base 1899-12-30 + DeadLetterDisposition.
- Database — transaction + JSONB dynamic fields.
- Configuration — date.input_prefixes SettingDefinition + import-related settings.
- UI — wizard / display.

**Verdict**: ✅ **PASS**.

| Layer | Compliance | Evidence |
|-------|------------|----------|
| Services | ✓ ImportApplicationService + canonical audit_ctx | Services Architecture §6.5 + Blueprint §5.4 |
| BL | ✓ DatePolicy + DeadLetterDisposition + RCG-005 | BL Blueprint §RCG-005 |
| Database | ✓ Transaction + JSONB dynamic fields | Database Architecture |
| Configuration | ✓ date.input_prefixes SettingDefinition | Configuration §RCG-005 |
| UI | ✓ Wizard / display only | UI Architecture |
| FORBID-07 closure | ✓ NO direct SQL in import_writer | Services governance |

**Invariants preserved**:
- ✓ CR-01 single BEGIN IMMEDIATE.
- ✓ F-38 backup mandatory (primary + %TEMP% fallback).
- ✓ F-017 atomic mapping snapshot + generation guard.
- ✓ F-018 AND deleted_at IS NULL on UPDATE.
- ✓ F-021 _row_num pre-stamp.
- ✓ F-013 freeze dict iteration order.
- ✓ H-6 + IW-01 deferred column_meta.
- ✓ KNOWN: caller publishes IMPORT_COMPLETED RESOLVED via publish_after_commit.

---

### T9 — All verticals + Cross-Cutting (typed events, file safety, reliability, dispatchers)

**Cross-Cutting reference**: §3.2 horizontal foundations.

**Owner Decision**: Cross-Cutting primitives are Horizontal Shared Foundation. All verticals consume via injection. NO duplicate implementations.

**Verdict**: ✅ **PASS** (with Manifest §4.6 + §4.18 remaining as Implicit Claims pending batch confirmation).

| Vertical | Eventing | Reliability | FileSafety | Dispatchers | Verdict |
|----------|----------|-------------|------------|-------------|---------|
| 06 Configuration | ✓ Publishes settings.*, token.*, cache.* | ✓ Consumes for secret_store.fetch breaker | ✓ Consumes path_safety | ✓ MainThreadDispatcher (via UI adapter) | PASS |
| 08 Logging | ✓ Subscribes only | ✓ Subscribes for retry.*, timeout.*, breaker.* observability | N/A | ✓ MainThreadDispatcher consumer | PASS |
| 02 Database | ✓ Publishes db.health_degraded, audit.* | ✓ Consumes FTS_REBUILD_RETRY | N/A (storage layer) | ✓ | PASS |
| 03 BL | ✓ Subscribes (NO publish per §6.5) | N/A | N/A | N/A | PASS |
| 05 Services | ✓ Primary publisher (cases.*, import.*, etc.) | ✓ SMB_FILE_OPERATION_RETRY + named breakers | ✓ Consumes path_safety | ✓ | PASS |
| 04 Communication | ✓ Publishes communication.connection.*, transport state | ✓ Consumes RPC retry + change_log poll retry | N/A | ✓ | PASS |
| 01 UI | ✓ Subscribes + ui.* events | N/A | N/A | ✓ Implements MainThreadDispatcher concrete | PASS |
| 07 Lifecycle | ✓ Publishes lifecycle.* | N/A | N/A | ✓ | PASS |

**Cross-Cutting self-containment**:
- ✓ Eventing primitive does NOT import PyQt6 (UI adapter does).
- ✓ Reliability primitive is pure threading + time + logging.
- ✓ All Cross-Cutting modules pure stdlib + own primitives.
- ✓ No vertical layer is imported into Cross-Cutting.

---

### T10 — scrub/redaction + LOG_PATH (Logging + all)

**Logging references**: §3 + DIAG-INV-03 + Manifest §5 PII redaction invariant.

**Owner Decision**: Logging owns redact_text + scrub primitives + LOG_PATH exposure contract.

**Verdict**: ✅ **PASS**.

| Layer | Compliance | Evidence |
|-------|------------|----------|
| Logging | ✓ Owns redact_text public function + 6-layer scrub | Logging future §3 |
| UI | ✓ Consumes redact_text via Logging contract (NO direct path imports) | UI Architecture |
| Communication | ✓ rpc_app uses Logging contracts for diagnostic payload + redaction | Communication + Logging §3 |
| FORBID-10 closure | ✓ NO `from utils.logger import LOG_PATH` in UI/server | Logging contract exposes path |

**Invariants preserved**:
- ✓ 6-layer PII scrub (request body + extras + breadcrumbs + exception value + threads.frame.vars + logentry.message).
- ✓ Defensive scrubber wrapper (Batch 05 / Snake.md 7.15).
- ✓ Per-install salt 256-bit (F-008).
- ✓ Skip set_user على salt failure.
- ✓ KeyboardInterrupt re-raised (SENT-INV-08).

---

## Summary

| Triangulation | Verdict | Manifest Governance | Notes |
|---------------|---------|---------------------|-------|
| T1 | ✅ PASS | §4.1 | 3-way split fully implemented |
| T2 | ✅ PASS | §4.2 | Reliability primitive consumed via injection |
| T3 | ✅ PASS | §4.3 | Event-driven boundary |
| T4 | ✅ PASS | §4.5 + DB §10 | Engine config injection |
| T5 | ✅ PASS | §4.4 | SecretProvider Protocol |
| T6 | ✅ PASS | §4.8 | 3-way split + late-wizard retired |
| T7 | ✅ PASS | §4.11 + UI §22.11 | UI adapter MainThreadDispatcher |
| T8 | ✅ PASS | §4.17 | 5-way split |
| T9 | ✅ PASS (partial) | §3.2 | §4.6 + §4.18 remain as Implicit Claims |
| T10 | ✅ PASS | §5 PII | Logging owns scrub + LOG_PATH contract |

**Total**: 10/10 PASS. **9 fully passed، 1 (T9) PASS with Implicit Claims pending batch confirmation.**

---

## Open Items (Triangulation residue)

1. **Manifest §4.6 path_safety** — Implicit Claim. Future docs assume "Shared Foundation / File Safety (Horizontal)" but no explicit batch confirmation.
2. **Manifest §4.18 file_manager** — Implicit Claim. Future docs assume "Services & Jobs / File Service" but no explicit batch confirmation.
3. **Manifest §4.14 dr_drill** — OPEN. 3 candidates require user decision.
4. **F-011 heartbeat-as-mitigation** — KNOWN LIMITATION carried forward; no replacement mechanism proposed.
5. **Outbox pattern (Open Question §21)** — deferred; cross-process post-commit failure → silent drop with logging only.

---

> **Phase 5 — triangulation_matrix deliverable مَكتوب.**

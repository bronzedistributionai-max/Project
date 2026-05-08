# Batch 19C — FC-0004 Endpoint Access Matrix Reconciliation

> **Date**: 2026-05-06
> **Driver**: External-auditor finding **FC-0004** — Communication says `/health` Public + `/metrics` auth-optional; Logging says both auth-required. Implementer would either leak version/init-error/metrics or break watchdog access depending on which doc they follow.
> **Verification source**: `audit/external_auditor_comparison.md` (FC-0004 accepted as a real BLOCKER finding I missed in the Final Readiness Gate).
> **Resolution model selected**: **Public/private split for `/health/*`** + **canonical Endpoint Access Matrix in Communication architecture §23.12** as single source of truth. PUBLIC-MINIMAL probes carry NO sensitive fields (closed-shape body); BEARER tier on rich `/health` (combined detailed) + `/metrics` preserves F-010 / HEALTH-INV-03 / METR-INV-05. The earlier "auth-optional" tier is RETIRED.

---

## 1. Why FC-0004 was a real BLOCKER

### 1.1 The contradiction

| Source | `/health` (combined) | `/health/live` | `/health/ready` | `/api/v1/metrics` |
|--------|----------------------|----------------|-----------------|---------------------|
| Communication architecture §13.5 line 1606 (pre-Batch 19C) | Public (rate-limited) | not listed | not listed | not listed |
| Communication architecture §23.6 line 2767 (pre-Batch 19C) | — | — | — | **Auth: optional (configurable)** |
| Communication architecture §23.11.3 line 2834 (pre-Batch 19C) | — | — | — | **auth-gated** (internally contradicts §23.6) |
| Communication blueprint §8.1 line 1157-1159 (pre-Batch 19C) | **Public (rate-limited)** | **Public** | **Public** | not in this table |
| Communication blueprint §24.6 line 3666 (pre-Batch 19C) | — | — | — | **auth-optional** |
| Logging architecture HEALTH-INV-03 line 273 | **Bearer required (F-010)** | — | — | — |
| Logging architecture METR-INV-05 line 269 | — | — | — | **Bearer required** |
| Logging blueprint §13.7 line 2126 | **Bearer required (F-010)** | — | — | — |
| Logging blueprint §25.3 line 3823 | All five Logging-owned endpoints **Bearer** | — | — | **Bearer** |

Two independent contradictions:

1. **Internal Communication contradiction**: §23.6 said `/api/v1/metrics` "Auth: optional (configurable)"; §23.11.3 said the same endpoint is "auth-gated per §23.6 + Logging future §25.3". The single document contradicted itself.
2. **Communication ↔ Logging contradiction**: Communication blueprint §8.1 declared `/health` (combined) "Public"; Logging architecture's HEALTH-INV-03 (F-010 invariant from current code) declared bearer required.

### 1.2 The implementer harm (why this is a BLOCKER, not a doc nit)

If an AI rewrite or human implementer follows Communication blueprint §8.1 literally, they would:
- Expose `/health` rich body (version + init_error + dep status) without authentication — **leaks F-010-protected info to any unauthenticated network reachability**.
- Expose `/api/v1/metrics` without authentication — **leaks METR-INV-05-protected scrape data to any unauthenticated scanner**.

If an implementer follows Logging architecture's HEALTH-INV-03 literally, they would:
- Make all `/health*` endpoints bearer-required — **orchestrator/load-balancer probes (Kubernetes liveness, systemd, supervisord) cannot present credentials → watchdog ineffective → system can't be supervised**.

Either path breaks the system. The contradiction must be resolved by document edit, not by implementation guess.

---

## 2. Resolution model — selected

**Industry-standard public/private health split + canonical Endpoint Access Matrix.**

### 2.1 The split

- **`/health/live`** → **PUBLIC-MINIMAL** body. Closed-shape `{"status": "alive"}` (or 503 minimal). NO version, NO init_error reason, NO dep details. Orchestrator probes; **F-010 is not violated because the body intentionally carries nothing sensitive**.
- **`/health/ready`** → **PUBLIC-MINIMAL** body. Closed-shape `{"status": "ready"|"not_ready"}`. NO init_error reason in body.
- **`/health` (combined detailed)** → **BEARER required** (HEALTH-INV-03 / F-010 preserved). Rich body: version + uptime + per-dep status + init_error reason if set. Operator + UI use; orchestrator probes do NOT use this endpoint.
- **`/api/v1/metrics`** → **BEARER required** (METR-INV-05 preserved). The earlier "auth-optional" tier is RETIRED.
- **`/api/v1/diagnostics`** → **BEARER-ADMIN** (already correct).
- **`/api/v1/capabilities`** → **PUBLIC-FEATURE** (no sensitive info; feature-flag negotiation only).

### 2.2 Why this resolution is correct

- **Honors HEALTH-INV-03 / F-010**: the rich `/health` body (the surface F-010 was authored to protect) remains BEARER. The public probes carry NO sensitive fields, so there is nothing to leak.
- **Honors METR-INV-05**: bearer required on `/metrics` unconditionally; Configuration cannot relax the tier.
- **Industry-standard**: Kubernetes, systemd, supervisord, and load balancers all expect public liveness/readiness probes. Watchdogs cannot probe bearer-gated endpoints.
- **Closed-shape body is the safeguard**: the public probes are explicitly schema-constrained to a closed key allow-list — CI static-check enforces this. An implementer who tries to add `version` to `/health/live` fails the build.
- **Single source of truth**: the canonical Endpoint Access Matrix at Communication architecture §23.12 has 8 sub-sections covering tiers, body redaction, per-endpoint table, rationale, cross-references, forbidden patterns, and acceptance criteria. All earlier per-section declarations reconcile to this matrix.

### 2.3 Alternatives considered (and rejected)

- **Make all `/health*` endpoints BEARER** — rejected: orchestrator probes need to be unauthenticated; watchdog ineffective.
- **Make all `/health*` endpoints PUBLIC** — rejected: violates F-010 / HEALTH-INV-03; leaks version + init_error reason to unauthenticated scanners.
- **Keep "auth-optional (configurable)" tier** — rejected: a tier whose value is "depends" creates the same ambiguity FC-0004 flagged. Configuration may control whether the endpoint is *exposed*, but the tier itself is invariant.
- **Move `/health/live` + `/health/ready` to a separate process / port (Kubernetes-style sidecar pattern)** — rejected: too heavy; current code's single-process model doesn't justify it; the closed-shape body achieves the same isolation in a single port.

---

## 3. What Batch 19C Did

### 3.1 New canonical section: Communication architecture §23.12 — Endpoint Access Matrix

Authored as new §23.12 with 8 sub-sections (between §23.11 readiness gate and §24 transition plan):

| § | Title | Purpose |
|---|-------|---------|
| 23.12.1 | Authentication tiers (closed list) | 5 closed tiers: PUBLIC-MINIMAL, PUBLIC-FEATURE, BEARER, BEARER-ADMIN, BEARER-OWNER. **No "auth-optional" / "auth-configurable" tier exists.** |
| 23.12.2 | Response-body redaction tiers | 6 closed body tiers: MINIMAL-STATUS, CAPABILITY-LIST, HEALTH-DETAILED, METRICS-OPENMETRICS, DIAGNOSTIC-REDACTED, BUSINESS. Each declares what the body MAY contain and what it MUST NOT contain. |
| 23.12.3 | Per-endpoint authentication + body matrix (canonical) | Full table: 13 endpoint families × 7 columns (auth tier + body tier + rate-limit bucket + STARTING phase + route owner + body owner). |
| 23.12.4 | Rationale — why the public/private split for `/health/*` | Explains the industry-standard Kubernetes-pattern split. |
| 23.12.5 | Rationale — why `/api/v1/metrics` is BEARER (not "auth-optional") | Explains the METR-INV-05 invariant + retirement of "auth-optional". |
| 23.12.6 | Cross-references to invariants | F-010, HEALTH-INV-01..03, METR-INV-04..05, SRV-04, R6-13, F-044 — explicit table of which invariant is honored where. |
| 23.12.7 | Forbidden in endpoint access matrix | 6 explicit forbids covering body shape, tier reintroduction, mixing public+bearer on the same probe, Configuration overrides, Logging-owned routes, and matrix omission. |
| 23.12.8 | Acceptance for endpoint access matrix | 12 acceptance tests (per-endpoint auth + body redaction) + 3 static checks. |

### 3.2 Communication future architecture — alignment edits

| Section / line (pre-edit) | What was reconciled |
|---------------------------|---------------------|
| §13.5 endpoint table line 1606 | Single `/health` "Public" row → expanded to 6 rows: liveness probe (PUBLIC-MINIMAL), readiness probe (PUBLIC-MINIMAL), combined detailed (BEARER), metrics (BEARER), capabilities (PUBLIC-FEATURE), diagnostics (BEARER-ADMIN). |
| §23.1 Health endpoint contract | Single `GET /health` body shape → 3 endpoints with explicit body shapes per tier; the public probes are explicitly closed-shape MINIMAL-STATUS without version/init_error reason. |
| §23.2 Readiness vs liveness | "Separate endpoints (or single endpoint with detailed payload)" → mandatory split per §23.12 with PUBLIC-MINIMAL bodies; F-010 intent explained. |
| §23.6 Metrics exposure boundary | `/api/v1/metrics` "Auth: optional (configurable)" → "BEARER required (METR-INV-05 / F-010 preserved per §23.12)" + explicit retirement note for the "auth-optional" wording. |
| §23.10 Acceptance for health / diagnostics | Generic GET `/health` tests → explicit per-endpoint tests covering each of 5 health/metrics/diagnostics surfaces with auth tier + body shape. |
| §23.11.3 Allowed during STARTING | 4-row list (`/health` + `/ready` + `/metrics` + `/diagnostics`) → 5-row list with explicit auth tier per row + clarifying note that `init_error` reason appears only on the bearer-gated `/health` rich body, never on the public probes. |
| §23.11.10 Forbidden in readiness gating | "503 readiness-rejection ... leaking init_error reason on non-/health/non-/ready" → updated to "non-/health (bearer-gated combined detailed)" + explicit rule that public minimal probes also MUST NOT include init_error reason. |
| §23.11.11 Acceptance for readiness gate | Test "`/health` + `/ready` accessible during STARTING" + "503 ... only `/health` / `/ready` may include init_error reason" → updated to distinguish PUBLIC-MINIMAL probes from BEARER detailed; clarifies init_error is only on the bearer-gated rich body. |

### 3.3 Communication implementation blueprint — alignment edits

| Section / line (pre-edit) | What was reconciled |
|---------------------------|---------------------|
| §8.1 endpoint table lines 1157-1159 | 3 health rows ("Public" / "Public" / "Public") + missing `/metrics` + missing `/capabilities` → 6 rows with explicit auth tier (PUBLIC-MINIMAL × 2, BEARER × 1, BEARER × 1, PUBLIC-FEATURE × 1, BEARER-ADMIN × 1) + explicit body redaction tier per row + cross-reference to §23.12. |
| §24.6 Metrics endpoint line 3666 | "auth-optional" → "BEARER required (METR-INV-05 / F-010 preserved per §23.12 + Logging blueprint §25.3)" + explicit retirement note + Configuration scope clarified (controls enable/STARTING, not the tier). |

### 3.4 Logging future architecture — cross-reference edits

| Line | Edit |
|------|------|
| 269 (METR-INV-05) | Added cross-reference to Communication architecture §23.12.3 (BEARER tier on `/api/v1/metrics`; Configuration cannot relax). Cited Batch 19C / FC-0004 as the reconciliation source. |
| 273 (HEALTH-INV-03) | Added cross-reference to Communication architecture §23.12.3 (BEARER tier on `/health` rich body). Explained the public/private split: `/health/live` + `/health/ready` are PUBLIC-MINIMAL with closed-shape bodies — F-010's intent is preserved because public probes carry no sensitive fields. |

### 3.5 Logging implementation blueprint — alignment edits

| Section / line (pre-edit) | What was reconciled |
|---------------------------|---------------------|
| §13.7 endpoint exposure (lines 2118-2127) | "Auth-gated: bearer token required (F-010 preserved). `/ready` route similarly maps to readiness subset." → explicit split: `/health` (combined detailed) is the BEARER-tier Logging-owned payload; `/health/live` + `/health/ready` are PUBLIC-MINIMAL Communication-owned closed-shape bodies that do NOT invoke Logging's `HealthAssessor`. |
| §25.3 Auth gate (line 3821-3825) | "All five endpoint payload surfaces require bearer token auth" → enumerates the 5 Logging-owned BEARER surfaces explicitly + clarifies that PUBLIC-MINIMAL probes are NOT Logging-owned (they have no Logging-owned payload builder; they carry nothing to redact). |

---

## 4. What Batch 19C Did NOT Do

Per scope discipline:

- ❌ Did NOT modify Manifest §4.13 — its split (Communication owns route + auth; Logging owns body schema + redaction) is unchanged. The split maps cleanly onto §23.12's "Owner of route + auth" / "Owner of body" columns.
- ❌ Did NOT modify Cross-Cutting Architecture / Blueprint — endpoint access is a Communication-owned concern; Cross-Cutting is not involved.
- ❌ Did NOT touch the Lifecycle readiness-gate ownership (§23.11) — only adjusted the endpoint-row content within §23.11.3 / §23.11.10 / §23.11.11 to align with §23.12's tiers.
- ❌ Did NOT change F-010, HEALTH-INV-03, METR-INV-05, R6-13, F-044, or any other current-code invariant — all are honored at §23.12.6 cross-reference table.
- ❌ Did NOT add new endpoints or remove existing ones — only reconciled tiers + body shapes for endpoints already declared.
- ❌ Did NOT modify `Code/**` — untouched.
- ❌ Did NOT modify `Code/tests/**` — untouched.
- ❌ Did NOT modify `layers/**/current/**` — untouched.
- ❌ Did NOT touch other layer futures (UI / Database / BL / Services & Jobs / Configuration / Lifecycle) — endpoint access matrix doesn't reach them.
- ❌ Did NOT touch `audit/batch_16_*_closure.md`, `audit/batch_17_closure.md`, `audit/batch_18_closure.md`, `audit/batch_19A_closure.md`, `audit/batch_19B_closure.md`, `audit/final_readiness_gate.md`, `audit/external_auditor_comparison.md` — preserved as-is.

---

## 5. Files Modified

| File | Edits |
|------|-------|
| `layers/04_communication/future/00_communication_future_architecture.md` | 8 edits: new §23.12 canonical Endpoint Access Matrix (8 sub-sections inserted before §24 — ~110 lines); §13.5 endpoint table expanded; §23.1 + §23.2 health endpoint contract rewritten; §23.6 metrics auth tier corrected; §23.10 acceptance expanded; §23.11.3 + §23.11.10 + §23.11.11 init_error scope clarified |
| `layers/04_communication/future/01_communication_implementation_blueprint.md` | 2 edits: §8.1 endpoint table expanded (3 rows → 6 rows with auth tier + body tier columns); §24.6 metrics auth tier corrected |
| `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` | 2 edits: METR-INV-05 + HEALTH-INV-03 cross-references to §23.12 + Batch 19C citation |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` | 2 edits: §13.7 endpoint exposure split; §25.3 auth gate scope clarified |
| `audit/batch_19C_closure.md` | Created (this file) |

**Total**: 14 edits across 4 files + 1 new file.

---

## 6. Validation

### 6.1 The "auth-optional" tier is fully retired

```
grep -rn "auth-optional\|Auth: optional\|auth optional" layers/
```

Returns 6 matches — all inside Batch 19C retirement-or-forbid notices:
- Logging architecture line 269 — METR-INV-05 reconciliation citation.
- Communication blueprint §24.6 line 3667 — explicit retirement note.
- Communication architecture §23.6 line 2788 — explicit retirement note.
- Communication architecture §23.12.1 line 3029 — closed-tier rule ("No 'auth-optional' tier exists").
- Communication architecture §23.12.5 line 3071 — rationale section heading.
- Communication architecture §23.12.7 line 3092 — forbid-list rule.
- Communication architecture §23.12.8 line 3109 — static-check rule.

No match is a real "auth-optional" declaration — every match is a retirement reference, forbid rule, or rationale.

### 6.2 No `/health` declared as Public anywhere

```
grep -rn "/health.*Public\|GET /health[^/].*Public" layers/
```

Returns no matches.

### 6.3 §23.12 + PUBLIC-MINIMAL + MINIMAL-STATUS canonical references propagate

```
grep -rl "23\.12\|Endpoint Access Matrix\|PUBLIC-MINIMAL\|MINIMAL-STATUS" layers/
```

Returns 6 files (the 4 modified by Batch 19C + 2 Lifecycle files whose `23.12` matches are coincidental — Lifecycle's own §23.12 sections cover packaging acceptance + startup failure acceptance, unrelated to endpoint access).

### 6.4 F-010 + HEALTH-INV-03 + METR-INV-05 invariants preserved

`grep -n "F-010\|HEALTH-INV-03\|METR-INV-05" layers/04_communication/future/00_communication_future_architecture.md`:
- §23.12.3 BEARER tier for `/health` rich body cites HEALTH-INV-03 / F-010.
- §23.12.3 BEARER tier for `/metrics` cites METR-INV-05 / F-010.
- §23.12.6 cross-reference table has explicit row per invariant.
- §23.6 metrics + §13.5 endpoint table both cite F-010 / METR-INV-05 / HEALTH-INV-03 as preservation source.

### 6.5 Manifest §4.13 split preserved

`grep -n "§4.13\|Manifest §4.13" layers/04_communication/future/00_communication_future_architecture.md` — §23.6 + §23.12 + §23.11.3 all cite Manifest §4.13 split (Communication owns route + auth; Logging owns body schema). The matrix's per-endpoint "Owner of route + auth" and "Owner of body" columns reflect this split for every row.

### 6.6 Internal Communication contradictions resolved

Pre-Batch 19C: §23.6 said `/metrics` "Auth: optional (configurable)"; §23.11.3 said the same endpoint "auth-gated" — the document contradicted itself.

Post-Batch 19C: §23.6 + §23.11.3 + §23.12.3 all align on `/api/v1/metrics` = BEARER. Tier consistency verified by grep.

---

## 7. Final Readiness Gate Impact

The external-auditor finding **FC-0004** is now **closed**:

| Aspect | Pre-Batch 19C | Post-Batch 19C |
|--------|---------------|----------------|
| `/health` (combined detailed) auth tier | Communication: Public; Logging: Bearer (contradiction) | **BEARER** (canonical §23.12; HEALTH-INV-03 / F-010 preserved) |
| `/health/live` + `/health/ready` auth tier | Both Public (Communication only); Logging silent | **PUBLIC-MINIMAL** with closed-shape body (§23.12.2 schema-checked) |
| `/api/v1/metrics` auth tier | Communication §23.6: auth-optional; §23.11.3: auth-gated; Logging: Bearer (3-way contradiction) | **BEARER** (canonical §23.12; METR-INV-05 preserved; Configuration cannot relax) |
| `/api/v1/diagnostics` auth tier | Auth: admin (Communication) + Bearer (Logging) — partial alignment | **BEARER-ADMIN** (canonical §23.12) |
| `/api/v1/capabilities` auth tier | Public (Communication §8.1, no body redaction declared) | **PUBLIC-FEATURE** with CAPABILITY-LIST body (closed shape) |
| F-010 / HEALTH-INV-03 / METR-INV-05 honored across all docs | ❌ No — implementer would face conflicting wording | ✅ Yes — single canonical matrix at §23.12; Logging cross-references; blueprints aligned |
| Implementer can write the auth code from a single source | ❌ No (which doc to follow?) | ✅ Yes (§23.12 is THE source; all other sections cross-reference) |

After Batch 19C, the remaining external-auditor blockers for Final Readiness Gate PASS CLEAN are:

| Finding | Description | Status |
|---------|-------------|--------|
| FC-0001 | Database audit `audit_log.failure` event reconciliation | ✅ Closed Batch 19A |
| FC-0002 | File Safety contract approval | ✅ Closed Batch 19B |
| FC-0003 | Upload staging correctness — heartbeat as mitigation vs invariant | 🔶 Pending Batch 19E |
| FC-0004 | Endpoint access matrix (this batch) | ✅ Closed Batch 19C |
| FC-0005 | Raw event-name strings cleanup (Communication blueprint line 3550, Logging blueprint lines 3599-3608) | 🔶 Pending Batch 19D |
| FC-0006 | Stale future-architecture wording | ✅ Already closed Batch 17 |

---

## 8. Next Step

> **Batch 19D — FC-0005 raw event-name strings cleanup** (recommended next).

Brief overview:
- Cross-Cutting Implementation Blueprint §3.3 forbids raw event-name strings in production publish/subscribe and declares a CI static check (`tests/static/primitives/test_no_raw_event_strings.py`).
- Communication blueprint line 3550 contains `event_name='lifecycle.readiness_gate.rejected'` — raw string in copyable example.
- Logging blueprint lines 3599 / 3603 / 3607 contain `subscribe('dr_drill.completed', ...)` / `subscribe('dr_drill.failed', ...)` / `subscribe('dr_drill.no_backup', ...)` — raw strings in copyable examples.
- Resolution: replace with symbolic constants (e.g., `EventNames.LIFECYCLE_READINESS_GATE_REJECTED` / `EventNames.DR_DRILL_COMPLETED` / etc.) per the §6.1 closed registry.

After Batch 19D → 19E (FC-0003) → re-run Final Readiness Gate aiming for **PASS CLEAN** → Master Implementation Roadmap → AI rewrite handoff.

> **Stop. Do not start Batch 19D or roadmap from this batch.**

---

## 9. References

| File | Purpose |
|------|---------|
| `layers/04_communication/future/00_communication_future_architecture.md` §23.12 | Canonical Endpoint Access Matrix (Batch 19C authoritative) |
| `layers/04_communication/future/01_communication_implementation_blueprint.md` §8.1 + §24.6 | Endpoint table + metrics endpoint aligned |
| `layers/08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md` lines 269 + 273 | METR-INV-05 + HEALTH-INV-03 cross-reference matrix |
| `layers/08_logging_and_diagnostics/future/01_logging_diagnostics_implementation_blueprint.md` §13.7 + §25.3 | Endpoint exposure split + auth gate scope clarified |
| `audit/external_auditor_comparison.md` FC-0004 section | Source of FC-0004 finding |
| `audit/batch_19A_closure.md` + `batch_19B_closure.md` | Precedent for Batch 19* discipline |
| `audit/final_readiness_gate.md` | Will be re-run after Batches 19D + 19E |

---

> **End of Batch 19C closure report.**
> **FC-0004 closed. Endpoint Access Matrix is canonical at Communication architecture §23.12. The "auth-optional" tier is retired. F-010 / HEALTH-INV-03 / METR-INV-05 invariants preserved through public/private split with closed-shape PUBLIC-MINIMAL bodies.**

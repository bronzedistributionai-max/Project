# 01 — Cross-Cutting Primitives Implementation Blueprint

> **هذا الملف ليس code. ليس tests. ليس runtime package. ليس layer internals. ليس Cross-Cutting Architecture re-design.**
>
> هَدَفه الوَحيد: تَحويل الـ approved Cross-Cutting Primitives Future Architecture (`layers/00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md`) إلى **pre-coding implementation blueprint** لِلـ shared primitives التي تَستَهلِكها كل الـ layers (Database / Configuration / BL / Services & Jobs / Communication / UI / Logging / Lifecycle).

---

## Table of Contents

> **Auto-generated index — added 2026-05-07.** This blueprint is large (~5000 lines / 31 top-level sections + RCG-001 Resolution Notes trailer). The TOC below provides both **quick navigation** for the most-frequently-needed lookups and a **full hierarchical TOC** grouped by logical theme. All anchor links use GitHub-flavored markdown auto-anchors.

### Quick navigation

| If you want... | Jump to |
|----------------|---------|
| Purpose, scope, audience, approval gate | [§1 Purpose / Scope](#1-purpose--scope) |
| Approved architecture inputs (decisions consumed) | [§2 Approved Architecture Inputs](#2-approved-architecture-inputs) |
| The 20 implementation principles | [§3 Implementation Principles](#3-implementation-principles) |
| The target source-code package (`Code/shared_primitives/`) | [§4](#4-documentation-location-vs-target-implementation-package) + [§5 package layout](#5-future-package--module-layout) |
| The canonical event-name closed list (`EventNames`) | [§7.4.1 Canonical EventNames module](#741-canonical-symbolic-constants-module-eventnames--batch-19d--fc-0005) |
| The first-impl event registry (closed list) | [§7.4 First-impl event list](#74-first-impl-event-list-closed-list-per-architecture-6) |
| The canonical retry policies (11 first-impl policies) | [§16.4 First-impl named policies](#164-first-impl-named-policies-canonical-per-architecture-121) |
| The canonical circuit breakers (operation keys) | [§17.3 Operation keys](#173-operation-keys-closed-list-per-architecture-143) |
| The canonical timeout sources | [§18.2 Timeout sources](#182-timeout-sources-closed-list) |
| The canonical FailureCategory (16 values) | [§19.1 FailureCategory enum](#191-failurecategory-enum-canonical-per-architecture-131) |
| File Safety boundary (path/name only — AtomicFileOps Excluded) | [§21 File Safety Contract Approved](#21-file-safety-contract-approved-pathname-only--atomicfileops-excluded) |
| The `FileSafetyContract` Protocol | [§21.8 FileSafetyContract Protocol](#218-filesafetycontract-protocol-canonical-api--batch-19b-authoritative-pathname-only) |
| Compatibility migration shims | [§22 Compatibility Migration](#22-compatibility-migration) |
| Static / CI enforcement (forbidden patterns) | [§23 Static / CI Enforcement Blueprint](#23-static--ci-enforcement-blueprint) |
| Test categories + per-guarantee matrix | [§24 Testing Blueprint](#24-testing-blueprint) |
| Migration step order | [§25 Migration Sequencing Blueprint](#25-migration-sequencing-blueprint) |
| Per-consumer-layer integration | [§26 Consumer Integration Matrix](#26-consumer-integration-matrix) |
| Forbidden patterns recap | [§27 Forbidden Implementation Patterns](#27-forbidden-implementation-patterns) |
| Decisions made + open questions | [§28 Decisions Made](#28-decisions-made-in-this-blueprint) + [§29 Open Questions](#29-remaining-open-questions) |
| Closure status + readiness gate | [§31 Closure](#31-closure) |
| Batch-1 reconciliation findings (F-001..F-009) | [RCG-001 Resolution Notes](#rcg-001-resolution-notes) |

### Full table of contents

#### §1–§5 — Purpose, scope, principles, package layout

- [§1 Purpose / Scope](#1-purpose--scope)
  - [1.1 What this file is](#11-what-this-file-is)
  - [1.2 What this file is NOT](#12-what-this-file-is-not)
  - [1.3 Documentation location vs. target implementation package](#13-documentation-location-vs-target-implementation-package)
  - [1.4 Audience](#14-audience)
  - [1.5 Relationship to approved layer futures + architecture](#15-relationship-to-approved-layer-futures--architecture)
  - [1.6 Approval gate](#16-approval-gate)
  - [1.7 Visual / behavioral preservation rule](#17-visual--behavioral-preservation-rule)
  - [1.8 Out of scope (explicit non-goals)](#18-out-of-scope-explicit-non-goals)
- [§2 Approved Architecture Inputs](#2-approved-architecture-inputs)
  - [2.1 Authoritative architecture decisions consumed](#21-authoritative-architecture-decisions-consumed)
  - [2.2 Authoritative cross-layer references](#22-authoritative-cross-layer-references)
  - [2.3 Cross-reference discipline](#23-cross-reference-discipline)
  - [2.4 Manifest decisions consumed](#24-manifest-decisions-consumed)
- [§3 Implementation Principles](#3-implementation-principles) — 3.1–3.20 (small + typed primitives, no god utils, no raw event names, no UI imports in Services, all retries via Reliability, all breakers central, all timeouts explicit, all post-commit events explicit, etc.)
- [§4 Documentation Location vs. Target Implementation Package](#4-documentation-location-vs-target-implementation-package) — 4.1–4.8 (`Code/shared_primitives/` rationale, why NOT `utils/`, why NOT vertical layer, consumer matrix)
- [§5 Future Package / Module Layout](#5-future-package--module-layout) — 5.1–5.8 (top-level tree, allowed/forbidden imports, naming, file-size discipline)

#### §6–§14 — Eventing primitive

- [§6 Event Model Blueprint](#6-event-model-blueprint) — 6.1–6.15 (EventEnvelope dataclass, event_name, event_id, correlation/causation, payload, delivery_policy, idempotency, redaction, validation, **6.12.1 schema_version**)
- [§7 Event Registry Blueprint](#7-event-registry-blueprint) — 7.1–7.8
  - [7.1 EventRegistry shape](#71-eventregistry-shape)
  - [7.2 EventDefinition](#72-eventdefinition)
  - [7.3 Event ownership rules](#73-event-ownership-rules)
  - [7.4 First-impl event list (closed-list per architecture §6)](#74-first-impl-event-list-closed-list-per-architecture-6)
  - [**7.4.1 Canonical symbolic-constants module (`EventNames`) — Batch 19D / FC-0005**](#741-canonical-symbolic-constants-module-eventnames--batch-19d--fc-0005)
  - [7.5 Backward compatibility policy](#75-backward-compatibility-policy)
  - [7.6 Deprecation policy](#76-deprecation-policy)
  - [7.7 Forbidden in event registry](#77-forbidden-in-event-registry)
  - [7.8 Acceptance for event registry](#78-acceptance-for-event-registry)
- [§8 Event Publisher / Subscriber Blueprint](#8-event-publisher--subscriber-blueprint) — 8.1–8.17 (Publisher/Subscriber Protocols, Subscription, registry, dispatch modes, ordering, failure isolation, idempotency, backpressure, shutdown)
- [§9 In-Process Event Bus Blueprint](#9-in-process-event-bus-blueprint) — 9.1–9.13 (InProcessEventBus shape, type validation, lifecycle, delivery strategy, main-thread routing, shutdown, test fake, compatibility bridge)
- [§10 Cross-Process Event Boundary Blueprint](#10-cross-process-event-boundary-blueprint) — 10.1–10.11 (Cross-Cutting defines schemas, Communication transports SSE, EventDefinition.is_cross_process flag, full resync, notification topology)
- [§11 Post-Commit Event Discipline Blueprint](#11-post-commit-event-discipline-blueprint) — 11.1–11.12 (the contract, EventDefinition.is_committed_state flag, Database post-commit hook, no event before commit, outbox pattern, no phantom events)
- [§12 Main-Thread Dispatcher Blueprint](#12-main-thread-dispatcher-blueprint) — 12.1–12.10 (MainThreadDispatcher Protocol, Qt adapter in UI compose, NoOp dispatcher for server mode, destroyed-widget safety)
- [§13 CancelToken Blueprint](#13-canceltoken-blueprint) — 13.1–13.13 (Protocol, cooperative cancellation, thread-safe flag, child tokens, no forced termination, integration with WorkerPool / UI / shutdown)
- [§14 ProgressCallback Blueprint](#14-progresscallback-blueprint) — 14.1–14.10 (Protocol, ProgressUpdate dataclass, message_key vs text, throttling, main-thread marshalling, cancellation interaction)

#### §15–§20 — Reliability primitive

- [§15 Reliability Primitive Blueprint](#15-reliability-primitive-blueprint) — 15.1–15.13 (surface overview, ReliabilityContext, transient vs permanent, max attempts + backoff + jitter, retry budget, timeout, breaker states, half-open, failure metrics)
- [§16 Retry Policy Blueprint](#16-retry-policy-blueprint) — 16.1–16.8
  - [16.1 RetryPolicy frozen dataclass](#161-retrypolicy-frozen-dataclass)
  - [16.2 RetryExecutor](#162-retryexecutor)
  - [16.3 Named policies registry](#163-named-policies-registry)
  - [**16.4 First-impl named policies (canonical per Architecture §12.1)**](#164-first-impl-named-policies-canonical-per-architecture-121)
  - [16.5 No nested retries](#165-no-nested-retries)
  - [16.6 No business retry behavior](#166-no-business-retry-behavior)
  - [16.7 Forbidden in retry policy](#167-forbidden-in-retry-policy)
  - [16.8 Acceptance for retry policy](#168-acceptance-for-retry-policy)
- [§17 Circuit Breaker Blueprint](#17-circuit-breaker-blueprint) — 17.1–17.12
  - [17.1 CircuitBreaker concrete](#171-circuitbreaker-concrete)
  - [17.2 BreakerRegistry](#172-breakerregistry)
  - [**17.3 Operation keys (closed-list per Architecture §14.3)**](#173-operation-keys-closed-list-per-architecture-143)
  - [17.4 Failure threshold + recovery timeout](#174-failure-threshold--recovery-timeout)
  - [17.5 Half-open probes](#175-half-open-probes)
  - [17.6 Manual reset](#176-manual-reset)
  - [17.7 Metrics + logging integration](#177-metrics--logging-integration)
  - [17.8 Eventing integration](#178-eventing-integration)
  - [17.9–17.12 Per-process behavior, no breaker around BL, forbidden, acceptance](#179-per-process-behavior)
- [§18 Timeout Policy Blueprint](#18-timeout-policy-blueprint) — 18.1–18.8
  - [18.1 TimeoutPolicy frozen dataclass](#181-timeoutpolicy-frozen-dataclass)
  - [**18.2 Timeout sources (closed-list)**](#182-timeout-sources-closed-list)
  - [18.3–18.8 Configuration tunables, no magic numbers, cancellation_supported, on_timeout_action, forbidden, acceptance](#183-configuration-ownership-of-tunables)
- [§19 Failure Classification Blueprint](#19-failure-classification-blueprint) — 19.1–19.11
  - [**19.1 FailureCategory enum (canonical per Architecture §13.1) — 16 values**](#191-failurecategory-enum-canonical-per-architecture-131)
  - [19.2 FailureClassifier Protocol](#192-failureclassifier-protocol)
  - [19.3 Closed-list classification mapping](#193-closed-list-classification-mapping-canonical-per-architecture-131--132)
  - [19.4–19.11 Typed error mapping, logging mapping, retry mapping, UI/Comm boundary, forbidden, acceptance](#194-typed-error-mapping)
- [§20 Correlation / IDs Blueprint](#20-correlation--ids-blueprint) — 20.1–20.10 (ID types, format, generators, CorrelationContext frozen dataclass, propagation, diagnostic_id boundary, ContextVars NOT business authority)

#### §21–§22 — File Safety boundary + Compatibility migration

- [§21 File Safety Contract Approved (path/name only — AtomicFileOps Excluded)](#21-file-safety-contract-approved-pathname-only--atomicfileops-excluded) — 21.1–21.12
  - [21.1 What File Safety owns vs. does NOT own](#211-what-file-safety-owns-vs-does-not-own)
  - [21.2 Concern → owner mapping (canonical)](#212-concern--owner-mapping-canonical)
  - [21.3 Package location](#213-package-location)
  - [21.4 Cross-Cutting (this blueprint) does NOT take ownership of File Safety](#214-cross-cutting-this-blueprint-does-not-take-ownership-of-file-safety)
  - [21.5 AtomicFileOps remains EXCLUDED](#215-atomicfileops-remains-excluded)
  - [21.6 Forbidden in File Safety boundary](#216-forbidden-in-file-safety-boundary)
  - [21.7 Acceptance for File Safety boundary](#217-acceptance-for-file-safety-boundary)
  - [**21.8 `FileSafetyContract` Protocol (canonical API — Batch 19B authoritative, path/name only)**](#218-filesafetycontract-protocol-canonical-api--batch-19b-authoritative-pathname-only)
  - [21.9 Package location and tree (`Code/utils/file_safety/`)](#219-package-location-and-tree-codeutilsfile_safety)
  - [21.10 Migration from current `utils/path_safety.py`](#2110-migration-from-current-utilspath_safetypy)
  - [21.11 Batch 19B closure marker (FC-0002, corrected scope)](#2111-batch-19b-closure-marker-fc-0002-corrected-scope)
  - [21.12 Roadmap note — package boundary](#2112-roadmap-note--package-boundary-do-not-conflate-shared_primitives-with-utilsfile_safety)
- [§22 Compatibility Migration](#22-compatibility-migration) — 22.1–22.10
  - [§22.1 Migration targets](#221-migration-targets)
  - [§22.2 legacy_event_bus_adapter.py](#222-legacy_event_bus_adapterpy)
  - [§22.3 legacy_circuit_breaker_adapter.py](#223-legacy_circuit_breaker_adapterpy)
  - [§22.4 removal_gates.py](#224-removal_gatespy)
  - [§22.5 Static checks per shim](#225-static-checks-per-shim)
  - [§22.6 Test proving no new dependencies](#226-test-proving-no-new-dependencies)
  - [§22.7 No shim is target architecture](#227-no-shim-is-target-architecture)
  - [§22.8 Per-shim retirement sequence](#228-per-shim-retirement-sequence)
  - [§22.9 Forbidden in compatibility migration](#229-forbidden-in-compatibility-migration)
  - [§22.10 Acceptance for compatibility migration](#2210-acceptance-for-compatibility-migration)

#### §23–§27 — CI, testing, migration sequencing, integration, forbidden patterns

- [§23 Static / CI Enforcement Blueprint](#23-static--ci-enforcement-blueprint) — 23.1–23.7 (forbidden patterns CI greps, module size, boundary import, no `layers/` implementation code, no new `utils/` dumping)
- [§24 Testing Blueprint](#24-testing-blueprint) — 24.1–24.4 (test categories, per-guarantee matrix, infrastructure)
- [§25 Migration Sequencing Blueprint](#25-migration-sequencing-blueprint) — 25.1–25.4 (principles, step order, what must be proven before moving on)
- [§26 Consumer Integration Matrix](#26-consumer-integration-matrix) — 26.1–26.4 (per-consumer-layer matrix, BL primitive consumption justification, cross-layer event flow examples)
- [§27 Forbidden Implementation Patterns](#27-forbidden-implementation-patterns) — 27.1–27.7 (architectural anti-patterns, cross-layer boundary violations, post-commit / event semantics, Reliability anti-patterns, threading, identity / authority)

#### §28–§31 — Decisions, open questions, review notes, closure

- [§28 Decisions Made in This Blueprint](#28-decisions-made-in-this-blueprint) — single section listing all blueprint decisions with citations
- [§29 Remaining Open Questions](#29-remaining-open-questions) — 29.1–29.11 (final package name, event delivery ordering, outbox pattern, metrics hooks Reliability vs Logging, exact retry / breaker / timeout defaults, cross-process event persistence, BL primitive consumption, slow-threshold tuning, lambda rejection vs warn policy)
- [§30 Review Notes Before Coding](#30-review-notes-before-coding) — 30.1–30.13 (primitives are not BL, eventing typed, reliability centralized, UI thread explicit, cancellation cooperative, post-commit means post-commit, Communication owns transport, Logging observes, Lifecycle starts/stops, compatibility temporary, no dumping, ContextVars not authority)
- [§31 Closure](#31-closure) — 31.1–31.8 (status, what produced, ready for coding, still blocked, depends on consumer wiring, primitive local coding can start, what must be verified, **31.8 الخاتمَة الرَسمية**)

#### Trailing — Batch-1 reconciliation

- [RCG-001 Resolution Notes](#rcg-001-resolution-notes)
  - [F-001 Resolution](#f-001-resolution) — FailureCategory enum unification (16 values, replacing 7-value FailureClass)
  - [F-002 Resolution](#f-002-resolution)
  - [F-003 Resolution](#f-003-resolution)
  - [F-004 Resolution](#f-004-resolution)
  - [F-005 Resolution](#f-005-resolution)
  - [F-006 Resolution](#f-006-resolution)
  - [F-007 Resolution](#f-007-resolution)
  - [F-008 Resolution](#f-008-resolution)
  - [F-009 Resolution](#f-009-resolution)
  - [Validation searches performed](#validation-searches-performed)
  - [Follow-up dependencies (out-of-scope for Batch 1)](#follow-up-dependencies-out-of-scope-for-batch-1)

---

## 1. Purpose / Scope

### 1.1 What this file is

Pre-coding implementation blueprint for the Cross-Cutting Primitives. Converts the 23 architectural decisions in `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` (Eventing §5–§10 + Reliability §11–§17 + interaction §18) into:
- Concrete **target** source-code package layout (§4 + §5).
- Concrete Protocol shapes (`EventEnvelope`, `EventPublisher`, `EventSubscriber`, `Subscription`, `EventRegistry`, `MainThreadDispatcher`, `CancelToken`, `ProgressCallback`, `FailureClassifier`, `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, `NestedRetryGuard`, `CorrelationContext`).
- **`AtomicFileOps` is explicitly EXCLUDED** in this blueprint (no `AtomicFileOps` Protocol exists anywhere — neither in `shared_primitives/` nor in `utils/file_safety/`). Per Batch 19B (FC-0002 reconciliation, corrected scope): File Safety IS a Shared Foundation Horizontal contract per Manifest §4.6 (closed by Batch 16), but **narrowly scoped to path/name validation only** (sanitize + contain + safe-join + reserved-name + ADS/control-char + traversal rejection). It lives at `Code/utils/file_safety/` — a separate Shared Foundation contract package, NOT a sub-package of `shared_primitives/`. Atomic write / copy / move / SMB retry / orphan cleanup / upload staging workflow / export workflow / backup write mechanics are owned by their respective owning services (Services & Jobs / Database / Configuration), with retry policy from the Reliability primitive. See §21 for the boundary.
- Concrete migration steps from the current `utils/event_bus.py` + `utils/circuit_breaker.py` + scattered retry loops + ad-hoc cancellation flags + raw `QMetaObject.invokeMethod` patterns.
- Concrete static-check + AST-guard + test surface that gates each step.
- Concrete acceptance criteria per primitive anchored to architecture sections.

### 1.2 What this file is NOT

- ❌ NOT Python code (file MUST NOT be runnable; sketches use indented blocks for shape only).
- ❌ NOT test code.
- ❌ NOT runtime primitive implementation (`shared_primitives/events/event_bus.py` etc.).
- ❌ NOT modification of `current/` reports.
- ❌ NOT modification of any approved `future/` file.
- ❌ NOT modification of the approved Cross-Cutting architecture file.
- ❌ NOT modification of governance files.
- ❌ NOT layer internal redesign (Database / Configuration / BL / Services / Communication / UI / Logging / Lifecycle).
- ❌ NOT decision rewriting — every choice cites the approved architecture section.
- ❌ NOT Cross-Cutting architecture amendment.
- ❌ NOT business logic, transport, UI rendering, logging semantics, or boot-order ownership.

### 1.3 Documentation location vs. target implementation package

> **Mandatory clarification (same pattern as Logging + Lifecycle blueprints):**
>
> - This blueprint **file** lives in `layers/` — that is the **documentation / planning** location.
> - The **target implementation package** proposed by this blueprint is `Code/shared_primitives/` (sibling of `modules/`, `server/`, `ui/`, `utils/`, plus the proposed `lifecycle/` and `logging_diagnostics/` from prior blueprints) — see §4 + §5.
> - `layers/` remains **documentation / planning only**. Implementation code is NOT written inside `layers/`.
> - §5 describes the **target source-code package tree**, NOT the directory where this blueprint file resides.
> - There is **no contradiction** between the documentation root (this file under `layers/`) and the implementation package (`Code/shared_primitives/`).

### 1.4 Audience

- Implementation engineers who will write the new `shared_primitives/` package.
- Reviewers verifying primitive contracts stay inside the architecture.
- Cross-layer reviewers (Database, Configuration, BL, Services & Jobs, Communication, UI, Logging, Lifecycle) verifying their layers consume the primitives correctly.

### 1.5 Relationship to approved layer futures + architecture

This blueprint **consumes** the following approved contracts and MUST NOT redefine them:

| Approved file | Consumed for |
|---------------|--------------|
| `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` | THIS blueprint's source of truth — every section here cites architecture sections by number |
| `00_FUTURE_OWNERSHIP_MANIFEST.md` | §5 row "eventing/main-thread marshalling" + §5 row "circuit breaker state machine" + §6 anti-pattern row "Service → UI" + §6 row "raw event_bus.publish from widgets" + §8 marker conventions |
| `00_FUTURE_ARCHITECTURE_RULES.md` | Forbidden direct calls + horizontal foundations + Architecture Rules §7.1 (no globals as authoritative state) |
| `02_database/future/*` | Post-commit event hook contract + DatabaseEngine session boundary; primitives never write SQL |
| `06_configuration_and_identity/future/*` | Configuration provides typed retry/timeout/breaker tunables; IdentityContext + RoleProfile |
| `03_business_logic/future/*` | BL is pure deterministic; primitives are NOT consumed by BL except via Application Service injection |
| `05_services_and_jobs/future/*` | Application Services post-commit event publication; CancelToken / ProgressCallback contracts (Services & Jobs §22 owns concrete implementations; this blueprint owns Protocol contracts) |
| `04_communication/future/*` | Communication owns HTTP/SSE transport; Cross-Cutting defines event schemas; Communication maps to wire |
| `01_ui/future/*` | UI implements concrete `MainThreadDispatcher` Qt adapter; subscribes via `EventSubscriber` injected by Lifecycle |
| `08_logging_and_diagnostics/future/*` | Logging owns log schema / redaction / sinks; primitives emit operational events that Logging subscribes to |
| `07_lifecycle/future/*` | Lifecycle owns boot/shutdown order; invokes primitives' `start()` / `stop()` at Phases 4 + 22 |

### 1.6 Approval gate

This blueprint is a **proposal**. It MUST NOT be acted on (no code written, no files moved, no tests added) until the user explicitly approves via the chat interface. See §31 Closure.

### 1.7 Visual / behavioral preservation rule

**Cross-cutting behavior preservation is non-negotiable.** Every load-bearing invariant from current code (F-01 main-thread marshaller, F-003 events_subscribed flag, F-004 strong-ref event handlers, F-11 identity-based cleanup, EVT-02 bound-method-of-local-class warning, F-018 signal-bridge timer, destroyed-widget guard via `_safe_dispatch`, lambda subscriber rejection, lock cleanup, idempotency dedup, retry budgets, breaker state machine) is preserved at the contract / implementation level.

Any architectural change beyond what is in `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` requires a **separate approval cycle** (architecture amendment) before implementation.

### 1.8 Out of scope (explicit non-goals)

- ❌ Code commits.
- ❌ Modification of `current/`, governance, architecture, or any approved future file.
- ❌ Business Logic decisions.
- ❌ Database transaction model.
- ❌ Communication HTTP/SSE transport.
- ❌ UI Gateway pattern / widget rendering.
- ❌ Services Application Services orchestration.
- ❌ Lifecycle boot phases.
- ❌ Logging schema / redaction.
- ❌ Configuration typed registry.
- ❌ File Safety as a sub-package of `Code/shared_primitives/` (forbidden per §21.3 — no `shared_primitives/file_safety/` package exists). **Per Batch 19B (FC-0002) reconciliation + Architecture §22.12 amendment**: File Safety IS an approved Shared Foundation Horizontal contract for **path/name validation only** (sanitize + contain + safe-join + reserved-name + ADS/control-char + traversal rejection); it lives at `Code/utils/file_safety/` (separate Shared Foundation package) — NOT inside `Code/shared_primitives/`. **AtomicFileOps remains EXCLUDED** (atomic write / copy / move / SMB retry / orphan cleanup / upload staging workflow / export workflow / backup write mechanics are owned by their respective owning services with retry policy from Reliability primitive). The pre-Batch-19B "ownership is delegated" framing was over-broad — corrected per §21 of this blueprint.
- ❌ Final retry default / breaker threshold / timeout values (open question §29).

---

## 2. Approved Architecture Inputs

This blueprint cites the architecture by section number. Reviewers MUST cross-check each citation against `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md`.

### 2.1 Authoritative architecture decisions consumed

The following architecture decisions are **load-bearing** and consumed by this blueprint without re-decision:

#### Eventing primitive (§5–§10)
- **Eventing primitive owns** typed event contracts + EventPublisher/Subscriber API + local dispatch + post-commit hook + subscriber lifetime + main-thread marshalling port + idempotency semantics + versioning + failure isolation (architecture §5).
- **Local dispatch is synchronous by default** with main-thread marshalling guarantee (architecture §5 + §8).
- **Event-after-commit contract** for committed-state events (architecture §7).
- **Subscribers execute on Qt main thread** regardless of publisher thread (preserves F-01) (architecture §5 + §12 of this blueprint).
- **Destroyed-widget guard at delivery** (silent skip + DEBUG log, NOT WARN) (architecture §5 + Logging future §5.17).
- **Subscriber failure isolation**: one subscriber raise does NOT prevent other subscribers from running (architecture §9).
- **Slow subscriber WARN** at >100 ms for main-thread subscribers (`EVENTING_SLOW_SUBSCRIBER`) (architecture §9).
- **Lambda subscriber rejection** (preserves current invariant) (architecture §10).
- **Strong-ref event handlers** (preserves F-004) (architecture §5).
- **Local vs cross-process boundary**: Cross-Cutting defines schemas; Communication transports (architecture §8).

#### Reliability primitive (§11–§17)
- **Reliability primitive owns** RetryPolicy / RetryExecutor / TimeoutPolicy / CircuitBreaker / BreakerRegistry / FailureClassifier / NestedRetryGuard (architecture §11).
- **Failure classification** closed-list `FailureCategory` enum (16 values per architecture §13.1): `TRANSIENT_IO`, `PERMANENT_IO`, `NETWORK_UNAVAILABLE`, `SHARE_UNREACHABLE`, `TIMEOUT`, `AUTHENTICATION_FAILED`, `AUTHORIZATION_FAILED`, `VALIDATION_ERROR`, `BUSINESS_RULE_REJECTED`, `DATABASE_TRANSIENT`, `DATABASE_CONSTRAINT`, `SERIALIZATION_FAILURE`, `DEADLOCK`, `CONFIGURATION_INVALID`, `SECRET_UNAVAILABLE`, `UNKNOWN`. Coarser groupings (e.g., TRANSIENT vs PERMANENT) are derived at consumer side via mapping helpers, NOT a separate enum.
- **AuthenticationError → AUTHENTICATION_FAILED with `bypass_breaker=True`** (Batch 10 invariant per architecture §11.12 + §13.2).
- **Retry policies named** SCREAMING_SNAKE per architecture §12.1 (11 first-impl policies; see §16.4).
- **Circuit breaker state machine** OPEN / CLOSED / HALF_OPEN (architecture §14).
- **Circuit breakers named** dot-namespaced per architecture §14.3 (`cycle.notification`, `comm.rpc_default`, `comm.changes_poll`, `comm.upload_staging`, `comm.events_sse`, `secret_store.fetch`; see §17.3).
- **Timeout policies typed** SCREAMING_SNAKE per architecture §15.2 (13 first-impl policies; BACKUP_TIMEOUT=120s preserves F-015; see §18.2).
- **Nested retry guard tripwire** (architecture §11.x + §17).
- **No retry around non-idempotent operations unless explicitly allowed** (architecture §12).
- **TimeoutPolicy with `cancellation_supported=True` integrates with CancelToken** (architecture §15 + Services & Jobs §22.2).
- **Reliability does NOT make business decisions** (architecture §17).

#### Interaction (§18)
- Eventing + Reliability interaction explicit; e.g., circuit_breaker.opened event published via Eventing.

#### Forbidden patterns (§10 + §17)
- ❌ Raw event strings outside registry (architecture §10).
- ❌ Widgets publishing domain events (architecture §10).
- ❌ Subscriber crash breaking publisher (architecture §10).
- ❌ Business decisions in Reliability (architecture §17).
- ❌ Custom retry loops outside RetryExecutor (architecture §17).
- ❌ Custom circuit breaker outside Reliability primitive (architecture §17).

### 2.2 Authoritative cross-layer references

| Cross-layer | Used in blueprint § |
|-------------|---------------------|
| Database future post-commit hook contract | §11 (post-commit event discipline) |
| Configuration future typed tunables view | §15, §16, §17, §18 (retry/breaker/timeout config) |
| BL future (pure deterministic) | §26 (BL does NOT consume primitives directly) |
| Services & Jobs future §6 (Application Services post-commit publication) | §11, §26 |
| Services & Jobs future §22 (CancelToken / ProgressCallback) | §13, §14 (Cross-Cutting defines Protocol; Services owns concrete) |
| Communication future §14 (SSE) + §15 (full_resync) + §19 (EventStreamClient) | §10 (cross-process boundary) |
| Communication future §10.13 (RPC_DISABLED / RPC_ENABLED events) | §6, §7 |
| UI future §7 (UiServiceGateway) + §20 (Eventing / SSE / Refresh) | §12 (UI consumes MainThreadDispatcher), §8, §26 |
| Logging future §13 (HealthAssessor) + §15 (excepthook) + §19 (Eventing observer) | §15.x, §19 (failure classification + log emission) |
| Lifecycle future §8 Phase 4 (Eventing/Reliability bootstrap) + §22 (shutdown order) | §9, §15, §22 |

### 2.3 Cross-reference discipline

- Every per-primitive blueprint subsection cites at least one architecture section AND one cross-layer future section where applicable.
- If a citation is missing, the section is incomplete and CANNOT pass review.
- If a citation contradicts the cited file, this blueprint is wrong (citations are not paraphrases — read the source).

### 2.4 Manifest decisions consumed

| Manifest § | Used in blueprint § |
|------------|---------------------|
| §5 row "eventing/main-thread marshalling" | §6, §8, §12 |
| §5 row "circuit breaker state machine" | §17 |
| §6 anti-pattern row "Service → UI" | §10 (cross-process boundary), §26 |
| §6 anti-pattern row "raw event_bus.publish from widgets" | §8, §22 (compatibility), §23 (CI), §27 (forbidden) |
| §6 anti-pattern row "scheduler → tray.show_balloon" | §10 (boundary), §27 |
| §8 marker conventions | §28 (decisions); markers cite Manifest entries |

---

## 3. Implementation Principles

> **Per Architecture Rules §4 (5 mandatory sections per layer/future) + Cross-Cutting architecture §10 + §17 + §22 review notes.** Every implementation step must satisfy the principles below. CI rules in §23 enforce them.

### 3.1 Primitives are small and typed

- Each primitive is a focused Protocol + supporting dataclass(es).
- No "god utility" — single responsibility per module.
- All public surfaces are typed (frozen dataclasses for data; Protocols for behavior).

**Solves**: current `utils/` dumping ground (`utils/event_bus.py`, `utils/circuit_breaker.py`, ad-hoc helpers).
**Preserves**: Architecture Rules §2.2 horizontal foundations.
**Anti-pattern avoided**: utility-grab-bag.
**Acceptance test**: AST analysis — each module exports ≤ 5 public symbols (Protocol + dataclasses + factory); no `def helper()` orphans.

### 3.2 No god `utils` dumping ground

- Implementation lives at `Code/shared_primitives/` (per §4).
- `utils/` is NOT extended; legacy `utils/event_bus.py` + `utils/circuit_breaker.py` retire via compatibility shims (§22).

**Acceptance test**: CI grep — no new files added to `utils/` in any commit that touches primitives.

### 3.3 No raw event names outside event definitions

- Event names are closed-list constants in `Code/shared_primitives/events/event_names.py` (canonical `EventNames` class — see §7.4.1 for the authoritative module shape).
- Publishers + subscribers import `EventNames` and reference the constant; never use a string literal at the call site. Example: `event_publisher.publish(event_name=EventNames.CASES_ADDED, payload=...)`; `event_subscriber.subscribe(event_descriptors=(EventNames.DR_DRILL_COMPLETED,), handler=..., owner=self)`.
- The string literal for each event name appears in **exactly one place**: as the value of an `EventNames` constant in `event_names.py`. The registry (`event_registry.py`) builds `EventDefinition` instances by referencing `EventNames.X` (e.g., `EventDefinition(event_name=EventNames.CASES_ADDED, ...)`), **never by repeating the literal**.
- **Static-check allow-list (closed)** — raw event-name string literals matching the closed-list pattern are permitted ONLY in:
  - `Code/shared_primitives/events/event_names.py` — the canonical home (where the constants are assigned their values).
  - `Code/shared_primitives/events/compatibility/legacy_event_bus_adapter.py` — legacy translation path during migration only (removal-gated per §22).
- **`event_registry.py` is NOT on the allow-list** — the registry MUST reference `EventNames.X` when constructing `EventDefinition` instances. Raw literals inside the registry are forbidden by the same rule that forbids them at publisher / subscriber call sites.
- AST + grep CI: zero `publish('STRING', ...)` / `publish(event_name='STRING', ...)` / `subscribe('STRING', ...)` / `subscribe(event_descriptors=('STRING',), ...)` raw calls anywhere outside the closed allow-list above; zero `EventDefinition(event_name='STRING', ...)` raw literals anywhere outside the closed allow-list.

**Solves**: current scattered raw event strings (V-Comm-NN documented in Communication current/) + FC-0005 (raw strings in copyable code examples — Batch 19D reconciliation, tightened per post-19D review).
**Preserves**: architecture §6 (Event Types and Ownership).
**Acceptance test**: `tests/static/primitives/test_no_raw_event_strings.py` (regex grep + AST analysis per §7.4.1 enforcement) + `tests/static/primitives/test_event_registry_uses_event_names_constants.py` (AST guard ensuring every `EventDefinition(event_name=...)` argument is an `Attribute` referencing `EventNames.X`, never a `Constant(str)`).

### 3.4 No subscriber crash breaks publisher

- Each subscriber wrapped in try/except inside the Eventing primitive's dispatch loop.
- Subscriber failure → ERROR log via Logging adapter + counter increment + continue to next subscriber.

**Preserves**: architecture §9 + Logging future §19.5.
**Acceptance test**: integration test — synthetic subscriber raises; remaining subscribers still receive event; publisher returns normally.

### 3.5 No widget direct event publish

- UI widgets MUST NOT call `event_bus.publish(...)` directly.
- UI publishes via injected `EventPublisher` Protocol in shell/actions modules (per UI future §7 + §20.4).

**Preserves**: Manifest §6 anti-pattern row "raw event_bus.publish from widgets".
**Acceptance test**: AST grep — zero `event_bus.publish` in `ui/windows/*` widget files.

### 3.6 No services importing UI

- Services & Jobs MUST NOT import PyQt or UI modules.
- Cross-process notification flow uses event publication; UI subscribes (per UI future §14.8 topology).

**Preserves**: Manifest §6 anti-pattern row "Service → UI".

### 3.7 No database imports in eventing/reliability primitives

- `shared_primitives/events/*` and `shared_primitives/reliability/*` MUST NOT import `modules.database`, Repository, or any DB session.
- Event payloads are typed DTOs; never DB session/connection objects.

**Preserves**: architecture §10 + §17.
**Acceptance test**: import-linter forbids primitive → database imports.

### 3.8 No HTTP/SSE implementation in Eventing

- Cross-Cutting Eventing defines event schemas + local publication contracts only.
- Communication owns HTTP/SSE transport (per architecture §8 + Communication future §14).

**Preserves**: Manifest §4.13 split.
**Acceptance test**: AST analysis — zero `from fastapi`, `from uvicorn`, `@app.get` in `shared_primitives/events/*`.

### 3.9 No logging schema / redaction in primitives

- Cross-Cutting emits operational events that Logging subscribes to (per Logging future §19).
- Cross-Cutting does NOT define log record schema or redaction rules.

**Preserves**: Logging future §17 + §11.

### 3.10 No Lifecycle boot order in primitives

- Cross-Cutting defines `start()` / `stop()` Protocols.
- Lifecycle invokes them at Phase 4 (start) + reverse-order shutdown (stop) per Lifecycle future §8.5 + §22.

**Preserves**: Lifecycle future §16 + §21.

### 3.11 No BL decisions in primitives

- Reliability classifies failure (transient/permanent/etc.) per typed exception class.
- Reliability does NOT decide business outcomes (e.g., should this case be re-imported?).

**Preserves**: architecture §17.

### 3.12 No hidden ContextVar authority

- ContextVars allowed only at boundary middleware + Logging correlation adapter (per Communication future §11.10 corrected).
- Primitives MUST NOT read ContextVars as authority for business / authorization / scope decisions.
- Primitives MAY accept explicit `CorrelationContext` parameter for ID propagation.

**Preserves**: Communication §11.10 + Logging §10.4.

### 3.13 All cancellation cooperative

- `CancelToken` is cooperative (caller polls `is_cancelled()`).
- NO `QThread.terminate()`, NO `os._exit()`, NO forced kill.
- Workers check token at safe checkpoints.

**Preserves**: architecture §15 + Services & Jobs future §22 + Snake.md 5.7.

### 3.14 All progress callbacks typed

- `ProgressCallback` is a typed Protocol with closed-list update fields.
- NO raw dicts; NO untyped tuples.

**Preserves**: architecture §15 + Services & Jobs future §22.

### 3.15 All retries use Reliability primitive

- No `for attempt in range(N)` retry loops outside `RetryExecutor`.
- AST + grep CI enforces.

**Preserves**: architecture §17 forbidden patterns.

### 3.16 All circuit breakers registered centrally

- `BreakerRegistry` owns all circuit breakers.
- No per-module random `CircuitBreaker` instantiation.
- Each breaker has a unique name + closed-list operations.

**Preserves**: architecture §14.

### 3.17 All timeouts explicit

- Timeouts are named `TimeoutPolicy` instances; no magic numbers.
- Configuration provides typed tunables.

**Preserves**: architecture §15 + Lifecycle future §14.5 (configurable hardcoded constants).

### 3.18 All post-commit events explicit

- Committed-state events (`cases.added` / `cases.updated` / `import.completed` etc.) MUST publish AFTER DB transaction commit.
- Database future provides post-commit hook contract.
- Application Services use post-commit hook; never publish before commit.

**Preserves**: architecture §7 (Event-After-Commit Contract).
**Acceptance test**: failure-injection — TX rollback → no event published.

### 3.19 No utility dumping for new concerns

- New concerns either belong to an existing layer (per Manifest) OR justify a new primitive with explicit ownership.
- AST + path allowlist: `shared_primitives/` only adds approved sub-packages.

### 3.20 Acceptance for implementation principles

- [ ] Every principle §3.1–§3.19 mapped to a CI rule (§23) and at least one acceptance test (§24).
- [ ] CI fails build on any principle violation.
- [ ] Risk introduced + acceptance test documented per principle.

---

## 4. Documentation Location vs. Target Implementation Package

> **هذا قِسم إِلزامي.** Per spec rule 4 + same pattern as Logging blueprint §1.1 + Lifecycle blueprint §1.3.

### 4.1 Documentation root

- This blueprint **file** lives at `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md`.
- The `layers/` directory is **documentation / planning only**.
- **Implementation code MUST NOT be written inside `layers/`.**
- This blueprint describes the **target source-code package shape** that future coding will create — NOT the directory where this blueprint file resides.

### 4.2 Target source-code package: `Code/shared_primitives/`

**Decision (final)**: target package name is **`Code/shared_primitives/`** (per spec strong default).

**Rationale**:
- "Shared primitives" accurately describes the layer's purpose: typed contracts consumed by every layer.
- Sibling of `modules/`, `server/`, `ui/`, `utils/`, plus the proposed `lifecycle/` (per Lifecycle blueprint §4.1) and `logging_diagnostics/` (per Logging blueprint §3.1).
- Avoids `utils/` dumping ground.
- Avoids placing horizontal foundations inside any vertical layer.

### 4.3 Why NOT `utils/` as a dumping ground

- Current `utils/` mixes 30+ unrelated helpers (`event_bus.py`, `circuit_breaker.py`, `app_config.py`, `logger.py`, `helpers.py`, `local_settings.py`, `secret_store.py`, `tls_cert.py`, etc.).
- Adding new typed primitives to `utils/` perpetuates the dumping-ground anti-pattern (per Manifest §6).
- `utils/` modules retire to layer-specific packages (Configuration adapters in `06_configuration_and_identity/`, Logging in `logging_diagnostics/`, etc.) per their respective futures.
- New primitives go to `shared_primitives/` with explicit single-responsibility per module.

### 4.4 Why NOT inside one vertical layer

- Eventing + Reliability are **horizontal foundations** (Architecture Rules §2.2): consumed by every vertical layer (UI / Communication / Services / BL / Database / Configuration / Logging / Lifecycle).
- Placing them inside one vertical (e.g., `services/eventing/` or `communication/eventing/`) violates the horizontal/vertical distinction and creates artificial cross-layer dependencies.
- The horizontal package contains **no business logic**, **no transport**, **no UI**, **no DB schema** — it is contract-only.

### 4.5 Why NOT inside Communication / UI / Services

- **Communication** owns HTTP/SSE transport — wire mapping of events. The event schema itself is cross-cutting (consumed by Communication for SSE mapping AND by local subscribers without going through the wire).
- **UI** consumes `MainThreadDispatcher` Protocol but implements the Qt-specific concrete adapter inside its own UI compose entrypoint (per UI future §10.5). The Protocol is cross-cutting.
- **Services & Jobs** owns Application Service orchestration; consumes Eventing + Reliability as injected primitives.
- Placing the Protocols inside any of these vertical layers would force every other layer to import from that layer (cross-vertical dependency forbidden per Architecture Rules §3).

### 4.6 How all layers consume `shared_primitives/`

| Layer | Consumed primitives | Mechanism |
|-------|---------------------|-----------|
| Database | Post-commit hook for event publication; `CancelToken` for long ops | Constructor injection |
| Configuration & Identity | `EventSubscriber` for `settings.changed` propagation | Constructor injection |
| Business Logic | (Usually NONE — BL is pure deterministic; if needed, justify per §26) | N/A |
| Services & Jobs | `EventPublisher` (post-commit) + `RetryExecutor` + `CircuitBreaker` + `CancelToken` + `ProgressCallback` | Constructor injection by Lifecycle composition |
| Communication | Event schemas (for SSE wire mapping) + `RetryExecutor` (transient HTTP) + `CircuitBreaker` (server unavailable) | Constructor injection |
| UI | `EventSubscriber` (via Gateway) + `MainThreadDispatcher` (concrete Qt adapter in UI) + `ProgressCallback` (wrapped via marshaller) | Constructor injection by UI compose |
| Logging & Diagnostics | `EventSubscriber` (operational events) + emits via `EventPublisher` only via approved adapter | Constructor injection |
| Lifecycle | `start()` / `stop()` Protocols; constructs primitive instances | Composition root |

### 4.7 Forbidden in package decisions

- ❌ Adding new primitives to `utils/`.
- ❌ Placing primitives inside a vertical layer.
- ❌ Splitting primitives across multiple packages without explicit ownership boundary.
- ❌ Creating a `core/` or `common/` package to dump primitives.

### 4.8 Acceptance for documentation location

- [ ] Target package `Code/shared_primitives/` documented (this section).
- [ ] CI grep: no new files added to `utils/` in primitive-related commits.
- [ ] CI grep: no new files added under `layers/`.
- [ ] AST analysis: each existing layer imports primitives from `shared_primitives/` only — never from `utils/event_bus`, `utils/circuit_breaker`, etc., except via `shared_primitives/compatibility/` shims during migration.

---

## 5. Future Package / Module Layout

> **Cross-references**: architecture §5 (Eventing primitive) + §11 (Reliability primitive) + Architecture Rules §2.2 (horizontal foundations).

### 5.1 Top-level package tree (target shape)

```
Code/shared_primitives/                # New top-level package (sibling of modules/, server/, ui/, utils/, lifecycle/, logging_diagnostics/)
├── __init__.py                              # Public exports only (Protocol surface; concrete classes via factories)
├── events/
│   ├── __init__.py
│   ├── event_envelope.py                    # EventEnvelope frozen dataclass (per §6)
│   ├── event_types.py                       # Closed-list event_name + payload schema unions (per §6 + §7)
│   ├── event_schema.py                      # Schema validation utilities + version contract
│   ├── event_registry.py                    # Closed-list registry of all approved events (per §7)
│   ├── event_publisher.py                   # EventPublisher Protocol (per §8)
│   ├── event_subscriber.py                  # EventSubscriber Protocol + Subscription handle (per §8)
│   ├── event_bus.py                         # In-process EventBus implementation (injected; not module-global) (per §9)
│   ├── event_ids.py                         # Event ID generator (UUID4 hex) (per §20)
│   ├── subscription.py                      # Subscription lifecycle dataclass + auto-release
│   ├── subscriber_registry.py               # WeakRef-based subscriber registry (preserves F-004 / F-11 / EVT-02)
│   ├── delivery_policy.py                   # Sync vs main-thread-marshalled vs background dispatch decision
│   ├── post_commit_events.py                # Post-commit hook integration (per §11)
│   └── compatibility_event_bus.py           # Migration shim re-exporting current utils/event_bus.py API (removal-gated per §22)
├── threading/
│   ├── __init__.py
│   ├── main_thread_dispatcher.py            # MainThreadDispatcher Protocol (per §12)
│   ├── ui_thread_marshal.py                 # Documentation of Qt-specific concrete adapter (lives in UI compose)
│   ├── worker_context.py                    # WorkerContext dataclass (correlation IDs + cancel token bound to worker)
│   ├── cancel_token.py                      # CancelToken Protocol (per §13)
│   ├── progress_callback.py                 # ProgressCallback Protocol + ProgressUpdate dataclass (per §14)
│   └── drain_policy.py                      # Documentation of bounded-drain shape (concrete in Lifecycle)
├── reliability/
│   ├── __init__.py
│   ├── failure_classifier.py                # FailureClassifier Protocol + FailureCategory enum (per §19; canonical per Architecture §13.1)
│   ├── retry_policy.py                      # RetryPolicy frozen dataclass (per §16)
│   ├── retry_executor.py                    # RetryExecutor concrete (per §15 + §16)
│   ├── timeout_policy.py                    # TimeoutPolicy frozen dataclass (per §18)
│   ├── circuit_breaker.py                   # CircuitBreaker concrete + state machine (per §17)
│   ├── breaker_registry.py                  # BreakerRegistry — closed-list registration (per §17)
│   ├── reliability_context.py               # ReliabilityContext bundle injected into operations
│   └── nested_retry_guard.py                # Tripwire to detect retry-inside-retry (per §15)
├── correlation/
│   ├── __init__.py
│   ├── correlation_id.py                    # correlation_id generator + Protocol (per §20)
│   ├── request_id.py                        # request_id generator
│   ├── event_id.py                          # event_id generator
│   ├── job_id.py                            # job_id generator
│   └── correlation_context.py               # CorrelationContext frozen dataclass (per §20)
├── contracts/
│   ├── __init__.py
│   ├── result.py                            # Generic Result[T, E] dataclass (success/failure variants)
│   ├── errors.py                            # Cross-cutting typed exception base classes
│   ├── lifecycle_hooks.py                   # start() / stop() Protocols (per §10 of Lifecycle blueprint integration)
│   └── typed_protocols.py                   # Re-exports of all primitive Protocols
└── compatibility/                            # Migration-only; removal-gate enforced (§22)
    ├── __init__.py
    ├── legacy_event_bus_adapter.py          # utils/event_bus.py compatibility (removal gate per §22)
    ├── legacy_circuit_breaker_adapter.py    # utils/circuit_breaker.py compatibility
    └── removal_gates.py                     # Per-shim removal-gate condition definitions
```

### 5.2 No `shared_primitives/file_safety/` sub-package — File Safety lives outside this package

Per §21 of this blueprint (Batch 19B reconciliation, FC-0002 — corrected scope):
- The Cross-Cutting Architecture (§1–§23 + §22.11 amendment) scopes `Code/shared_primitives/` to Eventing + Reliability + the supporting Protocol contracts authorized in §22.11 (threading / correlation / contracts / compatibility).
- **Decision (final)**: `Code/shared_primitives/file_safety/` is **NOT created** by this blueprint. The forbid stands.
- **`AtomicFileOps` is EXCLUDED** entirely. No `AtomicFileOps` Protocol exists anywhere (neither in `shared_primitives/`, nor in `utils/file_safety/`, nor in any layer). Atomic write / copy / move / SMB retry / orphan cleanup / upload staging workflow / export workflow / backup write mechanics are owned by their respective owning services (Services & Jobs / Database / Configuration), with retry policy from the Reliability primitive.
- **File Safety IS an approved Shared Foundation Horizontal contract** per Manifest §4.6 (closed by Batch 16) — but **narrowly scoped to path/name validation only** (sanitize + contain + safe-join + reserved-name + ADS/control-char + traversal rejection). It lives at **`Code/utils/file_safety/`** — a distinct Shared Foundation contract package, NOT a sub-package of `shared_primitives/`. Canonical `FileSafetyContract` Protocol authorized in §21.8 (path/name methods only — no atomic write methods).
- Concern → consumer mapping: path containment + filename sanitization + safe-path construction are **owned by File Safety contract** (`utils/file_safety/`). Atomic write / copy / move / upload staging orchestration / export workflow / backup mechanics are **owned by the owning service** (Services & Jobs / Database / Configuration). Reliability provides retry policy. File Safety is consumed by all of the above for path validation only. See §21.2 for the full table.

### 5.3 Per-package responsibility + allowed/forbidden imports

| Package | Responsibility | Allowed imports | Forbidden imports |
|---------|----------------|------------------|---------------------|
| `events/` | Event Envelope + Registry + Publisher/Subscriber Protocols + in-process EventBus | `dataclasses`, `enum`, `weakref`, `threading`, `queue`, internal `correlation/` | `from PyQt6` (UI implements Qt adapter); `from fastapi` / `uvicorn` (Communication owns transport); SQL / Repository imports (Database owns); BL function calls; raw `time.sleep` retry loops |
| `threading/` | Protocols for cross-thread + cancellation + progress | `threading`, `dataclasses`, internal `correlation/` | PyQt (UI implements concrete); raw widget access; QThread internals |
| `reliability/` | Retry / breaker / timeout / failure classification | `time`, `dataclasses`, `enum`, `threading` (locks), internal `correlation/` | HTTP / SSE; SQL; BL calls; widget access |
| `correlation/` | ID generators + CorrelationContext | `uuid`, `secrets`, `dataclasses` | All cross-layer imports — pure ID generation |
| `contracts/` | Common Result / errors / lifecycle Protocols | nothing layer-specific | Layer internals |
| `compatibility/` | Migration shims with removal gates | legacy modules being shimmed | NEW production code paths |

### 5.4 Naming conventions

- **Protocols** suffixed `Protocol` or descriptive (e.g., `EventPublisher`, `CancelToken`, `MainThreadDispatcher`).
- **Concrete adapters**: descriptive (e.g., `InProcessEventBus`, `RetryExecutor`, `WeakRefSubscriberRegistry`).
- **Dataclasses (frozen)**: descriptive (e.g., `EventEnvelope`, `RetryPolicy`, `CorrelationContext`, `ProgressUpdate`).
- **Registries**: suffix `Registry` (e.g., `EventRegistry`, `BreakerRegistry`).
- **Shims**: suffix `Shim` or `Adapter` in `compatibility/`.

### 5.5 File size discipline

Per Architecture Rules + previous blueprint pattern:
- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Each Protocol file ≤ 200 lines (Protocols are small by nature).

### 5.6 No new top-level packages

- `Code/shared_primitives/` is the only new top-level package proposed by this blueprint.
- No `core/`, `common/`, `framework/`, `infra/` packages.

### 5.7 Forbidden in module layout

- ❌ Adding new files to `utils/`.
- ❌ Adding files inside any vertical layer (`ui/`, `services/`, `database/`, etc.).
- ❌ Sub-packages that import from vertical layers (horizontal foundations rule).
- ❌ Sub-packages with > 5 public symbols.

### 5.8 Acceptance for module layout

- [ ] Target tree (§5.1) committed as part of this blueprint approval (no source code yet).
- [ ] Static check: zero new files in `utils/`.
- [ ] Static check: zero `from PyQt6` in `shared_primitives/events/*` + `shared_primitives/reliability/*` + `shared_primitives/correlation/*`.
- [ ] Static check: zero raw SQL in `shared_primitives/`.
- [ ] Static check: zero HTTP/SSE imports in `shared_primitives/`.
- [ ] Static check: every file ≤ 500 lines (warning) / ≤ 800 (failure).
- [ ] `compatibility/` exists only with removal-gate annotation.

---

## 6. Event Model Blueprint

> **هذا قِسم إِلزامي.** Cross-references: architecture §5 (Eventing primitive) + §6 (Event Types and Ownership) + §7 (Event-After-Commit Contract).

### 6.1 EventEnvelope dataclass

```
@dataclass(frozen=True)
class EventEnvelope:
    """Canonical envelope for every event published via Cross-Cutting Eventing.

    Closed-list standard fields. New fields require schema_version bump.
    Payload type validated against EventRegistry per event_name.
    """

    schema_version: int                       # = 1 for first impl
    event_name: str                            # Closed-list per EventRegistry (§7)
    event_id: str                              # UUID4 hex (32 chars lowercase) — per §20
    correlation_id: str | None                 # Cross-process chain ID — per §20
    causation_id: str | None                   # Optional: event that caused this event
    timestamp_utc: str                         # ISO 8601 UTC with milliseconds
    producer_layer: Literal['database', 'configuration', 'business_logic',
                            'services', 'communication', 'ui',
                            'logging', 'lifecycle', 'cross_cutting']
    scope: str | None                          # Workspace context (UI-side state per §20)
    user_hash: str | None                      # 16-hex per Logging future §16.8 (NEVER raw user)
    role: Literal['server', 'client', 'standalone'] | None
    payload: Mapping[str, object]              # Closed-shape per event_name (§7)
    delivery_policy: DeliveryPolicy            # Sync / main-thread / background (§9)
    idempotency_key: str | None                # For dedup (§5.11 architecture preserved)
    redaction_classification: Literal['safe', 'redacted', 'sensitive']  # Pre-classified
    payload_schema_version: int                # Per-event-type version (§7 versioning)
```

### 6.2 event_name closed list

Per architecture §6 + §7:
- All event names live in `EventRegistry` closed list (§7 of this blueprint).
- Format: `<area>.<subject>.<state>` (e.g., `cases.added`, `import.completed`, `circuit_breaker.opened`).
- Adding a new event name requires architecture amendment + Manifest update (if cross-layer).

### 6.3 event_id generation

Per architecture §5.11 (idempotency) + §20 of this blueprint:
- UUID4 hex (32 chars lowercase).
- Generated by `EventIds.new_event_id()` at publish time.
- Used for:
  - Idempotency dedup at subscriber side (cross-process re-delivery).
  - Logging cross-reference (every log line carries `event_id` for events).

### 6.4 correlation_id

Per architecture §20 + this blueprint §20:
- Inherited from `CorrelationContext` at publish time.
- If absent: equals `event_id` (single-event chain).
- Propagated cross-process via Communication SSE envelope.

### 6.5 causation_id

- Optional: when event B is a direct consequence of event A, B carries `causation_id = A.event_id`.
- Used for tracing event chains (e.g., `import.completed` causation = the user request `request_id`).
- First-impl: optional; populated by Application Services when context is clear.

### 6.6 timestamp_utc

- ISO 8601 UTC with milliseconds (e.g., `2026-05-08T12:34:56.789Z`).
- Generated at publish time.
- NOT the time of underlying domain change (which lives in payload if applicable).

### 6.7 producer_layer

- Closed-list literal identifying the layer that published.
- Used for observability + boundary checks (e.g., BL should rarely publish — flag in CI).

### 6.8 scope + user_hash + role

- **scope**: UI active workspace context (UI-side state per §5.5 corrected — NOT identity authority).
- **user_hash**: Logging-future-owned 16-hex per `LOG-SENT-05` per-install salt; NEVER raw user.
- **role**: process role.

### 6.9 payload (closed shape per event_name)

Per architecture §6 + §7:
- Each `event_name` has a typed payload schema declared in `EventRegistry`.
- Payload validates at publish time (fail-loud on mismatch — typed dataclass check).
- Allowed payload types:
  - Primitives (int, str, bool, float, None).
  - Closed-list enums.
  - Frozen dataclasses with closed-list fields (DTOs typed at boundary).
  - Tuple of the above.
- **Forbidden** payload types:
  - Raw `dict[str, Any]` — must be typed.
  - Database session / connection / cursor objects.
  - Repository instances.
  - PyQt widgets.
  - File handles.
  - Raw secrets (token, password, salt, private key, invite token).
  - Raw business field values when redaction classification != 'safe'.
  - Full import row data.
  - Raw exception traceback (use Logging's diagnostic_id reference instead).

### 6.10 delivery_policy

```
class DeliveryPolicy(Enum):
    SYNC_LOCAL = 'sync_local'                    # Synchronous in publisher's thread (NOT marshalled)
    MAIN_THREAD = 'main_thread'                  # Marshalled to main thread (UI safety)
    BACKGROUND = 'background'                    # Dispatched on background executor (long subscribers)
```

Per architecture §5 + §9:
- Default for UI subscribers: `MAIN_THREAD` (preserves F-01).
- Default for non-UI server subscribers: `SYNC_LOCAL`.
- `BACKGROUND` rare — only for explicitly-tagged slow subscribers.

### 6.11 idempotency_key

Per architecture §5.11:
- For events that may be delivered cross-process (replay scenarios) or re-delivered after failure recovery.
- Subscriber maintains a small recent-keys cache; second arrival of same key → no-op.
- Computed by publisher (often `event_id` itself; sometimes domain key like `case_id+version`).
- First-impl: every event sets `idempotency_key = event_id` (simplest; subscribers MAY override dedup logic).

### 6.12 redaction_classification

Per Logging future §11:
- `'safe'`: payload contains only IDs / counts / enums (e.g., `cases.added` with `{case_id, scope, version}`).
- `'redacted'`: payload contains user_hash or other tokenized fields; safe to log structurally but NOT to expose externally without further redaction.
- `'sensitive'`: payload contains business field values (rare; only when absolutely required); subscribers MUST treat as opaque and NOT log.

Most events are `'safe'`. Logging subscriber re-applies Redactor as defense in depth (per Logging future §11.7).

### 6.12.1 schema_version vs payload_schema_version

- **schema_version** (envelope-level): bumps on EventEnvelope structural change (adding/removing standard fields, changing field types).
- **payload_schema_version** (per-event-type): bumps when a specific `event_name`'s payload schema changes.
- Two-tier versioning allows envelope migration independent of per-event evolution.

### 6.13 Validation discipline

- `EventEnvelope` constructed via `EventPublisher.publish(event_name, payload, ...)` factory — never direct dataclass `__init__`.
- Factory:
  1. Validates `event_name` against `EventRegistry`.
  2. Validates `payload` shape against registered schema.
  3. Generates `event_id`.
  4. Inherits `correlation_id` / `scope` / `role` / `user_hash` from `CorrelationContext`.
  5. Sets `timestamp_utc`.
  6. Computes `idempotency_key` (default = event_id).
  7. Determines `delivery_policy` from registry.
  8. Returns immutable `EventEnvelope`.

### 6.14 Forbidden in event model

- ❌ Direct `EventEnvelope.__init__` outside the publisher factory.
- ❌ Raw `dict[str, Any]` payloads.
- ❌ Mutable payload (subscriber MUST NOT mutate envelope or payload).
- ❌ DB session / Repository / widget in payload.
- ❌ Secrets / raw business fields in `'safe'` payload.
- ❌ Adding standard fields without `schema_version` bump.
- ❌ Adding new `event_name` without registry update.

### 6.15 Acceptance for event model

- [ ] `EventEnvelope` committed at `shared_primitives/events/event_envelope.py`.
- [ ] Closed-list `event_name` enforced via `EventRegistry`.
- [ ] Payload shape validated at publish time (fail-loud on mismatch).
- [ ] Test: synthetic `event_name` not in registry → `UnknownEventError` raised at publish.
- [ ] Test: synthetic mismatched payload shape → `EventPayloadShapeError`.
- [ ] Test: envelope is immutable (frozen dataclass).
- [ ] AST guard: zero raw `dict` payload publishing.
- [ ] AST guard: zero DB session / widget / secret in payload (synthetic test).

---

## 7. Event Registry Blueprint

> **Cross-references**: architecture §6 (Event Types and Ownership) + Manifest §5 cross-layer invariants.

### 7.1 EventRegistry shape

**Location**: `shared_primitives/events/event_registry.py`.

```
class EventRegistry:
    """Closed-list registry of all approved events.

    Adding/removing/renaming an event requires architecture amendment + Manifest update.
    Registry is read-only at runtime; instantiated once at primitive bootstrap.
    """

    def __init__(self):
        self._definitions: dict[str, EventDefinition] = {}

    def register(self, definition: EventDefinition) -> None:
        if definition.event_name in self._definitions:
            raise DuplicateEventNameError(definition.event_name)
        self._definitions[definition.event_name] = definition

    def get(self, event_name: str) -> EventDefinition:
        if event_name not in self._definitions:
            raise UnknownEventError(event_name)
        return self._definitions[event_name]

    def all(self) -> tuple[EventDefinition, ...]:
        return tuple(self._definitions.values())
```

### 7.2 EventDefinition

```
@dataclass(frozen=True)
class EventDefinition:
    """Per-event-name metadata.

    Owner = layer that publishes (canonical owner; only this layer's code may publish).
    Consumers = layers that subscribe (informational; not enforced at publish).
    """

    event_name: str                                # Closed-list per §7.4
    payload_schema: type                           # Frozen dataclass type
    payload_schema_version: int                    # Bumps on payload shape change
    owner_layer: Literal['database', 'configuration', 'business_logic',
                          'services', 'communication', 'ui',
                          'logging', 'lifecycle', 'cross_cutting']
    consumer_layers: tuple[str, ...]               # Informational
    delivery_policy: DeliveryPolicy                # Default policy (subscriber MAY override per subscription)
    redaction_classification: Literal['safe', 'redacted', 'sensitive']
    is_committed_state: bool                       # If True: must publish post-commit (per §11)
    is_cross_process: bool                         # If True: Communication transports via SSE (per §10)
    deprecated_since: str | None                   # Version when deprecated; None = active
    replaced_by: str | None                        # New event_name if deprecated
```

### 7.3 Event ownership rules

Per architecture §6:
- **Single owner per event**: only the `owner_layer` is allowed to call `EventPublisher.publish(event_name, ...)` for events it owns. CI grep + AST guard enforces.
- **Consumers** are informational; any registered subscriber can subscribe.
- **Cross-layer events** (e.g., `cases.added` published by Database/Application Service) cite the canonical owner per Manifest.

### 7.4 First-impl event list (closed-list per architecture §6)

The following events are registered in first-impl. Any name change requires architecture amendment.

#### Cases (owner: Services & Jobs / Application Service via Database post-commit)
- `cases.added` — payload: `CasesAddedEvent(case_id, scope, version)`. Committed-state.
- `cases.updated` — payload: `CasesUpdatedEvent(case_id, scope, version, fields_changed: tuple[str, ...])`. Committed-state.
- `cases.restored` — payload: `CasesRestoredEvent(case_id, scope, version)`. Committed-state. Distinct from `cases.added` per UI §16.8.
- `cases.soft_deleted` — payload: `CasesSoftDeletedEvent(case_id, scope, deleted_at)`. Committed-state.
- `cases.purged` — payload: `CasesPurgedEvent(case_id_snapshot, purged_at)`. Committed-state. Audit row preserved.

#### Import (owner: Services & Jobs ImportApplicationService)
- `import.started` — `ImportStartedEvent(import_session_id, row_count_estimate)`. Pre-commit (informational).
- `import.completed` — `ImportCompletedEvent(import_session_id, inserted, updated, skipped, statuses_added, duration_ms, backup_path_token)`. Committed-state.
- `import.failed` — `ImportFailedEvent(import_session_id, error_class, redacted_error, backup_path_token)`. Post-rollback (no business state changed).
- `import.cancelled` — `ImportCancelledEvent(import_session_id)`. Post-rollback.

#### Export (owner: Services & Jobs ExportApplicationService)
- `export.started` — `ExportStartedEvent(export_id, kind, filter_summary)`.
- `export.completed` — `ExportCompletedEvent(export_id, output_path_token, row_count, duration_ms)`.
- `export.failed` — `ExportFailedEvent(export_id, error_class, redacted_error)`.
- `export.cancelled` — `ExportCancelledEvent(export_id)`.

#### Jobs (owner: Services & Jobs WorkerPool)
- `job.started` — `JobStartedEvent(job_id, kind, correlation_id)`.
- `job.progress` — `JobProgressEvent(job_id, units_done, total, message)`. NOT committed-state; high frequency.
- `job.completed` — `JobCompletedEvent(job_id, kind, duration_ms)`.
- `job.failed` — `JobFailedEvent(job_id, kind, error_class, redacted_error)`.
- `job.cancelled` — `JobCancelledEvent(job_id, kind, reason)`.

#### Notifications (owner: Services & Jobs NotificationCycleService — per Manifest §4.10)
- `notification.cycle.started` — `NotificationCycleStartedEvent(cycle_id)`.
- `notification.dispatch.completed` — `NotificationDispatchCompletedEvent(case_id, request_id)`.
- `notification.dispatch.failed` — `NotificationDispatchFailedEvent(case_id, request_id, error_class)`.
- `notification.display_requested` — `NotificationDisplayRequestedEvent(request_id, cases: tuple[CaseNotificationItem, ...], target_scope)`. **Cross-process** (per UI §14.8.B). Owner: Services & Jobs server-side `NotificationEventEmitter`.

#### Dead-letter (owner: Services & Jobs DeadLetterService)
- `dead_letter.added` — `DeadLetterAddedEvent(case_id, reason, retry_after)`.
- `dead_letter.delivered` — `DeadLetterDeliveredEvent(case_id)`.
- `dead_letter.retry_scheduled` — `DeadLetterRetryScheduledEvent(case_id, scheduled_at)`.

#### Settings (owner: Configuration & Identity)
- `settings.changed` — `SettingsChangedEvent(generation, key)`. Committed-state. Subscribers: UI (refresh view), Application Services (PolicyProvider downstream).

#### Token / auth (owner: Communication)
- `token.rotated` — `TokenRotatedEvent(rotation_reason, user_hash)`.

#### Communication state (owner: Communication ApiClient + EventStreamClient)
- `communication.connection.lost` — `CommunicationConnectionLostEvent(role, last_ok_at)`. Maps to current `RPC_DISABLED`.
- `communication.connection.restored` — `CommunicationConnectionRestoredEvent(role)`. Maps to current `RPC_ENABLED`.
- `communication.cert.mismatch` — `CommunicationCertMismatchEvent(expected_fingerprint_short, actual_fingerprint_short)`. Security event.

#### Full resync (owner: Communication)
- `full_resync_requested` — `FullResyncRequestedEvent(reason)`. Per Communication §15. Subscribers: UI (invalidate caches).

#### Database health (owner: Database)
- `db.health_degraded` — `DbHealthDegradedEvent(reason_class)`. Maps to current `DB_HEALTH_DEGRADED`.
- `db.health_restored` — `DbHealthRestoredEvent()`.

#### Audit (owner: Database — per Manifest §4.1)
- `audit.write_failed` — `AuditWriteFailedEvent(failure_count)`. Operational/observability event (per Architecture §6.6).
- `audit.write_succeeded` — `AuditWriteSucceededEvent()`. Operational/observability event (per Architecture §6.6).
- `audit_log.failure` — `AuditLogFailureEvent(failure_count: int, threshold: int)`. **Canonical alert event for Semantic A only** (audit-row write threshold per BUG-06 atomic latch) per Architecture §6.1 + §6.6 RCG-001 / F-006 reconciliation. Owner: **Database**. Maps to current `AUDIT_LOG_FAILURE` macro-style identifier. **Batch 19F semantic split**: previously this event also carried `stuck_folders` for orphan-reconciliation contexts; that semantic is now owned by `maintenance.orphan_reconciliation_failed` (separate event below) per Single-Owner Rule. The earlier Blueprint draft name `audit.alert_threshold_reached` is REMOVED.
- `audit.cleanup_skipped` — `AuditCleanupSkippedEvent(skip_count)`. Operational/observability event.
- `audit.cleanup_completed` — `AuditCleanupCompletedEvent()`. Operational/observability event.

#### Maintenance / orphan reconciliation (owner: Services & Jobs / MaintenanceService — Batch 19F semantic split)
- `maintenance.orphan_reconciliation_failed` — `MaintenanceOrphanReconciliationFailedEvent(stuck_folders: tuple[StuckFolderRef, ...], purge_run_id: str, phase: Literal['phase_a_dangling_folder', 'phase_b_dangling_row'])`. **Canonical alert event for Semantic B**: orphan reconciliation alert when `purge_deletions` Phase C reconciliation finds folders without DB rows (`phase_a_dangling_folder`: row purged but folder remains) OR DB rows without folders (`phase_b_dangling_row`: folder gone but row not yet purged) that could not be auto-cleaned. Owner: **Services & Jobs / MaintenanceService**. Single-Owner Rule: only Services publishes; Database does NOT publish this event. Replaces the previous overload of `audit_log.failure` for orphan contexts (Batch 19F reconciliation).

#### Change log (owner: Database storage + Communication orchestration — per Manifest §4.7)
- `change_log.invariant_violation` — `ChangeLogInvariantViolationEvent(violation_type)`. F-13 missing `monotonic_ts` mapped here.
- `change_log.delivery_failed` — `ChangeLogDeliveryFailedEvent(reason)`.
- `change_log.persistence_failed` — `ChangeLogPersistenceFailedEvent(reason)`.

#### Reliability (owner: Cross-Cutting Reliability primitive)
- `circuit_breaker.opened` — `CircuitBreakerOpenedEvent(name, prior_state, failure_count, threshold)`.
- `circuit_breaker.closed` — `CircuitBreakerClosedEvent(name)`.
- `circuit_breaker.half_open` — `CircuitBreakerHalfOpenEvent(name)`.
- `retry.attempt` — `RetryAttemptEvent(operation_name, attempt_number, backoff_ms, error_class)`. DEBUG by default.
- `retry.exhausted` — `RetryExhaustedEvent(operation_name, total_attempts, last_error_class)`.
- `retry.budget.exhausted` — `RetryBudgetExhaustedEvent(operation_name)`.
- `timeout.exhausted` — `TimeoutExhaustedEvent(operation_name, timeout_ms)`.
- `nested_retry.detected` — `NestedRetryDetectedEvent(outer_operation, inner_operation)`.
- `failure.classified.permanent` — `FailureClassifiedPermanentEvent(error_class, operation_name)`.
- `failure.classified.transient` — `FailureClassifiedTransientEvent(error_class, operation_name)`.

#### Backup / DR (owners per Manifest §4.14 — confirmed by Batch 16: backup primitives = Database; DR drill orchestration = Services & Jobs / MaintenanceService)
- `backup.created` — `BackupCreatedEvent(backup_path_token, size_bytes, created_at)`.
- `backup.failed` — `BackupFailedEvent(reason)`.
- `dr_drill.completed` — `DrDrillCompletedEvent(smoke_tests_passed, smoke_tests_failed, last_drill_at, bytes_copied)`.
- `dr_drill.failed` — `DrDrillFailedEvent(reason)`.
- `dr_drill.no_backup` — `DrDrillNoBackupEvent()`.
- `deletions.purged` — `DeletionsPurgedEvent(purged_count)`.

#### Lifecycle (owner: Lifecycle)
- `lifecycle.boot.started` — `LifecycleBootStartedEvent(role)`.
- `lifecycle.boot.completed` — `LifecycleBootCompletedEvent(role, total_duration_ms)`.
- `lifecycle.phase.started` — `LifecyclePhaseStartedEvent(phase, phase_number, role)`.
- `lifecycle.phase.completed` — `LifecyclePhaseCompletedEvent(phase, duration_ms)`.
- `lifecycle.phase.failed` — `LifecyclePhaseFailedEvent(phase, error_class, redacted_error, diagnostic_id)`.
- `lifecycle.shutdown.started` — `LifecycleShutdownStartedEvent(signal_received)`.
- `lifecycle.shutdown.phase.completed` — `LifecycleShutdownPhaseCompletedEvent(phase, duration_ms)`.
- `lifecycle.shutdown.completed` — `LifecycleShutdownCompletedEvent(total_duration_ms, exit_code)`.
- `lifecycle.shutdown.timeout` — `LifecycleShutdownTimeoutEvent(phase, timeout_ms)`.
- `lifecycle.readiness.changed` — `LifecycleReadinessChangedEvent(from_state, to_state, reason)`.
- `lifecycle.startup_failed` — `LifecycleStartupFailedEvent(phase, error_class, diagnostic_id)`.
- `lifecycle.signal.received` — `LifecycleSignalReceivedEvent(signal)`.
- `lifecycle.readiness_gate.rejected` — `LifecycleReadinessGateRejectedEvent(requested_path, current_state)`.

#### Security (owner: Communication / Identity / Configuration / Services per event)
- `security.auth.failed` — `SecurityAuthFailedEvent(ip, error_code)`. NEVER includes credential value.
- `security.authz.denied` — `SecurityAuthzDeniedEvent(user_hash, action_attempted)`.
- `security.token.rotated` — `SecurityTokenRotatedEvent(user_hash, rotation_reason)`.
- `security.token.revoked` — `SecurityTokenRevokedEvent(user_hash)`.
- `security.cert.mismatch` — `SecurityCertMismatchEvent(expected_fingerprint_short, actual_fingerprint_short)`.
- `security.pairing.failed` — `SecurityPairingFailedEvent(ip, failure_reason)`.
- `security.rate_limit.hit` — `SecurityRateLimitHitEvent(bucket_name, count)`.
- `security.body.too_large` — `SecurityBodyTooLargeEvent(content_length, limit)`.
- `security.path.traversal_rejected` — `SecurityPathTraversalRejectedEvent(attempted_path_pattern)`.
- `security.diagnostic.access_denied` — `SecurityDiagnosticAccessDeniedEvent()`.
- `security.admin.action` — `SecurityAdminActionEvent(user_hash, action, target_key)`.
- `security.suspicious_payload` — `SecuritySuspiciousPayloadEvent(payload_size, depth)`.
- `security.token.refresh.exhausted` — `SecurityTokenRefreshExhaustedEvent(user_hash, attempt_count)`.

#### Eventing observability (owner: Cross-Cutting Eventing self)
- `eventing.subscriber.failed` — `EventingSubscriberFailedEvent(subscriber_id, original_event_id, error_class)`.
- `eventing.slow_subscriber` — `EventingSlowSubscriberEvent(subscriber_id, event_name, duration_ms)`.
- `metrics.snapshot.failed` — `MetricsSnapshotFailedEvent(metric_name, error_class)`.

#### Communication SSE (owner: Communication)
- `communication.non_loopback_http_attempt` — `CommunicationNonLoopbackHttpAttemptEvent(host, port, redacted_stack)`. DIAG-HTTPS tracer per Manifest §4.15.

### 7.4.1 Canonical symbolic-constants module (`EventNames`) — Batch 19D / FC-0005

> **Authoritative for FC-0005 reconciliation.** §3.3 forbids raw event-name string literals at publisher / subscriber call sites. This sub-section authorizes the canonical symbolic-constants module that every publisher and subscriber MUST import from. The string literal for each event_name appears in **exactly one place**: as the value of a constant in `event_names.py`. All other code references the constant.

**Location**: `Code/shared_primitives/events/event_names.py`.

**Shape**: a single `EventNames` class with class-level `UPPER_SNAKE_CASE` string constants. One constant per closed-list event_name in §7.4. Adding / removing / renaming a constant requires architecture amendment + Manifest update (same gate as the registry itself, since the constants ARE the registry's name surface).

```python
# Code/shared_primitives/events/event_names.py — Batch 19D authoritative
"""Closed-list event-name constants.

Adding / removing / renaming any constant requires architecture amendment
+ Manifest update + EventDefinition entry in event_registry.py.

This module is THE only place in the codebase where the raw event-name
string literals appear. Every publisher and every subscriber imports
EventNames and references the constant; the static check at
`tests/static/primitives/test_no_raw_event_strings.py` enforces this.
"""


class EventNames:
    # ---- Cases (owner: Services & Jobs / Application Service via Database post-commit) ----
    CASES_ADDED = 'cases.added'
    CASES_UPDATED = 'cases.updated'
    CASES_RESTORED = 'cases.restored'
    CASES_SOFT_DELETED = 'cases.soft_deleted'
    CASES_PURGED = 'cases.purged'

    # ---- Import (owner: Services & Jobs ImportApplicationService) ----
    IMPORT_STARTED = 'import.started'
    IMPORT_COMPLETED = 'import.completed'
    IMPORT_FAILED = 'import.failed'
    IMPORT_CANCELLED = 'import.cancelled'

    # ---- Export (owner: Services & Jobs ExportApplicationService) ----
    EXPORT_STARTED = 'export.started'
    EXPORT_COMPLETED = 'export.completed'
    EXPORT_FAILED = 'export.failed'
    EXPORT_CANCELLED = 'export.cancelled'

    # ---- Jobs (owner: Services & Jobs WorkerPool) ----
    JOB_STARTED = 'job.started'
    JOB_PROGRESS = 'job.progress'
    JOB_COMPLETED = 'job.completed'
    JOB_FAILED = 'job.failed'
    JOB_CANCELLED = 'job.cancelled'

    # ---- Notifications (owner: Services & Jobs NotificationCycleService) ----
    NOTIFICATION_CYCLE_STARTED = 'notification.cycle.started'
    NOTIFICATION_DISPATCH_COMPLETED = 'notification.dispatch.completed'
    NOTIFICATION_DISPATCH_FAILED = 'notification.dispatch.failed'
    NOTIFICATION_DISPLAY_REQUESTED = 'notification.display_requested'

    # ---- Lifecycle (owner: Lifecycle) ----
    LIFECYCLE_BOOT_STARTED = 'lifecycle.boot.started'
    LIFECYCLE_PHASE_STARTED = 'lifecycle.phase.started'
    LIFECYCLE_PHASE_COMPLETED = 'lifecycle.phase.completed'
    LIFECYCLE_PHASE_FAILED = 'lifecycle.phase.failed'
    LIFECYCLE_READINESS_CHANGED = 'lifecycle.readiness.changed'
    LIFECYCLE_READINESS_GATE_REJECTED = 'lifecycle.readiness_gate.rejected'
    LIFECYCLE_SHUTDOWN_STARTED = 'lifecycle.shutdown.started'
    LIFECYCLE_SHUTDOWN_PHASE_COMPLETED = 'lifecycle.shutdown.phase.completed'
    LIFECYCLE_SHUTDOWN_COMPLETED = 'lifecycle.shutdown.completed'
    LIFECYCLE_SHUTDOWN_TIMEOUT = 'lifecycle.shutdown.timeout'
    LIFECYCLE_COMPONENT_START = 'lifecycle.component.start'
    LIFECYCLE_COMPONENT_STOP = 'lifecycle.component.stop'
    LIFECYCLE_COMPONENT_FAILED = 'lifecycle.component.failed'
    LIFECYCLE_SIGNAL_RECEIVED = 'lifecycle.signal.received'

    # ---- DR drill (owner: Services & Jobs / MaintenanceService per Manifest §4.14) ----
    DR_DRILL_COMPLETED = 'dr_drill.completed'
    DR_DRILL_FAILED = 'dr_drill.failed'
    DR_DRILL_NO_BACKUP = 'dr_drill.no_backup'

    # ---- Database / audit / health (owner: Database) ----
    AUDIT_LOG_FAILURE = 'audit_log.failure'   # Semantic A: BUG-06 atomic-latch audit-write threshold (Database publishes); payload: failure_count, threshold
    DB_HEALTH_DEGRADED = 'db.health_degraded'
    DB_HEALTH_RESTORED = 'db.health_restored'

    # ---- Maintenance / orphan reconciliation (owner: Services & Jobs / MaintenanceService — Batch 19F split) ----
    MAINTENANCE_ORPHAN_RECONCILIATION_FAILED = 'maintenance.orphan_reconciliation_failed'   # Semantic B: Phase C orphan reconciliation alert (Services publishes); payload: stuck_folders, purge_run_id, phase

    # ---- Configuration / settings ----
    SETTINGS_CHANGED = 'settings.changed'
    TOKEN_ROTATED = 'token.rotated'

    # ---- Communication ----
    # Note (Batch 19H clarification): COMMUNICATION_CONNECTION_LOST/RESTORED below are the canonical future
    # names that REPLACE the current-code legacy uppercase 'RPC_DISABLED' / 'RPC_ENABLED'. Per §7.4 line 817-818,
    # `communication.connection.lost` "Maps to current RPC_DISABLED" and `communication.connection.restored`
    # "Maps to current RPC_ENABLED". UI blueprint subscribers MUST use these constants — never raw 'RPC_DISABLED'
    # / 'RPC_ENABLED' string literals at subscribe/publish call sites (per §3.3 + §7.4.1 closed allow-list).
    COMMUNICATION_CONNECTION_LOST = 'communication.connection.lost'           # replaces legacy 'RPC_DISABLED'
    COMMUNICATION_CONNECTION_RESTORED = 'communication.connection.restored'   # replaces legacy 'RPC_ENABLED'
    COMMUNICATION_NON_LOOPBACK_HTTP_ATTEMPT = 'communication.non_loopback_http_attempt'

    # ---- Reliability observability ----
    RETRY_ATTEMPT = 'retry.attempt'
    RETRY_EXHAUSTED = 'retry.exhausted'
    RETRY_BUDGET_EXHAUSTED = 'retry.budget.exhausted'
    NESTED_RETRY_DETECTED = 'nested_retry.detected'
    TIMEOUT_EXHAUSTED = 'timeout.exhausted'
    CIRCUIT_BREAKER_OPENED = 'circuit_breaker.opened'
    CIRCUIT_BREAKER_CLOSED = 'circuit_breaker.closed'
    CIRCUIT_BREAKER_HALF_OPEN = 'circuit_breaker.half_open'
    FAILURE_CLASSIFIED_PERMANENT = 'failure.classified.permanent'
    FAILURE_CLASSIFIED_TRANSIENT = 'failure.classified.transient'

    # ---- Eventing observability ----
    EVENTING_SUBSCRIBER_FAILED = 'eventing.subscriber.failed'
    EVENTING_SLOW_SUBSCRIBER = 'eventing.slow_subscriber'
    METRICS_SNAPSHOT_FAILED = 'metrics.snapshot.failed'

    # ---- Backup / cleanup ----
    BACKUP_CREATED = 'backup.created'
    BACKUP_FAILED = 'backup.failed'
    DELETIONS_PURGED = 'deletions.purged'

    # ---- Heartbeat / change-log (per Manifest §4.3) ----
    HEARTBEAT_TRIGGERED = 'heartbeat.triggered'
    FULL_RESYNC_REQUESTED = 'full_resync_requested'
```

**Usage at publishers**:

```python
from shared_primitives.events import EventNames

event_publisher.publish(
    event_name=EventNames.CASES_ADDED,
    payload=CasesAddedEvent(case_id=..., scope=..., version=...),
)
```

**Usage at subscribers**:

```python
from shared_primitives.events import EventNames

self._sub_completed = self._events.subscribe(
    event_descriptors=(EventNames.DR_DRILL_COMPLETED,),
    handler=self._on_completed,
    owner=self,
)
```

**Usage at registry (only place that pairs the constant with the EventDefinition)**:

```python
# Code/shared_primitives/events/event_registry.py
from shared_primitives.events.event_names import EventNames

CASES_ADDED_DEF = EventDefinition(
    event_name=EventNames.CASES_ADDED,
    payload_schema=CasesAddedEvent,
    payload_schema_version=1,
    owner_layer='services',
    consumer_layers=('ui', 'logging'),
    delivery_policy=DeliveryPolicy.SYNC_MAIN_THREAD,
    redaction_classification='safe',
    is_committed_state=True,
    is_cross_process=True,
    deprecated_since=None,
    replaced_by=None,
)
# ... one EventDefinition per EventNames constant.
```

**Static-check enforcement** (closed allow-list — tightened post-Batch 19D review):

The raw event-name string literal for each closed-list event name appears in **exactly one place**: as the value of an `EventNames` constant in `event_names.py`. Every other module — including `event_registry.py` — references `EventNames.X` instead of repeating the literal.

**Allow-list (closed)**: raw event-name literals matching the closed-list pattern are permitted ONLY in:
- `Code/shared_primitives/events/event_names.py` — the canonical home.
- `Code/shared_primitives/events/compatibility/legacy_event_bus_adapter.py` — legacy translation path (removal-gated per §22; required during migration to translate legacy raw-string `event_bus.publish('cases.added')` calls into the new typed Eventing primitive).

**`event_registry.py` is NOT on the allow-list.** It must reference `EventNames.X` when constructing `EventDefinition` instances:

```python
# Code/shared_primitives/events/event_registry.py — Batch 19D authoritative
from shared_primitives.events.event_names import EventNames

CASES_ADDED_DEF = EventDefinition(
    event_name=EventNames.CASES_ADDED,   # ✅ canonical — references constant
    payload_schema=CasesAddedEvent,
    ...
)

# ❌ FORBIDDEN — raw literal inside registry:
# CASES_ADDED_DEF = EventDefinition(
#     event_name='cases.added',   # forbidden by §3.3 + this section's allow-list
#     ...
# )
```

**Two CI tests enforce the allow-list** — both build-blocking, both per architecture §10 forbidden-patterns discipline:

1. `tests/static/primitives/test_no_raw_event_strings.py`:
   - **Regex grep** across `Code/**/*.py` (excluding ONLY the 2 allow-listed files above) for string literals matching the closed-list event-name pattern (e.g., `'cases.added'`, `'lifecycle.readiness_gate.rejected'`). Any match outside the allow-list fails CI.
   - **AST guard**: any `publish(...)` / `publish_after_commit(...)` / `subscribe(...)` call whose `event_name=` / `event_descriptors=` / first positional argument is a `Constant(str)` AST node fails CI. The argument MUST be an `Attribute` node referencing `EventNames.<CONSTANT>`.

2. `tests/static/primitives/test_event_registry_uses_event_names_constants.py`:
   - **AST guard targeted at `event_registry.py`**: any `EventDefinition(...)` call whose `event_name=` argument is a `Constant(str)` AST node fails CI. The argument MUST be an `Attribute` node referencing `EventNames.<CONSTANT>`. This test exists because `event_registry.py` is the most-tempting place for an implementer to "just put the literal here" — the targeted test prevents that drift even if the broader regex ever loosens.

**Forbidden in canonical-constants pattern** (post-19D-review tightening):
- ❌ Defining the same event name as a constant in any module other than `event_names.py` (would create a divergent source of truth).
- ❌ Using a string literal at publisher / subscriber call sites instead of `EventNames.X` (FC-0005 violation).
- ❌ Using a string literal inside `event_registry.py` when constructing `EventDefinition` (would defeat the single-source-of-truth invariant). The registry MUST reference `EventNames.X`.
- ❌ Adding any module to the allow-list beyond the 2 above (`event_names.py` + `compatibility/legacy_event_bus_adapter.py`) without an explicit architecture amendment + Manifest update.
- ❌ Constructing `EventNames` constant values from variables / f-strings / concatenation (closed-list discipline requires every constant to be a literal assignment).
- ❌ `EventNames` constants outside the closed list in §7.4 (any new constant requires §7.4 entry + EventDefinition + architecture amendment).

**Note on log-record taxonomy**: Logging primitive's `LogRecord.event_name` field carries a string identifying the log-record kind (often the same string as the corresponding Eventing event_name when the log line documents an event). Where the log-record name mirrors an Eventing event, the same `EventNames.X` constant SHOULD be used at the log-emit call site for consistency. Log-record-only names that have no Eventing counterpart (e.g., `'logging.serialize.failed'`, `'sentry.init.partial_state_warning'`) live in a Logging-owned constants module per Logging blueprint conventions; that is outside §7's scope.

### 7.5 Backward compatibility policy

- Adding a new field to a payload schema → bump `payload_schema_version`; subscribers that consume the old field continue working.
- Removing a field → deprecation cycle: `deprecated_since` field set; `replaced_by` points to new event if applicable.
- Renaming an event_name → register both names; old emits warning; old removed after 1 release cycle.

### 7.6 Deprecation policy

Per architecture §6:
- Deprecated event registered with `deprecated_since` field.
- Logging subscriber emits WARNING when deprecated event published or subscribed.
- Removed after 1 release cycle visibility window.

### 7.7 Forbidden in event registry

- ❌ Free-form event names outside registry.
- ❌ Two events with same name + different payload schemas (impossible — registry enforces uniqueness).
- ❌ Adding event without owner_layer.
- ❌ Subscriber subscribing to event not in registry.
- ❌ Publisher publishing event not in registry.

### 7.8 Acceptance for event registry

- [ ] `EventRegistry` + `EventDefinition` committed.
- [ ] First-impl event list (§7.4) registered as closed-list.
- [ ] Test: synthetic free-form `event_name` → `UnknownEventError` at publish.
- [ ] Test: synthetic duplicate registration → `DuplicateEventNameError`.
- [ ] Test: each event in §7.4 has registered payload schema.
- [ ] Static check: zero raw event-name strings outside registry (CI grep per §23).
- [ ] Test: deprecated event publishes WARNING.

---

## 8. Event Publisher / Subscriber Blueprint

> **Cross-references**: architecture §5 + §9 + §10. Preserves F-001 + F-003 + F-004 + F-11 + EVT-02.

### 8.1 EventPublisher Protocol

**Location**: `shared_primitives/events/event_publisher.py`.

```
class EventPublisher(Protocol):
    """Publishes events through the in-process EventBus.

    Constructed by Lifecycle composition root and injected into producer layers
    (Services Application Services, Communication, Database via post-commit hook,
    Lifecycle, Reliability primitive, Configuration, Logging-via-approved-adapter).
    """

    def publish(
        self,
        event_name: str,
        payload: object,                             # Typed dataclass per registry
        correlation_context: CorrelationContext | None = None,
        causation_id: str | None = None,
    ) -> None: ...

    def publish_after_commit(
        self,
        event_name: str,
        payload: object,
        commit_hook: CommitHook,                     # From Database transaction context
        correlation_context: CorrelationContext | None = None,
        causation_id: str | None = None,
    ) -> None: ...

    def close(self) -> None: ...                     # Drain pending subscribers + release
```

### 8.2 EventSubscriber Protocol + Subscription handle

**Location**: `shared_primitives/events/event_subscriber.py`.

```
class EventSubscriber(Protocol):
    """Subscribes to events from the in-process EventBus.

    Constructed by Lifecycle composition root and injected into consumer layers
    (UI screens via Gateway, Logging operational subscribers, Application Services
    that consume events, Communication for SSE re-publication on client side).
    """

    def subscribe(
        self,
        event_descriptors: tuple[str, ...],          # Closed-list event_names
        handler: SubscriberHandler,
        owner: object | None = None,                 # WeakRef-based owner tracking (F-004 / F-11)
        delivery_policy: DeliveryPolicy | None = None,  # Override registry default
    ) -> Subscription: ...
```

```
@dataclass
class Subscription:
    """Subscription handle.

    Auto-released when owner is garbage-collected (WeakRef cleanup per F-11).
    Explicit release() supported for tests + non-WeakRef-eligible callers.
    """

    descriptors: tuple[str, ...]
    owner_id: int
    release: Callable[[], None]                       # Idempotent
```

### 8.3 SubscriberHandler

```
SubscriberHandler = Callable[[EventEnvelope], None]
```

Per architecture §10 + current invariant:
- **Lambda subscribers REJECTED** (preserves current `event_bus.py` behavior + Manifest §6).
- **Local function subscribers WARNED** (preserves F-004).
- **Bound method of local class WARNED** (preserves EVT-02).
- Strong-ref enforced via the owner WeakRef (F-004).

### 8.4 Unsubscribe behavior

Per architecture §5 + UI §20.10:
- WeakRef-based: when owner is garbage-collected, subscription auto-releases.
- Explicit `subscription.release()` is idempotent (second call no-op).
- BaseWindow tracks subscriptions; `closeEvent` invokes release on each.

### 8.5 SubscriberRegistry

**Location**: `shared_primitives/events/subscriber_registry.py`.

```
class SubscriberRegistry:
    """WeakRef-tracked subscriptions per owner.

    Preserves F-004 (strong-ref handlers) + F-11 (identity-based cleanup) +
    EVT-02 (bound-method-of-local-class warning) + lambda rejection.
    """

    def __init__(self, structured_logger: Logger):
        self._lock = threading.Lock()
        self._by_event: dict[str, list[WeakSubscriberRef]] = {}

    def add(self, descriptor, handler, owner) -> Subscription: ...
    def remove(self, owner_id: int) -> None: ...
    def for_event(self, event_name: str) -> tuple[WeakSubscriberRef, ...]: ...
```

### 8.6 Synchronous vs main-thread-marshalled vs background dispatch

Per architecture §5 + §9:
- **Default**: synchronous local dispatch (subscribers invoked before publish() returns).
- **Main-thread-marshalled**: subscribers with UI ownership (per `delivery_policy = MAIN_THREAD`); `MainThreadDispatcher` (per §12) schedules onto Qt main thread; publish() returns immediately.
- **Background**: rare; only for explicitly slow subscribers (e.g., heavy computation that should not block publisher).

### 8.7 Ordering rules

- Within a single `publish()` call: subscribers invoked in registration order.
- For main-thread-marshalled: order preserved per FIFO queue.
- Across multiple publish() calls: ordering depends on publisher thread — not guaranteed.

### 8.8 Failure isolation (architecture §9)

Per architecture §9 + §3.4 of this blueprint:
- Each subscriber dispatch wrapped in try/except.
- Exception → `eventing.subscriber.failed` event published + ERROR log via Logging.
- Other subscribers continue.
- Publisher returns normally (does NOT raise).

### 8.9 Duplicate event handling + idempotency

Per architecture §5.11 + §6.11:
- Each `EventEnvelope` carries `event_id` + `idempotency_key`.
- Subscriber MAY maintain recent-keys cache for dedup (cross-process re-delivery scenarios).
- First-impl: per-subscription dedup optional; cross-process subscribers (e.g., NotificationDisplayCoordinator per UI §15.5) MUST dedup by `request_id`.

### 8.10 Backpressure

- Synchronous dispatch: publisher waits for all subscribers (slow subscriber → slow publisher); WARN logged at >100 ms (`eventing.slow_subscriber` event per §7.4).
- Main-thread-marshalled dispatch: queue bounded (e.g., 1000 events); overflow → drop oldest + WARN log.
- Background dispatch: bounded executor; overflow same policy.

### 8.11 Shutdown behavior

Per Lifecycle §22 + architecture §5:
- `EventPublisher.close()` invoked at shutdown.
- Drains pending main-thread / background dispatch (bounded timeout).
- New publish() calls after close → silent drop with DEBUG log (subscribers may already be gone).

### 8.12 Publisher must not crash

Per architecture §10 + §3.4:
- Publisher's `publish()` MUST NOT raise on subscriber failure.
- Internal errors (registry lookup miss, schema validation) MAY raise typed `PublishError` (caller bug; not a subscriber issue).

### 8.13 No raw `event_bus.publish('STRING')`

Per architecture §10 + Manifest §6:
- Publishers reference symbolic `event_name` constants from registry.
- AST + grep CI enforces zero raw string event names.

### 8.14 Widgets do NOT publish directly

Per Manifest §6 anti-pattern + UI future §20.4:
- UI widgets MUST NOT call `EventPublisher.publish(...)` directly.
- UI publishes via shell / actions modules using injected publisher (rare; UI mostly subscribes).

### 8.15 Application Services post-commit publication

Per Database future post-commit hook + architecture §7:
- Application Services use `publish_after_commit(...)` for committed-state events.
- Publisher receives `commit_hook` from Database transaction context.
- On commit success: event published to subscribers.
- On rollback: event NOT published (no phantom events).

### 8.16 Forbidden in publisher / subscriber

- ❌ Lambda subscriber registration.
- ❌ Raw event-name string in publish.
- ❌ Widget direct publish.
- ❌ Subscriber raising propagating to publisher.
- ❌ Mutating envelope inside subscriber.
- ❌ Publishing committed-state event before commit.
- ❌ Publishing event not in registry.
- ❌ Publisher accessing DB session / Repository.

### 8.17 Acceptance for publisher / subscriber

- [ ] `EventPublisher` + `EventSubscriber` Protocols committed.
- [ ] `SubscriberRegistry` with WeakRef cleanup (F-004 + F-11) preserved.
- [ ] Test: lambda subscriber rejected at registration.
- [ ] Test: local-function subscriber WARN logged (F-004).
- [ ] Test: bound-method-of-local-class WARN logged (EVT-02).
- [ ] Test: subscriber exception → other subscribers still invoked + `eventing.subscriber.failed` event emitted.
- [ ] Test: subscriber slower than 100 ms → `eventing.slow_subscriber` WARN.
- [ ] Test: post-commit publication on TX rollback → event NOT published (no phantom).
- [ ] Test: synchronous dispatch invokes subscribers in registration order.
- [ ] Test: main-thread dispatch invokes on UI thread regardless of publisher thread.
- [ ] Test: WeakRef auto-release when owner garbage-collected.
- [ ] Test: explicit `subscription.release()` is idempotent.

---

## 9. In-Process Event Bus Blueprint

> **Cross-references**: architecture §5 + §8. Local in-process event delivery; no module-global authority.

### 9.1 InProcessEventBus shape

**Location**: `shared_primitives/events/event_bus.py`.

```
class InProcessEventBus:
    """In-process EventBus.

    Constructed by Lifecycle composition root (per Lifecycle Phase 4).
    Injected into producer + consumer layers.
    NOT a module-level global — single instance per LifecycleHandle.
    """

    def __init__(
        self,
        registry: EventRegistry,
        subscriber_registry: SubscriberRegistry,
        main_thread_dispatcher: MainThreadDispatcher | None,   # None in server mode
        background_executor: ThreadPoolExecutor | None,        # Optional
        structured_logger: Logger,
    ):
        self._registry = registry
        self._subs = subscriber_registry
        self._main_dispatcher = main_thread_dispatcher
        self._background = background_executor
        self._logger = structured_logger
        self._closed = False

    def publish(self, envelope: EventEnvelope) -> None:
        if self._closed:
            self._logger.debug('eventing.publish_after_close', extra={'event_name': envelope.event_name})
            return
        # 1. Lookup subscribers
        subscribers = self._subs.for_event(envelope.event_name)
        # 2. Dispatch per delivery_policy with failure isolation
        for sub in subscribers:
            self._dispatch(sub, envelope)

    def close(self) -> None:
        self._closed = True
        # Drain pending main-thread / background dispatch
        ...

    def _dispatch(self, sub: WeakSubscriberRef, envelope: EventEnvelope) -> None:
        owner = sub.owner_ref()
        if owner is None:
            # Owner GC'd; cleanup
            self._subs.remove_dead(sub)
            return
        handler = sub.handler

        if envelope.delivery_policy == DeliveryPolicy.SYNC_LOCAL:
            self._dispatch_sync(handler, envelope, sub)
        elif envelope.delivery_policy == DeliveryPolicy.MAIN_THREAD:
            self._dispatch_main_thread(handler, envelope, sub)
        elif envelope.delivery_policy == DeliveryPolicy.BACKGROUND:
            self._dispatch_background(handler, envelope, sub)

    def _dispatch_sync(self, handler, envelope, sub):
        start = time.monotonic()
        try:
            handler(envelope)
        except Exception as e:
            self._publish_subscriber_failed(sub, envelope, e)
        finally:
            duration_ms = int((time.monotonic() - start) * 1000)
            if duration_ms > 100:
                self._publish_slow_subscriber(sub, envelope, duration_ms)

    def _dispatch_main_thread(self, handler, envelope, sub):
        # MainThreadDispatcher schedules onto Qt main thread
        self._main_dispatcher.invoke(lambda: self._dispatch_sync(handler, envelope, sub))

    def _dispatch_background(self, handler, envelope, sub):
        self._background.submit(lambda: self._dispatch_sync(handler, envelope, sub))
```

### 9.2 Type validation

Per architecture §6:
- `publish()` accepts pre-built `EventEnvelope` (validated by `EventPublisher.publish()` factory).
- `EventBus._dispatch` does NOT re-validate; trusts envelope construction.

### 9.3 Subscriber lifecycle

Per §8.4 + architecture §5:
- WeakRef-based: dead subscribers removed lazily during dispatch.
- Active GC sweep optional (no immediate need; lazy cleanup acceptable).

### 9.4 Delivery strategy summary

| Policy | When used | Threading |
|--------|-----------|-----------|
| `SYNC_LOCAL` | Default for non-UI subscribers | Publisher's thread |
| `MAIN_THREAD` | UI subscribers (per `delivery_policy = MAIN_THREAD`) | Marshalled to Qt main thread via `MainThreadDispatcher` |
| `BACKGROUND` | Rare; explicitly slow subscribers | `ThreadPoolExecutor` |

### 9.5 Main-thread routing

Per §12 + architecture §5:
- `MainThreadDispatcher` Protocol injected at construction.
- In server mode: `MainThreadDispatcher` is `None` (no Qt event loop); `MAIN_THREAD` policy degraded to `SYNC_LOCAL` with WARN log (configuration mismatch).
- In client/standalone: Qt-specific concrete adapter implements Protocol.

### 9.6 Background subscriber routing

- `ThreadPoolExecutor` injected (small pool, e.g., 4 workers).
- Used only for explicitly-tagged slow subscribers.
- First-impl: not enabled by default; `BACKGROUND` policy raises `NotImplementedError` until enabled per Configuration.

### 9.7 Graceful shutdown

Per Lifecycle §22 + architecture §5:
- `close()` sets `_closed = True`.
- New `publish()` calls silently drop with DEBUG log.
- Pending main-thread / background dispatch drains within Lifecycle's bounded shutdown timeout.

### 9.8 Singleton vs injected instance

**Decision (final)**: **injected instance from Lifecycle composition root**, NOT module-global.

**Rationale**:
- Architecture Rules §7.1 forbids globals as authoritative state.
- Test isolation: each test constructs its own `InProcessEventBus` with fakes.
- Multi-process scenarios (e.g., test fixtures): independent instances.
- Compatibility shim (per §22) re-exports current `utils/event_bus.py` API but delegates internally to injected instance during migration.

**Rejected alternative**: module-global singleton — current pattern; perpetuates `_app` globals anti-pattern + makes testing harder.

### 9.9 Test fake bus

For tests:
- `FakeEventBus` records all published envelopes + invokes subscribers synchronously.
- Per-test instance; no global state pollution.

### 9.10 Compatibility bridge for old `utils/event_bus.py`

Per §22:
- `shared_primitives/events/compatibility_event_bus.py` re-exports current API:
  - `event_bus.publish(name, **payload)` accepting raw-string + dict (DEPRECATED).
  - `event_bus.subscribe(name, handler)` accepting raw-string (DEPRECATED).
- Internal: maps to typed `EventPublisher.publish` + `EventSubscriber.subscribe`.
- Removal gate: zero raw-string event publish/subscribe in production code.

### 9.11 No global authority

- Module-global `event_bus` instance forbidden in production code.
- Compatibility shim during migration only.

### 9.12 Forbidden in event bus

- ❌ Module-global `event_bus` instance in production code.
- ❌ Multiple `InProcessEventBus` instances per `LifecycleHandle` (singleton via composition).
- ❌ Direct `EventBus.publish` from a subscriber (re-publish forbidden — per Logging future §19.12).
- ❌ Subscriber subscribing during dispatch (race; subscribe at startup only).

### 9.13 Acceptance for event bus

- [ ] `InProcessEventBus` committed at `shared_primitives/events/event_bus.py`.
- [ ] Test: bus instance constructed via composition; no module global.
- [ ] Test: closed bus silently drops new publishes.
- [ ] Test: dead WeakRef subscribers cleaned up lazily.
- [ ] Test: shutdown drains pending main-thread dispatch.
- [ ] Compatibility bridge committed at `shared_primitives/events/compatibility_event_bus.py` with removal gate per §22.

---

## 10. Cross-Process Event Boundary Blueprint

> **Cross-references**: architecture §8 (Local vs Cross-Process Eventing) + Communication future §14 (SSE) + UI future §14.8 (notification topology) + §15 (full_resync).

### 10.1 Cross-Cutting defines schemas; Communication transports

Per architecture §8:
- Cross-Cutting **owns** event schemas (per `EventRegistry` §7).
- Cross-Cutting **owns** local in-process publication contract.
- Communication **owns** SSE transport + wire mapping.
- Communication maps approved events (those with `is_cross_process=True`) to SSE messages.

### 10.2 Communication maps approved events to SSE

Per Communication future §14:
- Communication's `EventStreamProducer` (server-side) subscribes to cross-process events on local bus.
- Serializes envelope to SSE-friendly JSON.
- Sends via HTTP/SSE stream to connected clients.

### 10.3 Communication does NOT invent raw schemas

Per architecture §8 + §10:
- Communication uses `EventRegistry` for typed payload validation.
- NO inline event schema definition in Communication code.
- AST: Communication imports `EventRegistry` + envelope types from `shared_primitives/events/`.

### 10.4 Cross-Cutting does NOT open sockets / routes / SSE streams

- Cross-Cutting Eventing has zero `from fastapi`, zero `uvicorn`, zero socket / network I/O.
- Static check: `shared_primitives/events/` zero HTTP/SSE imports (per §3.8 + §23.1).

### 10.5 UI receives events through Communication / EventStream adapter

Per UI future §20.2 + Communication future §19:
- Server-side: events published locally → Communication SSE producer → wire.
- Client-side: Communication's `EventStreamClient` receives SSE → re-publishes locally via injected `EventPublisher` → UI subscribers receive.
- UI subscribes via `gateway.subscribe_events(...)` (UI future §7.11) — NEVER directly to `EventStreamClient`.

### 10.6 Services publish events; Communication transports

Per architecture §8:
- Application Services publish via `EventPublisher.publish_after_commit(...)`.
- Bus dispatches to local subscribers (synchronously or main-thread).
- Communication's `EventStreamProducer` is one of the local subscribers — receives event + transports.

### 10.7 EventDefinition.is_cross_process flag

Per §7.2:
- Each `EventDefinition` declares `is_cross_process: bool`.
- Communication's `EventStreamProducer` filters by this flag — only cross-process events go on the wire.
- Local-only events (e.g., `lifecycle.phase.completed`) stay in-process.

### 10.8 Notification topology integration (UI §14.8.B)

Per UI future §14.8.B + §15:
- Server-side `NotificationCycleService` publishes `notification.display_requested` (cross_process=True).
- Communication SSE transports.
- Client UI subscriber (`NotificationDisplayCoordinator`) receives event via local bus (re-published by EventStreamClient).
- Client UI invokes local `NotificationDisplayAdapter`.
- Delivery confirmation reported back to server via `gateway.report_notification_delivery(...)` (UI future §15.5).

### 10.9 Full resync handling

Per Communication future §15 + UI future §22.10:
- Server publishes `full_resync_requested` event (cross_process=True).
- Communication delivers via SSE.
- Client subscribers (UI) invalidate caches + refetch state.

### 10.10 Forbidden in cross-process boundary

- ❌ Eventing implementing HTTP / SSE.
- ❌ Communication inventing raw event schemas outside registry.
- ❌ UI bypassing local event bus to consume SSE directly.
- ❌ Services & Jobs invoking SSE producer directly (publish event; producer subscribes).
- ❌ Server-side Application Services importing PyQt to dispatch notifications (cross_process events ONLY per UI §14.8.B).

### 10.11 Acceptance for cross-process boundary

- [ ] Test: `is_cross_process=True` events transported via SSE in distributed deployment.
- [ ] Test: `is_cross_process=False` events stay in-process.
- [ ] Test: Communication consumes `EventRegistry` for payload validation.
- [ ] Test: UI receives events via local bus (re-published from SSE) — never via direct HTTP polling.
- [ ] Test: notification cross-process flow per UI §14.8.B works end-to-end.
- [ ] Static check: zero HTTP/SSE imports in `shared_primitives/events/`.
- [ ] Static check: zero inline event schemas in `04_communication/`.

---

## 11. Post-Commit Event Discipline Blueprint

> **هذا قِسم إِلزامي.** Cross-references: architecture §7 (Event-After-Commit Contract) + Database future post-commit hook contract.

### 11.1 The contract

Per architecture §7:
- Events that represent **committed state changes** (e.g., `cases.added`, `cases.updated`, `cases.restored`, `cases.soft_deleted`, `cases.purged`, `import.completed`, `settings.changed`, `backup.created`, `audit.write_succeeded`, `dead_letter.added`) MUST publish AFTER DB transaction commit.
- Events that represent **operational state** (e.g., `lifecycle.phase.started`, `circuit_breaker.opened`, `retry.attempt`, `job.progress`) publish synchronously without commit dependency.
- Events that represent **failure / rollback** (e.g., `import.failed`, `cases.update_rolled_back`) publish AFTER rollback completes.

### 11.2 EventDefinition.is_committed_state flag

Per §7.2:
- Each event in registry declares `is_committed_state: bool`.
- AST + runtime guard: when `is_committed_state=True`, publish MUST go through `publish_after_commit(...)` with valid `commit_hook`.
- Direct `publish(...)` for committed-state event → `CommittedEventBypassError`.

### 11.3 Database post-commit hook contract (canonical per Database Architecture §12.1.2)

> **RCG-003 / F-012 reconciliation**: this section is now aligned with Database Architecture §12.1.2 + §12.1.2.1 legacy term mapping. The canonical hook name is `register_post_commit_hook(callback)` and the canonical attribute is `tx.commit_hook` — both surfaced by `TransactionContext` and owned by Database. Cross-Cutting Eventing **consumes** the hook; Cross-Cutting does NOT own transaction mechanics. The earlier draft term `register_post_write_hook(callable)` (in older revisions of the Database contract) is the **same contract** — it has been renamed to `register_post_commit_hook(callback)` in Database Architecture §12.1.2 to match the semantic requirement ("after transaction commits", not "after write call returns").

Per Database future Architecture §12.1.2 + Implementation Blueprint §6.5:

- `TransactionContext` exposes:
  - `register_post_commit_hook(callback: Callable[[], None]) -> None` — register a zero-arg callback that fires after the transaction commits and before `__exit__` returns.
  - `commit_hook` — property returning the same registration token as the method form, suitable for passing as the `commit_hook` argument to `publish_after_commit(...)` without an inline lambda.
- Hook ownership rules (canonical, per Database Architecture §12.1.2):
  - **Database owns** transaction lifecycle + the hook registration mechanism + invocation timing (post-commit, pre-`__exit__`).
  - **Cross-Cutting Eventing consumes** the hook to fire `publish_after_commit` events.
  - **Application Services register** event publication during the transaction; they do not invent their own hook mechanism.
  - **Cross-Cutting does NOT own** transaction mechanics, isolation level, BEGIN/COMMIT/ROLLBACK, or the connection pool.
- Callback failure semantics (per Cross-Cutting Architecture §7.5 + §7.10): commit-success means business state is durable. If a registered callback raises, Database logs `EVENTING_PUBLISH_AFTER_COMMIT_FAILED` (ERROR) via the injected Logging primitive and continues; **no rollback after commit**. The next callback in the registered list still fires.
- Application Services use the canonical hook as follows (note: `EventNames.CASES_ADDED` per §7.4.1 — never a raw string literal):
  ```
  from shared_primitives.events import EventNames

  with database_engine.transaction() as tx:
      tx.execute(...)  # business write
      event_publisher.publish_after_commit(
          event_name=EventNames.CASES_ADDED,
          payload=CasesAddedEvent(case_id=..., scope=..., version=...),
          commit_hook=tx.commit_hook,
      )
  # tx commits at __exit__; tx.commit_hook fires registered callbacks AFTER commit, BEFORE __exit__ returns.
```

**Canonical-name uniqueness** (CI-enforced per Database Blueprint §6.8): `register_post_write_hook` MUST NOT appear as an active method name in any future code path; it is preserved only as a legacy-reference annotation in RCG-003 Resolution Notes.

### 11.4 No event before DB commit for committed-state

- Application Service code that emits committed-state event without going through `publish_after_commit` → CI failure (AST analysis + runtime guard).
- Synchronous publish of `cases.added` inside a transaction body before `commit()` returns → forbidden.

### 11.5 Failed transaction MUST NOT emit success event

- `publish_after_commit` registers a hook on the transaction's commit list.
- On rollback: hook NOT invoked; event NOT published.
- On commit: hook invoked; event published.
- Atomicity: Database future guarantees hook invocation only post-commit.

### 11.6 Import completed event after atomic import commit

Per Services & Jobs future §11.15 + architecture §7:
- `ImportApplicationService.commit_import(...)` performs atomic transaction (CR-01 invariant).
- On commit success: publishes `import.completed` via `publish_after_commit`.
- On rollback: publishes `import.failed` (different event; not `import.completed`).
- No phantom `import.completed` on rollback.

### 11.7 Notification display request

Per UI future §15.6 + Services & Jobs §6.6:
- Server-side `NotificationCycleService` calls `CasesRepository.mark_notified_batch(...)` within transaction.
- AFTER commit: publishes `notification.display_requested` (cross_process=True).
- Subscribers: server-side dispatcher (in-process, standalone mode) OR Communication's SSE producer (server mode for cross-process delivery).
- This guarantees mark-notified status is durable BEFORE display request is dispatched.

### 11.8 Change_log coordination

Per Manifest §4.7 + Communication future §14:
- `change_log` rows persisted AFTER business write (per Database future).
- `record_change` orchestration in Communication maintains the seq.
- Cross-Cutting events published post-commit by Application Services are DISTINCT from `change_log` entries.
- Both mechanisms coexist: `change_log` for cross-process replay; Cross-Cutting events for in-process subscribers (and Communication transports those that are `is_cross_process=True`).

### 11.9 Outbox pattern

**Decision (deferred — open question §29)**: outbox pattern (events written to dedicated table within transaction; separate poller publishes after commit) is NOT first-impl.

**Rationale**:
- First-impl uses Database transaction post-commit hook (in-process).
- Outbox pattern needed if:
  - Events must survive process crash AFTER commit but BEFORE in-memory subscriber receives.
  - Cross-process delivery requires durable queue.
- Decision deferred until production telemetry shows event loss; at that point, Database future amendment + this blueprint amendment.

### 11.10 Forbidden in post-commit discipline

- ❌ Direct `publish(...)` for committed-state event (must use `publish_after_commit`).
- ❌ Publishing inside a transaction body before commit returns.
- ❌ Publishing success event after caught exception that rolled back transaction.
- ❌ Application Service that bypasses Database transaction context to publish committed-state event.
- ❌ Two events for same domain change (e.g., `cases.added` + `cases.created`).

### 11.11 Acceptance tests proving no phantom events

- [ ] Failure-injection test: Application Service mid-transaction raises → transaction rolls back → no `cases.added` event published.
- [ ] Test: TX commits → exactly one `cases.added` event published.
- [ ] Test: synthetic direct `publish('cases.added', ...)` (without `publish_after_commit`) → `CommittedEventBypassError` at AST guard.
- [ ] Test: import rollback → `import.failed` published; `import.completed` NOT published.
- [ ] Test: notification display request published only AFTER `mark_notified_batch` commits.

### 11.12 Acceptance for post-commit discipline

- [ ] `EventDefinition.is_committed_state` flag on every event in registry.
- [ ] AST analysis: every committed-state event publish path goes through `publish_after_commit`.
- [ ] Failure-injection suite covers TX-rollback + phantom-event prevention.
- [ ] Database future provides the canonical `register_post_commit_hook(callback)` method + `commit_hook` property on `TransactionContext` (per Database Architecture §12.1.2).
- [ ] Cross-Cutting and Database use the **same canonical hook name** (CI grep proves: zero `register_post_write_hook` as active method in either file; `register_post_commit_hook` declared in Database `TransactionContext` and consumed by Cross-Cutting `publish_after_commit`).
- [ ] Test: caller-publishes IMPORT_COMPLETED future path REMOVED — all `import.completed` publication goes through `publish_after_commit(commit_hook=tx.commit_hook)` inside the import transaction.
- [ ] Test: callback raises during post-commit → Database logs failure via Logging primitive's `EVENTING_PUBLISH_AFTER_COMMIT_FAILED` event; business state remains committed; no rollback after commit.

---

## 12. Main-Thread Dispatcher Blueprint

> **Cross-references**: architecture §5 (main-thread marshalling) + UI future §21.7 + Manifest §5 row "eventing/main-thread marshalling". Preserves F-01 + F-003.

### 12.1 MainThreadDispatcher Protocol

**Location**: `shared_primitives/threading/main_thread_dispatcher.py`.

```
class MainThreadDispatcher(Protocol):
    """Marshals callbacks onto the main thread.

    Protocol owned by Cross-Cutting; concrete implementations:
      - QtMainThreadDispatcher (in UI compose, client/standalone) — uses QMetaObject.invokeMethod / QTimer
      - NoOpMainThreadDispatcher (server) — direct invocation; no Qt event loop
    """

    def invoke(self, callback: Callable[[], None]) -> None:
        """Schedule callback to run on main thread.

        Returns immediately (asynchronous schedule).
        Callback exception isolated by EventBus dispatch wrapper (per §9.1).
        """
        ...

    def is_main_thread(self) -> bool: ...
    def shutdown(self, timeout_seconds: float) -> None: ...
```

### 12.2 Qt-specific concrete adapter (in UI compose)

Per UI future §10.5 + §27.6:
- Concrete `QtMainThreadDispatcher` lives in UI compose entrypoint (not in `shared_primitives/`).
- Uses Qt's `QObject` + `pyqtSignal` OR `QTimer.singleShot(0, callback)` OR `QMetaObject.invokeMethod(QueuedConnection)`.
- Parented to root window (per F-01 + MAIN-15).

The `shared_primitives/threading/ui_thread_marshal.py` file is documentation-only — describes the contract; actual concrete is in UI.

### 12.3 NoOp dispatcher for server mode

Per architecture §5 + Lifecycle §16.1:
- Server has no Qt event loop.
- `NoOpMainThreadDispatcher.invoke(callback)` invokes synchronously.
- `is_main_thread()` returns True (single-threaded server boot logic; or thread-pool executor address — TBD per Lifecycle).

### 12.4 Destroyed widget safety

Per architecture §5 + UI future §20.9 (`_safe_dispatch` destroyed-widget guard):
- Subscriber callback may be invoked when widget already destroyed (e.g., during shutdown).
- Dispatcher's wrapped callback in EventBus catches `RuntimeError` from C++ object access → silent skip + DEBUG log.
- This is the LOG-DIAG-x level guard preserved.

### 12.5 Shutdown behavior

Per Lifecycle §22 + §10.7 of this blueprint:
- `shutdown(timeout_seconds)` drains pending invocations within timeout.
- After timeout: WARN log; pending invocations may be lost (acceptable during shutdown).
- New `invoke()` calls after shutdown: silent drop with DEBUG log.

### 12.6 No direct widget mutation from background thread

Per UI future §21.7:
- AST guard + runtime check: any code mutating PyQt widget from non-main thread fails check.
- Background work goes through `MainThreadDispatcher.invoke(...)`.

### 12.7 Event-to-UI dispatch policy

Per architecture §5:
- Events with `delivery_policy=MAIN_THREAD` automatically dispatched via `MainThreadDispatcher.invoke(...)`.
- Subscribers don't manually marshal; the bus does it.

### 12.8 Integration with UI / Services / notifications / progress

| Concern | Marshalling |
|---------|-------------|
| UI subscribers to events | `MAIN_THREAD` policy; bus marshals |
| Notification display (standalone) | UI's local `NotificationDisplayAdapter` invoked via dispatcher |
| Notification display (client) | Per UI §15.5 — `NotificationDisplayCoordinator` already runs on main thread (subscriber dispatch); re-dispatches to adapter |
| Import progress callback | UI invokes `ProgressMarshaller.wrap(callback)` per UI §21.3 — internal use of dispatcher |
| Export progress callback | Same |
| Eventing subscriber updates | `MAIN_THREAD` policy when subscriber owner is UI window |

### 12.9 Forbidden in main-thread dispatcher

- ❌ Concrete Qt code in `shared_primitives/threading/`.
- ❌ Direct `QMetaObject.invokeMethod` outside the UI-compose-owned concrete adapter.
- ❌ Dispatcher invoking callback synchronously when on background thread (must marshal).
- ❌ Server mode using Qt-specific dispatcher.

### 12.10 Acceptance for main-thread dispatcher

- [ ] `MainThreadDispatcher` Protocol committed at `shared_primitives/threading/main_thread_dispatcher.py`.
- [ ] Test: callback invoked from background thread → dispatched to main thread.
- [ ] Test: F-01 marshaller pattern preserved (parented to root, QueuedConnection).
- [ ] Test: destroyed widget access during dispatch → silent skip + DEBUG log.
- [ ] Test: shutdown drains pending within timeout.
- [ ] Static check: zero PyQt imports in `shared_primitives/threading/`.

---

## 13. CancelToken Blueprint

> **Cross-references**: architecture §15 + Services & Jobs future §22 (CancelToken concrete) + UI future §21.4 + Snake.md 5.7 (no QThread.terminate).

### 13.1 CancelToken Protocol

**Location**: `shared_primitives/threading/cancel_token.py`.

```
class CancelToken(Protocol):
    """Cooperative cancellation primitive.

    Cross-Cutting defines Protocol; Services & Jobs §22.1 owns concrete.
    """

    def is_cancelled(self) -> bool: ...
    def cancel(self, reason: str | None = None) -> None: ...
    def reason(self) -> str | None: ...
    def deadline_seconds(self) -> float | None: ...           # Optional: token-bound deadline
    def child(self, name: str) -> 'CancelToken': ...          # Optional: child token (cancels with parent)
```

### 13.2 Cooperative cancellation

Per architecture §15 + Snake.md 5.7:
- Caller polls `is_cancelled()` at safe checkpoints (e.g., per-row in a loop, before each I/O operation).
- NO forced termination — `QThread.terminate()` forbidden.
- `cancel()` sets internal flag; subsequent reads return True.

### 13.3 Thread-safe flag

- Internal lock or `threading.Event` ensures atomic transition False → True.
- Read is lock-free via atomic boolean (e.g., `threading.Event.is_set()`).

### 13.4 Reason

- `cancel(reason='user-clicked-cancel')` records reason.
- Logged when worker observes cancellation: `event_name='job.cancelled' extra={reason}`.

### 13.5 Deadline / timeout

Per architecture §15 + §18:
- Optional: `deadline_seconds()` returns absolute deadline (monotonic clock).
- TimeoutPolicy can construct CancelToken with deadline; worker observes both `is_cancelled()` and deadline.

### 13.6 Child tokens

- Optional: `parent.child('subop')` returns child token.
- Child is cancelled when parent is cancelled.
- Used for nested operations within a larger cancel scope.

### 13.7 Cancellation check frequency guidelines

- Per-batch boundary (e.g., every 100 rows in import loop).
- Before each I/O operation (DB write, HTTP call).
- Before each event publication (so cancelled work doesn't emit success event).
- Inside retry loops (`RetryExecutor` checks per attempt).

### 13.8 No forced termination

Per architecture §15 + Snake.md 5.7 + UI future §21.6:
- `QThread.terminate()` forbidden — corrupts SQLite WAL.
- `os._exit()` from normal shutdown path forbidden — atexit not fired.
- Bounded drain with timeout per Lifecycle §22.8.

### 13.9 Integration with WorkerPool

Per Services & Jobs future §22:
- WorkerPool job submission: `submit(job, cancel_token=token)`.
- Worker thread initializer binds token to `WorkerContext`.
- Job code polls `worker_context.cancel_token.is_cancelled()`.

### 13.10 Integration with UI cancel buttons

Per UI future §13.11 + §14.6 + §21.4:
- UI screen action constructs `CancelToken` per long-running operation.
- User clicks Cancel → `actions.request_cancel()` → `cancel_token.cancel('user-clicked-cancel')`.
- Service-side worker observes; exits at next checkpoint.

### 13.11 Integration with shutdown

Per Lifecycle §22.8:
- `LifecycleHandle._global_cancel_token` available.
- All long-running operations register; on shutdown signal, global token cancelled.
- Workers observe and exit cooperatively.

### 13.12 Forbidden in CancelToken

- ❌ Forced termination calls (`QThread.terminate`, `os._exit` from worker).
- ❌ Token mutation outside `cancel()` (no `set_cancelled = True` etc.).
- ❌ Multiple `cancel()` calls treated as separate events (idempotent).
- ❌ Token with cyclic parent-child reference (cycle prevention).

### 13.13 Acceptance for CancelToken

- [ ] `CancelToken` Protocol committed at `shared_primitives/threading/cancel_token.py`.
- [ ] Concrete implementation in Services & Jobs §22.1.
- [ ] Test: `is_cancelled()` False initially; True after `cancel()`.
- [ ] Test: thread-safe — concurrent reader during cancel produces consistent state.
- [ ] Test: child token cancels with parent.
- [ ] Test: no `QThread.terminate()` anywhere (CI grep).
- [ ] Test: long-running import respects cancel within 100 rows.

---

## 14. ProgressCallback Blueprint

> **Cross-references**: architecture §15 + Services & Jobs future §22 (ProgressCallback concrete) + UI future §21.3 (ProgressMarshaller) + §13 (RecordForm) + §12 (Import) + §13 (Export).

### 14.1 ProgressCallback Protocol

**Location**: `shared_primitives/threading/progress_callback.py`.

```
class ProgressCallback(Protocol):
    """Receives typed progress updates from long-running operations.

    Cross-Cutting defines Protocol; Services & Jobs §22.2 owns concrete.
    UI wraps via ProgressMarshaller for main-thread delivery (UI §21.3).
    """

    def __call__(self, update: ProgressUpdate) -> None: ...
```

### 14.2 ProgressUpdate dataclass

```
@dataclass(frozen=True)
class ProgressUpdate:
    """Typed progress update.

    Closed-shape; no raw dicts.
    """

    units_done: int                                # Current count
    total: int | None                              # Optional; None for indeterminate progress
    percentage: float | None                       # Optional; computed from units_done/total or explicitly set
    message_key: str | None                        # i18n key (UI translates)
    message_text: str | None                       # Default English text (fallback)
    correlation_id: str | None                     # Inherits from job context
    job_id: str | None
    timestamp_utc: str                             # ISO 8601 UTC
    is_final: bool                                 # True for completion update
    eta_seconds: float | None                      # Optional; computed by worker
```

### 14.3 message_key vs message_text policy

Per UI future + i18n architecture (Manifest §4.7):
- `message_key`: i18n key (e.g., `'import.processing_row'`); UI looks up locale-translated string.
- `message_text`: default English fallback (used in logs + when locale catalog missing).
- Worker SHOULD provide both; UI prefers `message_key`.

### 14.4 Throttling / debounce

Per architecture §15:
- High-frequency progress updates can swamp UI.
- `ProgressMarshaller` (UI §21.3) MAY throttle: e.g., max 10 updates/sec.
- Final update (`is_final=True`) always delivered.
- Throttling is UI-side concern; Cross-Cutting Protocol carries the rate; UI dispatcher applies.

### 14.5 Thread-safe delivery

- Worker invokes `progress_callback(update)` from background thread.
- Callback wrapped via `ProgressMarshaller` (UI side) → main-thread dispatch via `MainThreadDispatcher`.

### 14.6 Main-thread marshalling for UI

Per UI future §21.3:
- `ProgressMarshaller.wrap(ui_callback)` returns wrapped callback.
- Wrapped callback's invocation marshals via `MainThreadDispatcher`.

### 14.7 Cancellation interaction

- ProgressUpdate updates do NOT trigger cancellation — cancel is via `CancelToken`.
- Worker MAY check `cancel_token.is_cancelled()` between progress updates.

### 14.8 Integration matrix

| Use case | Producer | Consumer |
|----------|----------|----------|
| Import progress | `ImportApplicationService.commit_import` | UI ImportWizard `progress_step` |
| Export progress | `ExportApplicationService.export_excel` | UI ExportDialog |
| Backup progress | `MaintenanceService.run_backup` | Operator log + tray balloon |
| Cleanup progress | `MaintenanceService.run_cleanup` | Operator log |
| Long-running search | `CaseQueryService.search_cases` (future) | UI search progress |

### 14.9 Forbidden in ProgressCallback

- ❌ Raw dict update (must be typed `ProgressUpdate`).
- ❌ Mutating ProgressUpdate inside callback (frozen dataclass).
- ❌ ProgressCallback mutating UI directly without marshaller wrap.
- ❌ Worker invoking on UI thread without marshaller (race + freeze).
- ❌ Skipping final update (UI may stay in "loading" state forever).

### 14.10 Acceptance for ProgressCallback

- [ ] `ProgressCallback` Protocol + `ProgressUpdate` dataclass committed at `shared_primitives/threading/progress_callback.py`.
- [ ] Concrete `ProgressMarshaller` in UI compose (per UI §21.3).
- [ ] Test: progress callback invoked from background thread → marshalled to UI thread.
- [ ] Test: throttling caps updates at configured rate; final update always delivered.
- [ ] Test: cancel during progress → worker exits at next checkpoint; final update sent.
- [ ] Test: synthetic raw-dict callback → AST/typing error.

---

## 15. Reliability Primitive Blueprint

> **هذا قِسم إِلزامي.** Cross-references: architecture §11 (Reliability primitive) + §12–§17.

### 15.1 Reliability surface overview

Per architecture §11:
- **FailureClassifier**: classifies typed exceptions into `FailureCategory` (canonical per Architecture §13.1; 16 values).
- **RetryPolicy**: declarative retry config (named).
- **RetryExecutor**: executes operation with retry + backoff + cancel + timeout.
- **TimeoutPolicy**: typed timeout config.
- **CircuitBreaker**: state machine per operation key.
- **BreakerRegistry**: registry of breakers.
- **ReliabilityContext**: bundle injected into operations.
- **NestedRetryGuard**: tripwire for retry-inside-retry.

### 15.2 ReliabilityContext

```
@dataclass(frozen=True)
class ReliabilityContext:
    """Bundle injected into operations needing reliability primitives."""

    classifier: FailureClassifier
    retry_executor: RetryExecutor
    breaker_registry: BreakerRegistry
    timeout_provider: TimeoutProvider              # Returns TimeoutPolicy by name
    nested_retry_guard: NestedRetryGuard
    event_publisher: EventPublisher                # For retry/breaker events
    structured_logger: Logger
    correlation_provider: CorrelationProvider
```

### 15.3 Transient vs permanent failures

Per architecture §13 + §19 of this blueprint:
- **TRANSIENT**: retry-eligible (network blip, lock contention, temporary 503).
- **PERMANENT**: do NOT retry (validation failure, version conflict, business rule violation).
- **SECURITY**: do NOT retry; log security event.
- **CONFIGURATION**: do NOT retry; fatal at boot or escalate to operator.
- **USER_CANCELLED**: do NOT retry; respect user intent.
- **NOT_READY**: retry with backoff (server starting; service initializing).
- **DEGRADED**: retry conditionally (circuit breaker decides).

### 15.4 Max attempts + backoff + jitter

Per architecture §12 + §16 of this blueprint:
- **max_attempts**: declared per RetryPolicy (default 3 for transient HTTP).
- **backoff**: exponential (e.g., 100ms → 200ms → 400ms) OR linear OR fixed; declared per policy.
- **jitter**: random factor (e.g., 0.1) added to avoid thundering herd.

### 15.5 Retry budget

- Optional: per-policy retry budget (max attempts per time window).
- Prevents retry storms.
- First-impl: simple per-call max_attempts; budget windowing deferred unless evidence shows storms.

### 15.6 Timeout per operation

Per §18:
- Operation invoked under TimeoutPolicy.
- Executor checks deadline at attempt boundaries; raises `TimeoutExhaustedError` on overrun.
- Cancellation via `CancelToken` integration.

### 15.7 Circuit breaker states

Per architecture §14 + §17:
- **CLOSED**: normal operation; failures counted.
- **OPEN**: rejecting calls; failures over threshold.
- **HALF_OPEN**: probing recovery; single test call allowed.

### 15.8 Half-open behavior

Per architecture §14:
- After `recovery_timeout_seconds` since OPEN, breaker transitions to HALF_OPEN.
- Single probe call allowed.
- Probe success → CLOSED; failure → back to OPEN.

### 15.9 Failure metrics / log events

Per architecture §16 + §7.4 of this blueprint:
- Each retry attempt: `retry.attempt` event (DEBUG).
- Retry exhausted: `retry.exhausted` event (ERROR).
- Breaker transitions: `circuit_breaker.opened` / `closed` / `half_open` events.
- Failure classification: `failure.classified.permanent` / `transient`.
- Nested retry: `nested_retry.detected` event (WARN tripwire).

### 15.10 Cancellation interaction

Per §13 + architecture §15 + Services & Jobs §22.2:
- `RetryExecutor` checks `cancel_token.is_cancelled()` between attempts.
- On cancelled: raises `OperationCancelledError`; no further retry.
- TimeoutPolicy with `cancellation_supported=True` integrates with token.

### 15.11 No retry around non-idempotent operations

Per architecture §12:
- RetryPolicy declares `requires_idempotent: bool` (default True).
- Operations marked `requires_idempotent=True` MUST be safe to call multiple times.
- Caller responsibility to ensure idempotency (e.g., using request_id for dedup).
- Non-idempotent operations (e.g., creating a new case) MUST NOT use retry policies that wrap them with retry — instead use `RetryPolicy(requires_idempotent=True, max_attempts=1)` or skip RetryExecutor.

### 15.12 Forbidden in Reliability primitive

- ❌ Custom retry loops outside `RetryExecutor` (architecture §17).
- ❌ Custom circuit breaker outside Reliability primitive.
- ❌ Magic timeout numbers scattered.
- ❌ Reliability making business decisions.
- ❌ ContextVars as authority.
- ❌ `time.sleep(N)` blocking call outside RetryExecutor's controlled backoff.

### 15.13 Acceptance for Reliability primitive

- [ ] `ReliabilityContext` + Protocol surface committed at `shared_primitives/reliability/`.
- [ ] FailureClassifier (§19), RetryPolicy / RetryExecutor (§16), TimeoutPolicy (§18), CircuitBreaker / BreakerRegistry (§17), NestedRetryGuard committed.
- [ ] Test: each closed-list `FailureCategory` value (Architecture §13.1) classified by typed exception.
- [ ] Test: TRANSIENT_IO / TIMEOUT / DATABASE_TRANSIENT → retry per applicable policy; PERMANENT_IO / VALIDATION_ERROR / DATABASE_CONSTRAINT → no retry.
- [ ] Test: cancel during retry → exits at next attempt boundary.
- [ ] Test: timeout exhausted → `timeout.exhausted` event + raise.
- [ ] Test: nested retry detected → `nested_retry.detected` event + WARN.

---

## 16. Retry Policy Blueprint

> **Cross-references**: architecture §12 (Retry Policy Registry) + §16 (Reliability Failure Behavior).

### 16.1 RetryPolicy frozen dataclass

**Location**: `shared_primitives/reliability/retry_policy.py`.

```
@dataclass(frozen=True)
class RetryPolicy:
    """Declarative retry policy.

    Named policies registered in PolicyRegistry per architecture §12.
    """

    name: str                                       # Closed-list per registry (SCREAMING_SNAKE per Architecture §12.1)
    max_attempts: int                               # Including first attempt
    backoff_strategy: Literal['fixed', 'exponential', 'exponential_jitter']  # Architecture §11.4 BackoffStrategy
    base_delay_seconds: float                       # Per Architecture §11.1
    max_delay_seconds: float                        # Cap for exponential
    timeout_per_attempt_name: str | None            # Per-attempt TimeoutPolicy name (Architecture §11.1)
    overall_budget_seconds: float | None            # Total wall-time across attempts (Architecture §11.1 + §11.8)
    retryable_categories: frozenset[FailureCategory]      # Per Architecture §11.1: which FailureCategory values trigger retry
    non_retryable_categories: frozenset[FailureCategory]  # Per Architecture §11.1: which FailureCategory values raise immediately
    bypass_breaker: bool = False                    # Per Architecture §11.1 + §11.12 (AUTHENTICATION_FAILED default True)
    breaker_name: str | None = None                 # Link to a registered CircuitBreaker (Architecture §14.3 dot-namespaced)
    requires_idempotent: bool = True                # If True: caller must ensure idempotency
```

### 16.2 RetryExecutor

```
class RetryExecutor:
    """Executes operation with retry + backoff + cancellation + timeout."""

    def __init__(
        self,
        classifier: FailureClassifier,
        policy_registry: dict[str, RetryPolicy],
        timeout_provider: TimeoutProvider,
        nested_retry_guard: NestedRetryGuard,
        event_publisher: EventPublisher,
        structured_logger: Logger,
    ):
        ...

    def execute(
        self,
        operation: Callable[[], T],
        policy_name: str,
        operation_name: str,
        cancel_token: CancelToken | None = None,
    ) -> T:
        # 1. Detect nested retry → log + abort if disallowed
        # 2. Lookup policy
        # 3. Loop attempts:
        #    a. Check cancel
        #    b. Check overall_timeout
        #    c. Try operation under per-attempt TimeoutPolicy
        #    d. On success: return result
        #    e. On exception: classify; check retryable_failure_classes; backoff; emit retry.attempt
        #    f. On exhausted: emit retry.exhausted; raise
        ...
```

### 16.3 Named policies registry

Per architecture §12:
- All policies registered at bootstrap (Lifecycle Phase 4).
- Closed-list; new policies require architecture amendment + Configuration tunable update.

### 16.4 First-impl named policies (canonical per Architecture §12.1)

> **RCG-001 / F-002 + F-008 reconciliation**: this Blueprint adopts **Architecture §12.1's 11 SCREAMING_SNAKE policy names verbatim**. The earlier Blueprint draft of 6 lowercase-dotted names (`'communication.transient_request'` / `'communication.sse_reconnect'` / `'database.transient_connection'` / `'database.startup_probe'` / `'file.atomic_write_retry'` / `'external_reporter.send'`) is REMOVED. Cross-validation: Communication blueprint `04_communication/future/01_communication_implementation_blueprint.md:2970–2974` already references `COMMUNICATION_REQUEST_RETRY` + `UPLOAD_STAGING_RETRY` + `RPC_DEFAULT_TIMEOUT`; Services & Jobs blueprint `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:2016` already references `BACKUP_RETRY (per Cross-Cutting §12.1)`. The 11 canonical policies are:

| Policy name | Used by | Max attempts | Backoff | Per-attempt timeout | Retryable categories | Non-retryable categories | Notes |
|-------------|---------|--------------|---------|---------------------|----------------------|--------------------------|-------|
| `SMB_FILE_OPERATION_RETRY` | FileService for SMB-backed paths | 3 | EXPONENTIAL_JITTER | 5s | TRANSIENT_IO, TIMEOUT | PERMANENT_IO, AUTHENTICATION_FAILED, VALIDATION_ERROR | base_delay=0.2s, max_delay=0.8s. Preserves Issue 016 (3 × 0.2/0.4/0.8s) + jitter for storm prevention. |
| `UPLOAD_STAGING_RETRY` | UploadStagingService marker write + atomic rename | 3 | EXPONENTIAL_JITTER | 5s | TRANSIENT_IO, TIMEOUT, SHARE_UNREACHABLE | PERMANENT_IO, AUTHENTICATION_FAILED, VALIDATION_ERROR | base_delay=0.1s, max_delay=0.4s. Preserves UPLD-02 Step 3. `bypass_breaker=False`. |
| `ATOMIC_FILE_REPLACE_RETRY` | excel_exporter, ical_exporter, FileService.copy_with_retry | 3 | EXPONENTIAL | 2s | TRANSIENT_IO | PERMANENT_IO, VALIDATION_ERROR | base_delay=0.1s, max_delay=0.4s. Preserves CLI-12 / BUG-07 / FM-02. |
| `EXPORT_WRITE_RETRY` | ExportApplicationService formatter writes | 3 | EXPONENTIAL | 5s | TRANSIENT_IO, TIMEOUT | PERMANENT_IO, VALIDATION_ERROR | base_delay=0.1s, max_delay=0.4s. Equivalent to current excel_exporter / ical_exporter retries. |
| `IMPORT_FTS_RETRY` | ImportApplicationService inside Database atomic_import_transaction | 2 (one retry after rebuild) | FIXED | 30s | DATABASE_TRANSIENT (FTS5-specific subset) | DATABASE_CONSTRAINT, VALIDATION_ERROR, all others | base_delay=0s. Special-case: between attempts, Database contract rebuilds FTS index. Preserves import_writer FTS retry. |
| `SCHEDULER_RESCHEDULE_RETRY` | SchedulerPort listener for EVENT_JOB_MISSED equivalent | 5 | FIXED with -1/hour decay | N/A | (special: missed-job category) | (special) | Preserves Batch 07 / Snake.md 6.17 reschedule budget + decay + non-negative idle clamp. |
| `COMMUNICATION_REQUEST_RETRY` | api_client outbound RPC, change_log polling, file streaming | 3 | EXPONENTIAL_JITTER | 30s | TRANSIENT_IO, TIMEOUT, NETWORK_UNAVAILABLE | AUTHENTICATION_FAILED, AUTHORIZATION_FAILED, VALIDATION_ERROR | base_delay=1s, max_delay=10s. `bypass_breaker=False`. Auth failures bypass breaker per Batch 10 via per-category default. `breaker_name=comm.rpc_default`. |
| `DEAD_LETTER_DISPATCH_RETRY` | DeadLetterService when popping eligible entries | 1 (single attempt per cycle) | N/A | N/A | (handled by BL.classify_dead_letter) | (handled by BL classification) | The dead-letter mechanism IS the retry; per-attempt is single-shot. |
| `BACKUP_RETRY` | MaintenanceService.run_auto_backup outer call | 1 (no retry within run) | N/A | 120s overall (preserves F-015) | NONE | ALL | Backup failures observed via events; next tick (6h) is the retry. Database may have its own internal primary→fallback retry (F-38). |
| `DB_TRANSIENT_RETRY` | Database internal use only (Repository contract) | 3 | EXPONENTIAL_JITTER | 5s | DATABASE_TRANSIENT, SERIALIZATION_FAILURE, DEADLOCK | DATABASE_CONSTRAINT, VALIDATION_ERROR | base_delay=0.05s, max_delay=0.5s. Owned by Database; mentioned here so Services know NOT to retry DatabaseError itself. |
| `NO_RETRY` | Validation, business decision, any call where retry is wrong | 1 (no retry) | N/A | N/A | NONE | ALL | Sentinel policy. Used to make "no retry" explicit at call sites. |

**RCG-001 / F-008 atomic-file-replace clarification**:
- `SMB_FILE_OPERATION_RETRY` is **unconditional** (Architecture §12.1 first-impl approved); applies to SMB-share filesystem operations.
- `ATOMIC_FILE_REPLACE_RETRY` is **unconditional** (Architecture §12.1 first-impl approved); applies to local-disk `os.replace` operations under Windows AV oplock contention.
- Neither policy implies File Safety owns the atomic write itself. Per §21 of this Blueprint (Batch 19B / FC-0002 reconciliation, corrected scope): File Safety is an approved Shared Foundation contract for **path/name validation only** (sanitize + contain + safe-join), at `Code/utils/file_safety/`. **AtomicFileOps remains EXCLUDED** — atomic write / copy / move / SMB retry are NOT owned by File Safety. Each owning service implements its own atomic-write code path (Database backup; Logging rotation; Configuration save; Services export); the retry policies above are consumed by those layers via Reliability's `RetryExecutor`. File Safety is consumed at the same call site only for **target path validation** (`assert_inside` / `create_safe_path`) before the write.
- The earlier Blueprint draft `'file.atomic_write_retry'` (50 ms fixed, conditional approval) is REMOVED.

#### Job retry (per Services & Jobs future §10 dead-letter)
- Per-job policy declared by Services & Jobs.
- Cross-Cutting provides `RetryExecutor`; Services owns per-job naming.

### 16.5 No nested retries

Per architecture §17 + this §15:
- `NestedRetryGuard` tracks active retries via thread-local / context.
- Inner `RetryExecutor.execute(...)` invocation while outer is in flight → `nested_retry.detected` event + WARN log.
- First-impl: WARN only (do NOT abort); track frequency to decide stricter policy.

### 16.6 No business retry behavior

Per architecture §17:
- Reliability does NOT decide whether a business operation should be retried.
- Application Service caller decides retry policy by name.
- Reliability executes the technical retry mechanics.

### 16.7 Forbidden in retry policy

- ❌ Adding policy without registry entry.
- ❌ `for attempt in range(N)` loops outside RetryExecutor (CI grep + AST).
- ❌ Retry without policy name (each call must declare name).
- ❌ Retry around non-idempotent operation without explicit `requires_idempotent=True` acknowledgment.

### 16.8 Acceptance for retry policy

- [ ] `RetryPolicy` dataclass + `RetryExecutor` committed at `shared_primitives/reliability/`.
- [ ] First-impl policies (§16.4) registered at bootstrap.
- [ ] Test: TRANSIENT failure → retry up to max_attempts; success exits early.
- [ ] Test: PERMANENT failure → no retry; raise.
- [ ] Test: cancel during retry → exits at next boundary.
- [ ] Test: backoff + jitter applied.
- [ ] Test: nested retry detected.
- [ ] Test: each retry attempt emits `retry.attempt` event.
- [ ] Test: exhausted retries emit `retry.exhausted` event.
- [ ] Static check: zero `for attempt in range(...)` retry loops outside RetryExecutor.

---

## 17. Circuit Breaker Blueprint

> **Cross-references**: architecture §14 (Circuit Breaker Architecture) + Manifest §5 row "circuit breaker state machine".

### 17.1 CircuitBreaker concrete

**Location**: `shared_primitives/reliability/circuit_breaker.py`.

```
class CircuitBreaker:
    """Per-operation circuit breaker with state machine.

    Registered in BreakerRegistry; named by operation key.
    State transitions emit events via EventPublisher.
    """

    def __init__(
        self,
        name: str,
        failure_threshold: int,                     # Open after N consecutive failures
        recovery_timeout_seconds: float,            # Time to wait before HALF_OPEN
        half_open_probe_count: int,                  # Number of probes in HALF_OPEN
        event_publisher: EventPublisher,
        clock: Clock,
    ):
        self._lock = threading.Lock()
        self._state: Literal['CLOSED', 'OPEN', 'HALF_OPEN'] = 'CLOSED'
        self._consecutive_failures: int = 0
        self._opened_at: float | None = None
        self._half_open_successes: int = 0
        ...

    def execute(self, operation: Callable[[], T]) -> T:
        # 1. Check state under lock
        # 2. CLOSED: execute; on failure increment counter; if >= threshold → transition OPEN
        # 3. OPEN: check elapsed > recovery_timeout → HALF_OPEN; else raise CircuitOpenError
        # 4. HALF_OPEN: execute single probe; success → HALF_OPEN_successes++; reach threshold → CLOSED; failure → back to OPEN
        ...

    def state(self) -> CircuitBreakerState: ...
    def reset(self) -> None: ...                    # Manual reset (operator)
```

### 17.2 BreakerRegistry

**Location**: `shared_primitives/reliability/breaker_registry.py`.

```
class BreakerRegistry:
    """Closed-list registry of all circuit breakers.

    Adding a new breaker requires architecture amendment + Configuration tunable.
    """

    def __init__(self):
        self._breakers: dict[str, CircuitBreaker] = {}

    def register(self, breaker: CircuitBreaker) -> None: ...
    def get(self, name: str) -> CircuitBreaker: ...
    def all(self) -> tuple[CircuitBreaker, ...]: ...   # For health snapshot
```

### 17.3 Operation keys (closed-list per Architecture §14.3)

First-impl breakers per Architecture §14.3.

> **RCG-001 / F-005 reconciliation**: this Blueprint adopts **Architecture §14.3's hierarchical dot-namespaced breaker names verbatim**. The earlier Blueprint draft of `'communication.server_unavailable'` / `'communication.event_stream_unavailable'` / `'external_reporter.send'` / `'database.connection'` is REMOVED. Cross-validation: Communication blueprint `04_communication/future/01_communication_implementation_blueprint.md:3016–3019` already references `comm.rpc_default / comm.events_sse / comm.changes_poll / comm.upload_staging`; Services & Jobs blueprint `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:3194–3196` already references `cycle.notification`. Canonical registry is:

#### Notification cycle (Services & Jobs)
- `cycle.notification` — the check_cycle protection breaker (replaces current `scheduler.py` module-level global). **Registered at boot** by Lifecycle composition root + injected into NotificationCycleService.

#### Communication (per request channel)
- `comm.rpc_default` — default Communication outbound calls (api_client → server) general RPC requests.
- `comm.changes_poll` — change_log long-poll specifically (legacy `/changes` channel).
- `comm.upload_staging` — file upload staging RPC channel.
- `comm.events_sse` — SSE event stream channel (per Communication future §10.8 + §10.13 — note: this name is added by Communication future and is consistent with the `comm.*` namespace; treated as Architecture-compatible extension within the dot-namespaced scope).

#### Secret store (Configuration consumer side, optional)
- `secret_store.fetch` — secret_store retrieval (registered only if Configuration future requires breaker protection per Architecture §14.3).

#### NOT for Business Logic
- ❌ No breaker around local deterministic BL functions (per Architecture §17 + Architecture §14.1 "NOT use cases").

#### NOT first-impl (deferred candidates)
- `database.connection` — server-side DB connection breaker. **Deferred** to Database future amendment (Architecture §14.3 lists `secret_store.fetch` conditionally; database connection breaker is similarly conditional). Not registered in first-impl until Database future explicitly approves.
- `external_reporter.send` — Sentry send breaker. **Deferred** to Logging future amendment if retained per Logging future §16.

### 17.4 Failure threshold + recovery timeout

Per Configuration future:
- Tunables provided as typed `BreakerConfig` view.
- Defaults:
  - `failure_threshold`: 5 consecutive failures.
  - `recovery_timeout_seconds`: 30.0.
  - `half_open_probe_count`: 1.

### 17.5 Half-open probes

Per architecture §14:
- After OPEN → recovery_timeout: transition to HALF_OPEN.
- One or more probe calls allowed (per `half_open_probe_count`).
- All probes succeed → CLOSED.
- Any probe fails → back to OPEN with reset timer.

### 17.6 Manual reset

Per architecture §14:
- Operator (admin UI / CLI) MAY reset breaker manually.
- Useful when external dependency fixed but breaker still in OPEN.
- Logged as `security.admin.action` event.

### 17.7 Metrics + logging integration

Per §7.4 + Logging future §14:
- State transitions publish `circuit_breaker.opened` / `closed` / `half_open` events.
- Logging subscribes; emits ERROR/INFO logs.
- Metrics: `tradem_circuit_breaker_transitions_total{name=,from=,to=}` counter.

### 17.8 Eventing integration

Per §10 + architecture §14:
- Breaker transitions are local in-process events (NOT cross-process for first impl; tray indicator subscribes locally).
- `is_cross_process=False` per `EventDefinition`.

### 17.9 Per-process behavior

- Each process has its own breaker instance.
- Server breaker state NOT shared with clients (each client tracks its own ApiClient breaker).

### 17.10 No breaker around local deterministic BL

Per architecture §17:
- BL functions (`classify`, `parse_date`, `compute_dedup_key`) are pure deterministic.
- No transient failures possible.
- Breaker around them = anti-pattern (always CLOSED; pointless overhead).

### 17.11 Forbidden in circuit breaker

- ❌ Per-module random `CircuitBreaker(...)` instantiation.
- ❌ Breaker around BL function.
- ❌ Breaker without registration in `BreakerRegistry`.
- ❌ Breaker state shared across processes.
- ❌ Auto-reset on success without state machine (must follow OPEN → HALF_OPEN → CLOSED).

### 17.12 Acceptance for circuit breaker

- [ ] `CircuitBreaker` + `BreakerRegistry` committed at `shared_primitives/reliability/`.
- [ ] First-impl breakers registered at bootstrap.
- [ ] Test: CLOSED → OPEN after threshold consecutive failures.
- [ ] Test: OPEN → HALF_OPEN after recovery_timeout.
- [ ] Test: HALF_OPEN probe success → CLOSED.
- [ ] Test: HALF_OPEN probe failure → back to OPEN.
- [ ] Test: state transitions emit events.
- [ ] Test: BreakerRegistry exposes snapshot for health check.
- [ ] Static check: zero `CircuitBreaker(...)` direct instantiation outside registry registration.

---

## 18. Timeout Policy Blueprint

> **Cross-references**: architecture §15 (Timeout Policy) + Lifecycle future §14.5 (configurable hardcoded constants) + Configuration future (typed tunables).

### 18.1 TimeoutPolicy frozen dataclass

**Location**: `shared_primitives/reliability/timeout_policy.py`.

```
@dataclass(frozen=True)
class TimeoutPolicy:
    """Typed timeout policy.

    Configuration provides tunables; named policies registered at bootstrap.
    """

    name: str                                       # Closed-list per registry
    timeout_seconds: float
    cancellation_supported: bool                    # If True: integrates with CancelToken
    on_timeout_action: Literal['raise', 'cancel_and_raise', 'log_and_continue']
```

### 18.2 Timeout sources (closed-list)

Per architecture §15 + Lifecycle future §14.5 mapping.

> **RCG-001 / F-003 reconciliation**: this Blueprint adopts **Architecture §15.2's 13 SCREAMING_SNAKE timeout policies verbatim**. The earlier Blueprint draft of 20 lowercase-dotted timeouts is REMOVED. **Critically**: `BACKUP_TIMEOUT = 120s` is restored (Architecture preserves F-015); the earlier Blueprint draft `'services.backup_seconds' = 60.0` silently halved this and is REMOVED.

| Policy name | Duration | On timeout action | Cancellation supported | Used by |
|-------------|----------|-------------------|------------------------|---------|
| `BACKUP_TIMEOUT` | 120s | RAISE | NO (file copy is sync) | MaintenanceService.run_auto_backup (preserves F-015) |
| `SHARE_PROBE_TIMEOUT` | 5s | RAISE | YES | UploadStagingService.probe_share_access |
| `SHARE_RECOVERY_PROBE_TIMEOUT` | 1s | RAISE | YES | UploadStagingService.recovery probe (preserves F-010) |
| `STAGING_PROMOTE_TIMEOUT` | 10s | RAISE (with F-009 grace flag) | NO | UploadStagingService atomic rename (preserves F-009 + grace) |
| `STAGING_HEARTBEAT_INTERVAL` | 60s (interval, not timeout) | N/A | N/A | UploadStagingService heartbeat thread (KNOWN LIMITATION tripwire preserved) |
| `CLEANUP_STAGED_TIMEOUT` | 5s | RAISE | YES | UploadStagingService.cleanup_staged (preserves F-013 _run_with_timeout) |
| `CHANGE_LOG_POLL_TIMEOUT` | 30s | RAISE | YES | Communication change_listener long-poll (preserves current 30s) |
| `RPC_DEFAULT_TIMEOUT` | 30s | RAISE | YES | Communication api_client outbound RPC (default; per-method override allowed) |
| `JOB_SHUTDOWN_TIMEOUT` | 10s | LOG_AND_CONTINUE | YES (cooperative cancellation) | SchedulerPort.stop() drain (preserves current 10s) |
| `WORKER_POOL_DRAIN_TIMEOUT` | 10s | LOG_AND_CONTINUE | YES | Services WorkerPool.shutdown (per Services & Jobs future §22.4) |
| `IMPORT_OVERALL_TIMEOUT` | None (no timeout — user-cancelable) | N/A | YES | ImportApplicationService.commit_import (cancel via CancelToken) |
| `EXPORT_OVERALL_TIMEOUT` | None | N/A | YES | ExportApplicationService (cancel via CancelToken) |
| `SECRET_FETCH_TIMEOUT` | 5s | RAISE | YES | secret_store fetch (Configuration territory; consumer side) |

**Lifecycle Phase-specific timing constants** (per Lifecycle future §14.5: `signal_bridge_interval_ms` / `server_startup_wait_seconds` / `import_worker_stop_seconds` / `write_lock_drain_seconds` / `change_listener_stop_seconds` / `backup_worker_wait_seconds` / `communication_graceful_drain_seconds` / `logging_flush_seconds` / `sentry_flush_seconds` / `server_thread_join_seconds` / `client_health_probe_seconds` / `sse_reconnect_initial_seconds` / `sse_reconnect_max_seconds` / `tray.balloon_throttle_seconds`) are **owned by Lifecycle's `LifecyclePhaseTimings` typed config** (see Lifecycle blueprint §14), NOT by Cross-Cutting's TimeoutPolicy registry. Lifecycle owns boot/shutdown ordering timings; Cross-Cutting owns operation-level retry/timeout policies. The two registries do not overlap.

### 18.3 Configuration ownership of tunables

Per Configuration future §6:
- Configuration provides typed `TimeoutConfig` view with all named timeouts.
- Lifecycle / Reliability / Communication / Database consume via injected provider.
- Defaults committed in Configuration as authoritative source.

### 18.4 No magic numbers scattered

Per architecture §15 + §3.17 of this blueprint:
- All hardcoded timeout values move to Configuration.
- AST guard: numeric literals in seconds/ms in primitive code → flagged unless tagged with explicit policy reference.

### 18.5 cancellation_supported

Per architecture §15 + §13.5:
- `cancellation_supported=True`: integrates with `CancelToken`; cancel raises `OperationCancelledError`.
- `cancellation_supported=False`: timeout fires regardless of cancel.

### 18.6 on_timeout_action

- `'raise'`: simple — raise `TimeoutExhaustedError` on overrun.
- `'cancel_and_raise'`: signal cancel via token + raise.
- `'log_and_continue'`: WARN log; continue (used for non-critical operations like Sentry flush).

### 18.7 Forbidden in timeout policy

- ❌ Hardcoded timeout values in primitive / consumer code.
- ❌ Timeout policy without registration.
- ❌ Multiple policies with same name.
- ❌ `time.sleep(N)` blocking for timeout (use bounded wait primitives).

### 18.8 Acceptance for timeout policy

- [ ] `TimeoutPolicy` dataclass committed at `shared_primitives/reliability/timeout_policy.py`.
- [ ] First-impl named policies (§18.2) registered at bootstrap with Configuration tunable values.
- [ ] Test: timeout exhausted → `TimeoutExhaustedError` raised (or per `on_timeout_action`).
- [ ] Test: timeout integrates with CancelToken when `cancellation_supported=True`.
- [ ] AST guard: numeric timeout literals in code flagged unless via TimeoutPolicy.

---

## 19. Failure Classification Blueprint

> **Cross-references**: architecture §13 (Failure Classification) + Communication future §20.1 (error mapping) + Logging future §15.4.

### 19.1 FailureCategory enum (canonical per Architecture §13.1)

**Location**: `shared_primitives/reliability/failure_classifier.py`.

> **RCG-001 / F-001 reconciliation**: this Blueprint adopts **Architecture §13.1's `FailureCategory` enum verbatim** (16 values). The earlier Blueprint draft of `FailureClass` (7 values: TRANSIENT / PERMANENT / SECURITY / CONFIGURATION / USER_CANCELLED / NOT_READY / DEGRADED) is REMOVED as it lost the per-category semantics required by `RetryPolicy.retryable_categories` (Architecture §11.1) and the `bypass_breaker=True` rule for `AUTHENTICATION_FAILED` (Architecture §11.12 / §13.2 / Batch 10 preservation).

```
class FailureCategory(Enum):
    TRANSIENT_IO = 'transient_io'
    PERMANENT_IO = 'permanent_io'
    NETWORK_UNAVAILABLE = 'network_unavailable'
    SHARE_UNREACHABLE = 'share_unreachable'
    TIMEOUT = 'timeout'
    AUTHENTICATION_FAILED = 'authentication_failed'
    AUTHORIZATION_FAILED = 'authorization_failed'
    VALIDATION_ERROR = 'validation_error'
    BUSINESS_RULE_REJECTED = 'business_rule_rejected'
    DATABASE_TRANSIENT = 'database_transient'
    DATABASE_CONSTRAINT = 'database_constraint'
    SERIALIZATION_FAILURE = 'serialization_failure'
    DEADLOCK = 'deadlock'
    CONFIGURATION_INVALID = 'configuration_invalid'
    SECRET_UNAVAILABLE = 'secret_unavailable'
    UNKNOWN = 'unknown'
```

**Type-name notes**:
- Architecture and Blueprint both call the type **`FailureCategory`** (NOT `FailureClass`).
- Coarser groupings used by Logging (TRANSIENT vs PERMANENT vs SECURITY for log-level decisions per Logging future §15.4) are derived **at consumer side** via mapping helpers (e.g., `FailureCategory → LogLevel`); they are NOT a separate canonical enum.
- The earlier Blueprint draft mentions of "TRANSIENT / PERMANENT / SECURITY / CONFIGURATION / USER_CANCELLED / NOT_READY / DEGRADED" should be read as **conceptual buckets** for documentation, not as enum members.

### 19.2 FailureClassifier Protocol

```
class FailureClassifier(Protocol):
    """Classifies typed exceptions into FailureCategory (Architecture §13).

    Closed-list mapping. Adding a new exception type requires architecture amendment.
    """

    def classify(self, exception: BaseException) -> FailureCategory: ...
```

### 19.3 Closed-list classification mapping (canonical per Architecture §13.1 + §13.2)

Per architecture §13 + cross-layer typed errors. **All FailureCategory values come from Architecture §13.1's 16-value enum** (RCG-001 / F-007 reconciliation: AuthenticationError keeps its dedicated `AUTHENTICATION_FAILED` category with `bypass_breaker=True` per Architecture §11.12 + Batch 10 preservation; AuthorizationDeniedError uses `AUTHORIZATION_FAILED`; CertificateMismatchError uses `UNKNOWN` until a typed `CERT_MISMATCH` category is amended into Architecture §13.1):

| Exception class | FailureCategory | Source layer |
|-----------------|-----------------|--------------|
| `CommunicationUnavailableError` | NETWORK_UNAVAILABLE | Communication |
| `TimeoutExhaustedError` (transient ops) | TIMEOUT | Reliability |
| `RateLimitExceededError` | TRANSIENT_IO | Communication |
| `DatabaseUnavailableError` (transient connection) | DATABASE_TRANSIENT | Database |
| `RetryBudgetExhaustedError` | UNKNOWN (terminal — wraps original) | Reliability |
| `VersionConflictError` (OCC) | DATABASE_CONSTRAINT | Database / Application Service |
| `CaseNotFoundError` | BUSINESS_RULE_REJECTED | Application Service |
| `RestoreWindowExpiredError` | BUSINESS_RULE_REJECTED | Application Service |
| `BackupRequiredError` | BUSINESS_RULE_REJECTED | Database / Services |
| `StaleSnapshotError` | DATABASE_CONSTRAINT | Application Service |
| `ImportFailedError` | VALIDATION_ERROR | Services |
| `ServiceInputInvalidError` | VALIDATION_ERROR | Application Service |
| `JsonPathologyError` | VALIDATION_ERROR | Communication |
| `BodyTooLargeError` | VALIDATION_ERROR | Communication |
| `EpochMismatchError` | UNKNOWN (triggers full_resync; not retryable) | Communication |
| `JobNotFoundError` | BUSINESS_RULE_REJECTED | Services |
| `AuthenticationError` | **AUTHENTICATION_FAILED** (`bypass_breaker=True` per §11.12 + Batch 10) | Communication |
| `AuthorizationDeniedError` | AUTHORIZATION_FAILED | Communication / Identity |
| `UNCAuthenticationError` | AUTHENTICATION_FAILED | Services / Communication |
| `CertificateMismatchError` | UNKNOWN (security-event subscribers handle separately) | Communication |
| `PermissionError` | TRANSIENT_IO (current SMB retry assumption preserved per Architecture §13.1) | Services / Communication |
| `OSError` (winerror in known-transient set) | TRANSIENT_IO | Cross-cutting |
| `OSError` (other) | PERMANENT_IO | Cross-cutting |
| `ShareUnreachableError` | SHARE_UNREACHABLE | Services |
| `ShareNotFoundError` | PERMANENT_IO | Services |
| `LoggingSetupError` | CONFIGURATION_INVALID | Logging |
| `ConfigurationCorruptError` | CONFIGURATION_INVALID | Configuration |
| `RoleResolutionError` | CONFIGURATION_INVALID | Configuration / Lifecycle |
| `SchemaMismatchError` | CONFIGURATION_INVALID | Database |
| `PortBindFailureError` | CONFIGURATION_INVALID | Communication |
| `SecretLoadError` | SECRET_UNAVAILABLE | Configuration |
| `EventingInitError` | CONFIGURATION_INVALID | Cross-Cutting |
| `ReliabilityInitError` | CONFIGURATION_INVALID | Cross-Cutting |
| `OperationCancelledError` | UNKNOWN (treated as terminal user-cancel; non-retryable) | Reliability |
| `KeyboardInterrupt` | UNKNOWN (treated as terminal user-cancel; non-retryable) | Python |
| `ServerInitError` (R6-13 init_error active) | UNKNOWN (treated as not-ready by retry policies) | Server |
| `ServerStartingError` (per UI §22.1) | UNKNOWN (treated as not-ready by retry policies) | Communication / Lifecycle |
| `CircuitOpenError` | UNKNOWN (terminal; retry policies handle separately via breaker registry) | Reliability |
| `sqlite3.OperationalError` (FTS5 trigger) | DATABASE_TRANSIENT | Database |
| `sqlite3.OperationalError` ('database is locked') | DATABASE_TRANSIENT | Database |
| `sqlite3.IntegrityError` | DATABASE_CONSTRAINT | Database |
| `ValidationError` (BL) | VALIDATION_ERROR | Business Logic |
| `BusinessRuleError` (BL) | BUSINESS_RULE_REJECTED | Business Logic |

**RCG-001 / F-007 critical invariants preserved**:
- `AuthenticationError → AUTHENTICATION_FAILED` is **distinct** from `AuthorizationDeniedError → AUTHORIZATION_FAILED` (Architecture §13.2 row "AUTHENTICATION_FAILED" + row "AUTHORIZATION_FAILED").
- The `bypass_breaker` decision is encoded **at the RetryPolicy level** (Architecture §11.12 / §11.1's `bypass_breaker: bool` field), reading the per-category default from the FailureClassifier result. Auth failures bypass breaker by default; non-default policies may override.
- `CertificateMismatchError` is mapped to `UNKNOWN` because Architecture §13.1 has no dedicated `CERTIFICATE_MISMATCH` category. Communication consumers handle cert mismatch via the dedicated `security.cert.mismatch` event (per registry §6.1) — NOT via retry classification.
- `OperationCancelledError`, `KeyboardInterrupt`, `ServerInitError`, `ServerStartingError`, `CircuitOpenError` are mapped to `UNKNOWN` because they are **terminal outcomes** outside the retry-decision space, not transient/permanent/security/etc. categories. Consumers detect them by exception type, not by category.

### 19.4 Typed error mapping

- Each layer defines its typed error subclasses.
- `FailureClassifier` configured with closed-list mapping at bootstrap.
- Unknown exception class → defaults to `UNKNOWN` (Architecture §13.1 line 1214) with WARN log; per Architecture §13.2 row "UNKNOWN", "Counts as failure | ERROR | Surface; investigation required" — no retry.

### 19.5 Logging mapping (per-category to severity)

Per Logging future §15.4 + §15.9 + Architecture §13.2 per-category behaviour matrix:
- Each `FailureCategory` value (Architecture §13.1 — 16 values) mapped to log level + event_name + external-reporting decision (per Logging future §15.4 table). The 16-value enum is the canonical input; coarser severity buckets (e.g., "treat as TRANSIENT for log severity") are computed at consumer side, NOT a separate enum.
- **TRANSIENT_IO / TIMEOUT / NETWORK_UNAVAILABLE / SHARE_UNREACHABLE / DATABASE_TRANSIENT / SERIALIZATION_FAILURE / DEADLOCK** → WARN per attempt; ERROR on exhaustion (Architecture §13.2).
- **PERMANENT_IO / VALIDATION_ERROR / BUSINESS_RULE_REJECTED / DATABASE_CONSTRAINT** → ERROR (deterministic — no retry).
- **AUTHENTICATION_FAILED / AUTHORIZATION_FAILED** → ERROR + Sentry (security observability via dedicated `security.*` events per Architecture §6.6).
- **CONFIGURATION_INVALID** → CRITICAL (fatal at boot per Architecture §13.2; logging.fail-loud + LoggingSetupError per Logging future §15.4).
- **SECRET_UNAVAILABLE** → ERROR; per Architecture §13.2: "Retry briefly; if exhausted, surface as identity unavailable".
- **UNKNOWN** → ERROR; per Architecture §13.2: "Surface; investigation required".
- USER_CANCELLED → INFO.
- NOT_READY → WARNING.
- DEGRADED → WARNING.

### 19.6 Retry mapping

- TRANSIENT, NOT_READY → retry per RetryPolicy.
- DEGRADED → retry only if circuit breaker allows.
- PERMANENT, SECURITY, CONFIGURATION, USER_CANCELLED → NO retry.

### 19.7 UI / Communication safe error mapping boundary

Per UI future §22.1 + Communication future §20.1:
- UI presents user-facing message based on `error.code` (typed) + locale.
- Communication maps internal exception → wire `error.code` per typed-error table.
- FailureClassifier provides the bridge: classification informs whether retry surfaces UI message or hidden internally.

### 19.8 No raw traceback classification

Per Logging future §11.7:
- Classification by exception **type** (typed class), NOT by traceback string parsing.
- AST guard: zero `if 'TimeoutError' in traceback_str` patterns.

### 19.9 Integration with Communication / Database / config / auth

| Source | Typed errors | Classification |
|--------|--------------|----------------|
| Communication request | `CommunicationUnavailableError`, `TimeoutExhaustedError`, `AuthenticationError`, `CertificateMismatchError`, `RateLimitExceededError`, `BodyTooLargeError` | TRANSIENT / SECURITY / PERMANENT per table |
| Database startup | `DatabaseUnavailableError`, `SchemaMismatchError` | TRANSIENT / CONFIGURATION |
| Database TX | `VersionConflictError`, audit failures | PERMANENT / TRANSIENT (audit retry policy) |
| Configuration | `ConfigurationCorruptError`, `RoleResolutionError`, `SecretLoadError` | CONFIGURATION |
| Auth | `AuthenticationError`, `AuthorizationDeniedError` | SECURITY |
| Import / export | `ImportFailedError`, `BackupRequiredError`, `StaleSnapshotError`, `ServiceInputInvalidError` | PERMANENT |
| Job | `JobNotFoundError`, `OperationCancelledError` | PERMANENT / USER_CANCELLED |

### 19.10 Forbidden in failure classification

- ❌ Classifying by traceback string.
- ❌ Adding typed error without classification entry.
- ❌ Treating unknown exception as TRANSIENT (default PERMANENT to force explicit).
- ❌ Layer-specific classifier overriding the closed-list.

### 19.11 Acceptance for failure classification

- [ ] `FailureClassifier` Protocol + `FailureCategory` enum (16 values per Architecture §13.1) committed.
- [ ] Closed-list mapping (§19.3) registered at bootstrap.
- [ ] Test: each typed error in §19.3 classifies correctly into its `FailureCategory` value.
- [ ] Test: unknown exception → `FailureCategory.UNKNOWN` + ERROR log (per Architecture §13.2).
- [ ] Test: `FailureCategory` drives `RetryPolicy.retryable_categories` + `RetryPolicy.non_retryable_categories` membership (per Architecture §11.1).
- [ ] Test: AuthenticationError → `AUTHENTICATION_FAILED` → `bypass_breaker=True` (Batch 10 invariant per Architecture §11.12).
- [ ] Test: classification by exception type (not string traceback parsing).

---

## 20. Correlation / IDs Blueprint

> **Cross-references**: architecture §5.11 (event_id) + Logging future §10 (correlation model) + Communication future §11.10 (IdentityContext explicit).

### 20.1 ID types (closed-list)

Per Logging future §10.1 + this blueprint:

| ID | Generator | Lifetime | Propagation |
|----|-----------|----------|-------------|
| `request_id` | Communication assigns at HTTP request boundary | Per request | HTTP headers + IdentityContext |
| `correlation_id` | Communication assigns at boundary; equals request_id at first hop | Per cross-process chain | Headers + envelope + IdentityContext |
| `event_id` | Cross-Cutting Eventing assigns per published event | Per event instance | EventEnvelope.event_id |
| `causation_id` | Caller sets when publishing event B caused by event A | Per event instance | EventEnvelope.causation_id |
| `job_id` | Services & Jobs WorkerPool | Per job | Worker context + log records + events |
| `import_session_id` | Services & Jobs ImportApplicationService | Per import | UI state + log records + events |
| `diagnostic_id` | Logging at error boundary | Per user-error instance | Wire error envelope + log records |

### 20.2 ID format

- All IDs (except `case_id`): UUID4 hex (32 chars lowercase).
- `diagnostic_id`: shortened to 12 hex chars (Logging future §9.9).
- `case_id`: integer primary key (Database).

### 20.3 ID generators in Cross-Cutting

**Location**: `shared_primitives/correlation/`.

```
class CorrelationIds:
    @staticmethod
    def new_request_id() -> str: ...                # uuid.uuid4().hex
    @staticmethod
    def new_correlation_id() -> str: ...
    @staticmethod
    def new_job_id() -> str: ...
    @staticmethod
    def new_import_session_id() -> str: ...
    @staticmethod
    def derive_correlation_id(request_id: str) -> str:
        # When correlation_id absent, equals request_id
        return request_id

class EventIds:
    @staticmethod
    def new_event_id() -> str: ...
```

### 20.4 CorrelationContext frozen dataclass

```
@dataclass(frozen=True)
class CorrelationContext:
    """Bag of correlation IDs for current logical operation.

    Owned by Cross-Cutting (this blueprint).
    Logging consumes via Logging future §9.1.
    Communication assigns request_id / correlation_id at boundary.
    Services / Database / UI propagate via explicit parameters.
    """

    request_id: str | None
    correlation_id: str | None
    event_id: str | None
    job_id: str | None
    import_session_id: str | None
    diagnostic_id: str | None
    user_hash: str | None                            # 16-hex per Logging §16.8
    scope: str | None
```

### 20.5 Propagation across layers

Per Logging future §10.5–§10.9:
- UI action constructs IdentityContext (per UI §7.7) with fresh request_id.
- ApiClient writes `X-Request-Id` + `X-Correlation-Id` headers.
- Server middleware reads + populates IdentityContext + ContextVars (boundary only).
- Application Services propagate via IdentityContext.
- Eventing primitive propagates correlation_id on published events.
- SSE producer carries correlation_id in envelope.
- Client EventStreamClient receives + re-publishes locally.
- UI subscribers see correlation_id in EventEnvelope.

### 20.6 diagnostic_id boundary

Per Logging future §15.10:
- Logging owns diagnostic_id format + generation.
- Cross-Cutting may provide generic `EventIds.new_event_id()` but Logging's `DiagnosticIdGenerator.new()` is the authoritative source for diagnostic_id.

### 20.7 ContextVars NOT business authority

Per Communication future §11.10 corrected + Logging future §10.4:
- ContextVars allowed only at:
  - Communication request middleware (boundary write).
  - Logging correlation adapter (boundary read for log enrichment).
- Cross-Cutting primitives MUST NOT read ContextVars as authority.
- Explicit `CorrelationContext` parameter preferred everywhere else.

### 20.8 Explicit parameters preferred

- All primitives accept `correlation_context: CorrelationContext | None` parameter.
- When None: primitive may inherit from boundary ContextVars (Logging adapter pattern); never as authority for business decision.

### 20.9 Forbidden in correlation

- ❌ Reading ContextVars as authority outside Communication middleware + Logging adapter.
- ❌ Mutating CorrelationContext (frozen dataclass).
- ❌ Re-using request_id across requests / threads.
- ❌ Storing correlation IDs in domain rows (audit columns owned by Database).
- ❌ Generating diagnostic_id outside Logging's generator.

### 20.10 Acceptance for correlation

- [ ] `CorrelationContext` + `CorrelationIds` + `EventIds` committed at `shared_primitives/correlation/`.
- [ ] Test: client UI action → server Application Service log → background job log → published event log → client subscriber log all share same `correlation_id` (5-hop smoke).
- [ ] Test: Communication generates request_id if header absent.
- [ ] Test: ContextVars never read as authority in BL / Services / Database / UI (AST guard).
- [ ] Test: CorrelationContext immutable.

---

## 21. File Safety Contract Approved (path/name only) — AtomicFileOps Excluded

> **Updated by Batch 19B (FC-0002 reconciliation, corrected scope).** Per Manifest §4.6 (closed by Batch 16): File Safety **IS** a Shared Foundation Horizontal contract — `ownership category مُؤَكَّدَة كـ horizontal primitive؛ الشَكل التَنفيذي مَفتوح`. Batch 19B reconciles by approving a **small, focused contract family covering path/name validation only**. **AtomicFileOps remains EXCLUDED** — atomic file write / atomic copy / atomic move / SMB retry / orphan cleanup / compensating delete / upload staging workflow / export workflow / backup write mechanics are owned by their respective owning services (Services & Jobs / Database / Configuration / Reliability), NOT by File Safety. The earlier "decisive exclusion of File Safety entirely" framing (pre-Batch 19B) is retired in favor of "approved-but-narrow contract".

### 21.1 What File Safety owns vs. does NOT own

**File Safety contract owns** (path/name validation only — small contract family):
- `sanitize_user_filename(name)` — strip path separators / NUL / ADS / control chars; reject Windows reserved names; collapse trailing dots/spaces; cap length.
- `assert_inside(candidate, root)` — path containment check (resolve + `is_relative_to`).
- `safe_join(root, *parts)` / `create_safe_path(target_dir, requested_name)` — safe path construction (sanitize → contain → join).
- `is_safe_subfolder_name(name)` — pure validation predicate.
- Traversal rejection (inside `assert_inside`).
- ADS / control-character rejection (inside `sanitize_user_filename` + `assert_inside`).
- Reserved Windows name rejection (CON / PRN / AUX / NUL / COM1-9 / LPT1-9 — inside `sanitize_user_filename`).
- Allowed-root validation helpers (`assert_inside_any(candidate, roots)`).

**File Safety does NOT own** (consumed by owning services who do their OWN orchestration):
- ❌ Atomic file write (`.tmp` + fsync + `os.replace`).
- ❌ Atomic copy / atomic move.
- ❌ `os.replace` workflows.
- ❌ SMB retry orchestration.
- ❌ Orphan cleanup / compensating delete.
- ❌ Upload staging workflow (lifecycle, quarantine, rollback).
- ❌ Export workflow (write + retry + cancel).
- ❌ Backup write mechanics (F-012 atomic backup; F-038 primary→fallback retry).
- ❌ F-012 SMB-unsafe-target rejection at write-call boundary (the **policy** is owned by Services + Communication + UI per Manifest; the **runtime check** is enforced by the owning service's atomic-write code path, NOT inside File Safety).

**Atomic / operational ownership** (per Manifest §3.2 + §4 ownership decisions, unchanged by this batch):
- **Services & Jobs / FileService** owns file operation orchestration (atomic write/copy/move).
- **Services & Jobs / UploadStagingService** owns staging workflow (Manifest §4.18).
- **Services & Jobs / ExportApplicationService** owns export write orchestration.
- **Database** owns backup write mechanics (F-012 atomic backup; F-038 primary→fallback).
- **Reliability primitive** (this blueprint) owns retry / backoff policies (`SMB_FILE_OPERATION_RETRY`, `ATOMIC_FILE_REPLACE_RETRY`, `BACKUP_RETRY`, `EXPORT_WRITE_RETRY` — see §16.4).
- **File Safety** is consumed by all of the above for **path validation only** — never for write / copy / move orchestration.

### 21.2 Concern → owner mapping (canonical)

| Concern | Owner | What File Safety provides |
|---------|-------|---------------------------|
| Path containment (`assert_inside`) | **File Safety contract** | The full implementation. |
| Filename sanitization (`sanitize_user_filename`) | **File Safety contract** | The full implementation. |
| Safe path construction (`create_safe_path` / `safe_join`) | **File Safety contract** | The full implementation. |
| Traversal / ADS / control-char / reserved-name rejection | **File Safety contract** | Embedded in the validation methods above. |
| Allowed-roots validation helpers (`assert_inside_any`) | **File Safety contract** | The full implementation. The allowed-roots **data** lives in Configuration (Manifest §4.10); File Safety enforces per call. |
| **Atomic file write** (`.tmp` + fsync + `os.replace`) | **The owning service** (Database backup / Logging rotation / Configuration save / Services export). Reliability primitive provides retry policy. | Path validation only (sanitize + assert_inside on the target before the write). |
| **Atomic copy / atomic move** | **Services & Jobs / FileService** + per-use-case service (UploadStagingService, ExportApplicationService). Reliability provides retry policy. | Path validation only (sanitize + assert_inside on source + target before the operation). |
| **SMB retry** | **Reliability primitive** (`SMB_FILE_OPERATION_RETRY` policy per §16.4); orchestration in the owning service. | Nothing — File Safety does NOT execute retries. |
| **Orphan cleanup / compensating delete** | **The owning service** (UploadStagingService for staged orphans; ExportApplicationService for partial export). | Path validation only (assert_inside on the target before unlink). |
| **Upload staging workflow** | **Services & Jobs / UploadStagingService** (Manifest §4.18 + Services future §13). | Path validation only at staging-directory boundaries. |
| **Export workflow** | **Services & Jobs / ExportApplicationService** + Formatter (Services future §12). | Path validation only at output-path boundary. |
| **Backup write mechanics** (F-012 + F-038) | **Database** (Database future §X). Reliability provides BACKUP_RETRY. | Path validation only at backup-directory boundary. |
| **F-012 SMB-unsafe-target policy** | **Services + Communication + UI** (per Manifest); **runtime check** at the write call lives in the owning service's atomic-write code path. | Nothing — the SMB-guard runtime check is NOT inside File Safety. |
| **File validation** (Excel formula injection, attachment scanning, content-type) | **Services & Jobs / ImportApplicationService + BL**. | Nothing — content scanning is not File Safety's scope. |

### 21.3 Package location

- ❌ **`Code/shared_primitives/file_safety/` MUST NOT exist.** This package is reserved for Eventing + Reliability + the §22.11-authorized supporting contracts.
- ✅ **`Code/utils/file_safety/` IS the File Safety contract package** (Batch 19B + Manifest §4.6).
- The two packages are distinct; neither is a sub-package of the other; neither imports the other internally (consumers compose at use sites — see §21.4).

### 21.4 Cross-Cutting (this blueprint) does NOT take ownership of File Safety

- File Safety contracts live in `Code/utils/file_safety/` per Manifest §4.6 — NOT here.
- This blueprint's `shared_primitives/` package MUST NOT import from `utils/file_safety/` for its own internal use (Eventing + Reliability are pure-typed primitives; they do not perform file I/O).
- Conversely, `utils/file_safety/` MUST NOT import from `shared_primitives/` (kept package-independent so Lifecycle bootstrap ordering stays simple).
- Composition: a consumer that needs both Reliability (for retry) AND File Safety (for path validation) AND its own atomic-write code paths combines them at the consumer call site:
  ```
  # Example pattern — owning service composes
  safe_target = file_safety.create_safe_path(self._backup_dir, requested_name)  # File Safety: validate
  result = retry_executor.run(BACKUP_RETRY, lambda: self._do_atomic_write(safe_target, payload))  # Reliability: retry; service: atomic write
  ```
  File Safety NEVER orchestrates the write; the owning service does.

### 21.5 AtomicFileOps remains EXCLUDED

- ❌ **`Code/shared_primitives/file_safety/atomic_file_ops.py` MUST NOT exist** (per §21.3 reservation).
- ❌ **`Code/utils/file_safety/_internals/atomic.py` MUST NOT exist** — atomic write is NOT a File Safety primitive concern. Each owning service implements its own atomic-write code path (typically a small private helper inside the service module).
- ❌ **No `FileSafetyContract.atomic_write_bytes` / `atomic_write_text` method exists** — the Protocol surface in §21.8 is path/name-only.
- ❌ **No `AtomicFileOps` Protocol exists anywhere** — neither in `shared_primitives/`, `utils/file_safety/`, nor any layer. The pattern of "tmp + fsync + os.replace" is implemented per-owner in each owning service (Database backup; Logging rotation; Configuration save; Services export). Reliability provides the retry policy each owner consumes.
- The earlier (pre-Batch-19B-correction) framing that placed `atomic_write_bytes` / `atomic_write_text` inside `FileSafetyContract` is RETIRED. It was over-broad: it conflated path validation (a generic horizontal concern) with write orchestration (an owning-service concern that depends on the service's transaction discipline, retry policy, lifecycle, and recovery semantics).

### 21.6 Forbidden in File Safety boundary

- ❌ Adding `Code/shared_primitives/file_safety/` to the codebase.
- ❌ Adding `atomic_write_*` / `atomic_copy_*` / `atomic_move_*` / `os.replace` / SMB-retry methods to `FileSafetyContract` (those are owning-service concerns; File Safety is path/name only).
- ❌ Cross-Cutting Primitives Package (`shared_primitives/`) silently importing File Safety from `utils/file_safety/` for its own internal use.
- ❌ Reimplementing path containment / filename sanitization / safe-path construction in any layer (must consume the `utils/file_safety/contract.FileSafetyContract` API).
- ❌ File Safety taking on upload staging orchestration / export workflow / backup mechanics / orphan cleanup (those are owning-service concerns).
- ❌ File Safety enforcing the F-012 SMB-unsafe-target policy at write call boundary (the runtime check lives in the owning service's atomic-write code path; the policy itself lives in Services + Communication + UI per Manifest §4).
- ❌ File Safety wrapping retry semantics (Reliability primitive owns retry; File Safety methods raise typed exceptions, never retry).
- ❌ Module-level instantiation of the File Safety concrete (consumers receive `FileSafetyContract` via constructor injection from Lifecycle composition root).

### 21.7 Acceptance for File Safety boundary

- [ ] `Code/shared_primitives/file_safety/` does NOT exist (forbidden per §21.3).
- [ ] `Code/utils/file_safety/` exists with the `FileSafetyContract` Protocol per §21.8 + tree per §21.9.
- [ ] `FileSafetyContract` Protocol surface contains ONLY path/name methods (no `atomic_write_*` / `atomic_copy_*` / `atomic_move_*` / SMB-retry methods).
- [ ] Each layer that historically reimplemented path containment / sanitization migrates per §21.10.
- [ ] Each owning service implements its OWN atomic-write code path (Database backup; Logging rotation; Configuration save; Services export) — a small private helper per service, NOT a shared atomic-write module.
- [ ] Each atomic-write code path consumes Reliability's RetryExecutor with the appropriate named policy (`SMB_FILE_OPERATION_RETRY`, `ATOMIC_FILE_REPLACE_RETRY`, `BACKUP_RETRY`, `EXPORT_WRITE_RETRY` — per §16.4).
- [ ] Each atomic-write code path validates target path via `FileSafetyContract.assert_inside` / `create_safe_path` BEFORE the write (path validation is the only File Safety boundary).
- [ ] Static check: zero `atomic_write_bytes` / `atomic_write_text` symbols anywhere in `utils/file_safety/` or `FileSafetyContract`.
- [ ] Static check: every consumer receives `FileSafetyContract` via constructor injection (no module-level concrete construction).

### 21.8 `FileSafetyContract` Protocol (canonical API — Batch 19B authoritative, path/name only)

The File Safety contract exposes a small, focused Protocol surface consumed by every layer that handles paths or filenames. The implementation MUST live at `Code/utils/file_safety/contract.py`. **No write / copy / move methods exist on this Protocol** — those are owning-service concerns per §21.5.

```python
# Code/utils/file_safety/contract.py — Batch 19B authoritative (path/name only)
from pathlib import Path
from typing import Iterable, Protocol


class FileSafetyContract(Protocol):
    # ---- Path containment ----
    def assert_inside(self, candidate: Path, root: Path) -> Path:
        """Resolve candidate; raise PathTraversalError if not strictly inside root.
        Returns the resolved candidate (caller may reuse the resolved form).
        Implementation MUST use Path.resolve(strict=False) then is_relative_to,
        following symlinks per OS semantics. ADS streams (Windows ':' suffix) and
        control chars are rejected before resolution. Pure validation — never
        performs file I/O.
        """
        ...

    def assert_inside_any(self, candidate: Path, roots: Iterable[Path]) -> Path:
        """Like assert_inside, but accepts a set of allowed roots. Raises
        PathTraversalError if candidate is not inside any of them. Allowed-roots
        data is owned by Configuration (Manifest §4.10); this method enforces
        per call. Pure validation — never performs file I/O.
        """
        ...

    # ---- Filename sanitization ----
    def sanitize_user_filename(self, name: str) -> str:
        """Strip path separators (/, \\), NUL, ADS markers (':'), control chars
        (0x00-0x1F + 0x7F); reject Windows reserved names (CON, PRN, AUX, NUL,
        COM1-9, LPT1-9 — case-insensitive); collapse trailing dots/spaces; cap
        at 200 codepoints. Raises InvalidFilenameError if no valid name remains.
        Pure validation — never performs file I/O.
        """
        ...

    def is_safe_subfolder_name(self, name: str) -> bool:
        """True if `name` passes sanitize_user_filename without modification AND
        contains no path separators. Pure check — never raises, never performs
        file I/O.
        """
        ...

    # ---- Path construction ----
    def create_safe_path(self, target_dir: Path, requested_name: str) -> Path:
        """Sanitize requested_name, then assert_inside the result against
        target_dir. Returns the safe full path. Raises on either sanitize
        failure or containment failure. Pure validation — never performs file I/O.
        """
        ...

    def safe_join(self, root: Path, *parts: str) -> Path:
        """Sanitize each part (rejecting separators / NUL / ADS / control chars
        and reserved names), join under root, then assert_inside. Returns the
        safe full path. Raises on any sanitize or containment failure. Pure
        validation — never performs file I/O.
        """
        ...
```

**Concrete implementation** (single concrete; not multiple): `Code/utils/file_safety/concrete.py` exposes `DefaultFileSafety()` returning an instance satisfying `FileSafetyContract`. Consumers receive the contract via constructor injection. **NEVER** import the concrete; **NEVER** instantiate at module top-level. Composition root (Lifecycle Phase 2 per Lifecycle future §8.5) constructs once and threads through.

**Typed exceptions** (in `Code/utils/file_safety/errors.py`):
- `FileSafetyError(Exception)` — base class; classified via Reliability primitive's FailureClassifier as `FailureCategory.PERMANENT_FAILURE` (no retry — these are validation failures, not transient I/O issues).
- `PathTraversalError(FileSafetyError)` — `assert_inside` / `assert_inside_any` failed.
- `InvalidFilenameError(FileSafetyError)` — `sanitize_user_filename` rejected the name.

**No `UnsafeWriteTargetError` exists** — File Safety does not perform writes, so there is no write-target failure for File Safety to classify. Owning services define their own typed errors for write/copy/move failures (e.g., Database `BackupWriteError`, Services `UploadStagingError`).

**Why this Protocol surface is path/name-only**:
- Path validation is a **pure horizontal concern**: every layer that constructs a path needs the same validation rules (sanitize + contain). Centralizing prevents drift.
- Atomic write is a **per-owner orchestration concern**: it depends on the service's transaction discipline (Database's WAL hooks vs. Logging's rotation timing vs. Configuration's settings save), retry policy (BACKUP_RETRY vs. EXPORT_WRITE_RETRY vs. ATOMIC_FILE_REPLACE_RETRY), failure recovery (rollback vs. compensating delete vs. orphan cleanup), and lifecycle (boot-time settings save vs. job-driven export vs. periodic rotation). Folding these into a single horizontal helper would either over-constrain owners or under-serve them.
- Reliability owns retry. File Safety owns validation. Owning services own orchestration. The three primitives compose at the consumer call site.

### 21.9 Package location and tree (`Code/utils/file_safety/`)

```
Code/utils/file_safety/
├── __init__.py            # exports FileSafetyContract + typed errors only (NEVER concrete)
├── contract.py            # FileSafetyContract Protocol (per §21.8 — path/name only)
├── concrete.py            # DefaultFileSafety() factory + concrete class
├── errors.py              # FileSafetyError + 2 subclasses (PathTraversalError, InvalidFilenameError)
└── _internals/
    ├── __init__.py        # private — consumers MUST NOT import from _internals/
    ├── containment.py     # assert_inside / assert_inside_any implementations
    └── sanitize.py        # sanitize_user_filename / is_safe_subfolder_name + reserved-name registry
```

**No `_internals/atomic.py` exists** — atomic write is owning-service concern (per §21.5).
**No `_internals/windows_smb.py` exists** — F-012 SMB-guard runtime check lives in the owning service's atomic-write code path (per §21.5 + §21.2 SMB row).

Tests mirror at `Code/tests/utils/file_safety/` per repository convention.

**Why `utils/`, not a new top-level folder**:
- The current code already has `utils/path_safety.py` — Batch 19B §21.10 migration replaces that module with this small contract package without inventing a new top-level location.
- `utils/` is treated as a horizontal namespace by the existing layer architecture; adding `utils/file_safety/` is consistent.
- A new top-level package would invent a third "horizontal package" tier alongside `shared_primitives/` and `utils/` — undesired complexity given Manifest §4.6 leaves "module / folder / cross-cutting library" all valid.

### 21.10 Migration from current `utils/path_safety.py`

| Current code symbol | New canonical home | Migration step |
|---------------------|--------------------|----------------|
| `utils/path_safety.assert_inside(...)` | `FileSafetyContract.assert_inside` | Replace direct calls with injected `FileSafetyContract.assert_inside`. |
| `utils/path_safety.sanitize_user_filename(...)` | `FileSafetyContract.sanitize_user_filename` | Same. |
| `utils/path_safety.is_safe_subfolder_name(...)` | `FileSafetyContract.is_safe_subfolder_name` | Same. |
| `utils/path_safety.create_safe_path(...)` | `FileSafetyContract.create_safe_path` | Same. |
| Ad-hoc `.tmp` + `os.replace` patterns in Database backup / Logging rotation / Configuration save / Services export | **Stays in the owning service** (NOT moved to File Safety). The owning service implements its own atomic-write helper, validates the target path via `FileSafetyContract.assert_inside` / `create_safe_path` BEFORE the write, and wraps the write in Reliability's `RetryExecutor` with the appropriate named policy. | Each owner already owns this pattern — no module-level migration is needed beyond switching from `utils/path_safety.assert_inside` to `FileSafetyContract.assert_inside` for the validation step. |
| F-012 SMB-guard runtime check | **Stays in the owning service's atomic-write code path** (Database backup; UploadStagingService writes; etc.). | The policy itself lives in Services + Communication + UI (per Manifest §4); the runtime rejection at the write boundary lives where the write happens. File Safety does NOT centralize this. |

**Removal gate** (matches Manifest §11 removal-gate discipline): `utils/path_safety.py` retires only after every consumer migrates to `FileSafetyContract`. Until then, `utils/path_safety.py` may delegate to `utils/file_safety/` (compatibility shim per Manifest §6.4 + this blueprint §22). A static check fails the build if any non-shim code imports from `utils/path_safety` after the gate.

### 21.11 Batch 19B closure marker (FC-0002, corrected scope)

The "decisive exclusion of File Safety entirely" framing in earlier drafts of §21 (pre-Batch 19B) is retired. The over-broad "File Safety owns atomic write" framing (initial Batch 19B draft) is also retired. The corrected, canonical scope is:
- **File Safety contract IS APPROVED** as a Shared Foundation Horizontal contract per Manifest §4.6 (closed by Batch 16) — but **narrowly scoped to path/name validation only** (sanitize + contain + safe-join + reserved-name + ADS/control-char + traversal rejection).
- **File Safety lives at `Code/utils/file_safety/`** — separate package from `Code/shared_primitives/`. The two are distinct Shared Foundation contracts.
- **AtomicFileOps remains EXCLUDED** — atomic write / copy / move / SMB retry / orphan cleanup / compensating delete / upload staging workflow / export workflow / backup write mechanics are owned by their respective owning services (Services & Jobs / Database / Configuration), with retry policy from the Reliability primitive. File Safety is consumed by all of them for path validation only.
- The `FileSafetyContract` Protocol per §21.8 contains **only path/name methods** — no `atomic_write_*` / `atomic_copy_*` / `atomic_move_*` / SMB-retry methods.

This closes external-auditor finding **FC-0002** with the correct scope. See `audit/batch_19B_closure.md`.

### 21.12 Roadmap note — package boundary (do NOT conflate `shared_primitives/` with `utils/file_safety/`)

> **Forward-looking note for the roadmap author and AI rewrite implementer.** This is not an active issue today; it is a tripwire to keep in mind when the Master Implementation Roadmap and downstream tasks are authored.

`Code/utils/file_safety/` IS a Shared Foundation package (per Manifest §4.6 + §22.12 amendment). However, **it is NOT part of `shared_primitives/events/` or `shared_primitives/reliability/`** — it is a **separate** Shared Foundation package alongside the Cross-Cutting Primitives Package, not a sub-package of it. The two must not be conflated:

```
Code/shared_primitives/      = Eventing + Reliability + adjunct Protocol contracts (per §22.11)
Code/utils/file_safety/      = File Safety Shared Foundation contract (path/name validation only)
```

The roadmap author / AI implementer MUST:
- Place File Safety files under `Code/utils/file_safety/` per §21.9 tree — **NOT** under `Code/shared_primitives/file_safety/` (forbidden per §21.3 — would violate the Cross-Cutting Primitives Package boundary).
- Treat the two packages as independent at composition time: a consumer that needs both Reliability (retry) AND File Safety (path validation) injects both Protocols separately and composes them at the call site (validate → retry-wrap → owning-service atomic write).
- Resist any temptation to "consolidate" by moving File Safety inside `shared_primitives/` to reduce package count — the package boundary is intentional and load-bearing per §22.11 + §22.12 architecture amendments.
- Keep the two roots in separate roadmap milestones if helpful (Cross-Cutting Primitives Package milestone vs. File Safety contract milestone) so the implementer never confuses one for the other.

Cross-reference: Cross-Cutting Architecture §22.12 + this blueprint §21.3 + §21.9.

---

## 22. Compatibility Migration

> **Cross-references**: architecture §10 (eventing forbidden patterns) + §17 (reliability forbidden patterns) + §22 (review notes) + Manifest §6 anti-patterns.

### 22.1 Migration targets

The following current patterns retire via compatibility shims:

| Current pattern | Compatibility shim | Removal gate |
|-----------------|---------------------|---------------|
| `utils/event_bus.py` raw-string publish/subscribe | `shared_primitives/events/compatibility_event_bus.py` + `shared_primitives/compatibility/legacy_event_bus_adapter.py` | Zero raw-string event publish/subscribe in production code |
| Raw event strings (`event_bus.publish('cases.added', ...)`) | Same as above | Same |
| Direct widget publish/subscribe | UI migration step (per UI blueprint §28) | All UI screens use Gateway-injected publisher |
| Ad-hoc retry loops (`for attempt in range(N)`) | `shared_primitives/reliability/retry_executor.py` (no shim — direct migration) | Zero retry loops outside RetryExecutor |
| Existing `utils/circuit_breaker.py` | `shared_primitives/compatibility/legacy_circuit_breaker_adapter.py` | All breakers registered in BreakerRegistry |
| Direct `QMetaObject.invokeMethod` marshalling | `shared_primitives/threading/main_thread_dispatcher.py` (UI-side concrete) | Zero direct invokeMethod outside MainThreadDispatcher concrete |
| Custom cancel flags (boolean) | `shared_primitives/threading/cancel_token.py` | Zero boolean cancel flags in workers |
| Raw progress dictionaries | `shared_primitives/threading/progress_callback.py` | Zero raw dict callbacks |
| `from utils.event_bus import event_bus; event_bus.publish(...)` | `shared_primitives/events/compatibility_event_bus.py` re-exports old API | Zero direct `from utils.event_bus` outside compatibility |

### 22.2 legacy_event_bus_adapter.py

**Location**: `shared_primitives/compatibility/legacy_event_bus_adapter.py`.

Re-exports current `utils/event_bus.py` API:
- `publish(name, **kwargs)` accepting raw-string + dict (DEPRECATED).
- `subscribe(name, handler)` accepting raw-string (DEPRECATED).
- `unsubscribe(handler)` (DEPRECATED).

Internal: maps raw-string + dict to typed `EventEnvelope` via lookup in `EventRegistry`. Logs DEPRECATION_WARN on each call.

**Removal gate**: zero raw-string event publish/subscribe in production code.

### 22.3 legacy_circuit_breaker_adapter.py

**Location**: `shared_primitives/compatibility/legacy_circuit_breaker_adapter.py`.

Re-exports current `utils/circuit_breaker.py` API:
- `CircuitBreaker(name)` constructor (legacy signature).
- Internal: registers in `BreakerRegistry` if not already; delegates to typed `CircuitBreaker` from §17.

**Removal gate**: all breakers registered explicitly in `BreakerRegistry.register()` at composition time; legacy `CircuitBreaker(name)` constructor unused.

### 22.4 removal_gates.py

**Location**: `shared_primitives/compatibility/removal_gates.py`.

Per-shim removal-gate condition definitions:
- Each shim file references a removal gate dataclass.
- CI removal-gate-check imports this and verifies condition.

### 22.5 Static checks per shim

| Shim | Static check |
|------|--------------|
| Raw event strings | `tests/static/primitives/test_no_raw_event_strings.py` (regex grep) |
| Direct widget publish | `tests/static/ui/test_no_widget_event_publish.py` |
| Ad-hoc retry loops | `tests/static/primitives/test_no_retry_loops.py` (AST scan for `for attempt in range`) |
| Custom CircuitBreaker | `tests/static/primitives/test_no_inline_breaker.py` |
| Direct `QMetaObject.invokeMethod` | `tests/static/threading/test_no_direct_invokeMethod.py` |
| Custom cancel flags | `tests/static/threading/test_no_boolean_cancel_flags.py` |
| Raw progress dicts | `tests/static/threading/test_typed_progress_only.py` |
| `from utils.event_bus` outside compat | `tests/static/primitives/test_no_legacy_event_bus_import.py` |

### 22.6 Test proving no new dependencies

Per spec rule 22:
- Each shim has `tests/integration/compatibility/test_<shim>_no_new_consumers.py`.
- Test fails if any non-`compatibility/` file references the shim's API.
- Forces new code to use the typed primitives.

### 22.7 No shim is target architecture

Per architecture §22 review notes + Lifecycle blueprint §24 + UI blueprint §3.5 (compatibility removal gate pattern):
- Compatibility shims are migration-only.
- New code MUST NOT depend on shims.
- After removal gate met: shim deleted within 1 release cycle.

### 22.8 Per-shim retirement sequence

Per §25 migration sequencing:
1. Static check baseline in WARNING mode.
2. Implement primitive (typed publisher / executor / dispatcher / etc.).
3. Implement compatibility adapter.
4. Migrate consumers progressively (per layer blueprint sequencing).
5. Static check escalates from WARNING to ERROR when consumer count reaches zero.
6. After 1 release cycle: shim file deleted.

### 22.9 Forbidden in compatibility migration

- ❌ Permanent dual architecture (shims as target).
- ❌ New code depending on a shim.
- ❌ Shim without removal gate.
- ❌ Shim without static check.
- ❌ Shim without test proving no new dependencies.
- ❌ Shim modifying its own removal condition implicitly.

### 22.10 Acceptance for compatibility migration

- [ ] Each shim documented in §22.1 with removal gate.
- [ ] CI removal-gate-check active for each shim.
- [ ] Test: production code (non-`compatibility/`) does not import shim modules.
- [ ] Test: removal gate triggers warning when condition met.
- [ ] After migration: zero shim files remain.

---

## 23. Static / CI Enforcement Blueprint

> **Cross-references**: architecture §10 + §17 + per-section Forbidden subsections + Manifest §6 anti-patterns.

### 23.1 Forbidden patterns (CI greps fail build)

| Pattern | Where | Reason | Tool |
|---------|-------|--------|------|
| `event_bus.publish("...")` raw string | Production code (outside `shared_primitives/compatibility/`) | Architecture §10 + §3.3 | grep |
| `event_bus.subscribe("...")` raw string | Same | Same | grep |
| Raw event-name string literal in publish/subscribe call | Production code | Closed-list registry | regex |
| `from utils.event_bus` import | Production code (outside compatibility/) | Architecture §22 (legacy retirement) | grep |
| `from utils.circuit_breaker` import | Production code (outside compatibility/) | Same | grep |
| UI widget calling `EventPublisher.publish` directly | `ui/windows/*` (widgets only — actions/state allowed) | Manifest §6 + UI §20.4 | AST |
| `from PyQt6` in `shared_primitives/events/*` | Cross-Cutting primitives | UI implements concrete adapter; primitive is Protocol-only | grep |
| `from PyQt6` in `shared_primitives/reliability/*` | Cross-Cutting primitives | Same | grep |
| `from PyQt6` in `shared_primitives/correlation/*` | Cross-Cutting primitives | Same | grep |
| `from fastapi` / `uvicorn` in `shared_primitives/` | Cross-Cutting primitives | Communication owns transport | grep |
| `@app.get` / `@router.get` in `shared_primitives/` | Cross-Cutting primitives | Same | grep |
| Raw SQL string in `shared_primitives/` | Cross-Cutting primitives | Database boundary | regex |
| `business_logic.X` direct call in `shared_primitives/` | Cross-Cutting primitives | BL via Application Service | grep |
| `for attempt in range(` retry loop | Production code (outside `shared_primitives/reliability/retry_executor.py`) | Architecture §17 | AST |
| `time.sleep(N)` blocking call for retry/backoff | Production code (outside RetryExecutor controlled backoff) | Architecture §17 | AST |
| `class CircuitBreaker:` definition | Production code (outside `shared_primitives/reliability/circuit_breaker.py`) | Architecture §17 | grep |
| `QThread.terminate()` | Anywhere | Snake.md 5.7 | grep |
| `os._exit(` from worker code | Production worker code | Cooperative cancellation only | AST |
| Direct `QMetaObject.invokeMethod` outside UI compose | `shared_primitives/`, `services/`, `communication/`, etc. | UI compose owns concrete dispatcher | grep |
| Boolean cancel flag (`self._cancelled = bool`) in worker | Worker classes | Use CancelToken | AST heuristic |
| Raw `dict[str, Any]` ProgressCallback signature | Production code | Use typed ProgressUpdate | AST |
| `globals()[` mutation | `shared_primitives/` | Architecture Rules §7.1 | grep |
| Module-level `_event_bus` instance | Production code | Injected only | grep |
| New file in `utils/` for primitive | Codebase | shared_primitives/ only | git diff check |
| Implementation file inside `layers/` | Codebase | Documentation only | path allowlist |
| ContextVar identity authority read in primitive | `shared_primitives/` (except correlation_context_adapter) | Communication §11.10 corrected | AST |
| New event_name not in registry | Codebase | Closed-list per §7 | registry diff check |
| Adding payload schema without `payload_schema_version` bump | Codebase | Architecture §6 | registry diff check |
| Subscriber lambda registration | Production code | Architecture §10 | AST |
| Committed-state event published without `publish_after_commit` | Application Service code | Architecture §7 + §11 | AST |
| Event payload containing DB session / connection | Production code | Architecture §6.9 | AST + runtime |
| Event payload containing PyQt widget | Production code | Same | AST |
| Event payload containing raw secret | Production code | Logging future §11 + architecture §6.9 | runtime fuzz test |

### 23.2 Module size enforcement

Per Architecture Rules + previous blueprint pattern:
- Per-file warning: > 500 lines.
- Per-file failure: > 800 lines.
- Each Protocol file ≤ 200 lines.

### 23.3 Boundary import enforcement

`import-linter` config:
- `shared_primitives/events/*` does NOT import `01_ui/*`, `04_communication/*`, `02_database/*`, BL, Services internals.
- `shared_primitives/reliability/*` does NOT import `01_ui/*`, transport, DB internals, BL.
- `shared_primitives/threading/*` does NOT import PyQt or layer internals.
- `shared_primitives/correlation/*` is dependency-free (only `uuid`, `secrets`, `dataclasses`).
- `shared_primitives/contracts/*` is dependency-free.

### 23.4 No layers/ implementation code

Per §4 + spec rule 1:
- CI grep: zero `.py` files added under `layers/` (only `.md` documentation).
- This blueprint file is `.md`; that's allowed.
- Source code path allowlist enforced.

### 23.5 No new utils/ dumping ground

Per §4.3:
- CI grep: zero NEW files under `Code/utils/` in primitive-related commits.
- Existing files retire to layer-specific or `shared_primitives/`.

### 23.6 Forbidden in static / CI

- ❌ Disabling a CI check without explicit approval marker.
- ❌ Adding pattern to allow-list without approval.
- ❌ AST guard regression.

### 23.7 Acceptance for static / CI

- [ ] Each row in §23.1 covered by CI rule.
- [ ] CI fails build on any forbidden pattern.
- [ ] Module size warnings + failures enforced.
- [ ] `import-linter` config covers `shared_primitives/` boundary rules.
- [ ] Compatibility shim removal gates active.
- [ ] Path allowlist enforces no .py under `layers/`.

---

## 24. Testing Blueprint

> **Cross-references**: architecture §20 (Acceptance Criteria) + spec §24. Categories: unit, integration, static/CI, failure-injection, concurrency, property/fuzz for redaction, UI-thread smoke with fake dispatcher, client/server event smoke.

### 24.1 Test categories

| Category | Description | Where |
|----------|-------------|-------|
| **Unit** | Per-primitive logic (EventEnvelope construction, RetryPolicy fields, FailureClassifier mapping, ID generators) | `tests/unit/primitives/` |
| **Integration** | EventBus dispatch + RetryExecutor + CircuitBreaker end-to-end | `tests/integration/primitives/` |
| **Static / CI** | grep + AST + import-linter | `tests/static/primitives/` |
| **Failure-injection** | Subscriber crash, breaker transitions, cancel mid-retry, post-commit on TX rollback | `tests/failure_injection/primitives/` |
| **Concurrency** | Race conditions in publisher/subscriber, breaker state transitions, weak-ref cleanup | `tests/concurrency/primitives/` |
| **Property / Fuzz** | Event payload redaction (synthetic secrets in payload → never appear in serialized form) | `tests/fuzz/primitives/` |
| **UI-thread smoke** | Main-thread dispatcher with fake Qt | `tests/ui_thread/primitives/` |
| **Client/server event smoke** | Cross-process event flow via Communication SSE wiring | `tests/integration/distributed/events/` |

### 24.2 Per-guarantee test matrix

| Guarantee | Test type | What it proves | Required before coding? |
|-----------|-----------|-----------------|--------------------------|
| Event schema validation | Unit | Synthetic mismatched payload raises at publish | YES |
| Event registry closed-list | Static + integration | Free-form event_name → UnknownEventError | YES |
| Publisher failure isolation | Failure-injection | One subscriber raises; others still invoked | YES |
| Unsubscribe safety (WeakRef) | Concurrency | Owner GC'd → subscription auto-released | YES |
| Duplicate / idempotency behavior | Integration | Same event_id delivered twice → subscriber may dedup | YES |
| Post-commit event discipline | Failure-injection | TX rollback → no committed-state event published | YES |
| No phantom event on rollback | Failure-injection | Same as above | YES |
| Main-thread dispatcher | UI-thread smoke | Background-thread invoke → main-thread execution | YES |
| Destroyed widget safety | Failure-injection | Subscriber widget destroyed mid-dispatch → silent skip + DEBUG | YES |
| Cancellation propagation | Integration | Cancel during retry → exits at attempt boundary | YES |
| No forced termination | Static + integration | No `QThread.terminate()` anywhere | YES |
| Progress callback throttling | Concurrency | High-frequency progress capped per UI policy; final always delivered | YES |
| Retry transient success | Integration | Transient failure → retry → success on attempt 2 | YES |
| Retry permanent no retry | Unit | PERMANENT failure → no retry; raise immediately | YES |
| Timeout cancellation | Integration | Timeout exhausted → CancelToken signaled if cancellation_supported | YES |
| Circuit breaker open/half-open/closed | Integration | State transitions per failure_threshold + recovery_timeout | YES |
| Nested retry guard | Concurrency | Inner retry while outer in flight → `nested_retry.detected` event + WARN | YES |
| Correlation ID propagation | Integration smoke | 5-hop chain (UI → ApiClient → server Application Service → background job → published event → client subscriber) shares correlation_id | YES |
| No raw event strings | Static / AST | Grep returns zero `event_bus.publish('STRING')` outside compatibility/ | YES |
| No secrets in event payloads | Fuzz | Synthetic secret in payload → not in serialized envelope (Logging redactor on subscriber side) | YES |
| Compatibility adapter behavior | Integration | Legacy `event_bus.publish('cases.added', ...)` still works during migration; emits DEPRECATION_WARN | YES |
| Static checks (each row §23.1) | CI | Build fails on forbidden pattern | YES |
| Subscriber lambda rejected | Static | Lambda subscriber raises at registration | YES |
| Local-function subscriber WARN | Concurrency | Local function subscriber emits WARN log (F-004 preserved) | YES |
| Bound-method-of-local-class WARN | Concurrency | EVT-02 preserved | YES |
| Slow subscriber WARN | Concurrency | Subscriber > 100 ms emits `eventing.slow_subscriber` event | YES |
| Cross-process event delivery | Distributed smoke | Event with is_cross_process=True transported via SSE to client subscriber | YES |
| F-13 missing monotonic_ts | Integration | Communication publishes `change_log.invariant_violation` event | YES |

### 24.3 Test infrastructure

- **FakeEventBus**: per-test instance; records published envelopes; invokes subscribers synchronously.
- **FakeMainThreadDispatcher**: invokes synchronously (no Qt event loop in test).
- **FakeRetryExecutor**: configurable success / failure sequence per attempt.
- **FakeCircuitBreaker**: forced state transitions for breaker-state tests.
- **FakeFailureClassifier**: configurable per-test classification mapping.
- **FakeCorrelationContext**: synthetic IDs for propagation tests.
- **FakeCommunicationServer / FakeApiClient**: SSE wire mocking for distributed smoke.

### 24.4 Acceptance for testing

- [ ] Per row in §24.2: at least one passing test in appropriate category.
- [ ] Test infrastructure (§24.3) committed under `tests/fakes/primitives/`.
- [ ] Distributed event smoke runs in CI (when Communication implementation lands).
- [ ] Fuzz test covers payload redaction baseline.

---

## 25. Migration Sequencing Blueprint

> **Cross-references**: spec §25 + per-layer migration sequencing (Lifecycle blueprint §29, Logging blueprint §30, UI blueprint §28, Communication blueprint §28).

### 25.1 Migration principles

1. **One concern at a time**.
2. **Behavior preservation per step**.
3. **Static checks per step** in WARNING mode → escalated to ERROR.
4. **Tests per step**.
5. **Backing implementation continuity** via `compatibility/` shims.
6. **Removal gates retire shims**.

### 25.2 Step order (high-level)

| Step | Component / change | Depends on | Behavior change? |
|------|--------------------|------------|---------------------|
| 0 | Static check baseline in WARNING mode (existing forbidden patterns) | none | NO |
| 1 | Create `shared_primitives/` package skeleton + `__init__.py` exports | Step 0 | NO |
| 2 | Define `EventEnvelope` + payload type unions | Step 1 | NO |
| 3 | Define `EventDefinition` + `EventRegistry` + first-impl event list (§7.4) | Step 2 | NO |
| 4 | Define `EventPublisher` + `EventSubscriber` + `Subscription` Protocols | Step 3 | NO |
| 5 | Implement `InProcessEventBus` (injected; non-global) | Step 4 | NO |
| 6 | Implement `SubscriberRegistry` (WeakRef + F-004 / F-11 / EVT-02 + lambda rejection) | Step 5 | NO |
| 7 | Implement subscriber failure isolation + slow-subscriber WARN | Step 6 | NO |
| 8 | Implement compatibility adapter (`legacy_event_bus_adapter.py`) | Steps 5-7 | NO (legacy still works) |
| 9 | Define `MainThreadDispatcher` Protocol | Step 1 | NO |
| 10 | UI compose implements concrete `QtMainThreadDispatcher` (per UI blueprint §10.5) | Step 9 + UI implementation | NO |
| 11 | Define `CancelToken` Protocol | Step 1 | NO |
| 12 | Define `ProgressCallback` Protocol + `ProgressUpdate` dataclass | Step 1 | NO |
| 13 | Implement `FailureClassifier` + closed-list mapping | Step 1 | NO |
| 14 | Implement `RetryPolicy` dataclass + `RetryExecutor` | Step 13 | NO |
| 15 | Implement `TimeoutPolicy` + `TimeoutProvider` | Step 14 | NO |
| 16 | Implement `CircuitBreaker` + `BreakerRegistry` | Step 13 | NO |
| 17 | Implement `NestedRetryGuard` | Step 14 | NO |
| 18 | Implement `CorrelationIds` + `EventIds` + `CorrelationContext` | Step 1 | NO |
| 19 | Add Logging observer hooks (Logging subscribes to retry/breaker/eventing operational events per Logging future §19.6) | Step 7 + Logging implementation | NO |
| 20 | Add Lifecycle bootstrap hooks (Phase 4 EventingComponent + ReliabilityComponent per Lifecycle blueprint §21) | Steps 5 + 16 + Lifecycle implementation | NO |
| 21 | Add Services integration hooks (Services consumes EventPublisher + Reliability per Services & Jobs implementation) | Steps 7 + 14 + 16 + Services implementation | NO |
| 22 | Add Communication SSE mapping contract hooks (Communication consumes EventRegistry + maps cross-process events to wire) | Steps 3 + 7 + Communication implementation | NO |
| 23 | Add UI event subscription adapter hooks (UI subscribes via Gateway-injected EventSubscriber per UI blueprint §10.5) | Steps 7 + 10 + UI implementation | NO |
| 24 | Migrate Services post-commit events from raw `event_bus.publish('cases.added', ...)` to typed `publish_after_commit(...)` | Steps 5 + 8 + 21 | YES (semantic move; behavior preserved via compatibility) |
| 25 | Migrate UI subscriptions from raw `event_bus.subscribe('cases.added', handler)` to typed Gateway subscription | Steps 7 + 23 | YES |
| 26 | Migrate scheduler/job events to typed publisher | Step 24 | YES |
| 27 | Migrate retries from inline `for attempt in range(N)` to RetryExecutor calls | Steps 14 + 21 | YES |
| 28 | Migrate circuit breaker usage from `utils/circuit_breaker.py` to BreakerRegistry | Steps 16 + 21 + 22 | YES |
| 29 | Turn static checks from WARNING to ERROR (per row in §23.1) | Steps 24-28 (consumer migration complete) | NO (verification) |
| 30 | Remove compatibility event bus shim | Step 29 + zero raw-string callers | YES (legacy retired) |
| 31 | Remove legacy retry / circuit breaker shims | Step 29 + zero legacy consumers | YES |
| 32 | Final cleanup — delete `shared_primitives/compatibility/` files where removal gates met | All migration steps | YES (all shims retired) |

Each step is its own commit (or sequence) with passing CI.

### 25.3 What must be proven before moving on

For each step:
- All acceptance tests for that step pass.
- All static checks added in that step pass.
- All previous step tests still pass (no regression).
- Reviewer signs off.

### 25.4 Acceptance for migration

- [ ] Each step lands as own commit with passing CI.
- [ ] Per-step acceptance tests pass.
- [ ] Static checks added in each step active for next.
- [ ] No regression in previous-step tests.
- [ ] `compatibility/` retired (Step 32) after gate condition met.

---

## 26. Consumer Integration Matrix

> **Cross-references**: architecture §19 (Consumers by Layer) + per-layer futures.

### 26.1 Per-consumer-layer matrix

| Consumer layer | Primitive consumed | How consumed | Forbidden usage | Acceptance test |
|----------------|---------------------|---------------|-------------------|------------------|
| **Database** | `EventPublisher.publish_after_commit` for committed-state events; `CancelToken` for long DB ops; `RetryExecutor` for transient connection retry (server-side startup); `MetricsSnapshotProvider` exposes typed snapshots for Logging metrics | Constructor injection from Lifecycle Phase 5; post-commit hook in transaction context | Direct `event_bus.publish` import; raw retry loops; SQL inside event payload | Test: Application Service post-commit publishes `cases.added`; TX rollback → no event |
| **Configuration & Identity** | `EventSubscriber` for `settings.changed` propagation downstream; `EventPublisher` for `settings.changed` after persist | Constructor injection from Lifecycle Phase 2/3 | Custom event bus; raw event strings | Test: settings update → `settings.changed` event with `generation` + `key` |
| **Business Logic** | (Usually NONE) — BL is pure deterministic per BL future | N/A — BL functions accept inputs, return outputs; no event publishing | Eventing imports inside BL functions | Static check: BL imports zero `shared_primitives/events/` |
| **Services & Jobs** | `EventPublisher` (post-commit + operational events); `EventSubscriber` (subscribes to `dead_letter.*`, scheduler events); `RetryExecutor` (named policies); `CircuitBreaker` (e.g., for external dependencies); `CancelToken` (job cancellation per Services future §22); `ProgressCallback` (long-running jobs); `TimeoutPolicy` (per-operation deadlines) | Constructor injection from Lifecycle Phase 6 | Raw retry loops; ad-hoc cancel flags; raw progress dicts | Test: NotificationCycleService publishes `notification.dispatch.completed` after `mark_notified_batch` commit |
| **Communication** | `EventRegistry` (typed payload validation for SSE wire mapping); `EventSubscriber` (server-side SSE producer subscribes to cross-process events); `EventPublisher` (publishes `communication.connection.lost/restored`, `security.*` events); `RetryExecutor` (`COMMUNICATION_REQUEST_RETRY` per Architecture §12.1); `CircuitBreaker` (`comm.rpc_default` / `comm.changes_poll` / `comm.upload_staging` / `comm.events_sse` per Architecture §14.3) | Constructor injection from Lifecycle Phase 7 | Inline event schemas; route definitions in primitives; HTTP imports in primitives | Test: cross_process=True events transported via SSE; client receives + re-publishes locally |
| **UI** | `EventSubscriber` (via UiServiceGateway per UI future §7.11); `MainThreadDispatcher` (concrete Qt adapter implemented in UI compose); `ProgressCallback` (wrapped via UI's `ProgressMarshaller`); `CancelToken` (UI passes from cancel button to Gateway calls) | Constructor injection from UI compose (per UI blueprint §10.5) | Direct widget publish; raw QMetaObject.invokeMethod outside dispatcher; widget mutation from background thread | Test: events with delivery_policy=MAIN_THREAD invoked on Qt main thread; destroyed widget → silent skip + DEBUG |
| **Logging & Diagnostics** | `EventSubscriber` (operational event subscribers per Logging future §19.6); `EventPublisher` (only via approved adapter for `eventing.subscriber.failed`, `lifecycle.readiness_gate.rejected` etc.); `MetricRegistry.snapshot()` consumes typed snapshot Protocols from source layers | Constructor injection from Lifecycle Phase 3 | Logging-side custom event bus; raw event strings | Test: each operational event in §7.4 has registered Logging subscriber; payload redaction applied |
| **Lifecycle** | Constructs `InProcessEventBus`, `BreakerRegistry`, `RetryExecutor`, `MainThreadDispatcher` (per role); invokes `start()` / `stop()` per Lifecycle blueprint §21 | Lifecycle composition root constructs and injects | Module-level event_bus globals; inline DI framework | Test: Eventing started before Services Phase 6; reverse-order shutdown |

### 26.2 BL primitive consumption justification

Per architecture §19 + BL future:
- BL is **pure deterministic**: inputs → outputs; no I/O; no events.
- BL functions DO NOT consume primitives directly.
- If a BL function appears to need an event (e.g., notification eligibility decision), the **Application Service** invoking BL publishes the event AFTER receiving BL's output.
- AST guard: `business_logic/*` zero `shared_primitives/events/` imports.

### 26.3 Cross-layer event flow examples

#### `cases.added` flow
1. UI screen action → `gateway.create_case(input, context)`.
2. Gateway → ApiClient (client) OR Application Service (standalone) → server-side `CaseApplicationService.create_case`.
3. Application Service: BL.validate → Repository.insert (within TX).
4. After commit: `EventPublisher.publish_after_commit('cases.added', CasesAddedEvent(case_id=..., scope=..., version=...), commit_hook=tx.commit_hook)`.
5. Local subscribers (UI in standalone OR Communication SSE producer in server) receive.
6. Server: SSE producer transports to clients (cross_process=True per registry).
7. Client EventStreamClient receives SSE → re-publishes locally via injected publisher.
8. UI subscribers (CasesScreen) receive → trigger refresh action.

#### Client retry flow
1. UI action triggers `gateway.commit_import(...)`.
2. ClientGateway → ApiClient.commit_import.
3. ApiClient wraps call in `RetryExecutor.execute(operation=..., policy_name='COMMUNICATION_REQUEST_RETRY', cancel_token=user_cancel_token)` (canonical SCREAMING_SNAKE name per Architecture §12.1).
4. On `TRANSIENT_IO` / `TIMEOUT` / `NETWORK_UNAVAILABLE` failure → retry per backoff; emit `retry.attempt` event.
5. On exhaustion → `retry.exhausted` event + raise `CommunicationUnavailableError` to UI.
6. On user cancel → `cancel_token.cancel()` → executor exits at next attempt boundary → raise `OperationCancelledError`.

#### Circuit breaker flow
1. ApiClient call protected by `BreakerRegistry.get('comm.rpc_default').execute(operation=...)` (canonical dot-namespaced name per Architecture §14.3).
2. Multiple `TRANSIENT_IO` / `TIMEOUT` / `NETWORK_UNAVAILABLE` failures → counter increments.
3. Threshold reached → state CLOSED → OPEN; emit `circuit_breaker.opened` event.
4. Subsequent calls raise `CircuitOpenError` immediately (no actual HTTP request).
5. After recovery_timeout → state HALF_OPEN; single probe call allowed.
6. Probe success → CLOSED; failure → back to OPEN.

### 26.4 Acceptance for consumer integration

- [ ] Per row in §26.1: integration test verifying primitive consumption + forbidden usage rejection.
- [ ] BL static check: zero primitive imports.
- [ ] Cross-layer flow tests for `cases.added`, retry, breaker.

---

## 27. Forbidden Implementation Patterns

> **Cross-references**: architecture §10 + §17 + Manifest §6 anti-patterns + per-section Forbidden subsections. Consolidated reference for CI rules.

### 27.1 Architectural anti-patterns

- ❌ Raw event strings outside registry.
- ❌ Global event bus as authority (module-level `event_bus`).
- ❌ Magic auto-wiring DI framework.
- ❌ `globals()[...] = ...` mutation in primitives.
- ❌ Implementation code inside `layers/`.
- ❌ Dumping new primitives into `Code/utils/`.

### 27.2 Cross-layer boundary violations

- ❌ Widgets publishing domain events.
- ❌ Subscriber exception breaking publisher.
- ❌ Event payload contains DB session / connection / Repository / widget.
- ❌ Eventing opening HTTP / SSE routes.
- ❌ Reliability making business decisions.
- ❌ Communication inventing raw event schemas outside registry.
- ❌ UI bypassing local event bus to consume SSE directly.
- ❌ Services & Jobs invoking SSE producer directly (must publish event).
- ❌ Server-side Services importing PyQt for cross-process notification.

### 27.3 Post-commit / event semantics

- ❌ Event before DB commit for committed-state event.
- ❌ Success event after caught exception that rolled back.
- ❌ Two events for same domain change.
- ❌ Subscriber re-publishing events (UI doesn't own domain events).
- ❌ Mutating EventEnvelope inside subscriber.

### 27.4 Reliability anti-patterns

- ❌ Duplicated retry loops (`for attempt in range(N)`).
- ❌ Nested retries (retry inside retry).
- ❌ Circuit breaker copied per module.
- ❌ Timeouts as magic numbers.
- ❌ Cancellation ignored in long jobs.
- ❌ Retry around non-idempotent operation without `requires_idempotent=True`.
- ❌ `time.sleep(N)` blocking call for retry/backoff.

### 27.5 Threading anti-patterns

- ❌ `QThread.terminate()`.
- ❌ Direct widget mutation from worker thread.
- ❌ Direct `QMetaObject.invokeMethod` outside MainThreadDispatcher concrete.
- ❌ Boolean cancel flags.
- ❌ ProgressCallback mutating UI directly without marshaller.

### 27.6 Identity / authority

- ❌ ContextVars as identity authority.
- ❌ Reading ContextVars outside Communication boundary middleware + Logging adapter.

### 27.7 Acceptance for forbidden patterns

- [ ] Each entry mapped to a CI rule (§23.1).
- [ ] Each entry has at least one test demonstrating the rule fires.
- [ ] Each entry's rationale traceable to architecture / Manifest / current/.

---

## 28. Decisions Made in This Blueprint

| Decision | Choice | Why | Risk | Acceptance test |
|----------|--------|-----|------|------------------|
| **Target package name** | `Code/shared_primitives/` | Avoids `utils/` dumping ground; sibling of other top-level packages; horizontal foundation per Architecture Rules §2.2 | New top-level package | §4.8 + §5.8 acceptance |
| **EventEnvelope** | Frozen dataclass with closed-list standard fields + typed payload + `is_committed_state` + `is_cross_process` flags | Architecture §6 + §7; replaces raw dict events | Schema evolution requires version bump | §6.15 acceptance |
| **EventRegistry** | Closed-list of event definitions; owner per event; consumer informational | Architecture §6; eliminates raw event strings | Adding event requires architecture amendment | §7.8 acceptance |
| **EventPublisher / EventSubscriber Protocols** | Typed Protocols with `publish_after_commit` for committed-state events; WeakRef-based subscriptions | Architecture §5; preserves F-004 + F-11 + EVT-02 + lambda rejection | Protocol changes require all consumers update | §8.17 acceptance |
| **Local EventBus** | `InProcessEventBus` injected (NOT module-global) | Architecture Rules §7.1; testability | Compatibility shim required during migration | §9.13 acceptance |
| **Cross-process event boundary** | Cross-Cutting defines schemas; Communication transports via SSE | Architecture §8 + Manifest §4.13 | Communication implementation timing | §10.11 acceptance |
| **Post-commit discipline** | `is_committed_state` flag enforced; AST + runtime guard on `publish_after_commit` | Architecture §7; eliminates phantom events | Database future commit-hook contract dependency | §11.12 acceptance |
| **MainThreadDispatcher** | Cross-Cutting Protocol; UI compose owns Qt-specific concrete | Architecture §5; preserves F-01 + F-003 | UI implementation dependency | §12.10 acceptance |
| **CancelToken** | Cross-Cutting Protocol; Services & Jobs §22 owns concrete; cooperative; never forced | Architecture §15; preserves Snake.md 5.7 | Workers must check at safe checkpoints | §13.13 acceptance |
| **ProgressCallback** | Typed `ProgressUpdate` dataclass; Services owns concrete; UI's ProgressMarshaller wraps for main-thread delivery | Architecture §15 | Throttling tunables open §29 | §14.10 acceptance |
| **FailureClassifier** | Closed-list `FailureCategory` enum (16 values, canonical per Architecture §13.1); typed-exception → category mapping; AuthenticationError → AUTHENTICATION_FAILED + bypass_breaker=True (Batch 10 invariant per Architecture §11.12) | Architecture §13; eliminates string-based classification | Adding typed error requires mapping entry | §19.11 acceptance |
| **RetryPolicy** | Frozen dataclass; named policies in registry; idempotency required | Architecture §12; eliminates duplicated retry loops | Default values open §29 | §16.8 acceptance |
| **TimeoutPolicy** | Typed policy with cancellation_supported flag; named registry | Architecture §15; eliminates magic numbers | Tunables in Configuration | §18.8 acceptance |
| **CircuitBreaker** | Per-operation registered in `BreakerRegistry`; OPEN / CLOSED / HALF_OPEN state machine | Architecture §14; eliminates per-module breakers | Threshold tunables open §29 | §17.12 acceptance |
| **NestedRetryGuard** | Tripwire detects retry-inside-retry; emits `nested_retry.detected` event | Architecture §11 | First-impl WARN only | §15.13 acceptance |
| **Correlation IDs** | UUID4 hex; explicit `CorrelationContext` parameter; ContextVars only at Communication + Logging boundary | Architecture §5.11 + Logging §10 | Multi-hop propagation testing | §20.10 acceptance |
| **File Safety contract ownership** (path/name only; AtomicFileOps EXCLUDED) | NOT inside `Code/shared_primitives/`; lives at **`Code/utils/file_safety/`** as a separate Shared Foundation Horizontal contract per Manifest §4.6 (closed by Batch 16). Canonical `FileSafetyContract` Protocol authorized in §21.8 — **path/name methods only** (no atomic write / copy / move methods). Consumed by Database / Services & Jobs / Configuration / Communication / Logging / UI via constructor injection. `shared_primitives/file_safety/` MUST NOT exist (forbid stands per §21.3). **AtomicFileOps remains EXCLUDED** — atomic write / copy / move / SMB retry / orphan cleanup / upload staging workflow / export workflow / backup write mechanics are owned by their respective owning services (Services & Jobs / Database / Configuration); Reliability owns retry policy. | Manifest §4.6 (Batch 16 closure) + Cross-Cutting Architecture §22.11 + §22.12 amendment (`shared_primitives/` scope is Eventing + Reliability + supporting contracts only) + Batch 19B (FC-0002 reconciliation, corrected scope) | Path/name contract settled at `utils/file_safety/` per §21.9; migration from `utils/path_safety.py` per §21.10; atomic-write code paths stay in owning services | §21.7 acceptance |
| **Static checks** | 30+ forbidden patterns + module size + import-linter + path allowlist | Architecture §10 + §17 + Manifest §6 | CI scope grows | §23.7 acceptance |
| **Migration sequence** | 32-step ordered migration with `compatibility/` shims; static checks in WARNING → ERROR escalation | Spec §25 | Step ordering critical | §25.4 acceptance |

---

## 29. Remaining Open Questions

> **Cross-references**: architecture §21 (open questions) + spec §29.

### 29.1 Final target package name

**Why not decidable now**: §4.2 chose `Code/shared_primitives/` per spec strong default. If the architecture team prefers an alternative (`shared/`, `core/`, `infra/`), an amendment may rename — but each name has trade-offs.

**What resolves**: review feedback during approval; consensus on naming convention.

**Blocks coding?**: PARTIAL — implementation could proceed with current name; rename later possible (mechanical refactor).

**Owner**: Architecture team + reviewers.

### 29.2 Event delivery ordering guarantees

**Why not decidable now**: Architecture §5 specifies synchronous local dispatch with main-thread marshalling. Whether subscribers within a single publish receive events in **strict registration order** vs **best-effort order** is open.

**What resolves**: production telemetry on event ordering bugs; subscriber dependency on order.

**Blocks coding?**: NO — first-impl uses registration order (FIFO); strict guarantee documented.

**Owner**: Eventing primitive owner.

### 29.3 Outbox pattern for crash-safe event delivery

**Why not decidable now**: §11.9 — first-impl uses Database transaction post-commit hook (in-process). Outbox pattern (events in dedicated table; separate poller) needed if production shows event loss between commit and in-memory subscriber receive.

**What resolves**: production telemetry; Database future amendment if outbox needed.

**Blocks coding?**: NO — first-impl post-commit hook acceptable.

**Owner**: Database + Cross-Cutting.

### 29.4 Metrics hooks: Reliability vs Logging

**Why not decidable now**: Reliability emits operational events (`retry.attempt`, `circuit_breaker.opened`); Logging subscribes and updates metrics. Whether Reliability should ALSO update metrics directly (avoiding event subscriber latency) is open.

**What resolves**: production observability needs; performance vs decoupling trade-off.

**Blocks coding?**: NO — first-impl uses event subscriber pattern (consistent with Logging future §14).

**Owner**: Logging + Reliability.

### 29.5 Exact retry defaults

**Why not decidable now**: §16.4 lists named policies; default values (max_attempts=3, backoff 200ms→2s, etc.) are starting points.

**What resolves**: production telemetry on retry success rates + storm detection.

**Blocks coding?**: NO — defaults via Configuration tunables.

**Owner**: Operations + Reliability.

### 29.6 Exact circuit breaker thresholds

**Why not decidable now**: §17.4 — defaults (failure_threshold=5, recovery_timeout=30s) starting points.

**What resolves**: production data on transient failure rates.

**Blocks coding?**: NO — defaults via Configuration.

**Owner**: Operations + Reliability.

### 29.7 Exact timeout values

**Why not decidable now**: §18.2 lists policies with current values from Lifecycle blueprint §14.5. Optimal values may differ in production.

**What resolves**: production telemetry on operation duration.

**Blocks coding?**: NO — defaults via Configuration.

**Owner**: Operations + Lifecycle.

### 29.8 Cross-process event persistence

**Why not decidable now**: §10 + §11.9 — outbox / persisted queue for cross-process events open.

**What resolves**: production data on event loss.

**Blocks coding?**: NO — first-impl uses Communication SSE (best-effort + change_log replay per Communication future §15).

**Owner**: Communication + Cross-Cutting.

### 29.9 Whether any BL code may consume primitives

**Why not decidable now**: §26.2 + architecture §19 — BL is pure deterministic; usually NONE. Edge cases (e.g., BL function generates correlation_id for traceability) may justify minimal `EventIds` consumption.

**What resolves**: code review when concrete BL function shows need; architecture amendment if justified.

**Blocks coding?**: NO — first-impl: BL imports zero primitives; AST guard enforces.

**Owner**: BL + Cross-Cutting.

### 29.10 Subscriber slow-threshold tuning

**Why not decidable now**: Architecture §9 + §8.10 — 100 ms WARN threshold for main-thread subscribers is a starting point.

**What resolves**: production observability of UI freeze events.

**Blocks coding?**: NO — default acceptable; configurable.

**Owner**: UI + Cross-Cutting.

### 29.11 Lambda rejection vs warn policy

**Why not decidable now**: Architecture §10 + §8.3 — current code REJECTS lambdas; if test code legitimately uses lambdas (test fakes), reject vs warn is open.

**What resolves**: test infrastructure pattern review.

**Blocks coding?**: NO — first-impl: REJECT in production code; allow in tests via test-only API.

**Owner**: Cross-Cutting.

---

## 30. Review Notes Before Coding

### 30.1 Primitives are not business logic

They provide infrastructure contracts only. No domain rules. No use-case orchestration.

### 30.2 Eventing is typed

No raw strings outside registry. Every publish/subscribe references a closed-list constant.

### 30.3 Reliability is centralized

No ad-hoc retry loops or duplicated breakers. All retries via `RetryExecutor`. All breakers in `BreakerRegistry`.

### 30.4 UI thread is explicit

No background thread directly mutates UI. Marshalling via `MainThreadDispatcher`.

### 30.5 Cancellation is cooperative

No forced termination. `QThread.terminate()` forbidden everywhere. Workers check `CancelToken.is_cancelled()` at safe checkpoints.

### 30.6 Post-commit means post-commit

No success event before durable state. `publish_after_commit` integrates with Database transaction hooks. TX rollback → no event.

### 30.7 Communication owns transport

Eventing defines contracts; Communication transports via SSE. Cross-Cutting has zero HTTP/SSE imports.

### 30.8 Logging observes

Primitives emit safe operational events (`retry.attempt`, `circuit_breaker.opened`, etc.); Logging owns log schema/redaction.

### 30.9 Lifecycle starts/stops

Primitives define `start()` / `stop()` Protocols; Lifecycle owns boot/shutdown order. Phase 4 starts; reverse-order stops.

### 30.10 Compatibility is temporary

Every shim has a removal gate. No new code may depend on shims.

### 30.11 No dumping ground

Implementation in `Code/shared_primitives/`. No new files in `utils/`. No primitive code under `layers/`.

### 30.12 ContextVars are not authority

ContextVars allowed only at Communication boundary middleware + Logging correlation adapter. Primitives use explicit `CorrelationContext` parameters.

### 30.13 Acceptance for review notes

- [ ] All review notes (§30.1–§30.12) read by implementation team before any code lands.
- [ ] Review notes referenced in PR templates / code review checklists.

---

## 31. Closure

### 31.1 Status

This Cross-Cutting Primitives Implementation Blueprint is **ready for review**.

### 31.2 What this blueprint produced

- Concrete package layout under `Code/shared_primitives/` with 6 sub-packages (events / threading / reliability / correlation / contracts / compatibility) — events/ + reliability/ are first-impl primitives; threading/ + correlation/ + contracts/ are supporting Protocol contracts (adjuncts to Eventing + Reliability per Architecture §22.11 amendment, RCG-001 / F-009). File Safety is **NOT** a sub-package of `shared_primitives/` (forbid stands per §21.3); per Batch 19B (FC-0002 reconciliation, corrected scope) File Safety is a **separate Shared Foundation Horizontal contract** at `Code/utils/file_safety/` — narrowly scoped to path/name validation only (canonical `FileSafetyContract` Protocol per §21.8), honoring Manifest §4.6 (closed by Batch 16). **AtomicFileOps remains EXCLUDED** — atomic write / copy / move / SMB retry / orphan cleanup / upload staging workflow / export workflow / backup write mechanics are owned by their respective owning services; Reliability owns retry policy.
- Concrete Protocol shapes for `EventEnvelope`, `EventDefinition`, `EventRegistry`, `EventPublisher`, `EventSubscriber`, `Subscription`, `MainThreadDispatcher`, `CancelToken`, `ProgressCallback`, `ProgressUpdate`, `FailureClassifier`, `FailureCategory` (16 values per Architecture §13.1), `RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, `NestedRetryGuard`, `CorrelationContext`, `CorrelationIds`, `EventIds`, `ReliabilityContext`.
- Closed-list event registry covering 33 domain/infrastructure events (Architecture §6.1) + operational/observability namespaces authorized in Architecture §6.6 (RCG-001 / F-004) — every event referenced by approved layer futures registered. Audit alert canonical event name is `audit_log.failure` (RCG-001 / F-006).
- Closed-list named retry policies: 11 SCREAMING_SNAKE first-impl (per Architecture §12.1, RCG-001 / F-002): `SMB_FILE_OPERATION_RETRY`, `UPLOAD_STAGING_RETRY`, `ATOMIC_FILE_REPLACE_RETRY`, `EXPORT_WRITE_RETRY`, `IMPORT_FTS_RETRY`, `SCHEDULER_RESCHEDULE_RETRY`, `COMMUNICATION_REQUEST_RETRY`, `DEAD_LETTER_DISPATCH_RETRY`, `BACKUP_RETRY`, `DB_TRANSIENT_RETRY`, `NO_RETRY`.
- Closed-list named circuit breakers: 4 first-impl dot-namespaced (per Architecture §14.3, RCG-001 / F-005): `cycle.notification`, `comm.rpc_default`, `comm.changes_poll`, `comm.upload_staging`, plus `comm.events_sse` (Communication-future extension within dot-namespaced scope) and conditional `secret_store.fetch`. `database.connection` + `external_reporter.send` deferred to layer-future amendments.
- Closed-list named timeout policies: 13 SCREAMING_SNAKE first-impl (per Architecture §15.2, RCG-001 / F-003); BACKUP_TIMEOUT=120s preserved (F-015 invariant).
- Closed-list `FailureCategory` enum (16 values per Architecture §13.1, RCG-001 / F-001) + typed-exception classification table (~40 entries per §19.3, RCG-001 / F-007) preserving AuthenticationError → AUTHENTICATION_FAILED + bypass_breaker (Batch 10 invariant).
- Post-commit event discipline contract integrating with Database transaction hooks.
- Cross-process event boundary delegating to Communication SSE.
- 32-step migration sequence with compatibility shims + removal gates.
- 30+ static / CI enforcement rules.
- Per-guarantee testing matrix.
- Consumer integration matrix per layer.
- 19 explicit decisions made + 11 open questions. File Safety is NOT an open question — per Batch 19B (FC-0002 reconciliation, corrected scope) it is an approved Shared Foundation Horizontal contract for **path/name validation only** at `Code/utils/file_safety/` (canonical `FileSafetyContract` per §21.8), distinct from `shared_primitives/`. AtomicFileOps remains EXCLUDED.

### 31.3 What is ready for coding after approval

After explicit user approval, the implementation team may immediately start Steps 0-18 (per §25.2):
- Step 0: static check baseline in WARNING mode.
- Steps 1-7: package skeleton + EventEnvelope + EventRegistry + Publisher/Subscriber + InProcessEventBus + SubscriberRegistry + failure isolation.
- Step 8: compatibility adapter for legacy `utils/event_bus.py`.
- Step 9: MainThreadDispatcher Protocol.
- Step 11: CancelToken Protocol.
- Step 12: ProgressCallback Protocol + ProgressUpdate dataclass.
- Step 13: FailureClassifier + closed-list mapping.
- Step 14: RetryPolicy + RetryExecutor.
- Step 15: TimeoutPolicy.
- Step 16: CircuitBreaker + BreakerRegistry.
- Step 17: NestedRetryGuard.
- Step 18: CorrelationIds + EventIds + CorrelationContext.

Steps 10 (Qt concrete dispatcher) + 19-31 (consumer integration + migration) require respective layer implementations.

### 31.4 What is still blocked

Per §29 open questions + cross-layer dependencies:
- Step 10 depends on UI implementation (Qt concrete dispatcher).
- Step 19 depends on Logging implementation.
- Step 20 depends on Lifecycle implementation.
- Step 21 depends on Services & Jobs implementation.
- Step 22 depends on Communication implementation.
- Step 23 depends on UI implementation.
- Steps 24-28 depend on consumer migrations across layers.

### 31.5 What depends on consumer layer wiring

- Cross-process event flow (Step 22) requires Communication SSE producer + EventStreamClient implementations.
- UI subscription wiring (Step 23) requires UI compose entrypoint with Gateway.
- Application Service post-commit publishing (Step 24) requires Services & Jobs Application Service implementation + Database commit-hook contract concrete.
- Retry policy migration (Step 27) requires per-layer code identifying retry call sites.
- Circuit breaker migration (Step 28) requires per-layer code identifying breaker uses.

### 31.6 Primitive local coding can start after approval?

**YES** — Steps 0-18 are independent of other layers' implementation timing (only define typed Protocols + dataclasses + the in-process bus + reliability primitives; consumed via constructor injection by future layer implementations).

Steps 19-31 (consumer integration + migration) require cross-layer wiring; can land incrementally as those layers' implementations progress.

### 31.7 What must be verified before first coding step

Before Step 0:
- [ ] User explicit approval of this blueprint via the chat interface.
- [ ] Architecture file (`00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md`) approval still valid.
- [ ] Manifest §5 cross-layer invariants + §6 anti-patterns + §8 marker conventions still applicable.
- [ ] Approved layer futures (Database / Configuration / BL / Services & Jobs / Communication / UI / Logging / Lifecycle) still applicable.

### 31.8 الخاتمَة الرَسمية

> **هذا الملف يَحوِّل approved Cross-Cutting Primitives Future Architecture إلى implementation blueprint قابِل للتَنفيذ بِخُطُوات صَغيرَة وقابِلَة للقِياس مع الحِفاظ المُطلَق على كل invariants من architecture §5–§18 + Manifest §5 row "eventing/main-thread marshalling" + §5 row "circuit breaker state machine" + §6 anti-patterns.**
>
> **هو ليس code. ليس tests. ليس runtime package. ليس layer internals.**
>
> **بَعد اعتِمادك، يَجوز بَدء Step 0 (static check baseline في WARNING mode) ثُمَّ Steps 1-18 محلياً، ثُمَّ Steps 19-32 بالتَنسيق مع UI / Communication / Services & Jobs / Logging / Lifecycle / Database implementations.**
>
> **TARGET PACKAGE: `Code/shared_primitives/` — لا `utils/` dumping ground، لا داخل layer vertical، لا داخل `layers/`.**
>
> **EVENTING IS TYPED: closed-list registry — لا raw event strings خارِج registry (§7).**
>
> **RELIABILITY IS CENTRALIZED: لا duplicated retry loops، لا per-module circuit breakers (§15-§17).**
>
> **POST-COMMIT MEANS POST-COMMIT: لا committed-state event قَبل DB commit (§11).**
>
> **CROSS-PROCESS BOUNDARY: Communication transports SSE؛ Eventing defines schemas (§10).**
>
> **NO FORCED TERMINATION: cooperative cancellation عبر CancelToken (§13).**
>
> **MAIN-THREAD EXPLICIT: UI implements concrete Qt dispatcher؛ primitives Protocol-only (§12).**
>
> **FILE SAFETY DELEGATED: NOT in this blueprint per architecture scope (§21).**
>
> **COMPATIBILITY SHIMS ARE TEMPORARY: each shim has explicit removal gate (§22).**
>
> **NO LAYER INTERNALS: no SQL, no HTTP routes, no UI rendering, no logging schema, no BL decisions, no boot order — primitives are contracts only.**

**هذا الملف لا يَفتَح implementation. يَنتَظِر اعتِماد المُستَخدِم الصَريح قَبل بَدء Step 0.**

---

## RCG-001 Resolution Notes

> **Batch 1 reconciliation** (Cross-Cutting Architecture vs Blueprint scope drift). This section records how each finding from RCG-001 in `layers/00_cross_reference_audit.md` was resolved without changing application code, tests, current/ reports, governance files, or non-Cross-Cutting future files.

### F-001 Resolution

**Problem**: Architecture §13.1 declared a `FailureCategory` enum with 16 values (TRANSIENT_IO / PERMANENT_IO / NETWORK_UNAVAILABLE / SHARE_UNREACHABLE / TIMEOUT / AUTHENTICATION_FAILED / AUTHORIZATION_FAILED / VALIDATION_ERROR / BUSINESS_RULE_REJECTED / DATABASE_TRANSIENT / DATABASE_CONSTRAINT / SERIALIZATION_FAILURE / DEADLOCK / CONFIGURATION_INVALID / SECRET_UNAVAILABLE / UNKNOWN). Blueprint §19.1 declared a different `FailureClass` enum with 7 values (TRANSIENT / PERMANENT / SECURITY / CONFIGURATION / USER_CANCELLED / NOT_READY / DEGRADED). Both type identifier and value-set diverged.

**Root cause**: Blueprint authors applied a coarser bucketing convenient for Logging severity mapping (`FailureCategory → LogLevel`) without recognizing that Architecture's `RetryPolicy.retryable_categories` field requires per-category granularity (e.g., `SMB_FILE_OPERATION_RETRY` retryable={TRANSIENT_IO, TIMEOUT}, non-retryable={PERMANENT_IO, AUTHENTICATION_FAILED, VALIDATION_ERROR}). The 7-value enum cannot express these decisions.

**Options considered**:
1. Amend Architecture to adopt Blueprint's 7-value `FailureClass`. Rejected — loses retry-policy expressiveness; breaks Architecture §11.12 + §13.2 + Batch 10 invariants.
2. Align Blueprint to Architecture's 16-value `FailureCategory`. Chosen.
3. Hybrid: keep both with derivation function. Rejected — two competing canonical enums cannot coexist per the audit's evidence-quality gate; static checks would fail.

**Chosen decision**: Blueprint §19.1 adopts Architecture §13.1's `FailureCategory` (16 values) verbatim. Coarser groupings used by Logging are derived at consumer side via mapping helpers (e.g., `FailureCategory → LogLevel`); they are NOT a separate canonical enum.

**Why this decision**: The 16-value enum is the only one that preserves (a) per-category retry semantics required by RetryPolicy, (b) the AUTHENTICATION_FAILED + bypass_breaker rule (Batch 10 invariant per Architecture §11.12 + §13.2), (c) Architecture-vs-Blueprint single-source-of-truth invariant.

**Files / sections changed**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §19.1 — replaced `FailureClass` enum with `FailureCategory` (16 values).
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §19.2 — Protocol return type updated `→ FailureCategory`.
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §19.3 — full classification mapping table re-tabulated against the 16-value enum (see F-007 resolution).

**Cross-layer impact**:
- **Communication**: existing references to `COMMUNICATION_REQUEST_RETRY` retryable={TRANSIENT, NOT_READY, DEGRADED} (in earlier Blueprint draft) are superseded by Architecture §12.1's retryable={TRANSIENT_IO, TIMEOUT, NETWORK_UNAVAILABLE} which already match the 16-value enum.
- **Services & Jobs**: existing references to Cross-Cutting §13 / §14.3 already use the Architecture names.
- **Database**: internal `DB_TRANSIENT_RETRY` retryable={DATABASE_TRANSIENT, SERIALIZATION_FAILURE, DEADLOCK} already use the 16-value enum.
- **Logging**: severity mapping at consumer side (`FailureCategory → LogLevel`) — no Logging future change required since Logging future §15.4 already maps individual categories.
- **UI / Lifecycle / Configuration / BL**: no direct consumption of the enum; classification surfaces via typed exception mapping (§19.3).

**Verification**: grep for `FailureClass` in Blueprint returns only the historical reference inside §19.1's reconciliation note (recording the rejected name). grep for `FailureCategory` returns Architecture §13.1 + Blueprint §19.1 + §19.2 + §19.3 — single canonical type.

**Residual risk**: none.

### F-002 Resolution

**Problem**: Architecture §12.1 declared 11 SCREAMING_SNAKE retry policy names (`SMB_FILE_OPERATION_RETRY`, `UPLOAD_STAGING_RETRY`, `ATOMIC_FILE_REPLACE_RETRY`, `EXPORT_WRITE_RETRY`, `IMPORT_FTS_RETRY`, `SCHEDULER_RESCHEDULE_RETRY`, `COMMUNICATION_REQUEST_RETRY`, `DEAD_LETTER_DISPATCH_RETRY`, `BACKUP_RETRY`, `DB_TRANSIENT_RETRY`, `NO_RETRY`). Blueprint §16.4 declared 6 lowercase-dotted names (`'communication.transient_request'`, `'communication.sse_reconnect'`, `'database.transient_connection'`, `'database.startup_probe'`, `'file.atomic_write_retry'`, `'external_reporter.send'`). Zero name overlap.

**Root cause**: Blueprint authors picked a different naming convention (lowercase.dotted) without checking whether Architecture's SCREAMING_SNAKE names were already consumed by approved layer blueprints.

**Cross-validation evidence**: Communication blueprint `04_communication/future/01_communication_implementation_blueprint.md:2970–2974` consumes `COMMUNICATION_REQUEST_RETRY` + `UPLOAD_STAGING_RETRY` + `RPC_DEFAULT_TIMEOUT` (Architecture §12.1 names). Services & Jobs blueprint `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:2016` consumes `BACKUP_RETRY (per Cross-Cutting §12.1)`. Two consumer layers picked the Architecture names — confirming the Blueprint draft was the outlier.

**Options considered**:
1. Amend Architecture to adopt Blueprint's lowercase-dotted names. Rejected — Communication + Services blueprints already commit to SCREAMING_SNAKE names.
2. Align Blueprint to Architecture's 11 SCREAMING_SNAKE names. Chosen.
3. Define both forms with mapping. Rejected — closed-list registry promise broken by aliasing.

**Chosen decision**: Blueprint §16.4 adopts Architecture §12.1's 11 SCREAMING_SNAKE policy names verbatim with full per-policy detail (max_attempts, backoff strategy, base/max delay, retryable categories, non-retryable categories, timeout, breaker_name, bypass_breaker default).

**Why this decision**: minimum migration cost — Communication + Services blueprints already match. Architecture's preservation note "Preserves Issue 016 pattern (3 × 0.2/0.4/0.8s)" stays meaningful because the SCREAMING_SNAKE names trace back to current code's implicit retry "patterns".

**Files / sections changed**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §16.4 — full table replacing the 6 lowercase-dotted entries with the 11 SCREAMING_SNAKE policies.

**Cross-layer impact**:
- **Communication**: zero change — already references `COMMUNICATION_REQUEST_RETRY` + `UPLOAD_STAGING_RETRY`.
- **Services & Jobs**: zero change — already references `BACKUP_RETRY`.
- **Database**: `DB_TRANSIENT_RETRY` (Database internal use only) explicitly named.
- **Logging**: external reporter retry deferred to Logging future amendment (§16.4 NOT first-impl deferred candidates).
- **UI / Lifecycle / Configuration / BL**: not direct retry consumers.

**Verification**: grep for `'communication.transient_request'` / `'communication.sse_reconnect'` / `'database.transient_connection'` / `'database.startup_probe'` / `'file.atomic_write_retry'` / `'external_reporter.send'` in Blueprint returns only the reconciliation note inside §16.4 (recording the rejected names). grep for `SMB_FILE_OPERATION_RETRY` / `UPLOAD_STAGING_RETRY` / etc. returns Architecture §12.1 + Blueprint §16.4 — single canonical registry.

**Residual risk**: none.

### F-003 Resolution

**Problem**: Architecture §15.2 declared 13 SCREAMING_SNAKE timeout policies including `BACKUP_TIMEOUT = 120s` with explicit note "preserves F-015". Blueprint §18.2 declared 20 lowercase-dotted timeout policies AND silently halved the backup timeout to `'services.backup_seconds' = 60.0`.

**Root cause**: Blueprint authors mixed Lifecycle phase-timing constants (which legitimately belong to Lifecycle's `LifecyclePhaseTimings` config per Lifecycle blueprint §14.5) with operation-level timeout policies (Cross-Cutting's domain). The mixing produced a 20-entry list that conflated two registries; in the conflation, BACKUP_TIMEOUT was renamed and silently halved.

**Options considered**:
1. Amend Architecture to halve BACKUP_TIMEOUT. Rejected — F-015 preservation invariant is load-bearing for backup reliability on slow disks.
2. Align Blueprint to Architecture's 13 SCREAMING_SNAKE timeouts; move Lifecycle phase timings to Lifecycle's own config. Chosen.
3. Keep both and let consumers pick. Rejected — closed-list registry promise broken; ambiguity for implementer.

**Chosen decision**: Blueprint §18.2 adopts Architecture §15.2's 13 SCREAMING_SNAKE timeouts verbatim. Lifecycle phase-specific timing constants are recorded as Lifecycle-owned (per Lifecycle blueprint §14) and not duplicated in Cross-Cutting. BACKUP_TIMEOUT = 120s is restored.

**Why this decision**: preservation of F-015; clean split between operation-level timeouts (Cross-Cutting) and phase-ordering timings (Lifecycle); Communication blueprint §4.2 already references `RPC_DEFAULT_TIMEOUT` + `CHANGE_LOG_POLL_TIMEOUT` from Architecture §15.2.

**Files / sections changed**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §18.2 — table replaced with the 13 SCREAMING_SNAKE timeouts; Lifecycle-owned timings noted as out-of-Cross-Cutting-scope.

**Cross-layer impact**:
- **Services & Jobs**: BACKUP_TIMEOUT = 120s restored — MaintenanceService.run_auto_backup will use the preserved value.
- **Communication**: zero change — already uses `RPC_DEFAULT_TIMEOUT` + `CHANGE_LOG_POLL_TIMEOUT`.
- **Lifecycle**: phase timings remain owned by Lifecycle's `LifecyclePhaseTimings` config; no Cross-Cutting registry entry.
- **Database**: backup timeout preserved at engine boundary.
- **Logging / UI / Configuration / BL**: no direct timeout-policy consumption.

**Verification**: grep for `services.backup_seconds` in Blueprint returns only the reconciliation note. grep for `BACKUP_TIMEOUT` returns Architecture §15.2 + Blueprint §18.2 — single canonical 120s value.

**Residual risk**: none.

### F-004 Resolution

**Problem**: Architecture §6.1 enumerated 33 distinct event names; Architecture §23.2 closure summary declared "26 event types" (rounded number). Blueprint §7.4 declared 70+ events including entire categories (export.*, communication.connection.*, full_resync_requested, db.health_restored, audit.* fine-grained, change_log.*, retry.*, timeout.*, nested_retry.*, failure.classified.*, dr_drill.*, lifecycle.*, security.*, eventing.*, communication.non_loopback_http_attempt) absent from Architecture §6.1.

**Root cause**: Blueprint expansion was driven by genuine cross-layer needs (every approved layer future already publishes or subscribes to events in those expanded namespaces) but bypassed the formal Architecture amendment cycle.

**Options considered**:
1. Trim Blueprint to Architecture's 33 events. Rejected — Communication / Services / Lifecycle / Logging / UI futures already commit to events in the expanded namespaces; trimming would break those futures.
2. Amend Architecture to formally authorize the operational/observability event namespaces. Chosen.
3. Hybrid: keep both with explicit demotion of "extra" events to "future candidates". Rejected — the events are first-impl needed; demoting them blocks consumer layers.

**Chosen decision**: Architecture §6.6 amendment authorizes the operational/observability event namespaces (export.*, communication.*, full_resync_requested, db.health_restored, audit.* fine-grained, change_log.*, retry.*, timeout.*, nested_retry.*, failure.classified.*, dr_drill.*, lifecycle.*, security.*, eventing.*, communication.non_loopback_http_attempt) as a formal Architecture extension. Architecture §23.2 closure entry 8 updated to reflect "33 domain/infrastructure events + operational/observability namespaces". Blueprint §7.4 retains the full per-event detail.

**Why this decision**: every authorized namespace traces to an approved layer future's documented need (e.g., `lifecycle.*` events per Lifecycle architecture §16.7, `security.*` events per Communication future §11). Trimming Blueprint would force layer futures to either invent their own publish mechanism or redefine the events under different names — both break the Architecture's typed-registry promise.

**Files / sections changed**:
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §6.6 — new amendment subsection authorizing the operational/observability namespaces.
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §23.2 entry 8 — updated event count language to reflect the amendment.
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §7.4 — audit alert event renamed to canonical `audit_log.failure` (see F-006).

**Cross-layer impact**:
- **Communication**: full_resync_requested + communication.connection.* + communication.non_loopback_http_attempt formally authorized.
- **Services & Jobs**: export.* + dead_letter.* fine-grained events authorized.
- **Lifecycle**: lifecycle.* phase events authorized.
- **Logging**: subscriber semantics for retry.* + timeout.* + nested_retry.* + eventing.* authorized.
- **Database**: audit.* fine-grained events + change_log.* events + db.health_restored authorized.
- **Configuration**: security.token.* events authorized.
- **UI / BL**: no new direct event production.

**Verification**: Architecture §6.6 explicitly enumerates the authorized namespaces; Blueprint §7.4 detail aligns. New events outside §6.1 + §6.6 still require Architecture amendment.

**Residual risk**: namespace boundary discipline relies on the authorized list staying complete. Future amendments to add events should extend §6.6 explicitly.

### F-005 Resolution

**Problem**: Architecture §14.3 listed breaker names (`cycle.notification`, `comm.rpc_default`, `comm.changes_poll`, `comm.upload_staging`, `secret_store.fetch`). Blueprint §17.3 listed different names (`'communication.server_unavailable'`, `'communication.event_stream_unavailable'`, `'external_reporter.send'`, `'database.connection'`). Zero name overlap. Critically, `cycle.notification` (the most-used current breaker per scheduler.py:131-142) was absent from Blueprint.

**Cross-validation evidence**: Communication blueprint `04_communication/future/01_communication_implementation_blueprint.md:3016–3019` references `comm.rpc_default / comm.events_sse / comm.changes_poll / comm.upload_staging` (Architecture-source names). Services & Jobs blueprint `05_services_and_jobs/future/01_services_jobs_implementation_blueprint.md:3194–3196` references `cycle.notification`. Both consumer layers picked the Architecture names.

**Options considered**:
1. Amend Architecture to adopt Blueprint's `'communication.server_unavailable'` etc. Rejected — Communication + Services blueprints already commit to dot-namespaced names.
2. Align Blueprint to Architecture's `cycle.notification` + `comm.*` + `secret_store.fetch`. Chosen.
3. Keep both with mapping. Rejected.

**Chosen decision**: Blueprint §17.3 adopts Architecture §14.3's hierarchical dot-namespaced breaker names verbatim. `comm.events_sse` (added by Communication future §10.8) is treated as Architecture-compatible extension within the dot-namespaced scope. `database.connection` and `external_reporter.send` are explicitly demoted to deferred candidates (NOT first-impl) until their respective layer futures formally approve.

**Why this decision**: cross-layer consumer fit; preserves the most-used current breaker (`cycle.notification`); avoids breaking Communication + Services blueprints.

**Files / sections changed**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §17.3 — full registry replaced with Architecture-aligned names.

**Cross-layer impact**:
- **Services & Jobs**: `cycle.notification` available in BreakerRegistry; scheduler.py replacement obtains breaker via `breaker_registry.get('cycle.notification')`.
- **Communication**: `comm.rpc_default` / `comm.changes_poll` / `comm.upload_staging` / `comm.events_sse` available; Communication blueprint references match.
- **Configuration**: `secret_store.fetch` available conditionally.
- **Database / Logging**: `database.connection` + `external_reporter.send` deferred to layer-future amendments.
- **UI / Lifecycle / BL**: no direct breaker consumption.

**Verification**: grep for `'communication.server_unavailable'` / `'communication.event_stream_unavailable'` / `'database.connection'` in Blueprint shows only the reconciliation note. grep for `cycle.notification` / `comm.rpc_default` / `comm.changes_poll` / `comm.upload_staging` returns Architecture §14.3 + Blueprint §17.3 — single canonical registry.

**Residual risk**: none.

### F-006 Resolution

**Problem**: Architecture §6.1 named the audit-failure-threshold alert `audit_log.failure`. Blueprint §7.4 renamed it `audit.alert_threshold_reached`. Logging future architecture used both names (line 885 + line 1099 + line 2598). Three competing canonical names for one event.

**Root cause**: Blueprint and Logging future authors developed naming independently; no canonical decision was recorded.

**Options considered**:
1. Pick `audit.alert_threshold_reached` (Blueprint name). Rejected — Architecture §6.1 is the approved baseline.
2. Pick `audit_log.failure` (Architecture name). Chosen.
3. Pick a new name. Rejected — adds complexity without benefit.
4. Keep both as aliases. Rejected — closed-list registry promise broken.

**Chosen decision**: Architecture §6.1 + §6.6 declares **`audit_log.failure`** as canonical. Blueprint §7.4 renamed `audit.alert_threshold_reached` → `audit_log.failure`. Payload schema canonical: `{ stuck_folders: tuple[StuckFolderRef, ...], failure_count: int, threshold: int }` — combines the architecture's `stuck_folders` field with the explicit threshold-alert fields needed by Logging.

> **Superseded by Batch 19F semantic split (2026-05-07)**: post-Batch-19F the `audit_log.failure` payload is `{failure_count, threshold}` only (Semantic A — Database BUG-06 audit-write threshold). The `stuck_folders` field moved to a separate event `maintenance.orphan_reconciliation_failed` (Semantic B — Services Phase C orphan reconciliation; payload `{stuck_folders, purge_run_id, phase}`). The Batch 11 payload-schema decision recorded above is preserved as historical record; the **canonical post-19F payload** is in §7.4 + §7.4.1 EventNames + Architecture §6.1 (split into 2 rows). See `audit/batch_19F_closure.md`.

**Why this decision**: Architecture is the approved baseline; the canonical name should match Architecture text where possible.

**Files / sections changed**:
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §6.6 — explicit canonical-name declaration.
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §7.4 audit subsection — renamed to `audit_log.failure` with reconciliation note.

**Cross-layer impact**:
- **Logging**: subscriber registration uses `audit_log.failure`. (Logging future references both names internally; the canonical name in Cross-Cutting registry is now `audit_log.failure`.)
- **Database**: publishes `audit_log.failure` after threshold reached.
- **UI**: tray balloon subscribes to `audit_log.failure`.
- **Services & Jobs / Communication / Lifecycle / Configuration / BL**: no direct consumption.

**Verification**: Architecture §6.1 row entry uses `audit_log.failure`; Blueprint §7.4 row uses `audit_log.failure`; reconciliation note records the previously-used name `audit.alert_threshold_reached` (REMOVED).

**Residual risk**: Logging future architecture text still mentions both names internally (lines 885 + 1099 + 2598). This is OUT OF SCOPE for Batch 1 (Logging future is not in the allowed-files list). Logging future should be reconciled in a follow-up batch (RCG-004 or dedicated Logging consolidation batch) — recorded as **follow-up dependency** in §10 below.

### F-007 Resolution

**Problem**: Architecture §11.5 + §13.2 mapped `AuthenticationError → AUTHENTICATION_FAILED` with `bypass_breaker=True` (preserves Batch 10 invariant: revoked token must NOT trip breaker). Blueprint §19.3 mapped `AuthenticationError → SECURITY` along with `AuthorizationDeniedError → SECURITY` and `CertificateMismatchError → SECURITY` — collapsing three distinct error semantics into one category, eliminating the per-category bypass policy.

**Root cause**: Blueprint's coarser `FailureClass` enum (now removed per F-001) had no `AUTHENTICATION_FAILED` value; the Blueprint authors mapped to `SECURITY` as the closest available. The fundamental Batch 10 invariant ("revoked token bypasses breaker") cannot be expressed with the coarser enum.

**Options considered**:
1. Keep the SECURITY collapse + add per-exception-type bypass override at RetryPolicy level. Rejected — duplicates per-category logic and breaks the FailureClassifier abstraction.
2. Restore `AUTHENTICATION_FAILED` distinct from `AUTHORIZATION_FAILED` distinct from cert-mismatch handling. Chosen.
3. Skip the bypass invariant. Rejected — Batch 10 is a load-bearing preservation invariant.

**Chosen decision**: Blueprint §19.3 maps AuthenticationError → AUTHENTICATION_FAILED (with bypass_breaker=True default per §11.12); AuthorizationDeniedError → AUTHORIZATION_FAILED; CertificateMismatchError → UNKNOWN (handled via dedicated `security.cert.mismatch` event, not via retry classification); UNCAuthenticationError → AUTHENTICATION_FAILED.

**Why this decision**: preserves Batch 10 invariant; honors the per-category retry/bypass policy expressed by Architecture §11.12 + §13.2.

**Files / sections changed**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §19.3 — full classification mapping rebuilt against the 16-value enum with explicit AuthenticationError row + `bypass_breaker=True` annotation.

**Cross-layer impact**:
- **Communication**: revoked token does NOT trip `comm.rpc_default` breaker; consumer behavior matches Batch 10.
- **Services & Jobs / Database / UI / Logging / Lifecycle / Configuration / BL**: no direct change to classification consumers.

**Verification**: §19.3 table row `AuthenticationError | AUTHENTICATION_FAILED (bypass_breaker=True per §11.12 + Batch 10) | Communication`. AuthorizationDeniedError remains separate.

**Residual risk**: CertificateMismatchError mapped to UNKNOWN because Architecture §13.1 lacks a `CERTIFICATE_MISMATCH` category. If a future RetryPolicy needs cert-mismatch as a typed retry decision (rather than a security-event), Architecture §13.1 must be amended to add the category. Logged in §10.

### F-008 Resolution

**Problem**: Architecture §12.1 declared `SMB_FILE_OPERATION_RETRY` unconditionally as part of the approved §12.1 closed-list (3 attempts, EXPONENTIAL_JITTER, base_delay=0.2 s, max_delay=0.8 s — preserving Issue 016 pattern). Blueprint §16.4 substituted `'file.atomic_write_retry'` (different name, different parameters: 2 attempts, fixed 50 ms) AND tagged it "if approved per Database / Services future". Both the substitution and the conditional-approval language were foreign to Architecture.

**Root cause**: Blueprint authors confused "atomic file replace retry" (local-disk Windows AV oplock contention) with "SMB file operation retry" (remote SMB share transient errors). The former is a separate scenario and Architecture §12.1 actually has `ATOMIC_FILE_REPLACE_RETRY` for it.

**Options considered**:
1. Keep `'file.atomic_write_retry'` as a new third policy. Rejected — duplicates `ATOMIC_FILE_REPLACE_RETRY` semantics with different parameters; closed-list registry promise broken.
2. Restore Architecture §12.1's two policies (`SMB_FILE_OPERATION_RETRY` for SMB ops + `ATOMIC_FILE_REPLACE_RETRY` for local Windows oplock) without conditional approval. Chosen.
3. Keep conditional approval. Rejected — Architecture already approved both unconditionally.

**Chosen decision**: Blueprint §16.4 includes both policies unconditionally:
- `SMB_FILE_OPERATION_RETRY` for SMB-share filesystem operations.
- `ATOMIC_FILE_REPLACE_RETRY` for local-disk `os.replace` operations under Windows AV oplock contention.
The earlier Blueprint draft `'file.atomic_write_retry'` (50 ms fixed, conditional) is REMOVED. Both policies are unconditional. Note: neither implies File Safety owns the atomic write itself. Per Blueprint §21 (Batch 19B / FC-0002, corrected scope): File Safety lives at `Code/utils/file_safety/` as a separate Shared Foundation Horizontal contract for **path/name validation only** (canonical `FileSafetyContract` per §21.8). **AtomicFileOps remains EXCLUDED** — each owning service implements its own atomic-write code path; the retry policies above are consumed by those layers via Reliability's `RetryExecutor`.

**Why this decision**: Architecture §12.1 already approved both policies unconditionally; conditional language is foreign to the approved scope. The two scenarios (SMB ops vs local atomic replace) are genuinely different and need separate policies.

**Files / sections changed**:
- `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` §16.4 — both `SMB_FILE_OPERATION_RETRY` + `ATOMIC_FILE_REPLACE_RETRY` listed; reconciliation note removes `'file.atomic_write_retry'`.

**Cross-layer impact**:
- **Services & Jobs**: file_manager (SMB) uses `SMB_FILE_OPERATION_RETRY`; excel_exporter / ical_exporter (local atomic replace) use `ATOMIC_FILE_REPLACE_RETRY`.
- **Communication**: upload_staging uses `UPLOAD_STAGING_RETRY` (separate policy).
- **Database**: backup operations use `BACKUP_RETRY` (separate policy).
- **UI / Lifecycle / Configuration / Logging / BL**: not direct file-retry consumers.

**Verification**: Blueprint §16.4 lists both `SMB_FILE_OPERATION_RETRY` + `ATOMIC_FILE_REPLACE_RETRY`. grep for `'file.atomic_write_retry'` returns only the reconciliation note.

**Residual risk**: none. **AtomicFileOps remains EXCLUDED** per §21.5 (no `AtomicFileOps` Protocol anywhere — neither in `shared_primitives/`, nor in `utils/file_safety/`, nor in any layer; atomic write owned by each owning service + Reliability primitive). **File Safety contract is APPROVED** per §21.8 (path/name validation only) at `Code/utils/file_safety/` — this is **distinct from AtomicFileOps exclusion** (Batch 19B / FC-0002 reconciliation, corrected scope). Earlier framing "File Safety / AtomicFileOps remains excluded" conflated the two; the canonical post-Batch-19B framing is: AtomicFileOps EXCLUDED + File Safety contract APPROVED (path/name only).

### F-009 Resolution

**Problem**: Architecture §22.10 declared "safe to start" as Eventing primitive blueprint + Reliability primitive blueprint + Services & Jobs Blueprint only. Architecture §1 (lines 4–5) states "هَدَفه الوحيد: حسم contracts + ownership + behavioral guarantees + forbidden patterns + acceptance criteria لِـ **Eventing primitive** و **Reliability primitive**". Blueprint §1.1 listed 16 Protocol shapes including `MainThreadDispatcher`, `CancelToken`, `ProgressCallback`, `CorrelationContext` — beyond Eventing + Reliability. Blueprint §5.1 created 6 sub-packages: `events/`, `threading/`, `reliability/`, `correlation/`, `contracts/`, `compatibility/` — only `events/` and `reliability/` mapped to architecture-approved primitives.

**Root cause**: Blueprint authors recognized that the supporting Protocol contracts (MainThreadDispatcher, CancelToken, etc.) genuinely cannot live in any single vertical layer (placing them in UI breaks Eventing's server-mode usability; placing them in Services breaks Reliability's Communication consumers; etc.) — but did not formally amend Architecture to authorize the supporting-contracts category.

**Options considered**:
1. Trim Blueprint to remove `threading/`, `correlation/`, `contracts/` and force layer futures to host the Protocols. Rejected — creates cross-vertical dependencies forbidden by Architecture Rules §3 + §2.2.
2. Amend Architecture §22.10 to formally authorize supporting Protocol contracts as adjuncts to Eventing + Reliability. Chosen.
3. Create a third primitive ("Threading primitive" or "Correlation primitive"). Rejected — over-engineers what is genuinely a small set of Protocol-only contracts.

**Chosen decision**: Architecture §22.11 amendment authorizes 6 supporting Protocol contracts as **adjuncts** to Eventing + Reliability (NOT new first-impl primitives in their own right):
1. `MainThreadDispatcher` Protocol (Eventing main-thread marshalling adjunct).
2. `CancelToken` Protocol (Reliability cancellation adjunct).
3. `ProgressCallback` Protocol + `ProgressUpdate` typed dataclass (Reliability long-operation observability adjunct).
4. `CorrelationContext` typed dataclass + `CorrelationIds` + `EventIds` (Eventing correlation_id propagation adjunct).
5. Cross-cutting typed exception base classes (FailureClassifier adjunct).
6. `Result[T, E]` generic typed dataclass + `start()/stop()` lifecycle Protocols (minimal supporting types).

The amendment explicitly forbids further expansion (new primitives outside this list) and explicitly preserves the **AtomicFileOps exclusion** (§21.5) — atomic write / copy / move are owned by each owning service per Manifest, not by Cross-Cutting. **File Safety contract is approved separately** per Batch 19B / FC-0002 + Architecture §22.12 amendment (path/name validation only at `Code/utils/file_safety/`); the §22.11 amendment (this section) is independent of the §22.12 File Safety amendment. The pre-Batch-19B "File Safety exclusion" framing is retired — the correct framing is "AtomicFileOps exclusion preserved + File Safety contract approved separately".

**Why this decision**: the 6 supporting contracts are demonstrably needed by multiple layers (UI / Services / Communication / Logging / Lifecycle); placing each in any single vertical layer would force every other layer to depend on that vertical (Architecture Rules §3 forbidden direct calls); creating a separate primitive for each would over-engineer Protocol-only contracts. Amendment captures the genuine architectural need without silent scope creep.

**Files / sections changed**:
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §22.10 — added bullet "Supporting Protocol contracts under Eventing + Reliability (per §22.11 amendment below)".
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §22.11 — new amendment subsection authorizing the 6 supporting contracts as adjuncts (NOT new primitives) with full justification per "Why not UI / Lifecycle / Services" boundary.
- `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` §23.2 entry 31 — closure summary entry recording the §22.11 amendment.

**Cross-layer impact**:
- **UI**: Qt-specific concrete `MainThreadDispatcher` lives in UI compose entrypoint (per UI future §10.5); UI consumes Cross-Cutting Protocol.
- **Services & Jobs**: concrete `CancelToken` lives in WorkerPool (per Services future §22); Services consumes Cross-Cutting Protocol.
- **Communication**: consumes `CorrelationContext` for cross-process correlation_id propagation.
- **Logging**: consumes typed exception base classes + `CorrelationContext` for log enrichment.
- **Lifecycle**: invokes `start()/stop()` on Eventing + Reliability via the lifecycle hooks Protocol.
- **Database**: consumes `CancelToken` for long DB ops (interrupted via cooperative cancel).
- **Configuration**: minimal — typed errors only.
- **BL**: zero consumption (per BL stays out of Cross-Cutting per Architecture §19).

**Verification**: Architecture §22.11 explicitly authorizes the 6 contracts; §23.2 entry 31 records the amendment; Blueprint §5.1 6-sub-package layout matches the amendment. New primitives outside this list still require Architecture amendment.

**Residual risk**: namespace boundary discipline relies on the §22.11 list staying complete. Future amendments to add supporting contracts must extend §22.11 explicitly.

---

### Validation searches performed

```
grep -n 'FailureClass\b' 00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md
  → only in §19.1 reconciliation note (recording rejected name)

grep -n 'FailureCategory' 00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md 00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md
  → architecture §13.1 + blueprint §19.1 + §19.2 + §19.3 — single canonical type

grep -n "'communication.transient_request'\|'communication.sse_reconnect'\|'database.transient_connection'\|'database.startup_probe'\|'file.atomic_write_retry'\|'external_reporter.send'" 00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md
  → only in §16.4 reconciliation note

grep -n 'SMB_FILE_OPERATION_RETRY\|UPLOAD_STAGING_RETRY\|ATOMIC_FILE_REPLACE_RETRY\|EXPORT_WRITE_RETRY\|IMPORT_FTS_RETRY\|SCHEDULER_RESCHEDULE_RETRY\|COMMUNICATION_REQUEST_RETRY\|DEAD_LETTER_DISPATCH_RETRY\|BACKUP_RETRY\|DB_TRANSIENT_RETRY\|NO_RETRY' 00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md
  → architecture §12.1 + blueprint §16.4 — single canonical registry

grep -n 'services.backup_seconds' 00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md
  → only in §18.2 reconciliation note

grep -n 'BACKUP_TIMEOUT' 00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md 00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md
  → architecture §15.2 + blueprint §18.2 — 120s preserved

grep -n 'audit_log.failure\|audit.alert_threshold_reached' 00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md 00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md
  → audit_log.failure: architecture §6.1 + §6.6 + blueprint §7.4 (canonical)
  → audit.alert_threshold_reached: only in reconciliation notes

grep -n "cycle.notification\|comm.rpc_default\|comm.changes_poll\|comm.upload_staging\|'communication.server_unavailable'\|'communication.event_stream_unavailable'\|'database.connection'" 00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md
  → cycle.notification + comm.* in §17.3 (canonical)
  → communication.server_unavailable / event_stream_unavailable / database.connection in §17.3 reconciliation note (recording removal/deferral)
```

### Follow-up dependencies (out-of-scope for Batch 1)

1. **Logging future architecture** (`08_logging_and_diagnostics/future/00_logging_diagnostics_future_architecture.md`): contains `AUDIT_LOG_FAILURE` references at lines 885 + 1099 + 2598 alongside `audit.alert_threshold_reached`. The canonical name in Cross-Cutting registry is now `audit_log.failure`. **Logging future should be reconciled in a follow-up batch** to use the canonical name consistently. NOT modified in Batch 1 (out of allowed-files scope).

2. **Communication future architecture / blueprint**: §10.8 introduced `comm.events_sse` breaker name (used in `04_communication/future/01_communication_implementation_blueprint.md:3016–3019`). Architecture §14.3 listed `comm.changes_poll` / `comm.upload_staging` / `comm.rpc_default` / `cycle.notification` / `secret_store.fetch` as examples. The `comm.events_sse` extension is treated as Architecture-compatible within the dot-namespaced scope (no breaking name-shape change). NOT modified in Batch 1 (Communication future is out of allowed-files scope).

3. **Logging future severity mapping**: Logging future §15.4 maps individual `FailureCategory` values to log severity. With the 16-value enum confirmed canonical, Logging future already aligns. NOT modified in Batch 1.

4. **CertificateMismatchError typed category**: currently mapped to `UNKNOWN` because Architecture §13.1 lacks a `CERTIFICATE_MISMATCH` category. If a future RetryPolicy needs cert-mismatch as a typed retry decision, Architecture §13.1 must be amended. NOT addressed in Batch 1 (no current consumer needs cert-mismatch as retry-decision input).

---

**End of RCG-001 Resolution Notes.**

---

**End of Cross-Cutting Primitives Implementation Blueprint (§31).**










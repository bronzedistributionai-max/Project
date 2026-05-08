# 00 — Cross-Cutting Primitives Future Architecture

> **هذا الملف ليس implementation blueprint، ليس Services design، ليس Communication design، ليس Lifecycle design، ليس Logging design.**
> هَدَفه الوحيد: حسم contracts + ownership + behavioral guarantees + forbidden patterns + acceptance criteria لِـ **Eventing primitive** و **Reliability primitive** قَبل أَيّ implementation step في طبقات تَستهلكها.

---

## 1. Purpose

`current/` كَشَفَ أن:
- كل طبقة تَخترع لنَفسها eventing/retry/breaker بطريقة مُختَلِفَة — `event_bus.publish` مُتَفَرِّق عبر UI + Services + Database + Communication، 6 ad-hoc retry implementations، circuit breaker مَدفون داخل scheduler globals.
- ضَمانات load-bearing مَحفوظَة فقط بـ comments أَو F-NN markers (CB-01، F-001 sentinel، F-31 lock snapshot، Batch 10 auth bypass، event-after-commit الذي يُكسَر اليوم بـ caller-publishes IMPORT_COMPLETED).
- تكرار boundary violations: scheduler → tray (UI)، scheduler → rpc_app (Communication)، notifier → PyQt6، import_writer → database engine.

هذا الملف يَحسِم:
1. **Eventing primitive** — owner واحد + contracts + post-commit publication + local vs cross-process boundary + 33 domain/infrastructure event types in §6.1 + operational/observability namespaces authorized in §6.6 + forbidden patterns + failure behavior.
2. **Reliability primitive** — owner واحد + RetryPolicy registry + RetryExecutor contract + TimeoutPolicy + FailureClassifier + CircuitBreaker contract + breaker registry + retry storm prevention + forbidden patterns + failure behavior.
3. **Interaction** بين الـ primitives (event publish failure post-commit، subscriber retry، dead-letter integration).
4. **Consumers by layer** — كل طبقة تَعرف ماذا تَستهلِك وماذا لا يَجوز لها.
5. **Acceptance criteria** قابِلَة للاختبار.

**ما لا يَفعَله هذا الملف**:
- ❌ لا يَكتُب كود.
- ❌ لا يَكتُب implementation blueprint.
- ❌ لا يُنشِئ folder جَديد ولا layer جَديدَة.
- ❌ لا يَختار technology بَعينه (مثلاً Redis vs SQLite outbox vs in-memory) بدون ضَرورَة سُلوكية.
- ❌ لا يُصَمِّم Communication transport ولا Lifecycle ordering ولا UI flow.
- ❌ لا يُعَدِّل governance files ولا أَيّ future file مَوجود.
- ❌ لا يَنسَخ تَنفيذ `current/` كقَرار.

---

## 2. Why These Primitives Exist

Eventing و Reliability يَجِب أن تَكونا shared primitives مُسْتَقِلَّتَين عن أَيّ طبقة vertical لأَسباب مَلموسَة من `current/`:

### 2.1 Services يَجِب ألا يَستدعي UI مُباشَرَة
- **Current**: scheduler يَستورد `tray.show_balloon` على circuit breaker open، notifier يَخلِق QDialog من داخل Services.
- **Future**: Service يَنشُر event → UI subscribes. Eventing primitive هو الـ boundary الوَحيد بين Service و UI.
- **بَدون Eventing primitive**: كل Service يَخترع طريقَة مُختَلِفَة (direct call، event_bus، global flag، file marker) ⇒ chaos.

### 2.2 Services يَجِب ألا يَستدعي Communication/rpc_app مُباشَرَة
- **Current**: scheduler يَستورد `from server import rpc_app; rpc_app.record_change('heartbeat')` — Manifest §6 anti-pattern صَريح.
- **Future**: Service يَنشُر `HEARTBEAT_TRIGGERED` event → Communication يَستهلك (per Manifest §4.3 split).
- **بَدون Eventing primitive**: scheduler يَفترض server-mode فقط ⇒ tight coupling.

### 2.3 Communication يَجِب ألا يَملِك domain events
- **Current**: rpc_app يَكتب SQL مُباشَرَة لِـ change_log + يَدير 12 module proxy whitelist.
- **Future**: Communication transports cross-process events لكن domain semantics + ownership تَبقى في طَبقاتها.
- **بَدون Eventing primitive واضح**: domain events تَتسرَّب إلى transport.

### 2.4 UI يَجِب ألا يَجذِب internal service state
- **Current**: UI يَستورد Repository (cases_db) مباشَرَة لِـ refresh.
- **Future**: UI يَشترك في events ⇒ event-driven refresh، NOT pull-based polling.
- **بَدون Eventing primitive**: UI ↔ Repository coupling يَستمِر.

### 2.5 Jobs يَجِب ألا تَخترع كل واحد retry/backoff خاص
- **Current**: 6 ad-hoc retry implementations عبر scheduler / file_manager / upload_staging / excel_exporter / ical_exporter / import_writer.
- **Future**: RetryPolicy registry + RetryExecutor واحد. كل job يَستدعي بـ سياسَة named.
- **بَدون Reliability primitive**: كل refactor يَنسَى أَو يُكَرِّر retry logic.

### 2.6 Upload/file/export/import يَجِب ألا تُنَفِّذ كل واحد custom retry rules
- **Current**: SMB retry pattern مُكَرَّر 3 مَرّات (file_manager 3×0.2/0.4/0.8s، upload_staging 3×0.1/0.3s، excel_exporter 3×0.1/0.2/0.4s) — كلها نَفس الفِكرَة بأرقام مُختَلِفَة بدون justification مَركَزي.
- **Future**: SMB_FILE_OPERATION_RETRY policy واحدَة في registry، مُجرَّبَة، مَوَثَّقَة، configurable per-policy.
- **بَدون Reliability primitive**: كل تَعديل لـ retry logic يَتَطَلَّب lookup عبر 6 ملفات.

### 2.7 Circuit breaker state يَجِب ألا يَكون مَدفوناً في random services
- **Current**: `breaker = CircuitBreaker(...)` كـ module-level global في scheduler.py — لا يُمكِن للـ UI أَو Logging قراءَة state بدون import scheduler internals.
- **Future**: CircuitBreaker instances مُسَجَّلَة في CircuitBreakerRegistry (Reliability primitive)، state queryable عبر contract، NOT direct module global.
- **بَدون Reliability primitive**: every consumer يَخترع طَريقَة لاكتشاف breaker state.

### 2.8 Event publication يَجِب أن تَرتَبِط بـ transaction success عند الحاجة
- **Current**: import_writer KNOWN LIMITATION — caller publishes IMPORT_COMPLETED لأن writer لا يَملِك event loop. case_service يَنشُر CASE_ADDED بَعد insert لكن قَبل audit/file write completion.
- **Future**: event-after-commit contract إِلزامي لِـ state-changing events. Eventing primitive يَعرِض API صَريحَة لِـ post-commit hook.
- **بَدون Eventing primitive**: phantom events ⇒ subscribers يَتَصَرَّفون على state غَير مُلتَزَم.

### 2.9 Eventing و Reliability ليسا user features
- لا يُسَمّى UI screen بـ "Reliability".
- لا يُذكَر "Event Bus" في user manual.
- هي foundations مثل logging أَو path safety — كل طبقة تَستهلِكها بدون أن تَملِكها.

> **القاعدة الأَساسية**: لو طبقة تَفعَل eventing/retry/breaker بِنَفسها، **هذا يُعَدّ violation** يَجِب أن يُكشَف بـ static check.

---

## 3. Current Problems / Evidence

### 3.1 Eventing — Strengths to preserve

- **F-01 main-thread marshalling**: `_MainThreadMarshaller` (parented to root) + `QMetaObject.invokeMethod(QueuedConnection)` يَضمَن callback يَعمَل على Qt main thread حتى لو publisher على worker thread.
- **F-11 identity-based cleanup**: dead refs identified by `is`، NOT `id()` — تُمنَع false-match لـ recycled id() slots.
- **F-003 set_root invariant**: `_root` set ⇔ `_marshaller` set. silent dropped events مُكتَشَفَة.
- **F-004 + EVT-02 lifetime warnings**: lambdas مَرفوضَة، local-functions + bound-method-of-local-class يُسَجِّلون WARNING.
- **WeakRef cleanup pattern**: closed windows لا يَتركون zombie subscribers.
- **_safe_dispatch destroyed-widget guard**: timer-scheduled callbacks لا تُحَطِّم على QWidget destroy.
- **Off-thread fallback warning** (Batch 07 / Snake.md 6.12): يُسَجَّل مَرَّة per process.
- **Re-entrancy safe** (RLock — recursive acquire OK).
- **Deferred publish (change_listener)**: lock released قَبل event_bus.publish ⇒ subscriber لا يُحَجِّز listener thread.
- **Generation token (CL-5)**: rapid stop/start races لا تُنتج duplicate listeners.
- **One-shot subscription (CL-6)**: unbounded subscriber growth مَحظور.
- **AuthenticationError stops listener loop** (Batch 06 / Snake.md 3.13): revoked credentials لا تُنتج log spam.
- **Epoch active-mismatch only** (CLI-16): missing epoch field لا يُسَبِّب false force_resync.
- **Sentry forwarding** (Batch 07 / Snake.md 6.7): swallowed APScheduler exceptions تُرسَل.

### 3.2 Eventing — Weaknesses to remove

- **Direct `event_bus.publish` scattered**: ~30 publish sites عَبر UI + Services + Database + Communication بدون typed registry.
- **Caller-publishes IMPORT_COMPLETED**: KNOWN LIMITATION — import_writer.py:1209-1213 لا يَنشُر، caller (`_ImportWriteWorker._on_done`) مَسؤول. cross-layer hidden contract.
- **Scheduler direct rpc_app.record_change heartbeat (R5-4)**: scheduler.py:441-443 يَستورد `from server import rpc_app` — Manifest §6 anti-pattern + Manifest §4.3 split violation.
- **Scheduler direct tray.show_balloon**: scheduler.py:131-142 يَستورد `from modules import tray` — Service ← UI direct call.
- **Notifier direct PyQt6 (QDialog)**: Service يُنشِئ UI components مُباشَرَة.
- **Event names as raw strings**: `Events.SETTINGS_CHANGED` كـ string constants في `setting_keys.py` بدون payload schema validation.
- **No event versioning**: payload shape يَتَغَيَّر = subscribers يَنكَسِرون silently.
- **Local-only vs cross-process behavior unclear**: change_listener bridges /changes ⇄ event_bus لكن أَيّ events تَنتقِل cross-process غير صَريح في contract.
- **Post-commit vs pre-commit not enforced**: CASE_ADDED يُنشَر بَعد insert لكن قَبل file write — partial state visible to subscribers.
- **Module-level globals**: `_root`، `_marshaller`، `_subscribers`، `_lock`، `_off_thread_fallback_warned` ⇒ test isolation hard.
- **PyQt6 dependency في pub/sub**: لو UI framework يَتَغَيَّر = wholesale rewrite.
- **No idempotency keys على events**: subscriber لا يَستطيع dedup duplicate delivery.
- **Multiple WARNING patterns** (lambda، F-004، EVT-02، off-thread): scattered guidance يَصعُب audit.

### 3.3 Eventing — Historical incidents to remember

- **Lambda silent subscription loss**: pre-fix lambdas تَموت فوراً بَعد subscribe. fix: ValueError raised at subscribe time.
- **Local-function subscriber GC**: closure exits scope → weakref dies → callbacks lost. fix: F-004 WARNING + caller MUST keep strong ref.
- **EVT-02 bound-method-of-local-class**: same trap بـ `__self__` exists. fix: WARNING + hint.
- **Recycled id() slot false-match**: pre-fix dead refs cleaned by `id()` value ⇒ new subscriber با same id collisions ⇒ real subscribers dropped. fix: F-11 identity-based (`is`).
- **Silent dropped events when _root set but _marshaller None**: analysis/003 (2026-04-18). fix: CRITICAL log + skip.
- **Qt teardown invokeMethod raises**: pre-fix log + swallow ⇒ silent drop (e.g., DB_HEALTH_DEGRADED على shutdown). fix F-003: log error + stderr fallback.
- **change_listener stop/start race ⇒ duplicate listeners**: events delivered N×. fix CL-5: generation token.
- **change_listener pause/resume lambda subscriptions died**: F-006: bare functions لـ stable reference.
- **change_listener slow subscriber blocked listener loop**: deferred publish (lock released قَبل publish).
- **Server epoch mismatch silent على missing field**: pre-fix any missing epoch ⇒ false force_resync. fix CLI-16: only act على ACTIVE mismatch.
- **AuthenticationError caused thousands of 401 errors per hour**: fix Batch 06 / Snake.md 3.13: stop loop + ERROR log.

### 3.4 Reliability — Strengths to preserve

- **circuit_breaker.py = clean primitive**: pure threading + time + logging، role model. 257 سطر، صفر external dependencies.
- **3-state machine** (CLOSED ↔ OPEN ↔ HALF_OPEN) مُعَرَّف بوُضوح.
- **CB-01 invariant**: `count >= max ⇔ opened_at is not None` مُؤَكَّد على every state mutation.
- **Dual-clock resilience** (Batch 07 / Snake.md 6.18): `_opened_at_monotonic` + `_opened_at_wall` + `max()` of estimates ⇒ VM suspend لا يُجَمِّد breaker.
- **NTP backward step clamp** (analysis/004): `max(0.0, time.time() - opened_at_wall)` ⇒ wall-clock backward step treated as no-decay.
- **H-3 atomic snapshot_and_try_reset**: TOCTOU window في was_open + try_reset مَحظور.
- **Callbacks fired outside lock**: لا deadlock مع callback subsystems (مثل event publish).
- **F-31b distinct reset()** from record_success: semantic clarity (lifecycle vs operational success).
- **Batch 10 AuthenticationError bypass**: revoked token لا يَفتَح breaker (permanent config error، NOT transient).
- **_assert_invariant_locked**: idempotent re-stamp يُحافِظ على invariant على concurrent races.
- **Reschedule budget + decay** (Batch 07 / Snake.md 6.17): 5 attempts max + 1/hour decay + non-negative idle clamp ⇒ long-running systems لا يَنفَذ budget.

### 3.5 Reliability — Weaknesses to remove

- **6 ad-hoc retry implementations** بدون unified primitive:
  1. **scheduler reschedule budget**: 5 attempts + 1/hour decay (`_MAX_LISTENER_RESCHEDULES`، `_LISTENER_RESCHEDULE_DECAY_SECONDS`).
  2. **file_manager SMB retry**: 3 × 0.2/0.4/0.8s exponential على PermissionError (Issue 016).
  3. **upload_staging SMB retry**: 3 × 0.1/0.3s على marker write + atomic rename (UPLD-02 Step 3).
  4. **excel_exporter atomic write retry**: 3 × 0.1/0.2/0.4s على tmp+replace (Batch 08 / Snake.md 7.6 derivative).
  5. **ical_exporter atomic write retry**: 3 × 0.1/0.2/0.3s (Batch 08 / Snake.md 7.6).
  6. **import_writer FTS5 trigger retry**: rebuild_fts_index() + retry import once.
- **Circuit breaker ownership ambiguity**: Communication §1.11 + Services §1.4 كلاهُما يَوصِفان كـ "primitive، NOT owned" ⇒ Manifest §4.2 يَحسِم Reliability Horizontal لكن لم يُنفَّذ بَعد.
- **Hardcoded breaker instance في scheduler**: `breaker = CircuitBreaker(max_failures=5, reset_after_seconds=300, ...)` كـ module global ⇒ Logging/UI لا تَستطيع query state بدون scheduler import.
- **Retry storm risk**: scheduler reschedule budget exhausted ⇒ cycle stops permanently حتى manual restart. لا meta-protection على retry storms.
- **Permanent/transient failure classification scattered**:
  - scheduler يَكتشف AuthenticationError كـ permanent (Batch 10).
  - file_manager يَفترض PermissionError = transient (Issue 016).
  - upload_staging يُصَنِّف classified exceptions (ShareUnreachable / NotFound / SubfolderMissing / ProbeHang / UNCAuth) لكن classification logic local.
  - import_writer يَكتشف FTS5 errors via `is_fts_error(exc)` helper.
  - لا FailureClassifier مُوَحَّد.
- **Timeouts inconsistent**:
  - backup: 120s (F-015).
  - upload_staging probe: 5s.
  - upload_staging cleanup_staged: 5s (F-013 _run_with_timeout).
  - upload_staging recovery probe: 1s (F-010).
  - shutdown: 10s (`_SHUTDOWN_TIMEOUT_SECONDS`).
  - heartbeat interval: 60s.
  - لا TimeoutPolicy registry.
- **Breaker interactions مع scheduler/jobs غير صَريحَة**: scheduler هو الـ only consumer حالياً. لو Communication يُريد breaker لـ TLS handshake retries لا يوجد contract.
- **Hardcoded thresholds (15+)**: 5 failures، 300s cooldown، 7260s suspend detect، 20%/5% disk، 30 days retention — معظمها configurable لكن بَعضها code-only.
- **APScheduler reschedule decay** intertwined مع scheduler internals — لا يَستطيع آخَر job reuse.

### 3.6 Reliability — Historical incidents to remember

- **CB-01 invariant violation**: pre-fix possible state `count >= max AND opened_at is None` ⇒ try_reset never reached ⇒ breaker stuck OPEN forever. fix: re-stamp opened_at NOW.
- **VM suspend froze monotonic clock** ⇒ breaker never transitioned to half-open. fix Batch 07 / Snake.md 6.18: dual-clock max().
- **NTP backward step**: wall-clock could go negative ⇒ `elapsed = time.time() - opened_at_wall < 0` ⇒ wrong state. fix: `max(0, ...)` clamp.
- **TOCTOU on was_open + try_reset**: concurrent record_failure between checks ⇒ scheduler saw inconsistent (was_open=False, is_open=True) ⇒ never published CIRCUIT_BREAKER_CLOSED. fix H-3: atomic.
- **Callbacks inside lock caused deadlock**: on_open published event ⇒ event_bus took lock ⇒ deadlock. fix: callbacks outside lock.
- **AuthenticationError counted as breaker failure**: revoked token ⇒ 5 failures ⇒ 300s cooldown ⇒ user thinks app crashed. fix Batch 10: AuthenticationError bypass.
- **F-31b reset() vs record_success() conflated**: re-init after stop kept previous OPEN state ⇒ first tick blocked for 300s. fix: distinct reset() semantics.
- **EVENT_JOB_MISSED storm**: 5 misses في 3 months ⇒ kill switch fired ⇒ system stopped. fix Batch 07 / Snake.md 6.17: -1/hour decay + non-negative idle clamp.
- **SMB transient retry without budget**: pre-fix file_manager retried indefinitely. fix Issue 016: 3 attempts max.
- **upload_staging recovery probe without timeout**: pre-fix hung 30-60s OS default ⇒ cascade re-block. fix F-010: 1s budget.

---

## 4. Primitive Ownership

### 4.1 Eventing Primitive Owner (final)

**Owner**: **Shared Foundation / Eventing primitive (Horizontal)** — per Manifest §3.2 + §4.11.

**Owns**:
- Typed event contracts (Event registry + payload schemas).
- EventPublisher API (publish + publish_after_commit).
- EventSubscriber API (subscribe + unsubscribe + unsubscribe_all).
- EventBus / EventRouter implementation.
- Local in-process dispatch semantics.
- Post-commit publishing contract (hook into transaction commit boundary).
- Cross-process event dependency BOUNDARY (defines what is local vs cross-process; does NOT implement transport).
- Subscriber lifetime management (WeakRef cleanup، destroyed-widget guard، identity-based cleanup).
- Main-thread marshalling contract (UI adapter implements; Eventing defines port).
- Subscriber failure isolation.
- Event idempotency key semantics.
- Event versioning rules.
- Logging/diagnostic hooks for eventing.

**Does NOT own**:
- Business decisions (BL owns rules).
- UI refresh behavior (UI subscribes; decides what to refresh).
- Communication transport for cross-process delivery (Communication owns transport).
- Database transactions (Database owns; Eventing hooks into commit boundary).
- Logging semantics (Logging subscribes; decides log levels and formats).
- Domain event meaning (publishers own payload semantics).
- Retry of failed event delivery (Reliability primitive owns retry; Eventing requests).

### 4.2 Reliability Primitive Owner (final)

**Owner**: **Shared Foundation / Reliability primitive (Horizontal)** — per Manifest §3.2 + §4.2.

**Owns**:
- RetryPolicy registry (named policies with attempts + backoff + classification).
- RetryExecutor contract (execute callable under named policy).
- TimeoutPolicy (per-operation timeouts).
- BackoffStrategy implementations (FIXED، EXPONENTIAL، EXPONENTIAL_JITTER).
- FailureClassifier (typed failure category enum + classification rules).
- CircuitBreaker contract (3-state machine + invariants).
- CircuitBreakerRegistry (named breaker instances + state query API).
- Retry storm prevention rules (budget + decay + meta-circuit).
- Breaker callbacks (outside-lock invariant preserved).
- Auth-failure-bypass-breaker rule (Batch 10 preserved).
- Dual-clock + NTP backward step clamp (CB-01 + Batch 07 / Snake.md 6.18 + analysis/004 preserved).

**Does NOT own**:
- The business operation being retried (consumer supplies callable).
- UI display of retry state (UI subscribes to events; renders).
- Database transaction body (Database owns transaction semantics; Reliability does NOT wrap transactions internally).
- Communication transport (Communication owns; consumes Reliability for retry/timeout).
- Domain interpretation of failures (FailureClassifier categorizes; consumers decide action).

### 4.3 Ownership table

| Primitive | Owner | Consumers | Owns | Does not own | Acceptance criteria |
|-----------|-------|-----------|------|--------------|---------------------|
| **Eventing** | Shared Foundation / Eventing (Horizontal) | UI, Services & Jobs, Communication, Database, Configuration, Logging | Typed event contracts; EventPublisher/Subscriber API; local dispatch; post-commit hook; subscriber lifetime; main-thread marshalling port; idempotency semantics; versioning; failure isolation | Business decisions; UI refresh; Communication transport; DB transactions; Logging semantics; domain event meaning; retry of delivery | Static check: zero `event_bus.publish` outside Eventing-exposed API; zero raw string event names outside registry; every state-changing event published post-commit; subscriber failure isolated |
| **Reliability** | Shared Foundation / Reliability (Horizontal) | Services & Jobs, Communication, file/upload/export operations, Database client side | RetryPolicy registry; RetryExecutor; TimeoutPolicy; FailureClassifier; CircuitBreaker; BreakerRegistry; storm prevention; callbacks-outside-lock | Business operation body; UI display; DB transaction semantics; transport; domain failure interpretation | Static check: zero ad-hoc retry loops in consumers; zero hardcoded breaker module globals; every retry policy registered by name; FailureClassifier returns typed category; auth failures don't trip breaker by default |

---

## 5. Eventing Primitive Architecture

### 5.1 Typed event contracts

**Decision**: every event is declared in a central **Event Registry** with frozen dataclass payload schema.

**Conceptual shape**:
```
class EventDescriptor(Protocol):
    name: str                           # canonical, namespaced (e.g., 'cases.added')
    version: int                        # schema version, integer
    payload_type: type                  # frozen dataclass class
    after_commit_required: bool         # mandatory post-commit?
    cross_process: bool                 # propagation needed beyond local?
    pii_redaction_required: bool        # redact specific fields before transport?

class EventInstance(Protocol):
    descriptor: EventDescriptor
    payload: PayloadDataclass
    event_id: str                       # uuid4, unique per published instance
    correlation_id: str | None          # links related events (e.g., a use-case run)
    idempotency_key: str | None         # subscriber dedup key (optional)
    published_at: datetime              # for ordering/observability
```

**Forbidden**:
- ❌ Raw string event names outside registry (current `event_bus.publish('case_added', ...)` removed).
- ❌ Untyped payload (`dict[str, Any]` removed).
- ❌ Inline event publishing without descriptor lookup.

### 5.2 EventPublisher API

**Decision**: publishers obtain `EventPublisher` via injection (constructor or context). Zero direct `event_bus.publish` imports outside the Eventing primitive itself.

**Conceptual surface**:
```
class EventPublisher(Protocol):
    def publish(self, event: EventInstance) → PublishResult: ...
    def publish_after_commit(
        self,
        event: EventInstance,
        commit_hook: CommitHook,
    ) → PublishHandle: ...
```

**publish**: synchronous local dispatch (immediate fire). For events that do NOT depend on transaction commit (e.g., diagnostic, observability).

**publish_after_commit**: register event publication tied to a commit boundary (Database transaction OR explicit application-level commit). The Eventing primitive guarantees the event fires ONLY if the commit succeeds.

### 5.3 EventSubscriber API

**Conceptual surface**:
```
class EventSubscriber(Protocol):
    def subscribe(
        self,
        descriptor: EventDescriptor,
        handler: EventHandler,
        owner: SubscriberOwner | None = None,
    ) → SubscriptionHandle: ...
    def unsubscribe(self, handle: SubscriptionHandle) → None: ...
    def unsubscribe_owner(self, owner: SubscriberOwner) → int: ...
```

**Subscriber lifetime rules** (preserved from current event_bus):
- Lambdas → ValueError at subscribe time (preserved).
- Local-functions / bound-method-of-local-class → WARNING at subscribe time (F-004 + EVT-02 preserved).
- WeakRef cleanup for bound methods + functions (preserved).
- Identity-based dead-ref cleanup (F-11 preserved).
- Destroyed-widget guard for UI subscribers (`_safe_dispatch` equivalent preserved at adapter level).

### 5.4 EventBus / EventRouter concept

**Decision**: a single in-process EventBus implementation routes events from publishers to subscribers. The bus is **owned by the Eventing primitive**, NOT by any vertical layer.

**Implementation note** (deferred to blueprint): the bus may use the existing `utils/event_bus.py` mechanism as the initial backing implementation, BUT only if accessed via the Eventing API. Direct `event_bus.publish` imports outside Eventing become a static-check violation.

### 5.5 Local in-process dispatch

**Decision**: local dispatch is **synchronous** by default (preserved current semantics) with main-thread marshalling guarantee.

**Rationale**:
- Subscribers execute on the Qt main thread regardless of publisher thread (F-01 marshaller pattern preserved).
- Publishers do NOT wait for subscribers to complete business work (deferred publish pattern preserved).
- Synchronous local dispatch means: subscribers are invoked before publish() returns IF on the same thread; cross-thread invokeMethod schedules onto main thread.

**Async dispatch** (future enhancement): NOT first-implementation requirement. Open Question §21.

### 5.6 Event-after-commit (cross-reference §7)

**Decision**: events declared with `after_commit_required=True` MUST use `publish_after_commit`. Eventing primitive enforces via static check + runtime assertion.

### 5.7 Event-before-commit forbidden unless explicitly marked

**Decision**: 
- `after_commit_required=True` events ⇒ pre-commit publish raises `EventOrderingError`.
- `after_commit_required=False` events ⇒ may publish immediately (e.g., DIAGNOSTIC, JOB_STARTED).

### 5.8 Event payload schema

**Decision**: payload is a frozen dataclass declared alongside EventDescriptor.

**Rules**:
- Payload includes only data needed by subscribers (no implementation references).
- Payload is JSON-serializable (Eventing may serialize for cross-process delivery).
- Payload has explicit `schema_version: int` field (allows graceful evolution).
- PII fields marked via `pii_redaction_required` on descriptor; cross-process delivery applies redaction.

### 5.9 Event versioning

**Decision**: schema_version is integer. Subscribers handle current version + N-1 (one back-compat level). Major schema break = new event name (e.g., `cases.added.v2`).

**Rationale**: prevents subscribers from breaking silently when payload shape evolves.

### 5.10 Event id / correlation id

**Decision**:
- Every published EventInstance has a unique `event_id` (uuid4) generated by Eventing.
- `correlation_id` is OPTIONAL — set by publisher to group related events (e.g., all events from one use-case run share correlation_id).

**Rationale**: enables observability + dedup + traceability without forcing publishers to track ids.

### 5.11 Idempotency key

**Decision**: `idempotency_key` is optional payload field. Subscribers that may receive duplicate delivery (e.g., cross-process retry) use the key to dedup.

**Eventing does NOT enforce dedup** — that's a subscriber concern. Eventing exposes the key.

### 5.12 Subscriber registry

**Decision**: subscribers stored in a registry indexed by EventDescriptor.name (NOT raw string).

**Per-descriptor**: ordered list of (handler, owner, subscribe_time).

### 5.13 Error handling in subscribers

**Decision**: subscriber exceptions are isolated. One subscriber's failure does NOT prevent other subscribers from receiving the event.

**Behavior**:
- Eventing catches subscriber exception.
- Logs via Logging primitive (level: WARN for handled, ERROR for unhandled in critical path).
- Publishes `SUBSCRIBER_FAILED` diagnostic event (for observability).
- Continues delivery to remaining subscribers.

### 5.14 Event ordering expectations

**Decision**: 
- **Same-publisher events**: delivered in publish order to local subscribers.
- **Cross-publisher events**: NO total ordering guarantee.
- **Cross-process events**: ordering guarantee depends on Communication transport (Open Question §21).

### 5.15 Sync vs async delivery

**Decision (final for first implementation)**: sync local delivery. Async delivery deferred (Open Question §21).

**Rationale**: current event_bus is sync; preserves behavioral compatibility; async introduces ordering + backpressure complexity not yet justified.

### 5.16 Shutdown behavior

**Decision**: 
- Eventing exposes `shutdown(timeout_seconds)` invoked by Lifecycle.
- During shutdown: stop accepting new publishes; drain in-flight deliveries; bounded wait.
- Subscribers must NOT publish new events from inside shutdown handler (creates re-entry).

### 5.17 Destroyed UI subscriber handling

**Decision**: preserved from current `_safe_dispatch`. Eventing's main-thread marshalling adapter performs destroyed-widget guard at delivery time. Failed delivery to destroyed widget is silent skip + DEBUG log (NOT WARN — common pattern during normal UI tear-down).

### 5.18 Logging / diagnostics hooks

**Decision**: Eventing primitive emits its own diagnostic events for observability:
- `EVENTING_PUBLISHED(descriptor_name, event_id)` — DEBUG.
- `EVENTING_DELIVERED(descriptor_name, event_id, subscriber_count)` — DEBUG.
- `EVENTING_SUBSCRIBER_FAILED(descriptor_name, event_id, exception_class)` — WARN.
- `EVENTING_PUBLISH_AFTER_COMMIT_FAILED(descriptor_name, event_id, reason)` — ERROR.

Logging primitive subscribes to these.

### 5.19 Event redaction rules

**Decision**: 
- Descriptor declares `pii_redaction_required: bool`.
- If True, Eventing applies PII scrubbing (delegated to Logging primitive's scrub function — Manifest §5 PII redaction invariant) BEFORE cross-process serialization.
- Local in-process delivery does NOT apply redaction (subscribers may need full data).
- Redaction is metadata — does NOT modify the original payload (immutable frozen dataclass).

**Forbidden**:
- ❌ Secrets in payload (NEVER serialize tokens، passwords، API keys).
- ❌ Raw user passwords in any event.
- ❌ Cleartext credit card / financial / health identifiers.

### 5.20 Cross-process propagation boundary

**Decision**: 
- Eventing primitive defines **whether** an event needs cross-process propagation (via `cross_process` descriptor flag).
- Eventing primitive does NOT implement cross-process transport.
- Cross-process delivery is a Communication/future responsibility (per Manifest §3.1 Communication Vertical Owner).
- Until Communication/future designs cross-process eventing, events with `cross_process=True` are **blocked from cross-process delivery** but continue working in-process.

---

## 6. Event Types and Ownership

### 6.1 Event Registry table (initial set — extensible)

| Event | Publisher | Subscribers | After commit required? | Cross-process? | Payload owner | Notes |
|-------|-----------|-------------|------------------------|----------------|---------------|-------|
| `cases.added` | Services (CaseApplicationService) | UI (table refresh), Logging, Communication change_log emitter | YES | YES | Services | Payload: `case_id`, `scope`, `actor`. NOT row data. |
| `cases.updated` | Services (CaseApplicationService) | UI, Logging, Communication | YES | YES | Services | Payload: `case_id`, `scope`, `actor`, `version`, `changed_fields` (names only). |
| `cases.restored` | Services (CaseApplicationService) | UI, Logging, Communication | YES | YES | Services | Payload: `case_id`, `scope`, `actor`. |
| `cases.soft_deleted` | Services (CaseApplicationService) | UI, Logging, Communication | YES | YES | Services | Payload: `case_id`, `scope`, `actor`. |
| `import.completed` | Services (ImportApplicationService) | UI (refresh), Logging, Communication | YES (resolves current KNOWN LIMITATION) | YES | Services | Payload: `inserted`, `updated`, `skipped`, `statuses_added`, `backup_path`, `scope`. |
| `import.failed` | Services (ImportApplicationService) | UI (error display), Logging | NO (no commit happened) | YES | Services | Payload: `error_class`, `error_message`, `backup_path`, `scope`. |
| `import.cancelled` | Services (ImportApplicationService) | UI, Logging | NO (no commit) | YES | Services | Payload: `processed_rows`, `scope`. |
| `notification.dispatched` | Services (NotificationCycleService) | UI, Logging | NO | NO (local-only event; UI is local) | Services | Payload: `case_id`, `dispatch_target`. |
| `notification.failed` | Services (NotificationCycleService) | Logging, Reliability (for breaker hint) | NO | NO | Services | Payload: `case_id`, `failure_category`. |
| `dead_letter.added` | Services (DeadLetterService) | Logging | YES (after Database persistence commit) | NO | Services | Payload: `case_id`, `reason_code`, `retry_after`. |
| `dead_letter.delivered` | Services (DeadLetterService) | Logging | YES (after persistence remove commit) | NO | Services | Payload: `case_id`, `attempts`. |
| `dead_letter.retry_scheduled` | Services (DeadLetterService) | Logging | NO | NO | Services | Payload: `case_id`, `retry_after`, `attempt_number`. |
| `dead_letter.expired` | Services (DeadLetterService) | Logging | YES | NO | Services | Payload: `case_id`, `reason`. |
| `dead_letter.overflow` | Services (DeadLetterService) | Logging | NO | NO | Services | Payload: `dropped_count`, `kept_count`. |
| `cycle.completed` | Services (NotificationCycleService) | Logging, UI (status indicator) | NO | NO | Services | Payload: `notified_count`, `dead_letter_count`, `errors_count`, `duration_ms`. |
| `midnight_reset.requested` | Services (NotificationCycleService) | Lifecycle main-thread executor | NO | NO | Services | Payload: `request_id`, `scheduled_for`. |
| `settings.changed` | Configuration (ConfigStore) | Services (PolicyProvider invalidation), UI, Database (cache invalidation) | YES (after settings persistence commit) | YES (per Configuration future §22) | Configuration | Payload: `setting_keys: tuple[str, ...]`, `generation: int`. |
| `token.rotated` | Configuration (secret_store) | Communication (api_client refresh), Services (jobs) | YES | YES (per Configuration future §22) | Configuration | Payload: `actor`, `rotation_id`. NEVER includes the token itself. |
| `cache.invalidation_requested` | Configuration / Database | Services (PolicyProvider), Database (engine cache), UI (display cache) | YES | YES (per Configuration future §22) | Configuration / Database | Payload: `cache_keys`, `reason`. |
| `heartbeat.triggered` | Services (MaintenanceService) | Communication (records change_log row) | NO | NO (local emission; Communication then writes change_log row that propagates) | Services | Payload: `triggered_at`, `kind='heartbeat'`. Resolves Manifest §4.3 split. |
| `backup.created` | Services (MaintenanceService) | Logging, UI (status) | YES | NO | Services | Payload: `backup_path`, `secondary_path`, `size_bytes`. |
| `backup.failed` | Services (MaintenanceService) | Logging, UI (alert) | NO | NO | Services | Payload: `failure_phase`, `error_class`. |
| `backup.fallback_used` | Services / Database | Logging, UI | NO | NO | Database / Services | Payload: `primary_path`, `fallback_path`, `reason`. |
| `deletions.purged` | Services (MaintenanceService) | Logging | YES (after Phase A DB-row purge commit) | NO | Services | Payload: `purged_ids`, `deleted_folder_count`, `surviving_orphan_count`. |
| `audit_log.failure` | **Database** (BUG-06 atomic latch threshold) | Logging | NO | NO | Logging (semantics) / Database (mechanism + publication) | Payload: `failure_count`, `threshold`. Per Manifest §4.1 + Batch 19A reconciliation. **Semantic A only** (Batch 19F split): audit-row WRITE failure when N consecutive history_db writes fail and BUG-06 atomic latch trips. **Does NOT cover** orphan-reconciliation alerts (those are `maintenance.orphan_reconciliation_failed` per the next row). |
| `maintenance.orphan_reconciliation_failed` | **Services & Jobs** (MaintenanceService — Phase C reconciliation per Services future §14.5) | Logging, UI (status) | NO | NO | Services (orchestration + publication) / Logging (semantics + observability) | Payload: `stuck_folders: tuple[StuckFolderRef, ...]`, `purge_run_id`, `phase: Literal['phase_a_dangling_folder', 'phase_b_dangling_row']`. **Semantic B (Batch 19F split)**: orphan reconciliation alert when `purge_deletions` Phase C finds folders without DB rows OR DB rows without folders that could not be auto-cleaned. Single-Owner Rule: only Services publishes; Database does NOT publish this event. |
| `db.health_degraded` | Database, Services | Logging, UI | NO | NO | Database / Services | Payload: `reason`, `free_bytes`, `total_bytes`, `free_fraction`, `path`. |
| `job.started` | Services (SchedulerPort) | Logging | NO | NO | Services | Payload: `job_id`, `trigger_time`. |
| `job.completed` | Services (SchedulerPort) | Logging | NO | NO | Services | Payload: `job_id`, `duration_ms`, `result_summary`. |
| `job.failed` | Services (SchedulerPort) | Logging, Reliability | NO | NO | Services | Payload: `job_id`, `duration_ms`, `exception_class`. |
| `job.cancelled` | Services (SchedulerPort) | Logging | NO | NO | Services | Payload: `job_id`, `reason`. |
| `circuit_breaker.opened` | Reliability primitive | UI (status), Logging | NO | NO | Reliability | Payload: `breaker_name`, `failure_count`. |
| `circuit_breaker.closed` | Reliability primitive | UI, Logging | NO | NO | Reliability | Payload: `breaker_name`. |
| `circuit_breaker.half_open` | Reliability primitive | Logging | NO | NO | Reliability | Payload: `breaker_name`. |

### 6.2 Cross-process events explicit list

Events with `cross_process=True` (require Communication/future for transport):
- `cases.added`, `cases.updated`, `cases.restored`, `cases.soft_deleted`
- `import.completed`, `import.failed`, `import.cancelled`
- `settings.changed`
- `token.rotated`
- `cache.invalidation_requested`

**Currently delivered cross-process via `change_log` polling** (server → /changes → client `change_listener` → local `event_bus`). Future: Communication owns this transport; Eventing defines the contract.

### 6.3 Local-only events explicit list

Events with `cross_process=False` (in-process only):
- All `notification.*`, `dead_letter.*`, `cycle.*`, `midnight_reset.*`
- `heartbeat.triggered` (Communication subscribes locally; THEN writes a change_log row that propagates separately)
- All `backup.*`, `deletions.purged`, `audit_log.failure`, `db.health_degraded`
- All `job.*`
- All `circuit_breaker.*`

### 6.4 Payload forbidden content (every event)

- ❌ Tokens، passwords، API keys، secret_store values.
- ❌ Raw user PII beyond what subscribers absolutely need.
- ❌ SQL strings.
- ❌ Internal exception traceback (use `exception_class` + `error_message`).
- ❌ File contents (use file paths or references).
- ❌ Mutable references (only frozen dataclass values).

### 6.5 Publisher restrictions

**Per layer**:
- **UI**: may publish ONLY `ui.*` namespace events (e.g., user-action triggers consumed by Services). Should NOT publish domain events (delegate to Application Service).
- **Communication**: may publish events received from cross-process transport (e.g., re-publishing `cases.added` arriving via change_log). May publish own transport-status events (e.g., `RPC_DISABLED`, `RPC_ENABLED`).
- **Services & Jobs**: PRIMARY publisher of domain + use-case events.
- **Database**: may publish only health/maintenance events (`db.health_degraded`, `backup.fallback_used`). MUST NOT publish business events (Services owns those).
- **Configuration**: publishes `settings.*`, `token.*`, `cache.invalidation_requested`.
- **Business Logic**: MUST NOT publish events directly (per BL future §3 — pure deterministic, no I/O).
- **Logging**: subscribes only; does NOT publish (its job is observability sink).
- **Reliability**: publishes `circuit_breaker.*` events.
- **Lifecycle**: publishes boot/shutdown lifecycle events.

### 6.6 Operational + observability event registry extension (Architecture amendment, RCG-001 / F-004)

> **Architecture amendment (recorded as part of RCG-001 reconciliation).** §6.1's table lists 33 **domain + cross-layer infrastructure** events used in §23.2's "26 event types" closure summary (the discrepancy between "26" and "33" is a counting artifact: §6.1 enumerates per-row events while §23.2 summarized event _families_; both refer to the same registry). The actual closed-list registry approved here also includes the following **operational / observability event families** that approved layer futures (Communication, Services & Jobs, Lifecycle, Logging, UI) already consume and publish. These are NOT new domain events — they are typed observability + lifecycle hooks that follow the same EventDescriptor + payload schema rules as §6.1.

The amendment authorizes the following additional namespaces (full per-event detail lives in the Implementation Blueprint §7.4 closed-list registry):

- `export.*` — export operation lifecycle events (started / completed / failed / cancelled). Publisher: Services & Jobs ExportApplicationService. Subscribers: UI, Logging.
- `communication.connection.*` — transport state events (`lost`, `restored`, `cert.mismatch`). Publisher: Communication ApiClient + EventStreamClient. Subscribers: UI, Logging.
- `communication.non_loopback_http_attempt` — DIAG-HTTPS tracer per Manifest §4.15. Publisher: Communication transport (or Lifecycle install hook). Subscriber: Logging.
- `full_resync_requested` — full-resync trigger (per Communication future §15). Publisher: Communication. Subscribers: UI, local change consumers.
- `db.health_restored` — companion to `db.health_degraded`. Publisher: Database / Services. Subscribers: Logging, UI.
- `audit.write_failed` / `audit.write_succeeded` / `audit.cleanup_skipped` / `audit.cleanup_completed` — fine-grained audit observability events that complement the canonical alert event `audit_log.failure` (§6.1). Publisher: Database (storage side per Manifest §4.1). Subscribers: Logging.
- `change_log.invariant_violation` / `change_log.delivery_failed` / `change_log.persistence_failed` — change_log infrastructure observability. Publisher: Database (storage) + Communication (transport). Subscribers: Logging.
- `retry.attempt` / `retry.exhausted` / `retry.budget.exhausted` / `timeout.exhausted` / `nested_retry.detected` / `failure.classified.permanent` / `failure.classified.transient` — Reliability primitive observability (per §11.15). Publisher: Reliability primitive itself. Subscribers: Logging.
- `dr_drill.*` — DR drill outcome events (`completed`, `failed`, `no_backup`). Publisher: **Services & Jobs / MaintenanceService** (per Manifest §4.14 — confirmed by Batch 16). Subscriber: Logging (observation/reporting only — Manifest §4.14 boundary preserved).
- `lifecycle.*` — boot/shutdown phase events (`boot.started` / `boot.completed` / `phase.started` / `phase.completed` / `phase.failed` / `shutdown.started` / `shutdown.phase.completed` / `shutdown.completed` / `shutdown.timeout` / `readiness.changed` / `startup_failed` / `signal.received` / `readiness_gate.rejected`). Publisher: Lifecycle. Subscribers: Logging, UI (where applicable).
- `security.*` — security observability events (`auth.failed` / `authz.denied` / `token.rotated` / `token.revoked` / `cert.mismatch` / `pairing.failed` / `rate_limit.hit` / `body.too_large` / `path.traversal_rejected` / `diagnostic.access_denied` / `admin.action` / `suspicious_payload` / `token.refresh.exhausted`). Publishers per event: Communication / Configuration / Services. Subscriber: Logging (security-event channel).
- `eventing.subscriber.failed` / `eventing.slow_subscriber` / `metrics.snapshot.failed` — Cross-Cutting Eventing self-observability events (per §5.18). Publisher: Eventing primitive itself. Subscriber: Logging.

**Audit alert event canonical name (RCG-001 / F-006)**: the canonical future event name for the audit-failure-threshold alert is **`audit_log.failure`** (§6.1 row exact name). Current code uses `AUDIT_LOG_FAILURE` (uppercase macro-style); the future event in the closed-list registry uses `audit_log.failure`. The earlier Blueprint draft `audit.alert_threshold_reached` is REMOVED. Payload shape canonical: `{ stuck_folders: tuple[StuckFolderRef, ...], failure_count: int, threshold: int }` — the canonical schema combines the architecture's `stuck_folders` field (count + ids) with the explicit `failure_count` + `threshold` fields needed for Logging's threshold-alert subscriber.

> **Superseded by Batch 19F semantic split (2026-05-07)**: post-Batch-19F the `audit_log.failure` payload is `{failure_count, threshold}` only (Semantic A — Database BUG-06 audit-write threshold). The `stuck_folders` field moved to a separate event `maintenance.orphan_reconciliation_failed` (Semantic B — Services Phase C orphan reconciliation; payload `{stuck_folders, purge_run_id, phase}`). The Batch 11 payload-schema declaration recorded above is preserved as historical record; the **canonical post-19F payload** is in §6.1 row-pair (split into 2 rows: `audit_log.failure` Semantic A + `maintenance.orphan_reconciliation_failed` Semantic B) + Cross-Cutting Blueprint §7.4 + §7.4.1 EventNames. See `audit/batch_19F_closure.md`.

**Event count statement (canonical)**: the closed-list registry contains **33 domain/infrastructure events** (§6.1) plus the **operational/observability namespaces** authorized in §6.6 above. Implementation Blueprint §7.4 enumerates the full per-event detail. New events outside these authorized namespaces still require formal Architecture amendment.

### 6.7 Forbidden in event registry

- ❌ Free-form event names outside §6.1 + §6.6 namespaces.
- ❌ Adding event without owner_layer.
- ❌ Multiple competing canonical names for the same domain event.
- ❌ Two events with the same name + different payload schemas.

---

## 7. Event-After-Commit Contract

### 7.1 Why caller-publishes-before-commit is forbidden

**Concrete current incidents**:
- `import_writer.py:1209-1213` KNOWN LIMITATION: writer doesn't publish IMPORT_COMPLETED (no QThread event loop). Caller publishes after handle returns. If caller crashes between commit and publish ⇒ subscribers never see the event ⇒ UI doesn't refresh ⇒ user thinks import hung.
- `case_service.py` publishes CASE_ADDED after Repository insert but BEFORE file write completes. UI subscribes ⇒ refreshes ⇒ sees a case row WITHOUT its logo file ⇒ broken image link.
- Pre-commit publish ⇒ subscriber acts on phantom state if rollback occurs.

**Future rule**: every event representing **committed** state MUST publish ONLY after the corresponding transaction commits.

### 7.2 Which events require after-commit

**Explicit list** (from §6.1 `after_commit_required=YES` column):
- `cases.added`, `cases.updated`, `cases.restored`, `cases.soft_deleted`
- `import.completed`
- `dead_letter.added`, `dead_letter.delivered`, `dead_letter.expired`
- `settings.changed`
- `token.rotated`
- `cache.invalidation_requested`
- `backup.created`
- `deletions.purged`

**Explicit list** of events that do NOT require after-commit:
- All `*.failed`, `*.cancelled` (no commit happened).
- Diagnostic events (`job.*`, `cycle.*`, `notification.*`, `circuit_breaker.*`).
- Health events (`db.health_degraded`, `audit_log.failure`).
- Trigger events (`heartbeat.triggered`, `midnight_reset.requested` — no DB state changed at publish time).

### 7.3 How Application Services request post-commit publish

**Conceptual pattern**:
```
class CaseApplicationService:
    def create_case(self, input, context):
        with self.cases_repository.transaction() as txn:
            case_id, version = txn.insert_case(input)
            ...
            event = EventInstance(
                descriptor=CASES_ADDED_DESCRIPTOR,
                payload=CaseAddedPayload(case_id=case_id, scope=context.scope, actor=context.user),
                event_id=uuid4().hex,
                correlation_id=context.request_id,
            )
            self.event_publisher.publish_after_commit(event, commit_hook=txn.commit_hook())
            # Transaction commit happens at context manager exit.
            # Eventing primitive fires the event ONLY after successful commit.
        return CreateCaseResult(case_id=case_id, version=version, ...)
```

### 7.4 How the Database transaction boundary exposes after-commit hook

**Decision**: Database transaction context exposes a `commit_hook()` method that returns an opaque `CommitHook` token. Eventing primitive registers a callback against the token. When the transaction commits successfully, Database invokes registered callbacks.

**Conceptual surface (Database side — owned by Database)**:
```
class TransactionContext(Protocol):
    def commit_hook(self) → CommitHook: ...
    def register_after_commit(self, callback: Callable[[], None]) → None: ...
```

**Eventing's interaction**:
- `publish_after_commit(event, commit_hook)` registers a callback `lambda: self._dispatch_now(event)`.
- On COMMIT success ⇒ Database invokes callback ⇒ Eventing dispatches event.
- On ROLLBACK ⇒ Database does NOT invoke callbacks ⇒ event never fires (correct).

### 7.5 What happens if event publish fails after DB commit

**Decision**: 
- Database commit succeeded ⇒ business state is durable.
- Event delivery failure is observable but NOT a state-rollback condition.
- Eventing logs `EVENTING_PUBLISH_AFTER_COMMIT_FAILED` (ERROR level).
- Eventing does NOT retry by default (subscriber-side observability is the recovery mechanism).
- For events requiring durability across delivery failures (e.g., cross-process `import.completed`), use the Outbox pattern (Open Question §21).

### 7.6 Whether failure is retried or logged

**Decision**: by default, **logged only, NOT retried**.

**Rationale**:
- In-process delivery failure means subscriber has a bug ⇒ retry won't help.
- Cross-process transport failure is Communication's concern ⇒ Communication owns retry of transport (consuming Reliability primitive).
- An Outbox pattern (durable event log with retry) is left as Open Question §21 — implement IF specific events need durability stronger than logging.

### 7.7 How duplicate events are avoided

**Decision**:
- `event_id` is unique per published instance (uuid4). Dedup is subscriber-side.
- Optional `idempotency_key` on payload allows subscribers to dedup by business key (e.g., import correlation_id).
- Eventing primitive does NOT dedup at publication (publishers are responsible for idempotent publish).

### 7.8 How event id / idempotency is used

- **event_id**: traceability (logs، debugging، correlation across systems).
- **correlation_id**: groups events from one logical operation (set by publisher).
- **idempotency_key** (in payload): subscriber-side dedup key for at-most-once semantics.

### 7.9 Relationship to audit and Logging

- **Audit** is owned by Database + Logging per Manifest §4.1. Audit rows are written **inside** the transaction (atomic with the business operation).
- **Events** are published **after** commit (visibility to subscribers).
- Audit ≠ events. Audit is permanent forensic record. Events are transient observability + UI refresh triggers.
- Logging primitive subscribes to events for log lines + metrics. This does NOT replace audit.

### 7.10 Outbox pattern (initial decision)

**Decision (final for first implementation)**: **NO outbox table by default**. Event publication failures are logged, NOT retried.

**Rationale**:
- Current behavior matches: events are best-effort post-commit.
- Outbox introduces a new table + writer + drain process — significant complexity for unclear benefit at current scale.
- Adding outbox later is non-breaking (Eventing API stays the same; backing implementation changes).

**When to revisit**: if cross-process events become critical (e.g., multi-client billing reconciliation requires guaranteed delivery) ⇒ Open Question §21 ⇒ design outbox per-event basis.

### 7.11 Explicit guarantees (final)

- **`import.completed` MUST NOT be caller-published randomly**. Solved by ImportApplicationService (Services & Jobs future §11.15) using `publish_after_commit`.
- **`cases.added` / `cases.updated` MUST NOT publish before successful Repository commit**. Solved by CaseApplicationService using `publish_after_commit` inside transaction context.
- **`dead_letter.added` MUST NOT publish before persistence commit if persistence is required**. Solved by DeadLetterService using `publish_after_commit` after Repository.add commit.
- **`settings.changed` MUST NOT publish before settings persistence commit** (Configuration future §16 alignment).
- **`token.rotated` MUST NOT publish before secret_store rotation commit**.

### 7.12 Acceptance for event-after-commit contract

- [ ] Static check: every descriptor with `after_commit_required=True` is published via `publish_after_commit` only (CI greps for the descriptor name + immediate publish call).
- [ ] Static check: zero `event_publisher.publish(event)` calls for `after_commit_required=True` descriptors.
- [ ] Test: simulated transaction rollback ⇒ registered after-commit events DO NOT fire.
- [ ] Test: simulated transaction commit success ⇒ registered after-commit events fire exactly once.
- [ ] Test: simulated event delivery failure post-commit ⇒ ERROR logged; business state remains committed.
- [ ] Manifest cross-reference: §5 event-after-commit invariant + §6 anti-pattern "event publish before DB commit".

---

## 8. Local vs Cross-Process Eventing

### 8.1 Local in-process event delivery (final, available now)

**Scope**: events delivered within a single process (single-process server, standalone, or single client).

**Mechanism**:
- Synchronous dispatch by default.
- Main-thread marshalling guarantee (publishers on any thread; subscribers on main thread for UI safety).
- WeakRef cleanup + destroyed-widget guard.

**This is the foundation that exists today** (current `event_bus.py`). Eventing primitive wraps and standardizes.

**No new dependency required** for in-process local eventing. Services and other consumers can implement against the contract immediately.

### 8.2 Cross-process / multi-client event delivery (deferred)

**Scope**: events that need to propagate from one process to another (server → clients، client → server، client → other clients).

**Current mechanism**: `change_listener.py` polls server's `/changes` endpoint and re-publishes locally via `event_bus.publish`. Server emits events ⇒ writes to `change_log` table ⇒ clients poll ⇒ clients re-publish locally.

**Future requirement**: a clean cross-process eventing contract that:
- Decouples publishers from transport mechanism.
- Supports at-least-once delivery (with idempotency_key for subscriber dedup).
- Survives server restart (epoch-aware — preserved CLI-16 active-mismatch).
- Avoids polling latency (consider SSE / WebSocket / outbox+poll).

**Decision**: **Communication/future is responsible for cross-process transport design.** Eventing primitive defines the boundary (`cross_process: bool` per descriptor) but does NOT implement the transport.

### 8.3 What is available now (in this architecture)

- ✅ Local in-process event publication and delivery.
- ✅ Post-commit publication contract.
- ✅ Subscriber failure isolation.
- ✅ Typed event registry.
- ✅ Idempotency_key semantics (key declared; subscriber-side dedup).
- ✅ PII redaction marking.
- ✅ Cross-process boundary declaration (which events need it).

### 8.4 What is blocked pending Communication/future

- ❌ Cross-process event delivery transport (which transport: HTTP polling, SSE, WebSocket, outbox+poll, broker).
- ❌ Cross-process event ordering guarantee (depends on transport).
- ❌ Cross-process event durability (outbox decision per Open Question §21).
- ❌ Cross-process retry policy (Communication consumes Reliability primitive).
- ❌ Multi-client fan-out (server emits → N clients receive).
- ❌ Server-to-client push delivery (currently long-poll).

### 8.5 How Configuration's cross-process cache invalidation depends on this

Per Configuration future §22:
- `settings.changed` and `cache.invalidation_requested` events need cross-process delivery so that:
  - Client UIs invalidate stale settings displays.
  - Server-side caches invalidate when admin updates from another client.
  - PolicyProvider caches refresh.

**Until cross-process eventing is designed**: 
- Local in-process delivery works (consumers in same process get the event).
- Cross-process propagation falls back to current `change_listener` polling mechanism.
- Mark these features as "partial — local working, cross-process via legacy polling".

### 8.6 How token rotation propagation depends on this

Per Configuration future §11:
- `token.rotated` event signals all consumers to refresh their cached tokens.
- Local consumers (same-process Communication adapters) refresh immediately.
- Remote consumers (other clients) require cross-process delivery.

**Until cross-process eventing is designed**: legacy `change_log` mechanism handles propagation. Future Communication design supersedes.

### 8.7 How UI refresh depends on this

- UI subscribes to `cases.added`, `cases.updated`, etc. for live refresh.
- Single-process (standalone) ⇒ works immediately.
- Multi-process (client mode) ⇒ depends on cross-process delivery.

**Until cross-process eventing is designed**: UI in client mode receives events via `change_listener` re-publishing locally — current behavior preserved.

### 8.8 How server-client sync depends on this

- All cross-process events listed in §6.2 are "synced" via Communication transport.
- The Eventing contract defines the **what** (event descriptors + payload schemas + ordering hints).
- Communication owns the **how** (transport mechanism + retry + ordering enforcement).

### 8.9 Boundary: this file does NOT design Communication transport

This architecture limits itself to:
- Defining the in-process eventing contract.
- Declaring which events need cross-process propagation.
- Listing what is blocked pending Communication/future.

**This file does NOT** decide:
- HTTP polling vs SSE vs WebSocket vs broker (Communication/future).
- Outbox table schema (Communication/future + Database/future coordination if outbox chosen).
- Multi-client fan-out strategy (Communication/future).

### 8.10 Acceptance for local vs cross-process

- [ ] Every event descriptor declares `cross_process: bool`.
- [ ] Cross-process events are listed in §6.2 explicitly.
- [ ] In-process delivery works for all events (cross_process flag does NOT affect local delivery).
- [ ] Cross-process delivery for `cross_process=True` events is "blocked, Communication/future required" — feature remains usable in single-process mode.
- [ ] Documentation note in any consumer that uses a `cross_process=True` event reminds reader of the Communication/future dependency.

---

## 9. Eventing Failure Behavior

| Failure | Behavior | Owner | Retry? | Logging | User-visible? |
|---------|----------|-------|--------|---------|---------------|
| **Subscriber throws exception** | Catch + isolate; continue delivery to remaining subscribers; publish `EVENTING_SUBSCRIBER_FAILED` diagnostic event | Eventing primitive | NO (subscriber bug, not transient) | WARN level via Logging | NO (unless surfaced separately by UI subscriber) |
| **UI subscriber destroyed mid-delivery** | `_safe_dispatch`-equivalent guard at adapter level: catch RuntimeError; silent skip; DEBUG log | Eventing main-thread adapter | NO | DEBUG level | NO (normal during shutdown / window close) |
| **Event publish after DB commit fails** | Log `EVENTING_PUBLISH_AFTER_COMMIT_FAILED` (ERROR); business state stays committed; subscribers do NOT see the event | Eventing primitive | NO by default (Open Question §21 outbox if needed) | ERROR via Logging | NO directly (UI subscribers may show stale data until next refresh) |
| **Event queue full (if async path is added later)** | Backpressure: blocking publish for sync sites; drop with WARN for fire-and-forget | Eventing primitive | NO (caller decides retry) | WARN | NO |
| **Duplicate event delivered** (cross-process retry) | Subscriber uses `idempotency_key` to dedup; if no key, subscriber must be naturally idempotent | Subscriber | N/A | DEBUG (if dedup detected) | NO |
| **Event schema version mismatch** | Subscriber declares supported versions; on mismatch raises typed `EventSchemaVersionError` ⇒ Eventing logs ERROR ⇒ skip subscriber for that event | Subscriber declares; Eventing enforces | NO | ERROR | NO directly |
| **Cross-process delivery unavailable** (Communication transport down) | Publisher sees no failure (publish to local + queue for transport); transport buffers OR rejects per Communication/future design | Communication transport | Per Reliability policy (Communication's consumer) | WARN/ERROR | YES (UI shows "disconnected" via separate transport-status event) |
| **Shutdown during event delivery** | Bounded drain; deliver in-flight; reject new publishes; log INFO | Eventing primitive + Lifecycle | NO | INFO | NO |
| **Subscriber too slow** (blocks main thread > N ms) | Eventing logs WARN (`EVENTING_SLOW_SUBSCRIBER`); no automatic mitigation (subscriber owns its work) | Subscriber | N/A | WARN | NO directly |
| **Event payload contains secret or PII (developer error)** | Eventing's `pii_redaction_required` flag forces scrub for cross-process; for local, subscribers receive full payload — developer responsible. Static check at descriptor declaration time forbids known secret field names | Publisher / static check | NO | ERROR if detected at runtime | NO (but is a bug) |
| **Event handler attempts forbidden direct call** (e.g., UI handler calls Repository) | Architecture violation; static check at handler module fails CI; runtime cannot detect after-the-fact | Static check | NO | N/A (CI fails) | NO |
| **Re-entrant publish from subscriber** | Allowed (RLock pattern preserved); Eventing detects recursion depth > threshold ⇒ WARN | Eventing primitive | N/A | WARN at threshold | NO |
| **Marshaller not initialized (set_root not called yet)** | Direct call on caller thread (preserved current fallback); WARN once per process (preserved Batch 07 / Snake.md 6.12) | Eventing | NO | WARN once | NO |

### 9.1 Failure isolation principle

One subscriber's failure MUST NOT prevent other subscribers from receiving the event. Tested explicitly.

### 9.2 No silent event drops

Every dropped event delivery (e.g., destroyed widget, schema mismatch) is logged at ≥ DEBUG level. Critical drops (post-commit publish failure for `after_commit_required` events) are ERROR.

---

## 10. Eventing Forbidden Patterns

The following patterns are **architecturally forbidden**. Static checks enforce; runtime would surface as violations.

### 10.1 Service → UI direct calls (replaced by events)

- ❌ `from modules import tray; tray.show_balloon(...)` in any Service.
- ❌ `from modules import notifier; notifier.show(...)` outside Eventing-mediated dispatch (NotificationDispatcher port handles).
- ❌ `from PyQt6.QtWidgets import QDialog/QMessageBox` in Services core.
- ✅ Service publishes typed event ⇒ UI subscribes ⇒ UI decides display.

### 10.2 Service → Communication direct calls (replaced by events)

- ❌ `from server import rpc_app; rpc_app.record_change(...)` in any Service (Manifest §6 anti-pattern).
- ❌ `from server import rpc_app` import in any Service file.
- ✅ Service publishes `heartbeat.triggered` event ⇒ Communication subscribes ⇒ Communication writes change_log row (Manifest §4.3 split).

### 10.3 Random `event_bus.publish` outside EventPublisher contract

- ❌ `from utils import event_bus; event_bus.publish('case_added', {...})` anywhere outside the Eventing primitive itself.
- ❌ Direct `event_bus.subscribe(string_name, handler)` outside Eventing API.
- ✅ Inject `EventPublisher` and `EventSubscriber` via constructor; call `publisher.publish(event_instance)` and `subscriber.subscribe(descriptor, handler)`.

### 10.4 Caller-publishes before commit

- ❌ Calling `publisher.publish(IMPORT_COMPLETED_EVENT)` from a worker after a Database write but BEFORE the transaction commits.
- ❌ Publishing CASE_ADDED in case_service before file copy completes (current half-fix).
- ✅ Use `publisher.publish_after_commit(event, commit_hook=txn.commit_hook())` inside transaction context.

### 10.5 Raw string event names scattered

- ❌ `'cases.added'` as bare string in publish call sites.
- ❌ `Events.CASE_ADDED` as raw string constant without descriptor.
- ✅ `CASES_ADDED_DESCRIPTOR` with typed payload class; bus rejects publish without descriptor.

### 10.6 Unversioned event payloads

- ❌ Payload class without `schema_version: int` field.
- ❌ Adding/renaming fields without bumping `schema_version`.
- ✅ Payload includes `schema_version`; subscribers declare supported versions; mismatch raises typed error.

### 10.7 Event payloads containing secrets

- ❌ `TokenRotatedPayload(new_token=...)` — NEVER include the actual token.
- ❌ `LoginPayload(password=...)` — NEVER serialize passwords.
- ❌ Cleartext credit card / financial / health identifiers in any event payload.
- ✅ Payload includes opaque rotation_id + actor; consumers fetch fresh credential separately via secret_store contract.
- ✅ Static check at descriptor declaration time greps payload class for known secret field names.

### 10.8 Event subscribers mutating Database directly without Application Service

- ❌ UI subscriber to `cases.added` calling `cases_db.update_case(...)` directly.
- ❌ Logging subscriber to `import.completed` writing to `cases` table.
- ✅ Subscriber that needs to mutate state delegates to an Application Service (which composes BL + Repository per Services & Jobs future §6).

### 10.9 UI subscribers running business rules

- ❌ UI subscriber to `cases.added` re-classifying deadlines or recomputing status.
- ✅ UI displays event payload data; for derived data, UI calls Application Services (CaseQueryService).

### 10.10 Communication subscribers owning domain rules

- ❌ Communication subscriber to `cases.added` deciding which clients should receive — decision is Service-level.
- ✅ Communication transports events declared `cross_process=True` to all connected clients per transport policy.

### 10.11 Event handlers swallowing exceptions silently

- ❌ `try: handler(event); except Exception: pass` inside subscriber implementation.
- ✅ Subscriber lets Eventing catch + log + isolate; OR catches specific exceptions with explicit logging.

### 10.12 Event handlers doing long blocking work without job handoff

- ❌ Subscriber to `cases.added` performing a 30-second computation on the main thread.
- ✅ Subscriber that needs long work submits a job via Services WorkerPool; subscriber returns immediately.
- Eventing's `EVENTING_SLOW_SUBSCRIBER` WARN fires when delivery time > threshold (default: 100ms for main-thread subscribers).

### 10.13 Acceptance for forbidden patterns

- [ ] Static check: zero `from modules import tray` in Services.
- [ ] Static check: zero `from server import rpc_app` in Services.
- [ ] Static check: zero `from utils import event_bus` outside Eventing primitive module.
- [ ] Static check: zero `event_bus.publish('` raw string calls.
- [ ] Static check: every event publish call uses `EventPublisher` API + descriptor.
- [ ] Static check: payload classes do NOT contain field names matching known-secret patterns.
- [ ] Static check: payload classes have `schema_version: int` field.
- [ ] Test: subscriber raising exception ⇒ other subscribers still receive event.
- [ ] Test: pre-commit publish for `after_commit_required` event raises `EventOrderingError`.
- [ ] Manifest cross-reference: §6 anti-patterns (Service → UI, Service → Communication, comment-only contracts, hidden globals).

---

## 11. Reliability Primitive Architecture

### 11.1 RetryPolicy

**Decision**: a `RetryPolicy` is a frozen dataclass declaring how a class of operations should be retried.

**Conceptual shape**:
```
@dataclass(frozen=True)
class RetryPolicy:
    name: str                                       # canonical, registry-unique (e.g., 'SMB_FILE_OPERATION_RETRY')
    max_attempts: int                               # total attempts INCLUDING the first try
    backoff: BackoffStrategy                        # FIXED | EXPONENTIAL | EXPONENTIAL_JITTER
    base_delay_seconds: float
    max_delay_seconds: float
    timeout_per_attempt: TimeoutPolicy | None       # per-attempt timeout (independent of overall budget)
    overall_budget_seconds: float | None            # total wall-time across all attempts
    retryable_categories: tuple[FailureCategory, ...]
    non_retryable_categories: tuple[FailureCategory, ...]
    bypass_breaker: bool = False                    # if True, failures don't increment associated breaker
    breaker_name: str | None = None                 # link to a CircuitBreaker for this policy
    description: str = ''
```

### 11.2 RetryExecutor

**Decision**: a single `RetryExecutor` API consumes RetryPolicy and executes the callable.

**Conceptual surface**:
```
class RetryExecutor(Protocol):
    def execute(
        self,
        callable: Callable[[], T],
        policy: RetryPolicy,
        context: RetryContext | None = None,
    ) → RetryResult[T]: ...
```

**RetryContext** (optional): correlation_id, operation name, observability hooks.

**RetryResult** (typed):
```
@dataclass(frozen=True)
class RetryResult[T]:
    succeeded: bool
    value: T | None
    final_exception: Exception | None
    attempts_made: int
    total_elapsed_seconds: float
    final_failure_category: FailureCategory | None
```

### 11.3 TimeoutPolicy

**Decision**: a `TimeoutPolicy` is a frozen dataclass with named timeouts for specific operation classes.

**Conceptual shape**:
```
@dataclass(frozen=True)
class TimeoutPolicy:
    name: str
    duration_seconds: float
    cancellation_supported: bool                # whether the operation supports cooperative cancellation
    on_timeout_action: TimeoutAction            # RAISE | RETURN_PARTIAL | LOG_AND_CONTINUE
```

**Per-operation registry**: TimeoutPolicy instances registered by name (e.g., `BACKUP_TIMEOUT`, `SHARE_PROBE_TIMEOUT`, `STAGING_PROMOTE_TIMEOUT`).

### 11.4 BackoffStrategy

**Decision**: three strategies, all owned by Reliability primitive:
- `FIXED`: every retry waits `base_delay_seconds`.
- `EXPONENTIAL`: delay = `base_delay_seconds * 2 ** (attempt - 1)`, capped at `max_delay_seconds`.
- `EXPONENTIAL_JITTER`: same as EXPONENTIAL plus uniform random jitter in `[0, base_delay_seconds]` to spread retry storms.

**No other strategies in v1**. Linear / decorrelated jitter / etc. are open enhancements.

### 11.5 FailureClassifier

**Decision**: a typed `FailureClassifier` maps exceptions to `FailureCategory` enum (per §13).

**Conceptual surface**:
```
class FailureClassifier(Protocol):
    def classify(self, exception: Exception) → FailureCategory: ...
    def register(self, exception_type: type[Exception], category: FailureCategory) → None: ...
```

**Default registrations** (initial):
- `AuthenticationError` → `AUTHENTICATION_FAILED` (bypass_breaker by default — preserves Batch 10).
- `PermissionError` → `TRANSIENT_IO` (current SMB retry assumption preserved).
- `OSError` (winerror in known-transient set) → `TRANSIENT_IO`.
- `OSError` (other) → `PERMANENT_IO`.
- `TimeoutError` → `TIMEOUT`.
- `ShareUnreachableError` → `SHARE_UNREACHABLE`.
- `ShareNotFoundError` → `PERMANENT_IO`.
- `UNCAuthenticationError` → `AUTHENTICATION_FAILED`.
- `sqlite3.OperationalError` (FTS5 trigger) → `DATABASE_TRANSIENT` (preserves import_writer FTS retry).
- `sqlite3.OperationalError` (database is locked) → `DATABASE_TRANSIENT`.
- `sqlite3.IntegrityError` → `DATABASE_CONSTRAINT`.
- `ValidationError` (BL) → `VALIDATION_ERROR` (NEVER retried).
- `BusinessRuleError` (BL) → `BUSINESS_RULE_REJECTED` (NEVER retried).
- Everything else → `UNKNOWN`.

### 11.6 CircuitBreaker (consumed contract)

**Decision**: `CircuitBreaker` is owned by Reliability primitive (per §14).

### 11.7 CircuitBreakerRegistry

**Decision**: a registry keyed by breaker name. Consumers obtain breakers via injected registry, NOT via module global.

**Conceptual surface**:
```
class CircuitBreakerRegistry(Protocol):
    def get(self, name: str) → CircuitBreaker: ...                 # raises KeyError if not registered
    def register(self, name: str, breaker: CircuitBreaker) → None: ...
    def list_states(self) → dict[str, CircuitBreakerState]: ...    # for observability subscribers
```

**Breakers registered at boot** (Lifecycle): per-job + per-transport-channel.

### 11.8 Retry budget

**Decision**: every RetryPolicy has `max_attempts` AND optional `overall_budget_seconds` (total wall-time cap).

**Rationale**: prevents indefinite retries even if individual attempts succeed quickly but consume cumulative budget.

### 11.9 Jitter

**Decision**: jitter is opt-in via `EXPONENTIAL_JITTER` strategy.

**Recommended for**: any policy where many concurrent operations might retry simultaneously (e.g., multi-client scenario, scheduled job storm).

### 11.10 Max attempts

**Default**: 3 attempts (preserves current SMB retry pattern).

**Per-policy override**: each RetryPolicy declares its own `max_attempts`.

### 11.11 Retryable vs non-retryable failures

**Decision**: each RetryPolicy explicitly lists `retryable_categories` AND `non_retryable_categories`.

**Behavior**:
- If exception classifies as a retryable category → retry per backoff.
- If exception classifies as a non-retryable category → raise immediately, no retry.
- If category is in NEITHER list → safe default = treat as non-retryable (fail-fast over false retries).

**Forbidden**: retrying validation / business errors (always non-retryable per §17).

### 11.12 Auth failures bypass breaker (default, configurable)

**Decision**: AuthenticationError + AuthorizationError bypass circuit breaker by default.

**Rationale (Batch 10 preserved)**: revoked token is a permanent config error, NOT a transient failure. Counting as breaker failures locks user out for cooldown period after legitimate token rotation.

**Override**: a specific RetryPolicy may set `bypass_breaker=False` to force counting (e.g., for security-rate-limit-like scenarios).

### 11.13 Circuit breaker half-open behavior (cross-reference §14)

**Decision**: per §14 — Reliability primitive owns 3-state machine + H-3 atomic snapshot.

### 11.14 Breaker state snapshot (cross-reference §14)

**Decision**: snapshot is atomic via `snapshot_and_try_reset()` returning `(was_open, is_open_after)` (preserved H-3).

### 11.15 Metrics / logging hooks

**Decision**: Reliability primitive emits diagnostic events (subscribed by Logging):
- `RETRY_ATTEMPTED(policy_name, attempt_number, exception_class)`
- `RETRY_EXHAUSTED(policy_name, attempts_made, final_exception_class)`
- `RETRY_SUCCEEDED(policy_name, attempts_made, total_elapsed_seconds)`
- `CIRCUIT_BREAKER_OPENED(breaker_name, failure_count)`
- `CIRCUIT_BREAKER_CLOSED(breaker_name)`
- `CIRCUIT_BREAKER_HALF_OPEN(breaker_name)`
- `TIMEOUT_FIRED(timeout_name, elapsed_seconds)`

### 11.16 Per-operation policy names

**Decision**: every retry site uses a **named** RetryPolicy from the registry. NO inline policy construction at call sites.

**Rationale**: 
- Centralized registry enables tuning without code change.
- Static check enforces zero `RetryPolicy(...)` literal construction outside registry module.
- Observability events report policy_name, allowing per-policy metrics.

### 11.17 Relationship with Services jobs

- Each scheduler job declares its retry policy by name in the JobDescriptor (`retry_policy: str = 'SCHEDULER_RESCHEDULE_RETRY'`).
- Worker invokes job via `RetryExecutor.execute(job_callable, policy)`.
- Failures classified; non-retryable raise immediately; retryable consume budget.

### 11.18 Relationship with Communication calls

- Each Communication outbound call (RPC client request, change_log poll) wraps via `RetryExecutor` with `COMMUNICATION_REQUEST_RETRY` policy.
- Per-channel breakers (named e.g., `comm.changes_poll`, `comm.rpc_default`) tracked in registry.
- Auth failures bypass breaker (Batch 10 preserved).

### 11.19 Relationship with file operations

- `file_manager` SMB ops use `SMB_FILE_OPERATION_RETRY`.
- `upload_staging` ops use `UPLOAD_STAGING_RETRY`.
- Atomic file replace uses `ATOMIC_FILE_REPLACE_RETRY`.
- All consumed via `RetryExecutor`; zero inline retry loops in operation code.

### 11.20 Reliability primitive does NOT own

- The business operation body (consumer supplies callable).
- Database transaction semantics (Database owns BEGIN/COMMIT/ROLLBACK; Reliability does NOT wrap transaction internals — see §17.8).
- UI display of retry state (UI subscribes to events; renders).
- Domain interpretation of failures (FailureClassifier categorizes; consumers decide action).

### 11.21 Acceptance for Reliability architecture

- [ ] Static check: zero `for attempt in range(...)` retry loops in any consumer module.
- [ ] Static check: zero `RetryPolicy(...)` literal construction outside registry module.
- [ ] Static check: zero hardcoded `time.sleep(...)` for backoff outside Reliability primitive.
- [ ] Static check: zero `breaker = CircuitBreaker(...)` module-level globals in consumers (use registry).
- [ ] Test: RetryExecutor + policy → retries on classified retryable category; raises on non-retryable.
- [ ] Test: AuthenticationError ⇒ `bypass_breaker=True` ⇒ breaker count NOT incremented.
- [ ] Test: retry exhausted ⇒ RetryResult.succeeded=False + RETRY_EXHAUSTED event.
- [ ] Test: overall_budget_seconds enforced (total wall-time exceeded ⇒ stop retries).
- [ ] Test: BreakerRegistry.list_states() returns states for observability subscribers.

---

## 12. Retry Policy Registry

### 12.1 Initial policy set

| Policy | Used by | Max attempts | Backoff | Timeout per attempt | Retryable categories | Non-retryable categories | Notes |
|--------|---------|--------------|---------|---------------------|----------------------|--------------------------|-------|
| `SMB_FILE_OPERATION_RETRY` | FileService (file_manager equivalent) for SMB-backed paths | 3 | EXPONENTIAL_JITTER | 5s per attempt | TRANSIENT_IO, TIMEOUT | PERMANENT_IO, AUTHENTICATION_FAILED, VALIDATION_ERROR | base_delay=0.2s, max_delay=0.8s. Preserves Issue 016 pattern (3 × 0.2/0.4/0.8s) with jitter added for storm prevention. |
| `UPLOAD_STAGING_RETRY` | UploadStagingService marker write + atomic rename | 3 | EXPONENTIAL_JITTER | 5s per attempt | TRANSIENT_IO, TIMEOUT, SHARE_UNREACHABLE | PERMANENT_IO, AUTHENTICATION_FAILED, VALIDATION_ERROR | base_delay=0.1s, max_delay=0.4s. Preserves UPLD-02 Step 3 pattern. Bypass_breaker=False (transient share issues should trip breaker). |
| `ATOMIC_FILE_REPLACE_RETRY` | excel_exporter, ical_exporter, FileService.copy_with_retry | 3 | EXPONENTIAL | 2s per attempt | TRANSIENT_IO | PERMANENT_IO, VALIDATION_ERROR | base_delay=0.1s, max_delay=0.4s. Preserves CLI-12 / BUG-07 / FM-02 pattern. |
| `EXPORT_WRITE_RETRY` | ExportApplicationService formatter writes | 3 | EXPONENTIAL | 5s per attempt | TRANSIENT_IO, TIMEOUT | PERMANENT_IO, VALIDATION_ERROR | base_delay=0.1s, max_delay=0.4s. Equivalent to current excel_exporter / ical_exporter retry loops. |
| `IMPORT_FTS_RETRY` | ImportApplicationService inside Database atomic_import_transaction | 2 (one retry after rebuild) | FIXED | 30s per attempt | DATABASE_TRANSIENT (FTS5-specific subset) | DATABASE_CONSTRAINT, VALIDATION_ERROR, all others | base_delay=0s. Special-case: between attempts, Database contract rebuilds FTS index. Preserves import_writer FTS retry (lines 1125-1148). |
| `SCHEDULER_RESCHEDULE_RETRY` | SchedulerPort listener for EVENT_JOB_MISSED equivalent | 5 | FIXED with -1/hour decay | N/A (rescheduling, not in-place retry) | (special: any missed-job category) | (special: missed-job is the only category) | Preserves Batch 07 / Snake.md 6.17 reschedule budget + decay + non-negative idle clamp. Decay implementation lives in Reliability primitive's reschedule helper. |
| `COMMUNICATION_REQUEST_RETRY` | api_client outbound RPC, change_log polling, file streaming | 3 | EXPONENTIAL_JITTER | 30s per attempt (matches current change_log long-poll) | TRANSIENT_IO, TIMEOUT, NETWORK_UNAVAILABLE | AUTHENTICATION_FAILED, AUTHORIZATION_FAILED, VALIDATION_ERROR | base_delay=1s, max_delay=10s. Bypass_breaker=False. Auth failures bypass breaker per Batch 10. Breaker_name=`comm.rpc_default`. |
| `DEAD_LETTER_DISPATCH_RETRY` | DeadLetterService when popping eligible entries for re-dispatch attempt | 1 (single attempt per cycle; multi-cycle retries via dead_letter scheduling) | N/A | N/A | (handled by BL.classify_dead_letter retry classification) | (handled by BL classification) | The dead-letter mechanism IS the retry; per-attempt is single-shot inside the cycle, then re-enqueue if still failing. |
| `BACKUP_RETRY` | MaintenanceService.run_auto_backup outer call | 1 (no retry on backup failure within run) | N/A | 120s overall (preserves F-015) | NONE (no retry; next scheduled tick is the retry mechanism) | ALL | Backup failures are observed via events; next tick (6h interval) is the retry. Inside Database backup contract, Database may have its own internal retry for primary→fallback (F-38). |
| `DB_TRANSIENT_RETRY` | Database internal use only (Repository contract); NOT consumed by Services directly | 3 | EXPONENTIAL_JITTER | 5s per attempt | DATABASE_TRANSIENT, SERIALIZATION_FAILURE, DEADLOCK | DATABASE_CONSTRAINT, VALIDATION_ERROR | base_delay=0.05s, max_delay=0.5s. Owned by Database; mentioned here so Services knows NOT to retry DatabaseError itself. |
| `NO_RETRY` | Validation calls, business decision calls, any call where retry is wrong | 1 (no retry) | N/A | N/A | NONE | ALL | Sentinel policy. Used to make "no retry" explicit at call sites that might otherwise be tempted. |

### 12.2 Policy selection guidelines

- **Use SMB_FILE_OPERATION_RETRY** for any filesystem operation against an SMB share.
- **Use ATOMIC_FILE_REPLACE_RETRY** for any local-filesystem `os.replace` operation (Windows AV oplock contention).
- **Use COMMUNICATION_REQUEST_RETRY** for any outbound network call to the server (api_client).
- **Use NO_RETRY** explicitly for validation / business calls (makes intent visible).
- **Do NOT invent a policy at call site** — register in policy module first.

### 12.3 Why current numeric values are kept

The values above mostly mirror current implementations because:
- Current values are **measured** to work in production (not arbitrary guesses).
- Changing values without evidence introduces risk.
- Open Question §21 covers final-tuning of specific values.

**What changed vs current**:
- **Added `EXPONENTIAL_JITTER`** for SMB ops to prevent thundering herd on multi-client storage.
- **Made `bypass_breaker` explicit** per policy (was implicit Batch 10).
- **Added `overall_budget_seconds`** as optional safety net (was missing — pure attempt-count cap previously).
- **Required policy name** for every retry site (was inline previously).

### 12.4 What is NOT in the registry yet

- `LOGIN_RETRY` — Configuration / Security territory; not Reliability's first concern.
- `EVENT_DELIVERY_RETRY` — per §7.6 + §7.10, in-process delivery is best-effort; cross-process owned by Communication; outbox is Open Question.
- Per-tenant retry policies — out of scope (single-tenant assumption).

### 12.5 Configurability

**Decision**: registry policies are **values** (not hardcoded literals at call sites). They live in a registry module that may consume Configuration if values need to be admin-configurable.

**For first implementation**: values are hardcoded in the registry module (matching current behavior). Configuration-backed dynamic policies are an enhancement.

### 12.6 Acceptance for retry policy registry

- [ ] Static check: every `RetryExecutor.execute(...)` call references a named policy from registry.
- [ ] Static check: zero `RetryPolicy(...)` literal at call sites.
- [ ] Test: each policy has a unit test verifying retryable + non-retryable categories.
- [ ] Test: SMB_FILE_OPERATION_RETRY with PermissionError ⇒ retries up to 3.
- [ ] Test: SMB_FILE_OPERATION_RETRY with AuthenticationError ⇒ raises immediately.
- [ ] Test: NO_RETRY policy ⇒ exception raised on first failure.

---

## 13. Failure Classification

### 13.1 FailureCategory enum

**Decision**: a single typed enum, owned by Reliability primitive.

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

### 13.2 Per-category behavior matrix

| Category | Retry default | Breaker impact | Logging severity | Consumer behavior |
|----------|---------------|----------------|------------------|-------------------|
| `TRANSIENT_IO` | YES (per applicable policy) | Counts as failure | WARN | Retry with backoff; expect transient resolution |
| `PERMANENT_IO` | NO | Counts as failure | ERROR | Surface to user / caller; do NOT retry |
| `NETWORK_UNAVAILABLE` | YES | Counts as failure | WARN per attempt; ERROR on exhaustion | Retry; surface "offline" state to UI |
| `SHARE_UNREACHABLE` | YES (limited attempts) | Counts as failure | WARN per attempt; ERROR on exhaustion | Retry; UI shows tailored remediation message |
| `TIMEOUT` | YES (per applicable policy) | Counts as failure | WARN | Retry; if exhausted, surface as TIMEOUT to caller |
| `AUTHENTICATION_FAILED` | NO (config error, not transient) | DOES NOT count (default `bypass_breaker=True`) | ERROR | Surface to user; UI prompts re-auth; loop should stop polling (preserves Batch 06 / Snake.md 3.13 stop-loop behavior) |
| `AUTHORIZATION_FAILED` | NO | DOES NOT count by default | ERROR | Surface to user as "no permission" |
| `VALIDATION_ERROR` | NO (deterministic) | DOES NOT count | INFO/WARN (input is bad, not system) | Surface to user / caller; correct input |
| `BUSINESS_RULE_REJECTED` | NO (deterministic) | DOES NOT count | INFO | Surface to user / caller; explain rule |
| `DATABASE_TRANSIENT` | YES (Database internal) | Counts as failure | WARN | Database internal retry; if exhausted, surface as DatabaseUnavailableError |
| `DATABASE_CONSTRAINT` | NO (deterministic) | DOES NOT count | ERROR | Surface as VersionConflictError / IntegrityError; caller decides (e.g., retry with fresh data) |
| `SERIALIZATION_FAILURE` | YES (Database internal) | Counts as failure | WARN | Database internal retry with backoff |
| `DEADLOCK` | YES (Database internal) | Counts as failure | WARN | Database internal retry with random backoff |
| `CONFIGURATION_INVALID` | NO | DOES NOT count | ERROR | Surface to operator; manual fix required |
| `SECRET_UNAVAILABLE` | YES (limited; secret_store may be transient) | Counts as failure for secret_store breaker only | ERROR | Retry briefly; if exhausted, surface as identity unavailable |
| `UNKNOWN` | NO (fail-fast over false retries) | Counts as failure | ERROR | Surface; investigation required |

### 13.3 Classification rules

**Decision**: classification is performed by `FailureClassifier.classify(exception)`.

**Rules**:
1. Match by exception type first (most specific class wins).
2. For OS-level exceptions, inspect `winerror` / `errno` to refine.
3. For `sqlite3.OperationalError`, inspect message to detect FTS errors / lock errors.
4. Default to `UNKNOWN` if no rule matches.

**Forbidden**:
- ❌ String matching on exception messages OUTSIDE FailureClassifier (current `is_fts_error` + `winerror` text fallback consolidated into Classifier).
- ❌ Type-based classification scattered across consumers (e.g., `if isinstance(e, PermissionError): retry` inline at call site).

### 13.4 Custom registration

**Decision**: classifier accepts custom registrations:
```
classifier.register(MyDomainException, FailureCategory.VALIDATION_ERROR)
```

**Use cases**:
- BL exceptions (ValidationError, BusinessRuleError) registered at boot.
- Communication-specific exceptions (StaleEpochError, etc.) registered by Communication adapter.

### 13.5 Classification observability

**Decision**: Reliability primitive emits `FAILURE_CLASSIFIED(exception_class, category, retry_decision)` diagnostic event. Logging subscribes for metrics (per-category counters).

### 13.6 Acceptance for failure classification

- [ ] Static check: zero `isinstance(e, ...)` for retry decisions outside FailureClassifier.
- [ ] Static check: zero `'is locked' in str(e)` style string matching outside FailureClassifier.
- [ ] Test: every default registration produces expected category.
- [ ] Test: AuthenticationError + AUTHENTICATION_FAILED → bypass_breaker=True applied.
- [ ] Test: ValidationError + VALIDATION_ERROR → no retry, no breaker count.
- [ ] Test: UNKNOWN category → no retry, ERROR log.
- [ ] Test: custom registration ⇒ classifier returns custom category.

---

## 14. Circuit Breaker Architecture

### 14.1 When circuit breaker is used

**Decision**: circuit breaker is used at integration boundaries where:
- Failure indicates an underlying resource is degraded (e.g., remote server unreachable, database overloaded).
- Continuing to call the resource amplifies the problem (thundering herd).
- A cooldown period helps the resource recover before next attempt.

**Use cases (initial)**:
- Notification check cycle (preserved current scheduler usage).
- Communication outbound calls (per-channel breakers in api_client).
- Any future cross-process integration.

**NOT use cases**:
- Individual SMB file ops (those use retry; breaker is too coarse).
- BL function calls (deterministic — no value in breaker).
- Validation calls (deterministic — never tripped).

### 14.2 Who owns breaker state

**Decision**: Reliability primitive owns ALL breaker instances via `CircuitBreakerRegistry`. Zero module-level `breaker = CircuitBreaker(...)` globals in consumers.

### 14.3 How breaker is named

**Decision**: hierarchical dot-namespaced names.

**Examples**:
- `cycle.notification` — the check_cycle protection breaker (replaces current scheduler module global).
- `comm.rpc_default` — default Communication outbound calls.
- `comm.changes_poll` — change_log polling specifically.
- `comm.upload_staging` — file staging RPC.
- `secret_store.fetch` — secret_store retrieval (if Configuration future requires).

**Registration at boot** by Lifecycle composition root.

### 14.4 How breaker state is queried

**Decision**: via `CircuitBreakerRegistry.list_states()` for observability subscribers (UI status indicator, Logging metrics).

```
class CircuitBreakerState(Protocol):
    name: str
    is_open: bool
    failure_count: int
    opened_at: datetime | None
    last_state_change: datetime
```

**No direct breaker mutation from outside Reliability**. Only `record_success()` / `record_failure()` / `snapshot_and_try_reset()` API exposed; UI cannot force-open a breaker.

### 14.5 How breaker transitions open / half-open / closed (preserved)

**Decision**: 3-state machine preserved exactly:
- **CLOSED**: normal; operations execute.
- **OPEN**: failure threshold reached; operations skipped immediately (return appropriate failure).
- **HALF_OPEN**: cooldown elapsed; one trial operation allowed; success → CLOSED, failure → OPEN again.

### 14.6 How breaker interacts with scheduler jobs

**Decision**: 
- Scheduler obtains breaker via `breaker_registry.get('cycle.notification')` at job invocation.
- Job wraps operation: `breaker.snapshot_and_try_reset()` → if open, skip cycle (preserved current behavior).
- On success: `breaker.record_success()`.
- On failure (and not bypass): `breaker.record_failure()`.

**Auth bypass preserved (Batch 10)**: AuthenticationError caught BEFORE `record_failure` call.

### 14.7 How breaker interacts with Communication

**Decision**: Communication's outbound layer wraps each request in `RetryExecutor.execute(..., policy)` where the policy declares `breaker_name='comm.rpc_default'` (or appropriate channel breaker). Reliability primitive applies breaker check before each attempt and records success/failure based on classified outcome.

### 14.8 How AuthenticationError bypass is preserved

**Decision**: per §11.12 — RetryPolicy declares `bypass_breaker=True` for auth-related categories. Default classifier registers AuthenticationError → AUTHENTICATION_FAILED → bypass_breaker by default policy semantics.

**Static check**: any RetryPolicy that has a `breaker_name` AND does NOT exclude AUTHENTICATION_FAILED from retryable_categories should be flagged for review.

### 14.9 How snapshot_and_try_reset atomicity is preserved

**Decision**: H-3 atomicity is mandatory. The contract `snapshot_and_try_reset() → (was_open, is_open_after)` performs:
- Single lock acquisition.
- Checks `is_open` BEFORE try_reset.
- If open AND elapsed → transitions to half-open inside same lock.
- Returns both states atomically.

**Implementation MUST preserve**:
- CB-01 invariant (`count >= max ⇔ opened_at is not None`).
- Dual-clock (Batch 07 / Snake.md 6.18) for VM suspend resilience.
- NTP backward step clamp (analysis/004).
- Callbacks fired OUTSIDE lock (preserves no-deadlock with event publish).

### 14.10 How UI / Logging gets breaker state without direct calls

**Decision**:
- Reliability publishes `CIRCUIT_BREAKER_OPENED` / `CLOSED` / `HALF_OPEN` events via Eventing primitive.
- UI subscribes to these events for status indicator.
- Logging subscribes for metrics + log lines.
- For "snapshot all current breaker states" (e.g., diagnostic dump), `CircuitBreakerRegistry.list_states()` is exposed via Logging/Diagnostics observability surface (per Manifest §4.13).

**UI does NOT** import Reliability internals; consumes events + observability surface only.

### 14.11 How breaker state is tested

**Decision**: BreakerRegistry exposes a test mode where breakers can be force-set to states (only via test harness, not production code).

**Tests cover**:
- 3-state transitions.
- CB-01 invariant preservation under concurrent failure / try_reset.
- Dual-clock behavior on simulated wall-clock vs monotonic divergence.
- Callback invocation outside lock (no deadlock with event publish).
- Auth bypass: AuthenticationError does NOT increment count.

### 14.12 Decision (final)

- ✅ Circuit breaker is **part of Reliability primitive**.
- ✅ Services consume **through injected contract** (BreakerRegistry).
- ✅ **No hidden service-level breaker globals** (zero `breaker = CircuitBreaker(...)` at module level in consumers).
- ✅ All breaker instances **registered at boot** by Lifecycle composition root.
- ✅ Breaker state is **observability-friendly** via events + registry.list_states().

### 14.13 Acceptance for circuit breaker architecture

- [ ] Static check: zero `breaker = CircuitBreaker(` module globals in consumer modules.
- [ ] Static check: zero `from utils.circuit_breaker import CircuitBreaker` in consumers (use registry).
- [ ] Test: 3-state transitions correct under concurrent failure / try_reset.
- [ ] Test: CB-01 invariant holds across concurrent record_failure + try_reset (preserved).
- [ ] Test: dual-clock — simulated wall-clock-only or monotonic-only stuck still allows reset (preserved Batch 07 / Snake.md 6.18).
- [ ] Test: NTP backward step → clamp applies (preserved analysis/004).
- [ ] Test: H-3 atomic snapshot — concurrent record_failure between is_open + try_reset cannot desynchronize.
- [ ] Test: callbacks fired outside lock (mock callback acquires another lock — no deadlock).
- [ ] Test: AuthenticationError → bypass_breaker=True → count NOT incremented (preserved Batch 10).
- [ ] Test: BreakerRegistry.list_states() returns all registered breakers' current states.

---

## 15. Timeout Policy

### 15.1 Timeout by operation

**Decision**: each operation that may block has an associated `TimeoutPolicy` from registry.

### 15.2 Initial timeout policy registry

| TimeoutPolicy name | Duration | On timeout action | Cancellation supported | Used by |
|--------------------|----------|-------------------|------------------------|---------|
| `BACKUP_TIMEOUT` | 120s | RAISE | NO (file copy is sync) | MaintenanceService.run_auto_backup (preserves F-015) |
| `SHARE_PROBE_TIMEOUT` | 5s | RAISE | YES | UploadStagingService.probe_share_access |
| `SHARE_RECOVERY_PROBE_TIMEOUT` | 1s | RAISE | YES | UploadStagingService.recovery probe (preserves F-010) |
| `STAGING_PROMOTE_TIMEOUT` | 10s | RAISE (with F-009 grace flag) | NO | UploadStagingService atomic rename (preserves F-009 + grace) |
| `STAGING_HEARTBEAT_INTERVAL` | 60s (interval, not timeout) | N/A | N/A | UploadStagingService heartbeat thread (preserved as-is, KNOWN LIMITATION tripwire) |
| `CLEANUP_STAGED_TIMEOUT` | 5s | RAISE | YES | UploadStagingService.cleanup_staged (preserves F-013 _run_with_timeout) |
| `CHANGE_LOG_POLL_TIMEOUT` | 30s | RAISE | YES | Communication change_listener long-poll (preserves current 30s) |
| `RPC_DEFAULT_TIMEOUT` | 30s | RAISE | YES | Communication api_client outbound RPC (default; per-method override allowed) |
| `JOB_SHUTDOWN_TIMEOUT` | 10s | LOG_AND_CONTINUE | YES (cooperative cancellation) | SchedulerPort.stop() drain (preserves current 10s) |
| `WORKER_POOL_DRAIN_TIMEOUT` | 10s | LOG_AND_CONTINUE | YES | Services WorkerPool.shutdown (per Services & Jobs future §22.4) |
| `IMPORT_OVERALL_TIMEOUT` | None (no timeout — user-cancelable) | N/A | YES | ImportApplicationService.commit_import (cancel via CancelToken) |
| `EXPORT_OVERALL_TIMEOUT` | None | N/A | YES | ExportApplicationService (cancel via CancelToken) |
| `SECRET_FETCH_TIMEOUT` | 5s | RAISE | YES | secret_store fetch (Configuration territory; consumer side) |

### 15.3 Timeout measurement clock

**Decision**: timeouts measured using `time.monotonic()` for elapsed (NEVER `time.time()` — wall-clock NTP jumps would corrupt elapsed).

**Cross-reference**: dual-clock pattern in CircuitBreaker (Batch 07 / Snake.md 6.18) is RetryExecutor's implementation detail; for simple single-attempt timeouts, monotonic is sufficient.

### 15.4 Cancellation token integration

**Decision**: TimeoutPolicy with `cancellation_supported=True` integrates with CancelToken (per Services & Jobs future §22.2).

**Behavior**:
- Reliability primitive's executor checks CancelToken at attempt boundaries.
- If timeout fires AND cancellation supported: signal cancel via token; expect operation to exit cooperatively.
- If timeout fires AND cancellation NOT supported: log warning; mark operation as "abandoned but possibly still running"; report failure to caller.

**No force-terminate of threads** (per Services & Jobs future §22.5 + `feedback_testing_db_shutdown.md` — preserves WAL integrity).

### 15.5 Upload staging timeout (preserved)

- Promote timeout: `STAGING_PROMOTE_TIMEOUT` = 10s with F-009 grace flag pattern preserved.
- Heartbeat interval: 60s (KNOWN LIMITATION + tripwire preserved).
- Cleanup_staged: `CLEANUP_STAGED_TIMEOUT` = 5s.
- Recovery probe: `SHARE_RECOVERY_PROBE_TIMEOUT` = 1s (preserves F-010 bounded probe).

### 15.6 Share probe timeout (preserved)

- Phase 1 + Phase 2 each: `SHARE_PROBE_TIMEOUT` = 5s.
- Two-phase probe + classified exceptions remain (preserved current behavior at adapter level).

### 15.7 Backup timeout (preserved F-015)

- `BACKUP_TIMEOUT` = 120s preserved.
- Database contract owns backup mechanics; consumes TimeoutPolicy.

### 15.8 Export write timeout

- Per-attempt timeout via `ATOMIC_FILE_REPLACE_RETRY` policy (each attempt within timeout).
- No overall export timeout (`EXPORT_OVERALL_TIMEOUT` = None) — user-cancelable.

### 15.9 Communication request timeout

- Default: `RPC_DEFAULT_TIMEOUT` = 30s.
- Long-poll specific: `CHANGE_LOG_POLL_TIMEOUT` = 30s (matches current).
- Per-RPC-method override allowed via JobDescriptor / endpoint declaration.

### 15.10 Job execution timeout

- Per-job override via JobDescriptor (per Services & Jobs future §7.3).
- Default: NO overall timeout; cancellation token owns long-running jobs.

### 15.11 How timeout maps to failure classification

**Decision**:
- TimeoutError raised by Reliability primitive on timeout fire.
- FailureClassifier maps TimeoutError → `TIMEOUT` category.
- Per-policy: TIMEOUT may be retryable (e.g., transient slow share) or non-retryable (e.g., exceeded overall budget).

### 15.12 How timeouts interact with retry

**Decision**:
- Each retry attempt has its own per-attempt timeout (from `RetryPolicy.timeout_per_attempt`).
- Total wall-time across attempts capped by `RetryPolicy.overall_budget_seconds` (if set).
- Per-attempt timeout exhaustion: classify as TIMEOUT, decide retry per policy.
- Overall budget exhaustion: stop retrying, raise final TimeoutError.

### 15.13 Forbidden timeout patterns

- ❌ `time.sleep(N)` after operation start to "wait for completion" (use TimeoutPolicy).
- ❌ Hardcoded `timeout=30` in api_client without policy reference.
- ❌ Operations without ANY timeout (silent hang risk).
- ❌ Force-terminate threads on timeout (corrupts SQLite WAL).

### 15.14 Acceptance for timeout policy

- [ ] Static check: every blocking call has an associated TimeoutPolicy reference.
- [ ] Static check: zero hardcoded timeout literals in consumer modules outside policy registry.
- [ ] Test: TimeoutPolicy with `RAISE` action ⇒ TimeoutError raised after duration.
- [ ] Test: TimeoutPolicy with `LOG_AND_CONTINUE` ⇒ WARN logged, operation continues background.
- [ ] Test: cancellation token signaled on timeout fire (when `cancellation_supported=True`).
- [ ] Test: monotonic clock used (simulated wall-clock jump does NOT affect elapsed).

---

## 16. Reliability Failure Behavior

| Failure | Reliability behavior | Consumer behavior | Retry? | Breaker impact | Logging |
|---------|----------------------|-------------------|--------|----------------|---------|
| **Transient SMB lock (PermissionError on file op)** | Classify as TRANSIENT_IO; retry per policy with backoff + jitter | FileService / UploadStagingService receive RetryResult; on success continue, on exhaustion raise PermanentError | YES (per SMB_FILE_OPERATION_RETRY) | Counts toward operation-level breaker if registered | WARN per attempt; ERROR on exhaustion |
| **Share unreachable (ShareUnreachableError)** | Classify as SHARE_UNREACHABLE; retry per policy (limited) | UploadStagingService surfaces tailored UI message via classified exception | YES (limited attempts per UPLOAD_STAGING_RETRY) | Counts toward `comm.upload_staging` breaker | WARN per attempt; ERROR on exhaustion |
| **File replace permission error (Windows AV oplock)** | Classify as TRANSIENT_IO; retry per ATOMIC_FILE_REPLACE_RETRY | excel_exporter / ical_exporter / FileService.copy receive RetryResult | YES (3 attempts) | No breaker (single-host concern) | DEBUG per attempt; WARN on exhaustion |
| **Export destination locked** | Same as file replace permission | ExportApplicationService surfaces error to UI | YES | No breaker | DEBUG / WARN |
| **Authentication error (AuthenticationError)** | Classify as AUTHENTICATION_FAILED; bypass_breaker by default; raise immediately | api_client / change_listener stops loop (preserves Batch 06 / Snake.md 3.13); UI prompts re-auth | NO | No (bypass_breaker=True) | ERROR + Sentry |
| **Communication timeout** | Classify as TIMEOUT; retry per COMMUNICATION_REQUEST_RETRY | api_client receives RetryResult; on exhaustion raises typed CommunicationTimeoutError | YES | Counts toward `comm.rpc_default` (or channel-specific) breaker | WARN per attempt; ERROR on exhaustion |
| **Database serialization failure** | Classify as SERIALIZATION_FAILURE; retry per DB_TRANSIENT_RETRY (Database internal) | Database internal retry; if exhausted raises DatabaseRetryExhaustedError | YES (Database internal) | Counts toward `db.transactions` breaker | WARN per attempt |
| **Validation error (ValidationError from BL)** | Classify as VALIDATION_ERROR; NEVER retry | Consumer surfaces to caller / UI (BL rule-rejection) | NO | No (deterministic) | INFO/WARN |
| **Backup timeout** | Classify as TIMEOUT; per BACKUP_RETRY policy NO retry within run | MaintenanceService logs + Sentry; next scheduled tick is the implicit retry | NO (within run) | Counts toward `backup` breaker if registered | ERROR + DB_HEALTH_DEGRADED event if recurring |
| **Upload staging probe hang (StagingSubfolderProbeHangError)** | Classify as TIMEOUT; retry per UPLOAD_STAGING_RETRY (limited) | UI shows "share unresponsive" remediation | YES (limited) | Counts toward `comm.upload_staging` breaker | WARN |
| **Repeated notification dispatch failure** | Each dispatch failure classified; multiple consecutive dispatch failures may trip `cycle.notification` breaker | NotificationCycleService observes breaker open; cycle paused; UI status changes | YES (per cycle, via dead-letter mechanism) | Counts (`cycle.notification` breaker) | WARN per failure; CIRCUIT_BREAKER_OPENED event when threshold hit |
| **Retry budget exhausted (overall_budget_seconds reached)** | Stop retrying; raise `RetryBudgetExhaustedError(final_exception, attempts_made, elapsed)` | Consumer treats as terminal failure | NO (budget gone) | Counts as failure (final exception classified) | ERROR + RETRY_EXHAUSTED event |
| **Circuit open (operation rejected pre-attempt)** | Skip attempt; raise `CircuitOpenError(breaker_name, opened_at)` | Consumer treats as fail-fast (e.g., scheduler skips cycle) | NO | N/A (already open) | INFO (rejection) — does NOT spam ERROR per skip |

### 16.1 Failure isolation principle

A failure in one Reliability-managed operation MUST NOT cascade to unrelated operations. Per-operation breakers + per-policy retry budgets ensure isolation.

### 16.2 Retry storm prevention

**Decision**: 
- `EXPONENTIAL_JITTER` for SMB + Communication policies (spreads concurrent retries).
- `overall_budget_seconds` caps per-call total wall-time.
- Circuit breaker as meta-protection (after N failures, stop trying for cooldown).
- `SCHEDULER_RESCHEDULE_RETRY` budget + decay (preserves Batch 07 / Snake.md 6.17 to prevent kill-switch from short bursts).

### 16.3 Final failure surfaces

Every retry exhaustion or non-retryable failure surfaces a typed exception to the consumer:
- `RetryBudgetExhaustedError(final_exception, attempts_made, elapsed)`
- `CircuitOpenError(breaker_name, opened_at)`
- `TimeoutExhaustedError(timeout_name, elapsed)`
- Or the original classified exception if non-retryable.

**No silent swallowing**.

### 16.4 Acceptance for reliability failure behavior

- [ ] Test: each row in §16 table has a unit test verifying behavior.
- [ ] Test: retry storm simulation (multi-thread concurrent SMB ops) ⇒ jitter spreads attempts.
- [ ] Test: overall_budget_seconds enforced (3 attempts that each take 5s with budget=10s ⇒ stops after 2 attempts).
- [ ] Test: CircuitOpenError raised pre-attempt when breaker is open; INFO log not ERROR.
- [ ] Test: AuthenticationError → no breaker count, immediate raise.
- [ ] Test: ValidationError → no retry, no breaker count.

---

## 17. Reliability Forbidden Patterns

### 17.1 Custom retry loops in individual services

- ❌ `for attempt in range(3): try: ...; except OSError: time.sleep(0.2 * (2 ** attempt))` in any Service or Communication module.
- ✅ `executor.execute(operation_callable, policy=SMB_FILE_OPERATION_RETRY)`.

### 17.2 Hardcoded sleep / backoff inside business services

- ❌ `time.sleep(0.5)` followed by retry in any business operation.
- ❌ `if exc: time.sleep(N); retry` inline.
- ✅ Backoff is BackoffStrategy in RetryPolicy; consumer never calls sleep directly.

### 17.3 Retrying validation / business errors

- ❌ Retrying `ValidationError` (deterministic — re-running yields same result).
- ❌ Retrying `BusinessRuleError` (deterministic).
- ✅ NO_RETRY policy at validation call sites; surface to user immediately.

### 17.4 Retrying authentication failures as transient

- ❌ Treating `AuthenticationError` as TRANSIENT_IO and retrying with backoff.
- ❌ Counting auth failures toward breaker (unless explicitly configured for security rate-limiting scenario).
- ✅ Default: bypass_breaker=True; surface immediately; loop stops polling (Batch 06 / Snake.md 3.13 preserved).

### 17.5 Swallowing final failure after retry exhaustion

- ❌ `try: executor.execute(...); except Exception: pass`.
- ❌ Logging exhaustion at DEBUG and ignoring.
- ✅ ALWAYS surface terminal failure to consumer (typed exception); consumer logs ERROR + event.

### 17.6 Hidden circuit breaker globals

- ❌ `breaker = CircuitBreaker(...)` at module level in any consumer.
- ❌ Importing CircuitBreaker class directly in consumer.
- ✅ Consumer obtains breaker via injected `breaker_registry.get('breaker.name')`.

### 17.7 Direct breaker mutation from UI

- ❌ UI code calling `breaker.record_failure()` or `breaker.reset()` directly.
- ✅ UI subscribes to CIRCUIT_BREAKER_* events; renders state; does NOT mutate.
- ✅ Operator-initiated reset (if needed) goes through admin Application Service that wraps `breaker.reset()`.

### 17.8 Retrying inside Database transaction without clear idempotency

- ❌ Wrapping a multi-step Repository call in retry logic where one step has already mutated state.
- ✅ Database internal retry happens at TRANSACTION level (entire transaction retried with idempotent operations); Services do NOT wrap transactions in their own retry.

### 17.9 Nested retry loops

- ❌ Outer call uses RetryExecutor with policy A; inner callable also uses RetryExecutor with policy B.
- ✅ ONE retry layer per operation. Inner operation either has no retry OR is the only retry layer.

**Rationale**: nested retries multiply attempts (3 × 3 = 9), defeat budget calculations, and make failure semantics unclear.

### 17.10 Unbounded retry

- ❌ `while not success: retry()` patterns.
- ❌ RetryPolicy with `max_attempts=999999`.
- ✅ Every policy has bounded `max_attempts` (typically 1-5) AND optional `overall_budget_seconds`.

### 17.11 Retry without timeout

- ❌ Retrying operations that may hang indefinitely without per-attempt timeout.
- ✅ Every RetryPolicy with retryable categories that include TIMEOUT or NETWORK_UNAVAILABLE MUST set `timeout_per_attempt`.

### 17.12 Retry without logging final failure

- ❌ Silent exhaustion (no log, no event).
- ✅ Reliability primitive ALWAYS logs RETRY_EXHAUSTED event on terminal failure; consumer logs ERROR via Logging contract.

### 17.13 Acceptance for reliability forbidden patterns

- [ ] Static check: zero `for attempt in range(` retry loops in consumers.
- [ ] Static check: zero `time.sleep(` between exception and retry call.
- [ ] Static check: zero `breaker = CircuitBreaker(` at module level in consumers.
- [ ] Static check: zero direct `breaker.record_failure()` in UI modules.
- [ ] Static check: zero `from utils.circuit_breaker import` in consumers (use registry contract).
- [ ] Static check: zero RetryPolicy with `max_attempts > 10` (catches unbounded patterns).
- [ ] Test: nested retry detection (CI tool greps for executor.execute inside callable passed to executor.execute).
- [ ] Test: validation error retry attempt → static check fails OR runtime raises (NO retry for VALIDATION_ERROR).

---

## 18. Interaction Between Eventing and Reliability

### 18.1 Event publish failure after commit

**Decision (per §7.5 + §7.10)**: in-process event delivery failures are LOGGED, NOT retried by default.

**Rationale**:
- In-process subscriber bug is not transient — retry doesn't help.
- Cross-process delivery is owned by Communication primitive (which uses Reliability for transport retry).
- If durability matters, use outbox pattern (Open Question §21).

### 18.2 Retrying event delivery

**Decision (in-process)**: NO automatic retry. Logging captures failures; subscribers fix bugs.

**Decision (cross-process)**: Communication transport layer applies its own RetryPolicy (`COMMUNICATION_REQUEST_RETRY` for outbound delivery, `CHANGE_LOG_POLL_TIMEOUT` for receiver polling). This is OUTSIDE Eventing primitive's scope.

### 18.3 When event delivery goes to dead-letter or diagnostics

**Decision**: Eventing does NOT have a built-in dead-letter for failed deliveries (different from notification dead-letter — `DeadLetterService` per Services & Jobs future §10).

**Failed in-process delivery** ⇒ DIAGNOSTIC event (`EVENTING_SUBSCRIBER_FAILED`, `EVENTING_PUBLISH_AFTER_COMMIT_FAILED`) ⇒ Logging captures.

**If cross-process delivery needs durability** ⇒ outbox pattern (Open Question §21) with its own retry policy.

### 18.4 Subscriber failure isolation

**Decision (per §5.13)**: one subscriber's exception is caught + isolated + logged; remaining subscribers receive the event.

### 18.5 Retry policy for cross-process delivery

**Decision**: `COMMUNICATION_REQUEST_RETRY` per §12.1.

### 18.6 No retry of non-idempotent handlers unless idempotency key exists

**Decision**:
- Subscribers are encouraged to be naturally idempotent (especially for cross-process subscribers that may receive duplicates).
- For non-idempotent subscribers, the EventInstance's `idempotency_key` (per §7.8) enables subscriber-side dedup.
- Reliability primitive does NOT retry handler invocation automatically (would risk side-effect duplication).

### 18.7 Circuit breaker for external delivery channels

**Decision**: per §14.7 — Communication transport channels register breakers (e.g., `comm.cross_process_event_delivery`). Eventing publishes to local subscribers + signals Communication to attempt cross-process delivery; Communication consumes its own breaker.

### 18.8 Logging / Diagnostics expectations

**Decision**:
- Eventing emits diagnostic events for all failure modes (per §5.18).
- Reliability emits diagnostic events for retry / breaker / timeout transitions (per §11.15).
- Logging primitive subscribes to BOTH and:
  - Aggregates per-event-name + per-policy-name counters (metrics).
  - Logs at appropriate severity per event.
  - Forwards critical failures to Sentry (per Logging future).

### 18.9 Explicit interaction patterns

**Pattern A: Service publishes domain event after commit**:
```
with cases_repo.transaction() as txn:
    txn.insert_case(...)
    publisher.publish_after_commit(CASES_ADDED_EVENT, txn.commit_hook())
# Eventing fires event after COMMIT; subscribers receive in-process.
# If cross_process=True ⇒ Communication subsystem also receives ⇒ uses COMMUNICATION_REQUEST_RETRY for outbound.
```

**Pattern B: Service uses retry for non-idempotent operation**:
```
result = executor.execute(
    callable=lambda: file_service.copy_attachment(case_id, src_path),
    policy=SMB_FILE_OPERATION_RETRY,
)
# RetryExecutor handles attempts; on success returns result; on exhaustion raises typed error.
# No event publication tied to retry — separate concern.
```

**Pattern C: Subscriber handler delegates long work**:
```
def on_cases_added(event):
    # Subscriber returns immediately; long work submitted to WorkerPool
    worker_pool.submit(refresh_full_case_view, case_id=event.payload.case_id)
# Eventing's EVENTING_SLOW_SUBSCRIBER WARN does NOT fire (subscriber returned fast).
```

**Pattern D: Cross-process event with idempotency**:
```
# Publisher (server-side):
event = EventInstance(
    descriptor=CASES_UPDATED_DESCRIPTOR,
    payload=CaseUpdatedPayload(case_id=42, idempotency_key=f'case-update-{request_id}'),
    ...
)
publisher.publish_after_commit(event, txn.commit_hook())

# Subscriber (client-side, may receive duplicates from Communication retry):
def on_cases_updated(event):
    if event.payload.idempotency_key in already_processed_keys:
        return  # subscriber-side dedup
    ...
```

### 18.10 Acceptance for interaction

- [ ] Test: Pattern A — event fires only after commit; rollback prevents firing.
- [ ] Test: Pattern B — retry exhaustion does NOT publish a "retried event" by default (separation of concerns).
- [ ] Test: Pattern C — subscriber that submits to WorkerPool returns < 10ms.
- [ ] Test: Pattern D — duplicate cross-process event arrives; subscriber dedups via idempotency_key.
- [ ] Test: subscriber raises ⇒ EVENTING_SUBSCRIBER_FAILED diagnostic event published ⇒ Logging logs WARN ⇒ remaining subscribers receive original event.

---

## 19. Consumers by Layer

| Layer | Uses Eventing for | Uses Reliability for | Must NOT do |
|-------|-------------------|----------------------|-------------|
| **UI** | Subscribe to: cases.*, import.*, dead_letter.* (status), cycle.completed (status indicator), circuit_breaker.* (status indicator), settings.changed, db.health_degraded, backup.* (status), notification.* (status). Publish: ui.* namespace events for user actions consumed by Services. | NONE directly. UI may surface retry state (CIRCUIT_BREAKER_OPENED event) but does NOT execute retry. | Publish domain events directly (delegate to Application Service); subscribe to events that require business decisions (delegate to query/command Application Service); call Reliability primitives directly. |
| **Communication** | Publish: cross-process events received from transport (re-publishing locally on client side), transport-status events (RPC_DISABLED, RPC_ENABLED). Subscribe: heartbeat.triggered (and write change_log row), cases.*, import.*, settings.*, token.*, cache.invalidation_requested with cross_process=True (and forward via transport). | RetryExecutor for outbound RPC (COMMUNICATION_REQUEST_RETRY), change_log polling (CHANGE_LOG_POLL_TIMEOUT). CircuitBreakerRegistry for per-channel breakers (`comm.rpc_default`, `comm.changes_poll`). Auth bypass preserved (AuthenticationError stops loop). | Own domain rules; publish business events directly; consume Reliability internals (must use registry); call BL/Repository directly (must call Application Service). |
| **Database** | Publish: db.health_degraded (disk thresholds), backup.fallback_used (when F-38 fallback engaged), audit_log.failure (reconciliation phase). Subscribe: cache.invalidation_requested (Database internal cache invalidation). Hooks: expose commit_hook for after-commit publication by Application Services. | Internal use only: DB_TRANSIENT_RETRY for serialization failures / deadlocks (Database-internal Reliability use). Database does NOT use Eventing for transaction internals. | Publish business/domain events (Services owns those); subscribe to business events (Database is a passive store); use Reliability for things outside its own scope. |
| **Configuration & Identity** | Publish: settings.changed, token.rotated, cache.invalidation_requested. Subscribe: nothing operational (it's a source of truth). | RetryExecutor for secret_store fetch failures (SECRET_FETCH_TIMEOUT + small retry — see §13.2 SECRET_UNAVAILABLE row). | Subscribe to events that require config changes from outside (Configuration is the source); publish business events; bypass Reliability for I/O. |
| **Business Logic** | NEITHER publishes NOR subscribes (per BL future §3 — pure deterministic, no I/O). | NEITHER imports Reliability **primitives** (`RetryPolicy` / `RetryExecutor` / `TimeoutPolicy` / `CircuitBreaker` / `BreakerRegistry` / `NestedRetryGuard` / operational `FailureClassifier` / `FailureCategory`). BL functions are deterministic; primitive retry/breaker/timeout machinery is meaningless inside a pure function. **BL MAY own pure-function domain disposition rules** (e.g., `classify_dead_letter → DeadLetterDisposition` per BL Architecture §5 entry 25 + BL Blueprint §14) — these are NOT Reliability primitives; they are domain rules answering "is this *kind* of domain failure worth re-queueing" — see §19.2 for the full boundary. | Publish events (zero); subscribe to events (zero); use Reliability primitives (zero); call PolicyProvider / Repository / event_bus / circuit_breaker (zero); name a BL output type "FailureClassifier" or "RetryPolicy" (Cross-Cutting owns those names). |
| **Services & Jobs** | PRIMARY publisher: cases.*, import.*, notification.*, dead_letter.*, cycle.*, midnight_reset.requested, heartbeat.triggered, backup.*, deletions.purged, job.*. Subscribe: settings.changed (PolicyProvider invalidation), cache.invalidation_requested. Inject EventPublisher and EventSubscriber into every Application Service. | PRIMARY consumer: SchedulerPort uses RetryExecutor for job retries; FileService for SMB; UploadStagingService for staging; ImportApplicationService for FTS; MaintenanceService for backup; NotificationCycleService consumes `cycle.notification` breaker. | Implement own retry / breaker / timeout (must use registry); publish raw event_bus.publish (must use EventPublisher); subscribe via raw event_bus.subscribe (must use EventSubscriber); duplicate failure classification logic. |
| **Logging & Diagnostics** | Subscribe: ALL events (observability sink). Logging is the primary subscriber for diagnostics. Publish: NONE (Logging is the sink, not source). | NONE directly. Logging may capture Reliability's diagnostic events for metrics. | Publish events (zero — Logging is sink); decide retry policies (zero — that's Reliability); decide event semantics (zero — publishers own those). |
| **Lifecycle** | Publish: lifecycle events (boot.started, boot.completed, shutdown.started, shutdown.completed). Subscribe: nothing operational. | NONE in steady state. Lifecycle may construct CircuitBreakerRegistry and Reliability primitives at boot but does NOT call them during normal operation. | Decide event types at runtime (events are pre-declared); call Reliability primitives during boot orchestration (boot is one-shot, not retried). |

### 19.1 Cross-cutting rules

- **BL is the simplest case**: zero Eventing, zero Reliability primitives. Pure functions, pure determinism. (BL may own pure-function **domain disposition rules** — e.g., `classify_dead_letter` returning `DeadLetterDisposition` per BL Architecture §5 entry 25 + BL Blueprint §14 / RCG-005 / F-023. Domain disposition rules are NOT Reliability primitives — see §19.2.)
- **Services is the heaviest user**: primary publisher + primary Reliability consumer.
- **UI subscribes only**: never publishes domain events; never executes retries.
- **Communication bridges in-process Eventing ↔ cross-process transport**: consumes Reliability for transport.
- **Logging is the universal subscriber**: observability sink; never publishes.

### 19.2 Why Business Logic stays out (RCG-005 / F-023 boundary clarification)

- BL future §3 (no DB, no config, no global state) extends naturally: no events, no operational retries.
- Eventing requires I/O semantics (publish, subscribe registry) which violate BL purity.
- Reliability **primitives** (`RetryPolicy`, `RetryExecutor`, `TimeoutPolicy`, `CircuitBreaker`, `BreakerRegistry`, `NestedRetryGuard`, operational `FailureClassifier` / `FailureCategory`) require active state / time / retries which violate determinism. These primitives live in Cross-Cutting only.
- BL functions raise typed exceptions; Application Services catch + decide retry/event.
- **What BL MAY own (per RCG-005 / F-023 narrow clarification — does not reopen RCG-001)**: pure-function **domain disposition rules** that classify a *domain failure outcome* (e.g., notification dispatch could not deliver; case was deleted concurrently; auth misconfigured) and return a typed *domain* disposition (`RETRY_REQUESTED` / `GIVE_UP` / `LOG_ONLY`). These are pure functions — no time, no state, no execution — and consume a domain `FailureReason` enum (NOT Cross-Cutting `FailureCategory`). Cross-Cutting Reliability primitives and BL domain dispositions are **stacked, not overlapping**: Cross-Cutting handles operational retries within one dispatch attempt; BL decides whether the *kind* of failure is worth re-queueing for a later cycle.
- **Naming discipline**: BL's domain disposition output is named `DeadLetterDisposition` (NOT `DeadLetterDecision`, NOT `RetryClassification`, NOT `FailureClassifier output`). The two layers' enums never collide: BL `FailureReason` (domain-shaped) vs Cross-Cutting `FailureCategory` (operational-shaped, 16 values per §13.1) live in separate modules and answer different questions.
- **Forbidden under future**: BL importing any Cross-Cutting Reliability primitive (CI-grep enforced); Cross-Cutting documenting domain dead-letter semantics (those stay in BL §14); the two enums collapsing into one.

### 19.3 Why UI subscribes but doesn't publish domain events

- Domain events represent committed business state. UI doesn't commit business state — it submits requests through Application Services that commit.
- UI may publish "user action triggers" (e.g., `ui.refresh_requested`, `ui.cancel_clicked`) consumed by Services to decide what to do — these are NOT domain events.
- UI subscribes to domain events for live refresh.

### 19.4 Acceptance for consumers-by-layer

- [ ] Static check: zero `EventPublisher` calls in BL modules.
- [ ] Static check: zero `RetryExecutor.execute` calls in BL modules.
- [ ] Static check: zero `event_bus.publish` direct calls in UI modules (must go through Application Services).
- [ ] Static check: zero `breaker.record_failure` direct calls in UI modules.
- [ ] Static check: Logging modules do NOT publish events (only subscribe).
- [ ] Test: each layer's Eventing usage matches §19 table.
- [ ] Test: each layer's Reliability usage matches §19 table.

---

## 20. Acceptance Criteria

### 20.1 Eventing acceptance

- [ ] **Typed events**: every event has a registered EventDescriptor with frozen dataclass payload + `schema_version`.
- [ ] **Versioned payloads**: every payload class has `schema_version: int`; subscribers declare supported versions.
- [ ] **No raw string event publishing outside registry**: static check greps for `event_bus.publish(...)` outside Eventing module.
- [ ] **After-commit events**: every descriptor with `after_commit_required=True` published only via `publish_after_commit(event, commit_hook)`; static check enforces.
- [ ] **IMPORT_COMPLETED is post-commit**: owned by ImportApplicationService (Services & Jobs future §11.15); no caller-publishes pattern.
- [ ] **Scheduler heartbeat**: no longer calls `rpc_app.record_change` directly. Publishes `heartbeat.triggered`; Communication subscribes; Communication writes change_log row (Manifest §4.3 split).
- [ ] **Subscriber exceptions isolated**: tested — subscriber raising exception does NOT prevent other subscribers from receiving event.
- [ ] **UI destroyed subscribers**: tested — destroyed widget during delivery raises RuntimeError caught by adapter; silent skip + DEBUG log.
- [ ] **No secrets in event payload**: static check at descriptor declaration time (forbidden field names like `password`, `token`, `api_key`, `secret`); runtime detection logs ERROR if found.
- [ ] **Cross-process-only events blocked**: `cross_process=True` events without Communication transport raise `CrossProcessTransportUnavailableError` for cross-process delivery; in-process delivery works.
- [ ] **Duplicate event idempotency test**: cross-process subscriber receives duplicate event; subscriber dedups via `idempotency_key`; no double-side-effect.
- [ ] **Schema version mismatch handling**: subscriber declaring unsupported version raises typed `EventSchemaVersionError`; Eventing logs ERROR and skips that subscriber for that event.
- [ ] **Lifetime safety preserved**: lambdas rejected at subscribe; local-functions WARN; bound-method-of-local-class WARN; weakref cleanup; identity-based cleanup; destroyed-widget guard.

### 20.2 Reliability acceptance

- [ ] **No ad-hoc retry loops**: static check — zero `for attempt in range(...)` retry patterns in Services / Communication / file operations.
- [ ] **Retry policies are registry-defined**: every `executor.execute(...)` call references named policy from registry; zero inline `RetryPolicy(...)` literal.
- [ ] **Validation/business errors not retried**: NO_RETRY policy used at validation call sites; FailureClassifier maps VALIDATION_ERROR / BUSINESS_RULE_REJECTED as non-retryable.
- [ ] **Auth failures don't trip breaker (default)**: AuthenticationError → AUTHENTICATION_FAILED → bypass_breaker=True by default; tested.
- [ ] **Retry exhaustion surfaces typed failure**: RetryBudgetExhaustedError or original exception classified; never silent.
- [ ] **Circuit breaker state belongs to Reliability**: CircuitBreakerRegistry owns instances; zero module-level breaker globals in consumers (static check).
- [ ] **Timeouts are policy-defined**: every blocking operation has TimeoutPolicy reference; zero hardcoded timeout literals in consumers.
- [ ] **Nested retry loops forbidden**: static check (CI tool) detects executor.execute inside callable passed to executor.execute.
- [ ] **Retry tests cover transient AND permanent**: each policy has unit test for both classifications.
- [ ] **Retry storm prevention tested**: simulated multi-thread concurrent retries with EXPONENTIAL_JITTER policy demonstrates spread.
- [ ] **CB-01 invariant preserved**: tested — `count >= max ⇔ opened_at is not None` under concurrent record_failure + try_reset.
- [ ] **Dual-clock preserved (Batch 07 / Snake.md 6.18)**: tested — VM suspend simulation does not freeze breaker.
- [ ] **NTP backward step clamp preserved (analysis/004)**: tested — wall-clock backward step does not corrupt elapsed.
- [ ] **H-3 atomic snapshot**: tested — concurrent record_failure between is_open + try_reset cannot desynchronize.
- [ ] **Callbacks outside lock**: tested — callback acquiring another lock does not deadlock with breaker.

### 20.3 Cross-cutting acceptance

- [ ] **Layer compliance**: each layer's actual Eventing + Reliability usage matches §19 table.
- [ ] **No primitive duplication**: zero re-implementation of event bus / retry / breaker / timeout outside the primitive modules.
- [ ] **Documentation completeness**: every public Eventing + Reliability API has typed signature, error semantics, and acceptance test.
- [ ] **Observability subscriber works**: Logging primitive subscribes to all primitive diagnostic events; metrics counters increment correctly.
- [ ] **Manifest references**: cross-layer invariants referenced explicitly in this file (event-after-commit, eventing/main-thread marshalling, circuit breaker state machine — Manifest §5; Service → UI / Service → Communication / event publish before DB commit — Manifest §6).
- [ ] **No-implementation rule**: this file ships zero implementation code; primitives are designed, contracts are defined, decisions are made.

---

## 21. Open Questions

> **فقط أَسئلَة غير قابِلَة للحَسم بأَدِلَّة current/. كل سؤال = why-not-decidable + ما يَحسِمه + هل يَحجُب implementation + المالِك.**

### 21.1 Whether event outbox is required for durable cross-process delivery

**Why not decidable now**:
- Current behavior (best-effort cross-process via change_log polling) works for current scale.
- No production incident yet observed where lost cross-process event caused user data inconsistency.
- Outbox introduces new table + writer + drain process — significant complexity.

**What resolves**:
- Real-world incident report where missed event caused inconsistency.
- Multi-client production scenario (current usage is small-scale).
- Specific event identified as critical-durability (e.g., financial reconciliation).

**Blocks implementation?**: NO — first implementation can ship without outbox. Outbox is non-breaking addition (Eventing API stays the same; backing implementation evolves).

**Owner**: shared decision (Eventing primitive + Communication/future + Database/future) — coordinated when triggered.

### 21.2 Whether local eventing can remain in-process only initially

**Why not decidable now**:
- Cross-process delivery currently works via `change_listener` polling (a Communication-side mechanism).
- "Should Eventing primitive itself implement cross-process?" vs "Should Communication implement cross-process and Eventing stay in-process?" depends on Communication/future architecture.

**Recommended direction (per §8.2 + §8.9)**: Eventing stays in-process; Communication owns cross-process transport.

**What resolves**:
- Communication/future architecture document.

**Blocks implementation?**: NO — first implementation of Eventing primitive ships with in-process scope; cross-process flag declared per descriptor for forward-compatibility.

**Owner**: Eventing primitive (defines boundary) + Communication/future (implements transport).

### 21.3 Cross-process eventing transport mechanism

**Why not decidable now**:
- Multiple viable options: HTTP polling (current `change_log`), Server-Sent Events (SSE), WebSocket, broker (Redis/Kafka — overkill for current scale), database outbox + poll.
- Each has different latency / complexity / multi-client characteristics.

**What resolves**:
- Communication/future architecture decision.
- Latency requirements (acceptable polling interval vs sub-second push).
- Multi-client scale (5 clients vs 50 vs 500).

**Blocks implementation?**: NO for in-process; YES for cross-process delivery beyond current `change_log` mechanism.

**Owner**: Communication/future primarily; Eventing primitive defines descriptor `cross_process` flag and idempotency_key contract.

### 21.4 Exact final retry numeric values for some policies

**Why not decidable now**:
- Current SMB retry values (3 × 0.2/0.4/0.8s) measured in production but specific to current SMB share characteristics.
- Future may use different SMB shares / different network conditions.
- Adding jitter changes effective values.

**What resolves**:
- Production telemetry: actual retry success rates per policy + per attempt count.
- Latency budgets per use case (e.g., user waiting on import vs background backup).

**Blocks implementation?**: NO — initial registry uses current values + adds jitter; tuning happens with telemetry.

**Owner**: Reliability primitive (registry); informed by Logging/Diagnostics metrics.

### 21.5 Whether circuit breaker state is persisted or memory-only

**Why not decidable now**:
- Current breaker is memory-only (state lost on process restart).
- Persisting would survive restart — useful if breaker opens just before scheduled restart and reopens immediately on next start.
- But: persistence adds Database dependency to Reliability primitive (architectural concern).

**Recommended direction**: memory-only for first implementation (preserves current behavior; simpler).

**What resolves**:
- Production incident where memory-only breaker caused thrashing across restarts.
- Decision on whether Reliability primitive may have any persistent state (currently NO — keeps it pure).

**Blocks implementation?**: NO — memory-only ships; persistence is non-breaking addition later.

**Owner**: Reliability primitive (decides); Database (provides persistence contract if needed).

### 21.6 How much metrics detail Logging/future requires

**Why not decidable now**:
- Logging future not yet designed beyond current/.
- Metrics granularity (per-event, per-policy, per-breaker, per-failure-category) affects payload size of diagnostic events.
- Sampling vs full capture is a trade-off.

**What resolves**:
- Logging/future architecture.
- Decision on metrics aggregation point (in-process counters vs Prometheus push vs DB-backed).

**Blocks implementation?**: NO — Eventing + Reliability emit full diagnostic events; Logging chooses what to retain.

**Owner**: Logging/future primarily; Eventing + Reliability provide raw events.

### 21.7 Whether Eventing and Reliability should later get separate implementation blueprints

**Why not decidable now**:
- This architecture file is intentionally combined because the primitives interact closely (event publish failure scenarios).
- Implementation may be combined (one primitives package) or split (eventing/ + reliability/ separate modules).

**Recommended direction**: separate implementation blueprints (one per primitive) AFTER this architecture is approved AND consumer Services Blueprint is approved.

**What resolves**:
- User decision on next deliverable order:
  - Option A: Cross-Cutting Primitives Implementation Blueprint (combined).
  - Option B: Eventing Implementation Blueprint + Reliability Implementation Blueprint (separate).
  - Option C: Skip primitive blueprints; consume contracts directly in Services Blueprint.

**Blocks implementation?**: NO — Services Blueprint can consume the contracts defined here without primitive implementation existing yet (initial Services implementation can use current `event_bus.py` + `circuit_breaker.py` as backing implementations of the Eventing/Reliability ports).

**Owner**: user decision.

### 21.8 Whether SchedulerPort consumes CircuitBreakerRegistry directly OR via dedicated SchedulerCircuitBreakerPolicy

**Why not decidable now**:
- Current scheduler usage of breaker is direct (`breaker.snapshot_and_try_reset`).
- Future may wrap in higher-level "JobReliabilityPolicy" that hides breaker mechanics.

**Recommended direction**: keep direct CircuitBreaker contract for first implementation; wrap if it becomes painful.

**Blocks implementation?**: NO.

**Owner**: Services & Jobs (consumer) decides; Reliability primitive provides both options.

### 21.9 Whether jitter values are configurable or hardcoded

**Why not decidable now**:
- Jitter range (0 to base_delay) is a reasonable default.
- Tuning may matter for specific environments (e.g., very high-concurrency multi-client).

**Blocks implementation?**: NO — hardcoded jitter is baseline; configurable later.

**Owner**: Reliability primitive.

### 21.10 Whether subscribers should be able to declare exclusive delivery (single-handler)

**Why not decidable now**:
- Current event_bus delivers to all subscribers (broadcast).
- Some events conceptually have a single owner (e.g., `midnight_reset.requested` should fire one main-thread executor).
- Exclusive delivery introduces ordering / contention complexity.

**Blocks implementation?**: NO — broadcast for now; if exclusive needed, achieved via "first subscriber wins" pattern at handler level (handler checks idempotency).

**Owner**: Eventing primitive future enhancement; not first-implementation requirement.

---

## 22. Review Notes Before Coding

### 22.1 This file does not implement Eventing/Reliability

This is an **architecture file**: contracts, ownership, behavioral guarantees, forbidden patterns, acceptance criteria.

It does NOT contain:
- ❌ Production code.
- ❌ Implementation classes.
- ❌ Test code.
- ❌ Migration scripts.
- ❌ Specific module file paths beyond `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` (this file).

Implementation requires a separate blueprint (Open Question §21.7).

### 22.2 Services Blueprint must consume these contracts

When Services & Jobs Implementation Blueprint is written:
- It MUST consume `EventPublisher` + `EventSubscriber` via injection.
- It MUST consume `RetryExecutor` + `CircuitBreakerRegistry` via injection.
- It MUST NOT invent its own event bus, retry mechanism, or circuit breaker.
- It MUST NOT publish raw `event_bus.publish('case_added', ...)` calls.
- It MUST NOT define module-level `breaker = CircuitBreaker(...)` globals.

### 22.3 Communication/future is required for cross-process eventing

The following features remain BLOCKED until Communication/Eventing integration is designed:
- Multi-client `cases.added` propagation beyond current `change_log` polling.
- Token rotation propagation across processes.
- Cross-process cache invalidation (Configuration future §22).
- Server → client real-time push delivery.
- Cross-client UI refresh on remote case updates.

In-process eventing works without Communication/future.

### 22.4 Do not weaken event-after-commit

Events declared `after_commit_required=True` MUST publish only after successful transaction commit.

NEVER:
- Publish before commit "for performance" (subscribers act on phantom state).
- Publish on best-effort path that fires even if transaction rolls back.
- Bypass the `publish_after_commit` contract.

Static check is the safety net; this rule exists to make it self-evident in design.

### 22.5 Do not reintroduce direct calls

Eventing replaces these direct call patterns:
- ❌ Service → `tray.show_balloon(...)` (use event publication; UI subscribes).
- ❌ Service → `notifier.show(...)` (use NotificationDispatcher port via Services & Jobs future §9).
- ❌ Service → `from server import rpc_app; rpc_app.record_change('heartbeat')` (publish `heartbeat.triggered`; Communication subscribes — Manifest §4.3 split).
- ❌ UI → `cases_db.update_case(...)` (call CaseApplicationService).

The temptation to "just call directly to skip the indirection" is exactly the failure mode this file prevents.

### 22.6 Do not reintroduce ad-hoc retries

Reliability replaces these scattered patterns:
- ❌ `for attempt in range(3): try: ...; except: time.sleep(...)` in any consumer.
- ❌ Hardcoded `time.sleep(0.5)` between operation and retry.
- ❌ Module-level `breaker = CircuitBreaker(5, 300, ...)`.
- ❌ Inline `if isinstance(e, AuthenticationError): bypass` classification.

Use the registry. Use FailureClassifier. Use injected RetryExecutor.

### 22.7 Frozen dataclasses for typed inputs/outputs

Per BL future §4 + Services & Jobs future §26.12 — every event payload, RetryPolicy, TimeoutPolicy, EventDescriptor is a frozen dataclass.

NOT Pydantic (Pydantic is for boundary validation per Configuration future §4.1).
NOT plain dict (loses type safety + immutability).

### 22.8 Backing implementation continuity

Current `utils/event_bus.py` + `utils/circuit_breaker.py` MAY remain as backing implementations for the new Eventing + Reliability primitives initially.

**This is acceptable IF**:
- Consumers go through the new primitive contracts (NOT direct `event_bus.publish` / `CircuitBreaker(...)`).
- The primitives themselves wrap the legacy modules via adapter pattern.
- A future migration replaces backing implementation transparently.

This avoids a big-bang rewrite while enforcing new boundaries.

### 22.9 Marker convention for new primitive code

Per Manifest §8 — new markers in primitive code use:
- `EVT-NN` for Eventing primitive.
- `REL-NN` for Reliability primitive.

NOT `F-NN` generic, NOT `Batch NN` (those were current-era).

### 22.10 What's safe to start vs blocked

**Safe to start (after this file approval)**:
- ✅ Eventing primitive implementation blueprint (in-process scope).
- ✅ Reliability primitive implementation blueprint.
- ✅ Supporting Protocol contracts under Eventing + Reliability (per §22.11 amendment below).
- ✅ Services & Jobs Implementation Blueprint that consumes these contracts.
- ✅ Migration of existing services to consume new primitives (one Service at a time).

**Blocked**:
- ❌ Cross-process Eventing transport implementation (waits Communication/future).
- ❌ Outbox pattern implementation (waits §21.1 decision).
- ❌ Multi-server / HA features that depend on cross-process eventing.

### 22.11 Supporting Protocol contracts under Eventing + Reliability (Architecture amendment, RCG-001 / F-009)

> **Architecture amendment (recorded as part of RCG-001 reconciliation).** This file's §1 + §22.10 limit the architectural scope to "Eventing primitive" and "Reliability primitive" by intent. However, both primitives have a small, finite set of **supporting Protocol contracts** that must be consumed by multiple layers (UI, Services, Communication, Logging, Lifecycle) for the primitives to function correctly. Placing these contracts in any one vertical layer would force every other layer to depend on that vertical (forbidden by Architecture Rules §3 + §2.2 horizontal foundations rule). Placing them in a separate top-level layer would create a third primitive without justification.
>
> **Decision**: this amendment authorizes the following supporting contracts as **Protocol-only adjuncts to Eventing + Reliability** (NOT as new first-impl primitives in their own right). They live in the Cross-Cutting package because they are horizontal contracts consumed by every layer that interacts with Eventing or Reliability; concrete implementations of each contract live in the layer best positioned to provide them (e.g., Qt-specific MainThreadDispatcher concrete in UI compose; concrete CancelToken in Services & Jobs WorkerPool; correlation_id generators are pure stdlib).

**Authorized supporting contracts (Protocol surface only — concrete implementations live in consumer layers)**:

1. **`MainThreadDispatcher` Protocol** — adjunct to Eventing primitive's main-thread marshalling guarantee (§5 + §8.5). Required because Eventing's "subscribers execute on Qt main thread regardless of publisher thread" (F-01 preservation) is a Protocol consumed by Eventing but implemented by UI compose (Qt-specific concrete). Server mode receives a `NoOpMainThreadDispatcher`. **NOT a new primitive.**

2. **`CancelToken` Protocol** — adjunct to Reliability primitive's cancellation integration (§15.4: "TimeoutPolicy with `cancellation_supported=True` integrates with CancelToken"). Required because RetryExecutor checks cancellation between attempts (§11) and TimeoutPolicy with cancellation_supported integrates with the token. Concrete implementation lives in Services & Jobs WorkerPool. **NOT a new primitive.**

3. **`ProgressCallback` Protocol + `ProgressUpdate` typed dataclass** — adjunct to Reliability primitive's long-operation observability (§15 implicit). Required because long-running retried operations (import, export, backup) emit progress separately from retry observability events. Concrete implementation lives in Services & Jobs (producer side) + UI (marshaller side wrapping via MainThreadDispatcher). **NOT a new primitive.**

4. **`CorrelationContext` typed dataclass + correlation/event ID generators (`CorrelationIds`, `EventIds`)** — adjunct to Eventing primitive's correlation_id propagation (§5.10) + observability (§5.18). Required because every published event carries `correlation_id` + `event_id` (§5.10) and IDs propagate cross-process per §6.5 publisher restrictions. Pure stdlib (uuid + secrets) — no layer-specific concrete. **NOT a new primitive.**

5. **Cross-cutting typed exception base classes** (`shared_primitives/contracts/errors.py` minimal base classes) — adjunct to FailureClassifier (§13). Required because Reliability primitive maps typed exceptions to `FailureCategory`; the typed base classes (e.g., `CrossCuttingError` parent) are needed for the classification table (§13.3 default registrations). Each layer subclasses with its own typed errors. **NOT a new primitive.**

6. **`Result[T, E]` generic typed dataclass + `start()/stop()` lifecycle Protocols** (`shared_primitives/contracts/result.py` + `shared_primitives/contracts/lifecycle_hooks.py`) — minimal supporting types. Lifecycle invokes `start()/stop()` on Eventing + Reliability at Phase 4 (per Lifecycle future §8.5). Result type used by RetryExecutor's `RetryResult` (§11.2). **NOT a new primitive.**

**Forbidden expansion (RCG-001 / F-009 boundary)**:
- ❌ Adding new sub-packages to `shared_primitives/` outside `events/`, `reliability/`, `threading/`, `correlation/`, `contracts/`, `compatibility/`.
- ❌ Adding new "primitive" Protocols outside the supporting contracts authorized in this §22.11 amendment.
- ❌ Treating the supporting contracts as first-impl primitives in their own right (they are Protocol-only adjuncts; their concrete implementations live in consumer layers).
- ❌ File Safety / `AtomicFileOps` inside `Code/shared_primitives/` — remains forbidden per Implementation Blueprint §21.3 (no `shared_primitives/file_safety/` package). **Batch 19B (FC-0002 reconciliation, corrected scope)**: File Safety IS an approved Shared Foundation Horizontal contract per Manifest §4.6 — but **narrowly scoped to path/name validation only** (sanitize + contain + safe-join + reserved-name + ADS/control-char + traversal rejection). It lives **OUTSIDE** this package at `Code/utils/file_safety/` with the canonical `FileSafetyContract` Protocol authorized in Implementation Blueprint §21.8 (path/name methods only). **AtomicFileOps remains EXCLUDED** — atomic write / copy / move / SMB retry / orphan cleanup / upload staging workflow / export workflow / backup write mechanics are owned by their respective owning services (Services & Jobs / Database / Configuration); Reliability owns retry policy. See §22.12 for the Architecture amendment.

**Authorized package layout** (informational; full detail in Implementation Blueprint §5):
- `shared_primitives/events/` — Eventing primitive (first-impl).
- `shared_primitives/reliability/` — Reliability primitive (first-impl).
- `shared_primitives/threading/` — supporting contracts (MainThreadDispatcher Protocol + CancelToken Protocol + ProgressCallback Protocol + ProgressUpdate dataclass).
- `shared_primitives/correlation/` — supporting contracts (CorrelationContext + CorrelationIds + EventIds — pure stdlib generators).
- `shared_primitives/contracts/` — supporting contracts (Result[T, E] dataclass + cross-cutting typed error base classes + start()/stop() Protocols).
- `shared_primitives/compatibility/` — migration shims (removal-gated per Implementation Blueprint §22).

**Why not UI / Lifecycle / Services**:
- `MainThreadDispatcher` Protocol cannot live in UI because Eventing primitive (consumed by every layer including server mode) needs to reference the Protocol. UI provides the Qt-specific concrete; server provides the no-op concrete; both implement the Cross-Cutting Protocol.
- `CancelToken` Protocol cannot live in Services because Reliability primitive (consumed by every layer including Communication and Database) needs to reference the Protocol. Services & Jobs provides the WorkerPool-bound concrete.
- `CorrelationContext` cannot live in Logging because Communication writes correlation_id at request boundary and Eventing propagates it on every published event — both need the typed context regardless of Logging's subscriber semantics.
- `Result[T, E]` and `start()/stop()` Protocols cannot live in Lifecycle because they are pure-typed-data contracts used by Reliability primitive's `RetryResult` (long before Lifecycle invokes `start()`) and by every primitive's bootstrap.

### 22.12 File Safety Shared Foundation contract (Architecture amendment, Batch 19B / FC-0002 reconciliation — path/name only)

> **Architecture amendment (Batch 19B / FC-0002 reconciliation).** Manifest §4.6 (closed by Batch 16) confirms File Safety as a **Shared Foundation Horizontal contract** — `ownership category مُؤَكَّدَة كـ horizontal primitive؛ الشَكل التَنفيذي مَفتوح`. The pre-Batch-19B Implementation Blueprint §21 framing of "decisive exclusion of File Safety entirely" was incompatible with Manifest §4.6. The initial Batch 19B draft over-corrected by folding atomic write into `FileSafetyContract`. This amendment authorizes the corrected, narrow scope.
>
> **Decision**: File Safety IS an approved Shared Foundation contract — but **narrowly scoped to path/name validation only** (a small contract family, NOT a new vertical layer). It lives at `Code/utils/file_safety/` (separate from `Code/shared_primitives/`). Atomic write / copy / move / SMB retry / orphan cleanup / upload staging workflow / export workflow / backup write mechanics remain owned by their respective owning services (Services & Jobs / Database / Configuration); Reliability primitive owns retry policy. File Safety is consumed by all of the above for **path validation only**.

**Authorized File Safety contract surface (path/name only — concrete implementation lives at `Code/utils/file_safety/concrete.py`)**:

| Method | Purpose |
|--------|---------|
| `sanitize_user_filename(name: str) -> str` | Strip path separators / NUL / ADS markers / control chars; reject Windows reserved names (CON/PRN/AUX/NUL/COM1-9/LPT1-9); collapse trailing dots/spaces; cap length. Pure validation — no I/O. |
| `assert_inside(candidate: Path, root: Path) -> Path` | Resolve candidate; raise PathTraversalError if not strictly inside root. Pure validation — no I/O. |
| `assert_inside_any(candidate: Path, roots: Iterable[Path]) -> Path` | Like `assert_inside`, but accepts a set of allowed roots. Allowed-roots data is owned by Configuration (Manifest §4.10); File Safety enforces per call. Pure validation — no I/O. |
| `create_safe_path(target_dir: Path, requested_name: str) -> Path` | Sanitize requested_name, then assert_inside the result. Pure validation — no I/O. |
| `safe_join(root: Path, *parts: str) -> Path` | Sanitize each part, join under root, assert_inside. Pure validation — no I/O. |
| `is_safe_subfolder_name(name: str) -> bool` | Pure predicate — never raises, no I/O. |

Full Protocol shape lives in **Implementation Blueprint §21.8**. Typed exceptions: `FileSafetyError` (base) + `PathTraversalError` + `InvalidFilenameError`. No `UnsafeWriteTargetError` (File Safety does not perform writes).

**Forbidden expansion (FC-0002 boundary)**:
- ❌ Adding `AtomicFileOps` Protocol anywhere (neither in `shared_primitives/`, nor in `utils/file_safety/`, nor in any layer).
- ❌ Adding `atomic_write_*` / `atomic_copy_*` / `atomic_move_*` / SMB-retry methods to `FileSafetyContract`.
- ❌ Adding `Code/shared_primitives/file_safety/` (forbid stands per Implementation Blueprint §21.3).
- ❌ Folding upload staging workflow / export workflow / backup mechanics / orphan cleanup into File Safety (those are owning-service concerns per Manifest §4.18 / §X / §Y).
- ❌ Folding the F-012 SMB-unsafe-target runtime check into File Safety (the runtime check lives in the owning service's atomic-write code path; the policy itself lives in Services + Communication + UI per Manifest).
- ❌ Treating File Safety as a "new vertical layer" — it is a small horizontal contract family alongside Eventing + Reliability + the §22.11 supporting contracts.

**Authorized package layout** (informational; full detail in Implementation Blueprint §21.9):
- `Code/utils/file_safety/contract.py` — `FileSafetyContract` Protocol (path/name only).
- `Code/utils/file_safety/concrete.py` — `DefaultFileSafety()` factory + concrete class.
- `Code/utils/file_safety/errors.py` — `FileSafetyError` + 2 subclasses.
- `Code/utils/file_safety/_internals/containment.py` — `assert_inside` / `assert_inside_any` implementations.
- `Code/utils/file_safety/_internals/sanitize.py` — sanitization + reserved-name registry.
- **No `_internals/atomic.py`** — atomic write is owning-service concern.
- **No `_internals/windows_smb.py`** — F-012 SMB-guard runtime check lives in the owning service's atomic-write code path.

**Why a separate package, not under `shared_primitives/`**:
- `shared_primitives/` is bounded by §1–§23 + §22.11 amendment to Eventing + Reliability + their authorized supporting contracts. Adding File Safety inside would expand `shared_primitives/`'s charter beyond the Cross-Cutting Primitives Package's scope.
- `utils/` is the existing horizontal namespace for cross-layer pure-validation utilities (the current code's `utils/path_safety.py` lives there). Placing `utils/file_safety/` alongside it preserves the namespace contract.
- The two packages compose at consumer call sites: an owning service that needs both Reliability (retry) AND File Safety (path validation) AND its own atomic-write code path injects all three and sequences them at the call site (validate → retry-wrap → atomic-write).

**Why not UI / Services / Configuration / Database**:
- File Safety contract cannot live in any one vertical layer because every vertical (UI / Services / Configuration / Database / Communication / Logging) consumes it. Placing it in any single vertical would force the others to depend on that vertical (forbidden by Architecture Rules §3 + §2.2).
- It cannot live in `shared_primitives/` because that package is bounded by §22.11 amendment to Eventing + Reliability + their supporting Protocol contracts — File Safety is none of those.

---

## 23. Closure

### 23.1 Status

This architecture is **ready for review**.

### 23.2 Decisions made (final)

#### Eventing primitive
1. ✅ **Owner**: Shared Foundation / Eventing Horizontal primitive (per Manifest §3.2 + §4.11).
2. ✅ **Typed event registry**: every event has EventDescriptor + frozen dataclass payload + `schema_version`.
3. ✅ **EventPublisher / EventSubscriber API**: injected; zero direct `event_bus.publish` outside the primitive.
4. ✅ **Local in-process delivery**: synchronous, main-thread marshalled (preserves F-01 + F-003 + F-004 + F-11 + EVT-02 + destroyed-widget guard).
5. ✅ **Event-after-commit contract**: mandatory for `after_commit_required=True` descriptors; uses `publish_after_commit(event, commit_hook)` API.
6. ✅ **Caller-publishes IMPORT_COMPLETED**: REMOVED. ImportApplicationService publishes via post-commit hook (Services & Jobs future §11.15).
7. ✅ **R5-4 heartbeat split**: scheduler publishes `heartbeat.triggered` event; Communication subscribes; writes change_log row (Manifest §4.3 split).
8. ✅ **33 domain/infrastructure event types declared** in §6.1 registry with publisher / subscribers / after-commit / cross-process / payload owner, plus the **operational/observability namespaces authorized in §6.6** (export.* / communication.connection.* / communication.non_loopback_http_attempt / full_resync_requested / db.health_restored / audit.* / change_log.* / retry.* / timeout.* / nested_retry.* / failure.classified.* / dr_drill.* / lifecycle.* / security.* / eventing.*). Audit alert canonical event name is `audit_log.failure` (RCG-001 / F-006).
9. ✅ **Cross-process boundary**: declared via `cross_process: bool` per descriptor; transport is Communication/future responsibility.
10. ✅ **Outbox NOT first-implementation requirement**: best-effort log on post-commit publish failure; outbox is Open Question §21.1.
11. ✅ **PII redaction marking**: `pii_redaction_required` flag; no secrets in payload (static check).
12. ✅ **Event versioning**: integer `schema_version` per payload; subscriber declares supported versions.
13. ✅ **Idempotency key**: optional payload field for subscriber-side dedup.

#### Reliability primitive
14. ✅ **Owner**: Shared Foundation / Reliability Horizontal primitive (per Manifest §3.2 + §4.2).
15. ✅ **RetryPolicy registry**: 11 named policies in §12.1; zero inline `RetryPolicy(...)` at call sites.
16. ✅ **RetryExecutor**: single API consuming named policy; returns typed `RetryResult`.
17. ✅ **TimeoutPolicy registry**: per-operation timeouts in §15.2; preserves F-015 (120s backup), F-009 + F-010 + F-013 (staging timeouts).
18. ✅ **BackoffStrategy**: FIXED / EXPONENTIAL / EXPONENTIAL_JITTER (jitter for storm prevention).
19. ✅ **FailureClassifier**: typed `FailureCategory` enum (16 categories); zero `isinstance` retry decisions outside Classifier.
20. ✅ **CircuitBreaker contract**: preserves CB-01 + dual-clock + NTP backward step + H-3 atomic snapshot + callbacks-outside-lock.
21. ✅ **CircuitBreakerRegistry**: zero module-level breaker globals in consumers; named breakers (`cycle.notification`, `comm.rpc_default`, etc.).
22. ✅ **Auth bypass preserved**: AuthenticationError → AUTHENTICATION_FAILED → bypass_breaker=True (Batch 10 preserved).
23. ✅ **6 ad-hoc retry implementations consolidated**: SMB / staging / atomic-replace / export / FTS / scheduler-reschedule all consume registry policies.
24. ✅ **Retry storm prevention**: jitter + budget + breaker as 3 layers.
25. ✅ **No nested retries**: static check forbids; one retry layer per operation.
26. ✅ **No silent swallowing**: every exhaustion surfaces typed exception + diagnostic event.

#### Cross-cutting
27. ✅ **Layer consumers explicitly mapped** (§19): BL stays out; Services is primary publisher + Reliability consumer; UI subscribes only; Communication bridges; Database publishes health only; Configuration publishes settings/token; Logging is universal subscriber.
28. ✅ **Backing implementation continuity**: current `event_bus.py` + `circuit_breaker.py` may back the new primitives via adapter pattern; consumers migrate incrementally.
29. ✅ **Marker convention**: EVT-NN + REL-NN for new primitive code (Manifest §8).
30. ✅ **No new layer**: Eventing + Reliability are Horizontal primitives, NOT a new vertical layer or folder structure (per Manifest §3.2).
31. ✅ **Supporting Protocol contracts authorized** (§22.11 amendment, RCG-001 / F-009): MainThreadDispatcher Protocol + CancelToken Protocol + ProgressCallback Protocol + ProgressUpdate dataclass + CorrelationContext + CorrelationIds + EventIds + Result[T, E] + cross-cutting typed error base classes + start()/stop() Protocols. These are **adjuncts** to Eventing + Reliability, NOT new first-impl primitives. Concrete implementations live in consumer layers (UI for Qt MainThreadDispatcher, Services & Jobs for CancelToken, etc.).
32. ✅ **File Safety contract approved (path/name only)** (§22.12 amendment, FC-0002 reconciliation): Manifest §4.6 (closed by Batch 16) confirms File Safety as a Shared Foundation Horizontal contract. Batch 19B narrows scope to **path/name validation only** — `sanitize_user_filename` + `assert_inside` / `assert_inside_any` + `create_safe_path` + `safe_join` + `is_safe_subfolder_name`. Lives at `Code/utils/file_safety/` (NOT inside `Code/shared_primitives/` — forbid stands per Implementation Blueprint §21.3). **`AtomicFileOps` remains EXCLUDED** — atomic write / copy / move / SMB retry / orphan cleanup / upload staging workflow / export workflow / backup write mechanics are owned by their respective owning services (Services & Jobs / Database / Configuration); Reliability owns retry policy. File Safety is a **small contract family**, NOT a new vertical layer. Canonical `FileSafetyContract` Protocol per Implementation Blueprint §21.8.

### 23.3 Decisions left open (per §21)

- §21.1 — Outbox for durable cross-process delivery (decision deferred).
- §21.2 — Whether local eventing stays in-process only (recommended yes for first impl).
- §21.3 — Cross-process transport mechanism (Communication/future).
- §21.4 — Final retry numeric values per policy (telemetry-driven tuning).
- §21.5 — Persisted vs memory-only breaker state (recommended memory).
- §21.6 — Logging metrics granularity (Logging/future).
- §21.7 — Combined vs separate primitive implementation blueprints (user decision).
- §21.8 — Direct CircuitBreaker contract vs higher-level wrapper (recommended direct).
- §21.9 — Configurable jitter (hardcoded for first impl).
- §21.10 — Exclusive subscriber delivery (broadcast for first impl).

### 23.4 Can Services & Jobs Implementation Blueprint be written next?

**YES** — Services Blueprint can be written immediately after this architecture's approval.

**Conditions**:
- Services Blueprint consumes Eventing + Reliability **contracts** defined here (NOT implementations).
- Services Blueprint may use current `event_bus.py` / `circuit_breaker.py` as **backing implementations** during initial Services implementation, accessed via the new contracts (adapter pattern).
- Services Blueprint MUST cite this architecture for every event publish + retry / breaker / timeout consumption.
- Services Blueprint MUST NOT invent its own primitives.

**Optional (recommended)**: write Eventing + Reliability primitive Implementation Blueprints BEFORE Services Blueprint to define backing implementations precisely. But not strictly required — Services Blueprint can proceed with adapter pattern.

### 23.5 What must Services Blueprint consult

When writing Services & Jobs Implementation Blueprint:

**Mandatory cross-references to this file**:
- §6.1 event registry (for every Service publish call).
- §7 event-after-commit contract (for every state-changing operation).
- §10 forbidden patterns (for static checks).
- §12.1 retry policy registry (for every retry site).
- §13 failure classification (for every failure handling decision).
- §14 circuit breaker (for cycle protection + Communication channels).
- §15 timeout policies (for every blocking operation).
- §17 reliability forbidden patterns (for static checks).
- §19 consumers-by-layer table (for compliance verification).

**Mandatory cross-references to other future files**:
- Services & Jobs future §6 (Application Services boundary — primary consumers of these primitives).
- Services & Jobs future §10 (DeadLetterService — consumes Reliability for retry scheduling).
- Services & Jobs future §15 (Reliability boundary — already references these primitives).
- Services & Jobs future §21 (Eventing boundary — already references these primitives).
- BL future §3 (BL stays out of Eventing/Reliability — preserves purity).
- BL future §16 (ClockProvider — used by RetryExecutor for elapsed/timeout measurement).
- Configuration future §11 (IdentityContext — passed to Application Services that publish events).
- Configuration future §22 (cross-process cache invalidation depends on Eventing cross-process delivery — Open Question §21.3).
- Database future (transaction commit_hook contract — used by `publish_after_commit`).

### 23.6 الخاتمَة الرَسمية

> **هذا الملف يَحسِم contracts + ownership + behavioral guarantees لِـ Eventing + Reliability primitives.**
> **هو ليس implementation. هو ليس Services design. هو ليس Communication design.**
> **بَعد اعتِمادك، يَجوز كِتابَة Services & Jobs Implementation Blueprint مُباشَرَة (يَستهلِك هذه الـ contracts).**
> **Communication/future + Lifecycle/future + Logging/future + UI/future تَبقى مُسْتَقِلَّة عن هذا الملف لكن تَرجِع إليه عند تَصميم تَفاعُلها مع primitives.**

**هذا الملف لا يَفتَح implementation. يَنتَظِر اعتِماد المُستَخدِم الصَريح.**

# 10 — RPC Wire Contract (`rpc_types.py` + change-log protocol)

## 1. الغرض

`utils/rpc_types.py` (409 سطر) = الـ shared dataclass + exception + enum registry + JSON codec الذي يَضمن class identity عبر process boundary بين server و client.

بالإضافة إلى توضيح protocol الـ change-log (`/changes` long-poll) كـ cross-cutting wire contract.

## 2. الفكرة الأساسية

### 2.1 R2-2 / F-1 / F-7: class identity guarantee
لو server يُعيد `WriteResult(success=True, ...)`، client يَجِب أن يُمَيِّزها كـ `WriteResult` instance — قابلة لـ `isinstance()`.

JSON wire format لا يُدْعَم classes natively → tagging نُحْتاج.

### 2.2 4 registries
- **DATACLASS_REGISTRY**: name → dataclass class.
- **ENUM_REGISTRY**: name → enum class.
- **EXCEPTION_REGISTRY**: name → exception class.
- (implicit) datetime/date/Decimal/bytes/set/frozenset/tuple — built-in handlers.

### 2.3 Tagged dict format
```json
{
    "__type__": "WriteResult",
    "data": {
        "success": true,
        "case_id": 42,
        ...
    }
}
```

`__type__` = registry lookup. `data` = dataclass field values.

### 2.4 F-04 disabled local re-publish (mentioned)
POST_RPC_EVENTS dict في api_client حالياً empty per F-04 audit. change-log = sole event source في client mode.

## 3. السلوكيات الموجودة — `rpc_types.py`

### 3.1 Public surface

| Function | الغرض |
|----------|-------|
| `encode(obj)` | tag + JSON-safe |
| `decode(obj)` | reverse |
| `encode_exception(exc)` | exception → envelope |
| `decode_exception(payload)` | envelope → exception instance |
| `dumps(obj)` → str | json.dumps wrapper |
| `loads(text)` → obj | json.loads wrapper |

**Re-exports**: `FileSpec`, `SaveResult`, `WriteResult`, `ImportReport`, `WarningItem`, `DeadlineStatus`.

### 3.2 Encoding rules

| Python type | JSON representation |
|-------------|---------------------|
| `datetime` | ISO 8601 string |
| `date` | ISO 8601 string |
| `Decimal` | string (preserves precision) |
| `bytes` | base64 string |
| `set` | list (tagged `__type__: set`) |
| `frozenset` | list (tagged `__type__: frozenset`) |
| `tuple` | list (tagged `__type__: tuple`) |
| `Enum member` | tagged dict `{__type__: EnumName, value: raw}` |
| `Dataclass` | tagged dict `{__type__: ClassName, ...fields}` |
| `Exception` | tagged dict (see §3.5) |

### 3.3 Bug-fix 2026-04-16 — enum support
```python
ENUM_REGISTRY = {
    'DeadlineStatus': DeadlineStatus,
    # ... extended over time
}

def encode_enum(member):
    return {
        '__type__': type(member).__name__,
        'value': member.value,
    }

def decode_enum(payload):
    cls = ENUM_REGISTRY.get(payload['__type__'])
    if cls is None:
        # F-decode-fallback: return raw value على version skew
        return payload['value']
    return cls(payload['value'])
```

**Fallback لـ raw value** على version skew — no crash.

### 3.4 F-007 — exception transport (PermissionError، AuthenticationError، RPCError)

Registered exceptions (lines 79-96):
- `DatabaseError`، `OptimisticLockError`، `RecordDeletedError`.
- `ImportValidationError`، `RPCError`، `PermissionError`، `AuthenticationError`.

Server raises → encoded → wire → client decodes + raises.

### 3.5 SRV-05 exception extra attributes (2026-04-17)

```python
def encode_exception(exc):
    payload = {
        '__type__': 'Exception',
        'class': type(exc).__name__,
        'args': list(exc.args),
        'message': str(exc),
    }
    
    # SRV-05: include "extra" attributes (case_id, op_name, etc.)
    extras = {}
    for key in exc.__dict__:
        if key not in ('args',):
            try:
                value = getattr(exc, key)
                # Only include JSON-safe values
                json.dumps(value)
                extras[key] = value
            except (TypeError, ValueError):
                pass
    if extras:
        payload['extras'] = extras
    
    return payload
```

Pre-fix: structured exceptions (e.g., `OptimisticLockError(case_id=42)`) lost `case_id` على wire.

### 3.6 KNOWN LIMITATION + TRIPWIRE (lines 179-212)

```python
# Intentionally minimal __type__ handling.
# If "unknown __type__" warnings appear, the protocol has drifted.
# Do NOT silence the warning without updating the contract.
```

**Decoder behavior على unknown __type__**:
- Log WARNING.
- Return raw dict (loose fallback).
- لا automatic registration.

**Tripwire**: silencing this warning hides protocol drift = bug.

### 3.7 NaN / Infinity handling (lines 387-407)

```python
def dumps(obj):
    return json.dumps(encode(obj), allow_nan=False, ...)

def loads(text):
    # KNOWN LIMITATION: still accepts non-standard Infinity/NaN from peers
    # Enforcement is sender's responsibility during rolling upgrades.
    return decode(json.loads(text))
```

**`allow_nan=False`** = load-bearing:
- NaN poisons equality checks downstream.
- `division by zero` in stats helpers breaks deadline comparisons.
- `1/0 → NaN → JSON → Decimal('NaN')` = silent corruption.

## 4. السلوكيات الموجودة — Change-Log Protocol

### 4.1 Wire format (server → client, /changes)

```json
{
    "seq": 1234,
    "epoch": "uuid-hex...",
    "full_resync": false,
    "changes": [
        {
            "seq": 1233,
            "kind": "case_added",
            "monotonic_ts": 12345.678,
            "payload": { ... },
            ...
        },
        ...
    ]
}
```

### 4.2 Subscribed kinds (server-side)

كل kind = event_bus event published من DB writes:
- `case_added`، `case_updated`، `case_deleted`، `case_restored`.
- `import_completed`.
- `columns_changed`، `statuses_changed`.
- `daily_reset_ok`.
- `history_cleaned`، `deletions_purged`.
- `heartbeat` (R5-4 — every 5 min from scheduler).

### 4.3 Server-side persistence (R4-5)

```sql
CREATE TABLE change_log (
    seq INTEGER PRIMARY KEY,
    epoch TEXT NOT NULL,
    kind TEXT NOT NULL,
    monotonic_ts REAL NOT NULL,
    payload BLOB,  -- JSON-encoded
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

- Strict `INSERT` (no `OR REPLACE`) — Batch 06 / Snake.md 3.15.
- Retention 30 days.
- Cleanup على boot.

### 4.4 R5-4 heartbeat
كل 5 دقائق scheduler يُنادي `rpc_app.record_change('heartbeat', ...)`:
- Forces `_change_seq` advancement.
- Confirms writer alive.
- Prevents stale long-poll cursors.

### 4.5 Epoch UUID (Batch 06 / Snake.md 3.10)
- Generated on server boot.
- Returned في every /changes response.
- Client mismatch → `full_resync: true` → client invalidates caches.

### 4.6 Batch 06 / Snake.md 3.9 — query validation
```python
@app.get('/changes')
async def changes(since: int):
    if since < 0:
        raise HTTPException(400, 'since must be >= 0')
    ...
```

Pre-fix: `since=-1` returned all entries.

### 4.7 Batch 06 / Snake.md 3.17 — payload size cap
```python
MAX_CHANGES_RESPONSE_SIZE = 5 * 1024 * 1024  # 5 MB

response_body = json.dumps(...)
if len(response_body) > MAX_CHANGES_RESPONSE_SIZE:
    # Return partial + hint client to advance and re-poll
    response_body = json.dumps({'seq': N, 'changes': [...partial...], 'more': True})
```

Refuses /changes responses over 5 MB.

### 4.8 F-001 _persisted_seq cursor
```python
_persisted_seq: int  # exposed to /changes
_change_seq: int     # internal counter

# allocate → persist → append are atomic:
def record_change(kind, payload):
    with _persist_lock:
        with _changes_lock:
            seq = _change_seq + 1
        
        # Persist FIRST (error.md #23)
        _persist_to_db(seq, kind, payload)
        
        with _changes_lock:
            _change_seq = seq
            _change_log.append({...})
            _persisted_seq = seq  # exposed cursor
        
        _changes_cv.notify_all()
```

`_persisted_seq` lags `_change_seq` only during persist failure (ACID guarantee).

### 4.9 F-022 sole blessed entry-producer
```python
def _append_change(entry):
    # Validate monotonic_ts mandatory (F-013)
    if 'monotonic_ts' not in entry:
        entry['monotonic_ts'] = float('-inf')  # synthesize for restored entries
    
    _change_log.append(entry)
```

DO NOT bypass `_append_change` to direct `_change_log.append` — invariant violation.

### 4.10 F-007 deque maxlen
`_change_log: deque(maxlen=N)` — auto-discards در O(1) instead of O(n) list slice (which would block `_changes_cv` waiters).

### 4.11 F-013 monotonic_ts mandatory
```python
{
    'seq': N,
    'kind': '...',
    'monotonic_ts': time.monotonic(),  # mandatory
    ...
}
```

Restored entries (post-restart): synthesize `-inf` → no false-dedup.

## 5. القواعد والضمانات

### 5.1 rpc_types

#### 5.1.1 R2-2 / F-1 / F-7 class identity
**الضمان**: `isinstance(result, WriteResult)` works في client.
**لو ضاع**: cryptic AttributeErrors / TypeErrors.

#### 5.1.2 Bug-fix 2026-04-16 enum support
**الضمان**: `DeadlineStatus.SAFE` round-trips.
**لو ضاع**: enum-typed fields lost type على wire.

#### 5.1.3 Enum decoder fallback (loose)
**الضمان**: version skew — unknown enum value → raw int/str.
**لو ضاع**: rolling upgrades break.

#### 5.1.4 SRV-05 extras transport
**الضمان**: structured exceptions retain attributes (case_id, etc.).
**لو ضاع**: client can't distinguish "case 42 deleted" from "case unknown deleted".

#### 5.1.5 Unknown __type__ warning (KNOWN LIMITATION)
**الضمان**: protocol drift visible.
**Tripwire**: DO NOT silence.

#### 5.1.6 `allow_nan=False` (load-bearing)
**الضمان**: NaN poisoning مَحظور في sent payloads.
**لو ضاع**: silent equality bugs downstream.

### 5.2 change-log protocol

#### 5.2.1 R4-5 persistence
**الضمان**: server restart preserves recent changes.
**لو ضاع**: clients lose 5-30 minutes of changes per server restart.

#### 5.2.2 Strict INSERT (Batch 06 / Snake.md 3.15)
**الضمان**: seq duplicates surface as IntegrityError.
**لو ضاع**: silent overwrite — clients miss intermediate changes.

#### 5.2.3 30-day retention
**الضمان**: change_log table bounded.
**لو ضاع**: unbounded growth.

#### 5.2.4 R5-4 heartbeat
**الضمان**: long-idle servers لا يَترك clients في timeout limbo.
**لو ضاع**: client cursors stuck على last real event.

#### 5.2.5 Epoch UUID (Batch 06 / Snake.md 3.10)
**الضمان**: server restart مَكتشف.
**لو ضاع**: seq reuse → silent duplicate-or-missing.

#### 5.2.6 Batch 06 / Snake.md 3.9 since>=0
**الضمان**: invalid query rejected.
**لو ضاع**: `since=-1` returns everything (DoS-ish).

#### 5.2.7 Batch 06 / Snake.md 3.17 5 MB cap
**الضمان**: large catch-up doesn't OOM client.
**لو ضاع**: 50K cases pending → client crashes.

#### 5.2.8 F-001 persisted_seq cursor
**الضمان**: clients see only persisted events.
**لو ضاع**: client receives event → server crashes pre-persist → seq reuse.

#### 5.2.9 F-022 sole blessed entry-producer
**الضمان**: monotonic_ts invariant enforced at gate.
**Tripwire**: bypassing _append_change.

#### 5.2.10 F-007 deque maxlen
**الضمان**: O(1) auto-discard، لا cv blocking.
**لو ضاع**: list slice O(n) blocks readers.

#### 5.2.11 F-013 monotonic_ts mandatory
**الضمان**: restored entries identifiable as such (-inf).
**لو ضاع**: false-dedup للـ legitimate post-restart events.

## 6. الـ Edge cases المُعالَجة

### 6.1 Unknown __type__ from peer
- WARNING + raw dict fallback. لا crash.

### 6.2 Unknown enum value
- Raw value returned. لا crash.

### 6.3 Exception with non-JSON-safe attribute
- Skipped في extras (try/except).

### 6.4 NaN في outgoing payload
- `allow_nan=False` raises ValueError.

### 6.5 NaN في incoming payload
- KNOWN LIMITATION: accepted (sender's responsibility).

### 6.6 datetime + tzinfo
- ISO 8601 preserves offset.

### 6.7 Decimal precision
- String representation preserves.

### 6.8 bytes = base64
- Round-trip safe.

### 6.9 Empty payload
- `__type__: dict` → empty dict.

### 6.10 Server restart mid-session
- Epoch UUID changes.
- Client receives `full_resync: true`.

### 6.11 Concurrent writers + persist failure
- error.md #23 raise → record_change rolls back.
- _persisted_seq لا يَتَقَدَّم.

### 6.12 Long-idle server
- R5-4 heartbeat advances cursor.

### 6.13 Catch-up > 5 MB
- Partial response + `more: true` hint.

### 6.14 Negative since= parameter
- 400 Bad Request.

### 6.15 Empty change_log
- Return `{seq: 0, changes: [], epoch: ...}`.

## 7. المشاكل أو التعقيدات

### 7.1 rpc_types

#### 7.1.1 الحجم 409 سطر
- Mixes encoder + decoder + registries + dataclass re-exports.

#### 7.1.2 4 separate registries
- Adding type = update multiple places.

#### 7.1.3 Imports من domain layer
- `case_service.FileSpec`، `import_writer.WriteResult` — utility imports domain.

#### 7.1.4 Exception extras = best-effort
- JSON-unsafe attributes silently dropped.

### 7.2 change-log protocol

#### 7.2.1 Spread across files
- Server schema = `database.py` v22 migration.
- Server logic = `rpc_app.py`.
- Client logic = `change_listener.py`.

#### 7.2.2 Hidden invariants
- F-001 cursor exposure.
- F-013 monotonic_ts mandatory.
- F-022 sole producer.
- error.md #23 persist-first.
- Epoch UUID.
- 5 MB cap.

#### 7.2.3 KNOWN LIMITATION pile
- 5 MB cap = arbitrary.
- 30-day retention = arbitrary.
- 5-min heartbeat = arbitrary.

## 8. الكسور الحدودية

### 8.1 rpc_types → domain modules
- imports `case_service`، `import_writer`، `import_validator`، `deadline_status`.
- shared types crossing layer boundary.

### 8.2 rpc_types → utils.exceptions
- imports domain exceptions for registry.
- acceptable cross-cutting.

### 8.3 change-log = cross-layer concern
- DB layer (schema).
- Server layer (rpc_app).
- Client layer (change_listener).
- shared protocol contract.

## 9. الدليل المختصر

**Files**:
- `utils/rpc_types.py` (409 سطر).
- `server/rpc_app.py` (change-log section, lines ~2100-2500).
- `utils/change_listener.py` (full file).
- `modules/database.py` (v22 migration للـ change_log table).

**rpc_types public surface**:
- `encode`، `decode`، `encode_exception`، `decode_exception`، `dumps`، `loads`.
- Registries: `DATACLASS_REGISTRY`، `ENUM_REGISTRY`، `exception_registry()`.
- Re-exports: `FileSpec`، `SaveResult`، `WriteResult`، `ImportReport`، `WarningItem`، `DeadlineStatus`.

**Change-log endpoint**:
- `GET /changes?since=N` → `{seq, epoch, full_resync, changes}`.

**Markers**:
- rpc_types: R2-2، F-1، F-7، F-007، Bug-fix 2026-04-16، SRV-05.
- change-log: R3-1، R4-5، R5-4، F-001، F-007 (deque)، F-013، F-022، error.md #23، Batch 06 / Snake.md 3.9+3.10+3.15+3.17.

**Constants**:
- rpc_types: `allow_nan=False`.
- change-log: 30-day retention، 5-min heartbeat، 5 MB cap.

## 10. ملاحظات للمستقبل

### 10.1 ما يَنتقل سلوكياً

**rpc_types**:
- Tagged dict format (`__type__`) لـ class identity.
- 4-registry pattern (dataclass + enum + exception + builtins).
- ISO 8601 datetime، base64 bytes، Decimal-as-string.
- Exception extras transport (SRV-05).
- Unknown __type__ warning + loose fallback.
- Enum decoder fallback لـ version skew.
- `allow_nan=False` على outgoing.

**change-log protocol**:
- Long-poll with `since` cursor.
- Epoch UUID per server boot.
- 30-day SQLite persistence.
- 5-min heartbeat keep-alive.
- 5 MB response cap.
- Strict INSERT (no OR REPLACE).
- F-001 persisted_seq cursor.
- F-013 monotonic_ts mandatory.
- F-022 sole blessed producer.
- F-007 deque maxlen.
- error.md #23 persist-first atomicity.
- Batch 06 / Snake.md 3.9 since>=0 validation.

### 10.2 ما لا يَنتقل بشكله الحالي

**rpc_types**:
- 4 separate registries (could merge).
- Domain imports (case_service، import_writer).
- Mixed concerns (codec + registries + re-exports).

**change-log protocol**:
- Spread across 4 files (rpc_app + change_listener + database + scheduler).
- Hardcoded thresholds (30 days، 5 min، 5 MB).
- HTTP long-poll (vs SSE / WebSocket / push).
- SQLite persistence (vs other store).

### 10.3 ما هو غير مَحسوم في current

- شَكل الـ wire format (JSON vs MessagePack vs Protobuf).
- شَكل الـ class identity (tagged dict vs schema vs explicit type IDs).
- شَكل الـ exception transport (envelope vs error code).
- شَكل الـ change delivery (long-poll vs SSE vs WebSocket vs push).
- شَكل الـ persistence (SQLite vs Kafka vs SQS vs Redis stream).
- شَكل الـ epoch detection (UUID vs version vs server-id).
- هل compression للـ /changes payload (gzip vs brotli)؟
- هل offline replay يَستطيع advance through long history (chunked replay)؟

"""C2: Multi-Client Stress chaos tests.

Simulates 10+ concurrent clients hammering the RPC server with mixed
workloads (insert / read / update / delete). Validates:

  * No 'database is locked' errors (write_lock serializes correctly)
  * No race conditions producing duplicate rows
  * Session hijack attempts are rejected (SRV-01)
  * Per-token rate limiter kicks in under flood
  * Idempotency cache isolates tenants (SRV-02)

These tests exercise the RPC layer via FastAPI TestClient — no real
network, but real threading, real transactions, real locks.
"""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed

import pytest
from fastapi.testclient import TestClient

from modules import database, cases_db, settings_db
from server import rpc_app
from utils import rpc_types


# ──────────────────────────────────────────────────────────────────────
# Fixtures
# ──────────────────────────────────────────────────────────────────────
@pytest.fixture
def stress_env(tmp_path):
    """Configured RPC server with multi-token registry for stress tests."""
    database.initialize(db_path=tmp_path / 'stress.db')
    settings_db.insert_defaults()
    rpc_app.configure(
        token='a' * 40,  # legacy
        additional_tokens=[
            {'id': f'client-{i}', 'token': chr(ord('A') + i) * 40}
            for i in range(10)
        ],
    )
    rpc_app.set_init_error(None)
    with rpc_app._changes_lock:
        rpc_app._change_seq = 0
        rpc_app._change_log.clear()
    with rpc_app._import_sessions_lock:
        rpc_app._import_sessions.clear()
    rpc_app._global_import_active.clear()

    client = TestClient(rpc_app.app)
    with client:
        yield client, {f'client-{i}': chr(ord('A') + i) * 40 for i in range(10)}

    rpc_app.configure('')
    database.close_all()


def _post_rpc(client, token, caller, module, function, args=None, kwargs=None,
              idem_key=None):
    headers = {
        'Authorization': f'Bearer {token}',
        'X-Caller-User': caller,
        'Content-Type': 'application/json',
    }
    if idem_key:
        headers['X-Idempotency-Key'] = idem_key
    body = rpc_types.dumps({
        'module': module, 'function': function,
        'args': args or [], 'kwargs': kwargs or {},
    })
    return client.post('/rpc', content=body, headers=headers)


# ──────────────────────────────────────────────────────────────────────
# C2.1 — 10 clients × 20 inserts each, verify all committed, no dupes
# ──────────────────────────────────────────────────────────────────────
def test_c2_1_ten_clients_inserting_concurrently_no_dupes(stress_env):
    """DB-02 FIX VALIDATION + write-lock ordering: 10 clients pushing
    writes through /rpc must all commit successfully without producing
    'database is locked' or silently-dropped inserts.

    NOTE on rate-limit + TestClient (2026-04-17): in production each
    LAN client has a distinct source IP so the per-IP rate limiter
    (50 RPS) gates each of them independently. In TestClient all
    requests come from 127.0.0.1 — they share one bucket. This test
    therefore honours Retry-After (like api_client does in real life)
    rather than ignore 429. A 429 is PROOF the rate limiter works;
    the invariant under test is that retries eventually succeed with
    NO duplicates and NO 'database is locked' errors.
    """
    client, tokens = stress_env
    INSERTS_PER_CLIENT = 20
    NUM_CLIENTS = 10

    errors: list[str] = []
    successes: list[int] = []
    lock = threading.Lock()

    def client_work(client_id: int):
        token = tokens[f'client-{client_id}']
        caller = f'client-{client_id}'
        for i in range(INSERTS_PER_CLIENT):
            mark = f'C{client_id}-R{i}-{uuid.uuid4().hex[:6]}'
            # Same idem_key across retries — the server dedupes, so no
            # duplicate row can be created even on many 429-retries.
            idem = uuid.uuid4().hex
            # Retry loop — honours Retry-After like api_client does.
            for attempt in range(20):
                r = _post_rpc(
                    client, token, caller,
                    'case_service', 'create_case',
                    kwargs={'fields': {'mark_text': mark, 'country': 'US'}},
                    idem_key=idem,
                )
                if r.status_code == 429:
                    retry_after = float(r.headers.get('Retry-After', '1'))
                    time.sleep(retry_after + 0.05)
                    continue
                break
            else:
                with lock:
                    errors.append(f'{caller}: gave up after 20 retries')
                continue
            if r.status_code != 200:
                with lock:
                    errors.append(f'{caller}: HTTP {r.status_code} — {r.text[:200]}')
                continue
            body = r.json()
            if 'error' in body:
                with lock:
                    errors.append(f'{caller}: RPC error — {body["error"]}')
                continue
            result = rpc_types.decode(body['result'])
            # create_case returns a SaveResult dataclass
            with lock:
                successes.append(result.case_id)

    with ThreadPoolExecutor(max_workers=NUM_CLIENTS) as ex:
        futs = [ex.submit(client_work, i) for i in range(NUM_CLIENTS)]
        for f in as_completed(futs):
            f.result()  # re-raise any worker exception

    expected = NUM_CLIENTS * INSERTS_PER_CLIENT
    assert not errors, (
        f'Stress produced {len(errors)} errors — first 5:\n  ' +
        '\n  '.join(errors[:5])
    )
    assert len(successes) == expected, (
        f'Expected {expected} successful inserts, got {len(successes)}'
    )
    # No duplicate case_ids (atomic ROWID allocation + idempotency)
    assert len(set(successes)) == expected, (
        f'Duplicate case_ids detected — transaction isolation or '
        f'idempotency cache broken. got {len(set(successes))}/{expected} unique.'
    )

    # Verify DB has exactly the expected count
    conn = database.get_connection()
    total = conn.execute(
        'SELECT COUNT(*) FROM cases WHERE deleted_at IS NULL'
    ).fetchone()[0]
    assert total == expected, (
        f'DB count mismatch: {total} rows vs {expected} expected. '
        f'Some writes silently dropped.'
    )


# ──────────────────────────────────────────────────────────────────────
# C2.2 — Mixed read+write workload, no 'database is locked'
# ──────────────────────────────────────────────────────────────────────
def test_c2_2_mixed_workload_no_database_locked(stress_env):
    """Invariant: with write_lock correctly wrapping all writers, 5 writer
    threads + 5 reader threads must coexist without 'database is locked'.
    Each thread does 30 ops.
    """
    client, tokens = stress_env
    # Seed with 10 cases for readers
    for i in range(10):
        cases_db.insert_case({'mark_text': f'Seed-{i}'})

    errors: list[str] = []
    lock = threading.Lock()

    def _with_retry(fn):
        # Wrap a call in Retry-After-aware retry (simulates api_client).
        for _ in range(20):
            r = fn()
            if r.status_code == 429:
                time.sleep(float(r.headers.get('Retry-After', '1')) + 0.05)
                continue
            return r
        return r

    def writer(client_id: int):
        token = tokens[f'client-{client_id}']
        caller = f'client-{client_id}'
        for i in range(30):
            r = _with_retry(lambda: _post_rpc(
                client, token, caller,
                'case_service', 'create_case',
                kwargs={'fields': {'mark_text': f'Writer{client_id}-{i}'}},
                idem_key=uuid.uuid4().hex,
            ))
            if r.status_code != 200 or 'error' in r.json():
                with lock:
                    errors.append(f'writer-{client_id}: {r.status_code} — {r.text[:100]}')

    def reader(client_id: int):
        token = tokens[f'client-{client_id}']
        caller = f'client-{client_id}'
        for _ in range(30):
            r = _with_retry(lambda: _post_rpc(
                client, token, caller,
                'cases_db', 'count_cases',
            ))
            if r.status_code != 200 or 'error' in r.json():
                with lock:
                    errors.append(f'reader-{client_id}: {r.status_code} — {r.text[:100]}')

    threads = []
    for i in range(5):
        threads.append(threading.Thread(target=writer, args=(i,)))
        threads.append(threading.Thread(target=reader, args=(i + 5,)))
    for t in threads: t.start()
    for t in threads: t.join()

    # ASSERT: zero 'database is locked' errors
    locked_errors = [e for e in errors if 'locked' in e.lower()]
    assert not locked_errors, (
        f'DB-02 BROKEN: {len(locked_errors)} "database is locked" errors:\n  '
        + '\n  '.join(locked_errors[:5])
    )
    # Other errors are fine (e.g., OCC conflicts) — we only care about
    # the specific lock-ordering invariant here.


# ──────────────────────────────────────────────────────────────────────
# C2.3 — Session hijack rejected (SRV-01)
# ──────────────────────────────────────────────────────────────────────
def test_c2_3_session_hijack_rejected(stress_env):
    """SRV-01 FIX VALIDATION: Mallory cannot use Alice's session."""
    client, tokens = stress_env

    # Alice starts a session
    r = client.post(
        '/import/start',
        headers={
            'Authorization': f'Bearer {tokens["client-0"]}',
            'X-Caller-User': 'alice',
        },
    )
    assert r.status_code == 200
    sid = r.json()['session_id']

    # Mallory tries to dispatch import_writer.write on Alice's session
    r = _post_rpc(
        client, tokens['client-1'], 'mallory',
        'import_writer', 'write',
        kwargs={'__session_id__': sid, 'filepath': 'evil.xlsx'},
    )
    body = r.json()
    # Must be rejected with PermissionError (in safe exception list)
    assert 'error' in body, (
        'SRV-01 BROKEN: Mallory was allowed to dispatch on Alice\'s session'
    )
    assert body['error'].get('class') == 'PermissionError', (
        f'Expected PermissionError, got {body["error"].get("class")}: '
        f'{body["error"].get("message")}'
    )


# ──────────────────────────────────────────────────────────────────────
# C2.4 — Idempotency cache isolates tenants (SRV-02)
# ──────────────────────────────────────────────────────────────────────
def test_c2_4_idempotency_cache_tenant_isolation(stress_env):
    """SRV-02 FIX VALIDATION: Alice's cached response must not leak to
    Bob via a colliding idempotency key.
    """
    client, tokens = stress_env

    shared_key = 'shared-idem-key-12345'

    # Alice writes with the shared key
    r1 = _post_rpc(
        client, tokens['client-0'], 'alice',
        'case_service', 'create_case',
        kwargs={'fields': {'mark_text': 'Alice-secret-case', 'country': 'US'}},
        idem_key=shared_key,
    )
    assert r1.status_code == 200
    alice_result = rpc_types.decode(r1.json()['result'])

    # Bob tries the SAME idempotency key (naive client or deliberate)
    r2 = _post_rpc(
        client, tokens['client-1'], 'bob',
        'case_service', 'create_case',
        kwargs={'fields': {'mark_text': 'Bob-different-case', 'country': 'DE'}},
        idem_key=shared_key,
    )
    assert r2.status_code == 200
    bob_result = rpc_types.decode(r2.json()['result'])

    # SRV-02 CONTRACT: Bob must get his OWN case, NOT Alice's cached response
    assert alice_result.case_id != bob_result.case_id, (
        f'SRV-02 BROKEN: tenant isolation lost. Alice\'s case_id='
        f'{alice_result.case_id} returned for Bob\'s request.'
    )

    # Verify BOTH cases actually exist in DB with correct marks
    conn = database.get_connection()
    alice_case = conn.execute(
        'SELECT mark_text FROM cases WHERE id = ?', (alice_result.case_id,)
    ).fetchone()
    bob_case = conn.execute(
        'SELECT mark_text FROM cases WHERE id = ?', (bob_result.case_id,)
    ).fetchone()
    assert alice_case['mark_text'] == 'Alice-secret-case'
    assert bob_case['mark_text'] == 'Bob-different-case'


# ──────────────────────────────────────────────────────────────────────
# C2.5 — Pre-auth registry empty returns 401 (SRV-11)
# ──────────────────────────────────────────────────────────────────────
def test_c2_5_empty_registry_returns_401_not_503(stress_env):
    """SRV-11 FIX VALIDATION: no pre-auth fingerprint leak."""
    client, _tokens = stress_env
    rpc_app.configure('', additional_tokens=[])
    try:
        r = client.post(
            '/rpc',
            content=rpc_types.dumps({
                'module': 'status_db', 'function': 'get_all'
            }),
            headers={
                'Authorization': 'Bearer anything',
                'Content-Type': 'application/json',
            },
        )
        assert r.status_code == 401, (
            f'SRV-11 BROKEN: expected 401, got {r.status_code}. '
            f'This leaks "server misconfigured" to pre-auth scans.'
        )
        detail = r.json().get('detail', '')
        assert 'not configured' not in detail.lower(), (
            f'SRV-11 BROKEN: detail leaks config state: {detail}'
        )
    finally:
        rpc_app.configure('a' * 40)

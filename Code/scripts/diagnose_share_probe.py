"""Diagnostic script — what actually happens when we probe the share.

Run this on the CLIENT machine (where Test Connection is failing):

    # From the Trademark dir:
    .venv\\Scripts\\python.exe scripts\\diagnose_share_probe.py "\\\\BRAI29\\TMFiles\\_staging"

It reproduces each step of ``probe_share_access_classified`` against the
real UNC path and prints:
  * type(exc)
  * repr(exc)
  * winerror (if present)
  * errno (if present)
  * str(exc)
  * elapsed time per step
  * final classification that the probe WOULD produce

Use this output to decide the correct patch. No production code paths
are modified. No retries, no background threads — everything runs on
the main thread so any exception surfaces immediately.

IMPORTANT: this script does NOT call ``probe_share_access_classified``
directly — it runs the same primitives (``Path.stat()``, ``Path.exists()``,
``_is_unc_auth_error``) on the main thread so Python's GIL + the probe's
worker-thread isolation cannot hide the underlying exception. If the
production probe's ``Path.exists()`` is silently swallowing the
authentication OSError (Python 3.12+ changed the contract), we will see
that here.
"""

from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path


def _describe_exception(exc: BaseException) -> str:
    """Render every diagnostic attribute Python + Windows expose."""
    lines = []
    lines.append(f'  type      : {type(exc).__name__}')
    lines.append(f'  module    : {type(exc).__module__}')
    lines.append(f'  repr      : {exc!r}')
    lines.append(f'  str       : {exc}')
    lines.append(f'  errno     : {getattr(exc, "errno", None)!r}')
    lines.append(f'  winerror  : {getattr(exc, "winerror", None)!r}')
    lines.append(f'  strerror  : {getattr(exc, "strerror", None)!r}')
    lines.append(f'  filename  : {getattr(exc, "filename", None)!r}')
    # MRO so we know what isinstance checks would match.
    mro = [c.__name__ for c in type(exc).__mro__]
    lines.append(f'  MRO       : {" -> ".join(mro[:6])}')
    return '\n'.join(lines)


def _run_step(label: str, fn):
    """Run a probe step, print outcome + timing + full exception detail."""
    print(f'\n---{label}---')
    t0 = time.monotonic()
    try:
        result = fn()
        elapsed = time.monotonic() - t0
        print(f'  -> returned {result!r}  [{elapsed:.2f}s]')
        return ('ok', result)
    except BaseException as exc:
        elapsed = time.monotonic() - t0
        print(f'  -> RAISED after [{elapsed:.2f}s]:')
        print(_describe_exception(exc))
        return ('raised', exc)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print('Usage: python diagnose_share_probe.py <UNC_PATH>')
        print('Example: python diagnose_share_probe.py "\\\\BRAI29\\TMFiles\\_staging"')
        return 2

    target = argv[1]
    target_p = Path(target)
    parent_p = target_p.parent

    print(f'Target subfolder: {target_p}')
    print(f'Parent share    : {parent_p}')
    print(f'Python version  : {sys.version}')
    print(f'Platform        : {sys.platform}')

    # ── Step 1: Path.exists() on parent share ──
    # This is what probe_share_access (phase 1) actually calls through
    # ``_path_exists``. On Python 3.12+ this swallows OSError internally
    # and returns False — so an auth rejection would appear as
    # "share not found" in the production probe.
    _run_step(
        'Step 1: parent_p.exists()  (what phase 1 calls)',
        lambda: parent_p.exists(),
    )

    # ── Step 2: Path.stat() on parent share ──
    # Unlike .exists(), .stat() RAISES on any OSError — so we can see the
    # actual auth / network error the OS is producing.
    _run_step(
        'Step 2: parent_p.stat()    (RAISES on error — shows the real exception)',
        lambda: parent_p.stat(),
    )

    # ── Step 3: run _is_unc_auth_error on the Step 2 exception ──
    # If Step 2 raised, check how our detector classifies it.
    print('\n---Step 3: _is_unc_auth_error classification---')
    try:
        parent_p.stat()
        print('  -> .stat() returned successfully — no auth error to classify.')
    except BaseException as exc:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
            from utils.upload_staging import (
                _is_unc_auth_error,
                _UNC_AUTH_WINERRORS,
            )
        except Exception as import_exc:
            print(f'  -> could not import _is_unc_auth_error: {import_exc}')
            return 1

        is_auth = _is_unc_auth_error(exc)
        winerror = getattr(exc, 'winerror', None)
        print(f'  _is_unc_auth_error(exc)     = {is_auth}')
        print(f'  winerror                    = {winerror!r}')
        print(f'  winerror in _UNC_AUTH list? = '
              f'{isinstance(winerror, int) and winerror in _UNC_AUTH_WINERRORS}')
        text = str(exc).lower()
        print(f'  text fallback matched?      = '
              f'{"user name or password is incorrect" in text or "network password is not correct" in text or "logon failure" in text}')
        print(f'  current _UNC_AUTH_WINERRORS = {sorted(_UNC_AUTH_WINERRORS)}')

    # ── Step 4: Path.exists() on target subfolder ──
    _run_step(
        'Step 4: target_p.exists()  (phase 2)',
        lambda: target_p.exists(),
    )

    # ── Step 5: Path.stat() on target subfolder ──
    _run_step(
        'Step 5: target_p.stat()    (phase 2 raw)',
        lambda: target_p.stat(),
    )

    # ── Step 6: Run the real probe_share_access_classified ──
    # Shows what the production code actually produces given the current
    # behaviour of Steps 1-5.
    print('\n---Step 6: actual probe_share_access_classified---')
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from utils.upload_staging import probe_share_access_classified
    except Exception as import_exc:
        print(f'  -> import failed: {import_exc}')
        return 1

    t0 = time.monotonic()
    result = probe_share_access_classified(target, timeout=5.0)
    elapsed = time.monotonic() - t0
    print(f'  status          = {result.status.value}')
    print(f'  ok              = {result.ok}')
    print(f'  user_message    = {result.user_message[:120]}...')
    print(f'  technical_detail= {result.technical_detail[:200]}')
    print(f'  elapsed         = {elapsed:.2f}s')

    print('\n=======================================================')
    print('SUMMARY - compare Step 2 (raw exception) vs Step 6 (classified).')
    print('If Step 2 shows a credentials-rejection exception but Step 6')
    print('produced NETWORK_UNREACHABLE, the timeout is masking the auth')
    print('error - the 5 s budget is ending before the SMB stack surfaces')
    print('the WinError.')
    print('=======================================================')
    return 0


if __name__ == '__main__':
    try:
        rc = main(sys.argv)
    except BaseException:
        traceback.print_exc()
        rc = 1
    sys.exit(rc)

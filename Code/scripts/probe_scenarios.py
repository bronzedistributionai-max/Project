"""Run the probe primitives against several KNOWN scenarios so we can
calibrate the exception-type catalogue our production classifier needs
to recognise.

This does NOT touch real creds / network config — only READ-ONLY probes
against fabricated UNCs chosen to trigger specific OS responses:

  * nonexistent-server: "\\\\nonexistent-host-abc123.local\\share"
       -> should surface a DNS / network error
  * nonexistent-share-on-real-server: "\\\\BRAI29\\ShareThatDoesNotExist"
       -> should surface SHARE_NOT_FOUND-style error (WinError 67 or 53)
  * nonexistent-subfolder-in-real-share: "\\\\BRAI29\\TMFiles\\definitely_not_there_42"
       -> should surface FileNotFound (WinError 2 / 3)

No state mutation. Safe to re-run.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path


def describe_exc(exc):
    return {
        'type': type(exc).__name__,
        'mro': [c.__name__ for c in type(exc).__mro__[:5]],
        'errno': getattr(exc, 'errno', None),
        'winerror': getattr(exc, 'winerror', None),
        'strerror': getattr(exc, 'strerror', None),
        'str': str(exc),
    }


def probe(label, path):
    print(f'\n--- {label}: {path} ---')
    p = Path(path)
    t0 = time.monotonic()
    try:
        result = p.exists()
        elapsed = time.monotonic() - t0
        print(f'  exists() -> {result!r}  [{elapsed:.2f}s]')
    except Exception as exc:
        elapsed = time.monotonic() - t0
        print(f'  exists() RAISED [{elapsed:.2f}s]: {describe_exc(exc)}')

    t0 = time.monotonic()
    try:
        result = p.stat()
        elapsed = time.monotonic() - t0
        print(f'  stat()   -> stat ok  [{elapsed:.2f}s]')
    except Exception as exc:
        elapsed = time.monotonic() - t0
        print(f'  stat()   RAISED [{elapsed:.2f}s]: {describe_exc(exc)}')


def main():
    probe('nonexistent DNS', r'\\nonexistent-host-abc123.local\share')
    probe('real server, fake share', r'\\BRAI29\ShareThatDoesNotExist')
    probe('real server, real share, fake subfolder',
          r'\\BRAI29\TMFiles\definitely_not_there_42')
    probe('real server, real share, real subfolder (control)',
          r'\\BRAI29\TMFiles\_staging')


if __name__ == '__main__':
    main()

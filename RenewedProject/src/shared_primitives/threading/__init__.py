"""Threading supporting Protocols (cross-thread + cancellation + progress).

Per `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md §22.11` (amendments 1-3):
- ``MainThreadDispatcher`` Protocol — UI compose owns Qt-specific concrete.
- ``CancelToken`` Protocol — Services & Jobs WorkerPool owns concrete.
- ``ProgressCallback`` Protocol + ``ProgressUpdate`` typed dataclass — Services
  produces; UI marshals via ``MainThreadDispatcher``.

These are ALL Protocol-only adjuncts to Eventing + Reliability primitives.
NO PyQt imports allowed inside this package (UI layer implements concretes
at Phase 8 composition root).
"""

from __future__ import annotations

from shared_primitives.threading.cancel_token import CancelToken, NoOpCancelToken
from shared_primitives.threading.main_thread_dispatcher import (
    MainThreadDispatcher,
    NoOpMainThreadDispatcher,
)
from shared_primitives.threading.progress_callback import (
    ProgressCallback,
    ProgressUpdate,
)

__all__ = [
    'CancelToken',
    'MainThreadDispatcher',
    'NoOpCancelToken',
    'NoOpMainThreadDispatcher',
    'ProgressCallback',
    'ProgressUpdate',
]

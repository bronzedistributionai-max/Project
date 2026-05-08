"""Cache invalidation: ``GenerationCounter`` + ``PostWriteHook`` + ``CacheInvalidator``.

Per Configuration Blueprint §16 (single-process invalidation).

Cross-process invalidation is BLOCKED until Communication SSE bridging
in Phase 7 (per Blueprint §16.6-§16.8).
"""

from __future__ import annotations

from configuration.cache.generation_counter import GenerationCounter
from configuration.cache.invalidator import CacheInvalidator
from configuration.cache.post_write_hook import PostWriteHook

__all__ = [
    'CacheInvalidator',
    'GenerationCounter',
    'PostWriteHook',
]

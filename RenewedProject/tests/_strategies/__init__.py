"""Hypothesis property-based testing strategies (selective use).

Source: `decisions/baseline/I21_hypothesis.md` line 14:
    "Strategies location: `tests/_strategies/`".

Selective use ONLY (per I21 lines 28-37):
- Path/name validation (File Safety contract).
- Retry policies (backoff + jitter calculations).
- Timeout calculations (deadline arithmetic).
- Event payload validation (Pydantic models).
- Idempotency keys (hash + uniqueness).
- Failure classification (16-value enum mapping).
- Date/time/correlation IDs (format + parsing).
- JSONB structural validation.

NOT used (per I21 lines 41-44):
- Unit tests (single behavior).
- Integration tests (pytest fixtures sufficient).
- Smoke tests.
- UI rendering tests.

Phase 0 placeholder. Strategies implemented in phases consuming them
(e.g., Phase 1 retry strategies, Phase 5 BL date strategies, etc.).
"""

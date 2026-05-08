"""Hypothesis strategies for shared_primitives types.

Per `decisions/baseline/I21_hypothesis.md` + Phase 1 §29 of decisions log.
"""

from __future__ import annotations

from hypothesis import strategies as st

from shared_primitives.correlation import (
    generate_correlation_id,
    generate_event_id,
    generate_job_id,
    generate_request_id,
)
from shared_primitives.reliability import NAMED_RETRY_POLICIES, FailureCategory


def uuid4_hex_strategy() -> st.SearchStrategy[str]:
    """Strategy producing UUID4 hex strings (32 lowercase hex chars).

    Used to validate ID generators + envelope round-tripping.
    """
    return st.uuids(version=4).map(lambda u: u.hex)


def correlation_id_strategy() -> st.SearchStrategy[str]:
    """Strategy producing correlation_ids via the production generator."""
    return st.builds(generate_correlation_id)


def event_id_strategy() -> st.SearchStrategy[str]:
    """Strategy producing event_ids via the production generator."""
    return st.builds(generate_event_id)


def request_id_strategy() -> st.SearchStrategy[str]:
    """Strategy producing request_ids via the production generator."""
    return st.builds(generate_request_id)


def job_id_strategy() -> st.SearchStrategy[str]:
    """Strategy producing job_ids via the production generator."""
    return st.builds(generate_job_id)


def failure_category_strategy() -> st.SearchStrategy[FailureCategory]:
    """Strategy producing any of the 16 ``FailureCategory`` values."""
    return st.sampled_from(list(FailureCategory))


def retry_policy_name_strategy() -> st.SearchStrategy[str]:
    """Strategy producing one of the 11 first-impl retry policy names."""
    return st.sampled_from([p.name for p in NAMED_RETRY_POLICIES])

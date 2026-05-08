"""utils/sample_data.py
============================================================================
Patch 1 (#19): 10 demo trademark cases for the onboarding wizard.

Every mark_text starts with "DEMO_" so users can filter or delete them
easily once they are done exploring. The deadlines are relative to the
app launch date so the sample covers all four status colours
(safe / warning / danger / expired) plus the N/A path.

The public entry point is ``load_sample_cases()``. It is tolerant of
errors — a single failing insert does not abort the rest — so a partial
schema or a non-standard column layout still gets most of the rows in.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

logger = logging.getLogger(__name__)


def _d(days: int) -> str:
    """ISO date N days from today (positive = future)."""
    return (date.today() + timedelta(days=days)).isoformat()


def _sample_cases() -> list[dict]:
    """Built lazily so today's date is used when the wizard actually runs."""
    return [
        # Safe (> 90 days out)
        {'mark_text': 'DEMO_APPLE',  'country': 'UAE', 'exp_date': _d(365)},
        {'mark_text': 'DEMO_ORANGE', 'country': 'KSA', 'exp_date': _d(300)},
        {'mark_text': 'DEMO_MANGO',  'country': 'QAT', 'exp_date': _d(200)},
        # Warning (30-90 days)
        {'mark_text': 'DEMO_LEMON',  'country': 'UAE', 'exp_date': _d(80)},
        {'mark_text': 'DEMO_PEACH',  'country': 'OMN', 'exp_date': _d(45)},
        # Danger (< 30 days)
        {'mark_text': 'DEMO_GRAPE',  'country': 'BHR', 'exp_date': _d(20)},
        {'mark_text': 'DEMO_BERRY',  'country': 'JOR', 'exp_date': _d(7)},
        # Expired
        {'mark_text': 'DEMO_OLIVE',  'country': 'LBN', 'exp_date': _d(-15)},
        # No deadline (N/A)
        {'mark_text': 'DEMO_CHERRY', 'country': 'EGY',
         'exp_date': None, 'exp_date_is_na': 1},
        # Long-horizon — exercises the "safe > 1 year" ordering.
        {'mark_text': 'DEMO_MELON',  'country': 'MAR', 'exp_date': _d(1000)},
    ]


SAMPLE_COUNT = 10


def load_sample_cases() -> int:
    """Insert the demo cases into the database.

    Returns the number of rows successfully inserted. Errors from
    individual rows are logged but do not abort the rest — a partial
    install is still valuable for onboarding.

    Batch 07 / Snake.md 6.16: publishes ``SAMPLE_DATA_LOADED`` after
    a successful insert so future subscribers (e.g. a scheduler
    smoke-test path) can exercise their code against the demo data.
    Non-breaking for current subscribers (none today) — the event is
    opt-in.
    """
    from modules import cases_db
    inserted = 0
    for case in _sample_cases():
        try:
            cases_db.insert_case(dict(case))
            inserted += 1
        except Exception as exc:
            logger.warning(
                'load_sample_cases: skipped %s — %s',
                case.get('mark_text'), exc,
            )
    logger.info('load_sample_cases: inserted %d/%d demo cases',
                inserted, SAMPLE_COUNT)
    if inserted:
        try:
            from utils import event_bus
            from utils.setting_keys import Events
            event_bus.publish(
                Events.SAMPLE_DATA_LOADED,
                {'count': inserted, 'total': SAMPLE_COUNT},
            )
        except Exception as exc:
            # Publish is best-effort — a missing event_bus root (tests
            # running without a QApplication) must not fail the
            # onboarding wizard.
            logger.debug('load_sample_cases: SAMPLE_DATA_LOADED publish skipped: %s', exc)
    return inserted

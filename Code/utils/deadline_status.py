import logging
from enum import Enum

_logger = logging.getLogger(__name__)

# CLI-07 FIX (2026-04-17): deduplicated warning set for inconsistent deadline
# state. Without dedup, every UI refresh + every scheduler cycle would spam
# the log with one warning per inconsistent case. The set is bounded by the
# number of distinct inconsistent (days, is_na) pairs seen this session;
# in practice <100 even for a corrupt DB. Cleared on process restart.
_INCONSISTENCY_SEEN: set[tuple[int, bool]] = set()
_INCONSISTENCY_SEEN_MAX = 1000  # safety cap against pathological flood


class DeadlineStatus(Enum):
    """Deadline status values for a trademark case.

    Used as dict keys in colors.py and as values in the case dict from cases_db.

    ⚠️ Member names (NA, EXPIRED, DANGER, WARNING, SAFE) must match
    the ColorKeys constant names in setting_keys.py exactly.
    """
    NA = 'na'
    EXPIRED = 'expired'
    DANGER = 'danger'
    WARNING = 'warning'
    SAFE = 'safe'


def classify(days: int | None, is_na: bool,
             danger_threshold: int, alert_threshold: int) -> DeadlineStatus:
    """Classifies a case into one of the DeadlineStatus states based on days remaining and thresholds.

    Check order is mandatory:
        1. NA       → is_na == True (regardless of days)
        2. NA       → days is None  (defensive guard)
        3. EXPIRED  → days < 0
        4. DANGER   → days <= danger_threshold
        5. WARNING  → days <= alert_threshold
        6. SAFE     → everything else

    This is a pure function: does not read from DB and does not import settings.
    The caller (cases_db.get_all_with_status) passes the thresholds after reading them from settings_db.

    Args:
        days: days remaining until the deadline (negative = expired, None = not set).
        is_na: whether the case has no deadline (N/A).
        danger_threshold: danger threshold in days (from settings_db).
        alert_threshold: warning threshold in days (from settings_db).

    Returns:
        the appropriate DeadlineStatus for the case.

    Examples:
        >>> classify(5, False, 7, 30)
        <DeadlineStatus.DANGER: 'danger'>
        >>> classify(None, True, 7, 30)
        <DeadlineStatus.NA: 'na'>
        >>> classify(31, False, 7, 30)
        <DeadlineStatus.SAFE: 'safe'>
    """
    # CR-4 — Guard against nonsensical threshold pairs.
    #
    # Two distinct invariants must hold:
    #   1. Both thresholds must be >= 0. A negative value would make the
    #      corresponding band unreachable (e.g. ``days <= -1`` is false for
    #      every non-expired case).
    #   2. ``danger`` must be <= ``alert`` so the WARNING band exists.
    #
    # The previous code applied (2) via ``danger = alert - 1`` unconditionally,
    # which silently turned ``alert == 0`` into ``danger == -1`` and made
    # DANGER unreachable for the day-of-deadline case. The new clamp keeps
    # the strict-band semantics whenever there is headroom (``alert > 0``)
    # but collapses to ``danger = 0`` when ``alert == 0`` so day 0 still
    # classifies as DANGER (the safest interpretation for a legal deadline).
    #
    # L-2 fix: this clamp is now silent — the warning that used to live
    # here would fire on EVERY ``classify()`` call (potentially thousands
    # of times per UI refresh) and was deduped via a module-level set
    # that grew without bound and was never cleared after the user
    # corrected the misconfiguration. The audit-worthy validation now
    # lives in ``logic._refresh_thresholds_cache`` which fires once per
    # settings change and never sees stale pairs.
    if alert_threshold < 0:
        alert_threshold = 0
    if danger_threshold < 0:
        danger_threshold = 0

    if danger_threshold >= alert_threshold:
        if alert_threshold > 0:
            danger_threshold = alert_threshold - 1
        else:
            # alert_threshold == 0: collapse danger to 0 too. ``days <= 0``
            # then classifies the deadline day itself as DANGER while every
            # future day falls through to SAFE. This is the configuration a
            # user picks when they want a single same-day alert.
            danger_threshold = 0

    if is_na:
        # CLI-07 FIX (2026-04-17): detect inconsistent state where a case
        # has BOTH is_na=True AND a non-None days value. This happens when
        # the UI sets exp_date_is_na=1 without clearing exp_date, or when
        # an admin SQL edit produces the contradiction. Without this
        # warning, the case would silently be excluded from notifications
        # even though a real deadline is recorded — exactly the failure
        # the app exists to prevent (see bug_reports/CLI_07_*.md).
        #
        # We still return NA (is_na wins — the safest policy for a legal
        # deadline app), but we LOUDLY surface the contradiction so the
        # operator can fix it. Dedup by (days, is_na) so the log doesn't
        # flood on every cycle; bounded set to prevent unbounded growth.
        if days is not None:
            _key = (int(days), True)
            if _key not in _INCONSISTENCY_SEEN:
                if len(_INCONSISTENCY_SEEN) < _INCONSISTENCY_SEEN_MAX:
                    _INCONSISTENCY_SEEN.add(_key)
                _logger.warning(
                    'classify: INCONSISTENT STATE — is_na=True but days=%d. '
                    'A case is marked "N/A deadline" while still carrying '
                    'a real deadline. Treating as NA per is_na flag, but '
                    'this case will NOT fire notifications — please '
                    'inspect the record and either clear exp_date or '
                    'unset exp_date_is_na.',
                    days,
                )
        return DeadlineStatus.NA

    if days is None:
        return DeadlineStatus.NA

    if days < 0:
        return DeadlineStatus.EXPIRED

    if days <= danger_threshold:
        return DeadlineStatus.DANGER

    if days <= alert_threshold:
        return DeadlineStatus.WARNING

    return DeadlineStatus.SAFE
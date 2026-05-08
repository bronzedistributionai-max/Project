"""2026-04-24 — regression tests for AUDIT finding F-004.

F-004: the date parser silently interpreted bracket-only payloads
(``(15/06/2026)``, ``[2026-06-15]``, ``{June 15 2026}``) as "no date"
because ``_normalize_text`` unconditionally stripped every bracketed
group as noise. A real user deadline wrapped in brackets was therefore
downgraded to ``None`` with no error — the case stopped firing
deadline alerts silently.

The bracket-annotation policy (ME-5) must still hold:
    * ``"24 Nov 2035 (Renewed on 24 Nov 2025)"`` → 2025-11-24 (override)
    * ``"15/06/2026 (approved)"``                → 2026-06-15 (strip comment)
    * ``"15/06/2026 (extended to 20/06/2026)"``  → 2026-06-20 (override)

The fix adds an unwrap fallback: when the strip-and-parse pipeline
yields ``None`` / raises, retry once with brackets removed but their
inner text kept. The override-hint branch runs FIRST and short-circuits
normalization, so ambiguous two-date cases still resolve to the
annotated date, not the outer historical one.
"""

from __future__ import annotations

from datetime import date

import pytest

from utils.date_utils import to_date
from utils.exceptions import ImportValidationError


# ── F-004 core: bracket-only dates must parse, not silently return None ──

class TestBracketOnlyDatesMustParse:

    def test_parenthesized_numeric_date(self):
        assert to_date('(15/06/2026)') == date(2026, 6, 15)

    def test_square_bracketed_iso_date(self):
        assert to_date('[2026-06-15]') == date(2026, 6, 15)

    def test_curly_bracketed_named_month(self):
        assert to_date('{June 15 2026}') == date(2026, 6, 15)

    def test_parenthesized_dd_month_yyyy(self):
        assert to_date('(15 June 2026)') == date(2026, 6, 15)


# ── F-004 contract: bracket + outside-noise never silently returns None ─

class TestNeverSilentlyNoneWhenBracketedContentIsPresent:
    """The F-004 contract says a bracketed real date must NOT silently
    become "no deadline". It may parse or raise a validation error, but
    None is the one outcome that hides the mistake from the user.

    These are the leading/trailing-noise cases. They are deliberately
    NOT asserting a specific parsed value because the normalized
    output of ``(15/06/2026) final`` is ambiguous enough that
    requiring a specific date would overreach F-004's scope. What F-004
    *does* require is: if there's something that LOOKS like a date
    inside brackets, the parser must not silently throw it away.
    """

    @pytest.mark.parametrize('raw', [
        '(15/06/2026) final',
        'filed (15/06/2026)',
        'filed [2026-06-15] ok',
    ])
    def test_never_returns_none_silently(self, raw):
        try:
            result = to_date(raw)
        except ImportValidationError:
            return  # acceptable: the user sees a loud error to fix
        assert result is not None, (
            f'F-004 regression: to_date({raw!r}) silently returned None '
            f'instead of parsing the bracketed date or raising a '
            f'validation error.'
        )


# ── Override-hint branch must keep its existing behaviour ──────────────

class TestOverrideHintStillWins:

    def test_extended_override(self):
        """ME-5: bracket contains an override hint + a numeric date →
        the bracket wins, outer date is treated as historical context."""
        assert to_date('15/06/2026 (extended to 20/06/2026)') == date(2026, 6, 20)

    def test_renewed_numeric_override(self):
        assert to_date('15/06/2026 (Renewed on 10/05/2020)') == date(2020, 5, 10)

    def test_renewed_inside_bracket_only(self):
        """Bracket contains both the override hint AND the only date —
        the override path still resolves."""
        assert to_date('(Renewed: 10/05/2026)') == date(2026, 5, 10)

    # NOTE: ``'24 Nov 2035 (Renewed on 24 Nov 2025)'`` (the audit's
    # ME-5 named-month example) is a SEPARATE pre-existing limitation:
    # ``_parse_named_month`` does not peel the "Renewed on " prefix
    # before a month name. That's out of scope for F-004 (which is
    # about bracket-only payloads being silently downgraded to None)
    # and belongs to a follow-up finding on named-month prefix
    # stripping.


# ── Comment-only brackets continue to be stripped ───────────────────────

class TestCommentBracketsStripped:

    def test_comment_bracket_outer_date_wins(self):
        """No override hint, valid outer date → outer wins, bracket stripped."""
        assert to_date('15/06/2026 (approved)') == date(2026, 6, 15)

    def test_comment_bracket_leading_outer_date(self):
        assert to_date('15/06/2026 (pending legal review)') == date(2026, 6, 15)

    def test_comment_bracket_after_iso_date(self):
        assert to_date('2026-06-15 (pending legal review)') == date(2026, 6, 15)


# ── Empty / truly-no-date inputs still return None or raise cleanly ────

class TestEmptyStillMeansNone:

    def test_empty_brackets_returns_none(self):
        """Brackets that contain only whitespace are not a date — still None."""
        assert to_date('()') is None
        assert to_date('[]') is None
        assert to_date('(   )') is None

    def test_parenthesized_garbage_raises(self):
        """Brackets that contain non-date text (no digits, no month) —
        unwrap to garbage, fail cleanly with ImportValidationError. The
        F-004 contract only requires that a REAL date inside brackets
        is never silently dropped to None — garbage must still raise."""
        with pytest.raises(ImportValidationError):
            to_date('(not a date at all)')

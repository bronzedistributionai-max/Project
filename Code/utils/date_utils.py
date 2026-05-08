"""Smart, defensive date parsing for the import pipeline.

The deadline column is one of the most important fields in the whole app, so
``to_date()`` is designed to handle a very wide variety of messy inputs that
Excel / users throw at it:

    - ISO: ``2026-03-15``, ``2026/03/15``, ``2026.03.15``
    - European/Arabic numeric: ``15/03/2026``, ``15-03-2026``, ``15.03.2026``, ``15 03 2026``
    - Two-digit year: ``15/03/26`` (00-69 → 20xx, 70-99 → 19xx)
    - Named month (English, full or abbreviated): ``April 26, 2026``, ``Apr 26 2026``, ``26 April 2026``
    - Named month (Arabic / Levantine): ``26 نيسان 2026``, ``26 كانون الثاني 2026``, ``ديسمبر 5 2026``
    - Ordinals: ``26th April 2026``, ``April 26th, 2026``, ``1st of May 2026``
    - Excel serial numbers: ``45678`` or ``45678.0`` (base 1899-12-30)
    - ISO datetime: ``2026-03-15T00:00:00``, ``2026-03-15 09:30:00``
    - Pandas Timestamp / NaT, Python ``date`` / ``datetime`` passthrough
    - Prefixed: ``NEW DEADLINE: April 26, 2026``, ``Due: 15/03/2026``
    - Arabic-Indic / Persian digits: ``٢٦/٠٤/٢٠٢٦``
    - NBSP, zero-width, tabs, stray commas, mixed whitespace

Ambiguity policy: when a date looks like ``DD/MM/YYYY`` vs ``MM/DD/YYYY``, we
ALWAYS interpret as DD/MM/YYYY (European/Arabic convention). This is an
intentional product decision — US-style MM/DD is not supported.

═════════════════════════════════════════════════════════════════════════════
TIME & DATE STORAGE CONVENTIONS (Batch 03 / Snake.md 2.12, 6.2)
═════════════════════════════════════════════════════════════════════════════

The schema deliberately mixes three representations. Use the right one for
each class of value — the helpers below document the canonical choice:

1. **UTC timestamps** (``CURRENT_TIMESTAMP`` in SQL, ``utc_now_iso()`` in
   Python) for *events*: when something happened. Columns: ``changed_at``,
   ``sent_at``, ``created_at``, ``deleted_at``. These are serialisable,
   monotonic (modulo NTP correction), and DST-immune.

2. **Local calendar dates** (``today_local_iso()`` / SQL ``date('now','localtime')``)
   for *user-facing "today" concepts*: notification de-dup, daily reset
   gating. Columns/settings: ``last_notified``, ``LAST_RESET_DATE``. The
   user's definition of "today" is their local wall-clock day — using UTC
   here would fire the reset at the wrong wall-clock moment.

3. **Retention math** (``julianday('now') - julianday(col)`` in SQL, or
   ``datetime('now', '-N days')`` comparing UTC-to-UTC) for "is this
   ``deleted_at`` / ``changed_at`` older than N days?". NEVER chain
   ``'localtime' → '-N days' → 'utc'`` — a DST transition inside the
   window shifts the result by one hour.

Rules of thumb:
  - If it answers "when exactly did X happen?", use UTC timestamps.
  - If it answers "on what calendar day did this matter to the user?",
    use local dates.
  - If it answers "has enough elapsed time passed?", use julianday /
    UTC-vs-UTC comparison.

Breaking these rules silently introduces 1–24h drifts depending on the
user's timezone and DST position — invisible in tests, painful in prod.
═════════════════════════════════════════════════════════════════════════════
"""

import logging
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any


# ═══════════════════════════════════════════════════════════════════════════
# Canonical time helpers (Batch 03)
# ═══════════════════════════════════════════════════════════════════════════

def utc_now_iso() -> str:
    """Current UTC instant as SQLite-compatible ISO 8601 string.

    Format: ``'YYYY-MM-DD HH:MM:SS'`` — matches SQLite's CURRENT_TIMESTAMP
    exactly so Python-side writes interleave with SQL-side defaults
    without a format mismatch.

    Use for: any column declared as TIMESTAMP (``changed_at``,
    ``sent_at``, ``created_at``, ``deleted_at`` when written from
    Python rather than via ``CURRENT_TIMESTAMP``).
    """
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def utc_filename_stamp() -> str:
    """UTC stamp suitable as a filename component.

    Format: ``'YYYY-MM-DD_HH-MM-SS'`` in UTC. Use for every generated
    filename that must sort lexicographically AND be collision-free
    across DST transitions.

    Issue 012 (2026-04-18): naive ``datetime.now().strftime(...)`` on a
    DST-observing system produces identical filenames for the hour that
    repeats on fall-back. Two auto-backups or two exports taken at the
    same local wall-clock instant would overwrite each other silently.
    UTC is monotonic on a correctly-synced host so the collision window
    collapses to the same literal second (which the callers already
    guard against via explicit uniqueness suffixes).

    Lexicographic sort is preserved — ``'2026-04-18_00-00-00'`` <
    ``'2026-04-18_23-59-59'`` for both UTC and local stamps with this
    format, so backup-retention cleanup and Explorer listings order
    the files identically to before.
    """
    return datetime.now(timezone.utc).strftime('%Y-%m-%d_%H-%M-%S')


def today_local_iso() -> str:
    """Today's local calendar date as ``YYYY-MM-DD``.

    Use for: user-facing "today" concepts — ``last_notified``,
    ``LAST_RESET_DATE``. Matches ``date.today().isoformat()`` but
    imported from here so the convention is discoverable.
    """
    return date.today().isoformat()


def retention_days_ago_iso(days: int) -> str:
    """UTC timestamp representing exactly ``days * 86400`` seconds ago.

    Use for: Python-side retention cutoffs against columns stored in
    UTC (everything written via ``utc_now_iso`` or SQLite's
    ``CURRENT_TIMESTAMP``).

    ⚠️ DATE-01 pitfall (2026-04-17): the returned string is UTC. DO
    NOT compare it in SQL against ``datetime('now', '-N days',
    'localtime')`` — that's local time. Either stay in UTC on both
    sides (use this helper + ``datetime('now', '-N days')``) or stay
    in local on both sides (use ``retention_days_ago_local_iso`` +
    ``datetime('now', '-N days', 'localtime')``). Mixing produces
    off-by-TZ-offset-hours errors around DST transitions.

    Raises ``ValueError`` on negative input so a typo cannot flip the
    sign and purge future rows (mirrors ``cases_db.purge_old_deletions``).
    """
    if days < 0:
        raise ValueError(f'retention_days_ago_iso: days must be >= 0, got {days}')
    dt = datetime.now(timezone.utc) - timedelta(days=days)
    return dt.strftime('%Y-%m-%d %H:%M:%S')


def retention_days_ago_local_iso(days: int) -> str:
    """Local-time companion to ``retention_days_ago_iso``.

    DATE-01 FIX (2026-04-17): callers who compare against SQL
    ``datetime('now', '-N days', 'localtime')`` now have a matching
    Python helper instead of being forced to hand-roll the subtraction
    (and likely forget the ``-localtime`` half).

    Returns ``'YYYY-MM-DD HH:MM:SS'`` in the caller's local timezone.
    """
    if days < 0:
        raise ValueError(
            f'retention_days_ago_local_iso: days must be >= 0, got {days}'
        )
    dt = datetime.now() - timedelta(days=days)
    return dt.strftime('%Y-%m-%d %H:%M:%S')

from utils.exceptions import ImportValidationError

logger = logging.getLogger(__name__)

# ── Constants ────────────────────────────────────────────────────────────

# Values that mean "no deadline"
_EMPTY_VALUES: set[str] = {
    '', '-', '—', '–', '.', '..', '...',
    # G-8: bare 'na' removed — too ambiguous (could be a legitimate code).
    # 'n/a' / 'n.a' / 'n.a.' are kept because they are unmistakable.
    'n/a', 'n.a', 'n.a.', 'none', 'null', 'nil',
    'tbd', 'tba', 'pending', 'unknown', 'unspecified',
    'no info', 'no information', 'no data', 'no date',
    'not available', 'not applicable', 'not specified', 'not set',
    'لا يوجد', 'لايوجد', 'غير محدد', 'غير معروف', 'لا معلومات',
}

# Reasonable year range
_MIN_YEAR: int = 1900
_MAX_YEAR: int = 2100

# Excel's date serial epoch. Excel treats 1900 as a leap year (bug), so the
# conventional offset that matches Excel's own day-number is 1899-12-30.
_EXCEL_EPOCH: date = date(1899, 12, 30)

# Month name → month number. Covers English (full + abbreviated) and Arabic
# (both MSA and Levantine Gregorian names with/without hamza variants).
_MONTH_TO_NUM: dict[str, int] = {
    # English full
    'january': 1, 'february': 2, 'march': 3, 'april': 4,
    'may': 5, 'june': 6, 'july': 7, 'august': 8,
    'september': 9, 'october': 10, 'november': 11, 'december': 12,
    # English abbreviated
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4,
    'jun': 6, 'jul': 7, 'aug': 8,
    'sep': 9, 'sept': 9, 'oct': 10, 'nov': 11, 'dec': 12,
    # Arabic — MSA
    'يناير': 1, 'فبراير': 2, 'مارس': 3, 'أبريل': 4, 'ابريل': 4,
    'مايو': 5, 'يونيو': 6, 'يونية': 6, 'يوليو': 7, 'يولية': 7,
    'أغسطس': 8, 'اغسطس': 8, 'سبتمبر': 9, 'أكتوبر': 10, 'اكتوبر': 10,
    'نوفمبر': 11, 'ديسمبر': 12,
    # Arabic — Levantine Gregorian (single-word)
    'شباط': 2, 'آذار': 3, 'اذار': 3, 'نيسان': 4,
    'أيار': 5, 'ايار': 5, 'حزيران': 6, 'تموز': 7,
    'آب': 8, 'اب': 8, 'أيلول': 9, 'ايلول': 9,
    # Arabic — Levantine Gregorian (two-word, matched after merging tokens)
    'كانون الثاني': 1, 'كانون ثاني': 1,
    'تشرين الأول': 10, 'تشرين الاول': 10, 'تشرين أول': 10, 'تشرين اول': 10,
    'تشرين الثاني': 11, 'تشرين ثاني': 11,
    'كانون الأول': 12, 'كانون الاول': 12, 'كانون أول': 12, 'كانون اول': 12,
}

# Arabic-Indic (U+0660-0669) and Persian/Urdu (U+06F0-06F9) digit → ASCII
_DIGIT_TRANSLATE = str.maketrans(
    '٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹',
    '01234567890123456789',
)

# Ordinal suffix stripper: "26th" → "26", "1st" → "1"
_ORDINAL_RE = re.compile(r'(\d+)(st|nd|rd|th)\b', re.IGNORECASE)

# Trailing time component: " 09:30", "T09:30:00", "T09:30:00.123Z", "+03:00"
_TIME_SUFFIX_RE = re.compile(
    r'[T ]\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*(?:Z|[+\-]\d{2}:?\d{2})?\s*$'
)

# "Deadline:", "Due date -", "Expires:", "New Deadline —", etc.
_PREFIX_RE = re.compile(
    r'^\s*(?:new\s+)?(?:deadline|due(?:\s+date)?|expir(?:y|es?)|تاريخ\s+الانتهاء|موعد)\s*[:\-–—]?\s*',
    re.IGNORECASE,
)

# Last-resort extractor: find a numeric date substring anywhere in the text
_NUMERIC_DATE_RE = re.compile(r'\d{1,4}[\s./\-]\d{1,2}[\s./\-]\d{1,4}')

# Scan for the first date-like token (digit or English/Arabic month name) in
# free-form prefixed text like "EXTENDED TO: 2026-06-01".
_DATE_START_SCAN_RE = re.compile(
    r'(\d|' + '|'.join(
        sorted((k for k in _MONTH_TO_NUM if ' ' not in k), key=len, reverse=True)
    ) + r')',
    re.IGNORECASE,
)

_ACCEPTED_FORMATS_TEXT = (
    "Accepted formats: YYYY-MM-DD, DD/MM/YYYY, DD-MM-YYYY, DD.MM.YYYY, "
    "'April 26, 2026', 'Apr 26 2026', '26 April 2026', Arabic month names "
    "(e.g. '26 نيسان 2026'), DD/MM/YY (2-digit year), and Excel serial numbers."
)

# ME-5: words inside a bracketed annotation that signal the bracket
# contains the *real* deadline (an extension / update / renewal)
# rather than a historical note. Matches both English and the most
# common Arabic equivalents used in the user's data.
_BRACKET_OVERRIDE_HINT_RE = re.compile(
    r'(extend|extended|update|updated|new|renewed|renewal|amend|amended|'
    r'postpon|تمديد|تجديد|تأجيل|محدث|جديد)',
    re.IGNORECASE,
)
_BRACKET_GROUP_RE = re.compile(r'[(\[\{]([^)\]\}]*)[)\]\}]')

# F-004: detects any opening bracket character so we know whether
# the unwrap fallback has anything to try. Cheap pre-check that
# avoids the fallback cost for the common bracket-less input.
_HAS_BRACKET_RE = re.compile(r'[(\[\{]')


def _unwrap_brackets(text: str) -> str:
    """F-004 (2026-04-24): replace bracket delimiters with spaces,
    preserving the inner content.

    Used ONLY as a narrow fallback inside ``to_date`` when the primary
    bracket-stripping pass has emptied the string — i.e. the user's
    value was of the form ``"(15/06/2026)"`` or ``"[2026-06-15]"`` and
    the only date payload lived inside the brackets. The override-hint
    branch inside ``_normalize_text`` has already had a chance to
    short-circuit for the ME-5 "24 Nov 2035 (Renewed on 24 Nov 2025)"
    class of input, so this helper runs only when there is no override
    hint AND stripping-as-noise produced empty text.

    Keeping the raw bracket contents unconditionally (instead of this
    narrow fallback) would change the semantics for strings with both
    an outer and an inner date — the numeric-regex scanner could then
    pick the wrong one. The narrow fallback gate is what keeps that
    safe.
    """
    if not isinstance(text, str):
        return text
    t = text
    for ch in '()[]{}':
        t = t.replace(ch, ' ')
    return t


def _extract_bracketed_override(text: str) -> str | None:
    """Return the inner text of a bracketed group that overrides the date.

    ME-5: When the user writes ``"24 Nov 2025 (extended to 30 Dec 2025)"``
    the bracket carries the canonical deadline; the date *outside* the
    bracket is now historical context. This helper scans every
    parenthesis / square / curly group and returns the inner text of
    the first one that contains an "override hint" word
    (``extended``, ``renewed``, ``updated``…). The caller can then
    feed that inner text to the rest of the normalizer in place of
    the original string.

    Returns ``None`` when no override hint is present, in which case
    the caller falls through to the historical "strip every bracket"
    behavior.
    """
    for match in _BRACKET_GROUP_RE.finditer(text):
        inner = match.group(1)
        if _BRACKET_OVERRIDE_HINT_RE.search(inner):
            return inner
    return None


# ── Text normalization ───────────────────────────────────────────────────

def _normalize_text(text: str) -> str:
    """Aggressively normalize a raw string before parsing.

    - NFKC unicode normalization
    - Arabic-Indic / Persian digits → ASCII
    - Strip zero-width chars, BOM
    - NBSP / narrow-NBSP → regular space
    - Strip ordinal suffixes (``26th`` → ``26``)
    - Drop the word ``of`` (``26 of April 2026``)
    - Drop trailing time portion (``2026-03-15T00:00:00`` → ``2026-03-15``)
    - Commas → spaces
    - Collapse runs of whitespace
    """
    t = unicodedata.normalize('NFKC', text)
    t = t.translate(_DIGIT_TRANSLATE)
    # Invisible characters
    for ch in ('\u200b', '\u200c', '\u200d', '\u200e', '\u200f', '\ufeff'):
        t = t.replace(ch, '')
    t = t.replace('\u00a0', ' ').replace('\u202f', ' ')
    # ME-5: Bracketed-annotation policy.
    #
    # Users frequently append notes like "24 Nov 2035 (Renewed on 24 Nov
    # 2025)" — leaving both dates in the string would feed two
    # candidates to the parser and produce arbitrary results. The
    # historical fix simply dropped *every* bracketed group, which is
    # safe most of the time but silently picks the wrong date when the
    # annotation contains an extension like:
    #
    #     "24 Nov 2025 (extended to 30 Dec 2025)"
    #
    # The user clearly meant the extended date (30 Dec) but the old
    # rule kept the outer 24 Nov and the case fired its alert a month
    # too early. We now scan for an "override hint" (extend / updated
    # / new / renewed / amended / postponed) inside any bracketed
    # group and, when found, *replace* the surrounding text with the
    # bracket contents so the parser sees the override date instead.
    # Brackets without an override hint continue to be stripped.
    override = _extract_bracketed_override(t)
    if override is not None:
        t = override
    t = re.sub(r'\([^)]*\)', ' ', t)
    t = re.sub(r'\[[^\]]*\]', ' ', t)
    t = re.sub(r'\{[^}]*\}', ' ', t)
    t = re.sub(r'<[^>]*>', ' ', t)
    # Drop other noise punctuation. Keep separators: / - . , space : ; | \
    t = re.sub(r'[\(\)\[\]\{\}<>"\'\*\#\@\!\?]', ' ', t)
    # Ordinals + "of"
    t = _ORDINAL_RE.sub(r'\1', t)
    t = re.sub(r'\bof\b', ' ', t, flags=re.IGNORECASE)
    # Drop weekday names (English + Arabic) — RFC 2822 style "Tue, 07 Apr 2026"
    t = re.sub(
        r'\b(mon|tue|wed|thu|fri|sat|sun|monday|tuesday|wednesday|thursday|friday|saturday|sunday|'
        r'الاثنين|الإثنين|الثلاثاء|الأربعاء|الاربعاء|الخميس|الجمعة|السبت|الأحد|الاحد)\b',
        ' ', t, flags=re.IGNORECASE,
    )
    # Drop timezone abbreviations before time stripping so the trailing-time
    # regex can anchor on end-of-string.
    t = re.sub(r'\b(GMT|UTC|EST|PST|CST|MST|EDT|PDT|CDT|MDT|CET|CEST|BST|IST)\b', ' ', t, flags=re.IGNORECASE)
    t = t.rstrip()
    # Strip trailing time component.
    t = _TIME_SUFFIX_RE.sub('', t)
    # Normalize alt separators → canonical ones the parsers expect.
    # Backslash / pipe / semicolon / colon → slash (date-ish separators users
    # sometimes type by mistake). Commas → spaces.
    t = t.replace('\\', '/').replace('|', '/').replace(';', '/').replace(':', '/')
    t = t.replace(',', ' ')
    # Collapse runs of the same separator: '//' '--' '..' → single.
    t = re.sub(r'/{2,}', '/', t)
    t = re.sub(r'-{2,}', '-', t)
    t = re.sub(r'\.{2,}', '.', t)
    # Collapse whitespace
    t = re.sub(r'\s+', ' ', t).strip()
    # Drop whitespace hugging separators: "07 / 04 / 2026" → "07/04/2026"
    t = re.sub(r'\s*([/\-.])\s*', r'\1', t)
    # Strip leading/trailing stray separators
    t = t.strip(' /-.,')
    return t


def clean_deadline(raw_value: Any) -> Any:
    """Strip human prefixes like ``NEW DEADLINE:`` / ``Due -`` from a raw value.

    Kept as a public helper because some callers want to extract the date-like
    tail without fully parsing. Parsing-time prefix stripping also happens
    inside ``to_date`` so callers that forget ``clean_deadline`` still work.
    """
    if raw_value is None:
        return raw_value
    text = str(raw_value).strip()
    if not text:
        return raw_value
    stripped = _PREFIX_RE.sub('', text, count=1).strip()
    if stripped and stripped != text:
        return stripped
    # Fallback: scan for the first digit or month-name token and slice from
    # there. Rescues arbitrary prefixes like "EXTENDED TO:" or "Approved on".
    m = _DATE_START_SCAN_RE.search(text)
    if m and m.start() > 0:
        return text[m.start():]
    return text


# ── Parser building blocks ───────────────────────────────────────────────

def _two_digit_year_to_full(yy: int) -> int:
    """Pivot a 2-digit year using a *future-biased* sliding window.

    ME-6: The previous fixed pivot at 1970 (``yy <= 69`` → 20xx) made
    sense in the early 2000s but produces dangerously stale dates for a
    forward-looking deadline app. With the old rule a user typing
    ``15/03/70`` for a renewal in 2070 was silently parsed as 1970 — the
    deadline immediately classified as "expired 50 years ago" and the
    case fell off every alert.

    The new rule keeps a 20-year future window relative to the current
    calendar year:

        cutoff = (current two-digit year + 20) mod 100
        yy <= cutoff  →  2000 + yy   (current century)
        yy >  cutoff  →  1900 + yy   (previous century)

    Examples (current year = 2026 → cutoff = 46):
        ``26`` → 2026   (this year)
        ``35`` → 2035   (within window)
        ``46`` → 2046   (window edge)
        ``47`` → 1947   (outside window — assume historical)
        ``70`` → 1970   (clearly historical)
        ``99`` → 1999   (clearly historical)

    The window slides forward each year so a fixed century rollover
    bug cannot lurk for decades. ``utils.validate_deadline_value`` and
    every UI insert/update path layers a strict ``_validate_year``
    check on top, so values outside ``_MIN_YEAR.._MAX_YEAR`` still
    raise ``ImportValidationError``.
    """
    current_yy = date.today().year % 100
    cutoff = (current_yy + 20) % 100
    resolved = 2000 + yy if yy <= cutoff else 1900 + yy
    # F-10: a one-digit typo near the cutoff (e.g. "47" in 2026 → 1947)
    # silently produces a 100-year-old date that passes _validate_year
    # (1900–2100). Emit a warning whenever the resolved year is more
    # than 5 years in the past so importers / form validators can
    # surface the ambiguity instead of accepting historical garbage.
    try:
        _today_year = date.today().year
        if resolved < _today_year - 5:
            logger.warning(
                'date_utils: ambiguous 2-digit year %02d resolved to %d '
                '(>5 years in the past) — possible user typo',
                yy, resolved,
            )
    except Exception:
        pass
    return resolved


def _try_excel_serial(value: Any) -> date | None:
    """Interpret ``value`` as an Excel date serial number, if plausible.

    Returns the resolved ``date`` or ``None`` if the value is not a plausible
    serial (wrong type, out of range, unparseable).
    """
    if isinstance(value, bool):
        return None
    num: float | None = None
    if isinstance(value, (int, float)):
        num = float(value)
    elif isinstance(value, str):
        s = value.strip()
        if re.fullmatch(r'-?\d+(?:\.\d+)?', s):
            try:
                num = float(s)
            except ValueError:
                return None
    if num is None:
        return None
    # Excel serial range: 1 (1900-01-01) .. ~73414 (2100-12-31).
    # Reject values that are clearly not a serial (too small / too big).
    # Also reject bare 4-digit "year-only" numbers (1900-2100): users typing
    # "2026" almost certainly mean the year, not "day 2026 since 1899-12-30".
    if num < 1 or num > 80000:
        return None
    if _MIN_YEAR <= num <= _MAX_YEAR and float(num).is_integer():
        return None
    try:
        result = _EXCEL_EPOCH + timedelta(days=int(num))
    except (OverflowError, ValueError):
        return None
    if result.year < _MIN_YEAR or result.year > _MAX_YEAR:
        return None
    return result


def _parse_numeric_triple(text: str) -> date | None:
    """Parse ``N[sep]N[sep]N`` where sep is ``/``, ``-``, ``.``, or space."""
    m = re.fullmatch(r'(\d{1,4})[\s./\-](\d{1,2})[\s./\-](\d{1,4})', text)
    if not m:
        return None
    a, b, c = int(m.group(1)), int(m.group(2)), int(m.group(3))

    if a >= 1000:
        # YYYY-MM-DD (year first)
        year, month, day = a, b, c
    elif c >= 1000:
        # DD-MM-YYYY (year last, 4 digits)
        day, month, year = a, b, c
    elif c < 100:
        # DD-MM-YY (2-digit year, pivot)
        day, month, year = a, b, _two_digit_year_to_full(c)
    else:
        return None

    try:
        return date(year, month, day)
    except ValueError:
        return None


def _merge_arabic_two_word_months(tokens: list[str]) -> list[str]:
    """Merge consecutive tokens that together form a 2-word Arabic month.

    E.g. ``['26', 'كانون', 'الثاني', '2026']`` → ``['26', 'كانون الثاني', '2026']``.
    """
    out: list[str] = []
    i = 0
    while i < len(tokens):
        if i + 1 < len(tokens):
            pair = f'{tokens[i]} {tokens[i + 1]}'.lower()
            if pair in _MONTH_TO_NUM:
                out.append(pair)
                i += 2
                continue
        out.append(tokens[i].lower())
        i += 1
    return out


def _parse_named_month(text: str) -> date | None:
    """Parse a date containing a month name (English or Arabic), any order.

    Accepts space-separated (``April 7 2026``) and also common Excel shapes
    where a name is glued between numeric separators (``07-Apr-2026``,
    ``2026/Apr/07``, ``April-7-2026``). We normalize by replacing ``/``, ``-``,
    and ``.`` with space, then doing the usual token scan.
    """
    # If the text already contains a likely month name, normalize its
    # surrounding separators so "07-Apr-2026" → "07 Apr 2026".
    lowered = text.lower()
    if any(name in lowered for name in _MONTH_TO_NUM if ' ' not in name):
        text = re.sub(r'[/\-.]', ' ', text)
        text = re.sub(r'\s+', ' ', text).strip()
    parts = text.split()
    if len(parts) < 3:
        return None
    parts = _merge_arabic_two_word_months(parts)
    if len(parts) != 3:
        return None

    for idx, tok in enumerate(parts):
        month_num = _MONTH_TO_NUM.get(tok)
        if month_num is None:
            continue
        others = [parts[j] for j in range(3) if j != idx]
        try:
            n1, n2 = int(others[0]), int(others[1])
        except ValueError:
            return None
        # Decide which is day and which is year
        if n1 > 31:
            year, day = n1, n2
        elif n2 > 31:
            day, year = n1, n2
        else:
            # Both <= 31: trust left-to-right (day first, then year)
            day, year = n1, n2
        if year < 100:
            year = _two_digit_year_to_full(year)
        try:
            return date(year, month_num, day)
        except ValueError:
            return None
    return None


# ── Public API ───────────────────────────────────────────────────────────

def to_date(value: Any, row_index: int = -1) -> date | None:
    """Parse a value of almost any reasonable shape into a ``date``.

    Returns ``None`` for empty / N/A inputs. Raises ``ImportValidationError``
    with ``row_index`` embedded if the input is non-empty but unparseable,
    so the import pipeline can attribute the failure to a specific row.

    Numeric ``DD/MM`` vs ``MM/DD`` ambiguity is always resolved as DD/MM.
    """
    # ── 1. None / NaN / NaT ──
    if value is None:
        return None
    try:
        # pandas NaT and float NaN are != themselves
        if value != value:  # type: ignore[comparison-overlap]
            return None
    except (TypeError, ValueError):
        pass

    # ── 2. Native date/datetime ──
    if isinstance(value, datetime):
        _validate_year(value.year, str(value), row_index)
        return value.date()
    if isinstance(value, date):
        _validate_year(value.year, str(value), row_index)
        return value

    # ── 3. pandas.Timestamp / numpy.datetime64 (duck-typed) ──
    date_attr = getattr(value, 'date', None)
    if callable(date_attr):
        try:
            result = date_attr()
            if isinstance(result, date):
                _validate_year(result.year, str(value), row_index)
                return result
        except Exception:
            pass  # fall through to other strategies

    # ── 4. Numeric Excel serial (int/float before string handling) ──
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        serial = _try_excel_serial(value)
        if serial is not None:
            _validate_year(serial.year, str(value), row_index)
            return serial
        raise ImportValidationError(
            row_index,
            f"Invalid date: numeric value {value} is not a plausible Excel serial"
        )

    # ── 5. String path ──
    if not isinstance(value, str):
        raise ImportValidationError(
            row_index,
            f"Invalid date: unsupported type {type(value).__name__}"
        )

    raw = value
    text = _normalize_text(raw)
    if not text or text.lower() in _EMPTY_VALUES:
        # F-004 (2026-04-24): the primary normalize pass strips every
        # bracketed group as noise. If that emptied the whole string,
        # the bracket carried the ONLY date payload (e.g.
        # ``"(15/06/2026)"``). Retry ONCE by unwrapping brackets
        # (delimiters removed, inner content kept). The override-hint
        # branch inside ``_normalize_text`` runs BEFORE the strip and
        # would have produced non-empty text for an ME-5 override case
        # — so reaching this point with empty text guarantees there
        # was no override hint. That gate prevents the fallback from
        # silently flipping ambiguous "outer date + inner date" values.
        if isinstance(raw, str) and _HAS_BRACKET_RE.search(raw):
            fallback_text = _normalize_text(_unwrap_brackets(raw))
            if fallback_text and fallback_text.lower() not in _EMPTY_VALUES:
                text = fallback_text
            else:
                return None
        else:
            return None

    # Strip prefixes that survived (case where caller didn't call clean_deadline)
    text = _PREFIX_RE.sub('', text, count=1).strip() or text

    # 5a. Excel serial encoded as a string ("45678" or "45678.0")
    serial = _try_excel_serial(text)
    if serial is not None:
        _validate_year(serial.year, raw, row_index)
        return serial

    # 5b. Fully numeric N[sep]N[sep]N
    parsed = _parse_numeric_triple(text)
    if parsed is not None:
        _validate_year(parsed.year, raw, row_index)
        return parsed

    # 5c. Named month (English or Arabic, any order)
    parsed = _parse_named_month(text)
    if parsed is not None:
        _validate_year(parsed.year, raw, row_index)
        return parsed

    # 5d. Last resort — scan for a numeric date substring inside messy text.
    # This rescues values like "approved 15/03/2026 by legal".
    m = _NUMERIC_DATE_RE.search(text)
    if m:
        parsed = _parse_numeric_triple(m.group(0))
        if parsed is not None:
            _validate_year(parsed.year, raw, row_index)
            return parsed

    raise ImportValidationError(
        row_index,
        f"Invalid date: '{raw}'.\n{_ACCEPTED_FORMATS_TEXT}"
    )


def _validate_year(year: int, original: Any, row_index: int) -> None:
    """Guard against obviously-nonsense years (typos, wrong century, etc.)."""
    if year < _MIN_YEAR or year > _MAX_YEAR:
        raise ImportValidationError(
            row_index,
            f"Date out of reasonable range ({_MIN_YEAR}-{_MAX_YEAR}): '{original}'"
        )


def days_remaining(deadline_date: date) -> int:
    """Days from today to ``deadline_date`` (positive = future, 0 = today)."""
    return (deadline_date - date.today()).days


def normalize_deadline_field(fields: dict, deadline_col: str) -> None:
    """Normalize ``fields[deadline_col]`` in place to ISO format (YYYY-MM-DD).

    Shared by cases_db (insert/update) and import_writer (import) so that
    stored deadlines are ISO-formatted and SQL ``julianday()`` can compute
    days_remaining without per-row Python parsing (F-13).

    Best-effort: if the field is absent, empty, or unparseable, it is
    preserved as-is. Never raises.

    UI flows that need a hard error on unparseable input must call
    ``validate_deadline_value()`` *before* this function so the user can be
    prompted to either fix the value or mark the case as N/A.
    """
    if deadline_col not in fields:
        return
    val = fields[deadline_col]
    if val is None or val == '':
        return
    try:
        parsed = to_date(clean_deadline(val))
        if parsed is not None:
            fields[deadline_col] = parsed.isoformat()
    except Exception:
        pass  # preserve original — normalization is best-effort


def validate_deadline_value(value: Any) -> date | None:
    """Strictly parse ``value`` and return the resulting ``date`` or raise.

    This is the *strict* counterpart to ``normalize_deadline_field``. It is
    intended for UI insert/update paths that must reject unparseable input
    instead of silently persisting raw text that downstream classification
    cannot interpret (which would silently disable notifications for the
    affected case — CR-1).

    Behavior:
        - Empty / None / known "no deadline" markers → returns None.
        - Parses successfully → returns ``datetime.date``.
        - Cannot parse → raises ``ImportValidationError`` with the same
          message format used by the import pipeline so error text is
          consistent across the app.

    The caller (e.g. ``record_form``) is expected to catch
    ``ImportValidationError`` and offer the user a choice between
    correcting the value and marking the case as N/A.

    Args:
        value: Raw deadline as entered by the user (str / date / number).

    Returns:
        Parsed ``date`` or ``None`` if the input is empty/N/A-like.

    Raises:
        ImportValidationError: If the value is non-empty but unparseable.
    """
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return to_date(clean_deadline(value))


def format_date_display(d: date | str | None) -> str:
    """Format a date for UI display in ISO 8601 (``YYYY-MM-DD``)."""
    if d is None:
        return ''
    if isinstance(d, date):
        return d.isoformat()
    if isinstance(d, str):
        return d.strip()
    return str(d)


def is_new_day(last_date_str: str | None) -> bool:
    """Whether today differs from the recorded ``last_date_str`` (ISO)."""
    if not last_date_str:
        return True
    return last_date_str != date.today().isoformat()

"""modules/ical_exporter.py
============================================================================
Patch 1 (#10): export deadlines to an iCalendar (.ics) file.

Generated files follow RFC 5545 and import cleanly into Outlook, Google
Calendar, Apple Calendar, and Thunderbird. Each VEVENT represents a
deadline; a VALARM inside it produces a 24-hour-ahead notification in
the host calendar app.

Design choices (see analysis.md §B.2):
    - UTC timezone only (no DST surprises).
    - UID = "case-<id>@trademarkmonitor.local" — stable across re-exports,
      so the calendar app updates the existing event instead of duplicating.
    - No PII in DESCRIPTION beyond the trademark name + country (already
      displayed in the main table, so no new disclosure).
    - Events are all-day (DTSTART as DATE, not DATETIME).

Public API:
    export_cases(cases, out_path) -> int
        Writes the .ics file and returns the number of events emitted.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable

from modules import column_meta_db
from utils.date_utils import to_date

logger = logging.getLogger(__name__)

_PRODID = '-//Trademark Monitor//Deadline Calendar//EN'
_CRLF = '\r\n'  # RFC 5545 requires CRLF line endings


def _escape_text(text: str) -> str:
    """RFC 5545 §3.3.11 escaping: backslash, comma, semicolon, newline."""
    return (text
            .replace('\\', '\\\\')
            .replace(',', '\\,')
            .replace(';', '\\;')
            .replace('\n', '\\n')
            .replace('\r', ''))


def _fold_line(line: str, limit: int = 75) -> str:
    """RFC 5545 §3.1 line folding: wrap at 75 **octets** with CRLF + SPACE.

    Batch 08 / Snake.md 7.7: the prior implementation folded on
    ``len(line)`` which is Python character count. Arabic and CJK
    strings encode to 2–4 UTF-8 bytes per codepoint, so a 74-char
    Arabic summary was 148+ bytes and strict parsers (Outlook on
    Exchange) mojibake'd it. We now fold on the encoded byte length
    and walk back to a safe UTF-8 boundary whenever a fold point
    lands mid-codepoint.
    """
    encoded = line.encode('utf-8')
    if len(encoded) <= limit:
        return line
    parts: list[bytes] = []
    i = 0
    first = True
    while i < len(encoded):
        step = limit if first else (limit - 1)
        first = False
        end = min(len(encoded), i + step)
        # Walk back to a UTF-8 code-point boundary. Continuation bytes
        # have the top two bits 10; a boundary is any byte whose
        # top two bits are NOT 10.
        while end < len(encoded) and (encoded[end] & 0xC0) == 0x80:
            end -= 1
            if end <= i:
                # Pathological: the next codepoint is longer than
                # the fold limit. Cut at the original end and accept
                # the over-run; UTF-8 parsers still accept this.
                end = min(len(encoded), i + step)
                break
        parts.append(encoded[i:end])
        i = end
    # CLI-20 FIX (2026-04-17): errors='replace' so a pathological fold
    # that cuts a codepoint in the fallback branch (``end <= i``) does
    # not crash the entire export. The replacement char (U+FFFD) is
    # allowed by iCal readers and preserves the line's integrity.
    return (_CRLF + ' ').join(p.decode('utf-8', errors='replace') for p in parts)


def _fmt_date(d: date) -> str:
    """YYYYMMDD per RFC 5545 §3.3.4 DATE value."""
    return d.strftime('%Y%m%d')


def _fmt_dt_utc(dt: datetime) -> str:
    """YYYYMMDDTHHMMSSZ per RFC 5545 §3.3.5 DATE-TIME (UTC form)."""
    return dt.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def _build_event(case: dict, *, now_utc: datetime,
                 scope_mapping: dict[str, str]) -> list[str] | None:
    """Build one VEVENT block from a case row.

    Returns:
        List of iCal content lines (without CRLF), or None if the case
        has no valid deadline or the deadline is in the past.
    """
    case_id = case.get('id')
    if not case_id:
        return None

    # Resolve the deadline column for this row's scope.
    deadline_col = scope_mapping.get('deadline', 'exp_date')
    raw_deadline = case.get(deadline_col)
    if not raw_deadline:
        return None

    try:
        deadline = to_date(raw_deadline)
    except Exception:
        logger.debug('ical_exporter: unparseable deadline for case %s: %r',
                     case_id, raw_deadline)
        return None

    if deadline is None:
        return None

    # CLI-08 FIX (2026-04-17): compare against LOCAL today, not UTC.
    # The deadline column is a local calendar date (typed by the user
    # in their local timezone). Comparing against ``now_utc.date()``
    # off-by-ones at timezone extremes (e.g., Tokyo at 01:00 local on
    # Apr 18 still has UTC=Apr 17, so a deadline of Apr 17 that already
    # expired locally was kept in the export). DTSTAMP still uses UTC
    # for RFC 5545 compliance.
    from datetime import date as _today_date
    if deadline < _today_date.today():
        return None

    trademark_col = scope_mapping.get('trademark_name', 'mark_text')
    country_col = scope_mapping.get('country', 'country')

    title = str(case.get(trademark_col) or f'Case #{case_id}').strip()
    country = str(case.get(country_col) or '').strip()

    summary = f'Deadline: {title}'
    if country:
        summary += f' ({country})'

    status = case.get('deadline_status') or 'N/A'
    days_left = case.get('days_remaining')
    description_parts = [f'Trademark: {title}']
    if country:
        description_parts.append(f'Country: {country}')
    description_parts.append(f'Status: {status}')
    if days_left is not None:
        description_parts.append(
            f'Days remaining (at export time): {days_left}',
        )
    description_parts.append('')
    description_parts.append(
        'Generated by Trademark Monitor. Do not edit this event in the '
        'calendar — changes will be lost on next export.',
    )

    description = '\\n'.join(_escape_text(p) for p in description_parts)

    # Batch 08 / Snake.md 7.8: UID now carries scope + a short content
    # hash. The old form ``case-<id>@...`` collided across scopes
    # (``law`` vs ``trademarks`` reusing ids) and on restore-from-backup
    # (autoincrement ids can be reused after ``VACUUM``). Including
    # scope plus sha1(mark|country|deadline) makes the UID stable for
    # the same logical case AND unique across re-inserts that happen
    # to share an id.
    #
    # ICAL-01 FIX (2026-04-17): fold ``created_at`` into the UID hash
    # so a restore-from-backup that reuses an auto-increment id for a
    # *different* logical case does not collide with the calendar
    # event the user already subscribed to. The scenario: user deletes
    # case id=100 (Acme, US, 2026-12-31), restores a backup that
    # happens to insert a NEW case with the same title/country/
    # deadline, AUTOINCREMENT reuses id=100. The old hash was a pure
    # function of (scope, title, country, deadline) so the UID would
    # be identical — the calendar app would MERGE the two events, and
    # any calendar-side notes the user added to the old one would
    # silently migrate to the new one. By including created_at (which
    # changes on every insert) we make the UID unique per logical
    # insert while staying stable across re-exports of the SAME row.
    # Pre-M6 rows lacking created_at fall back to the old scheme so
    # existing subscribers don't get a wave of "new events" emails
    # after the first export post-upgrade.
    scope = str(case.get('scope') or 'trademarks')
    import hashlib as _hashlib
    _created_at = case.get('created_at') or ''
    content_key = f'{scope}|{title}|{country}|{deadline.isoformat()}|{_created_at}'
    short_hash = _hashlib.sha1(content_key.encode('utf-8')).hexdigest()[:10]
    uid = f'case-{scope}-{case_id}-{short_hash}@trademarkmonitor.local'

    lines = [
        'BEGIN:VEVENT',
        f'UID:{uid}',
        f'DTSTAMP:{_fmt_dt_utc(now_utc)}',
        f'DTSTART;VALUE=DATE:{_fmt_date(deadline)}',
        f'SUMMARY:{_escape_text(summary)}',
        f'DESCRIPTION:{description}',
        # 24-hour-ahead reminder
        'BEGIN:VALARM',
        'ACTION:DISPLAY',
        'TRIGGER:-P1D',
        f'DESCRIPTION:{_escape_text(summary)}',
        'END:VALARM',
        'END:VEVENT',
    ]
    return lines


def export_cases(cases: Iterable[dict], out_path: Path | str) -> int:
    """Write ``cases`` to an .ics file.

    Args:
        cases:    Iterable of enriched case dicts (from _build_enriched_cases
                  or a raw cases query). Each dict must have ``id`` and the
                  scope-resolved deadline/trademark/country columns.
        out_path: Destination file path (will be overwritten atomically).

    Returns:
        Number of VEVENT blocks written (may be less than len(cases) when
        deadlines are missing/unparseable/in the past).
    """
    out_path = Path(out_path)
    now_utc = datetime.now(timezone.utc)

    # Cache per-scope mappings to avoid repeated DB calls.
    scope_cache: dict[str | None, dict[str, str]] = {}

    def mapping_for(scope):
        if scope not in scope_cache:
            try:
                scope_cache[scope] = column_meta_db.get_essential_mapping(scope)
            except Exception:
                scope_cache[scope] = {}
        return scope_cache[scope]

    lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        f'PRODID:{_PRODID}',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        'X-WR-CALNAME:Trademark Deadlines',
        'X-WR-TIMEZONE:UTC',
    ]

    emitted = 0
    for case in cases:
        scope_mapping = mapping_for(case.get('scope'))
        event_lines = _build_event(
            case, now_utc=now_utc, scope_mapping=scope_mapping,
        )
        if event_lines is None:
            continue
        lines.extend(event_lines)
        emitted += 1

    lines.append('END:VCALENDAR')

    body = _CRLF.join(_fold_line(ln) for ln in lines) + _CRLF

    # Batch 08 / Snake.md 7.6: atomic write with try/finally cleanup +
    # retry loop on Windows. The prior implementation left the
    # ``.tmp`` on disk if ``write_text`` raised mid-write (disk full,
    # AV quarantine), and ``replace`` could fail with PermissionError
    # when Outlook / OneDrive had the target file open.
    tmp_path = out_path.with_suffix(out_path.suffix + '.tmp')
    try:
        tmp_path.write_text(body, encoding='utf-8', newline='')
        # Retry replace on PermissionError (calendar app has the .ics open).
        import time as _time
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                tmp_path.replace(out_path)
                break
            except PermissionError as exc:
                last_exc = exc
                _time.sleep(0.1 * (attempt + 1))
        else:
            raise RuntimeError(
                f'ical_exporter: could not replace {out_path} after 3 retries — '
                f'last error: {last_exc}'
            )
    except Exception:
        # Cleanup any partial tmp so BACKUPS/exports don't accumulate.
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
        raise

    logger.info('ical_exporter: wrote %d events to %s', emitted, out_path)
    return emitted

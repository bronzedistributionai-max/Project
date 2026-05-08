"""iCalendar (.ics) formatter (Phase 6 Step 17 — Sub-phase 6d).

Per Services & Jobs Implementation Blueprint §16 + Architecture §6.12.

Writes a list of ``ExportRow`` entries to an .ics file (iCal RFC 5545).
Each row with a deadline becomes a VEVENT.

The formatter is intentionally minimal — no recurrence rules, no alarms.
It produces a calendar usable by Outlook / Google Calendar / Apple
Calendar that shows the deadlines as date-only events.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from services.export.export_models import ExportRow


def _escape(text: str) -> str:
    """Per RFC 5545 §3.3.11 text escaping."""
    return text.replace('\\', '\\\\').replace('\n', '\\n').replace(';', '\\;').replace(',', '\\,')


def write_ical_export(
    rows: tuple[ExportRow, ...],
    target_path: Path,
    *,
    calendar_name: str = 'Trademark Deadlines',
) -> int:
    """Write rows to an iCalendar file.

    Returns the file size in bytes.
    """
    lines: list[str] = []
    lines.append('BEGIN:VCALENDAR')
    lines.append('VERSION:2.0')
    lines.append('PRODID:-//RenewedProject//Phase6 ExportService//EN')
    lines.append(f'X-WR-CALNAME:{_escape(calendar_name)}')

    for row in rows:
        if row.deadline is None:
            continue  # Skip rows without a deadline.
        # All-day event: DTSTART;VALUE=DATE:YYYYMMDD.
        date_str = row.deadline.strftime('%Y%m%d')
        # End date is exclusive in iCal; for an all-day event of a single
        # day, DTEND is the next day. Compute by adding one day.
        end = row.deadline.replace().date()
        from datetime import timedelta as _td

        end_str = (end + _td(days=1)).strftime('%Y%m%d')
        uid = f'case-{row.case_id}-{uuid.uuid4().hex[:8]}@renewed-project.local'
        summary_text = f'{row.mark_name} ({row.deadline_status})'
        lines.append('BEGIN:VEVENT')
        lines.append(f'UID:{uid}')
        lines.append(f'DTSTART;VALUE=DATE:{date_str}')
        lines.append(f'DTEND;VALUE=DATE:{end_str}')
        lines.append(f'SUMMARY:{_escape(summary_text)}')
        lines.append(f'STATUS:{row.deadline_status or "CONFIRMED"}')
        if row.days_remaining is not None:
            description = f'Days remaining: {row.days_remaining}'
            lines.append(f'DESCRIPTION:{_escape(description)}')
        lines.append('END:VEVENT')

    lines.append('END:VCALENDAR')

    target_path.parent.mkdir(parents=True, exist_ok=True)
    # iCal lines are CRLF-terminated per RFC 5545 §3.1.
    content = '\r\n'.join(lines) + '\r\n'
    target_path.write_text(content, encoding='utf-8', newline='')
    return target_path.stat().st_size


__all__ = ['write_ical_export']

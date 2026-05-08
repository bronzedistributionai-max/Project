"""
ui/redesign/detail_window.py — Display details of cases close to deadline with dynamic colors.
"""

from __future__ import annotations
import logging

from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)
from PyQt6.QtCore import Qt, QTimer

from ui import theme
from modules import cases_db
from ui.base_window import BaseWindow
from utils import colors
from utils.deadline_status import DeadlineStatus
from utils.setting_keys import Events
import weakref

logger = logging.getLogger(__name__)


class DetailWindow(BaseWindow):
    """Details window for due cases."""

    def __init__(self, candidates: list[dict], header_text: str | None = None) -> None:
        super().__init__(
            events_to_subscribe=[
                (Events.SETTINGS_CHANGED, self._on_settings_changed),
                (Events.CASE_UPDATED, self._on_case_updated),
            ]
        )
        self._candidates = candidates
        self._custom_header_text = header_text
        self._case_frames: list[tuple[QFrame, dict]] = []
        self._open_edit_forms: dict[int, QWidget] = {}
        self.setWindowTitle('Due Cases Details')
        self.resize(750, 560)
        self.setMinimumSize(650, 420)
        self._build_ui()

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW)

        count = len(self._candidates)
        if self._custom_header_text:
            header_text = self._custom_header_text
        else:
            header_text = (
                'One case needs your attention'
                if count == 1
                else f'{count} cases need your attention'
            )

        # Header card
        hdr = QFrame()
        hdr.setStyleSheet(theme.card_style())
        hdr_layout = QVBoxLayout(hdr)
        hdr_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)
        hdr_lbl = QLabel(header_text)
        hdr_lbl.setStyleSheet(
            f"color: {theme.TEXT_ACCENT}; font: bold 18pt 'Segoe UI';")
        hdr_layout.addWidget(hdr_lbl)
        main_layout.addWidget(hdr)

        # Scroll area
        self._scroll_area = QScrollArea()
        scroll_area = self._scroll_area
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet(
            f'QScrollArea {{ background-color: {theme.BG_PRIMARY}; border: none; }}')
        self._scroll_content = QWidget()
        self._scroll_layout = QVBoxLayout(self._scroll_content)
        self._scroll_layout.setContentsMargins(0, 0, 0, 0)
        self._scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_area.setWidget(self._scroll_content)
        main_layout.addWidget(scroll_area, 1)

        for case in self._candidates:
            frame = self._build_case_row(case)
            self._case_frames.append((frame, case))

        # Close button
        btn_outer = QWidget()
        btn_outer_layout = QHBoxLayout(btn_outer)
        btn_outer_layout.setContentsMargins(0, 14, 0, 14)
        close_btn = QPushButton('Close')
        close_btn.setStyleSheet(theme.secondary_btn_style())
        close_btn.setFixedWidth(theme.BTN_WIDTH_MD)
        close_btn.setAccessibleName('Close details window')
        close_btn.clicked.connect(self.close)
        btn_outer_layout.addWidget(close_btn)
        btn_outer_layout.addStretch()
        main_layout.addWidget(btn_outer)

    def _build_case_row(self, case: dict) -> QFrame:
        # F-015 fix: resolve essential columns via column_meta_db so
        # rows from a workspace that maps the trademark / country /
        # app_no / deadline roles to non-default physical columns
        # display correctly. Hardcoding 'mark_text', 'country', etc.
        # silently hid data for any user who customised columns in the
        # v17 law workspace.
        from modules.column_meta_db import get_column_for_role_safe
        # F-014 audit fix: pass the case's own scope so cross-workspace
        # cases resolve the correct column names.
        _scope = case.get('scope')
        tm_col = get_column_for_role_safe('trademark_name', scope=_scope)
        country_col = get_column_for_role_safe('country', scope=_scope)
        app_col = get_column_for_role_safe('app_no', scope=_scope)

        status = case.get('deadline_status')
        status_color = colors.get_row_color(status) if status is not None else theme.BG_ROW_FALLBACK

        row = QFrame()
        row.setStyleSheet(
            f'QFrame {{ background-color: {theme.BG_CARD};'
            f' border: 2px solid {status_color};'
            f' border-radius: {theme.CARD_CORNER}px; }}')
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)

        # Left content
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(theme.PAD_CARD_X, 12, theme.PAD_CARD_X, 12)

        # Line 1: Title
        mark_text = case.get(tm_col) or '—'
        country = (case.get(country_col) or '').strip()
        title_text = f'{mark_text}  —  {country}' if country else mark_text
        row.setAccessibleName(f'Case: {title_text}')
        title_lbl = QLabel(title_text)
        title_lbl.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: bold 15pt 'Segoe UI';")
        content_layout.addWidget(title_lbl)

        # Line 2: Technical details
        tech = []
        if case.get(app_col):
            tech.append(str(case[app_col]))
        if case.get('transaction_type'):
            tech.append(str(case['transaction_type']))
        if case.get('classes'):
            tech.append(f"Classes {case['classes']}")
        if tech:
            tech_lbl = QLabel(' | '.join(tech))
            tech_lbl.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
            content_layout.addWidget(tech_lbl)

        # Line 3: Deadline
        deadline_lbl = QLabel(self._format_deadline_text(case))
        deadline_lbl.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
        content_layout.addWidget(deadline_lbl)

        # Line 4: Status and owner
        info = []
        if case.get('status_name'):
            info.append(f"Status: {case['status_name']}")
        if case.get('owner_name'):
            info.append(f"Owner: {case['owner_name']}")
        if info:
            info_lbl = QLabel(' | '.join(info))
            info_lbl.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
            content_layout.addWidget(info_lbl)

        row_layout.addWidget(content, 1)

        # Right side: days remaining + edit button
        right = QWidget()
        right_layout = QHBoxLayout(right)
        right_layout.setContentsMargins(0, 12, theme.PAD_CARD_X, 12)

        days = case.get('days_remaining')
        if days is not None:
            days_widget = QWidget()
            days_widget.setFixedWidth(80)
            days_layout = QVBoxLayout(days_widget)
            days_layout.setContentsMargins(0, 0, 0, 0)

            days_num = QLabel(str(abs(days)))
            days_num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            days_num.setStyleSheet(
                f"color: {theme.TEXT_ACCENT}; font: bold 22pt 'Segoe UI';")
            days_layout.addWidget(days_num)

            days_text = QLabel(
                'days remaining' if days >= 0 else 'days past deadline')
            days_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
            days_text.setStyleSheet(
                f"color: {theme.TEXT_MUTED}; font: 10pt 'Segoe UI';")
            days_text.setWordWrap(True)
            days_layout.addWidget(days_text)

            # Status text badge for color-blind accessibility
            status_text_map = {
                DeadlineStatus.EXPIRED: 'EXPIRED',
                DeadlineStatus.DANGER: 'DANGER',
                DeadlineStatus.WARNING: 'WARNING',
                DeadlineStatus.SAFE: 'SAFE',
                DeadlineStatus.NA: 'N/A',
            }
            badge_text = status_text_map.get(status, '')
            if badge_text:
                badge = QLabel(badge_text)
                badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                badge.setStyleSheet(
                    f"color: {status_color}; font: bold 9pt 'Segoe UI';")
                days_layout.addWidget(badge)

            right_layout.addWidget(days_widget)

        edit_btn = QPushButton('Edit')
        edit_btn.setStyleSheet(theme.primary_btn_style())
        edit_btn.setFixedSize(80, theme.MIN_TOUCH_TARGET)
        edit_btn.setToolTip('Edit this case')
        edit_btn.setAccessibleName('Edit case')
        edit_btn.clicked.connect(lambda checked, c=case: self._on_edit_case(c))
        right_layout.addWidget(edit_btn)

        del_btn = QPushButton('Delete')
        del_btn.setStyleSheet(theme.danger_btn_style())
        del_btn.setFixedSize(80, theme.MIN_TOUCH_TARGET)
        del_btn.setToolTip('Delete this case')
        del_btn.setAccessibleName('Delete case')
        del_btn.clicked.connect(lambda checked, c=case: self._on_delete_case(c))
        right_layout.addWidget(del_btn)

        row_layout.addWidget(right)

        self._scroll_layout.addWidget(row)
        return row

    def _format_deadline_text(self, case: dict) -> str:
        # F-015 fix: resolve the deadline column via the role lookup
        # instead of hardcoding 'exp_date'.
        from modules.column_meta_db import get_column_for_role_safe
        deadline_col = get_column_for_role_safe('deadline', scope=case.get('scope'))
        if case.get('exp_date_is_na'):
            return 'Exp. date: N/A'
        exp_date = case.get(deadline_col) or '—'
        days = case.get('days_remaining')
        status = case.get('deadline_status')
        if status == DeadlineStatus.EXPIRED:
            return (
                f'Exp. date: {exp_date}  |  Expired {abs(days)} days ago'
                if days is not None
                else f'Exp. date: {exp_date}  |  Expired'
            )
        if status == DeadlineStatus.DANGER:
            return f'Exp. date: {exp_date}  |  Danger — {days} days remaining'
        if status == DeadlineStatus.WARNING:
            return f'Exp. date: {exp_date}  |  Warning — {days} days remaining'
        if status == DeadlineStatus.SAFE:
            return f'Exp. date: {exp_date}  |  Safe — {days} days remaining'
        return f'Exp. date: {exp_date}'

    def _on_edit_case(self, case: dict) -> None:
        """Open the edit form for the selected case."""
        case_id = case.get('id')
        if case_id and case_id in self._open_edit_forms:
            existing = self._open_edit_forms[case_id]
            if existing and not existing.isHidden():
                BaseWindow._bring_to_front(existing)
                return
        # Re-fetch fresh data from DB
        fresh = cases_db.get_case_by_id(case_id) if case_id else None
        from ui.redesign.record_form import RecordForm
        form = RecordForm(case=fresh or case, parent=self)
        form.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        if case_id:
            self._open_edit_forms[case_id] = form
            ref = weakref.ref(self)
            def _cleanup(_obj, cid=case_id):
                owner = ref()
                if owner is not None:
                    owner._open_edit_forms.pop(cid, None)
            form.destroyed.connect(_cleanup)
        BaseWindow._bring_to_front(form)
        form.show()

    def _on_delete_case(self, case: dict) -> None:
        """Delete a case via shared confirm_and_delete action."""
        from ui.common_actions import confirm_and_delete
        confirm_and_delete(case, self)

    def _on_case_updated(self, data=None) -> None:
        """Refresh displayed data after a case is edited.

        Batch 09 / Snake.md 5.4: the rebuild (``frame.deleteLater()``
        loop + ``_build_case_row`` recreates) is DEFERRED via
        ``QTimer.singleShot(0, ...)`` so this signal handler returns
        before any widget mutation. Rationale: ``CASE_UPDATED`` is
        typically published from the Edit button INSIDE a frame we're
        about to destroy. Destroying a widget whose click event is
        still propagating through Qt produces the classic "RuntimeError:
        wrapped C/C++ object has been deleted" crash. Deferring one
        event-loop tick lets the click path unwind first.
        """
        try:
            ids = [c.get('id') for c in self._candidates if c.get('id') is not None]
            if not ids:
                return
            fresh = [cases_db.get_case_by_id(cid) for cid in ids]
        except Exception as exc:
            logger.debug('_on_case_updated: could not reload cases: %s', exc)
            return
        cases_by_id = {c['id']: c for c in fresh if c is not None}
        updated_candidates = []
        for old_case in self._candidates:
            cid = old_case.get('id')
            if cid and cid in cases_by_id:
                updated_candidates.append(cases_by_id[cid])
        self._candidates = updated_candidates
        # Defer the actual rebuild so the current signal stack unwinds.
        QTimer.singleShot(0, self._rebuild_candidate_frames)

    def _rebuild_candidate_frames(self) -> None:
        """Batch 09 / Snake.md 5.4: the deferred rebuild. Runs on the
        next event-loop tick so the original signal handler has
        returned and any pending click on the old frames has
        propagated through Qt before we destroy them.
        """
        # Guard: the window may have closed between the deferred
        # scheduling and this callback firing.
        # UI-02 FIX (2026-04-17): PyQt6 ships sip under PyQt6.sip, not as
        # a top-level ``sip`` module. The previous import always raised
        # ImportError and the ``isdeleted(self)`` guard was dead code,
        # so a closed window silently attempted widget operations and
        # raised RuntimeError downstream.
        try:
            from PyQt6 import sip  # type: ignore[import]
            if sip.isdeleted(self):
                return
        except ImportError:
            # PyQt6-sip unavailable — extremely unusual; fall through
            # and rely on the per-operation RuntimeError guards below.
            pass
        if self._scroll_area is None:
            return
        try:
            scroll_pos = self._scroll_area.verticalScrollBar().value()
        except RuntimeError:
            return  # scroll area was torn down
        for frame, _ in self._case_frames:
            try:
                frame.setParent(None)
                frame.deleteLater()
            except Exception as exc:
                logger.debug(
                    '_rebuild_candidate_frames: error removing frame: %s', exc,
                )
        self._case_frames.clear()
        for case in self._candidates:
            frame = self._build_case_row(case)
            self._case_frames.append((frame, case))
        # Restore scroll position after the layout recomputes.
        def _restore_scroll() -> None:
            try:
                if self._scroll_area is None:
                    return
                self._scroll_area.verticalScrollBar().setValue(scroll_pos)
            except RuntimeError:
                pass  # scroll area deleted before the next tick
        QTimer.singleShot(0, _restore_scroll)

    def _on_settings_changed(self, data=None) -> None:
        self._reload_colors()

    def _reload_colors(self) -> None:
        for frame, case in self._case_frames:
            status = case.get('deadline_status')
            new_color = colors.get_row_color(status) if status is not None else theme.BG_ROW_FALLBACK
            try:
                frame.setStyleSheet(
                    f'QFrame {{ background-color: {theme.BG_CARD};'
                    f' border: 2px solid {new_color};'
                    f' border-radius: {theme.CARD_CORNER}px; }}')
            except Exception as exc:
                logger.debug('_reload_colors: skipping destroyed frame: %s', exc)

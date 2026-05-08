"""
ui/status_manager.py — Status type management interface (CRUD + color picker) — improved UI.
"""

from __future__ import annotations
import logging

from PyQt6.QtWidgets import (
    QCheckBox, QColorDialog, QDialog, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QKeySequence, QShortcut

from modules import status_db
from ui import theme
from ui.base_window import BaseWindow

logger = logging.getLogger(__name__)


class StatusManager(BaseWindow):
    """Status type management window (status_types)."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle('Manage Status Types')
        self.resize(600, 500)
        self.setMinimumSize(480, 380)
        self._scroll_layout: QVBoxLayout | None = None
        self._scroll_content: QWidget | None = None
        self._build_ui()
        self._load_statuses()

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, 14)

        # Header card
        hdr = QFrame()
        hdr.setStyleSheet(theme.card_style())
        hdr_layout = QHBoxLayout(hdr)
        hdr_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        title = QLabel('Status Types')
        title.setStyleSheet(
            f"color: {theme.TEXT_ACCENT}; font: bold 18pt 'Segoe UI';")
        hdr_layout.addWidget(title)
        hdr_layout.addStretch()

        add_btn = QPushButton('+ Add Status')
        add_btn.setStyleSheet(theme.success_btn_style())
        add_btn.setFixedWidth(theme.BTN_WIDTH_MD)
        add_btn.setAccessibleName('Add new status type')
        add_btn.clicked.connect(self._on_add)
        hdr_layout.addWidget(add_btn)
        main_layout.addWidget(hdr)

        # Scroll area
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet(
            f'QScrollArea {{ background-color: {theme.BG_PRIMARY}; border: none; }}')
        self._scroll_content = QWidget()
        self._scroll_layout = QVBoxLayout(self._scroll_content)
        self._scroll_layout.setContentsMargins(0, 0, 0, 0)
        self._scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_area.setWidget(self._scroll_content)
        main_layout.addWidget(scroll_area, 1)

        # Button bar
        btn_bar = QWidget()
        btn_bar_layout = QHBoxLayout(btn_bar)
        btn_bar_layout.setContentsMargins(0, 14, 0, 0)
        btn_bar_layout.addStretch()
        close_btn = QPushButton('Close')
        close_btn.setStyleSheet(theme.secondary_btn_style())
        close_btn.setFixedWidth(theme.BTN_WIDTH_SM)
        close_btn.clicked.connect(self.close)
        btn_bar_layout.addWidget(close_btn)
        main_layout.addWidget(btn_bar)

    def _load_statuses(self) -> None:
        statuses = status_db.get_all()
        if not statuses:
            empty_container = QWidget()
            empty_layout = QVBoxLayout(empty_container)
            empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_icon = QLabel('🏷️')
            empty_icon.setStyleSheet("font-size: 36pt;")
            empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(empty_icon)
            empty_lbl = QLabel('No status types defined')
            empty_lbl.setStyleSheet(
                f"color: {theme.TEXT_PRIMARY}; font: bold 14pt 'Segoe UI';")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(empty_lbl)
            hint_lbl = QLabel('Click "+ Add Status" to create your first status type.')
            hint_lbl.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
            hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(hint_lbl)
            self._scroll_layout.addWidget(empty_container)
            return
        for status in statuses:
            self._build_status_row(status)

    def _refresh_list(self) -> None:
        while self._scroll_layout.count():
            item = self._scroll_layout.takeAt(0)
            if item.widget():
                # F-017 fix: remove from layout immediately by unparenting,
                # then schedule C++ deletion. This prevents Qt from computing
                # layout geometry with both old and new widgets present.
                item.widget().setParent(None)
                item.widget().deleteLater()
        self._load_statuses()

    def _build_status_row(self, status: dict) -> None:
        color = status.get('color_hex') or theme.COLOR_STATUS_DEFAULT
        monitored = status.get('is_monitored', 0)

        row = QFrame()
        row.setStyleSheet(theme.card_style())
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        # Color box
        color_box = QFrame()
        color_box.setFixedSize(24, 24)
        color_box.setStyleSheet(
            f'QFrame {{ background-color: {color}; border-radius: 5px; }}')
        row_layout.addWidget(color_box)

        # Name
        name_lbl = QLabel(status['name'])
        name_lbl.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: bold 15pt 'Segoe UI';")
        row_layout.addWidget(name_lbl)

        # Monitor status
        monitor_text = '  Monitored' if monitored else '  Not Monitored'
        mon_color = theme.STATUS_SUCCESS if monitored else theme.TEXT_MUTED
        mon_lbl = QLabel(monitor_text)
        mon_lbl.setStyleSheet(
            f"color: {mon_color}; font: 11pt 'Segoe UI';")
        row_layout.addWidget(mon_lbl)

        row_layout.addStretch()

        # Edit button
        edit_btn = QPushButton('Edit')
        edit_btn.setStyleSheet(theme.primary_btn_style())
        edit_btn.setFixedWidth(75)
        edit_btn.setAccessibleName(f"Edit status {status['name']}")
        edit_btn.clicked.connect(lambda checked, s=status: self._on_edit(s))
        row_layout.addWidget(edit_btn)

        # Delete button
        del_btn = QPushButton('Delete')
        del_btn.setStyleSheet(theme.danger_btn_style())
        del_btn.setFixedWidth(75)
        del_btn.setAccessibleName(f"Delete status {status['name']}")
        del_btn.clicked.connect(lambda checked, s=status: self._on_delete(s))
        row_layout.addWidget(del_btn)

        self._scroll_layout.addWidget(row)

    def _on_add(self) -> None:
        self._show_edit_dialog(status=None)

    def _on_edit(self, status: dict) -> None:
        self._show_edit_dialog(status=status)

    def _on_delete(self, status: dict) -> None:
        name = status['name']
        # UI-01 FIX (2026-04-17): explicit Yes|No with default=No so an
        # accidental Enter/Space press does not destroy a status that is
        # likely linked to historical records. Matches the hardening
        # applied to other destructive dialogs (common_actions.py, etc).
        reply = QMessageBox.question(
            self, 'Confirm Delete',
            f"Are you sure you want to delete the status '{name}'?\n\n"
            "You will not be able to delete it if it is linked to existing cases.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            status_db.delete(status['id'])
            self._refresh_list()
            # status_db already publishes STATUSES_CHANGED
        except Exception:
            QMessageBox.critical(
                self, 'Delete Error',
                f"Cannot delete the status '{name}'.\n"
                "It is linked to existing cases.\n\n"
                "To delete this status, first change or remove it\n"
                "from all cases that use it.",
            )

    def _show_edit_dialog(self, status: dict | None) -> None:
        is_new = status is None
        dialog = QDialog(self)
        dialog.setWindowTitle('Add New Status' if is_new else f"Edit: {status['name']}")
        dialog.resize(400, 340)
        dialog.setMinimumSize(360, 300)
        dialog.setModal(True)

        current_name = status['name'] if status else ''
        current_color = status['color_hex'] if status else theme.COLOR_STATUS_DEFAULT
        current_monitored = status['is_monitored'] if status else 1

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(
            theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW, theme.PAD_WINDOW)

        # Card
        card = QFrame()
        card.setStyleSheet(theme.card_style())
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(
            theme.PAD_CARD_X, theme.PAD_CARD_Y, theme.PAD_CARD_X, theme.PAD_CARD_Y)

        # Name
        name_label = QLabel('Status Name:')
        name_label.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 12pt 'Segoe UI';")
        card_layout.addWidget(name_label)

        name_entry = QLineEdit()
        name_entry.setStyleSheet(theme.entry_style())
        name_entry.setFixedWidth(330)
        name_entry.setText(current_name)
        name_entry.setFocus()
        card_layout.addWidget(name_entry)

        # Color
        color_label = QLabel('Color:')
        color_label.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 12pt 'Segoe UI';")
        card_layout.addWidget(color_label)

        color_row = QWidget()
        color_row_layout = QHBoxLayout(color_row)
        color_row_layout.setContentsMargins(0, 0, 0, 0)

        color_var = [current_color]
        color_preview = QFrame()
        color_preview.setFixedSize(28, 28)
        color_preview.setStyleSheet(
            f'QFrame {{ background-color: {current_color}; border-radius: 5px; }}')
        color_row_layout.addWidget(color_preview)

        color_hex_lbl = QLabel(current_color)
        color_hex_lbl.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font: 11pt 'Segoe UI';")
        color_row_layout.addWidget(color_hex_lbl)

        def _choose_color():
            result = QColorDialog.getColor(
                QColor(color_var[0]), dialog, 'Pick Status Color')
            if result.isValid():
                color_var[0] = result.name()
                color_preview.setStyleSheet(
                    f'QFrame {{ background-color: {result.name()}; border-radius: 5px; }}')
                color_hex_lbl.setText(result.name())

        pick_btn = QPushButton('Pick Color')
        pick_btn.setStyleSheet(theme.secondary_btn_style())
        pick_btn.setFixedWidth(110)
        pick_btn.clicked.connect(_choose_color)
        color_row_layout.addWidget(pick_btn)
        color_row_layout.addStretch()

        card_layout.addWidget(color_row)

        # Monitor checkbox
        monitor_cb = QCheckBox('Monitor — send notifications for cases with this status')
        monitor_cb.setChecked(bool(current_monitored))
        monitor_cb.setStyleSheet(
            f"color: {theme.TEXT_PRIMARY}; font: 12pt 'Segoe UI';")
        card_layout.addWidget(monitor_cb)

        # Button bar
        btn_bar = QWidget()
        btn_bar_layout = QHBoxLayout(btn_bar)
        btn_bar_layout.setContentsMargins(0, 18, 0, 0)

        def _save():
            new_name = name_entry.text().strip()
            if not new_name:
                QMessageBox.warning(dialog, 'Validation', 'Status name is required.')
                return
            try:
                if is_new:
                    status_db.add(new_name, color_var[0], int(monitor_cb.isChecked()))
                else:
                    status_db.update(
                        status['id'], name=new_name,
                        color_hex=color_var[0],
                        is_monitored=int(monitor_cb.isChecked()),
                    )
                action = 'added' if is_new else 'updated'
                dialog.accept()
                self._refresh_list()
                QMessageBox.information(self, 'Success', f'Status "{new_name}" {action} successfully.')
                # status_db already publishes STATUSES_CHANGED
            except Exception:
                QMessageBox.critical(
                    dialog, 'Save Error',
                    f"Could not save the status '{new_name}'.\n"
                    "The name may already exist.",
                )

        name_entry.returnPressed.connect(_save)
        QShortcut(QKeySequence('Ctrl+S'), dialog).activated.connect(_save)

        save_btn = QPushButton('Save')
        save_btn.setStyleSheet(theme.success_btn_style())
        save_btn.setFixedWidth(110)
        save_btn.clicked.connect(_save)
        btn_bar_layout.addWidget(save_btn)

        cancel_btn = QPushButton('Cancel')
        cancel_btn.setStyleSheet(theme.secondary_btn_style())
        cancel_btn.setFixedWidth(110)
        cancel_btn.clicked.connect(dialog.reject)
        btn_bar_layout.addWidget(cancel_btn)
        btn_bar_layout.addStretch()

        card_layout.addWidget(btn_bar)
        layout.addWidget(card)

        dialog.exec()


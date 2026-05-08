"""ui/first_run_dialog.py
============================================================================
First-run setup wizard (R3-4 + Patch 1 #19).

Shown by main.py BEFORE the main window when app_config.json is missing,
and re-openable later through the Help menu so returning users can revisit
the overview and sample-data loader.

Pages:
    1. Welcome     — mission statement + three key features
    2. Role        — standalone / server / client, with the same client
                     connection fields the pre-wizard version carried,
                     including a live Test-Connection probe.
    3. Sample Data — optional DEMO_ dataset (standalone / server only;
                     skipped in client mode because the client has no
                     local database).
    4. Summary     — final review before saving app_config.json.

The top-level class name (``FirstRunDialog``) and the static helper
``FirstRunDialog.write_config`` are preserved because existing tests
and main.py both use them by name.
"""

from __future__ import annotations

import json
import logging
import secrets
import socket
from pathlib import Path
from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QDialog, QDialogButtonBox,
    QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QRadioButton,
    QSpinBox, QVBoxLayout, QWizard, QWizardPage,
)

from utils.app_config import APP_VERSION
from utils.helpers import BASE_DIR

logger = logging.getLogger(__name__)


# ── F-012 (2026-04-24): client UNC paths derive from the RPC-validated
# host, NEVER from a discovery reply's ``hostname`` field ─────────────
def _client_unc_paths_from_host(host: str) -> tuple[str, str]:
    """Return ``(files_root_unc, staging_unc)`` derived from ``host``.

    The returned UNCs point at the SAME machine the client will reach
    over RPC (``/health`` validates the token against exactly this
    ``host``), so a split-brain "RPC to real server, SMB to attacker"
    configuration is no longer constructible from a forged discovery
    reply's ``hostname`` field.

    F-012 (2026-04-24): pre-fix ``_on_discover_servers`` built these
    UNCs from ``chosen.get('hostname') or chosen['host']``. The
    ``hostname`` slot is attacker-controlled in a spoofed UDP reply
    with no authentication on the discovery protocol, so an attacker
    could steer SMB traffic away from the legitimate server while
    leaving the RPC pair valid. The fix is to trust ONLY the ``host``
    field — the same value the user subsequently validates via
    /health with the shared token.
    """
    return (
        rf'\\{host}\TMFiles\case_files',
        rf'\\{host}\TMFiles\_staging',
    )


# ── Test Connection probe (extracted top-level for testability) ─────────
def probe_health(host: str, port: int, token: str | None) -> dict:
    """Probe /health on (host, port) — try HTTPS first, fall back to HTTP.

    Wizard-bug fix (2026-04-20): F-26 made ``tls_required=True`` the
    default for non-loopback binds, so a fresh server install runs on
    HTTPS with a self-signed cert. The wizard's old "always-HTTP"
    probe sent plain HTTP to the HTTPS port → server's TLS handler
    closed the connection without responding → user saw the cryptic
    "Remote end closed connection without response".

    Discovery already worked because it goes through UDP + the F-12
    TLS-handshake fingerprint extraction. Only this Test Connection
    probe was still hardcoded to ``http://``.

    Algorithm (mechanical, no implicit policy):
      1. Try HTTPS with ``verify=False`` (the wizard hasn't pinned a
         cert yet — the pin is locked in AFTER the user clicks Next).
      2. On success → return immediately with ``scheme='https'``.
      3. On failure that LOOKS like a protocol mismatch (SSLError,
         "Remote end closed", wrong-version, etc.) → fall through.
      4. On any OTHER failure (DNS, refused, timeout) → terminal,
         report the HTTPS error.
      5. Try HTTP. On success → ``scheme='http'``. On failure →
         report the ORIGINAL HTTPS error (more diagnostic).

    Returns:
        dict with keys:
          - ``host``, ``port``: echoed back from arguments.
          - ``scheme``: 'https' or 'http' (which one was used /
            attempted last).
          - ``status_code``: HTTP status (only on success).
          - ``body``: parsed JSON body (only when status_code == 200).
          - ``error``: error string (only on failure).

    Tests pin this contract in
    ``tests/test_first_run_dialog_probe_health.py``.
    """
    import requests
    import urllib3 as _urllib3
    _urllib3.disable_warnings(_urllib3.exceptions.InsecureRequestWarning)

    payload: dict = {'host': host, 'port': port}
    hdrs = {'Authorization': f'Bearer {token}'} if token else None
    https_url = f'https://{host}:{port}/health'
    http_url = f'http://{host}:{port}/health'

    def _do_get(url: str, *, verify: bool) -> tuple[int, dict, str | None]:
        try:
            r = requests.get(url, timeout=5, headers=hdrs, verify=verify)
        except Exception as exc:
            return 0, {}, f'{type(exc).__name__}: {exc}'
        try:
            body = r.json() if r.status_code == 200 else {}
        except Exception:
            body = {}
        return r.status_code, body, None

    code, body, err = _do_get(https_url, verify=False)
    if err is None:
        payload['scheme'] = 'https'
        payload['status_code'] = code
        payload['body'] = body
        return payload

    err_lower = err.lower()
    looks_like_protocol_mismatch = (
        'sslerror' in err_lower
        or 'remote end closed' in err_lower
        or 'wrong version' in err_lower
        or 'unknown protocol' in err_lower
    )
    if not looks_like_protocol_mismatch:
        payload['scheme'] = 'https'
        payload['error'] = err
        return payload

    code, body, err2 = _do_get(http_url, verify=True)
    if err2 is None:
        payload['scheme'] = 'http'
        payload['status_code'] = code
        payload['body'] = body
    else:
        payload['scheme'] = 'https'
        payload['error'] = err  # original HTTPS error is more diagnostic
    return payload


def probe_client_connection(
    host: str,
    port: int,
    token: str | None,
    staging_unc: str | None,
) -> dict:
    """Wizard preflight for BOTH RPC health and the SMB staging share.

    Issue 5 follow-up (2026-04-22): the old Test Connection checked
    only ``/health`` over HTTP(S). That could show "all checks passed"
    even when the client had never authenticated to the SMB share
    backing ``staging_unc``. The first Excel import then failed later
    with ``WinError 1326`` during ``upload_staging.stage_for_upload`` â€”
    a misleading split-brain where RPC was healthy but the actual file
    path for imports was unusable.

    This helper keeps the checks intentionally asymmetric:
      * ``probe_health()`` proves RPC reachability + auth + version.
      * ``upload_staging.probe_share_access()`` proves the configured
        UNC staging root is reachable with the CURRENT Windows SMB
        credentials.

    KNOWN LIMITATION:
    The share probe is read-only. It does NOT create a temp file, so it
    proves reachability/authentication/existence but not every possible
    write-path issue (disk full, quota, ACL drift on a subdirectory).
    """
    payload = probe_health(host, port, token)
    if payload.get('error') or payload.get('status_code') != 200:
        return payload

    if staging_unc:
        from utils import upload_staging
        # 2026-04-23: use the classified probe so the dialog can show
        # a tailored remediation message per failure mode (network,
        # share-not-found, credentials, subfolder-missing) instead of
        # a single generic "FAIL: <raw exception text>" line.
        # ``probe_share_access_classified`` never raises — the result
        # is always a ``ShareProbeResult``.
        result = upload_staging.probe_share_access_classified(staging_unc)
        if not result.ok:
            payload['share_error'] = result.user_message
            payload['share_status'] = result.status.value
            # Keep the raw technical detail in the payload so a future
            # "show details" expander or support log capture can
            # surface the underlying exception text without re-running
            # the probe.
            payload['share_detail'] = result.technical_detail
    return payload


# ── Page 1: Welcome ─────────────────────────────────────────────────────
class _WelcomePage(QWizardPage):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle('Welcome to Trademark Monitor')
        self.setSubTitle(
            'Track trademark cases, never miss a renewal deadline, and '
            'share data with clients — all from one place.'
        )
        layout = QVBoxLayout(self)
        features = QLabel(
            '<h3>What you can do:</h3>'
            '<ul>'
            '<li><b>Manage cases</b> — full trademark details, attachments, '
            'and history.</li>'
            '<li><b>Smart deadlines</b> — colour-coded alerts before renewal '
            'windows close.</li>'
            '<li><b>Excel &amp; calendar export</b> — share with clients '
            'or sync to Outlook / Google Calendar.</li>'
            '</ul>'
            '<p>This setup takes about a minute.</p>'
        )
        features.setWordWrap(True)
        features.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(features)


# ── Page 2: Role + client config ────────────────────────────────────────
class _RolePage(QWizardPage):
    """Role selection with inline client-mode fields.

    The client fields are always constructed but hidden unless the user
    picks ``client``. This keeps the Qt form layout stable while still
    collecting every piece of data the legacy single-page dialog did.
    """

    def __init__(self) -> None:
        super().__init__()
        self.setTitle('Choose how this PC will run')
        self.setSubTitle(
            'You can change this later by editing app_config.json.'
        )
        layout = QVBoxLayout(self)

        # Build the button group first WITHOUT connecting the toggled
        # signal — otherwise setChecked(True) at the end would trigger
        # _refresh_visibility() before ``_client_group`` and
        # ``_server_info`` have been constructed (AttributeError at
        # init time).
        self._role_buttons = QButtonGroup(self)
        for value, title, desc in [
            ('standalone', 'Standalone',
             'Only this PC. Single-user — recommended for most users.'),
            ('server', 'Server',
             'This PC hosts the shared database for the office.'),
            ('client', 'Client',
             'Connect to an existing server PC on the LAN.'),
        ]:
            rb = QRadioButton(title)
            rb.setProperty('role_value', value)
            self._role_buttons.addButton(rb)
            layout.addWidget(rb)
            d = QLabel('    ' + desc)
            d.setStyleSheet('color: gray; font-size: 10pt;')
            layout.addWidget(d)
        # Default: standalone. Set BEFORE the visibility signal is wired.
        self._role_buttons.buttons()[0].setChecked(True)

        # ── Client connection group (visible only when client selected) ──
        self._client_group = QGroupBox('Client connection')
        client_v = QVBoxLayout(self._client_group)

        # Quick-fill row: zero-config helpers above the manual form. Most
        # users should pick one of these and never touch the fields below.
        quick_row = QHBoxLayout()
        self._discover_btn = QPushButton('🔍 Discover Servers on LAN')
        self._discover_btn.clicked.connect(self._on_discover_servers)
        self._paste_invite_btn = QPushButton('📋 Paste Invite Code')
        self._paste_invite_btn.clicked.connect(self._on_paste_invite)
        quick_row.addWidget(self._discover_btn)
        quick_row.addWidget(self._paste_invite_btn)
        client_v.addLayout(quick_row)

        form = QFormLayout()
        self._server_host = QLineEdit('192.168.1.10')
        self._server_port = QSpinBox()
        self._server_port.setRange(1024, 65535)
        self._server_port.setValue(8765)
        self._token = QLineEdit()
        self._token.setEchoMode(QLineEdit.EchoMode.Password)
        self._token.setPlaceholderText('Shared token from the server PC')
        self._files_root_unc = QLineEdit(r'\\SERVER-PC\TMFiles\case_files')
        self._staging_unc = QLineEdit(r'\\SERVER-PC\TMFiles\_staging')
        self._staging_local = QLineEdit(r'C:\TrademarkFiles\_staging')
        form.addRow('Server host / IP:', self._server_host)
        form.addRow('Server port:', self._server_port)
        form.addRow('Shared token:', self._token)
        form.addRow('Files root (UNC):', self._files_root_unc)
        form.addRow('Staging UNC:', self._staging_unc)
        form.addRow('Staging local (server view):', self._staging_local)
        test_btn = QPushButton('Test Connection')
        test_btn.clicked.connect(self._on_test_connection)
        form.addRow(test_btn)
        client_v.addLayout(form)
        layout.addWidget(self._client_group)

        # ── Server-mode group (visible only when server selected) ────────
        self._server_group = QGroupBox('Server setup')
        server_v = QVBoxLayout(self._server_group)
        self._server_info = QLabel(
            'A random 32-character token will be generated and saved to '
            'app_config.json. After Finish you will see an Invite Code to '
            'share with each client PC.'
        )
        self._server_info.setWordWrap(True)
        self._server_info.setStyleSheet('color: #555; font-size: 10pt;')
        server_v.addWidget(self._server_info)

        self._auto_setup_btn = QPushButton(
            '🔧 Auto-Setup (folders + share + firewall)'
        )
        self._auto_setup_btn.setToolTip(
            'Creates C:\\TrademarkFiles, publishes the SMB share, and '
            'opens TCP 8765 in Windows Firewall. Triggers ONE UAC prompt.'
        )
        self._auto_setup_btn.clicked.connect(self._on_auto_setup)
        server_v.addWidget(self._auto_setup_btn)

        self._auto_setup_status = QLabel('')
        self._auto_setup_status.setWordWrap(True)
        self._auto_setup_status.setStyleSheet('color: #555; font-size: 10pt;')
        server_v.addWidget(self._auto_setup_status)
        layout.addWidget(self._server_group)

        # Now that every visibility target exists, wire the signal and
        # run one synchronous refresh so the initial state matches the
        # default selection.
        for btn in self._role_buttons.buttons():
            btn.toggled.connect(self._refresh_visibility)
        self._refresh_visibility()

    def _refresh_visibility(self) -> None:
        role = self.selected_role()
        self._client_group.setVisible(role == 'client')
        self._server_group.setVisible(role == 'server')

    # ── Server-side: one-click Windows automation ───────────────────────
    def _on_auto_setup(self) -> None:
        """Trigger the elevated batch that creates folders, the SMB share,
        and the firewall rule. Shown only in server mode."""
        from utils import server_setup
        if not server_setup.is_supported():
            QMessageBox.information(
                self, 'Auto-Setup',
                'Auto-Setup is only available on Windows. On other '
                'platforms create the folders + share + firewall manually '
                '— see DEPLOY.md §3.',
            )
            return
        self._auto_setup_btn.setEnabled(False)
        self._auto_setup_btn.setText('Working… (accept the UAC prompt)')
        QApplication.processEvents()
        try:
            result = server_setup.configure_server_machine()
        finally:
            self._auto_setup_btn.setEnabled(True)
            self._auto_setup_btn.setText(
                '🔧 Auto-Setup (folders + share + firewall)'
            )
        if result.ok:
            self._auto_setup_status.setStyleSheet(
                'color: #1d6f42; font-size: 10pt;'
            )
            self._auto_setup_status.setText('✓ ' + result.message)
        else:
            self._auto_setup_status.setStyleSheet(
                'color: #b00020; font-size: 10pt;'
            )
            self._auto_setup_status.setText('✗ ' + result.message)
            QMessageBox.warning(self, 'Auto-Setup', result.message)

    # ── Worker teardown (called by FirstRunDialog.closeEvent) ────────────
    def _wait_workers_on_close(self) -> None:
        """Ensure ``_DiscoverWorker`` / ``_TestWorker`` finish before the
        page is destroyed.

        Without this, a worker thread whose HTTP / UDP probe is still in
        flight when the user cancels the wizard will later emit its
        ``done`` signal onto slots that touch ``self`` (the page) and
        the button captured by ``sender`` — both of which have had
        their C++ objects deleted. The slot then crashes with
        ``RuntimeError: wrapped C/C++ object has been deleted``.

        Order matters: disconnect FIRST so a worker that finishes during
        ``wait()`` cannot re-enter ``_finish`` before we tear down; then
        wait with a timeout that comfortably exceeds the worker's own
        network timeout (5 s for HTTP probe, 2 s for UDP discovery) so
        we almost always get a clean join.
        """
        for attr in ('_discover_worker', '_test_worker'):
            worker = getattr(self, attr, None)
            if worker is None:
                continue
            try:
                worker.done.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                if worker.isRunning() and not worker.wait(6000):
                    logger.warning(
                        'first_run_dialog: %s did not finish within 6s on '
                        'close — leaving it to Qt GC (signal is disconnected '
                        'so no slot can fire on a destroyed page)', attr,
                    )
            except RuntimeError:
                # Worker's C++ object already gone — nothing to wait on.
                pass
            try:
                setattr(self, attr, None)
            except RuntimeError:
                pass

    # ── Client-side: discover servers via UDP broadcast ─────────────────
    def _on_discover_servers(self) -> None:
        """Broadcast a discovery probe and let the user pick from the
        replies."""
        from PyQt6.QtCore import QThread

        class _DiscoverWorker(QThread):
            done = pyqtSignal(list)

            def run(self) -> None:
                try:
                    from utils import lan_discovery
                    results = lan_discovery.discover(timeout=2.0)
                except Exception:
                    results = []
                self.done.emit(results)

        if getattr(self, '_discover_worker', None) is not None:
            return
        worker = _DiscoverWorker()
        self._discover_worker = worker
        original = self._discover_btn.text()
        self._discover_btn.setText('Searching…')
        self._discover_btn.setEnabled(False)

        def _finish(results: list) -> None:
            # Guard against the wizard closing mid-probe (the page's C++
            # object may already be gone even though the worker finished
            # cleanly). ``_wait_workers_on_close`` normally disconnects
            # this slot first, but the signal can still slip through if
            # the close ordering differs on some Qt platforms.
            try:
                from PyQt6 import sip  # type: ignore
                if sip.isdeleted(self):
                    return
            except Exception:
                pass
            try:
                self._discover_btn.setText(original)
                self._discover_btn.setEnabled(True)
            except RuntimeError:
                return  # button already destroyed with the page
            self._discover_worker = None
            if not results:
                QMessageBox.information(
                    self, 'Discover Servers',
                    'No TrademarkMonitor servers responded on this LAN.\n\n'
                    'Make sure the server PC is running, and that UDP '
                    '8766 is allowed through the server\'s firewall. As a '
                    'fallback, ask the admin for an Invite Code.',
                )
                return
            picker = _ServerPickerDialog(results, self)
            if picker.exec() == picker.DialogCode.Accepted:
                chosen = picker.chosen()
                if chosen is not None:
                    self._server_host.setText(chosen['host'])
                    self._server_port.setValue(chosen['port'])
                    # F-012 (2026-04-24): derive UNC paths from the
                    # RPC-validated ``host`` only. Pre-fix this branch
                    # used ``chosen.get('hostname') or chosen['host']``
                    # — the ``hostname`` slot is unauthenticated and
                    # attacker-controlled in a forged discovery reply,
                    # which could steer SMB to an attacker host while
                    # /health still validated against the real server
                    # (split-brain config). Using ``host`` ties both
                    # endpoints to the same machine the user will
                    # verify with the shared token.
                    _files_unc, _staging_unc = _client_unc_paths_from_host(
                        chosen['host'],
                    )
                    self._files_root_unc.setText(_files_unc)
                    self._staging_unc.setText(_staging_unc)

        worker.done.connect(_finish)
        worker.start()

    # ── Client-side: paste an Invite Code that fills every field ────────
    def _on_paste_invite(self) -> None:
        """Decode an invite string and pre-fill the client form."""
        clip = QApplication.clipboard().text() or ''
        code, ok = _InvitePromptDialog.get_code(self, prefilled=clip)
        if not ok or not code.strip():
            return
        try:
            from utils import invite as invite_mod
            data = invite_mod.decode(code)
        except Exception as exc:
            QMessageBox.warning(
                self, 'Paste Invite',
                f'That code is not a valid invite:\n\n{exc}',
            )
            return
        if data.get('version') and data['version'] != APP_VERSION:
            QMessageBox.warning(
                self, 'Paste Invite',
                'Version mismatch:\n'
                f'  Server (per invite): {data["version"]}\n'
                f'  This client:         {APP_VERSION}\n\n'
                'Update both sides to the same version before connecting.',
            )
            # Do not block — user may still want to inspect the fields.
        self._server_host.setText(data['server_host'])
        self._server_port.setValue(int(data['server_port']))
        self._token.setText(data['token'])
        self._files_root_unc.setText(data['files_root_unc'])
        self._staging_unc.setText(data['staging_unc'])
        self._staging_local.setText(data['staging_local'])
        # F-006 (audit fix): capture the invite's tls_fingerprint so it
        # survives into client_config() / _build_config() / app_config.
        # Pre-fix, the paste flow dropped the fingerprint here even
        # though invite.decode() returned it; the runtime then fell back
        # to ``api_client.resolve_endpoint`` which trusts the first
        # responder's certificate (TOFU). A MITM on the very first
        # connection could present its own cert, harvest the bearer
        # token, and become the cert the client subsequently pinned.
        # Storing the invite-supplied pin closes that TOFU window.
        self._invite_tls_fingerprint = str(
            data.get('tls_fingerprint') or '',
        ).strip().lower()
        QMessageBox.information(
            self, 'Paste Invite',
            'Connection details filled in. Click Test Connection to verify.',
        )

    # ── Public accessors ────────────────────────────────────────────────
    def selected_role(self) -> str:
        for btn in self._role_buttons.buttons():
            if btn.isChecked():
                return btn.property('role_value')
        return 'standalone'

    def client_config(self) -> dict[str, Any]:
        """Return the client-mode extra fields as a dict (only valid for client)."""
        cfg: dict[str, Any] = {
            'server_host': self._server_host.text().strip(),
            'server_port': int(self._server_port.value()),
            'token': self._token.text().strip(),
            'files_root_unc': self._files_root_unc.text().strip(),
            'staging_unc': self._staging_unc.text().strip(),
            'staging_local': self._staging_local.text().strip(),
        }
        # F-006 (audit fix): forward the invite-supplied TLS fingerprint
        # into the persisted client config. The runtime ``api_client``
        # then pins this exact certificate hash on the FIRST connection
        # instead of trusting whatever cert the first responder happens
        # to present. Without this, ``main.py`` falls through to
        # ``resolve_endpoint`` which is a trust-on-first-use substitute
        # — a MITM can intercept that first request and become the
        # pinned cert. We only emit the field when it is non-empty so
        # legacy invites without a fingerprint do not clutter the
        # config; downstream consumers must treat ``tls_fingerprint``
        # absence as "no pin" (the existing behaviour).
        _fp = (getattr(self, '_invite_tls_fingerprint', '') or '').strip().lower()
        if _fp:
            cfg['tls_fingerprint'] = _fp
        return cfg

    # ── Validation: QWizard calls before advancing ──────────────────────
    def validatePage(self) -> bool:  # noqa: N802 — Qt API
        if self.selected_role() != 'client':
            return True
        cfg = self.client_config()
        if not cfg['server_host']:
            QMessageBox.warning(self, 'Validation', 'Server host is required.')
            return False
        if len(cfg['token']) < 16:
            QMessageBox.warning(
                self, 'Validation',
                'Shared token must be at least 16 characters.',
            )
            return False
        return True

    # ── Test Connection (ported from the old single-page dialog) ────────
    def _on_test_connection(self) -> None:
        """Batch 09 / Snake.md 5.15: ``requests.get(timeout=5)`` on the
        GUI thread previously froze the wizard for up to 5 seconds on
        a non-responsive server — long enough for Windows to show the
        "Not Responding" overlay and make the user think the app
        crashed. We now run the probe on a QThread worker and show a
        temporary "Testing…" banner on the button while it runs. The
        result dialog is dispatched back to the GUI thread via a
        Qt signal/slot pair so no off-thread widget mutation happens.
        """
        host = self._server_host.text().strip()
        port = self._server_port.value()
        token = self._token.text().strip()
        try:
            socket.gethostbyname(host)
        except Exception as exc:
            QMessageBox.warning(
                self, 'Test Connection',
                f'Network: X\nCannot resolve \'{host}\': {exc}',
            )
            return

        # Prevent concurrent probes (rapid click).
        if getattr(self, '_test_worker', None) is not None:
            return

        from PyQt6.QtCore import QThread, pyqtSignal

        class _TestWorker(QThread):
            done = pyqtSignal(dict)

            def __init__(
                self,
                host: str,
                port: int,
                token: str,
                staging_unc: str,
            ) -> None:
                super().__init__()
                self._host = host
                self._port = port
                self._token = token
                self._staging_unc = staging_unc

            def run(self) -> None:
                payload = probe_client_connection(
                    self._host,
                    self._port,
                    self._token,
                    self._staging_unc,
                )
                self.done.emit(payload)

        worker = _TestWorker(
            host,
            port,
            token,
            self._staging_unc.text().strip(),
        )
        self._test_worker = worker

        # Swap the button to a busy indicator.
        sender = self.sender()  # the Test button (if clicked from UI)
        original_text = None
        if sender is not None and hasattr(sender, 'text'):
            try:
                original_text = sender.text()
                sender.setText('Testing…')
                sender.setEnabled(False)
            except Exception:
                original_text = None

        def _finish(payload: dict) -> None:
            # Same guard as the Discover path: the wizard may have been
            # dismissed while the 5 s HTTP probe was in flight. Skip
            # everything if the page is gone.
            try:
                from PyQt6 import sip  # type: ignore
                if sip.isdeleted(self):
                    return
            except Exception:
                pass
            # Restore the button.
            if sender is not None and original_text is not None:
                try:
                    sender.setText(original_text)
                    sender.setEnabled(True)
                except Exception:
                    pass
            try:
                self._test_worker = None
            except RuntimeError:
                return
            # Interpret result and show the appropriate dialog.
            err = payload.get('error')
            if err:
                QMessageBox.warning(
                    self, 'Test Connection',
                    f'Cannot reach {payload["host"]}:{payload["port"]} — {err}',
                )
                return
            code = payload.get('status_code')
            if code == 401:
                QMessageBox.warning(
                    self, 'Test Connection',
                    'Network: OK\nPort: OK\nAuth: FAIL\n\n'
                    'The token does not match the server.',
                )
                return
            if code != 200:
                QMessageBox.warning(
                    self, 'Test Connection',
                    f'Network: OK\nPort: OK\nServer replied HTTP {code}.',
                )
                return
            body = payload.get('body', {}) or {}
            server_version = body.get('version', '?')
            if server_version != APP_VERSION:
                QMessageBox.warning(
                    self, 'Test Connection',
                    f'Network: OK\nPort: OK\nAuth: OK\n'
                    f'Version: MISMATCH  client={APP_VERSION}, server={server_version}',
                )
                return
            share_error = payload.get('share_error')
            if share_error:
                # 2026-04-23: show the classified status in the
                # header line (e.g. "Shared folder: SUBFOLDER MISSING")
                # so the FAIL category is visible at a glance, then
                # the tailored remediation message in the body.
                # Falls back to a generic "FAIL" header if the
                # classifier didn't run (legacy probe path).
                _status_str = payload.get('share_status', '')
                _status_label = (
                    _status_str.replace('_', ' ').upper()
                    if _status_str else 'FAIL'
                )
                QMessageBox.warning(
                    self, 'Test Connection',
                    'Network: OK\nPort: OK\nAuth: OK\nVersion: OK\n'
                    f'Shared folder: {_status_label}\n\n{share_error}',
                )
                return
            QMessageBox.information(
                self, 'Test Connection',
                f'All checks passed (server v{server_version}).',
            )

        worker.done.connect(_finish)
        worker.start()


# ── Helper dialogs (server picker + invite paste) ───────────────────────
class _ServerPickerDialog(QDialog):
    """Modal that lists discovered servers and lets the user pick one."""

    def __init__(self, servers: list[dict[str, Any]], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle('Pick a server')
        self.setMinimumWidth(440)
        self._chosen: dict[str, Any] | None = None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f'Found {len(servers)} server(s):'))
        self._list = QListWidget()
        for s in servers:
            label = (
                f'{s.get("hostname") or s["host"]}  —  '
                f'{s["host"]}:{s["port"]}  (v{s.get("version", "?")})'
            )
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, s)
            self._list.addItem(item)
        if servers:
            self._list.setCurrentRow(0)
        self._list.itemDoubleClicked.connect(lambda *_: self.accept())
        layout.addWidget(self._list)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def chosen(self) -> dict[str, Any] | None:
        item = self._list.currentItem()
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole)


class _InvitePromptDialog(QDialog):
    """Modal that asks the user to paste an invite code."""

    def __init__(self, prefilled: str = '', parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle('Paste Invite Code')
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            'Paste the invite code your admin sent (starts with '
            '<code>tradem://v1/</code>):'
        ))
        self._edit = QPlainTextEdit()
        self._edit.setPlaceholderText('tradem://v1/...')
        # Pre-fill from clipboard only if it looks like an invite — avoids
        # leaking unrelated clipboard contents into the dialog.
        if prefilled.strip().lower().startswith('tradem://'):
            self._edit.setPlainText(prefilled.strip())
        self._edit.setMinimumHeight(110)
        layout.addWidget(self._edit)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def code(self) -> str:
        return self._edit.toPlainText().strip()

    @classmethod
    def get_code(cls, parent, prefilled: str = '') -> tuple[str, bool]:
        dlg = cls(prefilled=prefilled, parent=parent)
        ok = dlg.exec() == cls.DialogCode.Accepted
        return dlg.code(), ok


# ── Page 3: Sample data ─────────────────────────────────────────────────
class _SampleDataPage(QWizardPage):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle('Start with sample data?')
        self.setSubTitle(
            'We can pre-populate 10 example trademark cases so you can '
            'explore the app. All examples are prefixed "DEMO_" and can '
            'be deleted any time.'
        )
        layout = QVBoxLayout(self)
        self._load = QCheckBox('Yes, load 10 sample cases')
        self._load.setChecked(False)
        layout.addWidget(self._load)
        hint = QLabel(
            'Skip this if you plan to import real data from Excel later '
            '(File → Import).'
        )
        hint.setStyleSheet('color: gray; font-size: 10pt;')
        hint.setWordWrap(True)
        layout.addWidget(hint)

    def should_load_samples(self) -> bool:
        return self._load.isChecked()


# ── Page 4: Summary ─────────────────────────────────────────────────────
class _SummaryPage(QWizardPage):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle('Ready to go')
        self.setSubTitle('Press "Finish" to save settings and launch the app.')
        layout = QVBoxLayout(self)
        self._summary = QLabel()
        self._summary.setWordWrap(True)
        self._summary.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self._summary)

    def initializePage(self) -> None:  # noqa: N802 — Qt API, called on show
        wiz = self.wizard()
        assert isinstance(wiz, FirstRunDialog)
        role = wiz.role_page.selected_role()
        samples = (
            wiz.samples_page.should_load_samples()
            if role != 'client' else False
        )
        lines = [
            '<h3>Summary</h3>',
            f'<p><b>Role:</b> {role}</p>',
        ]
        if role == 'client':
            cfg = wiz.role_page.client_config()
            lines.append(
                f'<p><b>Connecting to:</b> '
                f'{cfg["server_host"]}:{cfg["server_port"]}</p>'
            )
        lines.append(
            f'<p><b>Sample data:</b> '
            f'{"10 demo cases will be added" if samples else "Not loaded"}</p>'
        )
        self._summary.setText(''.join(lines))


# ── Page 5 (server only): Show the invite code AFTER finish ─────────────
class _InviteCodePage(QWizardPage):
    """Displays the generated Invite Code that the server admin sends to
    each client PC. Server-mode only; the wizard skips it for client and
    standalone roles.
    """

    def __init__(self) -> None:
        super().__init__()
        self.setTitle('Share this Invite Code with your clients')
        self.setSubTitle(
            'Each client PC pastes this code in their wizard — no manual '
            'IP, port, or token typing required.'
        )
        layout = QVBoxLayout(self)
        info = QLabel(
            'Send this code by email or chat. It contains the server '
            'address, port, token, and file-share paths. Anyone with '
            'this code can join the server.'
        )
        info.setWordWrap(True)
        info.setStyleSheet('color: #555; font-size: 10pt;')
        layout.addWidget(info)
        self._code_box = QPlainTextEdit()
        self._code_box.setReadOnly(True)
        self._code_box.setStyleSheet(
            'font-family: Consolas, monospace; font-size: 9pt;'
        )
        self._code_box.setMinimumHeight(120)
        layout.addWidget(self._code_box)
        row = QHBoxLayout()
        copy_btn = QPushButton('📋 Copy to Clipboard')
        copy_btn.clicked.connect(self._on_copy)
        row.addWidget(copy_btn)
        row.addStretch(1)
        layout.addLayout(row)
        self._copied_label = QLabel('')
        self._copied_label.setStyleSheet('color: #1d6f42; font-size: 10pt;')
        layout.addWidget(self._copied_label)

    def initializePage(self) -> None:  # noqa: N802 — Qt API
        wiz = self.wizard()
        assert isinstance(wiz, FirstRunDialog)
        # Build the server config now (without writing to disk yet) so the
        # invite reflects exactly what Finish will save.
        cfg = wiz._build_config()
        wiz._pending_config = cfg
        try:
            from utils import invite as invite_mod
            code = invite_mod.from_server_config(cfg)
        except Exception as exc:
            code = f'(Could not generate invite: {exc})'
        self._code_box.setPlainText(code)
        self._copied_label.setText('')

    def _on_copy(self) -> None:
        QApplication.clipboard().setText(self._code_box.toPlainText())
        self._copied_label.setText('✓ Copied — paste into the client wizard.')


# ── Main wizard class ──────────────────────────────────────────────────
class FirstRunDialog(QWizard):
    """Multi-page first-run setup wizard.

    The class name is preserved so main.py and the existing test suite
    keep working without touching their imports. ``write_config`` is
    kept as a static helper for the same reason.
    """

    # Fixed page IDs so tests and future callers can reference them.
    PAGE_WELCOME = 0
    PAGE_ROLE = 1
    PAGE_SAMPLES = 2
    PAGE_SUMMARY = 3
    PAGE_INVITE = 4  # server-mode only — shown after Summary as a final review

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle('Trademark Monitor — Welcome')
        self.setMinimumSize(640, 520)
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnStartPage, True)

        # Built-up server config that the InviteCodePage reads on entry.
        self._pending_config: dict[str, Any] | None = None

        self.welcome_page = _WelcomePage()
        self.role_page = _RolePage()
        self.samples_page = _SampleDataPage()
        self.summary_page = _SummaryPage()
        self.invite_page = _InviteCodePage()

        self.setPage(self.PAGE_WELCOME, self.welcome_page)
        self.setPage(self.PAGE_ROLE, self.role_page)
        self.setPage(self.PAGE_SAMPLES, self.samples_page)
        self.setPage(self.PAGE_SUMMARY, self.summary_page)
        self.setPage(self.PAGE_INVITE, self.invite_page)

    def closeEvent(self, event) -> None:  # noqa: N802 — Qt API
        """Stop any in-flight network workers on the Role page before
        the wizard's C++ widgets are torn down. Without this the worker
        thread can emit ``done`` after its slot's widgets are destroyed,
        crashing the process with a ``RuntimeError`` from PyQt's sip
        binding. Both Cancel (``reject``) and the window X button route
        through ``closeEvent`` in Qt, so one hook covers both exits.
        """
        try:
            self.role_page._wait_workers_on_close()
        except Exception as exc:
            logger.warning(
                'FirstRunDialog.closeEvent: worker teardown raised: %s', exc,
            )
        super().closeEvent(event)

    def reject(self) -> None:  # noqa: N802 — Qt API
        """QWizard.reject bypasses closeEvent when the Cancel button is
        clicked with the dialog shown via ``exec()``; mirror the teardown
        here so Cancel cannot leave a dangling worker either."""
        try:
            self.role_page._wait_workers_on_close()
        except Exception as exc:
            logger.warning(
                'FirstRunDialog.reject: worker teardown raised: %s', exc,
            )
        super().reject()

    def nextId(self) -> int:  # noqa: N802 — Qt API for conditional pages
        current = self.currentId()
        if current == self.PAGE_WELCOME:
            return self.PAGE_ROLE
        if current == self.PAGE_ROLE:
            # Client mode has no local DB, so the sample-data page is
            # meaningless there — skip directly to Summary.
            if self.role_page.selected_role() == 'client':
                return self.PAGE_SUMMARY
            return self.PAGE_SAMPLES
        if current == self.PAGE_SAMPLES:
            return self.PAGE_SUMMARY
        if current == self.PAGE_SUMMARY:
            # Server mode shows the Invite Code page as a final review;
            # other roles end at Summary.
            if self.role_page.selected_role() == 'server':
                return self.PAGE_INVITE
            return -1
        return -1  # Invite is terminal

    # ── Finish button ───────────────────────────────────────────────────
    def accept(self) -> None:  # noqa: N802 — Qt API
        cfg = self._build_config()
        path = BASE_DIR / 'app_config.json'
        try:
            self.write_config(path, cfg)
        except Exception as exc:
            QMessageBox.critical(
                self, 'Save Failed', f'Could not write {path}:\n{exc}',
            )
            return
        self._pending_config = cfg
        # Sample data is inserted only when the user asked and only when
        # a local DB exists (standalone / server).
        if (cfg['role'] != 'client'
                and self.samples_page.should_load_samples()):
            self._load_sample_cases()
        super().accept()

    def _build_config(self) -> dict[str, Any]:
        role = self.role_page.selected_role()
        cfg: dict[str, Any] = {'role': role, 'version': APP_VERSION}
        if role == 'client':
            cfg.update(self.role_page.client_config())
        elif role == 'server':
            # Generate the server token ONCE per wizard run so the Invite
            # page shows the same value that ``accept()`` will eventually
            # write. Re-running ``_build_config`` (e.g. user clicks Back
            # then Next) keeps the same token.
            if not getattr(self, '_server_token', None):
                self._server_token = secrets.token_urlsafe(32)
            cfg.update({
                'bind_host': '0.0.0.0',
                'bind_port': 8765,
                'token': self._server_token,
                'files_root_local': r'C:\TrademarkFiles\case_files',
                'files_root_unc': fr'\\{socket.gethostname()}\TMFiles\case_files',
                'staging_local': r'C:\TrademarkFiles\_staging',
                'staging_unc': fr'\\{socket.gethostname()}\TMFiles\_staging',
            })
        return cfg

    def _load_sample_cases(self) -> None:
        try:
            from modules import database
            from utils import sample_data
            database.initialize()
            inserted = sample_data.load_sample_cases()
            if inserted < sample_data.SAMPLE_COUNT:
                QMessageBox.information(
                    self, 'Sample Data',
                    f'Loaded {inserted} of {sample_data.SAMPLE_COUNT} demo '
                    f'cases — some were skipped (see the log for details).',
                )
        except Exception as exc:
            logger.exception('first-run: sample data load failed')
            QMessageBox.warning(
                self, 'Sample Data',
                f'Could not load sample cases: {exc}\n\n'
                f'You can still use the app — just add cases manually.',
            )

    # ── Static helper — preserved for existing tests + main.py ─────────
    @staticmethod
    def write_config(path: Path, cfg: dict) -> None:
        """Persist the config dict to ``path``. Used by tests and by
        ``accept()``. Kept as a class-level static to preserve backward
        compatibility with callers that never instantiate the wizard.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cfg, indent=2), encoding='utf-8')

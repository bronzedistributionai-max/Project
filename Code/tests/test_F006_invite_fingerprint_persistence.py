"""F-006 (audit fix): invite-supplied tls_fingerprint must survive the wizard.

═══ WHY THIS TEST EXISTS ════════════════════════════════════════════════
Pre-fix, ``utils/invite.decode`` returned the server's pinned cert
fingerprint as part of the decoded dict, but ``ui/first_run_dialog``
discarded it during the paste flow:

    self._server_host.setText(data['server_host'])
    ...
    self._staging_local.setText(data['staging_local'])
    # `tls_fingerprint` from data was never read.

``client_config()`` and ``_build_config()`` returned only the visible
form fields — never the fingerprint — and ``write_config`` persisted
that reduced dict. The runtime then fell through to
``api_client.resolve_endpoint`` which trusts the first responder's
TLS certificate and pins THAT hash (TOFU). A MITM on the client's
first contact would therefore present its own certificate, harvest
the bearer token, and become the certificate the client subsequently
trusted for all future requests.

Post-fix invariants:
  * ``RolePage._on_paste_invite`` captures the decoded fingerprint
    onto ``self._invite_tls_fingerprint``.
  * ``client_config()`` includes ``tls_fingerprint`` when it is
    non-empty, so ``_build_config()`` and ``write_config`` carry it
    into ``app_config.json``.
  * ``main.py``'s startup code prefers the persisted pin over
    ``resolve_endpoint``'s TOFU result so the invite-supplied
    certificate is the one the client actually checks against.
"""

from __future__ import annotations

import pytest


# ─────────────────────────────────────────────────────────────────────
# Source-level guards — these run without QApplication so the test
# stays light + portable. They prove the wizard wiring exists; the
# Qt path is exercised end-to-end by the existing wizard tests.
# ─────────────────────────────────────────────────────────────────────


def _read_first_run_dialog_source() -> str:
    from pathlib import Path
    return (
        Path(__file__).resolve().parent.parent / "ui" / "first_run_dialog.py"
    ).read_text(encoding="utf-8")


def test_F006_paste_invite_captures_tls_fingerprint():
    """``_on_paste_invite`` must store the decoded fingerprint on the
    instance so subsequent ``client_config()`` calls can emit it."""
    src = _read_first_run_dialog_source()
    handler_start = src.find("def _on_paste_invite(self)")
    assert handler_start != -1
    handler = src[handler_start:handler_start + 4000]
    assert "_invite_tls_fingerprint" in handler, (
        "F-006 REGRESSION: _on_paste_invite no longer stores the "
        "decoded tls_fingerprint. The persisted client config will "
        "lack the pin and the runtime will fall back to "
        "resolve_endpoint TOFU."
    )
    assert "data.get('tls_fingerprint')" in handler or 'data.get("tls_fingerprint")' in handler, (
        "F-006: paste handler must read the tls_fingerprint key out "
        "of the decoded invite dict (invite.decode emits it as "
        "'tls_fingerprint')."
    )


def test_F006_client_config_emits_tls_fingerprint():
    """``client_config()`` must include ``tls_fingerprint`` in its
    return dict when the invite-supplied fingerprint is non-empty."""
    src = _read_first_run_dialog_source()
    method_start = src.find("def client_config(self)")
    assert method_start != -1
    method = src[method_start:method_start + 3000]
    assert "tls_fingerprint" in method, (
        "F-006 REGRESSION: client_config() does not propagate "
        "tls_fingerprint into the wizard's serialized state."
    )
    assert "_invite_tls_fingerprint" in method, (
        "F-006: client_config() must source the fingerprint from the "
        "instance attribute set by _on_paste_invite."
    )


def test_F006_main_uses_pinned_fingerprint_before_resolve_endpoint():
    """main.py must prefer the persisted tls_fingerprint over
    api_client.resolve_endpoint's TOFU path."""
    from pathlib import Path
    main_src = (Path(__file__).resolve().parent.parent / "main.py").read_text(
        encoding="utf-8"
    )
    # Find the api_client.configure call in the client-startup block
    # and verify the pin-first branch is present.
    assert "tls_fingerprint" in main_src
    # Look for the F-006 anchor explicitly so a future refactor that
    # removes the comment also trips this guard.
    assert "F-006" in main_src, (
        "F-006: the pin-precedes-TOFU path in main.py is no longer "
        "tagged. Either restore the comment or update this guard to "
        "the new anchor."
    )
    # And the pin-first decision must short-circuit resolve_endpoint
    # via an `if _pinned_fp:` style branch.
    assert "_pinned_fp" in main_src, (
        "F-006 REGRESSION: main.py no longer carries the pinned-fp "
        "branch; runtime falls back to resolve_endpoint TOFU on "
        "every startup."
    )


# ─────────────────────────────────────────────────────────────────────
# Behavioural test on the data flow we control without Qt
# ─────────────────────────────────────────────────────────────────────


def test_F006_invite_decode_carries_tls_fingerprint():
    """Sanity for the upstream side of the wiring: invite.decode
    surfaces the fingerprint under the documented key name."""
    from utils import invite

    server_cfg = {
        "server_host": "10.0.0.5",
        "server_port": 8765,
        "token": "x" * 64,
        "files_root_unc": r"\\HOST\TMFiles\case_files",
        "staging_unc": r"\\HOST\TMFiles\_staging",
        "staging_local": r"C:\TrademarkFiles\_staging",
        "tls_fingerprint": "a" * 64,
    }
    code = invite.from_server_config(server_cfg)
    decoded = invite.decode(code)
    assert decoded.get("tls_fingerprint") == "a" * 64, (
        "F-006 prerequisite: invite.decode dropped tls_fingerprint. "
        "The wizard fix below cannot succeed if the upstream invite "
        "format does not preserve the field."
    )

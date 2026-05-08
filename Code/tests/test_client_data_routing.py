"""tests/test_client_data_routing.py
============================================================================
Regression test for the "client connects but no data is shared" bug.

Root cause: ``main.py`` used to import the data-layer modules
(cases_db, history_db, …) at the top of the file, well before
``api_client.install_into_sys_modules()`` ran inside ``main()``. Python
binds an imported name to the module object as it stood AT THE TIME of
the import — any later ``sys.modules`` substitution is invisible to
references already bound. Result: in client mode, every UI call to
``cases_db.X()`` hit the local in-process module (which had no DB
initialised) instead of the RPC proxy. Connection succeeded but data
never flowed.

The fix moves role detection + proxy install to module-load time,
BEFORE the ``from modules import …`` block. These tests lock the
contract in.

Each test runs in a fresh subprocess so the heavy ``main`` import (and
its sys.modules side effects) cannot contaminate other tests in the
session.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path


_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _run_in_subprocess(script: str, env_extra: dict | None = None) -> tuple[int, str, str]:
    """Run ``script`` in a fresh Python interpreter from the project root.

    Strips pytest sentinel env vars so the child process does NOT see
    them — main.py's early-init guard skips the RPC proxy install when
    pytest is detected, and inheriting these from the parent would
    defeat the test's purpose.

    Also sets ``TRADEM_SKIP_EARLY_WIZARD=1`` so the module-load phase
    does NOT try to pop a Qt first-run wizard inside a display-less
    subprocess. The wizard is the production fix for the import-
    ordering race, but in a headless subprocess it crashes Qt without
    a display — these tests don't need the wizard, they only need to
    observe whether proxies are installed given a specific config.
    """
    import os
    env = os.environ.copy()
    env["PYTHONPATH"] = str(_PROJECT_ROOT)
    env["TRADEM_SKIP_EARLY_WIZARD"] = "1"
    for sentinel in ("PYTEST_CURRENT_TEST", "PYTEST_VERSION", "PYTEST_XDIST_WORKER"):
        env.pop(sentinel, None)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(_PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return proc.returncode, proc.stdout, proc.stderr


def test_client_role_install_runs_before_data_layer_imports(tmp_path):
    """When ``main`` is imported with role=client, the data-layer entries
    in sys.modules MUST already be the api_client proxies — NOT the
    original in-process modules. Without this, every UI module that did
    ``from modules import cases_db`` at import time captures a reference
    to the ORIGINAL module and bypasses the RPC proxy on every call.
    """
    cfg = {
        "role": "client", "version": "1.0.0",
        "server_host": "127.0.0.1", "server_port": 18765, "token": "t" * 32,
        "files_root_unc": r"\\srv\TMFiles\case_files",
        "staging_unc": r"\\srv\TMFiles\_staging",
        "staging_local": "C:/TrademarkFiles/_staging",
    }
    cfg_path = tmp_path / "app_config.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    script = textwrap.dedent(f"""
        import sys, json
        from pathlib import Path
        from utils import app_config
        # Point the loader at our temp config BEFORE main is imported.
        app_config.CONFIG_PATH = Path(r"{cfg_path}")
        app_config.exists = lambda: True
        # Importing main triggers the early-init proxy install.
        import main
        from modules import api_client
        ok = sys.modules["modules.cases_db"] is api_client.cases_db
        print("PROXY_OK" if ok else "PROXY_MISS")
    """)
    rc, out, err = _run_in_subprocess(script)
    assert rc == 0, f"subprocess failed:\nSTDOUT:{out}\nSTDERR:{err}"
    assert "PROXY_OK" in out, (
        "client mode must install the RPC proxy BEFORE the data-layer "
        "modules are imported.\n"
        f"STDOUT: {out}\nSTDERR: {err}"
    )


def test_server_role_does_not_install_proxies(tmp_path):
    """Server mode keeps the real in-process data-layer modules — the
    server PC IS the database owner. Verifies the early-init guard
    correctly opts out for non-client roles."""
    cfg = {
        "role": "server", "version": "1.0.0",
        "bind_host": "127.0.0.1", "bind_port": 18765, "token": "t" * 32,
        "files_root_local": "C:/TrademarkFiles/case_files",
        "files_root_unc": r"\\srv\TMFiles\case_files",
        "staging_local": "C:/TrademarkFiles/_staging",
        "staging_unc": r"\\srv\TMFiles\_staging",
    }
    cfg_path = tmp_path / "app_config.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    script = textwrap.dedent(f"""
        import sys
        from pathlib import Path
        from utils import app_config
        app_config.CONFIG_PATH = Path(r"{cfg_path}")
        app_config.exists = lambda: True
        import main
        from modules import api_client
        is_proxy = sys.modules["modules.cases_db"] is api_client.cases_db
        print("LOCAL_OK" if not is_proxy else "PROXY_LEAKED")
    """)
    rc, out, err = _run_in_subprocess(script)
    assert rc == 0, f"subprocess failed:\nSTDOUT:{out}\nSTDERR:{err}"
    assert "LOCAL_OK" in out, (
        "server mode must NOT install RPC proxies — the server owns the "
        f"database directly.\nSTDOUT: {out}\nSTDERR: {err}"
    )


def test_standalone_role_does_not_install_proxies(tmp_path):
    """Standalone mode (single-user, no server) keeps the in-process
    modules. The early-init guard must skip the install."""
    cfg = {"role": "standalone", "version": "1.0.0"}
    cfg_path = tmp_path / "app_config.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    script = textwrap.dedent(f"""
        import sys
        from pathlib import Path
        from utils import app_config
        app_config.CONFIG_PATH = Path(r"{cfg_path}")
        app_config.exists = lambda: True
        import main
        from modules import api_client
        is_proxy = sys.modules["modules.cases_db"] is api_client.cases_db
        print("LOCAL_OK" if not is_proxy else "PROXY_LEAKED")
    """)
    rc, out, err = _run_in_subprocess(script)
    assert rc == 0, f"subprocess failed:\nSTDOUT:{out}\nSTDERR:{err}"
    assert "LOCAL_OK" in out, (
        "standalone mode must NOT install RPC proxies — there is no "
        f"server to talk to.\nSTDOUT: {out}\nSTDERR: {err}"
    )


def test_no_app_config_falls_back_to_local_modules(tmp_path):
    """If app_config.json is missing entirely (first launch), the
    early-init must NOT install proxies — the wizard will run later and
    decide the role. Until then we keep the local modules."""
    script = textwrap.dedent(f"""
        import sys
        from pathlib import Path
        from utils import app_config
        # Point at an empty dir so app_config.exists() returns False.
        app_config.CONFIG_PATH = Path(r"{tmp_path}") / "missing.json"
        app_config.exists = lambda: False
        import main
        from modules import api_client
        is_proxy = sys.modules["modules.cases_db"] is api_client.cases_db
        print("LOCAL_OK" if not is_proxy else "PROXY_LEAKED")
    """)
    rc, out, err = _run_in_subprocess(script)
    assert rc == 0, f"subprocess failed:\nSTDOUT:{out}\nSTDERR:{err}"
    assert "LOCAL_OK" in out, (
        "missing app_config.json must NOT trigger proxy install.\n"
        f"STDOUT: {out}\nSTDERR: {err}"
    )

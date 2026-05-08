"""utils/server_setup.py
============================================================================
One-click Windows automation for the server PC: create the file-share
folders, expose ``C:\\TrademarkFiles`` as the SMB share ``TMFiles``,
and open TCP 8765 in Windows Firewall.

These three operations require Administrator elevation and were
previously a multi-step manual checklist in DEPLOY.md. This module
bundles them into a single batch script that the wizard launches via
``ShellExecuteEx`` with the ``runas`` verb so Windows shows ONE UAC
prompt and the user accepts (or declines) all three at once.

Behaviour:
    * Idempotent — re-running over an existing share / firewall rule /
      directory is harmless. ``net share`` returns 2 ("share already
      exists"); ``netsh ... add rule`` adds a duplicate but Windows
      coalesces. ``mkdir`` is wrapped with ``if not exist``.
    * The script writes a one-line "OK" or "FAIL <reason>" status file
      that the calling Python process polls for the result. We do NOT
      depend on the elevated process's stdout (Windows hides it for
      ``runas`` invocations).
    * Cross-platform safe: on non-Windows the function returns a
      structured "unsupported" result instead of raising.
"""

from __future__ import annotations

import logging
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SetupResult:
    """Outcome of one auto-setup attempt."""
    ok: bool
    message: str
    details: str = ""

    def __bool__(self) -> bool:  # let callers do `if result: ...`
        return self.ok


def is_supported() -> bool:
    """True on Windows where the elevation + commands actually work."""
    return sys.platform == "win32"


def _build_batch(
    *,
    files_root: Path,
    staging_root: Path,
    share_name: str,
    rpc_port: int,
    status_path: Path,
) -> str:
    """Return the contents of the Administrator batch script."""
    files_root_s = str(files_root)
    staging_root_s = str(staging_root)
    parent = str(files_root.parent)
    status_s = str(status_path)
    return (
        "@echo off\r\n"
        "setlocal\r\n"
        f'set "STATUS={status_s}"\r\n'
        # 1. Folders
        f'if not exist "{parent}" mkdir "{parent}"\r\n'
        f'if not exist "{files_root_s}" mkdir "{files_root_s}"\r\n'
        f'if not exist "{staging_root_s}" mkdir "{staging_root_s}"\r\n'
        # 2. SMB share — idempotent: Windows reports rc=2 if it already exists.
        f'net share {share_name}="{parent}" /grant:Everyone,FULL >nul 2>&1\r\n'
        f'if errorlevel 2 (\r\n'
        f'  net share {share_name} >nul 2>&1\r\n'
        f'  if errorlevel 1 (\r\n'
        f'    >"%STATUS%" echo FAIL share %errorlevel%\r\n'
        f'    exit /b 1\r\n'
        f'  )\r\n'
        f')\r\n'
        # 3. Firewall — drop any prior rule of the same name first to keep
        #    the listing clean, then add fresh.
        f'netsh advfirewall firewall delete rule name="TrademarkMonitor RPC" >nul 2>&1\r\n'
        f'netsh advfirewall firewall add rule name="TrademarkMonitor RPC" '
        f'dir=in action=allow protocol=TCP localport={int(rpc_port)} >nul\r\n'
        f'if errorlevel 1 (\r\n'
        f'  >"%STATUS%" echo FAIL firewall %errorlevel%\r\n'
        f'  exit /b 1\r\n'
        f')\r\n'
        # Success marker.
        f'>"%STATUS%" echo OK\r\n'
        f'exit /b 0\r\n'
    )


def _run_elevated(batch_path: Path) -> int:
    """ShellExecuteEx with the ``runas`` verb. Blocks until the elevated
    process exits and returns its exit code (or -1 if launch failed)."""
    import ctypes
    from ctypes import wintypes

    SEE_MASK_NOCLOSEPROCESS = 0x00000040
    SW_HIDE = 0
    INFINITE = 0xFFFFFFFF

    class SHELLEXECUTEINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", ctypes.c_ulong),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", wintypes.LPVOID),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIconOrMonitor", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    sei = SHELLEXECUTEINFO()
    sei.cbSize = ctypes.sizeof(sei)
    sei.fMask = SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb = "runas"
    sei.lpFile = "cmd.exe"
    sei.lpParameters = f'/c "{batch_path}"'
    sei.nShow = SW_HIDE

    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        err = ctypes.GetLastError()
        logger.warning("ShellExecuteEx failed: WinError %s", err)
        return -1

    handle = sei.hProcess
    try:
        ctypes.windll.kernel32.WaitForSingleObject(handle, INFINITE)
        code = wintypes.DWORD()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return int(code.value)
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def configure_server_machine(
    *,
    files_root: str | Path = r"C:\TrademarkFiles\case_files",
    staging_root: str | Path = r"C:\TrademarkFiles\_staging",
    share_name: str = "TMFiles",
    rpc_port: int = 8765,
) -> SetupResult:
    """Provision the server PC: folders + SMB share + firewall rule.

    Triggers ONE Windows UAC prompt. Returns a ``SetupResult`` describing
    the outcome. The caller (typically the first-run wizard) shows
    ``result.message`` to the user.
    """
    if not is_supported():
        return SetupResult(
            ok=False,
            message="Auto-setup is Windows-only.",
            details=f"Current platform: {sys.platform}",
        )

    files_root_p = Path(files_root)
    staging_root_p = Path(staging_root)

    # Sanity: the two paths must share a parent, because the SMB share
    # is created on the parent (so both sub-folders are visible under
    # the same UNC).
    if files_root_p.parent != staging_root_p.parent:
        return SetupResult(
            ok=False,
            message="files_root and staging_root must share a parent folder.",
            details=f"{files_root_p.parent} != {staging_root_p.parent}",
        )

    with tempfile.TemporaryDirectory(prefix="tradem_setup_") as tmpdir:
        tmp = Path(tmpdir)
        status_path = tmp / "status.txt"
        batch_path = tmp / "setup.bat"
        batch_path.write_text(
            _build_batch(
                files_root=files_root_p,
                staging_root=staging_root_p,
                share_name=share_name,
                rpc_port=rpc_port,
                status_path=status_path,
            ),
            encoding="ascii",
        )
        logger.info("server_setup: launching elevated %s", batch_path)
        rc = _run_elevated(batch_path)

        # Give the elevated process a brief moment to flush the status file
        # to disk on slower machines.
        for _ in range(20):
            if status_path.exists():
                break
            time.sleep(0.05)

        if rc == -1:
            return SetupResult(
                ok=False,
                message="The Administrator prompt was cancelled or failed to launch.",
                details="ShellExecuteEx returned -1 (likely user clicked No on UAC).",
            )

        if not status_path.exists():
            return SetupResult(
                ok=False,
                message="Auto-setup ran but did not report a result.",
                details=f"Elevated process exit code: {rc}",
            )

        status = status_path.read_text(encoding="ascii", errors="replace").strip()
        if status.upper().startswith("OK"):
            # F-009 (audit fix): verify the share's BACKING PATH matches
            # the parent we requested. The batch's `net share ... existing`
            # branch returns OK as long as a share with that NAME exists,
            # regardless of where it points. Pre-fix, an older / manual
            # `TMFiles` share bound to a different folder still produced
            # `SetupResult.ok=True`; the wizard then wrote
            # ``\\HOST\TMFiles\case_files`` UNC paths into app_config and
            # clients silently read/wrote attachments in the wrong tree.
            #
            # Verification done in Python via WMIC because:
            #   * In-batch parsing of ``net share`` is locale-dependent
            #     (Arabic / French / German Windows label the path field
            #     differently).
            #   * WMIC returns ``Path=<value>`` regardless of locale.
            #   * Any failure here is a HARD setup failure — the wizard
            #     must NOT advance to the "share OK" green banner with a
            #     mismatched share.
            expected_parent = files_root_p.parent
            actual_path: str | None = None
            wmic_error: str | None = None
            try:
                import subprocess as _subprocess
                # creationflags=CREATE_NO_WINDOW would suppress the
                # console flash on Windows but is platform-conditional;
                # subprocess.run with shell=False is sufficient here.
                proc = _subprocess.run(
                    [
                        "wmic", "share", "where",
                        f"name='{share_name}'",
                        "get", "path", "/value",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=10.0,
                )
                # Output line shape is `Path=C:\Some\Folder\r\n`.
                for line in proc.stdout.splitlines():
                    line = line.strip()
                    if line.upper().startswith("PATH="):
                        actual_path = line.split("=", 1)[1].strip()
                        break
                if actual_path is None and proc.returncode != 0:
                    wmic_error = proc.stderr.strip() or "wmic returned no Path line"
            except FileNotFoundError as exc:
                # WMIC not present (deprecated on Windows 11 24H2+).
                # Fall back to PowerShell Get-SmbShare.
                wmic_error = f"wmic missing: {exc}"
            except Exception as exc:
                wmic_error = f"{type(exc).__name__}: {exc}"

            if actual_path is None:
                # Try PowerShell fallback before giving up.
                try:
                    import subprocess as _subprocess
                    ps_cmd = (
                        f"(Get-SmbShare -Name '{share_name}' -ErrorAction Stop)."
                        f"Path"
                    )
                    proc = _subprocess.run(
                        ["powershell", "-NoProfile", "-Command", ps_cmd],
                        capture_output=True,
                        text=True,
                        timeout=10.0,
                    )
                    if proc.returncode == 0:
                        candidate = proc.stdout.strip().splitlines()
                        if candidate:
                            actual_path = candidate[-1].strip()
                except Exception as exc:
                    wmic_error = (wmic_error or "") + (
                        f"; powershell fallback also failed: {exc}"
                    )

            if actual_path is None:
                return SetupResult(
                    ok=False,
                    message=(
                        f"Auto-setup created the share but the system "
                        f"could not be queried to verify it points at "
                        f"{expected_parent}. Refusing to advance the "
                        f"wizard with an unverified share — see audit "
                        f"finding F-009."
                    ),
                    details=f"verifier error: {wmic_error}",
                )

            # Case-insensitive comparison: Windows paths are case-
            # insensitive AND `wmic` may normalize trailing slashes
            # differently across versions.
            from pathlib import Path as _Path
            try:
                actual_norm = _Path(actual_path).resolve()
                expected_norm = expected_parent.resolve()
                paths_match = (
                    str(actual_norm).rstrip("\\/").lower()
                    == str(expected_norm).rstrip("\\/").lower()
                )
            except Exception:
                # Last-resort string compare so a resolve() blow-up
                # never silently passes the gate.
                paths_match = (
                    str(actual_path).rstrip("\\/").lower()
                    == str(expected_parent).rstrip("\\/").lower()
                )

            if not paths_match:
                return SetupResult(
                    ok=False,
                    message=(
                        f"The SMB share '{share_name}' already exists on "
                        f"this PC but points at '{actual_path}' instead "
                        f"of the requested '{expected_parent}'. Auto-"
                        f"setup refuses to silently advance the wizard "
                        f"with a mismatched share — clients would then "
                        f"read/write attachments in the wrong directory "
                        f"tree. Resolve manually: either repoint the "
                        f"share with `net share {share_name} /delete` "
                        f"followed by re-running auto-setup, or change "
                        f"the requested folder to match the existing "
                        f"share target. See audit finding F-009."
                    ),
                    details=(
                        f"actual: {actual_path}; "
                        f"expected: {expected_parent}; status: {status}"
                    ),
                )

            return SetupResult(
                ok=True,
                message=(
                    f"Folders created, share '{share_name}' published "
                    f"(verified target: {actual_path}), "
                    f"and firewall rule for TCP {rpc_port} added."
                ),
                details=status,
            )
        return SetupResult(
            ok=False,
            message=f"Auto-setup failed: {status}",
            details=f"Exit code: {rc}",
        )


def detect_local_ipv4() -> str:
    """Best-effort: pick the LAN-facing IPv4 of this PC.

    Used by the wizard to suggest a static IP / advertise_host value
    on the server side. Falls back to ``127.0.0.1`` if no route is
    available (e.g. PC offline).
    """
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except OSError:
        ip = "127.0.0.1"
    finally:
        try:
            s.close()
        except Exception:
            pass
    # Reject the dummy IP that some Windows boxes return when offline.
    if ip == "0.0.0.0":
        ip = "127.0.0.1"
    return ip

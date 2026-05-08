@echo off
REM ─────────────────────────────────────────────────────────────────────
REM  TrademarkMonitor RPC — one-time firewall configuration (R2-13)
REM  Run this ONCE on the server PC as Administrator.
REM ─────────────────────────────────────────────────────────────────────
netsh advfirewall firewall add rule name="TrademarkMonitor RPC" ^
    dir=in action=allow protocol=TCP localport=8765
if %ERRORLEVEL% neq 0 (
    echo.
    echo [ERROR] Failed to add firewall rule. Run as Administrator.
    exit /b 1
)
echo.
echo [OK] Firewall rule "TrademarkMonitor RPC" allowing TCP 8765 added.
echo      Other office PCs can now connect.

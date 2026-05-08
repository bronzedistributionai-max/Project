@echo off
REM ─────────────────────────────────────────────────────────────────────
REM  TrademarkMonitor — Rollback to standalone mode (R4-13)
REM
REM  Run on the SERVER PC if the LAN multi-user migration has to be
REM  reverted. Each client PC then needs to copy the latest app.db from
REM  the share into its own data\ folder and switch its role to
REM  "standalone" in app_config.json.
REM
REM  What it does:
REM    1. Stops the server-mode TrademarkMonitor (manual: stop the tray).
REM    2. Copies the current app.db to a network share for clients to pick up.
REM    3. Rewrites app_config.json with role="standalone".
REM ─────────────────────────────────────────────────────────────────────

set DATA_DIR=%LOCALAPPDATA%\TrademarkMonitor\data
set CONFIG=%LOCALAPPDATA%\TrademarkMonitor\app_config.json
set SHARE=\\SERVER-PC\TMFiles
set TS=%date:~-4%-%date:~3,2%-%date:~0,2%_%time:~0,2%-%time:~3,2%-%time:~6,2%
set TS=%TS: =0%

if not exist "%DATA_DIR%\app.db" (
    echo [ERROR] %DATA_DIR%\app.db does not exist — nothing to roll back.
    exit /b 1
)

REM ── Step 1: copy the live DB to the share so clients can pick it up ──
if not exist "%SHARE%\rollback" mkdir "%SHARE%\rollback"
copy /Y "%DATA_DIR%\app.db" "%SHARE%\rollback\app_%TS%.db"
if errorlevel 1 (
    echo [WARN] Failed to copy app.db to %SHARE%\rollback\
    echo        Continuing anyway — the local DB is the source of truth.
) else (
    echo [OK] DB published to %SHARE%\rollback\app_%TS%.db
)

REM ── Step 2: switch this PC to standalone ────────────────────────────
> "%CONFIG%" echo {
>>"%CONFIG%" echo   "role": "standalone",
>>"%CONFIG%" echo   "version": "1.0.0"
>>"%CONFIG%" echo }
echo [OK] %CONFIG% set to role=standalone

echo.
echo Next steps:
echo   1. Restart TrademarkMonitor.exe — it now runs in standalone mode.
echo   2. On each client PC, copy %SHARE%\rollback\app_%TS%.db
echo      into %LOCALAPPDATA%\TrademarkMonitor\data\app.db
echo      and rewrite app_config.json to role=standalone.
exit /b 0

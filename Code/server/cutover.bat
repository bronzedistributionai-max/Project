@echo off
REM ─────────────────────────────────────────────────────────────────────
REM  TrademarkMonitor — Cutover helper (R4-1)
REM
REM  Run on the SERVER PC during the cutover maintenance window.
REM  Usage:  cutover.bat  <path-to-master-app.db>
REM
REM  What it does:
REM    1. Closes the server-mode TrademarkMonitor (manual: stop the tray).
REM    2. Backs up the existing server app.db to data\backups\pre_cutover_<ts>.db.
REM    3. Verifies the source DB integrity (R9-3).
REM    4. Copies the master app.db into %LOCALAPPDATA%\TrademarkMonitor\data\.
REM    5. Reminds the admin to run cutover_merge_files.bat next.
REM ─────────────────────────────────────────────────────────────────────

if "%~1"=="" (
    echo Usage: cutover.bat ^<path-to-master-app.db^>
    exit /b 1
)
set SOURCE=%~1
if not exist "%SOURCE%" (
    echo [ERROR] Source DB not found: %SOURCE%
    exit /b 1
)

set DATA_DIR=%LOCALAPPDATA%\TrademarkMonitor\data
set BACKUPS_DIR=%DATA_DIR%\backups
set TARGET=%DATA_DIR%\app.db
set TS=%date:~-4%-%date:~3,2%-%date:~0,2%_%time:~0,2%-%time:~3,2%-%time:~6,2%
set TS=%TS: =0%

REM ── Step 1: backup existing server DB ───────────────────────────────
if exist "%TARGET%" (
    if not exist "%BACKUPS_DIR%" mkdir "%BACKUPS_DIR%"
    copy /Y "%TARGET%" "%BACKUPS_DIR%\pre_cutover_%TS%.db" >nul
    if errorlevel 1 (
        echo [ERROR] Failed to back up existing server DB.
        exit /b 1
    )
    echo [OK] Existing server DB backed up to: pre_cutover_%TS%.db
)

REM ── Step 2: integrity check on source (R9-3) ────────────────────────
where sqlite3 >nul 2>nul
if %ERRORLEVEL% equ 0 (
    sqlite3 "%SOURCE%" "PRAGMA integrity_check;" > "%TEMP%\tm_integrity_%TS%.txt"
    findstr /B /C:"ok" "%TEMP%\tm_integrity_%TS%.txt" >nul
    if errorlevel 1 (
        echo [ABORT] Source DB integrity check FAILED. See: %TEMP%\tm_integrity_%TS%.txt
        echo         Pick a different source DB or restore from a recent backup first.
        exit /b 2
    )
    sqlite3 "%SOURCE%" "PRAGMA foreign_key_check;" > "%TEMP%\tm_fk_%TS%.txt"
    for %%A in ("%TEMP%\tm_fk_%TS%.txt") do if %%~zA gtr 0 (
        echo [ABORT] Source DB foreign key check returned errors. See: %TEMP%\tm_fk_%TS%.txt
        exit /b 3
    )
    echo [OK] Source DB passed integrity_check + foreign_key_check.
) else (
    echo [WARN] sqlite3.exe not found in PATH — skipping integrity check.
    echo        Recommend installing the SQLite CLI before running this script.
)

REM ── Step 3: copy source DB into place ───────────────────────────────
if not exist "%DATA_DIR%" mkdir "%DATA_DIR%"
copy /Y "%SOURCE%" "%TARGET%"
if errorlevel 1 (
    echo [ERROR] Failed to copy source DB to %TARGET%
    exit /b 4
)
echo [OK] Master DB copied to: %TARGET%

echo.
echo Next steps:
echo   1. Run cutover_merge_files.bat (after every client uploads its case_files\)
echo   2. Restart TrademarkMonitor.exe in server mode.
echo   3. Verify a few cases via the UI before letting clients connect.
exit /b 0

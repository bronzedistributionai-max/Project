@echo off
REM ─────────────────────────────────────────────────────────────────────
REM  TrademarkMonitor — Cutover file merge (R7-3)
REM
REM  Run on the SERVER PC AFTER every client PC has uploaded its
REM  case_files\ directory via pre_cutover_audit.bat.
REM
REM  What it does:
REM    1. Walks every \\SERVER-PC\TMFiles\_cutover_uploads\<pc_name>\case_files\
REM    2. Merges its contents into C:\TrademarkFiles\case_files\
REM    3. Conflicts (same case_id + same filename from two PCs) are NOT
REM       overwritten — they're written to a conflict log for manual
REM       resolution by the admin.
REM
REM  Usage:  cutover_merge_files.bat
REM ─────────────────────────────────────────────────────────────────────

set UPLOADS=\\%COMPUTERNAME%\TMFiles\_cutover_uploads
set TARGET=C:\TrademarkFiles\case_files
set TS=%date:~-4%-%date:~3,2%-%date:~0,2%_%time:~0,2%-%time:~3,2%-%time:~6,2%
set TS=%TS: =0%
set CONFLICT_LOG=C:\TrademarkFiles\cutover_conflicts_%TS%.log

if not exist "%UPLOADS%" (
    echo [ERROR] Upload root not found: %UPLOADS%
    echo         Did clients run pre_cutover_audit.bat first?
    exit /b 1
)
if not exist "%TARGET%" mkdir "%TARGET%"

echo Cutover merge log %TS% > "%CONFLICT_LOG%"
echo. >> "%CONFLICT_LOG%"

for /D %%P in ("%UPLOADS%\*") do (
    echo.
    echo === Merging from %%~nxP ===
    if exist "%%P\case_files" (
        REM /XC /XN /XO  → exclude existing files (don't overwrite). robocopy
        REM logs the skipped files; we tee them to the conflict log.
        robocopy "%%P\case_files" "%TARGET%" /E /XC /XN /XO /R:2 /W:1 /NP /LOG+:"%CONFLICT_LOG%"
    ) else (
        echo [INFO] %%~nxP has no case_files\ directory — skipping.
    )
)

echo.
echo Merge complete. Conflicts (if any) listed in:
echo   %CONFLICT_LOG%
echo.
echo Next: run cutover_verify.py to check that every DB-referenced
echo       attachment now exists on the server.
exit /b 0

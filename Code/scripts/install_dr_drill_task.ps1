# scripts/install_dr_drill_task.ps1
# =============================================================================
# Patch 1 (#24): register a weekly Scheduled Task that runs dr_drill.py.
#
# Must be run as Administrator (required to create tasks under any user).
#
# Usage (from an elevated PowerShell prompt):
#     powershell -ExecutionPolicy Bypass -File scripts/install_dr_drill_task.ps1
#
# Uninstall:
#     Unregister-ScheduledTask -TaskName 'TrademarkMonitor_DR_Drill' -Confirm:$false
# =============================================================================

$ErrorActionPreference = 'Stop'

$TaskName    = 'TrademarkMonitor_DR_Drill'
$ScriptPath  = Join-Path $PSScriptRoot 'dr_drill.py'
$ReportDir   = Join-Path $env:LOCALAPPDATA 'TrademarkMonitor\dr_reports'

# Resolve the interpreter. Prefer `py -3` (Windows launcher) for portability;
# fall back to whichever `python` is first on PATH.
$PythonExe = $null
try {
    $PythonExe = (Get-Command py -ErrorAction Stop).Source
    $PyArgs    = '-3', $ScriptPath
} catch {
    $PythonExe = (Get-Command python).Source
    $PyArgs    = $ScriptPath
}

if (-not (Test-Path $ScriptPath)) {
    Write-Error "dr_drill.py not found at $ScriptPath"
    exit 1
}

New-Item -ItemType Directory -Path $ReportDir -Force | Out-Null

# The report filename carries YYYYMM so the directory accumulates one
# file per month rather than overwriting on every run.
$ReportTemplate = Join-Path $ReportDir 'drill_%DATE%.txt'
# Task Scheduler expands %DATE% at runtime via cmd /c; easier approach:
# build the filename in the action itself using PowerShell's Get-Date.
$CmdLine = "$PythonExe $($PyArgs -join ' ') --report `"$(Join-Path $ReportDir ('drill_' + (Get-Date -Format yyyyMM) + '.txt'))`""

$Action = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument "$($PyArgs -join ' ') --report `"$(Join-Path $ReportDir 'drill_latest.txt')`"" `
    -WorkingDirectory (Split-Path -Parent $PSScriptRoot)

# Weekly, Sunday 03:00 — off-hours for most users.
$Trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 3am

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

# Re-register if the task already exists (idempotent install).
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Existing task removed." -ForegroundColor Yellow
}

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description 'Patch 1 (#24): weekly integrity check on the latest Trademark Monitor backup' | Out-Null

Write-Host ""
Write-Host "DR drill scheduled successfully." -ForegroundColor Green
Write-Host "  Task:      $TaskName"
Write-Host "  Schedule:  Weekly on Sunday at 03:00"
Write-Host "  Reports:   $ReportDir"
Write-Host ""
Write-Host "To run immediately for verification:"
Write-Host "  Start-ScheduledTask -TaskName '$TaskName'"
Write-Host ""
Write-Host "To uninstall:"
Write-Host "  Unregister-ScheduledTask -TaskName '$TaskName' -Confirm:`$false"

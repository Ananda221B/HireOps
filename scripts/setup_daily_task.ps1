# Register an optional once-a-day Windows Scheduled Task for HireOps.
# Runs politely in the background when your PC is on (and catches up if PC was off at the scheduled time).
param(
    [string]$RunTime = "09:30",
    [string]$TaskName = "HireOps_DailyScan"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pythonExe = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonExe)) {
    $pythonExe = Join-Path $root ".venv\Scripts\python.exe"
}

$action = New-ScheduledTaskAction `
    -Execute $pythonExe `
    -Argument "-m src.scan_cli" `
    -WorkingDirectory $root

$trigger = New-ScheduledTaskTrigger -Daily -At $RunTime

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 20)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Daily polite tech job discovery scan for HireOps." `
    -Force | Out-Null

Write-Host "Scheduled task '$TaskName' registered to run daily at $RunTime." -ForegroundColor Green
Write-Host "Log file: $root\data\scan_history.log" -ForegroundColor Cyan
Write-Host "To run it once right now: Start-ScheduledTask -TaskName '$TaskName'" -ForegroundColor Gray
Write-Host "To remove it anytime:     .\scripts\remove_daily_task.ps1" -ForegroundColor Gray

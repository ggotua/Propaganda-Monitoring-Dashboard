# Register the daily web collection task (SPEC-024 FR-6, FR-7).
#
# This script exists so the registration is reviewable, and it is deliberately NOT run by anything:
# George registers the task himself, from an elevated PowerShell prompt, once the spec's implementation
# has been reviewed. Nothing in this repository calls it.
#
# What it sets, and why (SPEC-024 FR-6):
#   - StartWhenAvailable   a machine that was off at the trigger collects when it comes up, which is
#                          what makes FR-3's catch-up reachable at all;
#   - IgnoreNew            a task firing while a run is still spending its budget is ignored rather
#                          than started (the task-level half of FR-2 and D-005; the lock check remains
#                          the guarantee);
#   - ExecutionTimeLimit   about 90 minutes, three times FR-4's ceiling, so a genuinely hung process is
#                          killed without ever killing a run that is merely spending its budget;
#   - WakeToRun off        this machine's sleep schedule is not the collection's to control.
#
# The trigger sits at 06:15, after the 02:30 collection and the 04:00 validation tasks and outside the
# overnight window in which the SPEC-023 walks are expected to run (FR-7); FR-2 covers an overlap.

param(
    [string]$TaskName = 'GTAF daily web collection',
    [string]$At = '06:15',
    [int]$TimeLimitMinutes = 90,
    [string]$Database = 'data/gtaf.duckdb',
    [string]$LogDir = 'logs',
    [int]$MaxRequests = 800
)

$ErrorActionPreference = 'Stop'

$repo = Split-Path -Parent $PSScriptRoot
$script = Join-Path $repo 'scripts\run_daily_web_collection.ps1'
if (-not (Test-Path $script)) {
    Write-Error "entry point not found at $script"
    exit 1
}

$argument = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -Database "{1}" -LogDir "{2}" -MaxRequests {3}' -f `
    $script, $Database, $LogDir, $MaxRequests

$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argument -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes $TimeLimitMinutes) `
    -WakeToRun:$false

Write-Host "task:        $TaskName"
Write-Host "action:      powershell.exe $argument"
Write-Host "trigger:     daily at $At"
Write-Host "start when available: $($settings.StartWhenAvailable)"
Write-Host "multiple instances:   $($settings.MultipleInstances)"
Write-Host "time limit:           $($settings.ExecutionTimeLimit)"
Write-Host "wake to run:          $($settings.WakeToRun)"

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Description 'Collect the six outlets web publications with their bodies (SPEC-024)' -Force

Write-Host 'registered. Nothing has been started; verify with: Get-ScheduledTask -TaskName' $TaskName

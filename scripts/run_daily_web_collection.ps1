# Daily web collection entry point for Windows Task Scheduler (SPEC-024 FR-6).
#
# The machine's execution policy rejects unsigned scripts, so the task must pass -ExecutionPolicy
# Bypass explicitly (measured 2026-11-13, where a plain `& script.ps1` failed with "not digitally
# signed").
#
# This script only *runs* the collection. Registering the task is a separate, deliberate act:
# see scripts/register_daily_web_task.ps1, which is NOT run automatically.
#
# Why exit 0 on 4 and 5: a run blocked by another writer holding the database (FR-2), or by an outlet
# answering 403/429 (D-052), is an expected outcome of a polite crawler. Returning non-zero would make
# the scheduler report a failure and invite a retry into the same lock or the same rate limit. A real
# error, or a standing FR-10 alert, stays non-zero so Task Scheduler's "Last Run Result" shows it.
#
# Note on redirection: this script never uses "2>&1". Under $ErrorActionPreference = 'Stop', Windows
# PowerShell 5.1 turns a native command's stderr into a terminating error when it is merged into the
# output stream, which would abort the run on an ordinary warning. Standard output is appended to the
# log line by line; stderr is left to the task's own log.

param(
    [string]$Database = 'data/gtaf.duckdb',
    [string]$LogDir = 'logs',
    [int]$MaxRequests = 800,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Error "Python environment not found at $python"
    exit 1
}

$logPath = Join-Path $repo (Join-Path $LogDir 'daily-web-collection.log')
$logDirPath = Split-Path -Parent $logPath
if (-not (Test-Path $logDirPath)) {
    New-Item -ItemType Directory -Path $logDirPath -Force | Out-Null
}

function Write-Log {
    param([string]$Message)
    $stamp = (Get-Date).ToString('s')
    Add-Content -LiteralPath $logPath -Value "[$stamp] $Message" -Encoding UTF8
}

$env:PYTHONPATH = Join-Path $repo 'src'
$env:PYTHONIOENCODING = 'utf-8'
Set-Location $repo

$arguments = @(
    '-m', 'gtaf', 'ingest-web',
    '--daily',
    '--db', $Database,
    '--delay', '2',
    '--max-requests', "$MaxRequests",
    '--log-dir', $LogDir
)

Write-Log "daily web collection starting (budget $MaxRequests requests, delay 2s)"
Write-Log "would run: $python $($arguments -join ' ')"
if ($DryRun) {
    Write-Log 'dry run; not collecting'
    exit 0
}

& $python @arguments | ForEach-Object { Add-Content -LiteralPath $logPath -Value $_ -Encoding UTF8 }
$code = $LASTEXITCODE

switch ($code) {
    0 { Write-Log 'collection completed (or paused within its budget)' ; exit 0 }
    2 { Write-Log 'configuration invalid (exit 2); fix the configuration and re-run' ; exit 2 }
    3 { Write-Log 'unsupported schema version (exit 3); run gtaf init-db' ; exit 3 }
    4 { Write-Log 'database locked by another writer; ending this run (SPEC-024 FR-2)' ; exit 0 }
    5 { Write-Log 'an outlet is resting after a rate block; ending this run (D-052)' ; exit 0 }
    default { Write-Log "daily collection failed with exit $code" ; exit $code }
}

<#
.SYNOPSIS
    Unattended route-(b) chain for George's 2026-12-07 decision: finish the body backfill, then measure.

.DESCRIPTION
    One sequential run, single DB writer throughout (D-005), never overlapping:

      0. wait for the Rustavi 2 id walk to end (its launcher / any `rustavi2` python gone);
      1. the Imedi day-gap diagnostic -> logs/imedi-days.log (the DB is free here, so this is genuinely
         "before the measurement");
      2. a body-backfill loop over every source with uncached dated in-window publications, except a
         resting outlet (D-052), until a pass stops reducing the remaining-uncached count;
      3. the SPEC-022 section 4.3 measurement -> logs/web-topic-eval.md.

    The body pass re-attempts *every* uncached publication each time it runs (it only skips cached
    bodies), and a page that yields no prose is never cached. So a permanent `no_body` / `gone` residual
    keeps the "remaining" count above zero forever. The loop therefore stops a source when a pass no
    longer *reduces* that count, not when it reaches zero.

    gtaf is invoked as `python -m gtaf <subcommand>`. The 2026-12-07 run died at
    "bodies formula pass 1 exit 2" because the script passed a bare `ingest-web` to python, which python
    tried to open as a FILE named `ingest-web` (exit 2). Get-BodiesArguments builds the argv once and
    -SelfTest asserts it starts with `-m gtaf`, so that class of mistake cannot recur silently.

.PARAMETER Python
    Interpreter to use. Default: the project virtual environment.

.PARAMETER Delay
    Base seconds between requests to one origin. A source's politeness floor may raise it (D-052).

.PARAMETER BodiesLimit
    Maximum publications a single bodies pass attempts. Default 400 (SPEC-022 section 4.4).

.PARAMETER Start
    Coverage window start. Default 2026-10-01.

.PARAMETER End
    Coverage window end (inclusive). Default 2026-11-30.

.PARAMETER LogFile
    Where the run's own log goes. Default: logs/body-backfill-chain.log.

.PARAMETER WalkLauncherPid
    PID of the Rustavi 2 walk launcher to wait for in phase 0. Default 6832.

.PARAMETER MaxPasses
    Per-source safety cap on body passes. Default 80.

.PARAMETER SelfTest
    Check the bodies argv and the interpreter form and stop: no database, no network, no walk.

.EXAMPLE
    .\scripts\run_body_backfill_chain.ps1 -SelfTest

.EXAMPLE
    .\scripts\run_body_backfill_chain.ps1 -Delay 2 -BodiesLimit 400
#>
[CmdletBinding()]
param(
    [string]$Python = ".\.venv\Scripts\python.exe",
    [int]$Delay = 2,
    [int]$BodiesLimit = 400,
    [string]$Start = "2026-10-01",
    [string]$End = "2026-11-30",
    [string]$LogFile = "logs/body-backfill-chain.log",
    [int]$WalkLauncherPid = 6832,
    [int]$MaxPasses = 80,
    [switch]$SelfTest
)

$ErrorActionPreference = "Continue"
Set-Location -Path (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path $Python)) {
    Add-Content -Path $LogFile -Value "STOP: interpreter not found: $Python" -Encoding utf8
    exit 1
}

function Write-Line {
    param([string]$Message)
    $line = "{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date).ToUniversalTime(), $Message
    Write-Host $line
    Add-Content -Path $LogFile -Value $line -Encoding utf8
}

function Get-BodiesArguments {
    <#
        The exact argv for one bodies pass, built in ONE place. -SelfTest asserts it starts with
        `-m gtaf ingest-web`; a bare `ingest-web` would make python try to open a file of that name and
        exit 2 (the 2026-12-07 "bodies formula pass 1 exit 2" failure).
    #>
    param([string]$Source, [int]$Seconds)
    return @(
        "-m", "gtaf", "ingest-web", "--bodies",
        "--source", $Source,
        "--start", $Start,
        "--end", $End,
        "--delay", "$Seconds",
        "--bodies-limit", "$BodiesLimit"
    )
}

function Invoke-Capture {
    <# Stream a command's output into the log as it arrives; return only its exit code. #>
    param([string[]]$Arguments)
    & $Python -u @Arguments 2>&1 | ForEach-Object {
        if ($null -ne $_) {
            Add-Content -Path $LogFile -Value (
                "{0:yyyy-MM-dd HH:mm:ss      {1}" -f (Get-Date).ToUniversalTime(), (("$_") -replace "`r$", "")
            ) -Encoding utf8
        }
    }
    $code = $LASTEXITCODE
    if ($null -eq $code) { $code = 0 }
    return [int]$code
}

function Get-Delay {
    <# Per-outlet floor from politeness (never below the passed base); fall back to the base. #>
    param([string]$Source)
    try {
        $value = (& $Python -c "from gtaf.application.politeness import delay_for; print(int(delay_for('$Source', $Delay)))").Trim()
        if ($value -match '^\d+$') { return [int]$value }
    } catch { }
    return $Delay
}

function Get-Remaining {
    <# Read the source's remaining-uncached dated in-window publications from the read-only script. #>
    param([string]$Source)
    $report = & $Python -u scripts\remaining_bodies.py 2>$null
    foreach ($line in $report) {
        $parts = ("$line" -split "`t")
        if ($parts.Count -ge 2 -and $parts[0] -eq $Source) { return [int]$parts[1] }
    }
    return 0
}

function Test-Resting {
    <# True when the outlet is inside a D-052 cooldown armed by a 429/503 on its backfill walk. #>
    param([string]$Source, [int]$CooldownHours)
    $cursorPath = "data/backfill/$Source.json"
    if (-not (Test-Path $cursorPath)) { return $false }
    try { $cursor = Get-Content $cursorPath -Raw | ConvertFrom-Json } catch { return $false }
    if (-not $cursor.rate_limited_at) { return $false }
    try {
        $blockedAt = [datetime]::Parse(
            $cursor.rate_limited_at,
            [System.Globalization.CultureInfo]::InvariantCulture,
            [System.Globalization.DateTimeStyles]::AssumeUniversal
        )
    } catch { return $false }
    $resumeAt = $blockedAt.AddHours($CooldownHours)
    return ((Get-Date).ToUniversalTime() -lt $resumeAt)
}

# --- Self-test: the bodies argv and the interpreter form only, no database, no network -------------
if ($SelfTest) {
    $ok = $true
    Write-Host "self-test: bodies argv + interpreter form (no database, no network, no walk)"

    & $Python -u -m gtaf --help 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAIL: 'python -m gtaf --help' exited $LASTEXITCODE"
        $ok = $false
    } else {
        Write-Host "PASS: 'python -m gtaf --help' runs"
    }

    $argv = Get-BodiesArguments -Source "formula" -Seconds 2
    Write-Host ("self-test bodies argv: " + ($argv -join " "))
    if ($argv.Length -lt 3 -or $argv[0] -ne "-m" -or $argv[1] -ne "gtaf" -or $argv[2] -ne "ingest-web") {
        Write-Host "FAIL: bodies argv must start with '-m gtaf ingest-web' (a bare 'ingest-web' is run as a file and exits 2)"
        $ok = $false
    } else {
        Write-Host "PASS: bodies argv starts with '-m gtaf ingest-web'"
    }
    foreach ($required in @("--bodies", "--source", "--start", "--end", "--delay", "--bodies-limit")) {
        if ($argv -notcontains $required) {
            Write-Host "FAIL: bodies argv missing $required"
            $ok = $false
        }
    }

    if ($ok) {
        Write-Host "self-test PASS"
        exit 0
    }
    Write-Host "self-test FAIL"
    exit 1
}

$cooldownHours = [int](((& $Python -c "from gtaf.application.politeness import RATE_LIMIT_COOLDOWN; print(int(RATE_LIMIT_COOLDOWN.total_seconds() // 3600))").Trim()))
Write-Line "chain start: wait for rustavi2 walk (launcher $WalkLauncherPid), imedi diagnostic, body backfill, section 4.3 measurement (cooldown ${cooldownHours}h, delay ${Delay}s, bodies-limit $BodiesLimit)"

# --- Phase 0: wait for the Rustavi 2 walk to end ---------------------------------------------------
$waited = 0
while ($true) {
    $launcher = Get-CimInstance Win32_Process -Filter "ProcessId=$WalkLauncherPid" -ErrorAction SilentlyContinue
    $launcherAlive = ($null -ne $launcher) -and ($launcher.CommandLine -like "*run_rustavi2*")
    $rust = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*rustavi2*" }
    if (-not $launcherAlive -and -not $rust) { break }
    Start-Sleep -Seconds 60
    $waited += 60
    if (($waited % 600) -eq 0) { Write-Line ("  still waiting for the walk ({0} min)" -f [int]($waited / 60)) }
}
Write-Line ("walk ended after {0} min of waiting; pausing 10 s for the walk's DB handle to close" -f [int]($waited / 60))
Start-Sleep -Seconds 10

# --- Phase 1: Imedi day-gap diagnostic (DB free; this is 'before the measurement') -----------------
Write-Line "imedi day diagnostic -> logs/imedi-days.log"
$diag = & $Python -u scripts\imedi_days.py 2>&1
$diag | Add-Content -Path "logs/imedi-days.log" -Encoding utf8
foreach ($line in $diag) {
    if ($null -ne $line) {
        Add-Content -Path $LogFile -Value (
            "{0:yyyy-MM-dd HH:mm:ss      {1}" -f (Get-Date).ToUniversalTime(), (("$line") -replace "`r$", "")
        ) -Encoding utf8
    }
}

# --- Pre-check: the cache must be single-version, else a bodies pass refuses (FR-13.4) -------------
$versions = & $Python -u scripts\cache_versions.py 2>&1
foreach ($line in $versions) {
    if ($null -ne $line) { Add-Content -Path $LogFile -Value ("   " + $line) -Encoding utf8 }
}
$stale = 0
$staleLine = $versions | Where-Object { "$_" -like "stale=*" } | Select-Object -First 1
if ($staleLine) { $stale = [int](("$staleLine" -split "=")[1]) }
if ($stale -gt 0) {
    Write-Line "STOP: cache has $stale stale bodies; run gtaf ingest-web --refetch-bodies first (FR-13.4)"
    exit 1
}

# --- Phase 2: body backfill loop ------------------------------------------------------------------
$subjects = @()
$baseline = & $Python -u scripts\remaining_bodies.py 2>&1
foreach ($line in $baseline) {
    $parts = ("$line" -split "`t")
    if ($parts.Count -ge 3) {
        $src = $parts[0]; $rem = [int]$parts[1]; $tot = [int]$parts[2]
        Write-Line ("remaining {0}: {1}/{2}" -f $src, $rem, $tot)
        if ($rem -gt 0) { $subjects += $src }
    }
}
Write-Line ("body backfill subjects: " + ($(if ($subjects) { $subjects -join ", " } else { "(none)" })))

foreach ($src in $subjects) {
    if (Test-Resting $src $cooldownHours) {
        Write-Line "bodies $src skipped: resting under D-052 (inside its 429/503 cooldown)"
        continue
    }
    $delay = Get-Delay $src
    $prev = Get-Remaining $src
    $pass = 0
    while ($pass -lt $MaxPasses -and $prev -gt 0) {
        $pass++
        Write-Line "bodies $src pass $pass start (remaining $prev) at ${delay}s"
        $code = Invoke-Capture (Get-BodiesArguments -Source $src -Seconds $delay)
        Write-Line "bodies $src pass $pass exit $code"
        if ($code -ne 0) { Write-Line "STOP: bodies $src exited $code (see above: mixed versions or error)"; exit $code }
        $now = Get-Remaining $src
        Write-Line "  bodies $src remaining now $now (was $prev)"
        if ($now -ge $prev) {
            Write-Line "  bodies ${src}: a pass no longer reduces remaining ($now) - residual is no_body/blocked/failed"
            break
        }
        $prev = $now
    }
    Write-Line "bodies $src done (remaining $prev)"
}

# --- Phase 3: SPEC-022 section 4.3 measurement -----------------------------------------------------
Write-Line "measurement: spikes/web_topic_eval.py $Start..$End -> logs/web-topic-eval.md"
$meas = & $Python -u spikes\web_topic_eval.py --start $Start --end $End 2>&1
$mcode = $LASTEXITCODE
if ($null -eq $mcode) { $mcode = 0 }
($meas | Out-String) | Add-Content -Path "logs/web-topic-eval.md" -Encoding utf8
foreach ($line in $meas) {
    if ($null -ne $line) {
        Add-Content -Path $LogFile -Value ("      {0}" -f (("$line") -replace "`r$", "")) -Encoding utf8
    }
}
Write-Line "measurement exit $mcode"
if ($mcode -ne 0) { Write-Line "STOP: measurement exited $mcode"; exit $mcode }

Write-Line "chain complete"
exit 0

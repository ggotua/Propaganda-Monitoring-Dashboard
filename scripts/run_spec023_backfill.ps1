<#
.SYNOPSIS
    Run the SPEC-023 backfill sequence unattended, one step at a time, never overlapping.

.DESCRIPTION
    SPEC-023's "Required order of work" as a single chained script:

      1. re-fetch the cached bodies whose extractor version is not current (FR-13.2), until the
         cache is single-version;
      2. walk Imedi's archive pages to 2026-10-01 (FR-1, cards only - A2);
      3. walk TV Pirveli's ids to 2026-10-01 (FR-1);
      4. walk Rustavi 2's ids to 2026-10-01 (FR-1);
      5. run the shared body pass until every dated publication has a body (FR-8, SPEC-022 section 4.4).

    Each step runs to completion before the next starts, and each `gtaf` invocation opens and closes its own
    database connection, so the single-writer rule (D-005) holds throughout: nothing here runs in parallel and
    a run that is interrupted leaves a resumable cursor. Steps 2-4 stop at a request cap and are re-invoked
    until their cursor says `complete`, which is what makes the whole sequence resumable overnight.

    Step 1 is a gate rather than a task: if the cache still holds more than one extractor version after the
    re-fetch, the sequence stops there. SPEC-023 is explicit that the walks must not start on a mixed cache,
    and the body pass refuses one anyway (FR-13.4).

    Exactly one `gtaf collect` can exist at a time; the two Windows scheduled tasks that used to compete for
    the write lock are disabled (D-051), so this script is the only writer while it runs.

.PARAMETER Python
    Interpreter to use. Default: the project virtual environment.

.PARAMETER Delay
    Seconds between requests to one origin. Never below 2 (SPEC-020 FR-5).

.PARAMETER MaxRequests
    Requests per walk invocation. Default 400 (SPEC-020 FR-8 / SPEC-023 section 4).

.PARAMETER Start
    Coverage window start the walks must reach. Default 2026-10-01.

.PARAMETER LogFile
    Where the run's own log goes. Default: logs/spec023-backfill.log.

.EXAMPLE
    .\scripts\run_spec023_backfill.ps1

.EXAMPLE
    .\scripts\run_spec023_backfill.ps1 -Delay 3 -MaxRequests 200
#>
[CmdletBinding()]
param(
    [string]$Python = ".\.venv\Scripts\python.exe",
    [int]$Delay = 2,
    [int]$MaxRequests = 400,
    [string]$Start = "2026-10-01",
    [string]$LogFile = "logs/spec023-backfill.log",
    [int]$MaxIterations = 60
)

$ErrorActionPreference = "Stop"
Set-Location -Path (Split-Path -Parent $PSScriptRoot)

function Write-Step {
    param([string]$Message)
    $line = "{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date).ToUniversalTime(), $Message
    Write-Host $line
    Add-Content -Path $LogFile -Value $line -Encoding utf8
}

function Invoke-Gtaf {
    <# Run one gtaf subcommand, log it, and return its exit code. #>
    param([string[]]$Arguments, [string]$Label)
    Write-Step "  > gtaf $($Arguments -join ' ')"
    & $Python -m gtaf @Arguments
    $code = $LASTEXITCODE
    Write-Step "  < $Label exit $code"
    return $code
}

function Get-CacheVersions {
    <# Return the body cache's version distribution as @{ version = count }. #>
    $counts = @{}
    if (Test-Path "data/web-body") {
        foreach ($file in Get-ChildItem "data/web-body" -Filter *.txt) {
            $sidecar = Join-Path $file.DirectoryName ($file.BaseName + ".ver")
            $version = if (Test-Path $sidecar) { (Get-Content $sidecar -Raw).Trim() } else { "unknown" }
            if (-not $counts.ContainsKey($version)) { $counts[$version] = 0 }
            $counts[$version] = $counts[$version] + 1
        }
    }
    return $counts
}

$started = Get-Date
$extractorVersion = (& $Python -c "from gtaf.domain.web import EXTRACTOR_VERSION; print(EXTRACTOR_VERSION)").Trim()
Write-Step "SPEC-023 backfill sequence starting (delay ${Delay}s, $MaxRequests requests/run, window from $Start, extractor v$extractorVersion)"
Write-Step "Only writer: the GTAF daily collection and validation tasks are disabled (D-051)."

# --- Step 1: the cache must be single-version before any walk starts -------------------------------
Write-Step "step 1/5 - re-fetch cached bodies at the current extractor version (FR-13.2)"
$iteration = 0
while ($true) {
    $iteration++
    if ($iteration -gt 5) {
        Write-Step "STOP: the cache is still not single-version after 5 re-fetch passes"
        exit 1
    }
    $versions = Get-CacheVersions
    $summary = ($versions.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join ", "
    Write-Step "  cache: $summary"
    $stale = 0
    foreach ($key in $versions.Keys) { if ($key -ne $extractorVersion) { $stale += $versions[$key] } }
    if ($stale -eq 0) {
        Write-Step "  cache is single-version (v$extractorVersion); the body pass may run"
        break
    }
    $code = Invoke-Gtaf -Arguments @("ingest-web", "--refetch-bodies", "--delay", "$Delay", "--bodies-limit", "400") -Label "refetch-bodies"
    if ($code -ne 0) {
        Write-Step "STOP: refetch-bodies exited $code; the walks must not start on a mixed cache"
        exit 1
    }
}

# --- Steps 2-4: the three walks, each resumed until its cursor says complete ----------------------
foreach ($outlet in @("imedi", "tvpirveli", "rustavi2")) {
    $label = switch ($outlet) {
        "imedi" { "2/5" }
        "tvpirveli" { "3/5" }
        "rustavi2" { "4/5" }
    }
    Write-Step "step $label - walk $outlet back to $Start (FR-1, FR-2)"
    $runs = 0
    $previous = -1
    while ($true) {
        $runs++
        if ($runs -gt $MaxIterations) {
            Write-Step "STOP: $outlet did not complete within $MaxIterations runs"
            exit 1
        }
        $code = Invoke-Gtaf -Arguments @(
            "ingest-web", "--source", $outlet, "--backfill",
            "--start", $Start, "--max-requests", "$MaxRequests", "--delay", "$Delay"
        ) -Label "backfill $outlet"
        if ($code -ne 0) {
            Write-Step "STOP: backfill $outlet exited $code"
            exit 1
        }
        $cursorPath = "data/backfill/$outlet.json"
        if (Test-Path $cursorPath) {
            $cursor = Get-Content $cursorPath -Raw | ConvertFrom-Json
            Write-Step "  cursor: next=$($cursor.next_position) requests=$($cursor.requests_total) oldest=$($cursor.oldest_date) complete=$($cursor.complete)"
            if ($cursor.complete -eq $true) { break }
            if ($cursor.requests_total -eq $previous) {
                Write-Step "STOP: $outlet made no progress this run (blocked or site down); rerun the script to resume"
                exit 1
            }
            $previous = $cursor.requests_total
        } else {
            Write-Step "STOP: $outlet wrote no cursor"
            exit 1
        }
    }
}

# --- Step 5: the shared body pass, until every dated publication has a body ----------------------
Write-Step "step 5/5 - shared body pass for every source (FR-8, SPEC-022 section 4.4)"
$pass = 0
while ($true) {
    $pass++
    if ($pass -gt $MaxIterations) {
        Write-Step "STOP: the body pass did not finish within $MaxIterations runs"
        exit 1
    }
    $code = Invoke-Gtaf -Arguments @("ingest-web", "--bodies", "--delay", "$Delay", "--bodies-limit", "400") -Label "bodies pass"
    if ($code -ne 0) {
        Write-Step "STOP: the body pass exited $code (a refusal here means the cache is not single-version)"
        exit 1
    }
    $dated = & $Python -c "import duckdb;c=duckdb.connect('data/gtaf.duckdb',read_only=True);print(c.execute('select count(*) from publications where published_at is not null').fetchone()[0]);c.close()"
    if (-not $dated) {
        Write-Step "STOP: could not read the dated-publication count; not looping blindly"
        exit 1
    }
    $cached = (Get-ChildItem "data/web-body" -Filter *.txt -ErrorAction SilentlyContinue).Count
    Write-Step "  dated publications $dated, cached bodies $cached (pass $pass)"
    if ([int]$dated -le [int]$cached) { break }
}

$elapsed = (Get-Date) - $started
Write-Step ("SPEC-023 sequence complete in {0:hh}h{0:mm}m{0:ss}s" -f $elapsed)
Write-Step "Next: refresh docs/COVERAGE-REPORT1.md from the walks' coverage_from (SPEC-023 step 7)."


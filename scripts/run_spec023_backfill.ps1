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
    Seconds between requests to one origin. Never below 2 (SPEC-020 FR-5). An outlet whose floor in
    gtaf.application.politeness is higher (Rustavi 2: 6 s) is walked at that floor, never faster (D-052).

.PARAMETER MaxRequests
    Requests per walk invocation. Default 400 (SPEC-020 FR-8 / SPEC-023 section 4).

.PARAMETER Start
    Coverage window start the walks must reach. Default 2026-10-01.

.PARAMETER LogFile
    Where the run's own log goes. Default: logs/spec023-backfill.log.

.PARAMETER SelfTest
    Check the step plumbing and stop: no database, no network, no walk. Run this after touching
    Invoke-Step or Write-Detail.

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
    [int]$MaxIterations = 60,
    [switch]$SelfTest
)

$ErrorActionPreference = "Stop"
Set-Location -Path (Split-Path -Parent $PSScriptRoot)

function Write-Step {
    param([string]$Message)
    $line = "{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date).ToUniversalTime(), $Message
    Write-Host $line
    Add-Content -Path $LogFile -Value $line -Encoding utf8
}

function Write-Detail {
    <# A command's own output line, stamped as it arrives, so a long step stays visible while it runs. #>
    param([string]$Message)
    $line = "{0:yyyy-MM-dd HH:mm:ss}      {1}" -f (Get-Date).ToUniversalTime(), $Message
    Write-Host $line
    Add-Content -Path $LogFile -Value $line -Encoding utf8
}

function Invoke-Step {
    <#
        Run one external command, stream everything it prints into the log as it arrives, and return its exit
        code and nothing else. `& $exe @args` puts the command's output objects on this function's pipeline, so
        `return $code` after it would return an ARRAY (the printed table, then the int) and every `$code -ne 0`
        test downstream would be true (measured: the sequence stopped at step 1 with "refetch-bodies exited
        source cached stale ... 0"). So the output never becomes this function's return value.

        Two things here are load-bearing:

          * the output is streamed line by line rather than captured, because a walk spends more than ten
            minutes per request cap and a log written only when a step ends cannot tell a slow step from a
            hung one (measured 2026-12-06: 15 m 40 s of blank log, then one results table);
          * `$ErrorActionPreference` is `Continue` for the duration of the call. A step's own `INFO`/`WARNING`
            lines go to stderr, PowerShell 5.1 turns a native command's stderr into an ErrorRecord, and under
            `Stop` that is a *terminating* NativeCommandError. Measured 2026-12-06 05:18:30 UTC: the Imedi walk
            finished its 400 requests and wrote `INFO ingest.source`, and the sequence died on that line - no
            exit code logged, no next step started.

        A step is judged on `$LASTEXITCODE` alone, which the redirect does not change.
    #>
    param([string[]]$Command, [string]$Label)
    Write-Step "  > $($Command -join ' ')"
    $exe = $Command[0]
    $rest = @()
    if ($Command.Length -gt 1) { $rest = $Command[1..($Command.Length - 1)] }
    $code = 0
    try {
        $ErrorActionPreference = "Continue"
        & $exe @rest 2>&1 | ForEach-Object { if ($null -ne $_) { Write-Detail ("$_" -replace "`r$", "") } }
        $code = $LASTEXITCODE
        if ($null -eq $code) { $code = 0 }
    } finally {
        $ErrorActionPreference = "Stop"
    }
    Write-Step "  < $Label exit $code"
    return [int]$code
}

function Invoke-Gtaf {
    <#
        Run one gtaf subcommand; its output goes to the log, its exit code comes back alone. `-u` is not
        decoration: with stdout on a pipe the interpreter block-buffers, so unbuffered output is what makes the
        walk's progress lines appear while the walk is still running instead of in one burst when it exits.
    #>
    param([string[]]$Arguments, [string]$Label)
    return Invoke-Step -Command (@($Python, "-u", "-m", "gtaf") + $Arguments) -Label $Label
}

function Test-CacheSingleVersion {
    <# True when no body in the distribution carries a version other than the expected one (0 stale passes). #>
    param([hashtable]$Versions, [string]$Expected)
    foreach ($key in $Versions.Keys) {
        if ($key -ne $Expected -and $Versions[$key] -gt 0) { return $false }
    }
    return $true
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

function Get-OutletRateLimitResumeAt {
    <#
        Return the instant an outlet's cursor says it may be walked again after a rate block, or $null when the
        cursor holds no block or the cooldown has already passed (D-052). A 429/503 rests the outlet; the chain
        reads the marker so it does not resume the wall, and moves on to its next step instead.
    #>
    param([string]$Outlet, [int]$CooldownHours)
    $path = "data/backfill/$Outlet.json"
    if (-not (Test-Path $path)) { return $null }
    $cursor = Get-Content $path -Raw | ConvertFrom-Json
    if (-not $cursor.rate_limited_at) { return $null }
    $blockedAt = [datetime]::Parse(
        $cursor.rate_limited_at,
        [System.Globalization.CultureInfo]::InvariantCulture,
        [System.Globalization.DateTimeStyles]::AssumeUniversal
    )
    $resumeAt = $blockedAt.AddHours($CooldownHours)
    if ((Get-Date).ToUniversalTime() -lt $resumeAt) { return $resumeAt }
    return $null
}

# --- Self-test: the step plumbing only, no database and no network ---------------------------------
if ($SelfTest) {
    Write-Step "self-test: step plumbing only (no database, no network, no walk)"
    $ok = $true

    $tableExitZero = Invoke-Step -Label "selftest table exit 0" -Command @(
        $Python, "-c", "print('source  cached  stale'); print('formula  8  0'); raise SystemExit(0)"
    )
    if ($tableExitZero -isnot [int]) {
        Write-Step "FAIL: a step that printed a table returned an array, not an exit code"
        $ok = $false
    }
    if ($tableExitZero -ne 0) {
        Write-Step "FAIL: a step that printed a table and exited 0 returned $tableExitZero"
        $ok = $false
    }

    $tableExitThree = Invoke-Step -Label "selftest table exit 3" -Command @(
        $Python, "-c", "print('source  cached  stale'); print('boom'); raise SystemExit(3)"
    )
    if ($tableExitThree -ne 3) {
        Write-Step "FAIL: a step that printed a table and exited 3 returned $tableExitThree"
        $ok = $false
    }

    # A step's own INFO/WARNING lines go to stderr. That must not be able to end the run: measured
    # 2026-12-06 05:18:30 UTC, the Imedi walk wrote "INFO ingest.source" after 400 requests and the whole
    # sequence died there, because 2>&1 turns native stderr into an ErrorRecord and EAP was Stop.
    $stderrExitThree = Invoke-Step -Label "selftest stderr exit 3" -Command @(
        $Python, "-c",
        "import sys; print('INFO ingest.source', file=sys.stderr, flush=True); raise SystemExit(3)"
    )
    if ($stderrExitThree -ne 3) {
        Write-Step "FAIL: a step that wrote to stderr and exited 3 returned $stderrExitThree"
        $ok = $false
    }

    # Two lines printed two seconds apart must reach the log two seconds apart, i.e. as they arrive rather
    # than in one burst at exit. Measured 2026-12-06: a 15 m 40 s walk logged nothing until it ended.
    $linesBefore = 0
    if (Test-Path $LogFile) { $linesBefore = @(Get-Content $LogFile).Count }
    $null = Invoke-Step -Label "selftest streaming" -Command @(
        $Python, "-u", "-c",
        "import time; print('first', flush=True); time.sleep(2); print('second', flush=True)"
    )
    $stamped = @(Get-Content $LogFile | Select-Object -Skip $linesBefore | Where-Object { $_ -match "  (first|second)$" })
    if ($stamped.Count -ne 2) {
        Write-Step "FAIL: the streaming check found $($stamped.Count) of the step's 2 lines in the log"
        $ok = $false
    } else {
        $firstStamp = [datetime]::ParseExact($stamped[0].Substring(0, 19), "yyyy-MM-dd HH:mm:ss", $null)
        $secondStamp = [datetime]::ParseExact($stamped[1].Substring(0, 19), "yyyy-MM-dd HH:mm:ss", $null)
        if (($secondStamp - $firstStamp).TotalSeconds -lt 2) {
            Write-Step "FAIL: both lines reached the log at once, so a step's output is buffered until it exits"
            $ok = $false
        }
    }

    if (-not (Test-CacheSingleVersion -Versions @{ "2" = 333 } -Expected "2")) {
        Write-Step "FAIL: a single-version cache with 0 stale was not accepted"
        $ok = $false
    }
    if (Test-CacheSingleVersion -Versions @{ "2" = 300; "unknown" = 33 } -Expected "2") {
        Write-Step "FAIL: a mixed cache was accepted"
        $ok = $false
    }

    if ($ok) {
        Write-Step "self-test PASS: exit code passes through, stderr does not end the run, output streams as it arrives, 0 stale passes"
        exit 0
    }
    Write-Step "self-test FAIL"
    exit 1
}

$started = Get-Date
$extractorVersion = (& $Python -c "from gtaf.domain.web import EXTRACTOR_VERSION; print(EXTRACTOR_VERSION)").Trim()
# D-052: the rate-block cooldown is defined once in gtaf.application.politeness; read it so the chain and the
# walk cannot disagree about how long a 429/503 rests an outlet.
$cooldownHours = [int]((& $Python -c "from gtaf.application.politeness import RATE_LIMIT_COOLDOWN; print(int(RATE_LIMIT_COOLDOWN.total_seconds() // 3600))").Trim())
Write-Step "SPEC-023 backfill sequence starting (delay ${Delay}s, $MaxRequests requests/run, window from $Start, extractor v$extractorVersion)"
Write-Step "Per-outlet delay floors and a ${cooldownHours}h cooldown after HTTP 429/503 come from gtaf.application.politeness (D-052)."
Write-Step "Only writer: the GTAF daily collection and validation tasks are disabled (D-051)."

# --- Step 1: the cache must be single-version before any walk starts -------------------------------
Write-Step "step 1/5 - re-fetch cached bodies at the current extractor version (FR-13.2)"
$iteration = 0
$previousStale = $null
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
    if (Test-CacheSingleVersion -Versions $versions -Expected $extractorVersion) {
        Write-Step "  cache is single-version (v$extractorVersion, 0 stale); the body pass may run"
        break
    }
    if ($null -ne $previousStale -and $stale -ge $previousStale) {
        Write-Step "STOP: $stale bodies still carry an older version and the last pass replaced none"
        exit 1
    }
    $previousStale = $stale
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
    # D-052: the effective delay is the larger of --delay and the outlet's floor (politeness.py), and a cursor
    # that marks a live rate block rests the outlet: skip it this session rather than resume the wall.
    $outletDelay = [int]((& $Python -c "from gtaf.application.politeness import delay_for; print(int(delay_for('$outlet', $Delay)))").Trim())
    Write-Step "step $label - walk $outlet back to $Start (FR-1, FR-2) at ${outletDelay}s/request"
    $resumeAt = Get-OutletRateLimitResumeAt -Outlet $outlet -CooldownHours $cooldownHours
    if ($resumeAt) {
        Write-Step "  $outlet is rate-limited (HTTP 429/503); resting it until $($resumeAt.ToString('yyyy-MM-dd HH:mm:ss')) UTC (D-052); not retrying this session; moving to the next step"
        continue
    }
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
            "--start", $Start, "--max-requests", "$MaxRequests", "--delay", "$outletDelay"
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
            if ($cursor.rate_limited_at) {
                # D-052: the outlet answered a request with HTTP 429/503. That is politeness, not progress:
                # resting it for the cooldown and moving to the next step is the fix for the 2026-12-06 hammering.
                $blockedAt = [datetime]::Parse(
                    $cursor.rate_limited_at,
                    [System.Globalization.CultureInfo]::InvariantCulture,
                    [System.Globalization.DateTimeStyles]::AssumeUniversal
                )
                $resumeAt = $blockedAt.AddHours($cooldownHours)
                if ((Get-Date).ToUniversalTime() -lt $resumeAt) {
                    $retry = if ($null -ne $cursor.retry_after) { ", Retry-After $($cursor.retry_after)s" } else { "" }
                    Write-Step "  $outlet asked us to rest (HTTP 429/503 at $($cursor.rate_limited_at) UTC$retry); not retrying this session; it may resume after $($resumeAt.ToString('yyyy-MM-dd HH:mm:ss')) UTC (D-052); moving to the next step"
                    break
                }
            }
            if ($cursor.stalled_reason) {
                # Measured 2026-12-06: Imedi's /archive stops descending at page 199 and answers every higher
                # page with the same 21 cards, so the outlet cannot be walked further back by this mechanism.
                # Resuming would read the same pages again, so the shortfall is recorded and the chain moves on.
                Write-Step "  $outlet is stalled: $($cursor.stalled_reason)"
                Write-Step "  coverage from $($cursor.oldest_date) is all this mechanism can reach; moving to the next step"
                break
            }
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


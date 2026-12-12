# Stores the data Yahoo stops serving, so the samples still to be run are not lost.
# Run by the Windows scheduled task "IDM refresh bars". Three steps, one at a time:
#   1. python -m idm bars --resume   5-minute bars, regular session (first study)
#   2. python -m idm filings         8-K filings from EDGAR (tells step 3 which companies filed)
#   3. python -m idm2 capture        extended-hours 5-minute bars and 1-minute bars around filings
# One line per run goes to data\refresh.log; the full output of the latest run goes to
# data\refresh-last.txt. If anything looks wrong, a file named in $warning appears on the Desktop
# saying what; it is removed by the next clean run.

$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$python = Join-Path $repo '.venv\Scripts\python.exe'
$log = Join-Path $repo 'data\refresh.log'
$last = Join-Path $repo 'data\refresh-last.txt'
$warning = Join-Path ([Environment]::GetFolderPath('Desktop')) 'IDM download needs attention.txt'
$maxFailed = 50      # tickers allowed to fail in one step before it counts as a problem
$maxAgeDays = 10     # newest stored bar older than this counts as a problem

$ErrorActionPreference = 'Continue'
$problems = @()
$notes = @()
$all = @()

function Invoke-Step([string]$name, [string[]]$arguments) {
    $lines = & $python @arguments 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
    $script:all += "=== $name (exit $code) ==="
    $script:all += $lines
    if ($code -ne 0) { $script:problems += "$name stopped with an error (exit $code)." }
    foreach ($line in ($lines | Where-Object { $_ -match 'tickers stored|new filings' })) {
        $script:notes += $line
        if ($line -match '(\d+) failed' -and [int]$Matches[1] -gt $maxFailed) {
            $script:problems += "${name}: $($Matches[1]) tickers failed."
        }
    }
}

Invoke-Step 'bars' @('-m', 'idm', 'bars', '--resume')
Invoke-Step 'filings' @('-m', 'idm', 'filings')
Invoke-Step 'capture' @('-m', 'idm2', 'capture')

# How old is the newest stored bar in each database?
$ageCheck = @'
import sqlite3, sys, time
for path, table in (("data/idm.sqlite", "bars"), ("data/idm2.sqlite", "bars_5m_ext")):
    newest = sqlite3.connect(f"file:{path}?mode=ro", uri=True).execute(f"SELECT MAX(ts) FROM {table}").fetchone()[0]
    print(f"{table} {(time.time() - newest) / 86400:.1f}" if newest else f"{table} none")
'@
foreach ($line in (& $python -c $ageCheck 2>&1 | ForEach-Object { "$_" })) {
    if ($line -match '^(\w+) ([\d.]+)$') {
        if ([double]$Matches[2] -gt $maxAgeDays) { $problems += "Newest bar in $($Matches[1]) is $($Matches[2]) days old." }
    } else {
        $problems += "Could not read the newest bar: $line"
    }
}

$all | Out-File -FilePath $last -Encoding utf8
$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm'
$state = if ($problems.Count) { 'PROBLEM' } else { 'ok' }
"$stamp $state | $($notes -join ' | ')" | Out-File -FilePath $log -Append -Encoding utf8

if ($problems.Count) {
    @("The scheduled download for the information-diffusion-model study had a problem on $stamp.",
      '', $problems, '',
      "Full output: $last",
      'Yahoo keeps 1-minute bars for 30 days and 5-minute bars for 60 trading days. Fix it before then.',
      'This file is removed by the next clean run.') | Out-File -FilePath $warning -Encoding utf8
    exit 1
}
if (Test-Path $warning) { Remove-Item $warning -Confirm:$false }
exit 0

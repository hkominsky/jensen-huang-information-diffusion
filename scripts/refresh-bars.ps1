# Stores NVDA's minute bars (and its comparisons) before Yahoo stops serving them, so later turns
# in the story can be added to the case study. Run by the Windows scheduled task "IDM refresh bars".
# One line per run goes to data\refresh.log; the full output of the latest run goes to
# data\refresh-last.txt. If a run fails, or the newest stored bar is more than 10 days old, a file
# named in $warning appears on the Desktop; the next clean run removes it.

$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$python = Join-Path $repo '.venv\Scripts\python.exe'
$log = Join-Path $repo 'data\refresh.log'
$last = Join-Path $repo 'data\refresh-last.txt'
$warning = Join-Path ([Environment]::GetFolderPath('Desktop')) 'IDM download needs attention.txt'
$maxAgeDays = 10

$ErrorActionPreference = 'Continue'
$problems = @()
$lines = & $python -m case.capture 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
$lines | Out-File -FilePath $last -Encoding utf8
if ($code -ne 0) { $problems += "The download stopped with an error (exit $code)." }
$summary = $lines | Where-Object { $_ -match 'tickers stored' } | Select-Object -Last 1
if ($summary -match '(\d+) failed' -and [int]$Matches[1] -gt 0) { $problems += "$($Matches[1]) tickers failed." }

$ageCheck = @'
import sqlite3, time
newest = sqlite3.connect("file:data/case-nvda.sqlite?mode=ro", uri=True).execute("SELECT MAX(ts) FROM bars_1m_ext WHERE ticker = 'NVDA'").fetchone()[0]
print(f"{(time.time() - newest) / 86400:.1f}" if newest else "none")
'@
$age = (& $python -c $ageCheck 2>&1 | ForEach-Object { "$_" }) -join ' '
if ($age -match '^[\d.]+$') {
    if ([double]$age -gt $maxAgeDays) { $problems += "The newest NVDA minute bar is $age days old." }
} else {
    $problems += "Could not read the newest bar: $age"
}

$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm'
$state = if ($problems.Count) { 'PROBLEM' } else { 'ok' }
"$stamp $state | $summary" | Out-File -FilePath $log -Append -Encoding utf8

if ($problems.Count) {
    @("The scheduled download for the NVDA case study had a problem on $stamp.", '', $problems, '',
      "Full output: $last",
      'Yahoo keeps 1-minute bars for 30 days. Fix it before then.',
      'This file is removed by the next clean run.') | Out-File -FilePath $warning -Encoding utf8
    exit 1
}
if (Test-Path $warning) { Remove-Item $warning -Confirm:$false }
exit 0

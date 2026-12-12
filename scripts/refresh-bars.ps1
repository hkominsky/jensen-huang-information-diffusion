# Stores NVDA's minute bars (and its comparisons) before Yahoo stops serving them, so later turns
# in the story can be added to the case study. Run by the Windows scheduled task "Huang diffusion refresh bars".
#
# The capture decides whether a run was clean and says so with its exit code: 0 is clean, anything
# else is a problem. Each problem it found is printed on a line starting "PROBLEM:".
#
# One line per run goes to data\refresh.log; the full output of the latest run goes to
# data\refresh-last.txt. After a run with a problem, a file named in $warning appears on the
# Desktop; the next clean run removes it.

$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$python = Join-Path $repo '.venv\Scripts\python.exe'
$log = Join-Path $repo 'data\refresh.log'
$last = Join-Path $repo 'data\refresh-last.txt'
$warning = Join-Path ([Environment]::GetFolderPath('Desktop')) 'NVDA download needs attention.txt'

$ErrorActionPreference = 'Continue'
$lines = & $python -m huang_diffusion.capture 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
$lines | Out-File -FilePath $last -Encoding utf8

$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm'
$state = if ($code -eq 0) { 'ok' } else { "PROBLEM (exit $code)" }
"$stamp $state" | Out-File -FilePath $log -Append -Encoding utf8

if ($code -ne 0) {
    $problems = @($lines | Where-Object { $_ -like 'PROBLEM:*' })
    if (-not $problems.Count) { $problems = @("The download stopped with an error (exit $code).") }
    @("The scheduled download for the NVDA case study had a problem on $stamp.", '', $problems, '',
      "Full output: $last",
      'Yahoo keeps 1-minute bars for 30 days. Fix it before then.',
      'This file is removed by the next clean run.') | Out-File -FilePath $warning -Encoding utf8
    exit 1
}
if (Test-Path $warning) { Remove-Item $warning -Confirm:$false }
exit 0

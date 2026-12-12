# Stores every 5-minute bar Yahoo still serves, so the extension sample is not lost.
# Run by the Windows scheduled task "IDM refresh bars". One line per run goes to
# data\bars-refresh.log; the full output of the latest run goes to data\bars-refresh-last.txt.

$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$log = Join-Path $repo 'data\bars-refresh.log'
$last = Join-Path $repo 'data\bars-refresh-last.txt'

$ErrorActionPreference = 'Continue'
$lines = & (Join-Path $repo '.venv\Scripts\python.exe') -m idm bars --resume 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE

$lines | Out-File -FilePath $last -Encoding utf8
$summary = $lines | Where-Object { $_ -match 'tickers stored' } | Select-Object -Last 1
if (-not $summary) { $summary = 'no summary line; see bars-refresh-last.txt' }
$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm'
"$stamp exit=$code $summary" | Out-File -FilePath $log -Append -Encoding utf8
exit $code

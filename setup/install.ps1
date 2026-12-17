# IssueLog installer: copies the extension where pyRevit loads it automatically.
# Safe to run again (updates in place, keeps your config.json).
param([switch]$Quiet)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$src = Join-Path (Split-Path -Parent $here) 'IssueLog.extension'
$version = (Select-String -Path (Join-Path $src 'lib\issuelog_app.py') -Pattern '^VERSION = "(.+)"').Matches[0].Groups[1].Value
Write-Host ""
Write-Host "IssueLog $version - installer" -ForegroundColor Cyan
Write-Host ""

# 1. pyRevit present?
$pyrevit = @(
  (Join-Path $env:APPDATA 'pyRevit-Master'),
  (Join-Path $env:ProgramData 'pyRevit-Master')
) | Where-Object { Test-Path $_ }
$manifests = @()
foreach ($root in @((Join-Path $env:APPDATA 'Autodesk\Revit\Addins'), (Join-Path $env:ProgramData 'Autodesk\Revit\Addins'))) {
  if (Test-Path $root) { $manifests += Get-ChildItem -Path $root -Recurse -Filter 'pyRevit*.addin' -ErrorAction SilentlyContinue }
}
if (-not $pyrevit -and -not $manifests) {
  Write-Host "pyRevit is not installed. IssueLog runs inside pyRevit (free, open source)." -ForegroundColor Yellow
  Write-Host "1. Install pyRevit from the page that is opening now (pick the newest 'pyRevit_..._signed.exe')."
  Write-Host "2. Run this installer again."
  if (-not $Quiet) { Start-Process 'https://github.com/pyrevitlabs/pyRevit/releases/latest' }
  exit 2
}
$years = ($manifests | ForEach-Object { Split-Path -Leaf (Split-Path -Parent $_.FullName) } | Sort-Object -Unique) -join ', '
Write-Host "pyRevit found$(if ($years) { " (Revit $years)" })."

# 2. Copy the extension
$extRoot = Join-Path $env:APPDATA 'pyRevit\Extensions'
$dst = Join-Path $extRoot 'IssueLog.extension'
New-Item -ItemType Directory -Force -Path $extRoot | Out-Null
$keep = $null
if (Test-Path (Join-Path $dst 'config.json')) { $keep = Get-Content -Raw -Encoding UTF8 (Join-Path $dst 'config.json') }
if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
Copy-Item -Recurse -Force $src $dst
Get-ChildItem -Path $dst -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
Get-ChildItem -Path $dst -Recurse -File | Unblock-File
if ($keep) { [IO.File]::WriteAllText((Join-Path $dst 'config.json'), $keep, (New-Object Text.UTF8Encoding($false))); Write-Host "Kept your config.json." }

# 3. Check the copy
$need = @('lib\issuelog_core.py','lib\issuelog_revit.py','lib\issuelog_app.py','lib\issuelog_store.py','lib\issuelog_ui.py',
          'IssueLog.tab\Issue Log.panel\Save Issue.pushbutton\script.py',
          'IssueLog.tab\Issue Log.panel\Change Log.pushbutton\script.py',
          'IssueLog.tab\Issue Log.panel\Report.pushbutton\script.py')
$missing = $need | Where-Object { -not (Test-Path (Join-Path $dst $_)) }
if ($missing) { Write-Host "Copy incomplete: $($missing -join ', ')" -ForegroundColor Red; exit 3 }

Write-Host ""
Write-Host "Installed to $dst" -ForegroundColor Green
if (Get-Process -Name Revit -ErrorAction SilentlyContinue) {
  Write-Host "Revit is open: click the pyRevit tab > Reload. The IssueLog tab then appears."
} else {
  Write-Host "Start Revit. The IssueLog tab appears next to the pyRevit tab."
}
exit 0

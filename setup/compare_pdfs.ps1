# Compare two PDF issues (files or folders), cloud what changed, write the change log.
# First run sets up a private Python environment in %LOCALAPPDATA%\IssueLog\pdfenv (needs internet once).
param([string]$Old, [string]$New)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$tool = Join-Path (Split-Path -Parent $here) 'pdf\pdfdiff.py'
$envDir = Join-Path $env:LOCALAPPDATA 'IssueLog\pdfenv'
$py = Join-Path $envDir 'Scripts\python.exe'

if (-not (Test-Path $py)) {
  $base = $null
  foreach ($c in @('py', 'python')) { if (Get-Command $c -ErrorAction SilentlyContinue) { $base = $c; break } }
  if (-not $base) {
    Write-Host "Python 3 is needed for the PDF compare. Install it from the page that is opening (tick 'Add to PATH'), then run this again." -ForegroundColor Yellow
    Start-Process 'https://www.python.org/downloads/windows/'
    exit 2
  }
  Write-Host "First run: setting up (about a minute)..."
  if ($base -eq 'py') { & py -3 -m venv $envDir } else { & python -m venv $envDir }
  & $py -m pip install --quiet --disable-pip-version-check pymupdf
  if ($LASTEXITCODE -ne 0) { Write-Host "Could not install PyMuPDF (no internet?)." -ForegroundColor Red; exit 3 }
}

function Ask($what) {
  $p = Read-Host "Drag the $what PDF (or folder of PDFs) into this window, then press Enter"
  return $p.Trim().Trim('"')
}
if (-not $Old) { $Old = Ask 'OLD issue' }
if (-not $New) { $New = Ask 'NEW issue' }
foreach ($p in @($Old, $New)) { if (-not (Test-Path $p)) { Write-Host "Not found: $p" -ForegroundColor Red; exit 4 } }
$name = [IO.Path]::GetFileNameWithoutExtension($New.TrimEnd('\'))
$out = Join-Path (Split-Path -Parent ($New.TrimEnd('\'))) ("$name" + '_changes')
& $py $tool $Old $New $out
if ($LASTEXITCODE -ne 0) { Write-Host "The compare failed. Use the Report button in Revit, or send the text above." -ForegroundColor Red; exit 5 }
Start-Process $out
exit 0

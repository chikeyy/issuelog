# Removes IssueLog from pyRevit. Your saved issues and change logs (next to your models) are not touched.
$dst = Join-Path $env:APPDATA 'pyRevit\Extensions\IssueLog.extension'
if (Test-Path $dst) { Remove-Item -Recurse -Force $dst; Write-Host "IssueLog removed. Reload pyRevit or restart Revit." -ForegroundColor Green }
else { Write-Host "IssueLog is not installed." }
exit 0

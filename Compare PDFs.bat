@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\compare_pdfs.ps1" %*
echo.
pause

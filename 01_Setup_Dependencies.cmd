@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_dependencies.ps1"
if errorlevel 1 (echo Setup failed. & pause & exit /b 1)
echo Setup complete.
pause

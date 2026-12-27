@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0test_offline.ps1"
if errorlevel 1 (echo Validation failed. & pause & exit /b 1)
pause

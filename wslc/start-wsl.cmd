@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-wsl.ps1" %*
exit /b %ERRORLEVEL%

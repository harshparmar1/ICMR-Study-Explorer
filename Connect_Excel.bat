@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -File "%~dp0ExcelLive.ps1"
pause

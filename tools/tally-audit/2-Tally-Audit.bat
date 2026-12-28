@echo off
title Stockbook - Tally audit, step 2 (Tally computer, read only)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tally-audit.ps1"
echo.
pause

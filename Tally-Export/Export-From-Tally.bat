@echo off
title Stockbook - export from Tally
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0export-from-tally.ps1"
echo.
pause

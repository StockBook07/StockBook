@echo off
title Stockbook - Tally quick test (Tally computer, read only)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tally-quick-test.ps1"
echo.
pause

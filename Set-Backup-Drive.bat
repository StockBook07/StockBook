@echo off
setlocal
cd /d "%~dp0backend"
title Stockbook - choose a backup drive
if not exist ".venv\Scripts\python.exe" (
  echo Stockbook is not set up on this computer. Run 1-Setup.bat first.
  pause
  exit /b 1
)
echo.
echo  Every backup is saved on this computer AND as an extra copy on another drive.
echo  Pick a DIFFERENT drive from the one Stockbook's data is on.
echo.
echo  Drives on this computer:
powershell -NoProfile -Command "Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Free -ne $null } | ForEach-Object { '    ' + $_.Name + ':   ' + [math]::Round($_.Free / 1GB, 1) + ' GB free' }"
echo.
echo  Stockbook's data is on drive:  %~d0
echo.
set "DRV="
set /p "DRV=Type the drive letter for backups, for example E, then press Enter: "
if not defined DRV (
  echo Nothing typed - no change.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" manage.py set-backup-dir "%DRV%"
echo.
pause

@echo off
setlocal
cd /d "%~dp0"
title Stockbook - daily backup from the server
echo.
echo  ==========================================================
echo    STOCKBOOK: keep a copy of the server's data on this computer
echo  ==========================================================
echo.
echo  Keep this folder on this computer's disk, not on a pen drive.
echo  From Stockbook  Settings  -  Keys for other computers  you need
echo  the SERVER ADDRESS and the BACKUP KEY.
echo.
set "SERVER="
set "KEY="
set "FOLDER="
set /p "SERVER=Server address, for example https://myshop.duckdns.org : "
set /p "KEY=Backup key: "
set /p "FOLDER=Folder for the backups, for example D:\StockbookServerBackups : "
if not defined SERVER goto :missing
if not defined KEY goto :missing
if not defined FOLDER goto :missing

> "backup-settings.txt" echo server=%SERVER%
>> "backup-settings.txt" echo key=%KEY%
>> "backup-settings.txt" echo folder=%FOLDER%
>> "backup-settings.txt" echo keep=30

echo.
echo  Downloading a first backup to check...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0download-backup.ps1"
if errorlevel 1 (
  echo  It did not work - check the address and key above, then run this file again.
  pause
  exit /b 1
)

schtasks /Create /F /TN "Stockbook\Server backup" /SC DAILY /ST 22:00 /TR "powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File \"%~dp0download-backup.ps1\"" >nul
schtasks /Create /F /TN "Stockbook\Server backup at logon" /SC ONLOGON /TR "powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File \"%~dp0download-backup.ps1\"" >nul 2>&1
echo.
echo  Done. A backup is downloaded every day at 10 PM and whenever you log in.
echo  The last 30 are kept in %FOLDER%. A record is in backup-log.txt.
echo  To bring a backup back: Stockbook  Settings  -  Backups  -  Restore from a backup file.
pause
exit /b 0

:missing
echo  All three answers are needed. Nothing was changed.
pause
exit /b 1

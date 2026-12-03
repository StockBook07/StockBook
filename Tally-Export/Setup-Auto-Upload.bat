@echo off
setlocal
cd /d "%~dp0"
title Stockbook - automatic upload from Tally
echo.
echo  ==========================================================
echo    STOCKBOOK: connect Tally Prime to your Stockbook server
echo    Run this on the computer where TALLY PRIME is installed.
echo  ==========================================================
echo.
echo  Keep this folder on this computer's disk, for example C:\Stockbook-Tally
echo  - not on a pen drive - because it keeps running in the background.
echo.
if exist "upload-settings.txt" (
  echo  Using the server address and key saved before.
  echo  ^(To change them, delete upload-settings.txt and run this again.^)
  goto :have
)
echo  You need two things from Stockbook  Settings  -  Keys for other computers:
echo    the SERVER ADDRESS and the TALLY UPLOAD KEY.
echo.
set "SERVER="
set "KEY="
set /p "SERVER=Server address, for example https://myshop.duckdns.org : "
set /p "KEY=Tally upload key: "
if not defined SERVER goto :missing
if not defined KEY goto :missing
> "upload-settings.txt" echo server=%SERVER%
>> "upload-settings.txt" echo key=%KEY%
>> "upload-settings.txt" echo years=10

:have
rem Files of the older version, no longer used
if exist "last-upload-date.txt" del "last-upload-date.txt"
if exist "upload-resume-date.txt" del "upload-resume-date.txt"
if exist "last-sync-time.txt" del "last-sync-time.txt"

echo.
echo  Checking the connection...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0upload-to-stockbook.ps1" -Test

echo.
echo  Setting it to check every 2 minutes (no window pops up)...
schtasks /Create /F /TN "Stockbook\Tally upload" /SC MINUTE /MO 2 /TR "wscript.exe \"%~dp0run-hidden.vbs\"" >nul
if errorlevel 1 (
  echo  Could not create the scheduled task. Try running this file as administrator.
  pause
  exit /b 1
)
schtasks /Change /TN "Stockbook\Tally upload" /ENABLE >nul 2>&1
echo  Done.
echo.
echo  Sending the first batch now. If a company is new to Stockbook it reads all
echo  its bills, which can take a while. Keep Tally open.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0upload-to-stockbook.ps1"
echo.
echo  From now on, while this computer is on and Tally is open:
echo    - it syncs by itself every 30 minutes
echo    - "Sync now" in Stockbook (Settings, Tally connection) works from any phone
echo      or computer within about 2 minutes.
echo  A record is kept in upload-log.txt in this folder.
pause
exit /b 0

:missing
echo  Both the server address and the key are needed. Nothing was changed.
pause
exit /b 1

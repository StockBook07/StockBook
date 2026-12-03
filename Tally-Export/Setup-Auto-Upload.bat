@echo off
setlocal
cd /d "%~dp0"
title Stockbook - automatic upload from Tally
echo.
echo  ==========================================================
echo    STOCKBOOK: send Tally data to your Stockbook server
echo    Run this on the computer where TALLY PRIME is installed.
echo  ==========================================================
echo.
echo  Keep this folder on this computer's disk, for example C:\Stockbook-Tally
echo  - not on a pen drive - because it runs every 30 minutes.
echo.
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
rem Start the history upload from the beginning (bills already on the server are skipped there)
if exist "last-upload-date.txt" del "last-upload-date.txt"
if exist "upload-resume-date.txt" del "upload-resume-date.txt"

echo.
echo  Checking the connection...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0upload-to-stockbook.ps1" -Test

echo.
echo  Setting it to run every 30 minutes...
schtasks /Create /F /TN "Stockbook\Tally upload" /SC MINUTE /MO 30 /TR "powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File \"%~dp0upload-to-stockbook.ps1\"" >nul
if errorlevel 1 (
  echo  Could not create the scheduled task. Try running this file as administrator.
  pause
  exit /b 1
)
echo  Done.
echo.
echo  Sending the first batch now. The first time it reads up to 10 years
echo  of bills, so it can take a while. Keep Tally open.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0upload-to-stockbook.ps1"
echo.
echo  From now on it runs by itself every 30 minutes while Tally is open.
echo  A record is kept in upload-log.txt in this folder.
pause
exit /b 0

:missing
echo  Both the server address and the key are needed. Nothing was changed.
pause
exit /b 1

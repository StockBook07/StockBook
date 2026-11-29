@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Stockbook - Setup
echo.
echo  ==========================================================
echo     STOCKBOOK SETUP  (run this once)
echo  ==========================================================
echo.

rem ---- Needs administrator rights (firewall + auto-start) ----
net session >nul 2>&1
if errorlevel 1 (
  echo  Please close this window, RIGHT-CLICK "1-Setup.bat"
  echo  and choose "Run as administrator".
  echo.
  pause
  exit /b 1
)

rem ---- Only ONE computer keeps the data ----
echo  Stockbook keeps ALL its data on ONE main computer - the one at the shop
echo  that stays on. Every other laptop and phone only installs the app and
echo  sees the same data. Do not set up a second main computer.
echo.
choice /C YN /M "  Is THIS the main Stockbook computer"
if errorlevel 2 goto :not_main
if exist "NOT-THE-MAIN-COMPUTER.txt" del "NOT-THE-MAIN-COMPUTER.txt"
echo.

rem ---- Step 1: find Python ----
echo  [1/6] Looking for Python...
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY python --version >nul 2>&1 && set "PY=python"
if not defined PY (
  echo        Python is not installed. Trying to install it automatically...
  winget install -e --id Python.Python.3.12 --scope machine --accept-package-agreements --accept-source-agreements
  echo.
  echo  ----------------------------------------------------------
  echo   If Python installed successfully, CLOSE this window and
  echo   run "1-Setup.bat" as administrator again.
  echo.
  echo   If it did not install, download Python from python.org,
  echo   and on the first install screen TICK "Add python.exe to PATH".
  echo  ----------------------------------------------------------
  pause
  exit /b 1
)
for /f "delims=" %%v in ('%PY% --version') do echo        Found %%v

rem ---- Step 2: private Python environment for the app ----
echo  [2/6] Preparing the app (first time takes a few minutes)...
if not exist "backend\.venv\Scripts\python.exe" (
  %PY% -m venv "backend\.venv"
  if errorlevel 1 goto :failed
)
set "APPPY=%~dp0backend\.venv\Scripts\python.exe"
"%APPPY%" -m pip install --quiet --upgrade pip
"%APPPY%" -m pip install --quiet -r "backend\requirements.txt"
if errorlevel 1 goto :failed
echo        Done.

rem ---- Step 3: settings file ----
if not exist "backend\.env" (
  > "backend\.env" echo # Stockbook settings. Lines starting with # are ignored.
  >>"backend\.env" echo # An extra copy of every backup goes to another drive. Easiest: run Set-Backup-Drive.bat
  >>"backend\.env" echo # BACKUP_DIR=E:\StockbookBackups
  >>"backend\.env" echo # How many backups to keep:
  >>"backend\.env" echo KEEP_BACKUPS=60
  >>"backend\.env" echo STOCKBOOK_PORT=8000
)

rem ---- Step 4: admin login ----
echo.
echo  [3/6] Create the ADMIN login (for you / your father).
"%APPPY%" "backend\manage.py" create-admin
if errorlevel 1 goto :failed

rem ---- Step 5: allow phones to connect ----
echo.
echo  [4/6] Allowing phones on your network to open the app...
netsh advfirewall firewall delete rule name="Stockbook" >nul 2>&1
netsh advfirewall firewall add rule name="Stockbook" dir=in action=allow protocol=TCP localport=8000 profile=any >nul
echo        Done.

rem ---- Step 6: auto-start and daily backup ----
echo  [5/6] Starting automatically when this computer is turned on...
schtasks /Create /F /TN "Stockbook\Start" /SC ONLOGON /TR "\"%~dp02-Start-Stockbook.bat\"" >nul
echo        Done.
echo        Daily backup at 9:00 PM (and a backup every time the app starts)...
schtasks /Create /F /TN "Stockbook\Daily backup" /SC DAILY /ST 21:00 /TR "\"%~dp0Backup-Now.bat\" quiet" >nul
echo        Done.

echo.
echo  [6/6] This computer is now the app's server, so it should not go to sleep.
choice /C YN /M "        Turn off sleep while plugged in"
if errorlevel 2 (
  echo        Skipped. Remember: if the computer sleeps, the app stops working.
) else (
  powercfg /change standby-timeout-ac 0
  powercfg /change hibernate-timeout-ac 0
  echo        Sleep turned off.
)

echo.
echo  ==========================================================
echo    SETUP COMPLETE!
echo    Now double-click "2-Start-Stockbook.bat" to start the app.
echo  ==========================================================
pause
exit /b 0

:not_main
> "NOT-THE-MAIN-COMPUTER.txt" echo This is NOT the main Stockbook computer. Do not start Stockbook here - open the Stockbook app instead.
schtasks /Delete /F /TN "Stockbook\Start" >nul 2>&1
schtasks /Delete /F /TN "Stockbook\Daily backup" >nul 2>&1
echo.
echo  ==========================================================
echo    OK - this computer will only USE Stockbook, not run it.
echo  ==========================================================
echo   1. Install Tailscale from tailscale.com/download and sign in
echo      with the same account as the shop computer.
echo   2. Open the Stockbook app link in Chrome - it is shown on the
echo      shop computer, like  https://shop-pc.tail1234.ts.net
echo   3. Log in and click "Install app" at the top.
echo.
if exist "backend\data\stockbook.db" (
  echo  NOTE: this computer already has Stockbook data from earlier.
  echo  If that is your real data, copy the folder  backend\data  to the
  echo  same place on the shop computer BEFORE starting Stockbook there.
  echo.
)
pause
exit /b 0

:failed
echo.
echo  Something went wrong (see the messages above).
echo  Check the internet connection and run "1-Setup.bat" again.
pause
exit /b 1

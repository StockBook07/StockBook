@echo off
setlocal
title Stockbook - Tally computer setup
echo.
echo  ==========================================================
echo    Run this on the computer where TALLY PRIME is installed
echo    (not on the Stockbook computer)
echo  ==========================================================
echo.
net session >nul 2>&1
if errorlevel 1 (
  echo  Please close this window, RIGHT-CLICK "Tally-Computer-Setup.bat"
  echo  and choose "Run as administrator".
  pause
  exit /b 1
)

echo  Allowing Stockbook to read Tally on port 9000 - only over Tailscale...
netsh advfirewall firewall delete rule name="Tally for Stockbook" >nul 2>&1
netsh advfirewall firewall add rule name="Tally for Stockbook" dir=in action=allow protocol=TCP localport=9000 remoteip=100.64.0.0/10 profile=any >nul
if errorlevel 1 (
  echo  Could not add the firewall rule.
  pause
  exit /b 1
)
echo  Done.
echo.

set "TSEXE=tailscale"
if exist "%ProgramFiles%\Tailscale\tailscale.exe" set "TSEXE=%ProgramFiles%\Tailscale\tailscale.exe"
set "TSIP="
for /f "usebackq delims=" %%i in (`"%TSEXE%" ip -4 2^>nul`) do if not defined TSIP set "TSIP=%%i"

if defined TSIP (
  echo  In Stockbook go to  Settings ^> Tally connection ^> Tally address  and type:
  echo.
  echo        http://%TSIP%:9000
  echo.
  echo  Also check in Tally Prime: F1 Help ^> Settings ^> Connectivity ^>
  echo  Client/Server configuration: "TallyPrime acts as: Both", Port 9000.
) else (
  echo  Tailscale is not installed or not signed in on this computer.
  echo  1. Install it from tailscale.com/download
  echo  2. Sign in with the SAME account as the shop computer
  echo  3. Run this file again to see the address to type in Stockbook.
)
echo.
pause

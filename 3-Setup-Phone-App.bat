@echo off
setlocal
cd /d "%~dp0"
title Stockbook - phone app link
echo.
echo  ==========================================================
echo    STOCKBOOK PHONE APP LINK  (run on the SHOP computer)
echo  ==========================================================
echo.
net session >nul 2>&1
if errorlevel 1 (
  echo  Please close this window, RIGHT-CLICK "3-Setup-Phone-App.bat"
  echo  and choose "Run as administrator".
  pause
  exit /b 1
)

set "TSEXE=tailscale"
if exist "%ProgramFiles%\Tailscale\tailscale.exe" set "TSEXE=%ProgramFiles%\Tailscale\tailscale.exe"
"%TSEXE%" version >nul 2>&1
if errorlevel 1 (
  echo  Tailscale is not installed on this computer.
  echo  Install it from tailscale.com/download, sign in, then run this file again.
  pause
  exit /b 1
)

echo  Turning on the secure https link for Stockbook...
echo  If Tailscale shows a web address to enable HTTPS, open it, click Enable,
echo  then come back here.
echo.
"%TSEXE%" serve --bg 8000
if errorlevel 1 (
  echo.
  echo  It did not work yet. In the Tailscale admin page open  DNS  and make sure
  echo  "MagicDNS" and "HTTPS Certificates" are both enabled, then run this file again.
  pause
  exit /b 1
)
echo.

set "LINK="
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "try { $s = & '%TSEXE%' status --json | ConvertFrom-Json; 'https://' + $s.Self.DNSName.TrimEnd('.') } catch { '' }"`) do set "LINK=%%i"

echo  ==========================================================
echo    DONE. The Stockbook app link is:
echo.
echo        %LINK%
echo.
echo    On every phone and laptop:
echo      1. Install Tailscale and sign in (see SETUP-WINDOWS.md)
echo      2. Open this link in Chrome (iPhone: Safari)
echo      3. Tap "Install app"  (iPhone: Share, then Add to Home Screen)
echo  ==========================================================
echo  This setting stays on after restarts. Keep Stockbook running as usual.
echo.
pause

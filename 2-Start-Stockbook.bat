@echo off
setlocal
cd /d "%~dp0backend"
title Stockbook - KEEP THIS WINDOW OPEN
if exist "%~dp0NOT-THE-MAIN-COMPUTER.txt" (
  echo.
  echo  ==========================================================
  echo    WARNING: this is NOT the main Stockbook computer.
  echo  ==========================================================
  echo   Starting Stockbook here would create a SECOND, separate set
  echo   of data. Open the Stockbook app instead - the shop computer
  echo   keeps all the data, so everything stays the same everywhere.
  echo.
  echo   If this really should become the main computer, run 1-Setup.bat
  echo   again as administrator and answer Y.
  echo.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Stockbook is not set up yet. Right-click "1-Setup.bat" and choose "Run as administrator".
  pause
  exit /b 1
)
".venv\Scripts\python.exe" manage.py backup >nul 2>&1
".venv\Scripts\python.exe" manage.py run
echo.
echo Stockbook has stopped. Double-click "2-Start-Stockbook.bat" to start it again.
pause

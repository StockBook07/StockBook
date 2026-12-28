@echo off
title Stockbook - Tally audit, step 3 (laptop)
cd /d "%~dp0"
call "%~dp0find-python.bat" || exit /b 1
%PY% -B "%~dp0compare.py"

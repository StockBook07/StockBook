@echo off
title Stockbook - Tally audit, step 1 (laptop, read only)
cd /d "%~dp0"
call "%~dp0find-python.bat" || exit /b 1
%PY% -B "%~dp0server_audit.py"

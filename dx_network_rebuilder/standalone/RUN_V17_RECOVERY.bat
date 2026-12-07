@echo off
setlocal
set "PY=%~dp0.runtime\venv\Scripts\python.exe"
if not exist "%PY%" (
 echo Copy files into existing ATCO_Standalone directory. Runtime not found.
 exit /b 1
)
"%PY%" "%~dp0RUN_V17_RECOVERY.py" %*
exit /b %errorlevel%

@echo off
setlocal
set "PY=%~dp0.runtime\venv\Scripts\python.exe"
if not exist "%PY%" (
 echo Copy both files into the existing ATCO_Standalone folder. Existing runtime not found.
 exit /b 1
)
"%PY%" "%~dp0PREPARE_V17_RECOVERY.py" %*
exit /b %errorlevel%

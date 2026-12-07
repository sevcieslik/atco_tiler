@echo off
setlocal
set "PY=%~dp0.runtime\venv\Scripts\python.exe"
if not exist "%PY%" (
 echo Existing runtime not found: %PY%
 exit /b 1
)
if "%~1"=="" (
 echo Usage: RESUME_STAGE04.bat "failed run folder" ["another failed run folder"]
 exit /b 1
)
"%PY%" "%~dp0RESUME_STAGE04.py" %*
exit /b %errorlevel%

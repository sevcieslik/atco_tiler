@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if "%~1"=="" exit /b 2
if "%~2"=="" exit /b 2
call "%~dp0ENV.bat"
if not exist "%ATCO_PY%" (echo Existing runtime not found. Run SETUP.bat first. & exit /b 1)
"%ATCO_PY%" batch.py "%~1" --out "%~2" --preflight-only
exit /b %errorlevel%

@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if "%~1"=="" goto usage
if "%~2"=="" goto usage
call "%~dp0ENV.bat"
call "%~dp0SETUP.bat" /quiet
if errorlevel 1 goto fail
"%ATCO_PY%" batch.py "%~1" --out "%~2"
if errorlevel 1 goto fail
pause
exit /b 0
:usage
echo Usage: RUN_BATCH.bat manifest.csv local_output_folder
pause
exit /b 2
:fail
echo Failed. Review output.
pause
exit /b 1

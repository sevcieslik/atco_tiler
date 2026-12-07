@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if "%~1"=="" goto usage
call "%~dp0ENV.bat"
call "%~dp0SETUP.bat" /quiet
if errorlevel 1 goto fail
"%ATCO_PY%" reexport.py "%~1"
if errorlevel 1 goto fail
pause
exit /b 0
:usage
echo Drag completed run folder onto REEXPORT.bat
pause
exit /b 2
:fail
echo Failed. Review output.
pause
exit /b 1

@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0.runtime\venv\Scripts\python.exe" (
 echo Existing private Python not found. Use the working ATCO installation.
 exit /b 1
)
"%~dp0.runtime\venv\Scripts\python.exe" "%~dp0build_circuit_map.py" %*
exit /b %errorlevel%

@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if "%~1"=="" goto usage
if "%~2"=="" goto usage
set "RUNTIME=%~3"
if defined RUNTIME goto selected
for %%R in ("%~dp0.runtime" "%~dp0_runtime" "%~dp0w_runtime" "%~dp0..\ATCO_Standalone_Network_Rebuilder_v1.0\ATCO_Standalone\.runtime") do if not defined RUNTIME if exist "%%~fR\venv\Scripts\python.exe" set "RUNTIME=%%~fR"
:selected
if not defined RUNTIME goto missing
for %%R in ("%RUNTIME%") do set "RUNTIME=%%~fR"
set "ATCO_PY=%RUNTIME%\venv\Scripts\python.exe"
if not exist "%ATCO_PY%" goto missing
call "%~dp0ENV.bat"
set "ATCO_PY=%RUNTIME%\venv\Scripts\python.exe"
set "PATH=%RUNTIME%\venv\Scripts;%RUNTIME%\python\tools;%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem;%SystemRoot%\System32\WindowsPowerShell\v1.0"
echo Using existing runtime: "%RUNTIME%"
"%ATCO_PY%" -I "%~dp0check_existing_runtime.py" --runtime "%RUNTIME%"
if errorlevel 1 goto fail
"%ATCO_PY%" -u "%~dp0batch.py" "%~1" --out "%~2"
exit /b %errorlevel%
:missing
echo Existing runtime not found. Pass its folder as the third argument.
exit /b 2
:usage
echo Usage: RUN_BATCH_EXISTING.bat manifest.csv output_folder [runtime_folder]
exit /b 2
:fail
echo Existing runtime failed validation. No installation or modifications attempted.
exit /b 1

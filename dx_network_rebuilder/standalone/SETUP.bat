@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
call "%~dp0ENV.bat"
set "SETUP_LOG=%~dp0setup.log"
if exist "%ATCO_PY%" (
  "%ATCO_PY%" -I "%~dp0check_environment.py" --quick >nul 2>&1
  if not errorlevel 1 goto ready
)
echo ATCO Network Rebuilder v1.1 - preparing private Python environment
>"%SETUP_LOG%" echo ATCO setup %DATE% %TIME%
if errorlevel 1 goto fail
if not exist "%ATCO_CACHE%" mkdir "%ATCO_CACHE%"
if errorlevel 1 goto fail
if not exist "%ATCO_BASEPY%" goto download
"%ATCO_BASEPY%" -I -c "import sys,struct; assert sys.version_info[:3]==(3,12,10) and struct.calcsize('P')==8" >>"%SETUP_LOG%" 2>&1
if not errorlevel 1 goto create_env
echo Private Python is incomplete or invalid; restoring it.
:download
if not exist "%ATCO_RUNTIME_ZIP%" (
  echo Downloading official Python 3.12.10 x64 from NuGet...
  "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $ProgressPreference='SilentlyContinue'; $dst=$env:ATCO_RUNTIME_ZIP; Invoke-WebRequest -UseBasicParsing -Uri 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg' -OutFile ($dst+'.partial'); Move-Item -LiteralPath ($dst+'.partial') -Destination $dst -Force" >>"%SETUP_LOG%" 2>&1
  if errorlevel 1 goto fail
)
echo Extracting private Python...
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $dir=Join-Path $env:ATCO_ROOT '.runtime'; $stage=Join-Path $dir 'python-staging'; $dest=Join-Path $dir 'python'; if(Test-Path -LiteralPath $stage){Remove-Item -LiteralPath $stage -Recurse -Force}; Expand-Archive -LiteralPath $env:ATCO_RUNTIME_ZIP -DestinationPath $stage -Force; if(-not (Test-Path -LiteralPath (Join-Path $stage 'tools\python.exe'))){throw 'Invalid Python package'}; if(Test-Path -LiteralPath $dest){Remove-Item -LiteralPath $dest -Recurse -Force}; Move-Item -LiteralPath $stage -Destination $dest" >>"%SETUP_LOG%" 2>&1
if errorlevel 1 goto fail
"%ATCO_BASEPY%" -I -c "import sys,struct; assert sys.version_info[:3]==(3,12,10) and struct.calcsize('P')==8" >>"%SETUP_LOG%" 2>&1
if errorlevel 1 goto fail
:create_env
echo Preparing local virtual environment...
"%ATCO_BASEPY%" -I -m venv --clear "%~dp0.runtime\venv" >>"%SETUP_LOG%" 2>&1
if errorlevel 1 goto fail
echo Installing required libraries. Progress is recorded in setup.log.
if exist "%~dp0wheelhouse\OFFLINE.txt" goto offline
"%ATCO_PY%" -I -m pip --disable-pip-version-check install --no-input --only-binary=:all: -r "%~dp0requirements.txt" >>"%SETUP_LOG%" 2>&1
if errorlevel 1 goto fail
goto check
:offline
"%ATCO_PY%" -I -m pip --disable-pip-version-check install --no-input --only-binary=:all: --no-index --find-links "%~dp0wheelhouse" -r "%~dp0requirements.txt" >>"%SETUP_LOG%" 2>&1
if errorlevel 1 goto fail
:check
"%ATCO_PY%" -I -m pip check >>"%SETUP_LOG%" 2>&1
if errorlevel 1 goto fail
"%ATCO_PY%" -I "%~dp0check_environment.py" >>"%SETUP_LOG%" 2>&1
if errorlevel 1 goto fail
:ready
echo Private Python and dependencies ready.
if /i not "%~1"=="/quiet" pause
exit /b 0
:fail
echo Setup failed. See "%SETUP_LOG%".
if exist "%SETUP_LOG%" type "%SETUP_LOG%"
echo First setup requires access to NuGet and the Python package index or an IT-provided offline cache.
echo No system Python installation or administrator privileges are requested.
if /i not "%~1"=="/quiet" pause
exit /b 1

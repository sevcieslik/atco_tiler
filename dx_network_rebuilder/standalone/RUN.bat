@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
call "%~dp0ENV.bat"
call "%~dp0SETUP.bat" /quiet
if errorlevel 1 goto setup_fail
if not "%~1"=="" (
  "%ATCO_PY%" run.py %*
  if errorlevel 1 goto fail
  pause
  exit /b 0
)
set "CLUSTER=7"
set /p "CLUSTER=Cluster number [7]: "
set "DXF="
set /p "DXF=Path to 3D Wires and 2D Buildings DXF: "
set "COVERAGE="
set /p "COVERAGE=Path to Product 05 v1 folder or ZIP: "
set "SAMPLE="
set /p "SAMPLE=Existing sampler ZIP (Enter to sample from W:): "
set "LIDAR="
if not defined SAMPLE set /p "LIDAR=LiDAR folder: "
set "OUT=%~dp0results"
set /p "OUT=Local output folder [%OUT%]: "
set "DXF=%DXF:"=%"
set "COVERAGE=%COVERAGE:"=%"
set "LIDAR=%LIDAR:"=%"
set "OUT=%OUT:"=%"
set "SAMPLE=%SAMPLE:"=%"
if defined SAMPLE (
  "%ATCO_PY%" run.py --cluster "%CLUSTER%" --dxf "%DXF%" --coverage "%COVERAGE%" --sample-zip "%SAMPLE%" --out "%OUT%"
) else (
  "%ATCO_PY%" run.py --cluster "%CLUSTER%" --dxf "%DXF%" --coverage "%COVERAGE%" --lidar "%LIDAR%" --out "%OUT%"
)
if errorlevel 1 goto fail
echo Complete. Find Operator_QA.zip in the new run folder.
pause
exit /b 0
:fail
echo Run failed. Review console output and FAILED.txt in the run folder.
pause
exit /b 1

:setup_fail
echo Cannot start processing. Send setup.log to support.
pause
exit /b 1

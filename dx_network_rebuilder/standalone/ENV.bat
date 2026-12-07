@echo off
rem Called inside the parent SETLOCAL: no permanent environment changes.
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUSERBASE="
set "PYTHONNOUSERSITE=1"
set "VIRTUAL_ENV="
set "PROJ_LIB="
set "PROJ_DATA="
set "GDAL_DATA="
set "GDAL_DRIVER_PATH="
set "ATCO_ROOT=%~dp0"
set "ATCO_PY=%~dp0.runtime\venv\Scripts\python.exe"
set "ATCO_BASEPY=%~dp0.runtime\python\tools\python.exe"
set "ATCO_CACHE=%~dp0.runtime\cache"
set "ATCO_RUNTIME_ZIP=%~dp0.runtime\cache\python-3.12.10-win64.zip"
set "PATH=%~dp0.runtime\venv\Scripts;%~dp0.runtime\python\tools;%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem;%SystemRoot%\System32\WindowsPowerShell\v1.0"
exit /b 0

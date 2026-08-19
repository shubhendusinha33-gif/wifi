@echo off
setlocal
cd /d "%~dp0"

rem Portable / no-admin sample run. Writes packages into .venv only.

set "PY="
if exist "%~dp0portable-python\python.exe" set "PY=%~dp0portable-python\python.exe"
if not defined PY (
  where py >nul 2>&1 && set "PY=py -3"
)
if not defined PY (
  where python >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python was not found. Open NO-ADMIN-SETUP.txt  STEP 2.
  pause
  exit /b 1
)

if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Creating local .venv in this folder (not a system install)...
  %PY% -m venv "%~dp0.venv" 2>nul
  if not exist "%~dp0.venv\Scripts\python.exe" (
    %PY% -m virtualenv "%~dp0.venv"
  )
  if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Could not create .venv. If you used the ZIP Python, run enable-portable-python.bat first.
    echo See NO-ADMIN-SETUP.txt
    pause
    exit /b 1
  )
)

"%~dp0.venv\Scripts\python.exe" -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 (
  echo Package download failed. Need internet once. No admin required.
  pause
  exit /b 1
)

"%~dp0.venv\Scripts\python.exe" -m rvi.cli sample --config "%~dp0configs\sample_store.json" --out "%~dp0outputs\sample"
if errorlevel 1 (
  echo SAMPLE FAILED CERTIFICATION. Do not send to management.
  pause
  exit /b 1
)

set "REPORT=%~dp0outputs\sample\report\executive_report.html"
if exist "%REPORT%" start "" "%REPORT%"
echo.
echo Certified report: %REPORT%
pause

@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run run-sample.bat once first (creates local .venv).
  pause
  exit /b 1
)

dir /b "%~dp0footage\*.mp4" >nul 2>&1
if errorlevel 1 (
  echo No MP4 files in footage\
  echo Export a clip from gCMOB / NVR, copy it into footage\, then click this again.
  pause
  exit /b 1
)

set "CFG=%~dp0configs\live_store.example.json"
if exist "%~dp0configs\my_store.json" set "CFG=%~dp0configs\my_store.json"

for %%F in ("%~dp0footage\*.mp4") do (
  echo Analyzing %%~nxF
  set "STEM=%%~nF"
  "%~dp0.venv\Scripts\python.exe" -m rvi.cli analyze --config "%CFG%" --video "%%~fF" --out "%~dp0outputs\!STEM!"
  if exist "%~dp0outputs\!STEM!\executive_report.html" start "" "%~dp0outputs\!STEM!\executive_report.html"
)

echo Done. Reports are in outputs\
pause

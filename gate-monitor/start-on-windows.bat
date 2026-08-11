@echo off
REM Gate Watch starter — does NOT install anything.
REM Uses tools already on many PCs (Python or PowerShell) to open a local page.
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
  start "" http://127.0.0.1:8765/
  py -3 -m http.server 8765
  goto :eof
)

where python >nul 2>nul
if %errorlevel%==0 (
  start "" http://127.0.0.1:8765/
  python -m http.server 8765
  goto :eof
)

echo.
echo Python was not found on this PC.
echo.
echo Easy option: open Chrome and go to the hosted link from your developer,
echo or ask IT to allow Python (no admin needed for portable Python later).
echo.
pause

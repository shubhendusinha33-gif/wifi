@echo off
cd /d "%~dp0"
if not exist config.json copy config.example.json config.json
where py >nul 2>nul && py -3 brain.py && goto :eof
where python >nul 2>nul && python brain.py && goto :eof
echo Python not found on this PC.
pause

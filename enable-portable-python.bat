@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0portable-python\python.exe" (
  echo Unzip python-3.12.x-embed-amd64.zip into portable-python\ first.
  echo See NO-ADMIN-SETUP.txt STEP 2 B.
  pause
  exit /b 1
)
if not exist "%~dp0portable-python\get-pip.py" (
  echo Save get-pip.py into portable-python\ then run this again.
  echo https://bootstrap.pypa.io/get-pip.py
  pause
  exit /b 1
)
"%~dp0portable-python\python.exe" "%~dp0portable-python\get-pip.py"
"%~dp0portable-python\python.exe" -m pip install virtualenv
echo Portable Python is ready. Now double-click run-sample.bat
pause

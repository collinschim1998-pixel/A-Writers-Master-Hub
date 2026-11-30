@echo off
cd /d "%~dp0"
echo.
echo ===========================================
echo     A WRITERS MASTER HUB - START WEBSITE
echo ===========================================
echo.
where py >nul 2>&1
if %errorlevel% equ 0 (
  set "PYCMD=py"
) else (
  set "PYCMD=python"
)
%PYCMD% --version
if errorlevel 1 (
  echo Python is required. Install Python 3.10+ and try again.
  pause
  exit /b 1
)
%PYCMD% -m pip install -r requirements.txt
if errorlevel 1 (
  echo Could not install dependencies. Check your internet connection.
  pause
  exit /b 1
)
%PYCMD% setup_admin.py
echo.
echo Website address: http://127.0.0.1:8000
echo Leave this window open while working.
echo Press CTRL+C to stop.
echo.
%PYCMD% -m uvicorn server:app --host 127.0.0.1 --port 8000
pause

@echo off
setlocal
cd /d "%~dp0"
echo.
py -3 "%~dp0APPLY_UPDATE_WINDOWS.py"
if errorlevel 9009 python "%~dp0APPLY_UPDATE_WINDOWS.py"
echo.
echo Press any key to close this window.
pause >nul

@echo off
rem Double-click this file to open the Failure Logger window.
cd /d "%~dp0"

rem pythonw / pyw start the window without leaving a console open.
where pythonw >nul 2>nul && (
    start "" pythonw failure_logger.py
    exit /b 0
)
where pyw >nul 2>nul && (
    start "" pyw failure_logger.py
    exit /b 0
)

echo Python was not found.
echo Install it from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH" during setup, then try again.
pause
exit /b 1

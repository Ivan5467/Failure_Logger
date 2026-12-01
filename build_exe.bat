@echo off
rem Builds "dist\Failure Logger.exe" - a single file that opens the window
rem without a console. Needs Python installed (python.org, tick "Add to PATH").
cd /d "%~dp0"
echo Installing build tools...
python -m pip install --upgrade pyinstaller openpyxl || goto :error
echo Building...
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name "Failure Logger" --hidden-import openpyxl "Failure Logger.pyw" || goto :error
echo.
echo Done: "%~dp0dist\Failure Logger.exe"
echo Copy it anywhere you like. Its data folder and settings are created next to it.
pause
exit /b 0
:error
echo.
echo Build failed - see the messages above.
pause
exit /b 1

@echo off
setlocal
set "GUANDAN_PYTHONW=%~dp0..\game-server\.venv\Scripts\pythonw.exe"
if exist "%GUANDAN_PYTHONW%" (
    start "" "%GUANDAN_PYTHONW%" "%~dp0manual_capture_ui.py"
    exit /b 0
)
where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3 "%~dp0manual_capture_ui.py"
    exit /b 0
)
echo Could not find pythonw. Install Python with Tk support or create the project virtual environment.
pause

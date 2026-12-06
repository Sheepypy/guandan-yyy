@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if exist "%LOCALAPPDATA%\guandan-tools\node-v22.15.0-win-x64\npm.cmd" set "PATH=%LOCALAPPDATA%\guandan-tools\node-v22.15.0-win-x64;%PATH%"
if not exist "%PYTHON%" (
    echo Python environment not found: %PYTHON%
    pause
    exit /b 1
)
if not exist "%~dp0front\node_modules\vite\bin\vite.js" (
    echo Frontend dependencies are missing. Run npm ci in the front directory.
    pause
    exit /b 1
)
where npm >nul 2>&1
if errorlevel 1 (
    echo npm was not found. Install Node.js or add it to PATH.
    pause
    exit /b 1
)
netstat -ano -p tcp | findstr /r /c:"127\.0\.0\.1:8011 .*LISTENING" >nul
if errorlevel 1 (
    start "Guandan NN backend" /D "%~dp0" "%PYTHON%" run_server.py
) else (
    echo Port 8011 is already in use; skipping backend startup.
)
netstat -ano -p tcp | findstr /r /c:"127\.0\.0\.1:5173 .*LISTENING" >nul
if errorlevel 1 (
    start "Guandan NN frontend" /D "%~dp0front" cmd /k "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort"
) else (
    echo Port 5173 is already in use; skipping frontend startup.
)
echo Opening http://127.0.0.1:5173/ ...
ping 127.0.0.1 -n 6 >nul
start "" "http://127.0.0.1:5173/"
echo If the page does not load, check the backend and frontend windows.
echo If a port is in use by another application, stop that application and retry.
pause


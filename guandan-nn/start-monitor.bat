@echo off
setlocal
cd /d "%~dp0"

if not "%~1"=="" set "PORT=%~1"
if not defined PORT set "PORT=8012"
powershell.exe -NoProfile -Command "if ($env:PORT -match '^[1-9][0-9]{0,4}$' -and [int]$env:PORT -le 65535) { exit 0 }; exit 1"
if errorlevel 1 (
    echo Usage: start-monitor.bat [port from 1 to 65535]
    exit /b 1
)
set "CAPTURE_MONITOR_URL=http://127.0.0.1:%PORT%/capture-monitor"

set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    where python >nul 2>&1
    if errorlevel 1 (
        echo Python was not found. See README-mobile.md for setup.
        pause
        exit /b 1
    )
    set "PYTHON=python"
)

powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0stop-monitor.ps1" -Port %PORT%
if errorlevel 1 (
    pause
    exit /b 1
)

set "HOST=127.0.0.1"
start "Guandan capture service" /D "%~dp0" "%PYTHON%" "%~dp0run_server.py"
echo Starting capture service on port %PORT%...
powershell.exe -NoProfile -Command "$deadline = [DateTime]::UtcNow.AddSeconds(45); do { try { $page = Invoke-WebRequest -UseBasicParsing -Uri $env:CAPTURE_MONITOR_URL -TimeoutSec 2; if ($page.Content.Contains('/api/mobile/captures')) { exit 0 } } catch {} ; Start-Sleep -Seconds 1 } while ([DateTime]::UtcNow -lt $deadline); exit 1"
if errorlevel 1 (
    echo Capture monitor did not start. Check the service window for errors.
    echo Try another port with start-monitor.bat PORT.
    pause
    exit /b 1
)

echo Opening %CAPTURE_MONITOR_URL%
echo USB forwarding: adb reverse tcp:8013 tcp:%PORT%
start "" "%CAPTURE_MONITOR_URL%"

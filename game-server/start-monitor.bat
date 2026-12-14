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
        echo Python was not found. See README.md for setup.
        pause
        exit /b 1
    )
    set "PYTHON=python"
)


"%PYTHON%" -c "import fastapi, uvicorn, pydantic, numpy, cv2, onnxruntime, rapidocr_onnxruntime" >nul 2>&1
if errorlevel 1 (
    echo Python dependencies are missing for: %PYTHON%
    echo Create the project environment and install dependencies:
    echo   python -m venv "%~dp0.venv"
    echo   "%~dp0.venv\Scripts\python.exe" -m pip install -r "%~dp0requirements-mobile.txt"
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0stop-monitor.ps1" -Port %PORT%
if errorlevel 1 (
    pause
    exit /b 1
)

if not defined HOST set "HOST=0.0.0.0"
start "Guandan capture service" /D "%~dp0" "%PYTHON%" "%~dp0run_server.py"
echo Starting capture service on port %PORT%...
powershell.exe -NoProfile -Command "$deadline = [DateTime]::UtcNow.AddSeconds(45); do { try { $request = [Net.WebRequest]::Create($env:CAPTURE_MONITOR_URL); $request.Proxy = $null; $request.Timeout = 2000; $response = $request.GetResponse(); try { $reader = New-Object IO.StreamReader($response.GetResponseStream()); $content = $reader.ReadToEnd() } finally { $response.Close() }; if ($content.Contains('/api/mobile/captures')) { exit 0 } } catch {} ; Start-Sleep -Seconds 1 } while ([DateTime]::UtcNow -lt $deadline); exit 1"
if errorlevel 1 (
    echo Capture monitor did not start. Check the service window for errors.
    echo Check the service window for the actual error before changing the port.
    pause
    exit /b 1
)

if "%HOST%"=="127.0.0.1" goto usb_setup
if /I "%HOST%"=="localhost" goto usb_setup
netsh advfirewall firewall show rule name="Guandan capture service %PORT%" >nul 2>&1
if errorlevel 1 netsh advfirewall firewall add rule name="Guandan capture service %PORT%" dir=in action=allow protocol=TCP localport=%PORT% >nul 2>&1
if errorlevel 1 (
    echo Firewall: could not open inbound TCP %PORT% / UDP 8014 automatically.
    echo Run once as Administrator to allow Wi-Fi phones:
    echo  netsh advfirewall firewall add rule name="Guandan capture service %PORT%" dir=in action=allow protocol=TCP localport=%PORT%
    echo  netsh advfirewall firewall add rule name="Guandan capture discovery" dir=in action=allow protocol=UDP localport=8014
) else (
    netsh advfirewall firewall add rule name="Guandan capture discovery" dir=in action=allow protocol=UDP localport=8014 >nul 2>&1
    echo Firewall: inbound TCP %PORT% and UDP 8014 are allowed.
)
:usb_setup
powershell.exe -NoProfile -Command "$adb=(Get-Command adb -ErrorAction SilentlyContinue).Source; if(-not $adb){ $d=Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages') -Directory -Filter 'Google.PlatformTools_*' -ErrorAction SilentlyContinue | Select-Object -First 1; if($d){ $adb=Join-Path $d.FullName 'platform-tools\adb.exe' } }; if(-not $adb){ $adb='E:\work\codex\android-tools\sdk\platform-tools\adb.exe' }; if(Test-Path $adb){ & $adb reverse tcp:8013 tcp:$env:PORT; if($LASTEXITCODE -eq 0){ Write-Host ('USB forwarding OK: phone http://127.0.0.1:8013 -> PC port ' + $env:PORT) } else { Write-Host 'USB forwarding failed: no phone attached - use the Wi-Fi address below' } } else { Write-Host 'adb not found: for USB run adb reverse tcp:8013 tcp:%PORT% on this PC' }"
if "%HOST%"=="127.0.0.1" goto discovery_status
if /I "%HOST%"=="localhost" goto discovery_status
powershell.exe -NoProfile -Command "$ip=(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | Sort-Object InterfaceMetric | Select-Object -First 1).IPAddress; if($ip){ Write-Host ('Wi-Fi: enter http://' + $ip + ':' + $env:PORT + ' as the phone address') } else { Write-Host 'Wi-Fi: no LAN address found on this PC' }"
:discovery_status
powershell.exe -NoProfile -Command "try { $request=[Net.WebRequest]::Create('http://127.0.0.1:'+$env:PORT+'/api/mobile/discovery-status'); $request.Proxy=$null; $request.Timeout=2000; $response=$request.GetResponse(); try { $reader=New-Object IO.StreamReader($response.GetResponseStream()); $s=$reader.ReadToEnd() | ConvertFrom-Json } finally { $response.Close() }; if ($s.available) { Write-Host 'LAN discovery ready on UDP 8014' } else { Write-Host ('LAN discovery unavailable: ' + $s.reason) } } catch { Write-Host 'Unable to check LAN discovery status' }"
echo Opening %CAPTURE_MONITOR_URL%
start "" "%CAPTURE_MONITOR_URL%"

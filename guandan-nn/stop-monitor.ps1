param(
    [Parameter(Mandatory)]
    [ValidateRange(1, 65535)]
    [int]$Port
)

$ErrorActionPreference = 'Stop'
try {
    $listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -eq 0) { exit 0 }

    $owners = @($listeners.OwningProcess | Sort-Object -Unique)
    if ($owners.Count -ne 1) { throw "Port $Port has multiple listeners." }

    $owner = $owners[0]
    $server = Get-CimInstance Win32_Process -Filter "ProcessId=$owner"
    if ($server.Name -ne 'python.exe') { throw "Port $Port is used by an unrecognized process (PID $owner)." }
    $script = Join-Path $PSScriptRoot 'run_server.py'
    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $projectScript = '"' + [regex]::Escape($script) + '"'
    $owned = $server.CommandLine -match ("(?:^|\s)" + $projectScript + "(?:\s|$)")

    # Older launchers passed a relative path. Check both the venv and its monitor endpoint.
    if (-not $owned -and $server.CommandLine -match '(?:^|\s)"?run_server\.py"?(?:\s|$)') {
        $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($server.ParentProcessId)"
        if ($server.ExecutablePath -eq $venvPython -or $parent.ExecutablePath -eq $venvPython) {
            $page = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/capture-monitor" -TimeoutSec 3
            $owned = $page.Content.Contains('/api/mobile/captures')
        }
    }
    if (-not $owned) { throw "Port $Port is used by an unrecognized process (PID $owner)." }

    $process = Get-Process -Id $owner
    Write-Host "Restarting capture service on port $Port (PID $owner)..."
    $process | Stop-Process
    if (-not $process.WaitForExit(8000)) { throw "Process $owner did not exit." }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}

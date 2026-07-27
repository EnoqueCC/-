param(
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$env:PYTHONDONTWRITEBYTECODE = '1'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectDir = Split-Path -Parent $scriptDir
$appUrl = 'http://127.0.0.1:8765'
$healthUrl = "$appUrl/api/health"

function Test-SimulatorRunning {
    try {
        $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2
        return $health.status -eq 'ok'
    } catch {
        return $false
    }
}

function Open-SimulatorPage {
    if (-not $NoBrowser) {
        $browserInfo = New-Object System.Diagnostics.ProcessStartInfo
        $browserInfo.FileName = $appUrl
        $browserInfo.UseShellExecute = $true
        [System.Diagnostics.Process]::Start($browserInfo) | Out-Null
    }
}

function Start-SimulatorServer([string]$pythonPath) {
    # ProcessStartInfo avoids a Windows PowerShell Start-Process failure when
    # the parent environment contains both Path and PATH entries.
    $processInfo = New-Object System.Diagnostics.ProcessStartInfo
    $processInfo.FileName = $pythonPath
    $processInfo.Arguments = '-B -m backend.app'
    $processInfo.WorkingDirectory = $projectDir
    $processInfo.UseShellExecute = $false
    $processInfo.CreateNoWindow = $true
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $processInfo
    if (-not $process.Start()) {
        throw 'Python process could not be started.'
    }
    return $process
}

try {
    Set-Location -LiteralPath $projectDir

    if (Test-SimulatorRunning) {
        Write-Host "OCPP Simulator is already running: $appUrl" -ForegroundColor Green
        Open-SimulatorPage
        exit 0
    }

    # Prefer the Windows Python Launcher, then fall back to python on PATH.
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $python = (& py -3 -c 'import sys; print(sys.executable)').Trim()
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $python = (& python -c 'import sys; print(sys.executable)').Trim()
    } else {
        throw 'Python 3 was not found. Install Python and enable Add Python to PATH.'
    }

    & $python -c 'import fastapi, uvicorn, websockets' 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Installing project dependencies...'
        & $python -m pip install --user --disable-pip-version-check -r (Join-Path $projectDir 'requirements.txt')
        if ($LASTEXITCODE -ne 0) {
            throw 'Dependency installation failed. Check the network connection and pip configuration.'
        }
    }

    Write-Host 'Starting OCPP Simulator...'
    $server = Start-SimulatorServer $python

    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        Start-Sleep -Milliseconds 200
        if ($server.HasExited) {
            throw "The server exited during startup (exit code $($server.ExitCode))."
        }
        if (Test-SimulatorRunning) {
            $ready = $true
            break
        }
    }
    if (-not $ready) {
        Stop-Process -Id $server.Id -ErrorAction SilentlyContinue
        throw 'The server did not become ready within 6 seconds.'
    }

    Write-Host "OCPP Simulator is ready: $appUrl" -ForegroundColor Green
    Write-Host 'Keep this window open. Press Ctrl+C to stop the server.'
    Open-SimulatorPage
    Wait-Process -Id $server.Id
    exit $server.ExitCode
} catch {
    Write-Host ''
    Write-Host ('Startup failed: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}

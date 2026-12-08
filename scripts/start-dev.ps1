<#
.SYNOPSIS
    Start NeuroRoute AI backend and frontend when their ports are available.
#>

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$Python = Join-Path $BackendDir ".venv\Scripts\python.exe"
$ViteCli = Join-Path $FrontendDir "node_modules\vite\bin\vite.js"
$NodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
$StateDir = Join-Path $RepoRoot ".neuroroute-dev"
$StatePath = Join-Path $StateDir "launcher.json"
$BackendUrl = "http://127.0.0.1:8000"
$PrimaryFrontendPort = 5173
$FallbackFrontendPort = 5240
$FrontendPort = $PrimaryFrontendPort
$FrontendUrl = "http://127.0.0.1:$FrontendPort"
$PowerShellExe = Join-Path $PSHOME "powershell.exe"

if (-not (Test-Path $Python -PathType Leaf)) {
    throw "Backend environment is missing: $Python. Create it using the project setup instructions; this script does not install dependencies."
}
if (-not (Test-Path $ViteCli -PathType Leaf)) {
    throw "Frontend dependencies are missing: $ViteCli. Install dependencies manually with 'npm --prefix frontend ci'; this script does not install dependencies."
}
if (-not $NodeCommand) {
    throw "node.exe was not found on PATH. Install/use the project's existing Node.js environment and retry."
}

function Get-PortListener([int]$Port) {
    return Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue |
        Select-Object -First 1
}

function Test-PortBindable([int]$Port) {
    $listener = $null
    try {
        $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
        $listener.Start()
        return $true
    } catch {
        return $false
    } finally {
        if ($listener) {
            try { $listener.Stop() } catch {}
        }
    }
}

function Test-BackendService {
    try {
        $root = Invoke-RestMethod -Uri "$BackendUrl/" -TimeoutSec 2
        $health = Invoke-RestMethod -Uri "$BackendUrl/api/v1/health" -TimeoutSec 2
        return $root.service -eq "NeuroRoute AI" -and
            $health.service -eq "NeuroRoute AI" -and
            $health.status -eq "ok"
    } catch {
        return $false
    }
}

function Test-FrontendService {
    try {
        $response = Invoke-WebRequest -Uri "$FrontendUrl/" -UseBasicParsing -TimeoutSec 2
        return $response.StatusCode -eq 200 -and
            $response.Content.Contains('id="root"') -and
            $response.Content.Contains("NeuroRoute AI")
    } catch {
        return $false
    }
}

function Wait-ForService([string]$Name, [scriptblock]$Probe, [int]$TimeoutSeconds = 30) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
        if (& $Probe) {
            Write-Host "$Name is ready."
            return
        }
        Start-Sleep -Milliseconds 500
    }
    throw "$Name did not become ready within $TimeoutSeconds seconds. Check its launcher window for startup errors; run scripts\stop-dev.ps1 after inspecting owned processes."
}

function Start-ManagedWindow([string]$Role, [string]$Command, [string]$RunId) {
    $markerCommand = "`$env:NEUROROUTE_DEV_OWNER='$RunId'; $Command"
    $process = Start-Process -FilePath $PowerShellExe `
        -ArgumentList @("-NoProfile", "-NoExit", "-Command", $markerCommand) `
        -PassThru
    return [pscustomobject]@{
        role = $Role
        pid = $process.Id
        started_utc = $process.StartTime.ToUniversalTime().ToString("o")
        owner_marker = $RunId
    }
}

try {
    New-Item -ItemType Directory -Path $StateDir -Force | Out-Null

    $backendListener = Get-PortListener 8000
    $frontendListener = Get-PortListener $PrimaryFrontendPort
    if (-not $frontendListener) {
        $fallbackListener = Get-PortListener $FallbackFrontendPort
        if ($fallbackListener) {
            $FrontendPort = $FallbackFrontendPort
            $FrontendUrl = "http://127.0.0.1:$FrontendPort"
            $frontendListener = $fallbackListener
        }
    }
    $backendReady = $false
    $frontendReady = $false
    if ($backendListener) {
        $backendReady = Test-BackendService
        if (-not $backendReady) {
            throw "Port 8000 is occupied by a service that did not identify itself as NeuroRoute AI (PID $($backendListener.OwningProcess)). Stop or reconfigure that service manually; no process was terminated."
        }
        Write-Host "NeuroRoute backend is already responding at $BackendUrl; not starting a duplicate."
    }
    if ($frontendListener) {
        $frontendReady = Test-FrontendService
        if (-not $frontendReady) {
            throw "Port $FrontendPort is occupied by a service that did not identify itself as the NeuroRoute frontend (PID $($frontendListener.OwningProcess)). Stop or reconfigure that service manually; no process was terminated."
        }
        Write-Host "NeuroRoute frontend is already responding at $FrontendUrl; not starting a duplicate."
    } elseif (-not (Test-PortBindable $PrimaryFrontendPort)) {
        Write-Warning "Port $PrimaryFrontendPort cannot be bound on 127.0.0.1 (likely Windows WinNAT TCP exclusion range); falling back to port $FallbackFrontendPort."
        $FrontendPort = $FallbackFrontendPort
        $FrontendUrl = "http://127.0.0.1:$FrontendPort"
    }

    $existingOwned = @()
    if (Test-Path $StatePath -PathType Leaf) {
        try {
            $previousState = Get-Content -Path $StatePath -Raw | ConvertFrom-Json
            if ($previousState -and [IO.Path]::GetFullPath($previousState.repo_root) -eq $RepoRoot) {
                foreach ($entry in @($previousState.services)) {
                    $proc = Get-Process -Id $entry.pid -ErrorAction SilentlyContinue
                    if ($proc -and $proc.StartTime.ToUniversalTime().ToString("o") -eq $entry.started_utc) {
                        if (($entry.role -eq "backend" -and $backendReady) -or ($entry.role -eq "frontend" -and $frontendReady)) {
                            $existingOwned += $entry
                        }
                    }
                }
            }
        } catch {
            $existingOwned = @()
        }
    }

    $runId = [Guid]::NewGuid().ToString("N")
    $owned = @($existingOwned)
    if ($FrontendPort -ne $PrimaryFrontendPort) {
        $env:NEUROROUTE_CORS_ORIGINS = '["http://localhost:5173","http://127.0.0.1:5173","http://localhost:' + $FrontendPort + '","http://127.0.0.1:' + $FrontendPort + '"]'
    }
    if (-not $backendReady) {
        $backendCommand = "Set-Location -LiteralPath '$RepoRoot'; & '$Python' -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000"
        $owned += Start-ManagedWindow "backend" $backendCommand $runId
    }
    if (-not $frontendReady) {
        $frontendCommand = "Set-Location -LiteralPath '$FrontendDir'; & '$($NodeCommand.Source)' '$ViteCli' --host 127.0.0.1 --port $FrontendPort"
        $owned += Start-ManagedWindow "frontend" $frontendCommand $runId
    }

    if ($owned.Count -gt 0) {
        $state = [pscustomobject]@{
            repo_root = $RepoRoot
            run_id = $runId
            services = @($owned)
        }
        $state | ConvertTo-Json -Depth 4 | Set-Content -Path $StatePath -Encoding UTF8
    } elseif (Test-Path $StatePath -PathType Leaf) {
        Remove-Item -LiteralPath $StatePath -Force
    }

    if (-not $backendReady) {
        Wait-ForService "Backend ($BackendUrl)" { Test-BackendService }
    }
    if (-not $frontendReady) {
        Wait-ForService "Frontend ($FrontendUrl)" { Test-FrontendService }
    }

    Write-Host ""
    Write-Host "NeuroRoute development services:"
    Write-Host "  Frontend:     $FrontendUrl/"
    Write-Host "  Backend root: $BackendUrl/"
    Write-Host "  Health:       $BackendUrl/api/v1/health"
    Write-Host "  API docs:     $BackendUrl/docs"
    if ($owned.Count -gt 0) {
        Write-Host "Stop only services started by this launcher with: .\scripts\stop-dev.ps1"
    }
} catch {
    Write-Error $_
    exit 1
}

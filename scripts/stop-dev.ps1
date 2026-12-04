<#
.SYNOPSIS
    Gracefully close only NeuroRoute service windows started by start-dev.ps1.
#>

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$StatePath = Join-Path $RepoRoot ".neuroroute-dev\launcher.json"

if (-not (Test-Path $StatePath -PathType Leaf)) {
    Write-Host "No launcher ownership record exists. No processes were stopped."
    exit 0
}

$state = Get-Content -Path $StatePath -Raw | ConvertFrom-Json
if ([IO.Path]::GetFullPath($state.repo_root) -ne $RepoRoot) {
    throw "Launcher ownership record belongs to a different repository path; no processes were stopped."
}

$remaining = @()
foreach ($service in @($state.services)) {
    $process = Get-Process -Id $service.pid -ErrorAction SilentlyContinue
    if (-not $process) {
        Write-Host "$($service.role): launcher window already exited."
        continue
    }

    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId=$($service.pid)" -ErrorAction SilentlyContinue
    if (-not $processInfo) {
        Write-Host "$($service.role): launcher window already exited."
        continue
    }

    $expectedCommand = $processInfo.CommandLine -and
        $processInfo.Name -match '^powershell(_ise)?\.exe$' -and
        $processInfo.CommandLine.Contains($service.owner_marker) -and
        $processInfo.CommandLine.Contains($RepoRoot)
    if (-not $expectedCommand) {
        Write-Warning "$($service.role): PID $($service.pid) no longer matches the recorded launcher identity; leaving it untouched."
        $remaining += $service
        continue
    }

    $actualStart = $process.StartTime.ToUniversalTime().ToString("o")
    if ($actualStart -ne $service.started_utc) {
        Write-Warning "$($service.role): PID $($service.pid) has a different start time; leaving it untouched."
        $remaining += $service
        continue
    }

    if ($process.CloseMainWindow()) {
        if ($process.WaitForExit(10000)) {
            Write-Host "$($service.role): launcher window closed."
        } else {
            Write-Warning "$($service.role): graceful close was requested but the launcher is still running; it was not force-terminated."
            $remaining += $service
        }
    } else {
        Write-Warning "$($service.role): no closable launcher window was found; process was left untouched."
        $remaining += $service
    }
}

if ($remaining.Count -eq 0) {
    Remove-Item -LiteralPath $StatePath -Force
    Write-Host "Owned launcher windows are stopped. No unrelated processes were targeted."
} else {
    $state.services = @($remaining)
    $state | ConvertTo-Json -Depth 4 | Set-Content -Path $StatePath -Encoding UTF8
    Write-Warning "Some owned launcher windows remain recorded. Review their status and rerun scripts\stop-dev.ps1."
}

foreach ($port in @(8000, 5173)) {
    $listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($listener) {
        Write-Warning "Port $port is still listening (PID $($listener.OwningProcess)); no listener was force-stopped."
    } else {
        Write-Host "Port $port is clear."
    }
}

$ErrorActionPreference = 'Stop'

# Restart MCP server (python main.py) to pick up template_base.py fix.
# Only restarts MCP — backend (.NET) and frontend (Vite) don't need restart
# for the P-Fix-ProjectBackflow change (template_base.py is MCP-only).

$repoRoot = "d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP"
$venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"

Write-Host "=== Stopping MCP server processes ==="
$pyProcs = Get-Process -Name python -ErrorAction SilentlyContinue | Where-Object {
    $cmd = ""
    try {
        $cmd = (Get-CimInstance Win32_Process -Filter "ProcessId=$($_.Id)" -ErrorAction SilentlyContinue).CommandLine
    } catch {}
    $cmd -like "*main.py*" -and $cmd -like "*codenew*"
}

if ($pyProcs) {
    foreach ($p in $pyProcs) {
        Write-Host "  Stopping PID=$($p.Id) ..."
        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 2
    Write-Host "[OK] Stopped $($pyProcs.Count) MCP processes"
} else {
    Write-Host "  No MCP processes found"
}

Write-Host "`n=== Starting MCP server ==="
Write-Host "  CWD: $repoRoot"
Write-Host "  Python: $venvPython"

# Start in background — main.py runs the MCP server (port 8002)
$proc = Start-Process -FilePath $venvPython -ArgumentList "main.py" -WorkingDirectory $repoRoot -WindowStyle Hidden -PassThru
Write-Host "[OK] Started MCP server (PID=$($proc.Id))"

# Wait for port 8002 to be listening
Write-Host "`n=== Waiting for MCP server to be ready (port 8002) ==="
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    $listening = Get-NetTCPConnection -State Listen -LocalPort 8002 -ErrorAction SilentlyContinue
    if ($listening) {
        $ready = $true
        Write-Host "[OK] MCP server is listening on port 8002 (after $($i+1) x 2s)"
        break
    }
    Write-Host "  Waiting... ($($i+1)/30)"
}

if (-not $ready) {
    Write-Host "[FAIL] MCP server did not start within 60 seconds"
    exit 1
}

# Final verification
Write-Host "`n=== Final verification ==="
$listening = Get-NetTCPConnection -State Listen -LocalPort 8002 -ErrorAction SilentlyContinue
if ($listening) {
    Write-Host "[OK] Port 8002 is listening (MCP server ready)"
} else {
    Write-Host "[FAIL] Port 8002 is NOT listening"
    exit 1
}

# Also verify backend (5001) and frontend (5173) are still up
foreach ($svc in @(@{Port=5001;Label="backend"}, @{Port=5173;Label="frontend"})) {
    $l = Get-NetTCPConnection -State Listen -LocalPort $svc.Port -ErrorAction SilentlyContinue
    if ($l) {
        Write-Host "[OK] Port $($svc.Port) is listening ($($svc.Label))"
    } else {
        Write-Host "[WARN] Port $($svc.Port) is NOT listening ($($svc.Label))"
    }
}

Write-Host "`n=== Done ==="

$ErrorActionPreference = 'Stop'

# Find and report running service processes (dotnet, python with mcp_server, node with vite)
Write-Host "=== Current service processes ==="

# Backend (.NET) - typically dotnet YiSha.Admin.WebApi.dll
$dotnetProcs = Get-Process -Name dotnet -ErrorAction SilentlyContinue
if ($dotnetProcs) {
    Write-Host "`n[dotnet processes (backend)]"
    $dotnetProcs | ForEach-Object {
        $cmdLine = ""
        try {
            $cmdLine = (Get-CimInstance Win32_Process -Filter "ProcessId=$($_.Id)" -ErrorAction SilentlyContinue).CommandLine
        } catch {}
        Write-Host ("  PID={0} StartTime={1} CmdLine={2}" -f $_.Id, $_.StartTime, $cmdLine)
    }
}

# Python processes (MCP server)
$pyProcs = Get-Process -Name python, pythonw, uvicorn -ErrorAction SilentlyContinue
if ($pyProcs) {
    Write-Host "`n[python processes (MCP server)]"
    $pyProcs | ForEach-Object {
        $cmdLine = ""
        try {
            $cmdLine = (Get-CimInstance Win32_Process -Filter "ProcessId=$($_.Id)" -ErrorAction SilentlyContinue).CommandLine
        } catch {}
        Write-Host ("  PID={0} StartTime={1} CmdLine={2}" -f $_.Id, $_.StartTime, $cmdLine)
    }
}

# Node processes (frontend Vite dev server)
$nodeProcs = Get-Process -Name node -ErrorAction SilentlyContinue
if ($nodeProcs) {
    Write-Host "`n[node processes (frontend Vite)]"
    $nodeProcs | ForEach-Object {
        $cmdLine = ""
        try {
            $cmdLine = (Get-CimInstance Win32_Process -Filter "ProcessId=$($_.Id)" -ErrorAction SilentlyContinue).CommandLine
        } catch {}
        Write-Host ("  PID={0} StartTime={1} CmdLine={2}" -f $_.Id, $_.StartTime, $cmdLine)
    }
}

Write-Host "`n=== Done ==="

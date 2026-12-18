$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'
$mcpLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP\logs\mcp-2026-08-28.log'

Write-Host "=== Current time ==="
Get-Date -Format 'yyyy-MM-dd HH:mm:ss'

Write-Host ""
Write-Host "=== MCP log last 60 lines ==="
Get-Content $mcpLog -Tail 60

Write-Host ""
Write-Host "=== API log: last 40 non-Scheduler lines ==="
Get-Content $apiLog -Tail 400 |
    Where-Object {
        $line = $_
        -not ($line -match '\[Scheduler\]') -and
        -not ($line -match '\[DownstreamTrigger\]') -and
        $line.Trim() -ne ''
    } |
    Select-Object -Last 40

Write-Host ""
Write-Host "=== API log: CurrentRunning/Scheduler most recent (any project) ==="
Select-String -Path $apiLog -Pattern 'Holding=|CurrentRunning=' -ErrorAction SilentlyContinue |
    Select-Object -Last 10 |
    ForEach-Object { $_.Line }

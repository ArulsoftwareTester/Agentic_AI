$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'
$mcpLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP\logs\mcp-2026-08-28.log'

Write-Host "=== Current time ==="
Get-Date -Format 'yyyy-MM-dd HH:mm:ss'

Write-Host ""
Write-Host "=== MCP log: last 40 lines (post-login) ==="
Get-Content $mcpLog -Tail 40

Write-Host ""
Write-Host "=== API log: StepExecutor / PhaseExecutor / Orchestrator events (last 40) ==="
Select-String -Path $apiLog -Pattern 'StepExecutor|PhaseExecutor|\[Orchestrator\]|Step.*passed|Step.*failed|Step.*skipped|execution completed|EndRun' -ErrorAction SilentlyContinue |
    Select-Object -Last 40 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

Write-Host ""
Write-Host "=== API log: last 15 non-Scheduler/Downstream lines ==="
Get-Content $apiLog -Tail 200 |
    Where-Object {
        $line = $_
        -not ($line -match '\[Scheduler\]') -and
        -not ($line -match '\[DownstreamTrigger\]') -and
        $line.Trim() -ne ''
    } |
    Select-Object -Last 15

Write-Host ""
Write-Host "=== Scheduler: project 1013446403617202176 most recent ==="
Select-String -Path $apiLog -Pattern 'ProjectId=1013446403617202176.*Scheduler' -ErrorAction SilentlyContinue |
    Select-Object -Last 3 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

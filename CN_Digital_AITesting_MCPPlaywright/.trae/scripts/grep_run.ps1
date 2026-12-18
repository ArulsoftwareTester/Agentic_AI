$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'
$mcpLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP\logs\mcp-2026-08-28.log'

Write-Host "=== API log: RunFromStart / ExecuteCaseAsync / runGuid (last 40) ==="
Select-String -Path $apiLog -Pattern 'RunFromStart|ExecuteCaseAsync|runGuid|Run From Start|StartRunAsync' -ErrorAction SilentlyContinue |
    Select-Object -Last 40 |
    ForEach-Object { "$($_.LineNumber): $($_.Line)" }

Write-Host ""
Write-Host "=== API log: last 30 non-Scheduler lines ==="
Get-Content $apiLog -Tail 300 |
    Where-Object { $_ -notmatch '\[Scheduler\]' -and $_ -notmatch '\[DownstreamTrigger\]' -and $_.Trim() -ne '' } |
    Select-Object -Last 30

Write-Host ""
Write-Host "=== MCP log: runGuid references (last 30) ==="
Select-String -Path $mcpLog -Pattern 'runGuid=|run_guid|CaseComplete|StartRun|close_browser' -ErrorAction SilentlyContinue |
    Select-Object -Last 30 |
    ForEach-Object { "$($_.LineNumber): $($_.Line)" }

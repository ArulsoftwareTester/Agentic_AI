$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'
$mcpLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP\logs\mcp-2026-08-28.log'

Write-Host "=== API log: Step3 events (full) ==="
Select-String -Path $apiLog -Pattern 'Step3|Step 3|step_no=3|failedStep=3|StepNo=3' -ErrorAction SilentlyContinue |
    Select-Object -Last 30 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

Write-Host ""
Write-Host "=== MCP log: Step3 / select / _locate_combobox / dropdown events (last 40) ==="
Select-String -Path $mcpLog -Pattern 'Step3|_locate_combobox|_select_combobox|dropdown|select_combobox|ACCOUNT' -ErrorAction SilentlyContinue |
    Select-Object -Last 40 |
    ForEach-Object { "$($_.LineNumber): $($_.Line)" }

Write-Host ""
Write-Host "=== MCP log: Lines between 16:47:28 and 16:47:38 (Step3 execution window) ==="
Select-String -Path $mcpLog -Pattern '16:47:(2[89]|3[0-8])' -ErrorAction SilentlyContinue |
    ForEach-Object { "$($_.LineNumber): $($_.Line)" } |
    Select-Object -First 60

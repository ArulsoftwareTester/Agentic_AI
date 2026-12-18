$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'

Write-Host "=== API log: L1 / verify / Step3 / url_before / url_after (16:47 window) ==="
Select-String -Path $apiLog -Pattern 'L1|url_before|url_after|verify|skip_l1|L1Verify|StepExecutor|Step3' -ErrorAction SilentlyContinue |
    Where-Object { $_.Line -match '16:47:' } |
    Select-Object -Last 50 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

Write-Host ""
Write-Host "=== API log: Step3 failure reason / aborting ==="
Select-String -Path $apiLog -Pattern 'Step3.*failed|failed.*Step3|Step3.*abort|abort.*Step3|Step3.*skipped|StepExecutor.*Step3' -ErrorAction SilentlyContinue |
    Select-Object -Last 20 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

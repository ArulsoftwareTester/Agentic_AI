$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'

Write-Host "=== SELECT_NO_EFFECT / SelectExempt events ==="
Select-String -Path $apiLog -Pattern 'SELECT_NO_EFFECT|SelectExempt|L1Verify-Strict' -ErrorAction SilentlyContinue |
    Select-Object -Last 15 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

Write-Host ""
Write-Host "=== Step 4-7 passed events ==="
Select-String -Path $apiLog -Pattern 'Step[4-7] passed|Step[4-7].*passed|StepNo=[4-7].*passed' -ErrorAction SilentlyContinue |
    Select-Object -Last 20 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

Write-Host ""
Write-Host "=== Final run result (passed/failed/skipped counts) ==="
Select-String -Path $apiLog -Pattern 'steps total|isSuccess|RunResult persisted|Total=\d+.*passed|Total.*skipped' -ErrorAction SilentlyContinue |
    Select-Object -Last 10 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

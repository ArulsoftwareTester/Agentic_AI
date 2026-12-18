$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'

Write-Host "=== Current time ==="
Get-Date -Format 'yyyy-MM-dd HH:mm:ss'

Write-Host ""
Write-Host "=== API log: L1Verify-Strict / SelectExempt / Step4 / Step5 events ==="
Select-String -Path $apiLog -Pattern 'L1Verify-Strict|SelectExempt|SELECT_NO_EFFECT|StepExecutor.*Step[4-7]|Step[4-7].*passed|Step[4-7].*failed|Step[4-7].*skipped|aborting remaining|execution completed|EndRun' -ErrorAction SilentlyContinue |
    Select-Object -Last 40 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

Write-Host ""
Write-Host "=== API log: events from 16:57:15 to now ==="
Get-Content $apiLog |
    Where-Object { $_ -match '16:57:(1[5-9]|[2-9][0-9])|16:5[89]:' } |
    Select-Object -Last 25 |
    ForEach-Object {
        $parts = $_ -split '\|\|', 4
        if ($parts.Count -ge 4) {
            "$($parts[0]) $($parts[3])"
        } else {
            $_
        }
    }

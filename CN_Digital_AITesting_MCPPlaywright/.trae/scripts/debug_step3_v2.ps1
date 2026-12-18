$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'

Write-Host "=== API log: events between 16:47:30 and 16:47:40 (Step3 window) ==="
Get-Content $apiLog |
    Where-Object { $_ -match '16:47:(3[0-9])' } |
    Select-Object -First 50 |
    ForEach-Object {
        $parts = $_ -split '\|\|', 4
        if ($parts.Count -ge 4) {
            "$($parts[0]) $($parts[3])"
        } else {
            $_
        }
    }

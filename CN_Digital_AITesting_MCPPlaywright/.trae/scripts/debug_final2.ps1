$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'

Write-Host "=== Search SELECT_NO_EFFECT (any format) ==="
Select-String -Path $apiLog -Pattern 'SELECT_NO_EFFECT' -ErrorAction SilentlyContinue |
    Select-Object -Last 10 |
    ForEach-Object {
        $line = $_.Line
        $idx = $line.IndexOf('SELECT_NO_EFFECT')
        if ($idx -gt 0) {
            $start = [Math]::Max(0, $idx - 50)
            $end = [Math]::Min($line.Length, $idx + 200)
            $line.Substring($start, $end - $start)
        }
    }

Write-Host ""
Write-Host "=== Search SelectExempt ==="
Select-String -Path $apiLog -Pattern 'SelectExempt' -ErrorAction SilentlyContinue |
    Select-Object -Last 5 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

Write-Host ""
Write-Host "=== Step 4-7 results (16:57 window) ==="
Get-Content $apiLog |
    Where-Object { $_ -match '16:57:' -and $_ -match 'Step[4-7]|StepNo=[4-7]' } |
    Select-Object -Last 20 |
    ForEach-Object {
        $parts = $_ -split '\|\|', 4
        if ($parts.Count -ge 4) { "$($parts[0]) $($parts[3])" } else { $_ }
    }

Write-Host ""
Write-Host "=== End of run events ==="
Select-String -Path $apiLog -Pattern 'EndRunSignal|RunResult persisted|FlagTracker|isFailure' -ErrorAction SilentlyContinue |
    Select-Object -Last 10 |
    ForEach-Object { ($_.Line -split '\|\|',4)[3] }

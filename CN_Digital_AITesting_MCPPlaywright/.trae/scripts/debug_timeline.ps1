$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'

Write-Host "=== SELECT_NO_EFFECT events WITH full timestamps ==="
Select-String -Path $apiLog -Pattern 'SELECT_NO_EFFECT' -ErrorAction SilentlyContinue |
    Select-Object -Last 10 |
    ForEach-Object {
        $line = $_.Line
        $parts = $line -split '\|\|', 4
        if ($parts.Count -ge 4) {
            "$($parts[0]) $($parts[3].Substring(0, [Math]::Min(150, $parts[3].Length)))"
        }
    }

Write-Host ""
Write-Host "=== Step3 events in current run (16:56-16:57) ==="
Get-Content $apiLog |
    Where-Object { $_ -match '16:5[67]:' -and $_ -match 'Step3|StepNo=3|step=3' } |
    Select-Object -Last 20 |
    ForEach-Object {
        $parts = $_ -split '\|\|', 4
        if ($parts.Count -ge 4) {
            "$($parts[0]) $($parts[3].Substring(0, [Math]::Min(200, $parts[3].Length)))"
        }
    }

Write-Host ""
Write-Host "=== Step 4-7 final status (current run 16:57) ==="
Get-Content $apiLog |
    Where-Object { $_ -match '16:57:' -and ($_ -match 'Step[4-7] passed|Step[4-7] failed|StepNo=[4-7].*passed|StepNo=[4-7].*failed|L1 PASSED|L1 FAILED') } |
    Select-Object -Last 20 |
    ForEach-Object {
        $parts = $_ -split '\|\|', 4
        if ($parts.Count -ge 4) {
            "$($parts[0]) $($parts[3].Substring(0, [Math]::Min(200, $parts[3].Length)))"
        }
    }

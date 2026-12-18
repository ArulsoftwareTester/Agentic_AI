$apiLog = 'C:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\logs\2026-08-28.log'

Write-Host "=== Current time ==="
Get-Date

Write-Host ""
Write-Host "=== All runGuids seen in log (unique) ==="
Select-String -Path $apiLog -Pattern 'runGuid=([a-f0-9-]+)' -ErrorAction SilentlyContinue |
    ForEach-Object {
        if ($_.Line -match 'runGuid=([a-f0-9-]{8}-[a-f0-9-]{4}-[a-f0-9-]{4}-[a-f0-9-]{4}-[a-f0-9-]{12})') {
            $matches[1]
        }
    } | Sort-Object -Unique

Write-Host ""
Write-Host "=== Last 20 non-scheduler lines ==="
Get-Content $apiLog -Tail 500 |
    Where-Object {
        $line = $_
        -not ($line -match '\[Scheduler\]') -and
        -not ($line -match '\[DownstreamTrigger\]') -and
        $line.Trim() -ne ''
    } |
    Select-Object -Last 20

Write-Host ""
Write-Host "=== File last write ==="
Get-Item $apiLog | Format-List Name, Length, LastWriteTime

$threshold = (Get-Date).AddHours(-3)

Write-Host "=== Main project logs (last 3h) ==="
Get-ChildItem -Path 'c:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright' -Filter '*.log' -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.LastWriteTime -gt $threshold } |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 15 |
    Format-Table FullName, Length, LastWriteTime -AutoSize

Write-Host "=== CMP project logs (last 3h) ==="
Get-ChildItem -Path 'c:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP' -Filter '*.log' -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.LastWriteTime -gt $threshold } |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 15 |
    Format-Table FullName, Length, LastWriteTime -AutoSize

Write-Host "=== Running processes (MCP / dotnet / python) ==="
Get-Process -ErrorAction SilentlyContinue |
    Where-Object { $_.ProcessName -match 'dotnet|python|node|chrome' } |
    Select-Object Id, ProcessName, StartTime, @{N='Mem(MB)';E={[int]($_.WorkingSet64/1MB)}} |
    Format-Table -AutoSize

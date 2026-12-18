Start-Sleep -Seconds 30
Write-Host "Waited 30s for AutoJob to pick up V9 records"
Write-Host ""

$connStr = "Driver={ODBC Driver 18 for SQL Server};Server=tcp:centificaitestingazuresqlserver.database.chinacloudapi.cn,1433;Database=AIMCPPlaywrightV2_prod;UID=centific;PWD=1qaz@WSX123456;Encrypt=yes;TrustServerCertificate=yes;Connection Timeout=30;"
$conn = New-Object System.Data.Odbc.OdbcConnection($connStr)
$conn.Open()

$baseId = 1009904541346440098
Write-Host "=== V9 status (Id >= $baseId) ==="
$cmd = $conn.CreateCommand()
$cmd.CommandText = @"
SELECT
    CASE RunStatus
        WHEN 1 THEN '1=NoStart'
        WHEN 2 THEN '2=Running'
        WHEN 3 THEN '3=Finished'
        WHEN 4 THEN '4=Failed'
        WHEN 5 THEN '5=Paused'
        ELSE CAST(RunStatus AS nvarchar(20))
    END AS StatusLabel,
    COUNT(*) AS cnt
FROM TestCaseRunHistoryEntity
WHERE Id >= $baseId
  AND BaseIsDelete = 0
GROUP BY RunStatus
ORDER BY RunStatus
"@
$reader = $cmd.ExecuteReader()
while ($reader.Read()) {
    Write-Host "  $($reader['StatusLabel']): $($reader['cnt'])"
}
$reader.Close()

Write-Host ""
Write-Host "=== CurrentRunning count (must be < 3 for AutoJob to pick up) ==="
$cmd = $conn.CreateCommand()
$cmd.CommandText = "SELECT COUNT(*) AS cnt FROM TestCaseCurrentRunningEntity WHERE BaseIsDelete = 0"
$cr = $cmd.ExecuteScalar()
Write-Host "  Active CurrentRunning: $cr"

$conn.Close()

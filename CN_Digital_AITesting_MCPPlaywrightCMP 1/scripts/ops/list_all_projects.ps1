$ErrorActionPreference = 'Stop'
$connStr = "Driver={ODBC Driver 18 for SQL Server};Server=tcp:centificaitestingazuresqlserver.database.chinacloudapi.cn,1433;Database=AIMCPPlaywrightV2_prod;UID=centific;PWD=1qaz@WSX123456;Encrypt=yes;TrustServerCertificate=yes;Connection Timeout=30;"
$conn = New-Object System.Data.Odbc.OdbcConnection($connStr)
$conn.Open()

# List all projects
$cmd = $conn.CreateCommand()
$cmd.CommandText = @"
SELECT Id, Name, BatchRunContainers, MaxConcurrentSlots, MaxHoldingSlots, BaseIsDelete
FROM ProjectEntity
ORDER BY Id
"@
$reader = $cmd.ExecuteReader()
Write-Host "All projects:"
while ($reader.Read()) {
    $mc = if ($reader["MaxConcurrentSlots"] -ne [DBNull]) { $reader["MaxConcurrentSlots"] } else { "<NULL>" }
    $mh = if ($reader["MaxHoldingSlots"] -ne [DBNull]) { $reader["MaxHoldingSlots"] } else { "<NULL>" }
    Write-Host ("  Id={0} Name='{1}' BatchContainers={2} MaxConcSlots={3} MaxHoldSlots={4} BID={5}" -f `
        $reader["Id"], $reader["Name"], $reader["BatchRunContainers"], $mc, $mh, $reader["BaseIsDelete"])
}
$reader.Close()

$conn.Close()
Write-Host "Done."

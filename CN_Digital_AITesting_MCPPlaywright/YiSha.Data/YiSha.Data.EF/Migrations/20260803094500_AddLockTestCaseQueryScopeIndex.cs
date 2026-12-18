using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Supports Suite-scoped Lock/Unlock reads and deletes without scanning large TestScript rows.
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260803094500_AddLockTestCaseQueryScopeIndex")]
    public partial class AddLockTestCaseQueryScopeIndex : Migration
    {
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = 'IX_LockTestCaseQueryEntity_TestCaseId_SuiteId_EnvironmentId'
      AND object_id = OBJECT_ID('dbo.LockTestCaseQueryEntity'))
BEGIN
    CREATE INDEX IX_LockTestCaseQueryEntity_TestCaseId_SuiteId_EnvironmentId
    ON dbo.LockTestCaseQueryEntity (TestCaseId, SuiteId, EnvironmentId);
END");
        }

        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = 'IX_LockTestCaseQueryEntity_TestCaseId_SuiteId_EnvironmentId'
      AND object_id = OBJECT_ID('dbo.LockTestCaseQueryEntity'))
BEGIN
    DROP INDEX IX_LockTestCaseQueryEntity_TestCaseId_SuiteId_EnvironmentId
    ON dbo.LockTestCaseQueryEntity;
END");
        }
    }
}

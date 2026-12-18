using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    /// <summary>
    /// Add covering indexes for suite list summary queries that need the latest run status per test case.
    /// </summary>
    public partial class AddSuiteListPerformanceIndexes : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestCaseRunHistoryEntity_TestCaseId_BaseCreateTime' AND object_id = OBJECT_ID('dbo.TestCaseRunHistoryEntity'))
BEGIN
    CREATE INDEX IX_TestCaseRunHistoryEntity_TestCaseId_BaseCreateTime
    ON dbo.TestCaseRunHistoryEntity (TestCaseId, BaseCreateTime DESC)
    INCLUDE (EnvironmentId, RunResult, RunStatus);
END");

            migrationBuilder.Sql(@"
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestCaseRunHistoryEntity_TestCaseId_EnvironmentId_BaseCreateTime' AND object_id = OBJECT_ID('dbo.TestCaseRunHistoryEntity'))
BEGIN
    CREATE INDEX IX_TestCaseRunHistoryEntity_TestCaseId_EnvironmentId_BaseCreateTime
    ON dbo.TestCaseRunHistoryEntity (TestCaseId, EnvironmentId, BaseCreateTime DESC)
    INCLUDE (RunResult, RunStatus);
END");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestCaseRunHistoryEntity_TestCaseId_EnvironmentId_BaseCreateTime' AND object_id = OBJECT_ID('dbo.TestCaseRunHistoryEntity'))
BEGIN
    DROP INDEX IX_TestCaseRunHistoryEntity_TestCaseId_EnvironmentId_BaseCreateTime ON dbo.TestCaseRunHistoryEntity;
END");

            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestCaseRunHistoryEntity_TestCaseId_BaseCreateTime' AND object_id = OBJECT_ID('dbo.TestCaseRunHistoryEntity'))
BEGIN
    DROP INDEX IX_TestCaseRunHistoryEntity_TestCaseId_BaseCreateTime ON dbo.TestCaseRunHistoryEntity;
END");
        }
    }
}

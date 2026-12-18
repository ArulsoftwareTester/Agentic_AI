using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// P-Fix-StartUrl (harness-runtime-executability-precheck): add StartUrl column to
    /// TestCaseEntity. Stores the URL the browser MUST be on before step 1 executes.
    /// The orchestrator calls page.goto(StartUrl) before step 1 when this field is non-null.
    /// NULL = legacy behavior (no reset, preserves backward compat for existing cases).
    ///
    /// Idempotent: the column may already exist (added by a manual SQL script before
    /// this migration was created). The Up method checks INFORMATION_SCHEMA first.
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260809100000_AddStartUrlToTestCaseEntity")]
    public partial class AddStartUrlToTestCaseEntity : Migration
    {
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // Idempotent: only add if the column doesn't already exist.
            // This handles the case where the column was added manually before
            // the EF migration was created.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'TestCaseEntity'
      AND COLUMN_NAME = 'StartUrl'
)
BEGIN
    ALTER TABLE [dbo].[TestCaseEntity]
    ADD StartUrl NVARCHAR(500) NULL;
END
");
        }

        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'TestCaseEntity'
      AND COLUMN_NAME = 'StartUrl'
)
BEGIN
    ALTER TABLE [dbo].[TestCaseEntity]
    DROP COLUMN StartUrl;
END
");
        }
    }
}

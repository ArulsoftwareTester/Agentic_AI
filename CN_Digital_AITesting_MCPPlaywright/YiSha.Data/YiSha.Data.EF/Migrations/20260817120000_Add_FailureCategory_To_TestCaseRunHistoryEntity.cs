using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Spec: harness-execution-failure-classification-and-feedback (Phase 2.1)
    ///
    /// Adds the FailureCategory column to TestCaseRunHistoryEntity table for
    /// automatic routing of failed cases to the correct fix target:
    ///   - FailureCategory  NVARCHAR(20) NULL  — FailureCategoryEnum value as string
    ///     (ENV / TEST_DATA / HARNESS / EXEC / NONE)
    ///
    /// Stored as string (not int) for readability in DB queries. NULL default
    /// means "not yet classified" — equivalent to NONE for legacy rows. Code
    /// reading this column should treat NULL as NONE.
    ///
    /// Idempotent: the ADD COLUMN is wrapped in an INFORMATION_SCHEMA check so
    /// re-running the migration does not fail. Mirrors the pattern established
    /// by 20260813140000_Add_DiagnosticReport_To_RunResult.
    ///
    /// Down() drops the column (also idempotent via IF EXISTS check).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260817120000_Add_FailureCategory_To_TestCaseRunHistoryEntity")]
    public partial class Add_FailureCategory_To_TestCaseRunHistoryEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // ── Column: FailureCategory (NVARCHAR(20), NULL, DEFAULT 'NONE') ──
            // Stores FailureCategoryEnum value as string for DB readability.
            // DEFAULT 'NONE' ensures legacy rows and unset values map to the
            // "not yet classified" category (NONE=0 in FailureCategoryEnum).
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseRunHistoryEntity'
              AND COLUMN_NAME = 'FailureCategory'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseRunHistoryEntity]
            ADD FailureCategory NVARCHAR(20) NULL DEFAULT 'NONE';
        END
        ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Idempotent: only drop the column if it exists.
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseRunHistoryEntity'
              AND COLUMN_NAME = 'FailureCategory'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseRunHistoryEntity] DROP COLUMN FailureCategory;
        END
        ");
        }
    }
}

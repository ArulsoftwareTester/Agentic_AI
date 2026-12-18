using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 2 SubTask 2.4 follow-up)
    ///
    /// Adds the DiagnosticReport column to LockTestCaseQueryEntity table. The original
    /// migration 20260813140000_Add_DiagnosticReport_To_RunResult.cs only added the
    /// column to TestCaseRunResultEntity, missing LockTestCaseQueryEntity which shares
    /// the same schema (inherits from BaseTestCaseRunResultEntity).
    ///
    /// Root cause of "Invalid column name 'DiagnosticReport'" errors during batch run:
    ///   - C# entity LockTestCaseQueryEntity inherits DiagnosticReport property
    ///   - EF Core generates INSERT/UPDATE/SELECT SQL with the DiagnosticReport column
    ///   - DB table LockTestCaseQueryEntity does NOT have the column → SQL fails
    ///
    /// Symptom: All cases fail in ConsolidateAsync / LockTestCaseQuery / SaveForm(LockTestCaseQueryEntity)
    ///   because these code paths trigger EF Core operations on the table.
    ///
    /// Idempotent: ADD COLUMN wrapped in INFORMATION_SCHEMA check so re-running the
    /// migration does not fail. Mirrors the pattern of 20260813140000 migration.
    ///
    /// Down() drops the column (also idempotent via IF EXISTS check).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260815120000_Add_DiagnosticReport_To_LockTestCaseQuery")]
    public partial class Add_DiagnosticReport_To_LockTestCaseQuery : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // Column: DiagnosticReport (NVARCHAR(MAX), NULL) on LockTestCaseQueryEntity
            // Mirrors the column added to TestCaseRunResultEntity by 20260813140000.
            // LockTestCaseQueryEntity inherits BaseTestCaseRunResultEntity, so its C#
            // model has this property — the DB table must match.
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'LockTestCaseQueryEntity'
              AND COLUMN_NAME = 'DiagnosticReport'
        )
        BEGIN
            ALTER TABLE [dbo].[LockTestCaseQueryEntity]
            ADD DiagnosticReport NVARCHAR(MAX) NULL;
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
            WHERE TABLE_NAME = 'LockTestCaseQueryEntity'
              AND COLUMN_NAME = 'DiagnosticReport'
        )
        BEGIN
            ALTER TABLE [dbo].[LockTestCaseQueryEntity] DROP COLUMN DiagnosticReport;
        END
        ");
        }
    }
}

using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// P5-UiDrift (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): adds 2
    /// columns to TestCaseEntity for per-case UI-drift verdicts, stamped at
    /// precheck time (IntentHint label vs the live label the executor matched).
    ///
    /// Columns:
    ///   - UiDriftStatus  NVARCHAR(20) NOT NULL DEFAULT 'not_checked'
    ///                    (values: not_checked / clean / drifted)
    ///   - UiDriftDetail  NVARCHAR(500) NULL
    ///                    (e.g. "'+ New Reference' → '＋ New Case' (live_ui_overrides remap)")
    ///
    /// Idempotent: each ADD COLUMN is wrapped in an INFORMATION_SCHEMA check,
    /// mirroring 20260809110000_AddPrecheckFieldsToTestCaseEntity.
    ///
    /// Down() drops both columns (also idempotent via IF EXISTS check).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260904090000_AddUiDriftFieldsToTestCaseEntity")]
    public partial class AddUiDriftFieldsToTestCaseEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // Column 1: UiDriftStatus (NVARCHAR(20), default 'not_checked')
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'UiDriftStatus'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD UiDriftStatus NVARCHAR(20) NOT NULL CONSTRAINT DF_TestCaseEntity_UiDriftStatus DEFAULT 'not_checked';
        END
        ");

            // Column 2: UiDriftDetail (NVARCHAR(500), NULL)
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'UiDriftDetail'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD UiDriftDetail NVARCHAR(500) NULL;
        END
        ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Drop UiDriftStatus (drop default constraint + column)
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'UiDriftStatus'
        )
        BEGIN
            DECLARE @constraint_name NVARCHAR(200);
            SELECT TOP 1 @constraint_name = dc.name
            FROM sys.default_constraints dc
            JOIN sys.columns c ON dc.object_id = c.default_object_id
            WHERE c.object_id = OBJECT_ID('dbo.TestCaseEntity')
              AND c.name = 'UiDriftStatus';
            IF @constraint_name IS NOT NULL
                EXEC('ALTER TABLE [dbo].[TestCaseEntity] DROP CONSTRAINT [' + @constraint_name + ']');
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN UiDriftStatus;
        END
        ");

            // Drop UiDriftDetail
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'UiDriftDetail'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN UiDriftDetail;
        END
        ");
        }
    }
}

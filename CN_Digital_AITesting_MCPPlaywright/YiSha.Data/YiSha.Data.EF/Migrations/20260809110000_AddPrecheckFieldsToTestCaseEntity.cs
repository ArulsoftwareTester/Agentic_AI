using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// P1-Precheck (harness-runtime-executability-precheck): adds 3 columns to
    /// TestCaseEntity for tracking runtime-executability precheck outcomes.
    ///
    /// Columns:
    ///   - PrecheckResult       NVARCHAR(20) NOT NULL DEFAULT 'not_run'
    ///   - PrecheckFailedStep    INT NULL
    ///   - PrecheckFailedReason  NVARCHAR(500) NULL
    ///
    /// Idempotent: each ADD COLUMN is wrapped in an INFORMATION_SCHEMA check
    /// so re-running the migration (or running it after manual column adds)
    /// does not fail. Mirrors the StartUrl migration pattern (DefensiveAddColumn).
    ///
    /// Down() drops all 3 columns (also idempotent via IF EXISTS check).
    /// </summary>
    public partial class AddPrecheckFieldsToTestCaseEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // Idempotent: only add each column if it doesn't already exist.
            // This handles the case where columns were added manually before
            // the EF migration was created (mirrors StartUrl migration pattern).

            // Column 1: PrecheckResult (NVARCHAR(20), default 'not_run')
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'PrecheckResult'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD PrecheckResult NVARCHAR(20) NOT NULL CONSTRAINT DF_TestCaseEntity_PrecheckResult DEFAULT 'not_run';
        END
        ");

            // Column 2: PrecheckFailedStep (INT, NULL)
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'PrecheckFailedStep'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD PrecheckFailedStep INT NULL;
        END
        ");

            // Column 3: PrecheckFailedReason (NVARCHAR(500), NULL)
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'PrecheckFailedReason'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD PrecheckFailedReason NVARCHAR(500) NULL;
        END
        ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Idempotent: only drop each column if it exists.
            // Drop default constraint first (PrecheckResult has one).

            // Drop PrecheckResult (drop default constraint + column)
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'PrecheckResult'
        )
        BEGIN
            DECLARE @constraint_name NVARCHAR(200);
            SELECT TOP 1 @constraint_name = dc.name
            FROM sys.default_constraints dc
            JOIN sys.columns c ON dc.object_id = c.default_object_id
            WHERE c.object_id = OBJECT_ID('dbo.TestCaseEntity')
              AND c.name = 'PrecheckResult';
            IF @constraint_name IS NOT NULL
                EXEC('ALTER TABLE [dbo].[TestCaseEntity] DROP CONSTRAINT [' + @constraint_name + ']');
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN PrecheckResult;
        END
        ");

            // Drop PrecheckFailedStep
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'PrecheckFailedStep'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN PrecheckFailedStep;
        END
        ");

            // Drop PrecheckFailedReason
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'PrecheckFailedReason'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN PrecheckFailedReason;
        END
        ");
        }
    }
}

using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// 权限墙双轨处置 (spec: role-permission-handling-and-case-dualization,
    /// Task 1): adds the per-case role-handling columns so permission-denied
    /// failures become first-class dual-track dispositions (keep the original
    /// case as the permission-wall negative verification + add a privileged
    /// clone that proves the business flow).
    ///
    /// Columns on TestCaseEntity:
    ///   - RoleHandleStatus  NVARCHAR(20) NOT NULL DEFAULT ''
    ///                     ('' legacy / role_wall / role_privileged / needs_human)
    ///   - RoleHandledAt     DATETIME NULL (server time of the latest handling)
    ///   - RoleHandleDetail  NVARCHAR(MAX) NULL (evidence / confirmed marker /
    ///                     wall_broken alarm text)
    ///
    /// Idempotent: each ADD COLUMN is wrapped in an INFORMATION_SCHEMA check,
    /// mirroring 20260908000000_AddDriftVersionFields.
    ///
    /// Down() drops all three columns (also idempotent via IF EXISTS checks).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260908020000_AddRoleHandleFieldsToTestCaseEntity")]
    public partial class AddRoleHandleFieldsToTestCaseEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // Column 1: TestCaseEntity.RoleHandleStatus (NVARCHAR(20), default '')
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'RoleHandleStatus'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD RoleHandleStatus NVARCHAR(20) NOT NULL CONSTRAINT DF_TestCaseEntity_RoleHandleStatus DEFAULT '';
        END
        ");

            // Column 2: TestCaseEntity.RoleHandledAt (DATETIME, NULL)
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'RoleHandledAt'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD RoleHandledAt DATETIME NULL;
        END
        ");

            // Column 3: TestCaseEntity.RoleHandleDetail (NVARCHAR(MAX), NULL)
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'RoleHandleDetail'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD RoleHandleDetail NVARCHAR(MAX) NULL;
        END
        ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Drop TestCaseEntity.RoleHandleStatus (drop default constraint + column)
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'RoleHandleStatus'
        )
        BEGIN
            DECLARE @constraint_name NVARCHAR(200);
            SELECT TOP 1 @constraint_name = dc.name
            FROM sys.default_constraints dc
            JOIN sys.columns c ON dc.object_id = c.default_object_id
            WHERE c.object_id = OBJECT_ID('dbo.TestCaseEntity')
              AND c.name = 'RoleHandleStatus';
            IF @constraint_name IS NOT NULL
                EXEC('ALTER TABLE [dbo].[TestCaseEntity] DROP CONSTRAINT [' + @constraint_name + ']');
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN RoleHandleStatus;
        END
        ");

            // Drop TestCaseEntity.RoleHandledAt
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'RoleHandledAt'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN RoleHandledAt;
        END
        ");

            // Drop TestCaseEntity.RoleHandleDetail
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'RoleHandleDetail'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN RoleHandleDetail;
        END
        ");
        }
    }
}

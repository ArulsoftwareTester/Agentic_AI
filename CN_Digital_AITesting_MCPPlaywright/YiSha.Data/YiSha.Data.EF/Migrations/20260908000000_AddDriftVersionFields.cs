using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Versioned-baseline drift triage (spec: versioned-baseline-drift-triage):
    /// adds baseline-version columns so drift verdicts are pinned to the FE
    /// baseline version they were computed against (v1.1 → v1.2 changed /
    /// unchanged marking).
    ///
    /// Columns:
    ///   - DomCensusSnapshotEntity.BaselineVersion  NVARCHAR(32) NOT NULL DEFAULT ''
    ///                    (FE version this census batch was captured against;
    ///                     legacy batches stay '' and never join a version-pair diff)
    ///   - UiDriftReportEntity.VersionPrev          NVARCHAR(32) NULL
    ///                    (baseline version of the diff's prev batch)
    ///   - UiDriftReportEntity.VersionLatest        NVARCHAR(32) NULL
    ///                    (baseline version of the diff's latest batch;
    ///                     VersionPrev == VersionLatest non-empty signals
    ///                     "code changed but version not bumped")
    ///   - TestCaseEntity.DriftBaselineVersion      NVARCHAR(32) NOT NULL DEFAULT ''
    ///                    (version the case's changed/unchanged verdict targets)
    ///
    /// Idempotent: each ADD COLUMN is wrapped in an INFORMATION_SCHEMA check,
    /// mirroring 20260904090000_AddUiDriftFieldsToTestCaseEntity.
    ///
    /// Down() drops all four columns (also idempotent via IF EXISTS check).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260908000000_AddDriftVersionFields")]
    public partial class AddDriftVersionFields : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // Column 1: DomCensusSnapshotEntity.BaselineVersion (NVARCHAR(32), default '')
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'DomCensusSnapshotEntity'
              AND COLUMN_NAME = 'BaselineVersion'
        )
        BEGIN
            ALTER TABLE [dbo].[DomCensusSnapshotEntity]
            ADD BaselineVersion NVARCHAR(32) NOT NULL CONSTRAINT DF_DomCensusSnapshotEntity_BaselineVersion DEFAULT '';
        END
        ");

            // Column 2: UiDriftReportEntity.VersionPrev (NVARCHAR(32), NULL)
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'UiDriftReportEntity'
              AND COLUMN_NAME = 'VersionPrev'
        )
        BEGIN
            ALTER TABLE [dbo].[UiDriftReportEntity]
            ADD VersionPrev NVARCHAR(32) NULL;
        END
        ");

            // Column 3: UiDriftReportEntity.VersionLatest (NVARCHAR(32), NULL)
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'UiDriftReportEntity'
              AND COLUMN_NAME = 'VersionLatest'
        )
        BEGIN
            ALTER TABLE [dbo].[UiDriftReportEntity]
            ADD VersionLatest NVARCHAR(32) NULL;
        END
        ");

            // Column 4: TestCaseEntity.DriftBaselineVersion (NVARCHAR(32), default '')
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'DriftBaselineVersion'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD DriftBaselineVersion NVARCHAR(32) NOT NULL CONSTRAINT DF_TestCaseEntity_DriftBaselineVersion DEFAULT '';
        END
        ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Drop DomCensusSnapshotEntity.BaselineVersion (drop default constraint + column)
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'DomCensusSnapshotEntity'
              AND COLUMN_NAME = 'BaselineVersion'
        )
        BEGIN
            DECLARE @constraint_name NVARCHAR(200);
            SELECT TOP 1 @constraint_name = dc.name
            FROM sys.default_constraints dc
            JOIN sys.columns c ON dc.object_id = c.default_object_id
            WHERE c.object_id = OBJECT_ID('dbo.DomCensusSnapshotEntity')
              AND c.name = 'BaselineVersion';
            IF @constraint_name IS NOT NULL
                EXEC('ALTER TABLE [dbo].[DomCensusSnapshotEntity] DROP CONSTRAINT [' + @constraint_name + ']');
            ALTER TABLE [dbo].[DomCensusSnapshotEntity] DROP COLUMN BaselineVersion;
        END
        ");

            // Drop UiDriftReportEntity.VersionPrev
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'UiDriftReportEntity'
              AND COLUMN_NAME = 'VersionPrev'
        )
        BEGIN
            ALTER TABLE [dbo].[UiDriftReportEntity] DROP COLUMN VersionPrev;
        END
        ");

            // Drop UiDriftReportEntity.VersionLatest
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'UiDriftReportEntity'
              AND COLUMN_NAME = 'VersionLatest'
        )
        BEGIN
            ALTER TABLE [dbo].[UiDriftReportEntity] DROP COLUMN VersionLatest;
        END
        ");

            // Drop TestCaseEntity.DriftBaselineVersion (drop default constraint + column)
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'DriftBaselineVersion'
        )
        BEGIN
            DECLARE @constraint_name2 NVARCHAR(200);
            SELECT TOP 1 @constraint_name2 = dc.name
            FROM sys.default_constraints dc
            JOIN sys.columns c ON dc.object_id = c.default_object_id
            WHERE c.object_id = OBJECT_ID('dbo.TestCaseEntity')
              AND c.name = 'DriftBaselineVersion';
            IF @constraint_name2 IS NOT NULL
                EXEC('ALTER TABLE [dbo].[TestCaseEntity] DROP CONSTRAINT [' + @constraint_name2 + ']');
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN DriftBaselineVersion;
        END
        ");
        }
    }
}

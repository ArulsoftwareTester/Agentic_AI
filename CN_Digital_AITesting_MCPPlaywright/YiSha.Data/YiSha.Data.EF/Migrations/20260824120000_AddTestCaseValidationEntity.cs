using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// spec: whole_case_validation Stage 6.5 — Option C (DB persist via EF Core).
    ///
    /// Creates TestCaseValidationEntity table to persist per-case whole-case
    /// validation results (replaces sidecar JSON files as the authoritative
    /// store for the frontend UI).
    ///
    /// 1:1 relationship with TestCaseEntity via unique index on TestCaseId.
    /// Upsert semantics: harness overwrites on re-run (BaseModifyTime records
    /// the last harness run that produced this validation).
    ///
    /// Idempotent: all DDL is wrapped in INFORMATION_SCHEMA / OBJECT_ID
    /// checks so re-running the migration does not fail. Mirrors the pattern
    /// established by 20260811120000_AddHarnessBusinessTables.
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260824120000_AddTestCaseValidationEntity")]
    public partial class AddTestCaseValidationEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // ── TestCaseValidationEntity ─────────────────────────────────
            // Per-case whole_case_validation results (Stage 6.5).
            // 1:1 with TestCaseEntity via unique index on TestCaseId.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'TestCaseValidationEntity'
)
BEGIN
    CREATE TABLE [dbo].[TestCaseValidationEntity] (
        [Id]                  BIGINT         NOT NULL,
        [TestCaseId]          BIGINT         NOT NULL,
        [ProjectId]           BIGINT         NOT NULL,
        [TotalWarnings]       INT            NOT NULL CONSTRAINT DF_TestCaseValidationEntity_TotalWarnings DEFAULT (0),
        [ShouldFail]          BIT            NOT NULL CONSTRAINT DF_TestCaseValidationEntity_ShouldFail DEFAULT (0),
        [CategoryAFailCount]  INT            NOT NULL CONSTRAINT DF_TestCaseValidationEntity_CategoryAFailCount DEFAULT (0),
        [CategoryCountsJson]  NVARCHAR(100)  NULL,
        [WarningsJson]        NVARCHAR(MAX)  NULL,
        [HarnessRunGuid]      NVARCHAR(50)   NULL,
        [ValidatedAt]         DATETIME2      NULL,
        [ValidatorVersion]    NVARCHAR(20)   NULL,
        [BaseCreateTime]      DATETIME2      NULL,
        [BaseCreatorId]       BIGINT         NULL,
        [BaseVersion]         INT            NULL,
        [BaseModifyTime]      DATETIME2      NULL,
        [BaseModifierId]      BIGINT         NULL,
        [BaseIsDelete]        INT            NULL,
        CONSTRAINT [PK_TestCaseValidationEntity] PRIMARY KEY CLUSTERED ([Id] ASC)
    );

    -- Unique index: 1:1 relationship (one validation row per TestCase)
    CREATE UNIQUE NONCLUSTERED INDEX [IX_TestCaseValidationEntity_TestCaseId_Unique]
        ON [dbo].[TestCaseValidationEntity] ([TestCaseId])
        WHERE [BaseIsDelete] = 0;

    -- Non-unique index: fast project-level filtering
    CREATE NONCLUSTERED INDEX [IX_TestCaseValidationEntity_ProjectId]
        ON [dbo].[TestCaseValidationEntity] ([ProjectId]);

    -- Non-unique index: fast should-fail cases filtering
    CREATE NONCLUSTERED INDEX [IX_TestCaseValidationEntity_ShouldFail]
        ON [dbo].[TestCaseValidationEntity] ([ShouldFail]);

    -- Non-unique index: harness run traceability
    CREATE NONCLUSTERED INDEX [IX_TestCaseValidationEntity_HarnessRunGuid]
        ON [dbo].[TestCaseValidationEntity] ([HarnessRunGuid]);
END
");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Drop indexes first (must precede table drop)
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestCaseValidationEntity_HarnessRunGuid')
    DROP INDEX [IX_TestCaseValidationEntity_HarnessRunGuid] ON [dbo].[TestCaseValidationEntity];
");
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestCaseValidationEntity_ShouldFail')
    DROP INDEX [IX_TestCaseValidationEntity_ShouldFail] ON [dbo].[TestCaseValidationEntity];
");
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestCaseValidationEntity_ProjectId')
    DROP INDEX [IX_TestCaseValidationEntity_ProjectId] ON [dbo].[TestCaseValidationEntity];
");
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestCaseValidationEntity_TestCaseId_Unique')
    DROP INDEX [IX_TestCaseValidationEntity_TestCaseId_Unique] ON [dbo].[TestCaseValidationEntity];
");

            // Drop table
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'TestCaseValidationEntity'
)
    DROP TABLE [dbo].[TestCaseValidationEntity];
");
        }
    }
}

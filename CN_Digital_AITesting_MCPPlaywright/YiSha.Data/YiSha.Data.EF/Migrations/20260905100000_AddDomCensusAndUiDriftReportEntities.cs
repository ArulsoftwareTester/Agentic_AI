using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// UI-drift auto-detection (spec: ui-drift-auto-detection): creates the
    /// two DOM-census tables used to detect UI drift between the FE source
    /// of truth and the live deployed app.
    ///
    /// Tables:
    ///   - DomCensusSnapshotEntity: one row per interactive element per page
    ///     per census batch (Playwright DOM census probe output).
    ///   - UiDriftReportEntity: one row per detected change between two
    ///     census batches (Added / Removed / Changed).
    ///
    /// Idempotent: all DDL is wrapped in INFORMATION_SCHEMA / sys.indexes
    /// checks so re-running the migration does not fail. Mirrors the pattern
    /// established by 20260824120000_AddTestCaseValidationEntity.
    ///
    /// Base columns (Id/BaseCreateTime/BaseCreatorId/BaseVersion/
    /// BaseModifyTime/BaseModifierId/BaseIsDelete) match the
    /// BaseExtensionEntity layout used by every YiSha entity table.
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260905100000_AddDomCensusAndUiDriftReportEntities")]
    public partial class AddDomCensusAndUiDriftReportEntities : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // ── DomCensusSnapshotEntity ─────────────────────────────────
            // Per-element census rows; (ProjectId, BatchId) composite index
            // backs the batch-list / snapshot-list / batch-diff queries.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'DomCensusSnapshotEntity'
)
BEGIN
    CREATE TABLE [dbo].[DomCensusSnapshotEntity] (
        [Id]            BIGINT        NOT NULL,
        [ProjectId]     BIGINT        NOT NULL,
        [BatchId]       NVARCHAR(100) NULL,
        [PageName]      NVARCHAR(200) NULL,
        [Url]           NVARCHAR(500) NULL,
        [ElementLabel]  NVARCHAR(200) NULL,
        [ElementType]   NVARCHAR(50)  NULL,
        [Visible]       BIT           NOT NULL,
        [Enabled]       BIT           NOT NULL,
        [Count]         INT           NOT NULL,
        [InModal]       BIT           NOT NULL,
        [ProbeTime]     DATETIME2     NOT NULL,
        [BaseCreateTime] DATETIME2    NULL,
        [BaseCreatorId]  BIGINT       NULL,
        [BaseVersion]    INT           NULL,
        [BaseModifyTime] DATETIME2    NULL,
        [BaseModifierId] BIGINT       NULL,
        [BaseIsDelete]   INT          NULL,
        CONSTRAINT [PK_DomCensusSnapshotEntity] PRIMARY KEY CLUSTERED ([Id] ASC)
    );

    -- Project-level filtering (batch list, snapshot list scoped by project)
    CREATE NONCLUSTERED INDEX [IX_DomCensusSnapshotEntity_ProjectId]
        ON [dbo].[DomCensusSnapshotEntity] ([ProjectId]);

    -- Batch-scoped queries (snapshot list per batch, prev/latest diff)
    CREATE NONCLUSTERED INDEX [IX_DomCensusSnapshotEntity_ProjectId_BatchId]
        ON [dbo].[DomCensusSnapshotEntity] ([ProjectId], [BatchId]);
END
");

            // ── UiDriftReportEntity ────────────────────────────────────
            // One row per detected change between two census batches.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'UiDriftReportEntity'
)
BEGIN
    CREATE TABLE [dbo].[UiDriftReportEntity] (
        [Id]             BIGINT        NOT NULL,
        [ProjectId]      BIGINT        NOT NULL,
        [BatchIdPrev]    NVARCHAR(100) NULL,
        [BatchIdLatest]  NVARCHAR(100) NULL,
        [PageName]       NVARCHAR(200) NULL,
        [ElementLabel]   NVARCHAR(200) NULL,
        [ChangeType]     NVARCHAR(20)  NULL,
        [Detail]         NVARCHAR(500) NULL,
        [DetectedAt]     DATETIME2     NOT NULL,
        [BaseCreateTime] DATETIME2     NULL,
        [BaseCreatorId]  BIGINT        NULL,
        [BaseVersion]    INT           NULL,
        [BaseModifyTime] DATETIME2     NULL,
        [BaseModifierId] BIGINT        NULL,
        [BaseIsDelete]   INT           NULL,
        CONSTRAINT [PK_UiDriftReportEntity] PRIMARY KEY CLUSTERED ([Id] ASC)
    );

    -- Project-level filtering (drift report list per project)
    CREATE NONCLUSTERED INDEX [IX_UiDriftReportEntity_ProjectId]
        ON [dbo].[UiDriftReportEntity] ([ProjectId]);
END
");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Drop DomCensusSnapshotEntity indexes first (must precede table drop)
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_DomCensusSnapshotEntity_ProjectId_BatchId')
    DROP INDEX [IX_DomCensusSnapshotEntity_ProjectId_BatchId] ON [dbo].[DomCensusSnapshotEntity];
");
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_DomCensusSnapshotEntity_ProjectId')
    DROP INDEX [IX_DomCensusSnapshotEntity_ProjectId] ON [dbo].[DomCensusSnapshotEntity];
");
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'DomCensusSnapshotEntity'
)
    DROP TABLE [dbo].[DomCensusSnapshotEntity];
");

            // Drop UiDriftReportEntity indexes first (must precede table drop)
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_UiDriftReportEntity_ProjectId')
    DROP INDEX [IX_UiDriftReportEntity_ProjectId] ON [dbo].[UiDriftReportEntity];
");
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'UiDriftReportEntity'
)
    DROP TABLE [dbo].[UiDriftReportEntity];
");
        }
    }
}

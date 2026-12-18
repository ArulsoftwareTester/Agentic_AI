using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Versioned-baseline drift triage — VERSION MASTER TABLE (spec:
    /// versioned-baseline-drift-triage, master-data revision).
    ///
    /// Creates DriftVersionMasterEntity: one row per known baseline version
    /// of a project. Census rows / case verdicts store the stable VersionCode
    /// proxy key; the human-facing DisplayName lives here so renaming the
    /// formal version name is a ONE-ROW edit with whole-chain effect.
    ///
    /// Columns:
    ///   - ProjectId    BIGINT        NOT NULL (owning project)
    ///   - VersionCode  NVARCHAR(32)  NULL (stable proxy key, "V1"/"V2"/...)
    ///   - DisplayName  NVARCHAR(200) NULL (formal version name; empty = draft)
    ///   - Confirmed    BIT           NOT NULL DEFAULT 0
    ///   - Source       NVARCHAR(20)  NULL (pkg | manual | seed)
    ///   - Remark       NVARCHAR(500) NULL
    ///   - Base columns match the BaseExtensionEntity layout.
    ///
    /// Indexes:
    ///   - IX  (ProjectId)                       — project list queries
    ///   - UX  (ProjectId, VersionCode) UNIQUE   — resolve/allocate guard
    ///
    /// Idempotent: DDL is wrapped in INFORMATION_SCHEMA / sys.indexes checks
    /// (mirrors 20260905100000_AddDomCensusAndUiDriftReportEntities).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260908010000_AddDriftVersionMasterEntity")]
    public partial class AddDriftVersionMasterEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'DriftVersionMasterEntity'
)
BEGIN
    CREATE TABLE [dbo].[DriftVersionMasterEntity] (
        [Id]             BIGINT         NOT NULL,
        [ProjectId]      BIGINT         NOT NULL,
        [VersionCode]    NVARCHAR(32)   NULL,
        [DisplayName]    NVARCHAR(200)  NULL,
        [Confirmed]      BIT            NOT NULL CONSTRAINT DF_DriftVersionMasterEntity_Confirmed DEFAULT 0,
        [Source]         NVARCHAR(20)   NULL,
        [Remark]         NVARCHAR(500)  NULL,
        [BaseCreateTime] DATETIME2      NULL,
        [BaseCreatorId]  BIGINT         NULL,
        [BaseVersion]    INT            NULL,
        [BaseModifyTime] DATETIME2      NULL,
        [BaseModifierId] BIGINT         NULL,
        [BaseIsDelete]   INT            NULL,
        CONSTRAINT [PK_DriftVersionMasterEntity] PRIMARY KEY CLUSTERED ([Id] ASC)
    );

    -- Project-level master list queries
    CREATE NONCLUSTERED INDEX [IX_DriftVersionMasterEntity_ProjectId]
        ON [dbo].[DriftVersionMasterEntity] ([ProjectId]);

    -- Resolve-by-code / allocate-next-code guard (one code per project)
    CREATE UNIQUE NONCLUSTERED INDEX [UX_DriftVersionMasterEntity_ProjectId_VersionCode]
        ON [dbo].[DriftVersionMasterEntity] ([ProjectId], [VersionCode]);
END
");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Drop indexes first (must precede table drop)
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_DriftVersionMasterEntity_ProjectId_VersionCode')
    DROP INDEX [UX_DriftVersionMasterEntity_ProjectId_VersionCode] ON [dbo].[DriftVersionMasterEntity];
");
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_DriftVersionMasterEntity_ProjectId')
    DROP INDEX [IX_DriftVersionMasterEntity_ProjectId] ON [dbo].[DriftVersionMasterEntity];
");
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'DriftVersionMasterEntity'
)
    DROP TABLE [dbo].[DriftVersionMasterEntity];
");
        }
    }
}

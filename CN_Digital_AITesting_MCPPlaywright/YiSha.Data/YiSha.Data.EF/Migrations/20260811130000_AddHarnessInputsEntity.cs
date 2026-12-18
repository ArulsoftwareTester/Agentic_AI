using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// spec: harness-console-ux-fixes Task 1
    ///
    /// Adds HarnessInputsEntity table — persists Step 2 form inputs per
    /// project so the Console page can load saved inputs from DB on page
    /// refresh (replaces localStorage-only persistence). Keyed by ProjectId
    /// (unique index) so each project has at most one saved inputs row.
    ///
    /// DDL is wrapped in INFORMATION_SCHEMA checks so the migration is
    /// idempotent — mirrors the pattern established by
    /// 20260811120000_AddHarnessBusinessTables.
    ///
    /// Down() drops the table (also idempotent).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260811130000_AddHarnessInputsEntity")]
    public partial class AddHarnessInputsEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // ── Table: HarnessInputsEntity ──────────────────────────────
            // Step 2 form inputs (source code path, app URL, login creds,
            // pipeline mode, advanced-option checkboxes). Unique index on
            // ProjectId enforces one-saved-inputs-set-per-project — the
            // frontend UpsertByProjectIdAsync relies on this uniqueness.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'HarnessInputsEntity'
)
BEGIN
    CREATE TABLE [dbo].[HarnessInputsEntity] (
        [Id]                 BIGINT          NOT NULL,
        [ProjectId]          BIGINT          NOT NULL,
        [SourceCodePath]     NVARCHAR(MAX)   NULL,
        [ApplicationUrl]     NVARCHAR(500)   NULL,
        [LoginUsername]      NVARCHAR(200)   NULL,
        [LoginPassword]      NVARCHAR(MAX)   NULL,
        [Mode]               NVARCHAR(50)    NULL,
        [SkipRuntimeProbe]   BIT             NOT NULL CONSTRAINT DF_HarnessInputsEntity_SkipRuntimeProbe DEFAULT (0),
        [SkipPrecheck]       BIT             NOT NULL CONSTRAINT DF_HarnessInputsEntity_SkipPrecheck DEFAULT (0),
        [SkipSelfVerify]     BIT             NOT NULL CONSTRAINT DF_HarnessInputsEntity_SkipSelfVerify DEFAULT (0),
        [BaseCreateTime]     DATETIME2       NULL,
        [BaseCreatorId]      BIGINT          NULL,
        [BaseVersion]        INT             NULL,
        [BaseModifyTime]     DATETIME2       NULL,
        [BaseModifierId]     BIGINT          NULL,
        [BaseIsDelete]       INT             NULL,
        CONSTRAINT [PK_HarnessInputsEntity] PRIMARY KEY CLUSTERED ([Id] ASC)
    );
    CREATE UNIQUE NONCLUSTERED INDEX [IX_HarnessInputsEntity_ProjectId_Unique]
        ON [dbo].[HarnessInputsEntity] ([ProjectId]);
END
");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Drop HarnessInputsEntity (idempotent — reverse of Up).
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'HarnessInputsEntity'
)
BEGIN
    DROP TABLE [dbo].[HarnessInputsEntity];
END
");
        }
    }
}

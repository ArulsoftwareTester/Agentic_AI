using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// spec: harness-business-content-persist-to-db
    ///
    /// Persists harness pipeline business content to the database so it is
    /// visible from any machine (not just the one that ran the pipeline):
    ///   - HarnessRunEntity            — pipeline run history metadata
    ///   - HarnessRunReportEntity       — pipeline run report (stage funnel metrics)
    ///   - HarnessQuarantineSuggestionEntity — L7 AI fix suggestions pending review
    ///   - HarnessCanonicalFileEntity   — canonical file content (ontology.yaml, etc.)
    ///   - ProjectEntity +3 columns     — SemanticSnapshotJson / Version / UpdatedTime
    ///
    /// All DDL is wrapped in INFORMATION_SCHEMA / OBJECT_ID checks so the
    /// migration is idempotent — re-running it (or running it after manual
    /// table creates) does not fail. Mirrors the pattern established by
    /// 20260809110000_AddPrecheckFieldsToTestCaseEntity.
    ///
    /// Down() reverses every change (drop tables, drop columns, drop indexes).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260811120000_AddHarnessBusinessTables")]
    public partial class AddHarnessBusinessTables : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // ── Table 1: HarnessRunEntity ───────────────────────────────
            // Pipeline run history metadata. Replaces the in-memory
            // ConcurrentDictionary in HarnessBLL as the source of truth.
            // Index on (ProjectId, BaseCreateTime DESC) supports the frontend
            // "Recent Runs" list query.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'HarnessRunEntity'
)
BEGIN
    CREATE TABLE [dbo].[HarnessRunEntity] (
        [Id]                  BIGINT         NOT NULL,
        [RunGuid]             NVARCHAR(32)   NOT NULL,
        [ProjectId]           BIGINT         NOT NULL,
        [Status]              NVARCHAR(20)   NOT NULL,
        [ExitCode]            INT            NULL,
        [StartedAt]           DATETIME2      NOT NULL,
        [FinishedAt]          DATETIME2      NULL,
        [Mode]                NVARCHAR(50)   NOT NULL,
        [FromStage]           NVARCHAR(100)  NULL,
        [LlmAugmented]        BIT            NOT NULL CONSTRAINT DF_HarnessRunEntity_LlmAugmented DEFAULT (0),
        [SkipRuntimeProbe]    BIT            NOT NULL CONSTRAINT DF_HarnessRunEntity_SkipRuntimeProbe DEFAULT (0),
        [SkipPrecheck]        BIT            NOT NULL CONSTRAINT DF_HarnessRunEntity_SkipPrecheck DEFAULT (0),
        [SkipSelfVerify]      BIT            NOT NULL CONSTRAINT DF_HarnessRunEntity_SkipSelfVerify DEFAULT (0),
        [LlmArtifactsCount]   INT            NOT NULL CONSTRAINT DF_HarnessRunEntity_LlmArtifactsCount DEFAULT (0),
        [SubprocessPid]       INT            NULL,
        [Error]               NVARCHAR(2000) NULL,
        [BaseCreateTime]      DATETIME2      NULL,
        [BaseCreatorId]       BIGINT         NULL,
        [BaseVersion]         INT            NULL,
        [BaseModifyTime]      DATETIME2      NULL,
        [BaseModifierId]      BIGINT         NULL,
        [BaseIsDelete]        INT            NULL,
        CONSTRAINT [PK_HarnessRunEntity] PRIMARY KEY CLUSTERED ([Id] ASC)
    );
    CREATE NONCLUSTERED INDEX [IX_HarnessRunEntity_ProjectId_BaseCreateTime]
        ON [dbo].[HarnessRunEntity] ([ProjectId] DESC, [BaseCreateTime] DESC);
    CREATE NONCLUSTERED INDEX [IX_HarnessRunEntity_RunGuid]
        ON [dbo].[HarnessRunEntity] ([RunGuid]);
END
");

            // ── Table 2: HarnessRunReportEntity ────────────────────────
            // Pipeline run report data (stage funnel metrics, generated /
            // validated / imported counts). Drives the frontend PipelineOutcomeCard.
            // StagesJson is a frontend display cache (serialized stage funnel);
            // if SQL stage failure-rate analysis is needed later, split into
            // a separate HarnessStageResultEntity table (per spec note).
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'HarnessRunReportEntity'
)
BEGIN
    CREATE TABLE [dbo].[HarnessRunReportEntity] (
        [Id]               BIGINT         NOT NULL,
        [RunGuid]          NVARCHAR(32)   NOT NULL,
        [ProjectId]        BIGINT         NOT NULL,
        [StagesJson]       NVARCHAR(MAX)  NULL,
        [GeneratedCount]   INT            NOT NULL CONSTRAINT DF_HarnessRunReportEntity_GeneratedCount DEFAULT (0),
        [ValidatedCount]   INT            NOT NULL CONSTRAINT DF_HarnessRunReportEntity_ValidatedCount DEFAULT (0),
        [ImportedCount]    INT            NOT NULL CONSTRAINT DF_HarnessRunReportEntity_ImportedCount DEFAULT (0),
        [DroppedCount]     INT            NOT NULL CONSTRAINT DF_HarnessRunReportEntity_DroppedCount DEFAULT (0),
        [OverallStatus]    NVARCHAR(20)   NOT NULL,
        [ReportTime]       DATETIME2      NOT NULL,
        [BaseCreateTime]   DATETIME2      NULL,
        [BaseCreatorId]   BIGINT         NULL,
        [BaseVersion]     INT            NULL,
        [BaseModifyTime]  DATETIME2      NULL,
        [BaseModifierId]  BIGINT         NULL,
        [BaseIsDelete]    INT            NULL,
        CONSTRAINT [PK_HarnessRunReportEntity] PRIMARY KEY CLUSTERED ([Id] ASC)
    );
    CREATE NONCLUSTERED INDEX [IX_HarnessRunReportEntity_ProjectId_ReportTime]
        ON [dbo].[HarnessRunReportEntity] ([ProjectId] DESC, [ReportTime] DESC);
    CREATE NONCLUSTERED INDEX [IX_HarnessRunReportEntity_RunGuid]
        ON [dbo].[HarnessRunReportEntity] ([RunGuid]);
END
");

            // ── Table 3: HarnessQuarantineSuggestionEntity ─────────────
            // L7 AI fix suggestions requiring human review. Stores audit
            // trail for canonical file changes (ontology.yaml, doc_rules.json).
            // Status lifecycle: pending -> approved -> promoted (auto-promote
            // after validated_count >= 3) OR pending -> rejected.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'HarnessQuarantineSuggestionEntity'
)
BEGIN
    CREATE TABLE [dbo].[HarnessQuarantineSuggestionEntity] (
        [Id]                  BIGINT          NOT NULL,
        [SuggestionId]        NVARCHAR(64)   NOT NULL,
        [ProjectId]           BIGINT         NOT NULL,
        [SourceCaseId]        NVARCHAR(64)   NULL,
        [CanonicalFile]       NVARCHAR(500)  NOT NULL,
        [ProposedDiff]        NVARCHAR(MAX)   NULL,
        [ProposedContent]     NVARCHAR(MAX)   NULL,
        [Confidence]          DECIMAL(5,4)   NOT NULL CONSTRAINT DF_HarnessQuarantineSuggestionEntity_Confidence DEFAULT (0),
        [LlmSuggestionText]   NVARCHAR(MAX)   NULL,
        [Status]              NVARCHAR(20)   NOT NULL CONSTRAINT DF_HarnessQuarantineSuggestionEntity_Status DEFAULT 'pending',
        [ValidatedCount]      INT            NOT NULL CONSTRAINT DF_HarnessQuarantineSuggestionEntity_ValidatedCount DEFAULT (0),
        [Reviewer]            NVARCHAR(100)  NULL,
        [Comment]             NVARCHAR(MAX)   NULL,
        [CreatedTime]         DATETIME2      NOT NULL,
        [PromotedTime]        DATETIME2      NULL,
        [BaseCreateTime]      DATETIME2      NULL,
        [BaseCreatorId]       BIGINT         NULL,
        [BaseVersion]         INT            NULL,
        [BaseModifyTime]      DATETIME2      NULL,
        [BaseModifierId]      BIGINT         NULL,
        [BaseIsDelete]        INT            NULL,
        CONSTRAINT [PK_HarnessQuarantineSuggestionEntity] PRIMARY KEY CLUSTERED ([Id] ASC)
    );
    CREATE NONCLUSTERED INDEX [IX_HarnessQuarantineSuggestionEntity_ProjectId_Status]
        ON [dbo].[HarnessQuarantineSuggestionEntity] ([ProjectId], [Status]);
    CREATE NONCLUSTERED INDEX [IX_HarnessQuarantineSuggestionEntity_SuggestionId]
        ON [dbo].[HarnessQuarantineSuggestionEntity] ([SuggestionId]);
END
");

            // ── Table 4: HarnessCanonicalFileEntity ────────────────────
            // Canonical file content storage. Ensures cross-machine
            // consistency (e.g. machine B has no local ontology.yaml but
            // can read it from DB). Unique constraint on (ProjectId, FileName)
            // ensures only one version per file per project.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'HarnessCanonicalFileEntity'
)
BEGIN
    CREATE TABLE [dbo].[HarnessCanonicalFileEntity] (
        [Id]               BIGINT          NOT NULL,
        [ProjectId]        BIGINT         NOT NULL,
        [FileName]         NVARCHAR(200)  NOT NULL,
        [Content]          NVARCHAR(MAX)   NULL,
        [Version]          INT            NOT NULL CONSTRAINT DF_HarnessCanonicalFileEntity_Version DEFAULT (1),
        [Source]           NVARCHAR(20)   NULL,
        [Checksum]         NVARCHAR(64)   NULL,
        [LastUpdatedTime]  DATETIME2      NOT NULL,
        [BaseCreateTime]   DATETIME2      NULL,
        [BaseCreatorId]   BIGINT         NULL,
        [BaseVersion]     INT            NULL,
        [BaseModifyTime]  DATETIME2      NULL,
        [BaseModifierId]  BIGINT         NULL,
        [BaseIsDelete]    INT            NULL,
        CONSTRAINT [PK_HarnessCanonicalFileEntity] PRIMARY KEY CLUSTERED ([Id] ASC)
    );
    CREATE UNIQUE NONCLUSTERED INDEX [IX_HarnessCanonicalFileEntity_ProjectFile_Unique]
        ON [dbo].[HarnessCanonicalFileEntity] ([ProjectId], [FileName]);
END
");

            // ── ProjectEntity: add 3 Semantic Snapshot columns ──────────
            // The entire semantic_snapshot dict (table.container,
            // modal.container, form.container, css_prefix, table.row :not()
            // filters, etc.) serialized as JSON. The executor reads this
            // field first; if null, falls back to local {project}.gen.yaml.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ProjectEntity'
      AND COLUMN_NAME = 'SemanticSnapshotJson'
)
BEGIN
    ALTER TABLE [dbo].[ProjectEntity]
    ADD SemanticSnapshotJson NVARCHAR(MAX) NULL;
END
");
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ProjectEntity'
      AND COLUMN_NAME = 'SemanticSnapshotVersion'
)
BEGIN
    ALTER TABLE [dbo].[ProjectEntity]
    ADD SemanticSnapshotVersion INT NOT NULL CONSTRAINT DF_ProjectEntity_SemanticSnapshotVersion DEFAULT (0);
END
");
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ProjectEntity'
      AND COLUMN_NAME = 'SemanticSnapshotUpdatedTime'
)
BEGIN
    ALTER TABLE [dbo].[ProjectEntity]
    ADD SemanticSnapshotUpdatedTime DATETIME2 NULL;
END
");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Drop ProjectEntity columns (idempotent — reverse of Up).
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ProjectEntity'
      AND COLUMN_NAME = 'SemanticSnapshotUpdatedTime'
)
BEGIN
    ALTER TABLE [dbo].[ProjectEntity] DROP COLUMN SemanticSnapshotUpdatedTime;
END
");
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ProjectEntity'
      AND COLUMN_NAME = 'SemanticSnapshotVersion'
)
BEGIN
    DECLARE @constraint_name NVARCHAR(200);
    SELECT TOP 1 @constraint_name = dc.name
    FROM sys.default_constraints dc
    JOIN sys.columns c ON dc.object_id = c.default_object_id
    WHERE c.object_id = OBJECT_ID('dbo.ProjectEntity')
      AND c.name = 'SemanticSnapshotVersion';
    IF @constraint_name IS NOT NULL
        EXEC('ALTER TABLE [dbo].[ProjectEntity] DROP CONSTRAINT [' + @constraint_name + ']');
    ALTER TABLE [dbo].[ProjectEntity] DROP COLUMN SemanticSnapshotVersion;
END
");
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ProjectEntity'
      AND COLUMN_NAME = 'SemanticSnapshotJson'
)
BEGIN
    ALTER TABLE [dbo].[ProjectEntity] DROP COLUMN SemanticSnapshotJson;
END
");

            // Drop HarnessCanonicalFileEntity (idempotent).
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'HarnessCanonicalFileEntity'
)
BEGIN
    DROP TABLE [dbo].[HarnessCanonicalFileEntity];
END
");

            // Drop HarnessQuarantineSuggestionEntity (idempotent).
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'HarnessQuarantineSuggestionEntity'
)
BEGIN
    DROP TABLE [dbo].[HarnessQuarantineSuggestionEntity];
END
");

            // Drop HarnessRunReportEntity (idempotent).
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'HarnessRunReportEntity'
)
BEGIN
    DROP TABLE [dbo].[HarnessRunReportEntity];
END
");

            // Drop HarnessRunEntity (idempotent).
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_NAME = 'HarnessRunEntity'
)
BEGIN
    DROP TABLE [dbo].[HarnessRunEntity];
END
");
        }
    }
}

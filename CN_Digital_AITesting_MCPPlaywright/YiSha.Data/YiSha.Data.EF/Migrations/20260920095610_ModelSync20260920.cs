using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Model-snapshot reconciliation (2026-09-20).
    ///
    /// Root cause: several hand-written idempotent migrations (raw SQL guarded
    /// by INFORMATION_SCHEMA / OBJECT_ID checks, e.g.
    /// 20260908000000_AddDriftVersionFields) created tables and columns directly
    /// in the database without regenerating the EF ModelSnapshot. The model kept
    /// reporting pending changes (`dotnet ef migrations has-pending-model-changes`)
    /// even though every object already existed in prod / prod-clone.
    ///
    /// This migration records the accumulated model diff — 9 tables, 27 columns
    /// and 10 indexes — using the same idempotent guard pattern as the existing
    /// hand-written migrations, so it applies cleanly both to databases where
    /// the objects already exist (prod, prod-clone) and to fresh databases.
    ///
    /// Tables : DomCensusSnapshotEntity, DriftVersionMasterEntity,
    ///          HarnessCanonicalFileEntity, HarnessInputsEntity,
    ///          HarnessQuarantineSuggestionEntity, HarnessRunEntity,
    ///          HarnessRunReportEntity, TestCaseValidationEntity,
    ///          UiDriftReportEntity
    /// Columns: TestCaseRunHistoryEntity (2), TestCaseEntity (13),
    ///          ProjectEntity (6), ElementAliasDictionaryEntity (1),
    ///          CapabilityLearnedEntity (1), CapabilityGapEntity (4)
    /// Indexes: DomCensus (2), DriftVersionMaster (2), HarnessCanonicalFile (1),
    ///          TestCaseValidation (4), UiDriftReport (1)
    ///
    /// Down() drops objects whenever they are present, regardless of which
    /// migration created them; rollbacks are not used in this project's
    /// workflow (mirrors 20260908000000_AddDriftVersionFields.Down).
    /// </summary>
    public partial class ModelSync20260920 : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // -----------------------------------------------------------------
            // 1) Column additions on existing tables
            // -----------------------------------------------------------------

            // TestCaseRunHistoryEntity
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseRunHistoryEntity'
              AND COLUMN_NAME = 'FailureCategory'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseRunHistoryEntity]
            ADD FailureCategory NVARCHAR(MAX) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseRunHistoryEntity'
              AND COLUMN_NAME = 'LastStepTime'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseRunHistoryEntity]
            ADD LastStepTime DATETIME2 NULL;
        END
        ");

            // TestCaseEntity
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'DriftBaselineVersion'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD DriftBaselineVersion NVARCHAR(32) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'IntentHintObtainedAt'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD IntentHintObtainedAt DATETIME2 NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'IntentHints'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD IntentHints NVARCHAR(MAX) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'LlmFallbackEligible'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD LlmFallbackEligible BIT NOT NULL
            CONSTRAINT DF_TestCaseEntity_LlmFallbackEligible DEFAULT 0;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'PrecheckFailedReason'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD PrecheckFailedReason NVARCHAR(500) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'PrecheckFailedStep'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD PrecheckFailedStep INT NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'PrecheckResult'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD PrecheckResult NVARCHAR(20) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'RoleHandleDetail'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD RoleHandleDetail NVARCHAR(MAX) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'RoleHandleStatus'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD RoleHandleStatus NVARCHAR(20) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'RoleHandledAt'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD RoleHandledAt DATETIME2 NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'StartUrl'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD StartUrl NVARCHAR(500) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'UiDriftDetail'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD UiDriftDetail NVARCHAR(500) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'UiDriftStatus'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD UiDriftStatus NVARCHAR(20) NULL;
        END
        ");

            // ProjectEntity
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'ProjectEntity'
              AND COLUMN_NAME = 'BatchRunContainers'
        )
        BEGIN
            ALTER TABLE [dbo].[ProjectEntity]
            ADD BatchRunContainers INT NOT NULL
            CONSTRAINT DF_ProjectEntity_BatchRunContainers DEFAULT 0;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'ProjectEntity'
              AND COLUMN_NAME = 'MaxConcurrentSlots'
        )
        BEGIN
            ALTER TABLE [dbo].[ProjectEntity]
            ADD MaxConcurrentSlots INT NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'ProjectEntity'
              AND COLUMN_NAME = 'MaxHoldingSlots'
        )
        BEGIN
            ALTER TABLE [dbo].[ProjectEntity]
            ADD MaxHoldingSlots INT NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'ProjectEntity'
              AND COLUMN_NAME = 'SemanticSnapshotJson'
        )
        BEGIN
            ALTER TABLE [dbo].[ProjectEntity]
            ADD SemanticSnapshotJson NVARCHAR(MAX) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'ProjectEntity'
              AND COLUMN_NAME = 'SemanticSnapshotUpdatedTime'
        )
        BEGIN
            ALTER TABLE [dbo].[ProjectEntity]
            ADD SemanticSnapshotUpdatedTime DATETIME2 NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'ProjectEntity'
              AND COLUMN_NAME = 'SemanticSnapshotVersion'
        )
        BEGIN
            ALTER TABLE [dbo].[ProjectEntity]
            ADD SemanticSnapshotVersion INT NOT NULL
            CONSTRAINT DF_ProjectEntity_SemanticSnapshotVersion DEFAULT 0;
        END
        ");

            // ElementAliasDictionaryEntity
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'ElementAliasDictionaryEntity'
              AND COLUMN_NAME = 'ContainerAnchorJson'
        )
        BEGIN
            ALTER TABLE [dbo].[ElementAliasDictionaryEntity]
            ADD ContainerAnchorJson NVARCHAR(1000) NULL;
        END
        ");

            // CapabilityLearnedEntity
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'CapabilityLearnedEntity'
              AND COLUMN_NAME = 'TemplateHash'
        )
        BEGIN
            ALTER TABLE [dbo].[CapabilityLearnedEntity]
            ADD TemplateHash NVARCHAR(64) NULL;
        END
        ");

            // CapabilityGapEntity
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'CapabilityGapEntity'
              AND COLUMN_NAME = 'ResolvedAt'
        )
        BEGIN
            ALTER TABLE [dbo].[CapabilityGapEntity]
            ADD ResolvedAt DATETIME2 NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'CapabilityGapEntity'
              AND COLUMN_NAME = 'ResolvedBy'
        )
        BEGIN
            ALTER TABLE [dbo].[CapabilityGapEntity]
            ADD ResolvedBy NVARCHAR(16) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'CapabilityGapEntity'
              AND COLUMN_NAME = 'ResolvedRunGuid'
        )
        BEGIN
            ALTER TABLE [dbo].[CapabilityGapEntity]
            ADD ResolvedRunGuid NVARCHAR(64) NULL;
        END
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'CapabilityGapEntity'
              AND COLUMN_NAME = 'SuggestedFix'
        )
        BEGIN
            ALTER TABLE [dbo].[CapabilityGapEntity]
            ADD SuggestedFix NVARCHAR(MAX) NULL;
        END
        ");

            // -----------------------------------------------------------------
            // 2) New tables
            // -----------------------------------------------------------------

            migrationBuilder.Sql(@"
        IF OBJECT_ID('dbo.DomCensusSnapshotEntity', 'U') IS NULL
        BEGIN
            CREATE TABLE [dbo].[DomCensusSnapshotEntity]
            (
                [Id] BIGINT NOT NULL,
                [ProjectId] BIGINT NOT NULL,
                [BatchId] NVARCHAR(100) NULL,
                [PageName] NVARCHAR(200) NULL,
                [Url] NVARCHAR(500) NULL,
                [ElementLabel] NVARCHAR(200) NULL,
                [ElementType] NVARCHAR(50) NULL,
                [Visible] BIT NOT NULL,
                [Enabled] BIT NOT NULL,
                [Count] INT NOT NULL,
                [InModal] BIT NOT NULL,
                [ProbeTime] DATETIME2 NOT NULL,
                [BaselineVersion] NVARCHAR(32) NULL,
                [BaseCreateTime] DATETIME2 NULL,
                [BaseCreatorId] BIGINT NULL,
                [BaseVersion] INT NULL,
                [BaseModifyTime] DATETIME2 NULL,
                [BaseModifierId] BIGINT NULL,
                [BaseIsDelete] INT NULL,
                CONSTRAINT [PK_DomCensusSnapshotEntity] PRIMARY KEY ([Id])
            );
        END
        ");

            migrationBuilder.Sql(@"
        IF OBJECT_ID('dbo.DriftVersionMasterEntity', 'U') IS NULL
        BEGIN
            CREATE TABLE [dbo].[DriftVersionMasterEntity]
            (
                [Id] BIGINT NOT NULL,
                [ProjectId] BIGINT NOT NULL,
                [VersionCode] NVARCHAR(32) NULL,
                [DisplayName] NVARCHAR(200) NULL,
                [Confirmed] BIT NOT NULL,
                [Source] NVARCHAR(20) NULL,
                [Remark] NVARCHAR(500) NULL,
                [BaseCreateTime] DATETIME2 NULL,
                [BaseCreatorId] BIGINT NULL,
                [BaseVersion] INT NULL,
                [BaseModifyTime] DATETIME2 NULL,
                [BaseModifierId] BIGINT NULL,
                [BaseIsDelete] INT NULL,
                CONSTRAINT [PK_DriftVersionMasterEntity] PRIMARY KEY ([Id])
            );
        END
        ");

            migrationBuilder.Sql(@"
        IF OBJECT_ID('dbo.HarnessCanonicalFileEntity', 'U') IS NULL
        BEGIN
            CREATE TABLE [dbo].[HarnessCanonicalFileEntity]
            (
                [Id] BIGINT NOT NULL,
                [ProjectId] BIGINT NOT NULL,
                [FileName] NVARCHAR(200) NULL,
                [Content] NVARCHAR(MAX) NULL,
                [Version] INT NOT NULL,
                [Source] NVARCHAR(20) NULL,
                [Checksum] NVARCHAR(64) NULL,
                [LastUpdatedTime] DATETIME2 NOT NULL,
                [BaseCreateTime] DATETIME2 NULL,
                [BaseCreatorId] BIGINT NULL,
                [BaseVersion] INT NULL,
                [BaseModifyTime] DATETIME2 NULL,
                [BaseModifierId] BIGINT NULL,
                [BaseIsDelete] INT NULL,
                CONSTRAINT [PK_HarnessCanonicalFileEntity] PRIMARY KEY ([Id])
            );
        END
        ");

            migrationBuilder.Sql(@"
        IF OBJECT_ID('dbo.HarnessInputsEntity', 'U') IS NULL
        BEGIN
            CREATE TABLE [dbo].[HarnessInputsEntity]
            (
                [Id] BIGINT NOT NULL,
                [ProjectId] BIGINT NOT NULL,
                [SourceCodePath] NVARCHAR(MAX) NULL,
                [ApplicationUrl] NVARCHAR(500) NULL,
                [LoginUsername] NVARCHAR(200) NULL,
                [LoginPassword] NVARCHAR(MAX) NULL,
                [Mode] NVARCHAR(50) NULL,
                [SkipRuntimeProbe] BIT NOT NULL,
                [SkipPrecheck] BIT NOT NULL,
                [SkipSelfVerify] BIT NOT NULL,
                [BaseCreateTime] DATETIME2 NULL,
                [BaseCreatorId] BIGINT NULL,
                [BaseVersion] INT NULL,
                [BaseModifyTime] DATETIME2 NULL,
                [BaseModifierId] BIGINT NULL,
                [BaseIsDelete] INT NULL,
                CONSTRAINT [PK_HarnessInputsEntity] PRIMARY KEY ([Id])
            );
        END
        ");

            migrationBuilder.Sql(@"
        IF OBJECT_ID('dbo.HarnessQuarantineSuggestionEntity', 'U') IS NULL
        BEGIN
            CREATE TABLE [dbo].[HarnessQuarantineSuggestionEntity]
            (
                [Id] BIGINT NOT NULL,
                [SuggestionId] NVARCHAR(64) NULL,
                [ProjectId] BIGINT NOT NULL,
                [SourceCaseId] NVARCHAR(64) NULL,
                [CanonicalFile] NVARCHAR(500) NULL,
                [ProposedDiff] NVARCHAR(MAX) NULL,
                [ProposedContent] NVARCHAR(MAX) NULL,
                [Confidence] DECIMAL(5,4) NOT NULL,
                [LlmSuggestionText] NVARCHAR(MAX) NULL,
                [Status] NVARCHAR(20) NULL,
                [ValidatedCount] INT NOT NULL,
                [Reviewer] NVARCHAR(100) NULL,
                [Comment] NVARCHAR(MAX) NULL,
                [CreatedTime] DATETIME2 NOT NULL,
                [PromotedTime] DATETIME2 NULL,
                [BaseCreateTime] DATETIME2 NULL,
                [BaseCreatorId] BIGINT NULL,
                [BaseVersion] INT NULL,
                [BaseModifyTime] DATETIME2 NULL,
                [BaseModifierId] BIGINT NULL,
                [BaseIsDelete] INT NULL,
                CONSTRAINT [PK_HarnessQuarantineSuggestionEntity] PRIMARY KEY ([Id])
            );
        END
        ");

            migrationBuilder.Sql(@"
        IF OBJECT_ID('dbo.HarnessRunEntity', 'U') IS NULL
        BEGIN
            CREATE TABLE [dbo].[HarnessRunEntity]
            (
                [Id] BIGINT NOT NULL,
                [RunGuid] NVARCHAR(32) NULL,
                [ProjectId] BIGINT NOT NULL,
                [Status] NVARCHAR(20) NULL,
                [ExitCode] INT NULL,
                [StartedAt] DATETIME2 NOT NULL,
                [FinishedAt] DATETIME2 NULL,
                [Mode] NVARCHAR(50) NULL,
                [FromStage] NVARCHAR(100) NULL,
                [LlmAugmented] BIT NOT NULL,
                [SkipRuntimeProbe] BIT NOT NULL,
                [SkipPrecheck] BIT NOT NULL,
                [SkipSelfVerify] BIT NOT NULL,
                [LlmArtifactsCount] INT NOT NULL,
                [SubprocessPid] INT NULL,
                [Error] NVARCHAR(2000) NULL,
                [BaseCreateTime] DATETIME2 NULL,
                [BaseCreatorId] BIGINT NULL,
                [BaseVersion] INT NULL,
                [BaseModifyTime] DATETIME2 NULL,
                [BaseModifierId] BIGINT NULL,
                [BaseIsDelete] INT NULL,
                CONSTRAINT [PK_HarnessRunEntity] PRIMARY KEY ([Id])
            );
        END
        ");

            migrationBuilder.Sql(@"
        IF OBJECT_ID('dbo.HarnessRunReportEntity', 'U') IS NULL
        BEGIN
            CREATE TABLE [dbo].[HarnessRunReportEntity]
            (
                [Id] BIGINT NOT NULL,
                [RunGuid] NVARCHAR(32) NULL,
                [ProjectId] BIGINT NOT NULL,
                [StagesJson] NVARCHAR(MAX) NULL,
                [GeneratedCount] INT NOT NULL,
                [ValidatedCount] INT NOT NULL,
                [ImportedCount] INT NOT NULL,
                [DroppedCount] INT NOT NULL,
                [OverallStatus] NVARCHAR(20) NULL,
                [RunType] NVARCHAR(16) NULL,
                [ReportTime] DATETIME2 NOT NULL,
                [BaseCreateTime] DATETIME2 NULL,
                [BaseCreatorId] BIGINT NULL,
                [BaseVersion] INT NULL,
                [BaseModifyTime] DATETIME2 NULL,
                [BaseModifierId] BIGINT NULL,
                [BaseIsDelete] INT NULL,
                CONSTRAINT [PK_HarnessRunReportEntity] PRIMARY KEY ([Id])
            );
        END
        ");

            migrationBuilder.Sql(@"
        IF OBJECT_ID('dbo.TestCaseValidationEntity', 'U') IS NULL
        BEGIN
            CREATE TABLE [dbo].[TestCaseValidationEntity]
            (
                [Id] BIGINT NOT NULL,
                [TestCaseId] BIGINT NOT NULL,
                [ProjectId] BIGINT NOT NULL,
                [TotalWarnings] INT NOT NULL,
                [ShouldFail] BIT NOT NULL,
                [CategoryAFailCount] INT NOT NULL,
                [CategoryCountsJson] NVARCHAR(100) NULL,
                [WarningsJson] NVARCHAR(MAX) NULL,
                [HarnessRunGuid] NVARCHAR(50) NULL,
                [ValidatedAt] DATETIME2 NULL,
                [ValidatorVersion] NVARCHAR(20) NULL,
                [BaseCreateTime] DATETIME2 NULL,
                [BaseCreatorId] BIGINT NULL,
                [BaseVersion] INT NULL,
                [BaseModifyTime] DATETIME2 NULL,
                [BaseModifierId] BIGINT NULL,
                [BaseIsDelete] INT NULL,
                CONSTRAINT [PK_TestCaseValidationEntity] PRIMARY KEY ([Id])
            );
        END
        ");

            migrationBuilder.Sql(@"
        IF OBJECT_ID('dbo.UiDriftReportEntity', 'U') IS NULL
        BEGIN
            CREATE TABLE [dbo].[UiDriftReportEntity]
            (
                [Id] BIGINT NOT NULL,
                [ProjectId] BIGINT NOT NULL,
                [BatchIdPrev] NVARCHAR(100) NULL,
                [BatchIdLatest] NVARCHAR(100) NULL,
                [PageName] NVARCHAR(200) NULL,
                [ElementLabel] NVARCHAR(200) NULL,
                [ChangeType] NVARCHAR(20) NULL,
                [Detail] NVARCHAR(500) NULL,
                [DetectedAt] DATETIME2 NOT NULL,
                [VersionPrev] NVARCHAR(32) NULL,
                [VersionLatest] NVARCHAR(32) NULL,
                [BaseCreateTime] DATETIME2 NULL,
                [BaseCreatorId] BIGINT NULL,
                [BaseVersion] INT NULL,
                [BaseModifyTime] DATETIME2 NULL,
                [BaseModifierId] BIGINT NULL,
                [BaseIsDelete] INT NULL,
                CONSTRAINT [PK_UiDriftReportEntity] PRIMARY KEY ([Id])
            );
        END
        ");

            // -----------------------------------------------------------------
            // 3) Indexes
            // -----------------------------------------------------------------

            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_DomCensusSnapshotEntity_ProjectId'
              AND object_id = OBJECT_ID('dbo.DomCensusSnapshotEntity')
        )
        BEGIN
            CREATE INDEX [IX_DomCensusSnapshotEntity_ProjectId]
            ON [dbo].[DomCensusSnapshotEntity] ([ProjectId]);
        END
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_DomCensusSnapshotEntity_ProjectId_BatchId'
              AND object_id = OBJECT_ID('dbo.DomCensusSnapshotEntity')
        )
        BEGIN
            CREATE INDEX [IX_DomCensusSnapshotEntity_ProjectId_BatchId]
            ON [dbo].[DomCensusSnapshotEntity] ([ProjectId], [BatchId]);
        END
        ");

            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_DriftVersionMasterEntity_ProjectId'
              AND object_id = OBJECT_ID('dbo.DriftVersionMasterEntity')
        )
        BEGIN
            CREATE INDEX [IX_DriftVersionMasterEntity_ProjectId]
            ON [dbo].[DriftVersionMasterEntity] ([ProjectId]);
        END
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'UX_DriftVersionMasterEntity_ProjectId_VersionCode'
              AND object_id = OBJECT_ID('dbo.DriftVersionMasterEntity')
        )
        BEGIN
            CREATE UNIQUE INDEX [UX_DriftVersionMasterEntity_ProjectId_VersionCode]
            ON [dbo].[DriftVersionMasterEntity] ([ProjectId], [VersionCode])
            WHERE [VersionCode] IS NOT NULL;
        END
        ");

            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_HarnessCanonicalFileEntity_ProjectFile_Unique'
              AND object_id = OBJECT_ID('dbo.HarnessCanonicalFileEntity')
        )
        BEGIN
            CREATE UNIQUE INDEX [IX_HarnessCanonicalFileEntity_ProjectFile_Unique]
            ON [dbo].[HarnessCanonicalFileEntity] ([ProjectId], [FileName])
            WHERE [FileName] IS NOT NULL;
        END
        ");

            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_TestCaseValidationEntity_HarnessRunGuid'
              AND object_id = OBJECT_ID('dbo.TestCaseValidationEntity')
        )
        BEGIN
            CREATE INDEX [IX_TestCaseValidationEntity_HarnessRunGuid]
            ON [dbo].[TestCaseValidationEntity] ([HarnessRunGuid]);
        END
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_TestCaseValidationEntity_ProjectId'
              AND object_id = OBJECT_ID('dbo.TestCaseValidationEntity')
        )
        BEGIN
            CREATE INDEX [IX_TestCaseValidationEntity_ProjectId]
            ON [dbo].[TestCaseValidationEntity] ([ProjectId]);
        END
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_TestCaseValidationEntity_ShouldFail'
              AND object_id = OBJECT_ID('dbo.TestCaseValidationEntity')
        )
        BEGIN
            CREATE INDEX [IX_TestCaseValidationEntity_ShouldFail]
            ON [dbo].[TestCaseValidationEntity] ([ShouldFail]);
        END
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_TestCaseValidationEntity_TestCaseId_Unique'
              AND object_id = OBJECT_ID('dbo.TestCaseValidationEntity')
        )
        BEGIN
            CREATE UNIQUE INDEX [IX_TestCaseValidationEntity_TestCaseId_Unique]
            ON [dbo].[TestCaseValidationEntity] ([TestCaseId]);
        END
        ");

            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'IX_UiDriftReportEntity_ProjectId'
              AND object_id = OBJECT_ID('dbo.UiDriftReportEntity')
        )
        BEGIN
            CREATE INDEX [IX_UiDriftReportEntity_ProjectId]
            ON [dbo].[UiDriftReportEntity] ([ProjectId]);
        END
        ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Tables (indexes go with them)
            migrationBuilder.Sql(@"
        IF OBJECT_ID('dbo.UiDriftReportEntity', 'U') IS NOT NULL
            DROP TABLE [dbo].[UiDriftReportEntity];
        IF OBJECT_ID('dbo.TestCaseValidationEntity', 'U') IS NOT NULL
            DROP TABLE [dbo].[TestCaseValidationEntity];
        IF OBJECT_ID('dbo.HarnessRunReportEntity', 'U') IS NOT NULL
            DROP TABLE [dbo].[HarnessRunReportEntity];
        IF OBJECT_ID('dbo.HarnessRunEntity', 'U') IS NOT NULL
            DROP TABLE [dbo].[HarnessRunEntity];
        IF OBJECT_ID('dbo.HarnessQuarantineSuggestionEntity', 'U') IS NOT NULL
            DROP TABLE [dbo].[HarnessQuarantineSuggestionEntity];
        IF OBJECT_ID('dbo.HarnessInputsEntity', 'U') IS NOT NULL
            DROP TABLE [dbo].[HarnessInputsEntity];
        IF OBJECT_ID('dbo.HarnessCanonicalFileEntity', 'U') IS NOT NULL
            DROP TABLE [dbo].[HarnessCanonicalFileEntity];
        IF OBJECT_ID('dbo.DriftVersionMasterEntity', 'U') IS NOT NULL
            DROP TABLE [dbo].[DriftVersionMasterEntity];
        IF OBJECT_ID('dbo.DomCensusSnapshotEntity', 'U') IS NOT NULL
            DROP TABLE [dbo].[DomCensusSnapshotEntity];
        ");

            // TestCaseRunHistoryEntity columns
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseRunHistoryEntity'
              AND COLUMN_NAME = 'LastStepTime'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseRunHistoryEntity] DROP COLUMN [LastStepTime];
        END
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseRunHistoryEntity'
              AND COLUMN_NAME = 'FailureCategory'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseRunHistoryEntity] DROP COLUMN [FailureCategory];
        END
        ");

            // TestCaseEntity columns
            migrationBuilder.Sql(@"
        IF EXISTS (SELECT 1 FROM sys.default_constraints WHERE name = 'DF_TestCaseEntity_DriftBaselineVersion')
            ALTER TABLE [dbo].[TestCaseEntity] DROP CONSTRAINT [DF_TestCaseEntity_DriftBaselineVersion];
        IF EXISTS (SELECT 1 FROM sys.default_constraints WHERE name = 'DF_TestCaseEntity_LlmFallbackEligible')
            ALTER TABLE [dbo].[TestCaseEntity] DROP CONSTRAINT [DF_TestCaseEntity_LlmFallbackEligible];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'UiDriftStatus')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [UiDriftStatus];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'UiDriftDetail')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [UiDriftDetail];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'StartUrl')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [StartUrl];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'RoleHandledAt')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [RoleHandledAt];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'RoleHandleStatus')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [RoleHandleStatus];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'RoleHandleDetail')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [RoleHandleDetail];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'PrecheckResult')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [PrecheckResult];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'PrecheckFailedStep')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [PrecheckFailedStep];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'PrecheckFailedReason')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [PrecheckFailedReason];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'LlmFallbackEligible')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [LlmFallbackEligible];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'IntentHints')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [IntentHints];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'IntentHintObtainedAt')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [IntentHintObtainedAt];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'TestCaseEntity' AND COLUMN_NAME = 'DriftBaselineVersion')
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN [DriftBaselineVersion];
        ");

            // ProjectEntity columns
            migrationBuilder.Sql(@"
        IF EXISTS (SELECT 1 FROM sys.default_constraints WHERE name = 'DF_ProjectEntity_SemanticSnapshotVersion')
            ALTER TABLE [dbo].[ProjectEntity] DROP CONSTRAINT [DF_ProjectEntity_SemanticSnapshotVersion];
        IF EXISTS (SELECT 1 FROM sys.default_constraints WHERE name = 'DF_ProjectEntity_BatchRunContainers')
            ALTER TABLE [dbo].[ProjectEntity] DROP CONSTRAINT [DF_ProjectEntity_BatchRunContainers];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'ProjectEntity' AND COLUMN_NAME = 'SemanticSnapshotVersion')
            ALTER TABLE [dbo].[ProjectEntity] DROP COLUMN [SemanticSnapshotVersion];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'ProjectEntity' AND COLUMN_NAME = 'SemanticSnapshotUpdatedTime')
            ALTER TABLE [dbo].[ProjectEntity] DROP COLUMN [SemanticSnapshotUpdatedTime];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'ProjectEntity' AND COLUMN_NAME = 'SemanticSnapshotJson')
            ALTER TABLE [dbo].[ProjectEntity] DROP COLUMN [SemanticSnapshotJson];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'ProjectEntity' AND COLUMN_NAME = 'MaxHoldingSlots')
            ALTER TABLE [dbo].[ProjectEntity] DROP COLUMN [MaxHoldingSlots];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'ProjectEntity' AND COLUMN_NAME = 'MaxConcurrentSlots')
            ALTER TABLE [dbo].[ProjectEntity] DROP COLUMN [MaxConcurrentSlots];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'ProjectEntity' AND COLUMN_NAME = 'BatchRunContainers')
            ALTER TABLE [dbo].[ProjectEntity] DROP COLUMN [BatchRunContainers];
        ");

            // ElementAliasDictionaryEntity column
            migrationBuilder.Sql(@"
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'ElementAliasDictionaryEntity' AND COLUMN_NAME = 'ContainerAnchorJson')
            ALTER TABLE [dbo].[ElementAliasDictionaryEntity] DROP COLUMN [ContainerAnchorJson];
        ");

            // CapabilityLearnedEntity column
            migrationBuilder.Sql(@"
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'CapabilityLearnedEntity' AND COLUMN_NAME = 'TemplateHash')
            ALTER TABLE [dbo].[CapabilityLearnedEntity] DROP COLUMN [TemplateHash];
        ");

            // CapabilityGapEntity columns
            migrationBuilder.Sql(@"
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'CapabilityGapEntity' AND COLUMN_NAME = 'SuggestedFix')
            ALTER TABLE [dbo].[CapabilityGapEntity] DROP COLUMN [SuggestedFix];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'CapabilityGapEntity' AND COLUMN_NAME = 'ResolvedRunGuid')
            ALTER TABLE [dbo].[CapabilityGapEntity] DROP COLUMN [ResolvedRunGuid];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'CapabilityGapEntity' AND COLUMN_NAME = 'ResolvedBy')
            ALTER TABLE [dbo].[CapabilityGapEntity] DROP COLUMN [ResolvedBy];
        IF EXISTS (SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'CapabilityGapEntity' AND COLUMN_NAME = 'ResolvedAt')
            ALTER TABLE [dbo].[CapabilityGapEntity] DROP COLUMN [ResolvedAt];
        ");
        }
    }
}

using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddOverrideWaitNavigationToProjectIntentHintOverride : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // P2-Idempotent: 使用原始 SQL + IF NOT EXISTS，确保迁移可重复执行
            // 解决：Debug 模式不自动 Migrate，生产环境部分迁移失败后需重试的场景
            // 所有项目（OneForma/Flow/Intune/UPS）部署时都能安全执行

            // 1. CapabilityGapEntity 新增列（idempotent）
            migrationBuilder.Sql(@"
IF NOT EXISTS (SELECT 1 FROM sys.columns c
               JOIN sys.tables t ON c.object_id = t.object_id
               WHERE t.name = 'CapabilityGapEntity' AND c.name = 'IsCascadedFailure')
BEGIN
    ALTER TABLE [CapabilityGapEntity] ADD [IsCascadedFailure] bit NOT NULL DEFAULT CAST(0 AS bit);
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns c
               JOIN sys.tables t ON c.object_id = t.object_id
               WHERE t.name = 'CapabilityGapEntity' AND c.name = 'RootStepNo')
BEGIN
    ALTER TABLE [CapabilityGapEntity] ADD [RootStepNo] int NULL;
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.columns c
               JOIN sys.tables t ON c.object_id = t.object_id
               WHERE t.name = 'CapabilityGapEntity' AND c.name = 'StepNo')
BEGIN
    ALTER TABLE [CapabilityGapEntity] ADD [StepNo] int NULL;
END
GO
");

            // 2. 创建 ProjectIntentHintOverride 表（idempotent）
            migrationBuilder.Sql(@"
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'ProjectIntentHintOverride')
BEGIN
    CREATE TABLE [ProjectIntentHintOverride] (
        [Id] bigint NOT NULL,
        [ProjectId] bigint NOT NULL,
        [Pattern] nvarchar(500) NULL,
        [OverrideContext] nvarchar(50) NULL,
        [OverrideTargetType] nvarchar(50) NULL,
        [OverrideWaitNavigation] bit NULL,
        [Priority] int NOT NULL,
        [Enabled] bit NOT NULL,
        [Description] nvarchar(500) NULL,
        [BaseCreateTime] datetime2 NULL,
        [BaseCreatorId] bigint NULL,
        [BaseVersion] int NULL,
        [BaseModifyTime] datetime2 NULL,
        [BaseModifierId] bigint NULL,
        [BaseIsDelete] int NULL,
        CONSTRAINT [PK_ProjectIntentHintOverride] PRIMARY KEY ([Id])
    );
END
GO
");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "ProjectIntentHintOverride");

            migrationBuilder.DropColumn(
                name: "IsCascadedFailure",
                table: "CapabilityGapEntity");

            migrationBuilder.DropColumn(
                name: "RootStepNo",
                table: "CapabilityGapEntity");

            migrationBuilder.DropColumn(
                name: "StepNo",
                table: "CapabilityGapEntity");
        }
    }
}

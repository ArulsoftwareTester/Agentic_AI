using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    /// <summary>
    /// MVP+1: Add ProgressPercent + ProgressMessage columns to ProjectHostStepEntity.
    ///
    /// Purpose:
    ///   Allow the TC executor (Wave 2 probe scan / Wave 5 case execution) to report real-time
    ///   progress mid-execution. Frontend polls GET /api/projecthost/{projectId}/step/{stepId}/status
    ///   every few seconds while a step is IN_PROGRESS and renders a progress bar.
    ///
    /// Columns:
    ///   ProgressPercent  INT NULL            — 0-100, null when PENDING or COMPLETED.
    ///   ProgressMessage  NVARCHAR(500) NULL — human-readable message (e.g., "Probing page 3 of 10...").
    ///
    /// Idempotent:
    ///   Uses IF NOT EXISTS guard so the migration can be safely re-run on environments
    ///   where the column was added manually (same pattern as 20260719000000_AddTemplateHashToCapabilityLearned).
    ///
    /// Spec: rebuild-home-and-add-ai-native-project-host/checklist.md Task B (MVP+1).
    /// </summary>
    public partial class AddProgressFieldsToProjectHostStep : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // Idempotent: only add if the column doesn't already exist.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ProjectHostStepEntity'
      AND COLUMN_NAME = 'ProgressPercent'
)
BEGIN
    ALTER TABLE [dbo].[ProjectHostStepEntity]
    ADD ProgressPercent INT NULL;
END
");

            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ProjectHostStepEntity'
      AND COLUMN_NAME = 'ProgressMessage'
)
BEGIN
    ALTER TABLE [dbo].[ProjectHostStepEntity]
    ADD ProgressMessage NVARCHAR(500) NULL;
END
");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ProjectHostStepEntity'
      AND COLUMN_NAME = 'ProgressPercent'
)
BEGIN
    ALTER TABLE [dbo].[ProjectHostStepEntity]
    DROP COLUMN ProgressPercent;
END
");

            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ProjectHostStepEntity'
      AND COLUMN_NAME = 'ProgressMessage'
)
BEGIN
    ALTER TABLE [dbo].[ProjectHostStepEntity]
    DROP COLUMN ProgressMessage;
END
");
        }
    }
}

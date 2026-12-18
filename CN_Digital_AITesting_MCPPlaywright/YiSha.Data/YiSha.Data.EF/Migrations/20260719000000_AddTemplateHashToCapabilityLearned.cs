using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    /// <summary>
    /// P5 (v6 Spec): Add TemplateHash column to CapabilityLearnedEntity.
    ///
    /// Purpose:
    ///   Detect stale cache when shared_ui_helpers.py.tpl or any project template changes.
    ///   Stored TemplateHash is compared against the current MCP-side template hash at
    ///   FastPath query time:
    ///     - stored == current → match (use cached capability)
    ///     - stored == "" or null → wildcard match (backward compat for pre-P5 records)
    ///     - stored != current → MISS (fall through to LLM routing → re-sediment with new hash)
    ///
    /// Backfill:
    ///   All existing records (54 at time of writing) are backfilled to "" so they
    ///   match as wildcards until next FastPath hit, at which point the next successful
    ///   execution re-sediments them with the current template hash via UpsertVerifiedRunAsync.
    ///   This avoids invalidating working capabilities just because the column was added.
    ///
    /// Idempotent:
    ///   Uses IF NOT EXISTS guard so the migration can be safely re-run on environments
    ///   where the column was added manually (e.g., hot-fix on prod). Same pattern as
    ///   20260715000000_AddContainerAnchorJsonToElementAliasDictionary.cs.
    ///
    /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
    /// </summary>
    public partial class AddTemplateHashToCapabilityLearned : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // Idempotent: only add if the column doesn't already exist.
            // This handles the case where the column was added manually before
            // the EF migration was created (e.g., hot-fix on prod).
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'CapabilityLearnedEntity'
      AND COLUMN_NAME = 'TemplateHash'
)
BEGIN
    ALTER TABLE [dbo].[CapabilityLearnedEntity]
    ADD TemplateHash NVARCHAR(64) NULL;

    -- P5 backfill: existing records become wildcards (match any template hash).
    -- Next FastPath hit will re-sediment with the current template hash via
    -- UpsertVerifiedRunAsync on execution success.
    UPDATE [dbo].[CapabilityLearnedEntity]
    SET TemplateHash = ''
    WHERE TemplateHash IS NULL;
END
");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'CapabilityLearnedEntity'
      AND COLUMN_NAME = 'TemplateHash'
)
BEGIN
    ALTER TABLE [dbo].[CapabilityLearnedEntity]
    DROP COLUMN TemplateHash;
END
");
        }
    }
}

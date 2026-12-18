using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 7)
    ///
    /// Adds 3 columns to TestCaseEntity for persisting harness-standardized
    /// IntentHint data + LLM fallback eligibility flag:
    ///   - IntentHints              NVARCHAR(MAX) NULL  — per-step JSON array
    ///   - IntentHintObtainedAt     DATETIME2     NULL  — harness run timestamp
    ///   - LlmFallbackEligible      BIT           NOT NULL CONSTRAINT DF_TestCaseEntity_LlmFallbackEligible DEFAULT (0)
    ///
    /// Plus 2 indexes for UI filtering:
    ///   - IX_TestCaseEntity_IntentHintObtainedAt  — sort by "most recently harnessed"
    ///   - IX_TestCaseEntity_LlmFallbackEligible   — filter "show LLM-eligible cases"
    ///
    /// Idempotent: each ADD COLUMN / CREATE INDEX is wrapped in INFORMATION_SCHEMA
    /// / sys.indexes checks so re-running the migration does not fail. Mirrors the
    /// pattern established by 20260809110000_AddPrecheckFieldsToTestCaseEntity.
    ///
    /// Backward compatibility: 3 new columns default to NULL / 0 (false). Legacy
    /// cases (IntentHints IS NULL) are treated as "not yet harnessed" and fall back
    /// to reading MCP intent_hints.json file (see Task 7.7 in spec).
    ///
    /// Down() drops all 3 columns + 2 indexes (also idempotent via IF EXISTS check).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260813130000_Add_TestCaseEntity_IntentHints_Columns")]
    public partial class Add_TestCaseEntity_IntentHints_Columns : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // ── Column 1: IntentHints (NVARCHAR(MAX), NULL) ───────────────────
            // Per-step IntentHint JSON array. NULL = legacy case (not yet harnessed).
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'IntentHints'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD IntentHints NVARCHAR(MAX) NULL;
        END
        ");

            // ── Column 2: IntentHintObtainedAt (DATETIME2, NULL) ─────────────
            // Harness run timestamp. NULL = never harnessed.
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'IntentHintObtainedAt'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD IntentHintObtainedAt DATETIME2 NULL;
        END
        ");

            // ── Column 3: LlmFallbackEligible (BIT, NOT NULL DEFAULT 0) ──────
            // Case-level LLM fallback flag (aggregate of per-step flags). Default 0 (false).
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'LlmFallbackEligible'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ADD LlmFallbackEligible BIT NOT NULL CONSTRAINT DF_TestCaseEntity_LlmFallbackEligible DEFAULT (0);
        END
        ");

            // ── Index 1: IX_TestCaseEntity_IntentHintObtainedAt ───────────────
            // Supports UI sort by "most recently harnessed" (Task 7.6 by-harness-time endpoint).
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1
            FROM sys.indexes
            WHERE name = 'IX_TestCaseEntity_IntentHintObtainedAt'
              AND object_id = OBJECT_ID('dbo.TestCaseEntity'))
        BEGIN
            CREATE INDEX IX_TestCaseEntity_IntentHintObtainedAt
            ON dbo.TestCaseEntity (IntentHintObtainedAt);
        END");

            // ── Index 2: IX_TestCaseEntity_LlmFallbackEligible ────────────────
            // Supports UI filter "show cases that allow LLM fallback" (Task 7.6 by-llm-eligible endpoint).
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1
            FROM sys.indexes
            WHERE name = 'IX_TestCaseEntity_LlmFallbackEligible'
              AND object_id = OBJECT_ID('dbo.TestCaseEntity'))
        BEGIN
            CREATE INDEX IX_TestCaseEntity_LlmFallbackEligible
            ON dbo.TestCaseEntity (LlmFallbackEligible);
        END");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Idempotent: only drop each index / column if it exists.

            // Drop Index 2: IX_TestCaseEntity_LlmFallbackEligible
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1
            FROM sys.indexes
            WHERE name = 'IX_TestCaseEntity_LlmFallbackEligible'
              AND object_id = OBJECT_ID('dbo.TestCaseEntity'))
        BEGIN
            DROP INDEX IX_TestCaseEntity_LlmFallbackEligible
            ON dbo.TestCaseEntity;
        END");

            // Drop Index 1: IX_TestCaseEntity_IntentHintObtainedAt
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1
            FROM sys.indexes
            WHERE name = 'IX_TestCaseEntity_IntentHintObtainedAt'
              AND object_id = OBJECT_ID('dbo.TestCaseEntity'))
        BEGIN
            DROP INDEX IX_TestCaseEntity_IntentHintObtainedAt
            ON dbo.TestCaseEntity;
        END");

            // Drop Column 3: LlmFallbackEligible (drop default constraint + column)
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'LlmFallbackEligible'
        )
        BEGIN
            DECLARE @constraint_name_llm NVARCHAR(200);
            SELECT TOP 1 @constraint_name_llm = dc.name
            FROM sys.default_constraints dc
            JOIN sys.columns c ON dc.object_id = c.default_object_id
            WHERE c.object_id = OBJECT_ID('dbo.TestCaseEntity')
              AND c.name = 'LlmFallbackEligible';
            IF @constraint_name_llm IS NOT NULL
                EXEC('ALTER TABLE [dbo].[TestCaseEntity] DROP CONSTRAINT [' + @constraint_name_llm + ']');
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN LlmFallbackEligible;
        END
        ");

            // Drop Column 2: IntentHintObtainedAt
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'IntentHintObtainedAt'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN IntentHintObtainedAt;
        END
        ");

            // Drop Column 1: IntentHints
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'IntentHints'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity] DROP COLUMN IntentHints;
        END
        ");
        }
    }
}

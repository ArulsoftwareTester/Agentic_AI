using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 2 SubTask 2.4)
    ///
    /// Adds the DiagnosticReport column to TestCaseRunResultEntity for the
    /// IntentDirect-failure → diagnostic-SOP closed loop (Task 2):
    ///   - DiagnosticReport  NVARCHAR(MAX) NULL  — 3-segment diagnosis JSON
    ///
    /// The column is populated by DiagnosticWorker (Task 2 SubTask 2.3) after
    /// a case enters FailedDiagnosticPending status (TestCaseRunStatus=7, added
    /// in this same Task 2 to the enum — enum changes don't need migrations).
    /// DiagnosticWorker calls FailureAnalysisBLL.GetAiSuggestionAsync and stores
    /// the resulting AiAnalysisResult as JSON.
    ///
    /// Idempotent: the ADD COLUMN is wrapped in an INFORMATION_SCHEMA check so
    /// re-running the migration does not fail. Mirrors the pattern established
    /// by 20260813130000_Add_TestCaseEntity_IntentHints_Columns.
    ///
    /// Backward compatibility: NULL default. Legacy cases (pre-Task-2) have
    /// NULL DiagnosticReport — frontend treats NULL as "no diagnostic report
    /// available" and hides the diagnostic-report button.
    ///
    /// Down() drops the column (also idempotent via IF EXISTS check).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260813140000_Add_DiagnosticReport_To_RunResult")]
    public partial class Add_DiagnosticReport_To_RunResult : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // ── Column: DiagnosticReport (NVARCHAR(MAX), NULL) ──────────────
            // 3-segment diagnosis JSON (WhatFailed / WhyItFailed / QuickFix +
            // Timeline + DOM audit summary). NULL = no diagnostic flow yet.
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseRunResultEntity'
              AND COLUMN_NAME = 'DiagnosticReport'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseRunResultEntity]
            ADD DiagnosticReport NVARCHAR(MAX) NULL;
        END
        ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Idempotent: only drop the column if it exists.
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseRunResultEntity'
              AND COLUMN_NAME = 'DiagnosticReport'
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseRunResultEntity] DROP COLUMN DiagnosticReport;
        END
        ");
        }
    }
}

using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Stage Map data-loss fix (2026-09-02, DealForce run9 regression).
    ///
    /// Symptom: the Harness Console "Pipeline Stage Map" showed empty/zero
    /// counts right after a successful full pipeline run.
    ///
    /// Root cause: during auto-execute, the OrchestratorEngine triggers a
    /// case-level harness run ("case-standardize,resolver", --case-id) for
    /// each case modified after last standardize. Those per-case runs also
    /// POST /api/Harness/SaveReport, and their report rows (11 stages,
    /// mostly "skipped") became the "latest" report for the project —
    /// shadowing the full run's 17-stage report.
    ///
    /// Fix: add a RunType column ("full" vs "case"). The Stage Map query
    /// (HarnessRunReportService.GetLatestByProjectAsync) only considers
    /// "full" rows (legacy null/empty rows are treated as "full").
    ///
    /// This migration also backfills existing per-case rows by joining
    /// HarnessRunEntity on RunGuid (Mode LIKE 'case-%') so that the most
    /// recent FULL run (e.g. run9, 17 stages, success) becomes the latest
    /// again without re-running the pipeline.
    ///
    /// Idempotent: column add is wrapped in an INFORMATION_SCHEMA check
    /// (pattern established by 20260824120000_AddTestCaseValidationEntity).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260902150000_AddRunTypeToHarnessRunReportEntity")]
    public partial class AddRunTypeToHarnessRunReportEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // Batch 1: add column. Must be a SEPARATE batch from the backfill
            // UPDATE below — SQL Server compiles a batch upfront, so an UPDATE
            // referencing the new column in the same batch fails to compile.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'HarnessRunReportEntity'
      AND COLUMN_NAME = 'RunType'
)
BEGIN
    ALTER TABLE [dbo].[HarnessRunReportEntity]
        ADD [RunType] NVARCHAR(16) NULL;
END
");

            // Batch 2: backfill — mark rows produced by case-level runs
            // (--case-id / --batch) as 'case' so they no longer shadow the
            // latest FULL run report. Mode conventions (HarnessBLL):
            // case-{stages} (RunCase), suite-{strategy} (RunSuite, --batch),
            // batch-{stage} (RunStage).
            migrationBuilder.Sql(@"
UPDATE r
SET r.[RunType] = 'case'
FROM [dbo].[HarnessRunReportEntity] r
INNER JOIN [dbo].[HarnessRunEntity] h
    ON h.[RunGuid] = r.[RunGuid]
WHERE r.[RunType] IS NULL
  AND (h.[Mode] LIKE 'case-%' OR h.[Mode] LIKE 'suite-%' OR h.[Mode] LIKE 'batch-%');
");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'HarnessRunReportEntity'
      AND COLUMN_NAME = 'RunType'
)
BEGIN
    ALTER TABLE [dbo].[HarnessRunReportEntity]
        DROP COLUMN [RunType];
END
");
        }
    }
}

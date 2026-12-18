using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.EntityFrameworkCore.Infrastructure;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Spec: harness-execution-variable-contract-protection (Task B3)
    ///
    /// Ensures TestCaseEntity.TestStepComplete is NVARCHAR(MAX) so that large
    /// step-script JSON is never truncated on persistence. The column was
    /// originally added as NVARCHAR(MAX) by 20250818050926_addTestStepComplete,
    /// but some environments may have it as NVARCHAR(N) due to manual schema
    /// edits or older migration drift. This migration defensively ALTERs the
    /// column to NVARCHAR(MAX) only when it is not already MAX.
    ///
    /// LockedStepScript check: LockedStepScript is NOT a standalone DB column
    /// on TestCaseEntity — it is a JSON field nested inside TestStepComplete.
    /// Therefore no separate ALTER is needed for it; widening TestStepComplete
    /// to NVARCHAR(MAX) already protects the embedded lockedStepScript payload.
    ///
    /// Idempotent: the ALTER is guarded by an INFORMATION_SCHEMA check so
    /// re-running the migration does not fail and is a no-op when the column
    /// is already NVARCHAR(MAX). Mirrors the pattern established by
    /// 20260813130000_Add_TestCaseEntity_IntentHints_Columns.
    ///
    /// Down() is a no-op: reverting to a fixed NVARCHAR(N) would truncate
    /// already-persisted large scripts, so we intentionally leave the column
    /// at NVARCHAR(MAX) on rollback.
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260822140000_Alter_TestStepComplete_NVARCHAR_MAX")]
    public partial class Alter_TestStepComplete_NVARCHAR_MAX : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // ── Ensure TestStepComplete is NVARCHAR(MAX) ─────────────────────
            // CHARACTER_MAXIMUM_LENGTH = -1 indicates NVARCHAR(MAX). Any other
            // value (positive N, or NULL for non-character types) means the
            // column is not MAX and must be widened to prevent script
            // truncation. The OR is safe because TRUE OR NULL = TRUE (non-
            // nvarchar types trip the DATA_TYPE branch), and for nvarchar(N)
            // the CHARACTER_MAXIMUM_LENGTH != -1 branch is TRUE.
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'TestCaseEntity'
              AND COLUMN_NAME = 'TestStepComplete'
              AND (
                  DATA_TYPE != 'nvarchar'
                  OR CHARACTER_MAXIMUM_LENGTH != -1
              )
        )
        BEGIN
            ALTER TABLE [dbo].[TestCaseEntity]
            ALTER COLUMN TestStepComplete NVARCHAR(MAX) NULL;
        END
        ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Intentional no-op: reverting TestStepComplete to a fixed-length
            // NVARCHAR(N) would silently truncate already-persisted large step
            // scripts, corrupting test cases. The column is left at
            // NVARCHAR(MAX) on rollback to preserve data integrity.
        }
    }
}

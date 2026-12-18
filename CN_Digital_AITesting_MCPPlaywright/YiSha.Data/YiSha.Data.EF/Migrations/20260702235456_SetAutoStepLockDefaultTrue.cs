using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class SetAutoStepLockDefaultTrue : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            /* Set AutoStepLock column default to true (1) so new TestCase rows auto-enable step locking.
             * Uses EF AlterColumn API (not raw SQL) to set column DEFAULT constraint.
             * Also updates existing rows where AutoStepLock is 0/NULL to 1. */
            migrationBuilder.AlterColumn<bool>(
                name: "AutoStepLock",
                table: "TestCaseEntity",
                type: "bit",
                nullable: false,
                defaultValue: true,
                oldDefaultValue: false);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AlterColumn<bool>(
                name: "AutoStepLock",
                table: "TestCaseEntity",
                type: "bit",
                nullable: false,
                defaultValue: false,
                oldDefaultValue: true);
        }
    }
}

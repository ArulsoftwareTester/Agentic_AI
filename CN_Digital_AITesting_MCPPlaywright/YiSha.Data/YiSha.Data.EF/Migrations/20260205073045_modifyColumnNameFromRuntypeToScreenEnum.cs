using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class modifyColumnNameFromRuntypeToScreenEnum : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.RenameColumn(
                name: "RunType",
                table: "TestCaseRunHistoryEntity",
                newName: "ScreenName");

            migrationBuilder.RenameColumn(
                name: "RunType",
                table: "TestCaseCurrentRunningEntity",
                newName: "ScreenName");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.RenameColumn(
                name: "ScreenName",
                table: "TestCaseRunHistoryEntity",
                newName: "RunType");

            migrationBuilder.RenameColumn(
                name: "ScreenName",
                table: "TestCaseCurrentRunningEntity",
                newName: "RunType");
        }
    }
}

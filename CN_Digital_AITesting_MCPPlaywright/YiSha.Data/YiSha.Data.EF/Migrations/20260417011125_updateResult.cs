using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class updateResult : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "GenPhase_TestScript",
                table: "TestCaseRunHistoryEntity");

            migrationBuilder.DropColumn(
                name: "VariableValues",
                table: "TestCaseRunHistoryEntity");

            migrationBuilder.AddColumn<string>(
                name: "GenPhase_TestScript",
                table: "TestCaseRunResultEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "GenPhase_TestScript",
                table: "LockTestCaseQueryEntity",
                type: "nvarchar(max)",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "GenPhase_TestScript",
                table: "TestCaseRunResultEntity");

            migrationBuilder.DropColumn(
                name: "GenPhase_TestScript",
                table: "LockTestCaseQueryEntity");

            migrationBuilder.AddColumn<string>(
                name: "GenPhase_TestScript",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "VariableValues",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(max)",
                nullable: true);
        }
    }
}

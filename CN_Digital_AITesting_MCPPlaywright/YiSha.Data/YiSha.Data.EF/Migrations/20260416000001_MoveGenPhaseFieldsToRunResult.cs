using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class MoveGenPhaseFieldsToRunResult : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "GenPhase_TestScript",
                table: "TestCaseRunResultEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.DropColumn(
                name: "GenPhase_TestScript",
                table: "TestCaseRunHistoryEntity");

            migrationBuilder.DropColumn(
                name: "TestScript",
                table: "TestCaseRunHistoryEntity");

            migrationBuilder.DropColumn(
                name: "VariableValues",
                table: "TestCaseRunHistoryEntity");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "GenPhase_TestScript",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "TestScript",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "VariableValues",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.DropColumn(
                name: "GenPhase_TestScript",
                table: "TestCaseRunResultEntity");
        }
    }
}
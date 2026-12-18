using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class GenPhase_TestScript : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<int>(
                name: "TestCaseNo",
                table: "TestCaseVariableEntity",
                type: "int",
                nullable: true);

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
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "TestCaseNo",
                table: "TestCaseVariableEntity");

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
    }
}

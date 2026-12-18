using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class updateStep_no : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "TestScript",
                table: "TestCaseRunHistoryEntity");

            migrationBuilder.RenameColumn(
                name: "TestCaseNo",
                table: "TestCaseVariableEntity",
                newName: "step_no");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.RenameColumn(
                name: "step_no",
                table: "TestCaseVariableEntity",
                newName: "TestCaseNo");

            migrationBuilder.AddColumn<string>(
                name: "TestScript",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(max)",
                nullable: true);
        }
    }
}

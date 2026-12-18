using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddTwoPhaseVariableFieldsToTestCaseVariableEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "BuiltinExpression",
                table: "TestCaseVariableEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<bool>(
                name: "ContainsBuiltin",
                table: "TestCaseVariableEntity",
                type: "bit",
                nullable: false,
                defaultValue: false);

            migrationBuilder.AddColumn<string>(
                name: "LastRunGuid",
                table: "TestCaseVariableEntity",
                type: "nvarchar(max)",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "BuiltinExpression",
                table: "TestCaseVariableEntity");

            migrationBuilder.DropColumn(
                name: "ContainsBuiltin",
                table: "TestCaseVariableEntity");

            migrationBuilder.DropColumn(
                name: "LastRunGuid",
                table: "TestCaseVariableEntity");
        }
    }
}

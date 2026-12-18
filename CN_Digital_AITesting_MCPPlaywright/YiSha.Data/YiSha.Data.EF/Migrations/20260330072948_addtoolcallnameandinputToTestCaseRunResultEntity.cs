using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class addtoolcallnameandinputToTestCaseRunResultEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.RenameColumn(
                name: "Url",
                table: "TestCaseRunResultEntity",
                newName: "MCPToolCallName");

            migrationBuilder.RenameColumn(
                name: "TokenConsume",
                table: "TestCaseRunResultEntity",
                newName: "UseMCPToolCall");

            migrationBuilder.RenameColumn(
                name: "Url",
                table: "LockTestCaseQueryEntity",
                newName: "MCPToolCallName");

            migrationBuilder.RenameColumn(
                name: "TokenConsume",
                table: "LockTestCaseQueryEntity",
                newName: "UseMCPToolCall");

            migrationBuilder.AddColumn<string>(
                name: "MCPToolCallInput",
                table: "TestCaseRunResultEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "MCPToolCallInput",
                table: "LockTestCaseQueryEntity",
                type: "nvarchar(max)",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "MCPToolCallInput",
                table: "TestCaseRunResultEntity");

            migrationBuilder.DropColumn(
                name: "MCPToolCallInput",
                table: "LockTestCaseQueryEntity");

            migrationBuilder.RenameColumn(
                name: "UseMCPToolCall",
                table: "TestCaseRunResultEntity",
                newName: "TokenConsume");

            migrationBuilder.RenameColumn(
                name: "MCPToolCallName",
                table: "TestCaseRunResultEntity",
                newName: "Url");

            migrationBuilder.RenameColumn(
                name: "UseMCPToolCall",
                table: "LockTestCaseQueryEntity",
                newName: "TokenConsume");

            migrationBuilder.RenameColumn(
                name: "MCPToolCallName",
                table: "LockTestCaseQueryEntity",
                newName: "Url");
        }
    }
}

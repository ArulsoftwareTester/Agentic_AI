using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class MCPToolTerminologyEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "IsTool",
                table: "TerminologyEntity");

            migrationBuilder.AddColumn<int>(
                name: "MCPTool",
                table: "TerminologyEntity",
                type: "int",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "MCPTool",
                table: "TerminologyEntity");

            migrationBuilder.AddColumn<bool>(
                name: "IsTool",
                table: "TerminologyEntity",
                type: "bit",
                nullable: false,
                defaultValue: false);
        }
    }
}

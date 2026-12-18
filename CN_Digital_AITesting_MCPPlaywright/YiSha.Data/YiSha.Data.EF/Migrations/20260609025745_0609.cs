using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class _0609 : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "McpBaseUrl",
                table: "ProjectEntity",
                type: "nvarchar(500)",
                maxLength: 500,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "OneFormaMcpEndpoint",
                table: "ProjectEntity",
                type: "nvarchar(500)",
                maxLength: 500,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "PlaywrightMcpEndpoint",
                table: "ProjectEntity",
                type: "nvarchar(500)",
                maxLength: 500,
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "McpBaseUrl",
                table: "ProjectEntity");

            migrationBuilder.DropColumn(
                name: "OneFormaMcpEndpoint",
                table: "ProjectEntity");

            migrationBuilder.DropColumn(
                name: "PlaywrightMcpEndpoint",
                table: "ProjectEntity");
        }
    }
}

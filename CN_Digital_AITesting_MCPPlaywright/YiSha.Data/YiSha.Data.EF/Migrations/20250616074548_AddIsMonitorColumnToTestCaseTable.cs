using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddIsMonitorColumnToTestCaseTable : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<bool>(
                name: "IsMonitor",
                table: "TestCaseEntity",
                type: "bit",
                nullable: false,
                defaultValue: false);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "IsMonitor",
                table: "TestCaseEntity");
        }
    }
}

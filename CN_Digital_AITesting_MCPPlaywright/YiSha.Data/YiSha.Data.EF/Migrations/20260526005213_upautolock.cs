using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class upautolock : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<long>(
                name: "SuiteId",
                table: "TestCaseVariableHistoryEntity",
                type: "bigint",
                nullable: false,
                defaultValue: 0L);

            migrationBuilder.AddColumn<long>(
                name: "AreaId",
                table: "SysArea",
                type: "bigint",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "SuiteId",
                table: "TestCaseVariableHistoryEntity");

            migrationBuilder.DropColumn(
                name: "AreaId",
                table: "SysArea");
        }
    }
}

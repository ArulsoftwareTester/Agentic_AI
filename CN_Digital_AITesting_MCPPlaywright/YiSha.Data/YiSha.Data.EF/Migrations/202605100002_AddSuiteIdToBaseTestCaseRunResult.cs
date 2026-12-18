using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    public partial class AddSuiteIdToBaseTestCaseRunResult : Migration
    {
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<long>(
                name: "SuiteId",
                table: "LockTestCaseQueryEntity",
                type: "bigint",
                nullable: false,
                defaultValue: 0L);

            migrationBuilder.AddColumn<long>(
                name: "SuiteId",
                table: "TestCaseRunResultEntity",
                type: "bigint",
                nullable: false,
                defaultValue: 0L);
        }

        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "SuiteId",
                table: "TestCaseRunResultEntity");

            migrationBuilder.DropColumn(
                name: "SuiteId",
                table: "LockTestCaseQueryEntity");
        }
    }
}

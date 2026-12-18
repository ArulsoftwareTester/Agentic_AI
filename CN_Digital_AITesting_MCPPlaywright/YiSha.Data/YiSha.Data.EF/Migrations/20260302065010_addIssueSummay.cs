using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class addIssueSummay : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "IssueSummary",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "ProblemCategory",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(max)",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "IssueSummary",
                table: "TestCaseRunHistoryEntity");

            migrationBuilder.DropColumn(
                name: "ProblemCategory",
                table: "TestCaseRunHistoryEntity");
        }
    }
}

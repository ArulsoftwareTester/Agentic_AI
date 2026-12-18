using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class ADDOptimizeInsightEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "QualityInspection",
                table: "OptimizeInsightEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "TestCaseBase64Result",
                table: "OptimizeInsightEntity",
                type: "nvarchar(max)",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "QualityInspection",
                table: "OptimizeInsightEntity");

            migrationBuilder.DropColumn(
                name: "TestCaseBase64Result",
                table: "OptimizeInsightEntity");
        }
    }
}

using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class updateOptimizeInsightEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.RenameColumn(
                name: "Module",
                table: "OptimizeInsightEntity",
                newName: "Problem");

            migrationBuilder.AddColumn<string>(
                name: "Optimization",
                table: "OptimizeInsightEntity",
                type: "nvarchar(max)",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "Optimization",
                table: "OptimizeInsightEntity");

            migrationBuilder.RenameColumn(
                name: "Problem",
                table: "OptimizeInsightEntity",
                newName: "Module");
        }
    }
}
